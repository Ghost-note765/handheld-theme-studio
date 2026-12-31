"""Strict Non-Bypassable Pre-Flight Safety Gate for 3DS & PS Vita Themes.

Every 3DS build/push and PSV build/push MUST pass these checks.
Prevents:
- 3DS HOME Menu 2-second hard-freeze caused by Mono (ch=1) or corrupt BCSTM
- 3DS size overflow (> 3,371,008 bytes)
- PSV VTV1 corrupt zlib frames or mismatched offset tables
- PSV theme.xml <MusicUI> crashes or missing start="afterFade" / missing files
- PSV non-indexed (24-bit/32-bit) PNGs that fail to load on LiveArea
"""
from __future__ import annotations

import os
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image

from .config import (
    AT9_HARD_MAX_BYTES,
    BCSTM_ALLOWED_SAMPLE_RATES,
    BCSTM_HARD_MAX_BYTES,
    BCSTM_SAFE_TARGET_BYTES,
    resolve_tools,
    subproc_kwargs,
)


def _check(name: str, ok: bool, detail: str, severity: str = "error") -> Dict[str, Any]:
    return {"name": name, "ok": bool(ok), "detail": detail, "severity": severity}


def parse_bcstm_header(data: bytes) -> Dict[str, Any]:
    if len(data) < 0x60:
        raise ValueError(f"File too small ({len(data)} bytes)")
    magic = data[:4]
    if magic != b"CSTM":
        raise ValueError(f"Bad magic {magic!r}, expected b'CSTM'")
    bom = struct.unpack_from("<H", data, 4)[0]
    endian = "<" if bom == 0xFEFF else ">"
    hdr_size, version, file_size, num_blocks = struct.unpack_from(f"{endian}HIIH", data, 6)

    info_off = info_sz = seek_off = data_off = 0
    for i in range(num_blocks):
        b_id, _pad, b_off, b_sz = struct.unpack_from(f"{endian}HHII", data, 0x14 + i * 12)
        if b_id == 0x4000:
            info_off, info_sz = b_off, b_sz
        elif b_id == 0x4001:
            seek_off = b_off
        elif b_id == 0x4002:
            data_off = b_off

    if info_off == 0 or info_off + 0x40 > len(data):
        raise ValueError("Missing INFO block (0x4000)")
    if data[info_off : info_off + 4] != b"INFO":
        raise ValueError("Corrupt INFO block magic")

    # StreamInfo starts at info_off + 0x20
    s_off = info_off + 0x20
    codec = data[s_off]
    loop_flag = data[s_off + 1]
    channels = data[s_off + 2]
    sample_rate = struct.unpack_from(f"{endian}I", data, s_off + 4)[0]
    loop_start = struct.unpack_from(f"{endian}I", data, s_off + 8)[0]
    loop_end = struct.unpack_from(f"{endian}I", data, s_off + 12)[0]

    # Reference table at info_off + 0x08 (3 references: StreamInfo, TrackInfoTable, ChannelInfoTable)
    track_ref_off = struct.unpack_from(f"{endian}I", data, info_off + 0x10 + 4)[0]
    chan_ref_off = struct.unpack_from(f"{endian}I", data, info_off + 0x18 + 4)[0]

    track_count = 0
    track0_channels: List[int] = []
    if track_ref_off and info_off + 8 + track_ref_off + 4 <= len(data):
        tt_pos = info_off + 8 + track_ref_off
        track_count = struct.unpack_from(f"{endian}I", data, tt_pos)[0]
        if track_count >= 1:
            t0_rel = struct.unpack_from(f"{endian}I", data, tt_pos + 8)[0]
            t0_pos = tt_pos + t0_rel
            if t0_pos + 12 <= len(data):
                ch_tbl_rel = struct.unpack_from(f"{endian}I", data, t0_pos + 8)[0]
                ch_tbl_pos = t0_pos + ch_tbl_rel
                if ch_tbl_pos + 4 <= len(data):
                    n_t0_ch = struct.unpack_from(f"{endian}I", data, ch_tbl_pos)[0]
                    track0_channels = list(data[ch_tbl_pos + 4 : ch_tbl_pos + 4 + n_t0_ch])

    chan_table_count = 0
    if chan_ref_off and info_off + 8 + chan_ref_off + 4 <= len(data):
        chan_table_count = struct.unpack_from(f"{endian}I", data, info_off + 8 + chan_ref_off)[0]

    duration_sec = (loop_end / sample_rate) if sample_rate > 0 else 0.0
    return {
        "file_size": file_size,
        "actual_size": len(data),
        "info_size": info_sz,
        "codec": codec,
        "loop_flag": loop_flag,
        "channels": channels,
        "sample_rate": sample_rate,
        "loop_start": loop_start,
        "loop_end": loop_end,
        "duration_sec": round(duration_sec, 2),
        "track_count": track_count,
        "track0_channels": track0_channels,
        "channel_table_count": chan_table_count,
        "has_seek": seek_off > 0,
        "has_data": data_off > 0,
    }


