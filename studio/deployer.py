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
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .config import BACKUPS_DIR, PSV_FTP_DB_BLOCKSIZE, ensure_dirs
from .validator import validate_3ds_zip, validate_psv_theme

THEME_EXTDATA_IDS = {"000002cc", "000002cd", "000002ce"}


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
