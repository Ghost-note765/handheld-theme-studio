"""Multi-Console FTP Fleet Prober, Incremental Deployer & Transactional PSV app.db Manager.

Safety guarantees:
- Re-runs strict pre-flight validator BEFORE every upload (cannot be bypassed).
- 3DS probe automatically inspects /Nintendo 3DS/<ID0>/<ID1>/extdata/00000000/000002cc|cd|ce.
- PSV app.db writes ALWAYS:
  1. Download & verify PRAGMA integrity_check == ok
  2. Save timestamped backup under workspace/backups/
  3. Modify temp copy with UTF-16LE BLOBs (no BOM, no NUL) & re-verify integrity
  4. Upload using blocksize=8192 (immune to ftpvita 32KB tail truncation!)
  5. Immediately download back & assert exact byte size + SHA-256 + PRAGMA integrity_check
  6. Auto-rollback from backup on ANY mismatch!
"""
from __future__ import annotations

import concurrent.futures
import ftplib
import hashlib
import json
import shutil
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .config import BACKUPS_DIR, PSV_FTP_DB_BLOCKSIZE, WORKSPACE_DIR, ensure_dirs
from .validator import validate_3ds_zip, validate_psv_theme

THEME_EXTDATA_IDS = {"000002cc", "000002cd", "000002ce"}
DEPLOY_MANIFEST_FILE = WORKSPACE_DIR / "deploy_manifest.json"
MANIFEST_LOCK = threading.Lock()