def validate_3ds_bcstm(bcstm_path: str | Path, run_decode_test: bool = True) -> Dict[str, Any]:
    path = Path(bcstm_path)
    checks: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {}

    if not path.exists():
        checks.append(_check("bcstm_exists", False, f"Missing file: {path}"))
        return {"passed": False, "checks": checks, "meta": meta, "errors": [c["detail"] for c in checks if not c["ok"]]}

    data = path.read_bytes()
    size = len(data)
    checks.append(
        _check(
            "bcstm_hard_size",
            0 < size <= BCSTM_HARD_MAX_BYTES,
            f"{size:,} B (hard max {BCSTM_HARD_MAX_BYTES:,} B)",
        )
    )
    if size > BCSTM_SAFE_TARGET_BYTES:
        checks.append(
            _check(
                "bcstm_safe_margin",
                True,
                f"Above target {BCSTM_SAFE_TARGET_BYTES:,} B but within hard limit",
                severity="warning",
            )
        )

    try:
        meta = parse_bcstm_header(data)
        checks.append(_check("bcstm_header", True, f"CSTM valid, duration {meta['duration_sec']}s"))
    except Exception as e:
        checks.append(_check("bcstm_header", False, f"Header parse failed: {e}"))
        return {"passed": False, "checks": checks, "meta": meta, "errors": [c["detail"] for c in checks if not c["ok"]]}

    # CRITICAL HARDWARE ANTI-FREEZE RULES
    checks.append(
        _check(
            "bcstm_stereo_channels",
            meta["channels"] == 2,
            f"channels={meta['channels']} (MUST be 2; mono causes 2s 3DS HOME hard-freeze!)",
        )
    )
    checks.append(
        _check(
            "bcstm_info_block_size",
            meta["info_size"] == 0x100,
            f"INFO size=0x{meta['info_size']:x} (MUST be 0x100 for standard stereo)",
        )
    )
    checks.append(
        _check(
            "bcstm_track0_stereo",
            meta["track0_channels"] == [0, 1] and meta["channel_table_count"] == 2,
            f"Track[0]={meta['track0_channels']}, ChannelTable={meta['channel_table_count']}",
        )
    )
    checks.append(
        _check(
            "bcstm_codec_adpcm",
            meta["codec"] == 2,
            f"codec={meta['codec']} (MUST be 2 = DSP-ADPCM)",
        )
    )
    checks.append(
        _check(
            "bcstm_standard_sample_rate",
            meta["sample_rate"] in BCSTM_ALLOWED_SAMPLE_RATES,
            f"sample_rate={meta['sample_rate']} Hz (allowed: {BCSTM_ALLOWED_SAMPLE_RATES})",
        )
    )

    if run_decode_test:
        conv = resolve_tools().get("brstm_converter")
        if not conv:
            checks.append(_check("bcstm_roundtrip_decode", False, "brstm_converter not found for decode verification"))
        else:
            with tempfile.TemporaryDirectory(prefix="hts_dec_") as td:
                out_wav = Path(td) / "decoded.wav"
                res = subprocess.run(
                    [conv, str(path), "-o", str(out_wav)],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    **subproc_kwargs(),
                )
                ok = res.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 4096
                wav_ch = None
                if ok:
                    wh = out_wav.read_bytes()[:44]
                    if wh[:4] == b"RIFF" and wh[8:12] == b"WAVE":
                        wav_ch = struct.unpack_from("<H", wh, 22)[0]
                        if wav_ch != 2:
                            ok = False
                checks.append(
                    _check(
                        "bcstm_roundtrip_decode",
                        ok,
                        f"brstm_converter decode rc={res.returncode}, wav_ch={wav_ch}"
                        if ok
                        else f"Decode failed: rc={res.returncode} ch={wav_ch} {res.stderr.strip()[:160]}",
                    )
                )

    errors = [c["detail"] for c in checks if not c["ok"] and c["severity"] == "error"]
    return {"passed": len(errors) == 0, "checks": checks, "meta": meta, "errors": errors}


