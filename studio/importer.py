"""Imports existing 3DS (.zip) and PS Vita (*_vta folders) themes from a local directory
into Handheld Theme Studio's canonical project.json library (reference-only,
zero multi-GB duplication).
"""
from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Any, Dict, List

from .config import DEFAULT_SCRATCH_DIR
from .models import load_project, new_project_dict, save_project, slugify_id


def sync_project_from_built_artifacts(proj: Dict[str, Any], force_palette: bool = False) -> Dict[str, Any]:
    """Read ground-truth 3DS theme.rc (top/bottom frame modes + 9-color UI palette)
    and PS Vita VTV1 headers (real resolution, fps, clip_frames, page count) into project.json.
    """
    build = proj.get("build") or {}
    c3 = proj.setdefault("theme_3ds", {})
    cp = proj.setdefault("theme_psv", {})

    # 1. 3DS ground truth from theme.rc + textures
    prev3 = Path(build.get("preview_3ds_path") or "")
    if prev3.is_file():
        td = prev3.parent
        rc_file = td / "theme.rc"
        if rc_file.is_file():
            rc_txt = rc_file.read_text(encoding="utf-8", errors="ignore")
            m_top = re.search(r"top\.frame\s*=\s*(\w+)", rc_txt)
            m_bot = re.search(r"bottom\.frame\s*=\s*(\w+)", rc_txt)
            if m_top:
                tf = m_top.group(1).lower()
                if tf == "slowscroll" and c3.get("mode") != "portrait_hinge":
                    c3["mode"] = "slowscroll"
                elif tf == "single" and c3.get("mode") == "slowscroll":
                    c3["mode"] = "single"
            if m_bot:
                bf = m_bot.group(1).lower()
                if bf in ("single", "pagescroll", "bouncescroll", "slowscroll"):
                    c3["bottom_mode"] = bf

            # Parse full 9-color UI palette from theme.rc
            pal_map = {
                "dark": ("filecolor.dark", "bottomcornerbuttoncolor.dark"),
                "mid": ("filecolor.main", "bottomcornerbuttoncolor.main"),
                "light": ("filecolor.light", "arrowbuttoncolor.main"),
                "accent": ("cursorcolor.main", "bottomcornerbuttoncolor.light"),
                "accent_light": ("cursorcolor.light", "bottomcornerbuttoncolor.iconmain"),
                "accent_dark": ("cursorcolor.dark",),
                "close_main": ("close.main",),
                "close_light": ("close.light",),
                "text_main": ("open.textmain", "bottomcornerbuttoncolor.icontextmain"),
            }
            cur_pal = c3.get("palette") or {}
            is_default_pal = (cur_pal.get("dark", "").lower() in ("", "#0c0a1c")) and (
                cur_pal.get("accent", "").lower() in ("", "#26f7d9")
            )
            if force_palette or is_default_pal:
                new_pal = dict(cur_pal)
                for pkey, rc_keys in pal_map.items():
                    for rk in rc_keys:
                        m = re.search(rf"{re.escape(rk)}\s*=\s*0x([0-9a-fA-F]{{6}})", rc_txt)
                        if m:
                            new_pal[pkey] = f"#{m.group(1).lower()}"
                            break
                if new_pal:
                    c3["palette"] = new_pal

    # 2. PS Vita ground truth from actual VTV1 headers
    psv_dir = Path(build.get("dir_psv_path") or "")
    if psv_dir.is_dir():
        vtvs = sorted(
            psv_dir.glob("bg_loop*.vtv"),
            key=lambda x: (0 if x.name == "bg_loop.vtv" else int(re.sub(r"\D+", "", x.stem) or "99")),
        )
        if vtvs:
            try:
                with open(vtvs[0], "rb") as vf:
                    hd = vf.read(32)
                    if len(hd) == 32:
                        magic, rw, rh, rcnt, rfpsk, *_ = struct.unpack("<4sHHIIIIII", hd)
                        if magic == b"VTV1" and rw > 0 and rh > 0:
                            cp["resolution"] = f"{rw}x{rh}"
                            cp["fps"] = max(1, int(round(rfpsk / 1000.0)))
                            cp["clip_frames"] = int(rcnt)
            except Exception:
                pass
            cur_pages = cp.get("pages") or []
            if len(cur_pages) != len(vtvs):
                cp["pages"] = [
                    {
                        "page": i + 1,
                        "start_sec": cur_pages[i]["start_sec"] if i < len(cur_pages) else round(15.0 + i * 22.0, 1),
                        "label": f"Page {i + 1} ({v.name})",
                    }
                    for i, v in enumerate(vtvs)
                ]
    return proj


def import_existing_library(source_dir: Path | str | None = None, overwrite: bool = False) -> Dict[str, Any]:
    base = Path(source_dir) if source_dir else DEFAULT_SCRATCH_DIR
    if not base or not base.is_dir():
        return {
            "imported": [],
            "skipped": [],
            "count": 0,
            "note": "No import directory configured (set HTS_IMPORT_DIR or pass source_dir).",
        }

    imported: List[str] = []
    skipped: List[str] = []

    # 1. Scan 3DS theme zips in base/ or base/3ds_themes_v3/ or base/Themes/
    zip_dirs = [base, base / "3ds_themes_v3", base / "Themes"]
    seen_zips: Dict[str, Path] = {}
    for zd in zip_dirs:
        if zd.is_dir():
            for zp in sorted(zd.glob("*.zip")):
                pid = slugify_id(zp.stem)
                seen_zips.setdefault(pid, zp)

    for pid, zp in seen_zips.items():
        if not overwrite and load_project(pid) is not None:
            skipped.append(pid)
            continue
        proj = new_project_dict(
            project_id=pid,
            title=zp.stem.replace("_", " "),
            short_title=zp.stem.replace("_", " ")[:20],
            provider="Handheld Studio",
        )
        proj["imported"] = True
        proj["theme_3ds"]["zip_name"] = zp.name
        proj["build"]["zip_3ds_path"] = str(zp)
        prev = zp.parent / zp.stem / "preview.png"
        if prev.is_file():
            proj["build"]["preview_3ds_path"] = str(prev)
        sync_project_from_built_artifacts(proj, force_palette=True)
        save_project(proj)
        imported.append(pid)

    # 2. Scan standalone PS Vita VTA theme folders (containing theme.xml)
    for cand in sorted(base.iterdir()):
        if not cand.is_dir() or not (cand / "theme.xml").is_file():
            continue
        pid = slugify_id(cand.name)
        if not overwrite and load_project(pid) is not None:
            skipped.append(pid)
            continue
        proj = new_project_dict(
            project_id=pid,
            title=cand.name.replace("_", " "),
            short_title=cand.name.replace("_", " ")[:20],
            provider="Handheld Studio",
        )
        proj["imported"] = True
        proj["theme_3ds"]["enabled"] = False
        proj["theme_psv"]["theme_id"] = cand.name
        proj["build"]["dir_psv_path"] = str(cand)
        sync_project_from_built_artifacts(proj, force_palette=True)
        save_project(proj)
        imported.append(pid)

    return {"imported": imported, "skipped": skipped, "count": len(imported)}