def _load_deploy_manifest() -> Dict[str, Dict[str, str]]:
    ensure_dirs()
    if not DEPLOY_MANIFEST_FILE.is_file():
        return {}
    try:
        data = json.loads(DEPLOY_MANIFEST_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_deploy_manifest(data: Dict[str, Dict[str, str]]) -> None:
    ensure_dirs()
    tmp = DEPLOY_MANIFEST_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(DEPLOY_MANIFEST_FILE)


def _should_skip_file(
    console_id: str,
    rel_key: str,
    local_path: Path,
    remote_size: Optional[int],
    manifest: Dict[str, Dict[str, str]],
    force: bool,
    always_verify_small_untracked: bool = False,
) -> Tuple[bool, str]:
    """Return (skip, local_sha256). Uses remote byte size + local SHA-256 manifest so unchanged
    large files (VTV/AT9/ZIP) skip instantly while same-size edits (e.g. theme.xml hex edits) always upload!
    """
    local_sha = _sha256_file(local_path)
    if force:
        return False, local_sha
    local_size = local_path.stat().st_size
    if remote_size != local_size:
        return False, local_sha
    rec_sha = (manifest.get(console_id) or {}).get(rel_key)
    if rec_sha is not None:
        return rec_sha == local_sha, local_sha
    # First push before manifest exists for this file:
    # Skip large unchanged media files (>64KB), but sync tiny config/icon files once to catch same-size edits!
    if always_verify_small_untracked and local_size <= 65536:
        return False, local_sha
    return True, local_sha


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_ftp_list_sizes(ftp: ftplib.FTP) -> Dict[str, int]:
    lines: List[str] = []
    ftp.retrlines("LIST", lines.append)
    sizes: Dict[str, int] = {}
    for ln in lines:
        parts = ln.split()
        if len(parts) >= 9:
            try:
                sizes[" ".join(parts[8:])] = int(parts[4])
            except ValueError:
                pass
    return sizes


def _parse_ftp_names(ftp: ftplib.FTP) -> List[str]:
    try:
        return [Path(x).name for x in ftp.nlst()]
    except Exception:
        lines: List[str] = []
        ftp.retrlines("LIST", lines.append)
        out = []
        for ln in lines:
            parts = ln.split()
            if len(parts) >= 9:
                out.append(" ".join(parts[8:]))
        return out


def probe_console(console: Dict[str, Any], timeout: float = 4.0) -> Dict[str, Any]:
    host = console["host"]
    port = int(console["port"])
    platform = console["platform"]
    res: Dict[str, Any] = {
        "id": console["id"],
        "name": console["name"],
        "platform": platform,
        "host": host,
        "port": port,
        "online": False,
        "error": None,
        "details": {},
    }
    ftp = ftplib.FTP()
    try:
        ftp.connect(host, port, timeout=timeout)
        ftp.login()
        res["online"] = True
        if platform == "3ds":
            # Check /Themes count
            themes_map: Dict[str, int] = {}
            try:
                ftp.cwd("/Themes")
                themes_map = _parse_ftp_list_sizes(ftp)
            except Exception:
                pass

            # Discover ID0 & check Theme extdata (000002cc / cd / ce)
            id0_found = None
            extdata_ok = False
            extdata_id = None
            try:
                ftp.cwd("/Nintendo 3DS")
                candidates = [n for n in _parse_ftp_names(ftp) if len(n) == 32 and all(c in "0123456789abcdefABCDEF" for c in n)]
                if candidates:
                    id0_found = candidates[0]
                    ftp.cwd(f"/Nintendo 3DS/{id0_found}")
                    id1s = [n for n in _parse_ftp_names(ftp) if len(n) == 32 and all(c in "0123456789abcdefABCDEF" for c in n)]
                    if id1s:
                        try:
                            ftp.cwd(f"/Nintendo 3DS/{id0_found}/{id1s[0]}/extdata/00000000")
                            exts = {n.lower() for n in _parse_ftp_names(ftp)}
                            hit = exts & THEME_EXTDATA_IDS
                            if hit:
                                extdata_ok = True
                                extdata_id = sorted(hit)[0]
                        except Exception:
                            pass
            except Exception:
                pass

            res["details"] = {
                "themes_count": len([k for k in themes_map if k.endswith(".zip")]),
                "themes_sizes": themes_map,
                "id0": id0_found or console.get("id0_hint"),
                "extdata_ready": extdata_ok,
                "extdata_id": extdata_id,
            }
        else:
            # PS Vita probe
            custom_themes: List[str] = []
            try:
                ftp.cwd("/ux0:/customtheme")
                custom_themes = [n for n in _parse_ftp_names(ftp) if n not in (".", "..")]
            except Exception:
                pass
            appdb_size = None
            try:
                ftp.cwd("/ur0:/shell/db")
                appdb_size = _parse_ftp_list_sizes(ftp).get("app.db")
            except Exception:
                pass
            res["details"] = {
                "customtheme_count": len(custom_themes),
                "customthemes": sorted(custom_themes),
                "appdb_bytes": appdb_size,
            }
        ftp.quit()
    except Exception as e:
        res["online"] = False
        res["error"] = str(e)
        try:
            ftp.close()
        except Exception:
            pass
    return res


def probe_all_consoles(consoles: List[Dict[str, Any]], timeout: float = 3.5) -> List[Dict[str, Any]]:
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(consoles))) as ex:
        return list(ex.map(lambda c: probe_console(c, timeout=timeout), consoles))


def _deploy_3ds_single(
    zip_path: Path,
    console: Dict[str, Any],
    force: bool = False,
) -> Dict[str, Any]:
    host = console["host"]
    port = int(console["port"])
    fname = zip_path.name
    local_size = zip_path.stat().st_size
    ftp = ftplib.FTP()
    try:
        ftp.connect(host, port, timeout=15)
        ftp.login()
        try:
            ftp.cwd("/Themes")
        except Exception:
            ftp.mkd("/Themes")
            ftp.cwd("/Themes")
        remote_sizes = _parse_ftp_list_sizes(ftp)
        if not force and remote_sizes.get(fname) == local_size:
            ftp.quit()
            return {
                "console_id": console["id"],
                "console_name": console["name"],
                "ok": True,
                "skipped": True,
                "bytes": local_size,
                "detail": f"Already up to date ({local_size:,} B)",
            }
        with open(zip_path, "rb") as f:
            ftp.storbinary(f"STOR {fname}", f, blocksize=16384)
        post_sizes = _parse_ftp_list_sizes(ftp)
        got = post_sizes.get(fname)
        ftp.quit()
        if got != local_size:
            return {
                "console_id": console["id"],
                "console_name": console["name"],
                "ok": False,
                "skipped": False,
                "bytes": got or 0,
                "detail": f"Size mismatch after upload: remote={got} != local={local_size}",
            }
        return {
            "console_id": console["id"],
            "console_name": console["name"],
            "ok": True,
            "skipped": False,
            "bytes": local_size,
            "detail": f"Uploaded & verified ({local_size:,} B)",
        }
    except Exception as e:
        try:
            ftp.close()
        except Exception:
            pass
        return {
            "console_id": console["id"],
            "console_name": console["name"],
            "ok": False,
            "skipped": False,
            "bytes": 0,
            "detail": str(e),
        }