def validate_3ds_zip(zip_path: str | Path, require_bgm: bool = True) -> Dict[str, Any]:
    zp = Path(zip_path)
    checks: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {"zip_size": 0}

    if not zp.exists():
        checks.append(_check("zip_exists", False, f"Missing 3DS theme zip: {zp}"))
        return {"passed": False, "checks": checks, "meta": meta, "errors": [checks[0]["detail"]]}

    meta["zip_size"] = zp.stat().st_size
    try:
        zf = zipfile.ZipFile(zp, "r")
    except Exception as e:
        checks.append(_check("zip_valid", False, f"Invalid ZIP archive: {e}"))
        return {"passed": False, "checks": checks, "meta": meta, "errors": [checks[0]["detail"]]}

    with zf:
        names = set(zf.namelist())
        checks.append(_check("has_body_lz", "body_LZ.bin" in names, "body_LZ.bin present"))
        checks.append(_check("has_info_smdh", "info.smdh" in names, "info.smdh present"))
        checks.append(_check("has_preview_png", "preview.png" in names, "preview.png present"))

        if "info.smdh" in names:
            smdh_sz = zf.getinfo("info.smdh").file_size
            checks.append(_check("smdh_size", smdh_sz == 14016, f"info.smdh = {smdh_sz} B (expected 14016 B)"))

        if "body_LZ.bin" in names:
            body_sz = zf.getinfo("body_LZ.bin").file_size
            checks.append(_check("body_lz_nonempty", body_sz > 1024, f"body_LZ.bin = {body_sz:,} B"))

        if "preview.png" in names:
            try:
                with zf.open("preview.png") as pf:
                    im = Image.open(pf)
                    im.load()
                    checks.append(
                        _check(
                            "preview_dimensions",
                            im.size[0] >= 400 and im.size[1] >= 240,
                            f"preview.png = {im.size[0]}x{im.size[1]} ({im.mode})",
                        )
                    )
            except Exception as e:
                checks.append(_check("preview_dimensions", False, f"Invalid preview.png: {e}"))

        has_bgm = "bgm.bcstm" in names
        if require_bgm and not has_bgm:
            checks.append(_check("has_bgm_bcstm", False, "bgm.bcstm missing from ZIP"))
        elif has_bgm:
            with tempfile.TemporaryDirectory(prefix="hts_zbcstm_") as td:
                tmp_bcstm = Path(td) / "bgm.bcstm"
                tmp_bcstm.write_bytes(zf.read("bgm.bcstm"))
                bv = validate_3ds_bcstm(tmp_bcstm, run_decode_test=True)
                checks.extend(bv["checks"])
                meta["bgm"] = bv["meta"]

    errors = [c["detail"] for c in checks if not c["ok"] and c["severity"] == "error"]
    return {"passed": len(errors) == 0, "checks": checks, "meta": meta, "errors": errors}


