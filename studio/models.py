"""Handheld Theme Studio — Project & Console data models + JSON persistence."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import CONSOLES_FILE, PROJECTS_DIR, WORKSPACE_DIR, ensure_dirs

PREFS_FILE = WORKSPACE_DIR / "prefs.json"

DEFAULT_PREFS: Dict[str, Any] = {
    "shell_id": "n3dsll_pearl_white",
    "panel_filter_3ds": "tn",
    "panel_filter_psv": "oled",
    "show_hud_3ds": True,
    "show_hud_psv": True,
}

DEFAULT_PALETTE = {
    "dark": "#0c0a1c",
    "mid": "#1b143b",
    "light": "#302266",
    "accent": "#26f7d9",
    "accent_light": "#9effef",
    "accent_dark": "#0e7a6d",
    "close_main": "#a31458",
    "close_light": "#ff3896",
    "text_main": "#ebfffc",
}

DEFAULT_PSV_BUBBLES: Dict[str, Any] = {
    "hue_shift": 0,           # -180 .. +180 deg
    "saturation": 100,        # 0 .. 200 %
    "brightness": 100,        # 40 .. 160 %
    "tint_mode": "hsv",       # hsv | harmonize | gradient | duotone | mono_tint
    "tint_color": "#33ffcc",
    "tint_dark": "#101224",
    "grad_color1": "#38b6ff",
    "grad_color2": "#ff47c2",
    "grad_color3": "#ffe066",
    "grad_use3": False,
    "grad_angle": 135,
    "grad_style": "conic",    # conic | linear | radial
    "ring_style": "none",     # none | glossy | neon | double | pixel
    "notice_shape": "base",   # base | circle | star | heart | diamond | cat
    "page_dot_shape": "base", # base | circle | star | diamond | heart | square
    "bar_color": "#090812",
    "indicator_color": "#33ffcc",
    "notice_font_color": "#ffffff",
    "notice_glow_color": "#33ffcc",
    "notify_bg_color": "#090812",
    "notify_border_color": "#33ffcc",
    "notify_font_color": "#ffffff",
    "custom_icons": {},       # { "notice.png": "/abs/path", ... }
}

DEFAULT_CONSOLES: List[Dict[str, Any]] = [
    {
        "id": "n3dsll",
        "name": "New 3DS LL",
        "platform": "3ds",
        "host": "192.168.1.100",
        "port": 5000,
        "id0_hint": "",
        "enabled": True,
    },
    {
        "id": "psvita",
        "name": "PS Vita (VTA)",
        "platform": "psv",
        "host": "192.168.1.101",
        "port": 1337,
        "enabled": True,
    },
]


def slugify_id(raw: str, prefix: str = "theme") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw.strip()).strip("_").lower()
    if not cleaned:
        cleaned = f"{prefix}_{int(time.time())}"
    if cleaned[0].isdigit():
        # allow leading digits for project ids like 05_monitoring, fine for 3DS & PSV
        pass
    return cleaned[:40]


def make_psv_theme_id(project_id: str) -> str:
    s = re.sub(r"[^a-z0-9_]+", "_", project_id.lower()).strip("_")
    if not s:
        s = "custom_vta"
    if s[0].isdigit():
        s = "t_" + s
    if not s.endswith("_vta"):
        s = s[:28] + "_vta"
    return s[:32]


def new_project_dict(
    project_id: str,
    title: str,
    youtube_url: str = "",
    video_path: str = "",
    audio_path: str = "",
    short_title: str = "",
    provider: str = "Handheld Studio",
    folder: str = "",
) -> Dict[str, Any]:
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    pid = slugify_id(project_id or title)
    st = (short_title or title)[:20]
    return {
        "schema_version": 1,
        "id": pid,
        "title": title or pid,
        "short_title": st,
        "provider": provider,
        "folder": (folder or "").strip(),
        "created_at": now,
        "updated_at": now,
        "imported": False,
        "source": {
            "youtube_url": youtube_url,
            "source_url": youtube_url,
            "cookies_browser": "",
            "video_path": video_path,
            "audio_path": audio_path,
            "duration_sec": 0.0,
            "width": 0,
            "height": 0,
            "is_portrait": False,
            "filmstrip": [],
        },
        "theme_3ds": {
            "enabled": True,
            "zip_name": f"{pid}.zip",
            "mode": "slowscroll",  # single | slowscroll | portrait_hinge
            "hinge_gap_px": 56,
            "portrait_scroll_mode": "slowscroll",  # slowscroll | pagescroll | bouncescroll (when portrait_pages >= 2)
            "portrait_pages": [],  # optional 1..3 cross-hinge pages: [{image_override, time_sec, offset_x, offset_y, zoom}]
            "top_time_sec": 15.0,
            "top_pan_style": "triptych",  # triptych | mirror
            "top_pan_times": [15.0, 37.0, 59.0],
            "bottom_time_sec": 45.0,
            "bottom_mode": "single",  # single | pagescroll | bouncescroll | slowscroll
            "bottom_page_times": [45.0, 67.0, 89.0],
            "preview_dirty": False,
            "top_image_override": "",
            "bottom_image_override": "",
            "top_crop_subtitle": False,
            "bottom_crop_subtitle": False,
            "top_offset_x": 0.0,
            "top_offset_y": 0.0,
            "top_zoom": 1.0,
            "bottom_offset_x": 0.0,
            "bottom_offset_y": 0.0,
            "bottom_zoom": 1.0,
            "palette": dict(DEFAULT_PALETTE),
            "bgm_enabled": True,
            "bgm_start_sec": 0.0,
            "bgm_max_sec": 170.0,
            "bgm_gain_db": -1.5,
        },
        "theme_psv": {
            "enabled": True,
            "theme_id": make_psv_theme_id(pid),
            "resolution": "480x272",  # 480x272 | 320x176
            "fps": 6,                 # 6 | 8
            "clip_frames": 21,        # 3.5s @ 6fps
            "bgm_enabled": True,
            "bgm_gain_db": -6.0,
            "bgm_bitrate_kbps": 96,
            "scroll_effect": "stock",       # stock | random | cube_out | cube_in | cascade | stairs | wave | vortex | scatter | hinge | card | blinds | spin | chomp | shrink | fade | stay_put
            "scroll_ease": "out",           # linear | in | out | inOut | outBack
            "scroll_intensity": 1.0,        # 0.2 .. 2.0
            "motion_depth": "off",          # off | float | turn | both
            "icon_layout": "grid",          # grid | book | sphere | sphereInside
            "app_page_effect": "stock",     # stock | cube_in | shrink
            "bubbles": {**DEFAULT_PSV_BUBBLES, "custom_icons": {}},
            "pages": [
                {"page": i + 1, "start_sec": round(12.0 + i * 24.0, 1), "label": f"Page {i + 1}"}
                for i in range(7)
            ],
        },
        "build": {
            "last_built_at": None,
            "zip_3ds_path": "",
            "dir_psv_path": "",
            "preview_3ds_path": "",
            "hinge_mockup_path": "",
            "validation_3ds": None,
            "validation_psv": None,
        },
    }


def project_dir(project_id: str) -> Path:
    ensure_dirs()
    return PROJECTS_DIR / project_id


def project_json_path(project_id: str) -> Path:
    return project_dir(project_id) / "project.json"


def save_project(proj: Dict[str, Any]) -> Path:
    ensure_dirs()
    proj["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    pdir = project_dir(proj["id"])
    pdir.mkdir(parents=True, exist_ok=True)
    jp = pdir / "project.json"
    tmp = pdir / "project.json.tmp"
    tmp.write_text(json.dumps(proj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(jp)
    return jp


def load_project(project_id: str) -> Optional[Dict[str, Any]]:
    jp = project_json_path(project_id)
    if not jp.exists():
        return None
    return json.loads(jp.read_text(encoding="utf-8"))


def list_projects() -> List[Dict[str, Any]]:
    ensure_dirs()
    out: List[Dict[str, Any]] = []
    for pdir in sorted(PROJECTS_DIR.iterdir()):
        jp = pdir / "project.json"
        if pdir.is_dir() and jp.exists():
            try:
                out.append(json.loads(jp.read_text(encoding="utf-8")))
            except Exception:
                continue
    return out


def load_consoles() -> List[Dict[str, Any]]:
    ensure_dirs()
    if not CONSOLES_FILE.exists():
        save_consoles(DEFAULT_CONSOLES)
        return [dict(c) for c in DEFAULT_CONSOLES]
    return json.loads(CONSOLES_FILE.read_text(encoding="utf-8"))


def save_consoles(consoles: List[Dict[str, Any]]) -> None:
    ensure_dirs()
    tmp = CONSOLES_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(consoles, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CONSOLES_FILE)


def load_prefs() -> Dict[str, Any]:
    ensure_dirs()
    if not PREFS_FILE.exists():
        return dict(DEFAULT_PREFS)
    try:
        data = json.loads(PREFS_FILE.read_text(encoding="utf-8"))
        return {**DEFAULT_PREFS, **(data if isinstance(data, dict) else {})}
    except Exception:
        return dict(DEFAULT_PREFS)


def save_prefs(updates: Dict[str, Any]) -> Dict[str, Any]:
    ensure_dirs()
    cur = load_prefs()
    if isinstance(updates, dict):
        cur.update(updates)
    tmp = PREFS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PREFS_FILE)
    return cur