def deploy_3ds_project(
    proj: Dict[str, Any],
    consoles: List[Dict[str, Any]],
    force: bool = False,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    zip_p = Path(proj.get("build", {}).get("zip_3ds_path") or "")
    if not zip_p.is_file():
        raise RuntimeError(f"3DS ZIP not built yet for {proj['id']}")

    # NON-BYPASSABLE SAFETY GATE
    require_bgm = bool(proj.get("theme_3ds", {}).get("bgm_enabled", True))
    _log(f"[SAFETY GATE] Validating {zip_p.name} before FTP push...")
    val = validate_3ds_zip(zip_p, require_bgm=require_bgm)
    if not val["passed"]:
        raise RuntimeError("DEPLOY BLOCKED BY SAFETY GATE: " + "; ".join(val["errors"]))
    _log("[SAFETY GATE] 3DS ZIP PASSED (stereo ch=2, INFO=0x100, decode OK). Pushing in parallel...")

    targets = [c for c in consoles if c.get("platform") == "3ds"]
    if not targets:
        raise RuntimeError("No 3DS consoles selected")

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(targets)) as ex:
        results = list(ex.map(lambda c: _deploy_3ds_single(zip_p, c, force=force), targets))

    for r in results:
        _log(f"  [{r['console_name']}] {'OK' if r['ok'] else 'FAIL'} — {r['detail']}")
    return {"passed": all(r["ok"] for r in results), "results": results, "validation": val}


def _check_sqlite_integrity(db_path: Path) -> Tuple[bool, str]:
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute("PRAGMA integrity_check").fetchall()
        ok = len(rows) == 1 and rows[0][0] == "ok"
        return ok, str(rows)
    finally:
        conn.close()