def validate_psv_vtv(vtv_path: str | Path) -> Dict[str, Any]:
    vp = Path(vtv_path)
    if not vp.exists():
        return {"ok": False, "detail": f"Missing {vp.name}", "meta": {}}
    size = vp.stat().st_size
    try:
        with open(vp, "rb") as f:
            hd = f.read(32)
            if len(hd) < 32:
                return {"ok": False, "detail": f"{vp.name}: truncated header", "meta": {}}
            magic, rw, rh, rcnt, rfpsk, rflags, _, _, _ = struct.unpack("<4sHHIIIIII", hd)
            if magic != b"VTV1":
                return {"ok": False, "detail": f"{vp.name}: bad magic {magic!r}", "meta": {}}
            if rw <= 0 or rh <= 0 or rcnt <= 0 or rfpsk <= 0 or rflags != 0:
                return {
                    "ok": False,
                    "detail": f"{vp.name}: invalid header {rw}x{rh} n={rcnt} fpsk={rfpsk} flags={rflags}",
                    "meta": {},
                }
            offs = struct.unpack(f"<{rcnt + 1}I", f.read((rcnt + 1) * 4))
            if offs[-1] != size:
                return {
                    "ok": False,
                    "detail": f"{vp.name}: offset tail {offs[-1]} != file_size {size}",
                    "meta": {},
                }
            max_frame_bytes = 0
            expected_raw = 1024 + rw * rh
            for fi in range(rcnt):
                f.seek(offs[fi])
                chunk = f.read(offs[fi + 1] - offs[fi])
                if len(chunk) < 8:
                    return {"ok": False, "detail": f"{vp.name}: frame {fi} truncated", "meta": {}}
                kind, nbytes = struct.unpack("<II", chunk[:8])
                if kind != 1 or nbytes != len(chunk) - 8:
                    return {"ok": False, "detail": f"{vp.name}: frame {fi} bad framing", "meta": {}}
                dec = zlib.decompress(chunk[8:])
                if len(dec) != expected_raw:
                    return {
                        "ok": False,
                        "detail": f"{vp.name}: frame {fi} decompressed {len(dec)} != {expected_raw}",
                        "meta": {},
                    }
                if len(chunk) > max_frame_bytes:
                    max_frame_bytes = len(chunk)
        return {
            "ok": True,
            "detail": f"{vp.name}: {rcnt}f @ {rfpsk/1000:.1f}fps ({rw}x{rh}, {size/1024:.0f} KB, max {max_frame_bytes/1024:.1f} KB/f)",
            "meta": {
                "file": vp.name,
                "width": rw,
                "height": rh,
                "frames": rcnt,
                "fps": round(rfpsk / 1000.0, 2),
                "size_bytes": size,
                "max_frame_kb": round(max_frame_bytes / 1024.0, 1),
            },
        }
    except Exception as e:
        return {"ok": False, "detail": f"{vp.name}: corrupt ({e})", "meta": {}}


