"""Local ThreadingHTTPServer REST API & static UI server for Handheld Theme Studio.
Strictly bound to 127.0.0.1 (localhost-only, never exposed to LAN).
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import shutil
import struct
import threading
import time
import traceback
import uuid
import zlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

from PIL import Image, ImageOps

from . import __version__
from .builder_3ds import (
    _crop_subtitle_band,
    _hex_to_rgb,
    _veil_bottom,
    analyze_image_framing,
    build_3ds_theme,
    compose_portrait_hinge_pair,
    compose_slowscroll_panorama,
    fit_with_transform,
)
from .builder_psv import PSV_ICON_SPECS, build_psv_theme, render_psv_bubble_asset
from .config import (
    CACHE_DIR,
    CREDITS,
    DEFAULT_PORT,
    DEFAULT_SCRATCH_DIR,
    PLATFORM_NAME,
    PROJECTS_DIR,
    WEB_DIR,
    active_audio_backend,
    active_media_backend,
    ensure_dirs,
    required_tool_keys,
    resolve_tools,
)
from .deployer import deploy_3ds_project, deploy_psv_project, probe_all_consoles
from .importer import import_existing_library
from .media import (
    download_media_url,
    ensure_media_helper,
    extract_clip_rgba,
    extract_frame,
    generate_filmstrip_and_autopick,
    probe_video,
)
from .models import (
    list_projects,
    load_consoles,
    load_prefs,
    load_project,
    new_project_dict,
    project_dir,
    save_consoles,
    save_prefs,
    save_project,
    slugify_id,
)
from .validator import validate_3ds_zip, validate_psv_theme

JOBS_LOCK = threading.Lock()
JOBS: Dict[str, Dict[str, Any]] = {}


def start_job(kind: str, target_id: str, fn: Callable[[Callable[[str], None], Callable[[int], None]], Any]) -> str:
    jid = uuid.uuid4().hex[:12]
    job = {
        "id": jid,
        "kind": kind,
        "target_id": target_id,
        "status": "running",
        "progress": 5,
        "logs": [f"[{time.strftime('%H:%M:%S')}] Started {kind} ({target_id})"],
        "result": None,
        "error": None,
        "started_at": time.time(),
        "finished_at": None,
    }
    with JOBS_LOCK:
        JOBS[jid] = job

    def log_cb(msg: str) -> None:
        with JOBS_LOCK:
            job["logs"].append(f"[{time.strftime('%H:%M:%S')}] {msg}")
            if len(job["logs"]) > 400:
                job["logs"] = job["logs"][-400:]

    def prog_cb(pct: int) -> None:
        with JOBS_LOCK:
            job["progress"] = max(0, min(100, int(pct)))

    def runner() -> None:
        try:
            res = fn(log_cb, prog_cb)
            with JOBS_LOCK:
                job["status"] = "done"
                job["progress"] = 100
                job["result"] = res
                job["finished_at"] = time.time()
                job["logs"].append(f"[{time.strftime('%H:%M:%S')}] Completed cleanly.")
        except Exception as e:
            with JOBS_LOCK:
                job["status"] = "error"
                job["error"] = str(e)
                job["finished_at"] = time.time()
                job["logs"].append(f"[{time.strftime('%H:%M:%S')}] ERROR: {e}")

    t = threading.Thread(target=runner, daemon=True)
    t.start()
    return jid


def _is_safe_media_path(p: Path) -> bool:
    """Restrict served files strictly to workspace or optional configured import roots."""
    rp = p.resolve()
    allowed_roots = [PROJECTS_DIR.resolve(), CACHE_DIR.resolve()]
    if DEFAULT_SCRATCH_DIR and DEFAULT_SCRATCH_DIR.exists():
        allowed_roots.append(DEFAULT_SCRATCH_DIR.resolve())
    for root in allowed_roots:
        try:
            rp.relative_to(root)
            return True
        except ValueError:
            continue
    return False


class StudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Quiet stdout unless debugging
        if os.environ.get("HTS_DEBUG"):
            super().log_message(format, *args)

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, cache_sec: int = 0) -> None:
        if not path.is_file():
            self._send_json({"error": "File not found"}, 404)
            return
        ctype, _ = mimetypes.guess_type(str(path))
        if not ctype:
            ctype = "application/octet-stream"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if cache_sec > 0:
            self.send_header("Cache-Control", f"public, max-age={cache_sec}")
        else:
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        try:
            if path == "/api/status":
                tools = resolve_tools()
                projs = list_projects()
                consoles = load_consoles()
                self._send_json(
                    {
                        "version": __version__,
                        "platform": PLATFORM_NAME,
                        "media_backend": active_media_backend(tools),
                        "audio_backend": active_audio_backend(tools),
                        "required_tools": required_tool_keys(tools),
                        "tools": tools,
                        "projects_count": len(projs),
                        "consoles_count": len(consoles),
                        "credits": CREDITS,
                    }
                )
                return

            if path == "/api/projects":
                self._send_json({"projects": list_projects()})
                return

            if path.startswith("/api/projects/"):
                parts = path.strip("/").split("/")
                pid = parts[2]
                proj = load_project(pid)
                if not proj:
                    self._send_json({"error": f"Project {pid} not found"}, 404)
                    return
                if len(parts) == 3:
                    # Auto-probe video duration/dimensions once if missing so timeline sliders match exact length
                    vp_str = (proj.get("source") or {}).get("video_path") or ""
                    if vp_str and not proj["source"].get("duration_sec") and Path(vp_str).is_file():
                        try:
                            pmeta = probe_video(vp_str)
                            proj["source"].update(pmeta)
                            save_project(proj)
                        except Exception:
                            pass
                    self._send_json({"project": proj})
                    return
                if len(parts) == 4 and parts[3] == "audio":
                    ap = Path(proj["source"].get("audio_path") or proj["source"].get("video_path") or "")
                    if not ap.is_file():
                        self._send_json({"error": "No audio source available"}, 404)
                        return
                    self._send_file(ap, cache_sec=300)
                    return

                if len(parts) == 4 and parts[3] == "video":
                    vp = Path(proj["source"].get("video_path") or "")
                    if not vp.is_file():
                        self._send_json({"error": "No source video"}, 404)
                        return
                    total = vp.stat().st_size
                    rng = self.headers.get("Range")
                    start, end = 0, total - 1
                    status = 200
                    if rng and rng.startswith("bytes="):
                        spec = rng.replace("bytes=", "").split(",")[0].strip()
                        s_str, e_str = (spec.split("-", 1) + [""])[:2]
                        if s_str:
                            start = max(0, int(s_str))
                        if e_str:
                            end = min(total - 1, int(e_str))
                        elif start > 0:
                            end = min(total - 1, start + 2 * 1024 * 1024 - 1)
                        status = 206
                    length = max(0, end - start + 1)
                    self.send_response(status)
                    self.send_header("Content-Type", "video/mp4")
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Length", str(length))
                    if status == 206:
                        self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                    self.send_header("Cache-Control", "public, max-age=3600")
                    self.end_headers()
                    with open(vp, "rb") as vf:
                        vf.seek(start)
                        rem = length
                        while rem > 0:
                            chunk = vf.read(min(131072, rem))
                            if not chunk:
                                break
                            try:
                                self.wfile.write(chunk)
                            except (BrokenPipeError, ConnectionResetError):
                                break
                            rem -= len(chunk)
                    return

                if len(parts) == 4 and parts[3] == "psv_bubble":
                    fname = (qs.get("name", ["notice.png"])[0] or "notice.png").strip()
                    if fname not in PSV_ICON_SPECS:
                        self._send_json({"error": f"Unknown PSV bubble slot: {fname}"}, 400)
                        return
                    bcfg = dict((proj.get("theme_psv") or {}).get("bubbles") or {})
                    if "hue" in qs:
                        bcfg["hue_shift"] = float(qs["hue"][0])
                    if "sat" in qs:
                        bcfg["saturation"] = float(qs["sat"][0])
                    if "bri" in qs:
                        bcfg["brightness"] = float(qs["bri"][0])
                    if "mode" in qs:
                        bcfg["tint_mode"] = qs["mode"][0]
                    if "tint" in qs:
                        bcfg["tint_color"] = qs["tint"][0]
                    if "dark" in qs:
                        bcfg["tint_dark"] = qs["dark"][0]
                    if "ring" in qs:
                        bcfg["ring_style"] = qs["ring"][0]
                    if "nshape" in qs:
                        bcfg["notice_shape"] = qs["nshape"][0]
                    if "dshape" in qs:
                        bcfg["page_dot_shape"] = qs["dshape"][0]
                    if "ind" in qs:
                        bcfg["indicator_color"] = qs["ind"][0]
                    if "nglow" in qs:
                        bcfg["notice_glow_color"] = qs["nglow"][0]
                    if "g1" in qs:
                        bcfg["grad_color1"] = qs["g1"][0]
                    if "g2" in qs:
                        bcfg["grad_color2"] = qs["g2"][0]
                    if "g3" in qs:
                        bcfg["grad_color3"] = qs["g3"][0]
                    if "gu3" in qs:
                        bcfg["grad_use3"] = qs["gu3"][0] in ("1", "true", "yes")
                    if "gang" in qs:
                        bcfg["grad_angle"] = float(qs["gang"][0])
                    if "gstyle" in qs:
                        bcfg["grad_style"] = qs["gstyle"][0]

                    cust_map = bcfg.get("custom_icons") or {}
                    cust_p = Path(cust_map.get(fname) or "") if cust_map.get(fname) else None
                    cust_sig = f"{cust_p}:{cust_p.stat().st_mtime_ns}" if (cust_p and cust_p.is_file()) else "base"
                    ckey = hashlib.md5(
                        f"{fname}:{cust_sig}:{bcfg.get('hue_shift',0)}:{bcfg.get('saturation',100)}:{bcfg.get('brightness',100)}:"
                        f"{bcfg.get('tint_mode','hsv')}:{bcfg.get('tint_color','')}:{bcfg.get('tint_dark','')}:"
                        f"{bcfg.get('ring_style','none')}:{bcfg.get('notice_shape','base')}:{bcfg.get('page_dot_shape','base')}:"
                        f"{bcfg.get('indicator_color','')}:{bcfg.get('notice_glow_color','')}:"
                        f"{bcfg.get('grad_color1','')}:{bcfg.get('grad_color2','')}:{bcfg.get('grad_color3','')}:"
                        f"{bcfg.get('grad_use3',False)}:{bcfg.get('grad_angle',135)}:{bcfg.get('grad_style','conic')}".encode()
                    ).hexdigest()
                    out_png = CACHE_DIR / f"psvb_{ckey}.png"
                    if not out_png.exists():
                        im = render_psv_bubble_asset(fname, bcfg)
                        im.save(out_png, "PNG")
                    self._send_file(out_png, cache_sec=300)
                    return

                if len(parts) == 4 and parts[3] == "clip_preview":
                    start_sec = max(0.0, float(qs.get("start", ["15"])[0]))
                    dur_sec = max(0.8, min(8.0, float(qs.get("dur", ["3.5"])[0])))
                    fps = max(2.0, min(10.0, float(qs.get("fps", ["6"])[0])))
                    res_str = qs.get("res", ["480x272"])[0]
                    vp = Path(proj["source"].get("video_path") or "")
                    if not vp.is_file():
                        self._send_json({"error": "No source video for clip preview"}, 404)
                        return
                    w, h = (320, 176) if res_str == "320x176" else ((360, 204) if res_str == "400x224" else (360, 204))
                    n_frames = max(6, min(48, int(round(dur_sec * fps))))
                    ckey = hashlib.md5(f"{vp}:{start_sec:.2f}:{dur_sec:.2f}:{fps:.1f}:{w}x{h}".encode()).hexdigest()
                    gif_out = CACHE_DIR / f"clip_{ckey}.gif"
                    if not gif_out.exists():
                        import numpy as np
                        import tempfile

                        with tempfile.TemporaryDirectory(prefix="hts_cprev_") as td:
                            raw_rgba = Path(td) / "clip.rgba"
                            written = extract_clip_rgba(vp, start_sec, n_frames, fps, w, h, raw_rgba)
                            if written <= 0:
                                self._send_json({"error": "Failed to extract frames"}, 500)
                                return
                            arr = np.fromfile(raw_rgba, dtype=np.uint8).reshape(written, h, w, 4)[:, :, :, :3]
                            frames_rgb = [Image.fromarray(arr[i]) for i in range(written)]
                            # Match VTV1 256-color global palette
                            s_idx = np.linspace(0, len(frames_rgb) - 1, min(6, len(frames_rgb)), dtype=int)
                            mos = Image.new("RGB", (w * len(s_idx), h))
                            for k, si in enumerate(s_idx):
                                mos.paste(frames_rgb[int(si)], (k * w, 0))
                            pal_im = mos.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
                            q_frames = [im.quantize(palette=pal_im, dither=Image.Dither.NONE) for im in frames_rgb]
                            dur_ms = max(40, int(round(1000.0 / fps)))
                            q_frames[0].save(
                                gif_out,
                                format="GIF",
                                save_all=True,
                                append_images=q_frames[1:],
                                duration=dur_ms,
                                loop=0,
                                disposal=2,
                            )
                    self._send_file(gif_out, cache_sec=300)
                    return

                if len(parts) == 4 and parts[3] == "portrait_pair":
                    part = (qs.get("part", ["top"])[0] or "top").lower()
                    page_idx = max(0, min(2, int(qs.get("page", ["0"])[0] or "0")))
                    hinge = max(32, min(110, int(qs.get("hinge", ["66"])[0])))
                    ox = float(qs.get("ox", ["0"])[0])
                    oy = float(qs.get("oy", ["0"])[0])
                    zm = float(qs.get("zoom", ["1"])[0])
                    t_sec = max(0.0, float(qs.get("t", ["15"])[0]))
                    crop_sub = qs.get("crop_sub", ["0"])[0] in ("1", "true", "yes")
                    sim = qs.get("sim", ["1"])[0] in ("1", "true", "yes")
                    dark_hex = qs.get("dark", [proj.get("theme_3ds", {}).get("palette", {}).get("dark", "#0c0a1c")])[0]
                    acc_hex = qs.get("accent", [proj.get("theme_3ds", {}).get("palette", {}).get("accent", "#26f7d9")])[0]

                    c3 = proj.get("theme_3ds") or {}
                    p_pages = c3.get("portrait_pages") or []
                    p_ov_str = ""
                    if isinstance(p_pages, list) and page_idx < len(p_pages) and isinstance(p_pages[page_idx], dict):
                        p_ov_str = (p_pages[page_idx].get("image_override") or "").strip()
                    if not p_ov_str and page_idx == 0:
                        p_ov_str = (c3.get("top_image_override") or "").strip()
                    ov = Path(p_ov_str) if p_ov_str else Path("")
                    vp = Path(proj["source"].get("video_path") or "")
                    prev3 = Path((proj.get("build") or {}).get("preview_3ds_path") or "")
                    src_im = None
                    src_tag = ""
                    if ov.is_file():
                        with Image.open(ov) as f_im:
                            src_im = f_im.convert("RGB")
                        src_tag = f"ov:{ov}:{ov.stat().st_mtime_ns}"
                    elif vp.is_file():
                        rk = hashlib.md5(f"{vp}:{t_sec:.2f}:960x540".encode()).hexdigest()
                        rp = CACHE_DIR / f"frame_{rk}.png"
                        if not rp.exists():
                            extract_frame(vp, t_sec, rp, 960, 540)
                        with Image.open(rp) as f_im:
                            src_im = f_im.convert("RGB")
                        src_tag = f"vid:{vp}:{t_sec:.2f}"
                    elif (c3.get("top_image_override") or "").strip() and Path(c3["top_image_override"]).is_file():
                        ov0 = Path(c3["top_image_override"])
                        with Image.open(ov0) as f_im:
                            src_im = f_im.convert("RGB")
                        src_tag = f"ov0:{ov0}:{ov0.stat().st_mtime_ns}"
                    elif prev3.is_file():
                        # Fallback stitch of existing top+bottom if no uncut original
                        tp = prev3.parent / "top.png"
                        bp = prev3.parent / "bottom.png"
                        if tp.is_file() and bp.is_file():
                            with Image.open(tp) as ti, Image.open(bp) as bi:
                                tr = ti.convert("RGB").crop((0, 0, min(400, ti.width), min(240, ti.height)))
                                br = bi.convert("RGB").crop((0, 0, min(320, bi.width), min(240, bi.height)))
                                src_im = Image.new("RGB", (400, 480), _hex_to_rgb(dark_hex))
                                src_im.paste(tr, (0, 0))
                                src_im.paste(br, (40, 240))
                            src_tag = f"stitched:{tp.stat().st_mtime_ns}:{bp.stat().st_mtime_ns}"
                        else:
                            with Image.open(prev3) as f_im:
                                src_im = f_im.convert("RGB")
                            src_tag = f"prev:{prev3.stat().st_mtime_ns}"

                    if src_im is None:
                        self._send_json({"error": "No portrait source available"}, 404)
                        return

                    pkey = hashlib.md5(
                        f"{src_tag}:{part}:{hinge}:{ox:.1f}:{oy:.1f}:{zm:.2f}:{crop_sub}:{sim}:{dark_hex}:{acc_hex}".encode()
                    ).hexdigest()
                    out_png = CACHE_DIR / f"ph_{pkey}.png"
                    if not out_png.exists():
                        import numpy as np

                        if crop_sub:
                            src_im = _crop_subtitle_band(src_im)
                        top_412, bot_320 = compose_portrait_hinge_pair(
                            src_im, hinge, ox, oy, zm, _hex_to_rgb(acc_hex), _hex_to_rgb(dark_hex)
                        )
                        im_out = top_412.crop((0, 0, 400, 240)) if part != "bot" else _veil_bottom(bot_320, _hex_to_rgb(dark_hex), _hex_to_rgb(acc_hex), alpha=0.14)
                        if sim:
                            arr = np.asarray(im_out, dtype=np.uint8).copy()
                            arr[:, :, 0] = (arr[:, :, 0] & 0xF8) | (arr[:, :, 0] >> 5)
                            arr[:, :, 1] = (arr[:, :, 1] & 0xFC) | (arr[:, :, 1] >> 6)
                            arr[:, :, 2] = (arr[:, :, 2] & 0xF8) | (arr[:, :, 2] >> 5)
                            im_out = Image.fromarray(arr)
                        im_out.save(out_png, "PNG")
                    self._send_file(out_png, cache_sec=300)
                    return

                if len(parts) == 4 and parts[3] == "slowscroll_preview":
                    t0 = max(0.0, float(qs.get("t0", ["15"])[0]))
                    t1 = max(0.0, float(qs.get("t1", ["37"])[0]))
                    t2 = max(0.0, float(qs.get("t2", ["59"])[0]))
                    style = (qs.get("style", ["triptych"])[0] or "triptych").lower()
                    crop_sub = qs.get("crop_sub", ["0"])[0] in ("1", "true", "yes")
                    sim = qs.get("sim", ["1"])[0] in ("1", "true", "yes")
                    ox = float(qs.get("ox", ["0"])[0])
                    oy = float(qs.get("oy", ["0"])[0])
                    zm = float(qs.get("zoom", ["1"])[0])
                    dark_hex = qs.get("dark", [proj.get("theme_3ds", {}).get("palette", {}).get("dark", "#0c0a1c")])[0]
                    vp = Path(proj["source"].get("video_path") or "")
                    if not vp.is_file():
                        self._send_json({"error": "No source video for slowscroll preview"}, 404)
                        return
                    pkey = hashlib.md5(
                        f"{vp}:{t0:.2f}:{t1:.2f}:{t2:.2f}:{style}:{crop_sub}:{sim}:{ox:.1f}:{oy:.1f}:{zm:.2f}:{dark_hex}".encode()
                    ).hexdigest()
                    pan_png = CACHE_DIR / f"pan_{pkey}.png"
                    if not pan_png.exists():
                        import numpy as np

                        times = [t0] if style == "mirror" else [t0, t1, t2]
                        ims: List[Image.Image] = []
                        for ts in times:
                            rk = hashlib.md5(f"{vp}:{ts:.2f}:960x540".encode()).hexdigest()
                            rp = CACHE_DIR / f"frame_{rk}.png"
                            if not rp.exists():
                                extract_frame(vp, ts, rp, 960, 540)
                            with Image.open(rp) as f_im:
                                im = f_im.convert("RGB")
                            if crop_sub:
                                im = _crop_subtitle_band(im)
                            ims.append(im)
                        pan = compose_slowscroll_panorama(
                            ims,
                            style=style,
                            feather_px=48,
                            dark_rgb=_hex_to_rgb(dark_hex),
                            offset_x=ox,
                            offset_y=oy,
                            zoom=zm,
                        )
                        if sim:
                            arr = np.asarray(pan, dtype=np.uint8).copy()
                            arr[:, :, 0] = (arr[:, :, 0] & 0xF8) | (arr[:, :, 0] >> 5)
                            arr[:, :, 1] = (arr[:, :, 1] & 0xFC) | (arr[:, :, 1] >> 6)
                            arr[:, :, 2] = (arr[:, :, 2] & 0xF8) | (arr[:, :, 2] >> 5)
                            pan = Image.fromarray(arr)
                        pan.save(pan_png, "PNG")
                    self._send_file(pan_png, cache_sec=300)
                    return

                if len(parts) == 4 and parts[3] == "frame":
                    t_sec = float(qs.get("t", ["10"])[0])
                    max_w = int(qs.get("w", ["480"])[0])
                    max_h = int(qs.get("h", ["272"])[0])
                    sim = (qs.get("sim", ["raw"])[0] or "raw").lower()
                    crop_sub = qs.get("crop_sub", ["0"])[0] in ("1", "true", "yes")
                    ox = float(qs.get("ox", ["0"])[0])
                    oy = float(qs.get("oy", ["0"])[0])
                    zm = float(qs.get("zoom", ["1"])[0])
                    res_str = qs.get("res", ["480x272"])[0]
                    dark_hex = qs.get("dark", [proj.get("theme_3ds", {}).get("palette", {}).get("dark", "#0c0a1c")])[0]
                    acc_hex = qs.get("accent", [proj.get("theme_3ds", {}).get("palette", {}).get("accent", "#26f7d9")])[0]

                    vp = Path(proj["source"].get("video_path") or "")
                    raw_png = None
                    src_tag = ""
                    if vp.is_file():
                        raw_key = hashlib.md5(f"{vp}:{t_sec:.2f}:960x540".encode()).hexdigest()
                        raw_png = CACHE_DIR / f"frame_{raw_key}.png"
                        if not raw_png.exists():
                            extract_frame(vp, t_sec, raw_png, 960, 540)
                        src_tag = f"{vp}:{t_sec:.2f}"
                    else:
                        # Static-image 3DS project fallback (supports live X/Y/Zoom framing without video!)
                        c3 = proj.get("theme_3ds") or {}
                        ov = Path((c3.get("bottom_image_override") if sim == "3ds_bot" else c3.get("top_image_override")) or "")
                        prev3 = Path((proj.get("build") or {}).get("preview_3ds_path") or "")
                        cand = prev3.parent / ("bottom.png" if sim == "3ds_bot" else "top.png") if prev3.is_file() else None
                        if ov.is_file():
                            raw_png = ov
                        elif cand and cand.is_file():
                            raw_png = cand
                        elif prev3.is_file():
                            raw_png = prev3
                        if not raw_png or not raw_png.is_file():
                            self._send_json({"error": "No source video or image for frame preview"}, 404)
                            return
                        src_tag = f"{raw_png}:{raw_png.stat().st_mtime_ns}"

                    if sim == "raw" and not crop_sub and ox == 0.0 and oy == 0.0 and zm == 1.0:
                        if vp.is_file():
                            key = hashlib.md5(f"{vp}:{t_sec:.2f}:{max_w}x{max_h}".encode()).hexdigest()
                            out_png = CACHE_DIR / f"frame_{key}.png"
                            if not out_png.exists():
                                extract_frame(vp, t_sec, out_png, max_w, max_h)
                            self._send_file(out_png, cache_sec=3600)
                        else:
                            self._send_file(raw_png, cache_sec=300)
                        return

                    sim_key = hashlib.md5(
                        f"{src_tag}:{sim}:{crop_sub}:{ox:.1f}:{oy:.1f}:{zm:.2f}:{res_str}:{dark_hex}:{acc_hex}".encode()
                    ).hexdigest()
                    sim_png = CACHE_DIR / f"sim_{sim_key}.png"
                    if not sim_png.exists():
                        import numpy as np

                        with Image.open(raw_png) as src_im:
                            im = src_im.convert("RGB")
                        if raw_png.name == "top.png" and im.size == (512, 256):
                            im = im.crop((0, 0, 400, 240))
                        elif raw_png.name == "top.png" and im.size == (1024, 256):
                            im = im.crop((0, 0, 1008, 240))
                        elif raw_png.name == "bottom.png" and im.size == (512, 256):
                            im = im.crop((0, 0, 320, 240))
                        elif raw_png.name == "preview.png" and im.height >= 480:
                            im = im.crop((40, 240, 360, 480)) if sim == "3ds_bot" else im.crop((0, 0, 400, 240))
                        if crop_sub:
                            im = _crop_subtitle_band(im)

                        if sim == "3ds_top":
                            im = fit_with_transform(im, 400, 240, ox, oy, zm, _hex_to_rgb(dark_hex))
                            # Exact 3DS body_LZ.bin RGB565 quantization simulation
                            arr = np.asarray(im, dtype=np.uint8).copy()
                            arr[:, :, 0] = (arr[:, :, 0] & 0xF8) | (arr[:, :, 0] >> 5)
                            arr[:, :, 1] = (arr[:, :, 1] & 0xFC) | (arr[:, :, 1] >> 6)
                            arr[:, :, 2] = (arr[:, :, 2] & 0xF8) | (arr[:, :, 2] >> 5)
                            im = Image.fromarray(arr)
                        elif sim == "3ds_bot":
                            im = fit_with_transform(im, 320, 240, ox, oy, zm, _hex_to_rgb(dark_hex))
                            if vp.is_file():
                                im = _veil_bottom(im, _hex_to_rgb(dark_hex), _hex_to_rgb(acc_hex))
                            arr = np.asarray(im, dtype=np.uint8).copy()
                            arr[:, :, 0] = (arr[:, :, 0] & 0xF8) | (arr[:, :, 0] >> 5)
                            arr[:, :, 1] = (arr[:, :, 1] & 0xFC) | (arr[:, :, 1] >> 6)
                            arr[:, :, 2] = (arr[:, :, 2] & 0xF8) | (arr[:, :, 2] >> 5)
                            im = Image.fromarray(arr)
                        elif sim == "psv_vtv":
                            vw, vh = (320, 176) if res_str == "320x176" else ((400, 224) if res_str == "400x224" else (480, 272))
                            im = ImageOps.fit(im, (vw, vh), method=Image.Resampling.LANCZOS)
                            # Exact VTV1 256-color MedianCut palette quantization (no dither)
                            im = im.quantize(
                                colors=256,
                                method=Image.Quantize.MEDIANCUT,
                                dither=Image.Dither.NONE,
                            ).convert("RGB")
                        else:
                            im.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)

                        im.save(sim_png, "PNG")
                    self._send_file(sim_png, cache_sec=3600)
                    return
                if len(parts) == 4 and parts[3] == "preview":
                    kind = (qs.get("kind", ["3ds"])[0] or "3ds").strip()
                    build = proj.get("build") or {}
                    prev3 = Path(build["preview_3ds_path"]) if build.get("preview_3ds_path") else None
                    hinge3 = Path(build["hinge_mockup_path"]) if build.get("hinge_mockup_path") else None
                    psv_dir = Path(build["dir_psv_path"]) if build.get("dir_psv_path") else None

                    if kind in ("3ds_top", "3ds_top_pan", "3ds_bot", "3ds_bot_pan", "3ds_bot_p0", "3ds_bot_p1", "3ds_bot_p2"):
                        # Serve actual built 3DS top (400x240 or 1008x240 pan) or bottom (320x240 / PageScroll 3-frame p0..p2 / 960..1008 pan)
                        is_bot_kind = kind.startswith("3ds_bot")
                        src_img = None
                        if prev3 and prev3.is_file():
                            cand = prev3.parent / ("bottom.png" if is_bot_kind else "top.png")
                            src_img = cand if cand.is_file() else prev3
                        if not src_img or not src_img.is_file():
                            self._send_json({"error": "Built 3DS texture not available"}, 404)
                            return
                        ckey = hashlib.md5(f"{src_img}:{src_img.stat().st_mtime_ns}:{kind}".encode()).hexdigest()
                        out_png = CACHE_DIR / f"built_{ckey}.png"
                        if not out_png.exists():
                            with Image.open(src_img) as im:
                                rgb = im.convert("RGB")
                                if src_img.name == "preview.png" and rgb.height >= 480:
                                    crop = rgb.crop((40, 240, 360, 480)) if is_bot_kind else rgb.crop((0, 0, 400, 240))
                                elif kind == "3ds_top_pan":
                                    pan_w = 1008 if rgb.width >= 1008 else min(400, rgb.width)
                                    crop = rgb.crop((0, 0, pan_w, min(240, rgb.height)))
                                elif kind == "3ds_top":
                                    crop = rgb.crop((0, 0, min(400, rgb.width), min(240, rgb.height)))
                                elif kind == "3ds_bot_pan":
                                    bw = 1008 if rgb.width >= 1008 else (960 if rgb.width >= 960 else min(320, rgb.width))
                                    crop = rgb.crop((0, 0, bw, min(240, rgb.height)))
                                elif kind in ("3ds_bot_p0", "3ds_bot_p1", "3ds_bot_p2"):
                                    pidx = int(kind[-1])
                                    x0 = pidx * 320
                                    if x0 + 320 <= rgb.width:
                                        crop = rgb.crop((x0, 0, x0 + 320, min(240, rgb.height)))
                                    else:
                                        crop = rgb.crop((0, 0, min(320, rgb.width), min(240, rgb.height)))
                                else:
                                    crop = rgb.crop((0, 0, min(320, rgb.width), min(240, rgb.height)))
                                crop.save(out_png, "PNG")
                        self._send_file(out_png, cache_sec=30)
                        return

                    fp: Optional[Path] = None
                    if kind == "hinge":
                        fp = hinge3 if (hinge3 and hinge3.is_file()) else prev3
                    elif kind == "3ds":
                        fp = prev3
                    elif kind == "psv_lock" and psv_dir and psv_dir.is_dir():
                        fp = psv_dir / "preview_lockscreen.png"
                    elif psv_dir and psv_dir.is_dir():
                        m_anim = re.fullmatch(r"psv_anim(\d{1,2})", kind)
                        if m_anim:
                            pnum = int(m_anim.group(1))
                            vtv_name = "bg_loop.vtv" if pnum == 1 else f"bg_loop{pnum}.vtv"
                            vtv_p = psv_dir / vtv_name
                            if not vtv_p.is_file():
                                self._send_json({"error": f"{vtv_name} not found"}, 404)
                                return
                            ckey = hashlib.md5(f"{vtv_p}:{vtv_p.stat().st_mtime_ns}:gif360".encode()).hexdigest()
                            gif_out = CACHE_DIR / f"vtv_{ckey}.gif"
                            if not gif_out.exists():
                                with open(vtv_p, "rb") as vf:
                                    hd = vf.read(32)
                                    magic, rw, rh, rcnt, rfpsk, _, _, _, _ = struct.unpack("<4sHHIIIIII", hd)
                                    if magic != b"VTV1" or rcnt <= 0:
                                        self._send_json({"error": "Invalid VTV1 file"}, 500)
                                        return
                                    offs = struct.unpack(f"<{rcnt + 1}I", vf.read((rcnt + 1) * 4))
                                    frames: List[Image.Image] = []
                                    for fi in range(rcnt):
                                        vf.seek(offs[fi])
                                        chunk = vf.read(offs[fi + 1] - offs[fi])
                                        dec = zlib.decompress(chunk[8:])
                                        pal_rgba = dec[:1024]
                                        pix = dec[1024 : 1024 + rw * rh]
                                        im = Image.frombytes("P", (rw, rh), pix)
                                        pal_rgb = []
                                        for c in range(256):
                                            pal_rgb.extend((pal_rgba[4 * c], pal_rgba[4 * c + 1], pal_rgba[4 * c + 2]))
                                        im.putpalette(pal_rgb)
                                        if rw > 360:
                                            im = im.resize((360, int(round(rh * 360 / rw))), Image.Resampling.NEAREST)
                                        frames.append(im)
                                fps = max(1.0, rfpsk / 1000.0)
                                dur_ms = max(40, int(round(1000.0 / fps)))
                                frames[0].save(
                                    gif_out,
                                    format="GIF",
                                    save_all=True,
                                    append_images=frames[1:],
                                    duration=dur_ms,
                                    loop=0,
                                    disposal=2,
                                )
                            self._send_file(gif_out, cache_sec=300)
                            return
                        m_p = re.fullmatch(r"psv_p(\d{1,2})", kind)
                        if m_p:
                            pnum = int(m_p.group(1))
                            c1 = psv_dir / f"bg{pnum}t.png"
                            c2 = psv_dir / f"bg{pnum}.png"
                            fp = c1 if c1.is_file() else c2

                    if fp and fp.is_file() and fp.suffix.lower() in (".png", ".jpg", ".jpeg"):
                        self._send_file(fp, cache_sec=10)
                    else:
                        self._send_json({"error": "Preview not available"}, 404)
                    return
                if len(parts) == 5 and parts[3] == "filmstrip":
                    fn = Path(parts[4]).name
                    fp = project_dir(pid) / "filmstrip" / fn
                    if fp.is_file():
                        self._send_file(fp, cache_sec=3600)
                    else:
                        self._send_json({"error": "Filmstrip frame not found"}, 404)
                    return

            if path == "/api/consoles":
                self._send_json({"consoles": load_consoles()})
                return

            if path == "/api/prefs":
                self._send_json({"prefs": load_prefs()})
                return

            if path.startswith("/api/jobs/"):
                jid = path.split("/")[-1]
                with JOBS_LOCK:
                    job = JOBS.get(jid)
                if not job:
                    self._send_json({"error": "Job not found"}, 404)
                    return
                self._send_json({"job": job})
                return

            if path == "/api/jobs":
                with JOBS_LOCK:
                    items = sorted(JOBS.values(), key=lambda x: x["started_at"], reverse=True)[:25]
                self._send_json({"jobs": items})
                return

            # Static Aqua UI files
            if path == "/" or path == "":
                self._send_file(WEB_DIR / "index.html")
                return
            rel = path.lstrip("/")
            cand = (WEB_DIR / rel).resolve()
            try:
                cand.relative_to(WEB_DIR.resolve())
                if cand.is_file():
                    self._send_file(cand)
                    return
            except ValueError:
                pass

            self._send_json({"error": f"Not found: {path}"}, 404)
        except Exception as e:
            self._send_json({"error": str(e), "trace": traceback.format_exc()[-400:]}, 500)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            body = self._read_json_body()

            if path == "/api/projects":
                title = (body.get("title") or "").strip()
                pid = (body.get("id") or title or f"theme_{int(time.time())}").strip()
                proj = new_project_dict(
                    project_id=pid,
                    title=title or pid,
                    youtube_url=(body.get("youtube_url") or "").strip(),
                    video_path=(body.get("video_path") or "").strip(),
                    audio_path=(body.get("audio_path") or "").strip(),
                    short_title=(body.get("short_title") or "").strip(),
                    provider=(body.get("provider") or "Handheld Studio").strip(),
                    folder=(body.get("folder") or "").strip(),
                )
                # Ensure unique id
                base_id = proj["id"]
                idx = 2
                while load_project(proj["id"]) is not None:
                    proj["id"] = f"{base_id}_{idx}"
                    idx += 1
                save_project(proj)
                self._send_json({"project": proj}, 201)
                return

            if path == "/api/projects/batch":
                items = body.get("items") or []
                folder = (body.get("folder") or "").strip()
                cookies_browser = (body.get("cookies_browser") or "").strip()
                auto_ingest = bool(body.get("auto_ingest", True))
                auto_build = bool(body.get("auto_build", False))
                if not items:
                    self._send_json({"error": "No batch URLs or files provided"}, 400)
                    return

                # Compute next numeric prefix (e.g. 24_, 25_, ...) cleanly
                existing_nums = []
                for ep in list_projects():
                    m_num = re.match(r"^(\d+)_", ep.get("id", ""))
                    if m_num:
                        existing_nums.append(int(m_num.group(1)))
                next_num = (max(existing_nums) + 1) if existing_nums else 1

                created: List[Dict[str, Any]] = []
                for raw in items:
                    title = (raw.get("title") or "").strip()
                    url = (raw.get("url") or "").strip()
                    vpath = (raw.get("video_path") or "").strip()
                    if not url and not vpath:
                        continue
                    prefix = f"{next_num:02d}"
                    next_num += 1
                    base_title = title or (Path(vpath).stem if vpath else f"Batch_{prefix}")
                    pid = f"{prefix}_{slugify_id(base_title, prefix=f'theme_{prefix}')}"
                    if pid.startswith(f"{prefix}_{prefix}_"):
                        pid = pid[len(prefix) + 1:]
                    base_id = pid
                    k = 2
                    while load_project(pid) is not None:
                        pid = f"{base_id}_{k}"
                        k += 1
                    proj = new_project_dict(
                        project_id=pid,
                        title=base_title,
                        youtube_url=url,
                        video_path=vpath,
                        short_title=base_title[:20],
                        provider=(body.get("provider") or "Handheld Studio").strip(),
                        folder=folder,
                    )
                    proj["source"]["cookies_browser"] = cookies_browser
                    save_project(proj)
                    created.append(proj)

                if not created:
                    self._send_json({"error": "No valid URLs or paths found"}, 400)
                    return

                if not auto_ingest and not auto_build:
                    self._send_json({"projects": created, "count": len(created)}, 201)
                    return

                created_ids = [p["id"] for p in created]

                def _do_batch(log_cb, prog_cb):
                    total = max(1, len(created_ids))
                    done_list = []
                    for bi, bpid in enumerate(created_ids):
                        bp = load_project(bpid)
                        if not bp:
                            continue
                        pdir = project_dir(bpid)
                        base_pct = int((bi / total) * 100)
                        span = max(1, int(100 / total))
                        log_cb(f"\n=== [{bi + 1}/{total}] {bp['title']} ({bpid}) ===")
                        try:
                            cur_v = bp["source"].get("video_path") or ""
                            cur_a = bp["source"].get("audio_path") or ""
                            m_url = bp["source"].get("source_url") or bp["source"].get("youtube_url") or ""
                            if m_url and (not cur_v or not Path(cur_v).is_file()):
                                log_cb(f"Downloading media: {m_url}")
                                dl = download_media_url(
                                    m_url, pdir / "source", cookies_from_browser=cookies_browser, log_cb=log_cb
                                )
                                cur_v = dl["video_path"]
                                cur_a = dl["audio_path"]
                                if dl.get("title") and bp["title"].startswith("Batch_"):
                                    bp["title"] = dl["title"]
                                    bp["short_title"] = dl["title"][:20]
                                bp["source"]["youtube_url"] = dl.get("clean_url") or m_url
                                bp["source"]["source_url"] = dl.get("clean_url") or m_url
                            if cur_v and Path(cur_v).is_file():
                                bp["source"]["video_path"] = cur_v
                                bp["source"]["audio_path"] = cur_a if (cur_a and Path(cur_a).is_file()) else cur_v
                                pmeta = probe_video(cur_v)
                                bp["source"].update(pmeta)
                                if pmeta.get("is_portrait"):
                                    bp["theme_3ds"]["mode"] = "portrait_hinge"
                                prog_cb(min(99, base_pct + int(span * 0.4)))
                                strip_res = generate_filmstrip_and_autopick(
                                    cur_v, pdir / "filmstrip", count=18, num_psv_pages=len(bp["theme_psv"]["pages"]) or 7
                                )
                                bp["source"]["filmstrip"] = strip_res["filmstrip"]
                                bp["theme_3ds"]["top_time_sec"] = strip_res["recommended_3ds"]["top_time_sec"]
                                bp["theme_3ds"]["bottom_time_sec"] = strip_res["recommended_3ds"]["bottom_time_sec"]
                                bp["theme_psv"]["pages"] = strip_res["recommended_psv_pages"]
                                if strip_res.get("recommended_palette"):
                                    bp["theme_3ds"]["palette"] = strip_res["recommended_palette"]
                                save_project(bp)
                                prog_cb(min(99, base_pct + int(span * 0.6)))
                                if auto_build:
                                    if bp["theme_3ds"].get("enabled", True):
                                        build_3ds_theme(bp, log_cb=log_cb)
                                        bp = load_project(bpid)
                                    if bp["theme_psv"].get("enabled", True):
                                        build_psv_theme(bp, log_cb=log_cb)
                                        bp = load_project(bpid)
                            done_list.append({"id": bpid, "ok": True})
                        except Exception as ex_b:
                            log_cb(f"[ERROR] {bpid}: {ex_b}")
                            done_list.append({"id": bpid, "ok": False, "error": str(ex_b)})
                        prog_cb(min(100, int(((bi + 1) / total) * 100)))
                    return {"count": len(created_ids), "results": done_list}

                jid = start_job("batch", f"{len(created_ids)} items", _do_batch)
                self._send_json({"projects": created, "count": len(created), "job_id": jid}, 202)
                return

            if path == "/api/folders/rename":
                old_name = (body.get("old_name") or "").strip()
                new_name = (body.get("new_name") or "").strip()
                if not old_name:
                    self._send_json({"error": "Missing old_name"}, 400)
                    return
                updated = 0
                for p in list_projects():
                    if (p.get("folder") or "").strip() == old_name:
                        p["folder"] = new_name
                        save_project(p)
                        updated += 1
                self._send_json({"updated": updated, "old_name": old_name, "new_name": new_name})
                return

            if path == "/api/import-existing":
                src_dir = (body.get("source_dir") or "").strip() or None
                res = import_existing_library(source_dir=src_dir, overwrite=bool(body.get("overwrite", False)))
                self._send_json(res)
                return

            if path == "/api/validate-all":
                def _do_validate_all(log_cb, prog_cb):
                    import concurrent.futures

                    projs = list_projects()
                    total = max(1, len(projs))
                    done_cnt = 0
                    passed_3ds = 0
                    passed_psv = 0

                    def _check_one(p):
                        pid = p["id"]
                        z3 = p["build"].get("zip_3ds_path")
                        dp = p["build"].get("dir_psv_path")
                        v3 = validate_3ds_zip(z3, require_bgm=bool(p["theme_3ds"].get("bgm_enabled", True))) if (z3 and Path(z3).is_file()) else None
                        vp = validate_psv_theme(dp) if (dp and Path(dp).is_dir()) else None
                        p["build"]["validation_3ds"] = v3
                        p["build"]["validation_psv"] = vp
                        save_project(p)
                        return pid, v3, vp

                    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                        for pid, v3, vp in ex.map(_check_one, projs):
                            done_cnt += 1
                            s3 = "OK" if (v3 and v3["passed"]) else ("FAIL" if v3 else "-")
                            sp = "OK" if (vp and vp["passed"]) else ("FAIL" if vp else "-")
                            if s3 == "OK":
                                passed_3ds += 1
                            if sp == "OK":
                                passed_psv += 1
                            log_cb(f"[{done_cnt:02d}/{total}] {pid:22s} | 3DS={s3}  PSV={sp}")
                            prog_cb(int((done_cnt / total) * 100))
                    return {"total": len(projs), "passed_3ds": passed_3ds, "passed_psv": passed_psv}

                jid = start_job("validate_all", "all", _do_validate_all)
                self._send_json({"job_id": jid}, 202)
                return

            if path == "/api/consoles":
                consoles = body.get("consoles")
                if not isinstance(consoles, list):
                    self._send_json({"error": "consoles must be a list"}, 400)
                    return
                save_consoles(consoles)
                self._send_json({"consoles": consoles})
                return

            if path == "/api/consoles/probe":
                consoles = load_consoles()
                results = probe_all_consoles(consoles, timeout=float(body.get("timeout", 3.5)))
                self._send_json({"results": results})
                return

            if path == "/api/prefs":
                self._send_json({"prefs": save_prefs(body)})
                return
            if path.startswith("/api/projects/"):
                parts = path.strip("/").split("/")
                pid = parts[2]
                proj = load_project(pid)
                if not proj:
                    self._send_json({"error": f"Project {pid} not found"}, 404)
                    return

                if len(parts) == 4 and parts[3] == "ingest":
                    media_url = (
                        body.get("source_url")
                        or body.get("youtube_url")
                        or proj["source"].get("source_url")
                        or proj["source"].get("youtube_url")
                        or ""
                    ).strip()
                    cookies_browser = (
                        body.get("cookies_browser")
                        if "cookies_browser" in body
                        else proj["source"].get("cookies_browser", "")
                    ) or ""
                    v_path = (body.get("video_path") or proj["source"].get("video_path") or "").strip()
                    a_path = (body.get("audio_path") or proj["source"].get("audio_path") or "").strip()
                    count = int(body.get("strip_count", 24))

                    def _do_ingest(log_cb, prog_cb):
                        pdir = project_dir(pid)
                        src_dir = pdir / "source"
                        cur_v, cur_a = v_path, a_path
                        if media_url and not (cur_v and Path(cur_v).is_file() and not body.get("force_download")):
                            prog_cb(15)
                            dl = download_media_url(
                                media_url,
                                src_dir,
                                cookies_browser=cookies_browser,
                                log_cb=log_cb,
                            )
                            cur_v = dl["video_path"]
                            cur_a = dl["audio_path"]
                            if dl.get("title") and (proj["title"] == proj["id"] or not proj["title"]):
                                proj["title"] = dl["title"]
                                proj["short_title"] = dl["title"][:20]
                            proj["source"]["youtube_url"] = dl.get("clean_url") or media_url
                            proj["source"]["source_url"] = dl.get("clean_url") or media_url
                            proj["source"]["cookies_browser"] = cookies_browser
                        if not cur_v or not Path(cur_v).is_file():
                            raise RuntimeError("No valid video file found. Provide a YouTube/Bilibili URL, BV ID, or local MP4 path.")
                        proj["source"]["video_path"] = cur_v
                        proj["source"]["audio_path"] = cur_a if (cur_a and Path(cur_a).is_file()) else cur_v

                        prog_cb(45)
                        log_cb("Probing video dimensions & orientation via native AVFoundation...")
                        pmeta = probe_video(cur_v)
                        proj["source"].update(pmeta)
                        if pmeta.get("is_portrait"):
                            log_cb("Portrait video detected! Switching 3DS default mode to portrait_hinge.")
                            proj["theme_3ds"]["mode"] = "portrait_hinge"

                        prog_cb(65)
                        log_cb(f"Generating {count}-frame filmstrip with Flash-Frame & Subtitle-Risk analysis...")
                        strip_res = generate_filmstrip_and_autopick(
                            cur_v, pdir / "filmstrip", count=count, num_psv_pages=len(proj["theme_psv"]["pages"]) or 7
                        )
                        proj["source"]["filmstrip"] = strip_res["filmstrip"]
                        if body.get("apply_autopick", True):
                            proj["theme_3ds"]["top_time_sec"] = strip_res["recommended_3ds"]["top_time_sec"]
                            proj["theme_3ds"]["bottom_time_sec"] = strip_res["recommended_3ds"]["bottom_time_sec"]
                            proj["theme_psv"]["pages"] = strip_res["recommended_psv_pages"]
                            if strip_res.get("recommended_palette"):
                                proj["theme_3ds"]["palette"] = strip_res["recommended_palette"]
                        save_project(proj)
                        prog_cb(100)
                        return {"project": proj}

                    jid = start_job("ingest", pid, _do_ingest)
                    self._send_json({"job_id": jid}, 202)
                    return

                if len(parts) == 4 and parts[3] == "build":
                    target = body.get("target", "both")  # 3ds | psv | both

                    def _do_build(log_cb, prog_cb):
                        p = load_project(pid)
                        if not p:
                            raise RuntimeError("Project disappeared")
                        out: Dict[str, Any] = {}
                        if target in ("3ds", "both") and p["theme_3ds"].get("enabled", True):
                            prog_cb(20)
                            out["3ds"] = build_3ds_theme(p, log_cb=log_cb)
                            p = load_project(pid)
                        if target in ("psv", "both") and p["theme_psv"].get("enabled", True):
                            prog_cb(60)
                            out["psv"] = build_psv_theme(p, log_cb=log_cb)
                            p = load_project(pid)
                        prog_cb(100)
                        return {"project": p, "artifacts": out}

                    jid = start_job(f"build_{target}", pid, _do_build)
                    self._send_json({"job_id": jid}, 202)
                    return

                if len(parts) == 4 and parts[3] == "auto_frame":
                    hinge = max(32, min(110, int(body.get("hinge_gap_px") or proj["theme_3ds"].get("hinge_gap_px") or 66)))
                    c3 = proj.get("theme_3ds") or {}
                    p_pages = c3.get("portrait_pages") or []
                    p_idx = body.get("page_idx")
                    ov_str = ""
                    if p_idx is not None and isinstance(p_pages, list) and 0 <= int(p_idx) < len(p_pages):
                        ov_str = (p_pages[int(p_idx)].get("image_override") or "").strip()
                    if not ov_str and (p_idx is None or int(p_idx) == 0):
                        ov_str = (c3.get("top_image_override") or "").strip()
                    ov = Path(ov_str) if ov_str else Path("")
                    vp = Path(proj["source"].get("video_path") or "")
                    prev3 = Path((proj.get("build") or {}).get("preview_3ds_path") or "")
                    src_im = None
                    if ov.is_file():
                        with Image.open(ov) as f_im:
                            src_im = f_im.convert("RGB")
                    elif vp.is_file():
                        t_sec = float(body.get("top_time_sec") or c3.get("top_time_sec") or 15.0)
                        rk = hashlib.md5(f"{vp}:{t_sec:.2f}:960x540".encode()).hexdigest()
                        rp = CACHE_DIR / f"frame_{rk}.png"
                        if not rp.exists():
                            extract_frame(vp, t_sec, rp, 960, 540)
                        with Image.open(rp) as f_im:
                            src_im = f_im.convert("RGB")
                    elif prev3.is_file():
                        tp = prev3.parent / "top.png"
                        bp = prev3.parent / "bottom.png"
                        if tp.is_file() and bp.is_file():
                            with Image.open(tp) as ti, Image.open(bp) as bi:
                                tr = ti.convert("RGB").crop((0, 0, min(400, ti.width), min(240, ti.height)))
                                br = bi.convert("RGB").crop((0, 0, min(320, bi.width), min(240, bi.height)))
                                src_im = Image.new("RGB", (400, 480))
                                src_im.paste(tr, (0, 0))
                                src_im.paste(br, (40, 240))
                        else:
                            with Image.open(prev3) as f_im:
                                src_im = f_im.convert("RGB")
                    if src_im is None:
                        self._send_json({"error": "No image or video source to analyze"}, 400)
                        return
                    analysis = analyze_image_framing(src_im, hinge_gap_px=hinge)
                    page_idx_raw = body.get("page_idx")
                    p_pages = proj["theme_3ds"].get("portrait_pages")
                    if page_idx_raw is not None and isinstance(p_pages, list) and 0 <= int(page_idx_raw) < len(p_pages):
                        pi = int(page_idx_raw)
                        p_pages[pi]["offset_x"] = analysis["recommended_offset_x"]
                        p_pages[pi]["offset_y"] = analysis["recommended_offset_y"]
                        p_pages[pi]["zoom"] = analysis["recommended_zoom"]
                        if pi == 0:
                            proj["theme_3ds"]["top_offset_x"] = analysis["recommended_offset_x"]
                            proj["theme_3ds"]["top_offset_y"] = analysis["recommended_offset_y"]
                            proj["theme_3ds"]["top_zoom"] = analysis["recommended_zoom"]
                    else:
                        proj["theme_3ds"]["mode"] = analysis["recommended_mode"]
                        proj["theme_3ds"]["top_offset_x"] = analysis["recommended_offset_x"]
                        proj["theme_3ds"]["top_offset_y"] = analysis["recommended_offset_y"]
                        proj["theme_3ds"]["top_zoom"] = analysis["recommended_zoom"]
                    proj["theme_3ds"]["hinge_gap_px"] = hinge
                    proj["theme_3ds"]["preview_dirty"] = True
                    save_project(proj)
                    self._send_json({"project": proj, "analysis": analysis})
                    return

                if len(parts) == 4 and parts[3] == "upload_audio":
                    import base64

                    data_url = (body.get("data_url") or "").strip()
                    filename = (body.get("filename") or "bgm.m4a").strip()
                    if "," not in data_url:
                        self._send_json({"error": "Invalid audio data_url"}, 400)
                        return
                    raw_bytes = base64.b64decode(data_url.split(",", 1)[1])
                    ext = Path(filename).suffix.lower()
                    if ext not in (".m4a", ".mp3", ".wav", ".aac", ".ogg", ".flac", ".mp4"):
                        ext = ".m4a"
                    pdir = project_dir(pid)
                    pdir.mkdir(parents=True, exist_ok=True)
                    dest = pdir / f"source_audio{ext}"
                    dest.write_bytes(raw_bytes)
                    proj["source"]["audio_path"] = str(dest.resolve())
                    proj["theme_3ds"]["bgm_enabled"] = True
                    proj["theme_3ds"]["reuse_existing_bgm"] = False
                    proj["theme_psv"]["bgm_enabled"] = True
                    proj["theme_psv"]["reuse_existing_bgm"] = False
                    save_project(proj)
                    self._send_json({"project": proj, "audio_path": str(dest.resolve())})
                    return

                if len(parts) == 4 and parts[3] == "upload_portrait":
                    import base64

                    data_url = (body.get("data_url") or "").strip()
                    filename = (body.get("filename") or "portrait.png").strip()
                    slot = (body.get("slot") or "portrait").strip().lower()
                    hinge = max(32, min(110, int(body.get("hinge_gap_px") or proj["theme_3ds"].get("hinge_gap_px") or 66)))
                    if "," not in data_url:
                        self._send_json({"error": "Invalid image data_url"}, 400)
                        return
                    raw_bytes = base64.b64decode(data_url.split(",", 1)[1])
                    ext = Path(filename).suffix.lower()
                    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
                        ext = ".png"
                    pdir = project_dir(pid)
                    pdir.mkdir(parents=True, exist_ok=True)
                    if slot == "bottom":
                        dest = pdir / f"source_bottom{ext}"
                        dest.write_bytes(raw_bytes)
                        proj["theme_3ds"]["bottom_image_override"] = str(dest.resolve())
                        proj["theme_3ds"]["bottom_mode"] = "single"
                        proj["theme_3ds"]["preview_dirty"] = True
                        save_project(proj)
                        self._send_json({"project": proj, "analysis": {"label": f"已单独替换下屏静图：{filename}"}})
                        return
                    page_idx_raw = body.get("page_idx")
                    use_page_idx = None
                    if page_idx_raw is not None:
                        use_page_idx = max(0, min(2, int(page_idx_raw)))
                    dest = pdir / (f"source_full_p{use_page_idx}{ext}" if (use_page_idx is not None and use_page_idx > 0) else f"source_full{ext}")
                    dest.write_bytes(raw_bytes)
                    with Image.open(dest) as f_im:
                        im_rgb = f_im.convert("RGB")
                        analysis = analyze_image_framing(im_rgb, hinge_gap_px=hinge)
                    proj["source"]["width"] = analysis["width"]
                    proj["source"]["height"] = analysis["height"]
                    proj["source"]["is_portrait"] = analysis["recommended_mode"] == "portrait_hinge"
                    if use_page_idx is not None:
                        p_pages = proj["theme_3ds"].get("portrait_pages")
                        if not isinstance(p_pages, list) or not p_pages:
                            p_pages = [{
                                "image_override": proj["theme_3ds"].get("top_image_override", ""),
                                "time_sec": float(proj["theme_3ds"].get("top_time_sec", 15.0)),
                                "offset_x": float(proj["theme_3ds"].get("top_offset_x", 0.0)),
                                "offset_y": float(proj["theme_3ds"].get("top_offset_y", 0.0)),
                                "zoom": float(proj["theme_3ds"].get("top_zoom", 1.0)),
                            }]
                        while len(p_pages) <= use_page_idx:
                            p_pages.append({"image_override": "", "time_sec": 15.0, "offset_x": 0.0, "offset_y": 0.0, "zoom": 1.0})
                        p_pages[use_page_idx]["image_override"] = str(dest.resolve())
                        p_pages[use_page_idx]["offset_x"] = analysis["recommended_offset_x"]
                        p_pages[use_page_idx]["offset_y"] = analysis["recommended_offset_y"]
                        p_pages[use_page_idx]["zoom"] = analysis["recommended_zoom"]
                        proj["theme_3ds"]["portrait_pages"] = p_pages
                        proj["theme_3ds"]["mode"] = "portrait_hinge"
                        if use_page_idx == 0:
                            proj["theme_3ds"]["top_image_override"] = str(dest.resolve())
                            proj["theme_3ds"]["top_offset_x"] = analysis["recommended_offset_x"]
                            proj["theme_3ds"]["top_offset_y"] = analysis["recommended_offset_y"]
                            proj["theme_3ds"]["top_zoom"] = analysis["recommended_zoom"]
                    else:
                        proj["theme_3ds"]["top_image_override"] = str(dest.resolve())
                        proj["theme_3ds"]["bottom_image_override"] = ""
                        proj["theme_3ds"]["mode"] = analysis["recommended_mode"]
                        proj["theme_3ds"]["top_offset_x"] = analysis["recommended_offset_x"]
                        proj["theme_3ds"]["top_offset_y"] = analysis["recommended_offset_y"]
                        proj["theme_3ds"]["top_zoom"] = analysis["recommended_zoom"]
                    proj["theme_3ds"]["hinge_gap_px"] = hinge
                    proj["theme_3ds"]["preview_dirty"] = True
                    save_project(proj)
                    self._send_json({"project": proj, "analysis": analysis})
                    return

                if len(parts) == 4 and parts[3] == "upload_psv_bubble":
                    import base64

                    fname = (body.get("name") or "").strip()
                    if fname not in PSV_ICON_SPECS:
                        self._send_json({"error": f"Unknown PSV bubble slot: {fname}"}, 400)
                        return
                    icon_dir = project_dir(pid) / "psv_icons"
                    icon_dir.mkdir(parents=True, exist_ok=True)
                    dest = icon_dir / f"custom_{Path(fname).stem}.png"
                    from_sec = body.get("from_video_sec")
                    if from_sec is not None:
                        vp = Path(proj["source"].get("video_path") or "")
                        if not vp.is_file():
                            self._send_json({"error": "No source video available"}, 400)
                            return
                        extract_frame(vp, float(from_sec), dest, 480, 480)
                    else:
                        data_url = (body.get("data_url") or "").strip()
                        if "," not in data_url:
                            self._send_json({"error": "Invalid image data_url"}, 400)
                            return
                        raw_bytes = base64.b64decode(data_url.split(",", 1)[1])
                        tmp_in = icon_dir / f"raw_{Path(fname).stem}"
                        tmp_in.write_bytes(raw_bytes)
                        with Image.open(tmp_in) as im_in:
                            im_in.convert("RGBA").save(dest, "PNG")
                        tmp_in.unlink(missing_ok=True)

                    proj["theme_psv"].setdefault("bubbles", {})
                    proj["theme_psv"]["bubbles"].setdefault("custom_icons", {})
                    proj["theme_psv"]["bubbles"]["custom_icons"][fname] = str(dest.resolve())
                    save_project(proj)
                    self._send_json({"project": proj, "name": fname, "path": str(dest.resolve())})
                    return

                if len(parts) == 4 and parts[3] == "clear_psv_bubble":
                    fname = (body.get("name") or "").strip()
                    proj["theme_psv"].setdefault("bubbles", {})
                    cmap = proj["theme_psv"]["bubbles"].setdefault("custom_icons", {})
                    if fname == "__all__":
                        cmap.clear()
                    elif fname in cmap:
                        del cmap[fname]
                    save_project(proj)
                    self._send_json({"project": proj})
                    return

                if len(parts) == 4 and parts[3] == "validate":
                    res: Dict[str, Any] = {}
                    z3 = proj["build"].get("zip_3ds_path")
                    if z3 and Path(z3).is_file():
                        v3 = validate_3ds_zip(z3, require_bgm=bool(proj["theme_3ds"].get("bgm_enabled", True)))
                        proj["build"]["validation_3ds"] = v3
                        res["3ds"] = v3
                    dp = proj["build"].get("dir_psv_path")
                    if dp and Path(dp).is_dir():
                        vp = validate_psv_theme(dp)
                        proj["build"]["validation_psv"] = vp
                        res["psv"] = vp
                    save_project(proj)
                    self._send_json({"project": proj, "validation": res})
                    return

            if path == "/api/deploy":
                project_ids = body.get("project_ids") or []
                console_ids = set(body.get("console_ids") or [])
                register_db = bool(body.get("register_db", True))
                force = bool(body.get("force", False))
                all_consoles = load_consoles()
                selected_consoles = [c for c in all_consoles if not console_ids or c["id"] in console_ids]

                def _do_deploy(log_cb, prog_cb):
                    import concurrent.futures

                    summary: List[Dict[str, Any]] = []
                    total = max(1, len(project_ids))
                    c3 = [c for c in selected_consoles if c["platform"] == "3ds"]
                    cp = [c for c in selected_consoles if c["platform"] == "psv"]
                    for idx, pid in enumerate(project_ids):
                        proj = load_project(pid)
                        if not proj:
                            log_cb(f"Skipping unknown project: {pid}")
                            continue
                        prog_cb(int((idx / total) * 90) + 5)
                        item_res: Dict[str, Any] = {"project_id": pid}
                        has_3ds = bool(c3 and proj["build"].get("zip_3ds_path") and Path(proj["build"]["zip_3ds_path"]).is_file())
                        has_psv = bool(cp and proj["build"].get("dir_psv_path") and Path(proj["build"]["dir_psv_path"]).is_dir())
                        # True N-handed parallel deploy: push ALL 3DS + ALL PS Vita consoles simultaneously!
                        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, (1 if has_3ds else 0) + (len(cp) if has_psv else 0))) as ex:
                            futs = {}
                            if has_3ds:
                                futs["3ds"] = ex.submit(deploy_3ds_project, proj, c3, force=force, log_cb=log_cb)
                            if has_psv:
                                for vi, vconsole in enumerate(cp):
                                    futs[f"psv_{vi}"] = ex.submit(
                                        deploy_psv_project, proj, vconsole, register_db=register_db, force=force, log_cb=log_cb
                                    )
                            psv_results = []
                            for k, fut in futs.items():
                                try:
                                    r = fut.result()
                                except Exception as ex_err:
                                    log_cb(f"[{k}] ERROR: {ex_err}")
                                    r = {"passed": False, "error": str(ex_err)}
                                if k == "3ds":
                                    item_res["3ds"] = r
                                else:
                                    psv_results.append(r)
                            if psv_results:
                                item_res["psv"] = psv_results[0] if len(psv_results) == 1 else psv_results
                        summary.append(item_res)
                    prog_cb(100)
                    return {"deployed": summary}

                jid = start_job("deploy", ",".join(project_ids[:3]), _do_deploy)
                self._send_json({"job_id": jid}, 202)
                return

            self._send_json({"error": f"Not found: {path}"}, 404)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            body = self._read_json_body()
            if path == "/api/prefs":
                self._send_json({"prefs": save_prefs(body)})
                return
            if path.startswith("/api/projects/"):
                pid = path.strip("/").split("/")[2]
                proj = load_project(pid)
                if not proj:
                    self._send_json({"error": f"Project {pid} not found"}, 404)
                    return
                for key in ("title", "short_title", "provider", "folder"):
                    if key in body:
                        proj[key] = body[key]
                if "source" in body and isinstance(body["source"], dict):
                    proj["source"].update(body["source"])
                if "theme_3ds" in body and isinstance(body["theme_3ds"], dict):
                    proj["theme_3ds"].update(body["theme_3ds"])
                if "theme_psv" in body and isinstance(body["theme_psv"], dict):
                    proj["theme_psv"].update(body["theme_psv"])
                save_project(proj)
                self._send_json({"project": proj})
                return
            self._send_json({"error": f"Not found: {path}"}, 404)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path.startswith("/api/projects/"):
            pid = path.strip("/").split("/")[2]
            pdir = project_dir(pid)
            if not pdir.exists():
                self._send_json({"error": "Project not found"}, 404)
                return
            shutil.rmtree(pdir)
            self._send_json({"deleted": pid})
            return
        self._send_json({"error": "Not found"}, 404)


def run_server(port: int = DEFAULT_PORT, host: str = "127.0.0.1") -> None:
    ensure_dirs()
    if active_media_backend() == "avfoundation":
        try:
            ensure_media_helper()
        except Exception as e:
            print(f"[WARN] Could not pre-compile Swift hts-media helper: {e}")

    # Auto-import existing library if workspace is completely empty
    if not list_projects():
        try:
            imp = import_existing_library()
            if imp["count"]:
                print(f"[Studio] Imported {imp['count']} existing 3DS/PSV theme projects.")
        except Exception:
            pass

    server = ThreadingHTTPServer((host, port), StudioHandler)
    print(f"Handheld Theme Studio v{__version__} listening on http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