def register_psv_appdb_local(db_path: Path, theme_id: str, title: str, provider: str = "Handheld Studio") -> Dict[str, Any]:
    """Upserts a customtheme row in PS Vita app.db (tbl_theme) using exact UTF-16-LE BLOB encoding."""
    full_id = f"ux0:customtheme/{theme_id}"
    title_blob = title.encode("utf-16-le")
    prov_blob = provider.encode("utf-16-le")

    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cols = [r[1] for r in cur.execute("PRAGMA table_info(tbl_theme)").fetchall()]
        if "id" not in cols:
            raise RuntimeError("tbl_theme missing expected schema in app.db")
        exists = cur.execute("SELECT 1 FROM tbl_theme WHERE id = ?", (full_id,)).fetchone()
        if exists:
            cur.execute(
                "UPDATE tbl_theme SET titleDefault = ?, providerDefault = ? WHERE id = ?",
                (title_blob, prov_blob, full_id),
            )
            action = "updated"
        else:
            # Copy default structure from an existing row if available, else minimal safe columns
            sample = cur.execute("SELECT * FROM tbl_theme LIMIT 1").fetchone()
            if sample and len(sample) == len(cols):
                row_map = dict(zip(cols, sample))
                row_map["id"] = full_id
                if "packageImageFilePath" in row_map:
                    row_map["packageImageFilePath"] = f"ux0:customtheme/{theme_id}/preview_thumbnail.png"
                if "homePreviewFilePath" in row_map:
                    row_map["homePreviewFilePath"] = f"ux0:customtheme/{theme_id}/preview_page.png"
                if "startPreviewFilePath" in row_map:
                    row_map["startPreviewFilePath"] = f"ux0:customtheme/{theme_id}/preview_lockscreen.png"
                if "contentVer" in row_map:
                    row_map["contentVer"] = 100
                if "size" in row_map:
                    row_map["size"] = 0
                if "type" in row_map:
                    row_map["type"] = 100
                row_map["titleDefault"] = title_blob
                row_map["providerDefault"] = prov_blob
                # Clear localized overrides so titleDefault always displays cleanly
                for c in cols:
                    if (c.startswith("title") or c.startswith("provider")) and c not in ("titleDefault", "providerDefault"):
                        row_map[c] = None
                placeholders = ",".join("?" for _ in cols)
                cur.execute(f"INSERT INTO tbl_theme ({','.join(cols)}) VALUES ({placeholders})", [row_map[c] for c in cols])
            else:
                cur.execute(
                    "INSERT INTO tbl_theme (id, type, contentVer, titleDefault, providerDefault) VALUES (?, 100, 100, ?, ?)",
                    (full_id, title_blob, prov_blob),
                )
            action = "inserted"
        conn.commit()
    finally:
        conn.close()

    ok, detail = _check_sqlite_integrity(db_path)
    if not ok:
        raise RuntimeError(f"SQLite integrity_check FAILED after edit: {detail}")
    return {"action": action, "full_id": full_id, "integrity": detail}