def compute_psv_fluidity(vtv_metas: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not vtv_metas:
        return {"rating": "Unknown", "score": 0, "total_mb": 0.0, "max_frame_kb": 0.0, "pages": 0}
    total_bytes = sum(m["size_bytes"] for m in vtv_metas)
    max_kb = max(m["max_frame_kb"] for m in vtv_metas)
    max_fps = max(m["fps"] for m in vtv_metas)
    max_pixels = max(m["width"] * m["height"] for m in vtv_metas)
    # Empirical PS Vita LiveArea VTA budget (480x272 @ 6fps <= 105KB/f is silky; 320x176 is ultra-silky)
    load = (max_pixels / (480 * 272)) * (max_fps / 6.0) * (max_kb / 85.0)
    if load <= 0.85:
        rating = "Silky"
    elif load <= 1.35:
        rating = "Balanced"
    else:
        rating = "Heavy"
    score = max(5, min(100, int(round(100 - max(0.0, load - 0.5) * 45))))
    return {
        "rating": rating,
        "score": score,
        "total_mb": round(total_bytes / 1024 / 1024, 2),
        "max_frame_kb": round(max_kb, 1),
        "pages": len(vtv_metas),
    }


def validate_psv_theme(theme_dir: str | Path) -> Dict[str, Any]:
    tdir = Path(theme_dir)
    checks: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {"vtvs": [], "fluidity": {}}

    xml_path = tdir / "theme.xml"
    if not xml_path.exists():
        checks.append(_check("theme_xml_exists", False, f"Missing theme.xml in {tdir}"))
        return {"passed": False, "checks": checks, "meta": meta, "errors": [checks[0]["detail"]]}

    xml_text = xml_path.read_text(encoding="utf-8", errors="replace")
    checks.append(
        _check(
            "no_music_ui_tag",
            "<MusicUI" not in xml_text,
            "No unsupported <MusicUI> block (prevents LiveArea crash)",
        )
    )

    try:
        root = ET.fromstring(xml_text)
        checks.append(_check("theme_xml_parse", True, "theme.xml is well-formed XML"))
    except Exception as e:
        checks.append(_check("theme_xml_parse", False, f"XML parse error: {e}"))
        return {"passed": False, "checks": checks, "meta": meta, "errors": [c["detail"] for c in checks if not c["ok"]]}

    # Check referenced files & indexed PNGs
    png_refs: List[str] = []
    for tag in (
        "m_homePreviewFilePath",
        "m_packageImageFilePath",
        "m_startPreviewFilePath",
        "m_filePath",
        "m_thumbnailFilePath",
        "m_imageFilePath",
        "m_noNoticeFilePath",
        "m_newNoticeFilePath",
        "m_iconFilePath",
    ):
        for el in root.iter(tag):
            if el.text and el.text.strip().endswith(".png"):
                png_refs.append(el.text.strip())

    missing_pngs = [f for f in sorted(set(png_refs)) if not (tdir / f).exists()]
    checks.append(
        _check(
            "referenced_pngs_exist",
            len(missing_pngs) == 0,
            f"All {len(set(png_refs))} wallpaper/preview PNGs exist"
            if not missing_pngs
            else f"Missing PNGs: {missing_pngs}",
        )
    )

    non_indexed: List[str] = []
    for fn in sorted(set(png_refs)):
        fp = tdir / fn
        if fp.exists():
            try:
                with Image.open(fp) as im:
                    if im.mode != "P":
                        non_indexed.append(f"{fn}({im.mode})")
            except Exception as e:
                non_indexed.append(f"{fn}(ERR:{e})")
    checks.append(
        _check(
            "pngs_8bit_indexed",
            len(non_indexed) == 0,
            "All wallpaper/preview PNGs are 8-bit indexed (mode=P)"
            if not non_indexed
            else f"Non-indexed PNGs: {non_indexed[:6]}",
        )
    )

    # Check Effects & VTV1 files
    effects = list(root.iter("Effect"))
    checks.append(_check("has_vta_effects", len(effects) > 0, f"{len(effects)} VTA <Effect> page(s)"))
    bad_start = [e.attrib.get("id", "?") for e in effects if e.attrib.get("start") != "afterFade"]
    checks.append(
        _check(
            "effects_start_after_fade",
            len(bad_start) == 0,
            'All <Effect> tags have start="afterFade"'
            if not bad_start
            else f'Missing start="afterFade" on Effect ids: {bad_start}',
        )
    )

    vtv_metas: List[Dict[str, Any]] = []
    for eff in effects:
        vname = eff.attrib.get("image", "")
        if vname.endswith(".vtv"):
            res = validate_psv_vtv(tdir / vname)
            checks.append(_check(f"vtv_{vname}", res["ok"], res["detail"]))
            if res["ok"]:
                vtv_metas.append(res["meta"])

    meta["vtvs"] = vtv_metas
    meta["fluidity"] = compute_psv_fluidity(vtv_metas)

    # Check BGM AT9
    bgm_el = next(root.iter("m_bgmFilePath"), None)
    if bgm_el is not None and bgm_el.text and bgm_el.text.strip():
        at9_path = tdir / bgm_el.text.strip()
        if not at9_path.exists():
            checks.append(_check("bgm_at9_exists", False, f"Missing {at9_path.name}"))
        else:
            sz = at9_path.stat().st_size
            hd = at9_path.read_bytes()[:12]
            ok_riff = hd[:4] == b"RIFF" and hd[8:12] == b"WAVE"
            checks.append(
                _check(
                    "bgm_at9_valid",
                    ok_riff and 0 < sz <= AT9_HARD_MAX_BYTES,
                    f"{at9_path.name}: {sz/1024/1024:.2f} MB (RIFF/WAVE={ok_riff}, max 5.0 MB)",
                )
            )
            meta["bgm_at9_bytes"] = sz

    errors = [c["detail"] for c in checks if not c["ok"] and c["severity"] == "error"]
    return {"passed": len(errors) == 0, "checks": checks, "meta": meta, "errors": errors}
