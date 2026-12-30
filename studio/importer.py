"""Imports existing 3DS (.zip) and PS Vita (*_vta folders) themes from a local directory
into Handheld Theme Studio's canonical project.json library (reference-only,
zero multi-GB duplication).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from .config import DEFAULT_SCRATCH_DIR
from .models import load_project, new_project_dict, save_project, slugify_id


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
        vtvs = sorted(cand.glob("bg_loop*.vtv"))
        if vtvs:
            proj["theme_psv"]["pages"] = [
                {"page": i + 1, "start_sec": round(15.0 + i * 22.0, 1), "label": f"Page {i + 1} ({v.name})"}
                for i, v in enumerate(vtvs)
            ]
        save_project(proj)
        imported.append(pid)

    return {"imported": imported, "skipped": skipped, "count": len(imported)}