def transactional_register_psv_appdb(
    ftp: ftplib.FTP,
    theme_id: str,
    title: str,
    provider: str = "Handheld Studio",
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    ensure_dirs()

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    ts = time.strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUPS_DIR / f"psv_appdb_{ts}.db"

    ftp.cwd("/ur0:/shell/db")
    _log(f"[app.db] Downloading /ur0:/shell/db/app.db -> backup {backup_path.name}...")
    with open(backup_path, "wb") as f:
        ftp.retrbinary("RETR app.db", f.write, blocksize=PSV_FTP_DB_BLOCKSIZE)

    ok_orig, det_orig = _check_sqlite_integrity(backup_path)
    if not ok_orig:
        raise RuntimeError(f"Downloaded app.db failed integrity_check ({det_orig}); aborting write!")

    with tempfile.TemporaryDirectory(prefix="hts_appdb_") as td:
        work_db = Path(td) / "app.db"
        readback_db = Path(td) / "app_readback.db"
        shutil.copy2(backup_path, work_db)

        reg = register_psv_appdb_local(work_db, theme_id, title, provider)
        expected_size = work_db.stat().st_size
        expected_sha = _sha256_file(work_db)

        _log(f"[app.db] Uploading modified app.db ({expected_size:,} B) with safe 8KB blocksize...")
        with open(work_db, "rb") as f:
            ftp.storbinary("STOR app.db", f, blocksize=PSV_FTP_DB_BLOCKSIZE)

        _log("[app.db] Reading back remote app.db for byte-for-byte SHA-256 verification...")
        with open(readback_db, "wb") as f:
            ftp.retrbinary("RETR app.db", f.write, blocksize=PSV_FTP_DB_BLOCKSIZE)

        got_size = readback_db.stat().st_size
        got_sha = _sha256_file(readback_db)
        ok_rb, det_rb = _check_sqlite_integrity(readback_db)

        if got_size != expected_size or got_sha != expected_sha or not ok_rb:
            _log(
                f"[CRITICAL] app.db readback mismatch! size={got_size}/{expected_size} sha={got_sha[:12]}/{expected_sha[:12]} ok={ok_rb}. Rolling back from backup!"
            )
            with open(backup_path, "rb") as bf:
                ftp.storbinary("STOR app.db", bf, blocksize=PSV_FTP_DB_BLOCKSIZE)
            raise RuntimeError(
                f"app.db readback verification FAILED (rolled back from {backup_path.name})"
            )

    _log(f"[app.db] VERIFIED OK ({reg['action']} {reg['full_id']}, SHA256={expected_sha[:16]}...)")
    return {
        "ok": True,
        "backup": str(backup_path),
        "sha256": expected_sha,
        "bytes": expected_size,
        **reg,
    }


def transactional_register_psv_appdb_batch(
    ftp: ftplib.FTP,
    entries: List[Tuple[str, str, str]],
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Register/update multiple PSV themes in ONE single transactional app.db round-trip.
    Skips writing app.db completely if every theme is already registered with identical metadata!
    """
    ensure_dirs()
    if not entries:
        return {"ok": True, "skipped": True, "detail": "No entries"}

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    ts = time.strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUPS_DIR / f"psv_appdb_{ts}.db"

    ftp.cwd("/ur0:/shell/db")
    _log(f"[app.db] Checking /ur0:/shell/db/app.db for {len(entries)} theme(s)...")
    with open(backup_path, "wb") as f:
        ftp.retrbinary("RETR app.db", f.write, blocksize=PSV_FTP_DB_BLOCKSIZE)

    ok_orig, det_orig = _check_sqlite_integrity(backup_path)
    if not ok_orig:
        raise RuntimeError(f"Downloaded app.db failed integrity_check ({det_orig}); aborting write!")

    # Fast check: are ALL themes already registered with identical UTF-16LE title & provider?
    need_write = False
    conn_chk = sqlite3.connect(str(backup_path))
    try:
        cur = conn_chk.cursor()
        for tid, title, prov in entries:
            full_id = f"ux0:customtheme/{tid}"
            row = cur.execute("SELECT titleDefault, providerDefault FROM tbl_theme WHERE id = ?", (full_id,)).fetchone()
            if not row or row[0] != title.encode("utf-16-le") or row[1] != prov.encode("utf-16-le"):
                need_write = True
                break
    finally:
        conn_chk.close()

    if not need_write:
        backup_path.unlink(missing_ok=True)
        _log(f"[app.db] All {len(entries)} theme(s) already registered cleanly — skipped app.db write (0s, 0 risk)!")
        return {"ok": True, "skipped": True, "count": len(entries)}

    with tempfile.TemporaryDirectory(prefix="hts_appdb_") as td:
        work_db = Path(td) / "app.db"
        readback_db = Path(td) / "app_readback.db"
        shutil.copy2(backup_path, work_db)

        actions: List[str] = []
        for tid, title, prov in entries:
            reg = register_psv_appdb_local(work_db, tid, title, prov)
            actions.append(f"{reg['action']}:{tid}")
        expected_size = work_db.stat().st_size
        expected_sha = _sha256_file(work_db)

        _log(f"[app.db] Uploading single batched app.db ({len(entries)} themes, {expected_size:,} B, 8KB chunks)...")
        with open(work_db, "rb") as f:
            ftp.storbinary("STOR app.db", f, blocksize=PSV_FTP_DB_BLOCKSIZE)

        _log("[app.db] Reading back remote app.db for byte-for-byte SHA-256 verification...")
        with open(readback_db, "wb") as f:
            ftp.retrbinary("RETR app.db", f.write, blocksize=PSV_FTP_DB_BLOCKSIZE)

        got_size = readback_db.stat().st_size
        got_sha = _sha256_file(readback_db)
        ok_rb, det_rb = _check_sqlite_integrity(readback_db)

        if got_size != expected_size or got_sha != expected_sha or not ok_rb:
            _log(
                f"[CRITICAL] app.db readback mismatch! size={got_size}/{expected_size} sha={got_sha[:12]}/{expected_sha[:12]} ok={ok_rb}. Rolling back!"
            )
            with open(backup_path, "rb") as bf:
                ftp.storbinary("STOR app.db", bf, blocksize=PSV_FTP_DB_BLOCKSIZE)
            raise RuntimeError(f"app.db readback verification FAILED (rolled back from {backup_path.name})")

    _log(f"[app.db] VERIFIED OK ({len(entries)} themes batched in 1 write, SHA256={expected_sha[:16]}...)")
    return {"ok": True, "skipped": False, "backup": str(backup_path), "sha256": expected_sha, "count": len(entries)}


def deploy_batch_fleet(
    projects: List[Dict[str, Any]],
    consoles: List[Dict[str, Any]],
    register_db: bool = True,
    force: bool = False,
    log_cb: Optional[Callable[[str], None]] = None,
    prog_cb: Optional[Callable[[int], None]] = None,
) -> Dict[str, Any]:
    """High-speed SHA-256 incremental multi-console batch deployer:
    - Validates all 3DS & PSV artifacts upfront (non-bypassable safety gate).
    - Opens 1 persistent FTP session per console in parallel (all 3DS + all PSV simultaneously).
    - Skips unchanged large files (ZIP / VTV / AT9) via remote size + local SHA-256 manifest,
      while catching same-size edits (e.g. theme.xml color edits).
    - Batches all PSV app.db registrations into ONE single 8KB transactional write (or skips if unchanged).
    """
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    c3_list = [c for c in consoles if c.get("platform") == "3ds"]
    cp_list = [c for c in consoles if c.get("platform") == "psv"]

    # 1. Pre-flight non-bypassable safety gate for all candidate artifacts
    valid_3ds: List[Tuple[Dict[str, Any], Path]] = []
    valid_psv: List[Tuple[Dict[str, Any], Path]] = []
    if c3_list:
        for p in projects:
            zp = Path((p.get("build") or {}).get("zip_3ds_path") or "")
            if not zp.is_file():
                continue
            v = validate_3ds_zip(zp, require_bgm=bool((p.get("theme_3ds") or {}).get("bgm_enabled", True)))
            if not v["passed"]:
                raise RuntimeError(f"3DS SAFETY GATE BLOCKED {zp.name}: " + "; ".join(v["errors"]))
            valid_3ds.append((p, zp))
    if cp_list:
        for p in projects:
            dp = Path((p.get("build") or {}).get("dir_psv_path") or "")
            if not dp.is_dir():
                continue
            v = validate_psv_theme(dp)
            if not v["passed"]:
                raise RuntimeError(f"PSV SAFETY GATE BLOCKED {dp.name}: " + "; ".join(v["errors"]))
            valid_psv.append((p, dp))

    _log(f"[SAFETY GATE] All {len(valid_3ds)} 3DS + {len(valid_psv)} PSV theme(s) PASSED pre-flight check.")
    if prog_cb:
        prog_cb(20)

    with MANIFEST_LOCK:
        manifest = _load_deploy_manifest()

    def _push_3ds_console(console: Dict[str, Any]) -> Dict[str, Any]:
        cid = console["id"]
        cname = console["name"]
        if not valid_3ds:
            return {"console_id": cid, "console_name": cname, "ok": True, "uploaded": 0, "skipped": 0, "bytes": 0}
        ftp = ftplib.FTP()
        uploaded = 0
        skipped = 0
        total_bytes = 0
        new_hashes: Dict[str, str] = {}
        try:
            ftp.connect(console["host"], int(console["port"]), timeout=15)
            ftp.login()
            try:
                ftp.cwd("/Themes")
            except Exception:
                ftp.mkd("/Themes")
                ftp.cwd("/Themes")
            remote_sizes = _parse_ftp_list_sizes(ftp)
            for p, zp in valid_3ds:
                rel = f"3ds/{zp.name}"
                skip, sha = _should_skip_file(cid, rel, zp, remote_sizes.get(zp.name), manifest, force, False)
                if skip:
                    skipped += 1
                    new_hashes[rel] = sha
                    continue
                with open(zp, "rb") as f:
                    ftp.storbinary(f"STOR {zp.name}", f, blocksize=16384)
                uploaded += 1
                total_bytes += zp.stat().st_size
                new_hashes[rel] = sha
                _log(f"  [{cname}] ↑ {zp.name} ({zp.stat().st_size/1024/1024:.2f} MB)")
            if uploaded:
                post_sizes = _parse_ftp_list_sizes(ftp)
                bad = [zp.name for _, zp in valid_3ds if post_sizes.get(zp.name) != zp.stat().st_size]
                if bad:
                    raise RuntimeError(f"Size mismatch on {cname}: {bad[:4]}")
            ftp.quit()
            with MANIFEST_LOCK:
                cur_m = _load_deploy_manifest()
                cur_m.setdefault(cid, {}).update(new_hashes)
                _save_deploy_manifest(cur_m)
            _log(f"[{cname}] DONE: {uploaded} uploaded ({total_bytes/1024/1024:.2f} MB), {skipped} unchanged skipped.")
            return {"console_id": cid, "console_name": cname, "ok": True, "uploaded": uploaded, "skipped": skipped, "bytes": total_bytes}
        except Exception as e:
            try:
                ftp.close()
            except Exception:
                pass
            _log(f"[{cname}] ERROR: {e}")
            return {"console_id": cid, "console_name": cname, "ok": False, "error": str(e)}

    def _push_psv_console(console: Dict[str, Any]) -> Dict[str, Any]:
        cid = console["id"]
        cname = console["name"]
        if not valid_psv:
            return {"console_id": cid, "console_name": cname, "ok": True, "uploaded_files": 0, "skipped_files": 0, "bytes": 0}
        ftp = ftplib.FTP()
        uploaded = 0
        skipped = 0
        total_bytes = 0
        new_hashes: Dict[str, str] = {}
        db_entries: List[Tuple[str, str, str]] = []
        try:
            ftp.connect(console["host"], int(console["port"]), timeout=20)
            ftp.login()
            try:
                ftp.cwd("/ux0:/customtheme")
            except Exception:
                ftp.mkd("/ux0:/customtheme")
                ftp.cwd("/ux0:/customtheme")
            existing_dirs = set(_parse_ftp_names(ftp))

            for p, tdir in valid_psv:
                tid = tdir.name
                if tid not in existing_dirs:
                    ftp.cwd("/ux0:/customtheme")
                    try:
                        ftp.mkd(tid)
                    except Exception:
                        pass
                ftp.cwd(f"/ux0:/customtheme/{tid}")
                remote_sizes = _parse_ftp_list_sizes(ftp)
                local_files = sorted([lf for lf in tdir.iterdir() if lf.is_file()])
                t_up = 0
                t_sk = 0
                for lf in local_files:
                    rel = f"psv/{tid}/{lf.name}"
                    skip, sha = _should_skip_file(cid, rel, lf, remote_sizes.get(lf.name), manifest, force, True)
                    if skip:
                        t_sk += 1
                        skipped += 1
                        new_hashes[rel] = sha
                        continue
                    with open(lf, "rb") as f:
                        ftp.storbinary(f"STOR {lf.name}", f, blocksize=16384)
                    t_up += 1
                    uploaded += 1
                    total_bytes += lf.stat().st_size
                    new_hashes[rel] = sha
                if t_up:
                    post_sizes = _parse_ftp_list_sizes(ftp)
                    bad = [lf.name for lf in local_files if post_sizes.get(lf.name) != lf.stat().st_size]
                    if bad:
                        raise RuntimeError(f"PSV verify mismatch in {tid}: {bad[:4]}")
                    _log(f"  [{cname}] ↑ {tid}: {t_up} updated, {t_sk} unchanged skipped")
                else:
                    _log(f"  [{cname}] = {tid}: all {t_sk} files unchanged (skipped)")
                db_entries.append((tid, p.get("title") or tid, p.get("provider") or "Handheld Studio"))

            db_res = None
            if register_db and db_entries:
                db_res = transactional_register_psv_appdb_batch(ftp, db_entries, log_cb=_log)
            ftp.quit()
            with MANIFEST_LOCK:
                cur_m = _load_deploy_manifest()
                cur_m.setdefault(cid, {}).update(new_hashes)
                _save_deploy_manifest(cur_m)
            _log(f"[{cname}] DONE: {uploaded} files uploaded ({total_bytes/1024/1024:.2f} MB), {skipped} unchanged skipped.")
            return {"console_id": cid, "console_name": cname, "ok": True, "uploaded_files": uploaded, "skipped_files": skipped, "bytes": total_bytes, "appdb": db_res}
        except Exception as e:
            try:
                ftp.close()
            except Exception:
                pass
            _log(f"[{cname}] ERROR: {e}")
            return {"console_id": cid, "console_name": cname, "ok": False, "error": str(e)}

    results: List[Dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(c3_list) + len(cp_list))) as ex:
        futs = [ex.submit(_push_3ds_console, c) for c in c3_list] + [ex.submit(_push_psv_console, c) for c in cp_list]
        for fut in concurrent.futures.as_completed(futs):
            results.append(fut.result())
            if prog_cb:
                prog_cb(min(98, 20 + int((len(results) / max(1, len(futs))) * 78)))
    if prog_cb:
        prog_cb(100)
    return {"passed": all(r.get("ok") for r in results), "consoles": results}


def deploy_psv_project(
    proj: Dict[str, Any],
    console: Dict[str, Any],
    register_db: bool = True,
    force: bool = False,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    tdir = Path(proj.get("build", {}).get("dir_psv_path") or "")
    if not tdir.is_dir():
        raise RuntimeError(f"PS Vita theme not built yet for {proj['id']}")

    # NON-BYPASSABLE SAFETY GATE
    _log(f"[SAFETY GATE] Validating PS Vita theme {tdir.name} before FTP push...")
    val = validate_psv_theme(tdir)
    if not val["passed"]:
        raise RuntimeError("DEPLOY BLOCKED BY SAFETY GATE: " + "; ".join(val["errors"]))
    _log("[SAFETY GATE] PS Vita theme PASSED (VTV1 zlib + indexed PNG + XML + AT9).")

    tid = tdir.name
    ftp = ftplib.FTP()
    ftp.connect(console["host"], int(console["port"]), timeout=20)
    ftp.login()
    try:
        try:
            ftp.cwd(f"/ux0:/customtheme/{tid}")
        except Exception:
            try:
                ftp.cwd("/ux0:/customtheme")
            except Exception:
                ftp.mkd("/ux0:/customtheme")
                ftp.cwd("/ux0:/customtheme")
            ftp.mkd(tid)
            ftp.cwd(f"/ux0:/customtheme/{tid}")

        remote_sizes = _parse_ftp_list_sizes(ftp)
        local_files = sorted([p for p in tdir.iterdir() if p.is_file()])
        uploaded = 0
        skipped = 0
        total_bytes = 0
        for lf in local_files:
            sz = lf.stat().st_size
            if not force and remote_sizes.get(lf.name) == sz:
                skipped += 1
                continue
            with open(lf, "rb") as f:
                ftp.storbinary(f"STOR {lf.name}", f, blocksize=16384)
            uploaded += 1
            total_bytes += sz

        # Verify all files on Vita
        post_sizes = _parse_ftp_list_sizes(ftp)
        mismatches = [
            f"{lf.name}(got={post_sizes.get(lf.name)} exp={lf.stat().st_size})"
            for lf in local_files
            if post_sizes.get(lf.name) != lf.stat().st_size
        ]
        if mismatches:
            raise RuntimeError(f"PSV FTP verification mismatch: {mismatches[:5]}")
        _log(f"PSV upload verified: {uploaded} uploaded ({total_bytes/1024/1024:.2f} MB), {skipped} unchanged.")

        db_res = None
        if register_db:
            db_res = transactional_register_psv_appdb(
                ftp,
                theme_id=tid,
                title=f"{proj.get('title', tid)}",
                provider=proj.get("provider") or "Handheld Studio",
                log_cb=_log,
            )
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()

    return {
        "passed": True,
        "uploaded_files": uploaded,
        "skipped_files": skipped,
        "uploaded_bytes": total_bytes,
        "appdb": db_res,
        "validation": val,
    }
