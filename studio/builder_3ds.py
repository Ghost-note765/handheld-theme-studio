"""3DS Theme Builder — Dual-screen compositing, strict stereo 16kHz BCSTM encoding,
kame-tools packaging, and mandatory non-bypassable safety validation.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .config import (
    BCSTM_DEFAULT_SAMPLE_RATE,
    BCSTM_HARD_MAX_BYTES,
    BCSTM_MAX_SAFE_DURATION_SEC,
    CACHE_DIR,
    resolve_tools,
    subproc_kwargs,
)
from .media import extract_frame, prepare_stereo_wav
from .models import DEFAULT_PALETTE, project_dir, save_project
from .validator import validate_3ds_bcstm, validate_3ds_zip


def _hex_to_rgb(h: str, fallback: Tuple[int, int, int] = (20, 20, 30)) -> Tuple[int, int, int]:
    s = (h or "").strip().lstrip("#")
    if s.startswith("0x"):
        s = s[2:]
    if len(s) >= 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def _hex_to_kame(h: str, fallback: str = "0x0c0a1c") -> str:
    s = (h or "").strip()
    if s.startswith("#") and len(s) >= 7:
        return "0x" + s[1:7].lower()
    if s.startswith("0x") and len(s) >= 8:
        return s[:8].lower()
    return fallback


def _pad_pow2(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    arr = np.asarray(img.convert("RGB"), dtype=np.uint8)
    h, w, _ = arr.shape
    padded = np.zeros((target_h, target_w, 3), dtype=np.uint8)
    ch, cw = min(h, target_h), min(w, target_w)
    padded[:ch, :cw] = arr[:ch, :cw]
    if cw < target_w:
        padded[:ch, cw:] = arr[:ch, cw - 1 : cw, :]
    if ch < target_h:
        padded[ch:, :] = padded[ch - 1 : ch, :]
    return Image.fromarray(padded)


def _crop_subtitle_band(img: Image.Image) -> Image.Image:
    w, h = img.size
    return img.crop((0, 0, w, int(round(h * 0.84))))


def _veil_bottom(img_320x240: Image.Image, dark_rgb: Tuple[int, int, int], accent_rgb: Tuple[int, int, int], alpha: float = 0.22) -> Image.Image:
    arr = np.asarray(img_320x240.convert("RGB"), dtype=np.float32)
    dk = np.array(dark_rgb, dtype=np.float32)[None, None, :]
    out = arr * (1.0 - alpha) + dk * alpha
    yy = np.linspace(0.0, 1.0, 240, dtype=np.float32)[:, None, None]
    vig = np.zeros_like(yy)
    vig = np.where(yy < 0.09, (0.09 - yy) / 0.09 * 0.32, vig)
    vig = np.where(yy > 0.86, (yy - 0.86) / 0.14 * 0.45, vig)
    out = out * (1.0 - vig) + dk * vig
    ac = np.array(accent_rgb, dtype=np.float32)
    out[22:23, :, :] = out[22:23, :, :] * 0.55 + ac * 0.45
    out[216:217, :, :] = out[216:217, :, :] * 0.55 + ac * 0.45
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def _make_ambient_wings(
    src_img: Image.Image,
    core_img: Image.Image,
    target_w: int,
    accent_rgb: Tuple[int, int, int],
    dark_rgb: Tuple[int, int, int],
) -> Image.Image:
    cw, _ = core_img.size
    sw, sh = src_img.size
    scale = max(target_w / sw, 240 / sh)
    bg = src_img.resize((max(target_w, int(round(sw * scale))), max(240, int(round(sh * scale)))), Image.Resampling.LANCZOS)
    bx0 = max(0, (bg.width - target_w) // 2)
    by0 = max(0, min(bg.height - 240, int(bg.height * 0.15)))
    bg = bg.crop((bx0, by0, bx0 + target_w, by0 + 240)).filter(ImageFilter.GaussianBlur(radius=9))
    bg_arr = np.asarray(bg, dtype=np.float32)
    dk = np.array(dark_rgb, dtype=np.float32)[None, None, :]
    bg_arr = bg_arr * 0.42 + dk * 0.58
    canvas = Image.fromarray(np.clip(bg_arr, 0, 255).astype(np.uint8))
    cx = max(0, (400 - cw) // 2)
    canvas.paste(core_img, (cx, 0))
    if cx > 0:
        dr = ImageDraw.Draw(canvas)
        dr.line([(cx - 1, 0), (cx - 1, 239)], fill=accent_rgb)
        dr.line([(min(target_w - 1, cx + cw), 0), (min(target_w - 1, cx + cw), 239)], fill=accent_rgb)
    return canvas


def fit_with_transform(
    im: Image.Image,
    target_w: int,
    target_h: int,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    zoom: float = 1.0,
    bg_rgb: Tuple[int, int, int] = (12, 10, 28),
) -> Image.Image:
    """Scale & position image into (target_w, target_h) honoring X/Y (-100..100) and zoom (1.0..2.5)."""
    src = im.convert("RGB")
    ox = max(-100.0, min(100.0, float(offset_x or 0.0)))
    oy = max(-100.0, min(100.0, float(offset_y or 0.0)))
    zm = max(1.0, min(2.5, float(zoom or 1.0)))

    base_scale = max(target_w / max(1, src.width), target_h / max(1, src.height))
    s = base_scale * zm
    sw = max(1, int(round(src.width * s)))
    sh = max(1, int(round(src.height * s)))
    scaled = src.resize((sw, sh), Image.Resampling.LANCZOS)

    # Extra slack available beyond target box; also allow nudging up to ±35% of target size with blurred ambient backdrop
    ex = max(0.0, (sw - target_w) / 2.0)
    ey = max(0.0, (sh - target_h) / 2.0)
    dx = int(round((ox / 100.0) * max(ex, target_w * 0.35)))
    dy = int(round((oy / 100.0) * max(ey, target_h * 0.35)))

    px = int(round((target_w - sw) / 2.0)) + dx
    py = int(round((target_h - sh) / 2.0)) + dy

    if px <= 0 and py <= 0 and px + sw >= target_w and py + sh >= target_h:
        return scaled.crop((-px, -py, -px + target_w, -py + target_h))

    # Exposed edge: paint soft darkened ambient blur backdrop behind the shifted image
    bg = ImageOps.fit(src, (target_w, target_h), method=Image.Resampling.BILINEAR)
    bg = bg.filter(ImageFilter.GaussianBlur(radius=14))
    bg_arr = np.asarray(bg, dtype=np.float32) * 0.55 + np.array(bg_rgb, dtype=np.float32) * 0.45
    canvas = Image.fromarray(np.clip(bg_arr, 0, 255).astype(np.uint8), "RGB")
    canvas.paste(scaled, (px, py))
    return canvas


def compose_portrait_hinge_pair(
    src_im: Image.Image,
    hinge_gap_px: int = 66,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    zoom: float = 1.0,
    accent_rgb: Tuple[int, int, int] = (38, 247, 217),
    dark_rgb: Tuple[int, int, int] = (12, 10, 28),
) -> Tuple[Image.Image, Image.Image]:
    """Compose an unbroken continuous dual-screen 3DS Portrait Hinge pair (top 412x240, bottom 320x240)
    from ONE uncut vertical artwork without breaking top-bottom continuity across the physical hinge gap.
    """
    src = src_im.convert("RGB")
    hinge = max(32, min(110, int(hinge_gap_px or 66)))
    total_h = 240 + hinge + 240
    ox = max(-100.0, min(100.0, float(offset_x or 0.0)))
    oy = max(-100.0, min(100.0, float(offset_y or 0.0)))
    zm = max(1.0, min(2.5, float(zoom or 1.0)))

    # Keep true aspect ratio spanning both screens + physical hinge gap; fill at least 320px width or total_h height
    base_scale = max(total_h / max(1, src.height), 320.0 / max(1, src.width))
    # If very wide (landscape dropped into portrait_hinge), still cover full 400 x total_h cleanly
    if src.width / max(1, src.height) > 0.88:
        base_scale = max(base_scale, 400.0 / max(1, src.width))
    s = base_scale * zm
    sw = max(1, int(round(src.width * s)))
    sh = max(1, int(round(src.height * s)))
    scaled = src.resize((sw, sh), Image.Resampling.LANCZOS)

    # Full unified 400 x total_h canvas so top (0..240) & bottom (240+hinge..480+hinge) share 100% locked coordinates
    canvas_w = 412
    ex = max(0.0, (sw - 400) / 2.0)
    ey = max(0.0, (sh - total_h) / 2.0)
    dx = int(round((ox / 100.0) * max(ex, 400 * 0.35)))
    dy = int(round((oy / 100.0) * max(ey, total_h * 0.35)))

    # Center horizontally on top screen's visible 400px center (x=200), so bottom 320px is exact columns [40..360]
    px = int(round((400 - sw) / 2.0)) + dx
    py = int(round((total_h - sh) / 2.0)) + dy

    # Soft darkened ambient blur backdrop for any wing/edge margin
    bg = ImageOps.fit(src, (canvas_w, total_h), method=Image.Resampling.BILINEAR)
    bg = bg.filter(ImageFilter.GaussianBlur(radius=16))
    bg_arr = np.asarray(bg, dtype=np.float32) * 0.52 + np.array(dark_rgb, dtype=np.float32) * 0.48
    full_canvas = Image.fromarray(np.clip(bg_arr, 0, 255).astype(np.uint8), "RGB")
    full_canvas.paste(scaled, (px, py))

    # Subtle accent hairlines only when portrait artwork is narrower than 400px
    if px > 0 and px + sw < 400:
        dr = ImageDraw.Draw(full_canvas)
        dr.line([(px - 1, 0), (px - 1, total_h - 1)], fill=accent_rgb)
        dr.line([(min(canvas_w - 1, px + sw), 0), (min(canvas_w - 1, px + sw), total_h - 1)], fill=accent_rgb)

    top_412 = full_canvas.crop((0, 0, 412, 240))
    # Exact horizontally aligned center 320px window [40..360] below the physical hinge gap!
    bot_320 = full_canvas.crop((40, 240 + hinge, 360, 480 + hinge))
    return top_412, bot_320


def _crossfade_strip(left_im: Image.Image, right_im: Image.Image, width: int) -> Image.Image:
    """Create a smooth horizontal cross-fade bridge of given width between right edge of left_im and left edge of right_im."""
    h = left_im.height
    w = max(1, int(width))
    # Mirror-extend edges so the bridge has natural texture instead of flat stretched stripes
    lw = min(left_im.width, w)
    rw = min(right_im.width, w)
    l_seg = ImageOps.mirror(left_im.crop((left_im.width - lw, 0, left_im.width, h))).resize((w, h), Image.Resampling.BILINEAR)
    r_seg = ImageOps.mirror(right_im.crop((0, 0, rw, h))).resize((w, h), Image.Resampling.BILINEAR)
    la = np.asarray(l_seg, dtype=np.float32)
    ra = np.asarray(r_seg, dtype=np.float32)
    t = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :, None]
    out = la * (1.0 - t) + ra * t
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def compose_portrait_hinge_multipage(
    page_items: List[Tuple[Image.Image, float, float, float]],
    hinge_gap_px: int = 66,
    accent_rgb: Tuple[int, int, int] = (38, 247, 217),
    dark_rgb: Tuple[int, int, int] = (12, 10, 28),
    scroll_mode: str = "slowscroll",
) -> Tuple[Image.Image, Image.Image, Image.Image, Image.Image]:
    """Compose a 2- or 3-page continuous cross-hinge 3DS theme with 0px hinge alignment on every page.
    Returns (top_1008x240, bot_960_or_1008x240, preview_top_400x240, preview_bot_320x240).
    Hardware alignment math:
      - Top slowscroll (1008x240): p=0 -> [0..400], p=0.5 -> [304..704], p=1.0 -> [608..1008]
      - Bot slowscroll (1008x240): p=0 -> [0..320], p=0.5 -> [344..664], p=1.0 -> [688..1008]
        (320 + 24 + 320 + 24 + 320 = 1008 -> ZERO overlap, exact 1:1 vertical continuity on all 3 pages!)
      - Bot pagescroll/bouncescroll (960x240): [0..320], [320..640], [640..960]
    """
    pairs: List[Tuple[Image.Image, Image.Image]] = []
    for im, ox, oy, zm in page_items[:3]:
        t412, b320 = compose_portrait_hinge_pair(im, hinge_gap_px, ox, oy, zm, accent_rgb, dark_rgb)
        t400 = t412.crop((0, 0, 400, 240))
        bv = _veil_bottom(b320, dark_rgb, accent_rgb, alpha=0.14)
        pairs.append((t400, bv))

    n = len(pairs)
    top_pan = Image.new("RGB", (1008, 240), dark_rgb)
    if n == 2:
        top_pan.paste(pairs[0][0], (0, 0))
        top_pan.paste(pairs[1][0], (608, 0))
        bridge = _crossfade_strip(pairs[0][0], pairs[1][0], 208)
        top_pan.paste(bridge, (400, 0))
    else:
        # 3 pages: paste P0 @ 0, feather P1 @ 304 across [328..376], feather P2 @ 608 across [632..680]
        top_pan.paste(pairs[0][0], (0, 0))
        for idx, x0 in ((1, 304), (2, 608)):
            mask = Image.new("L", (400, 240), 255)
            mp = mask.load()
            # Keep left 24px pure previous page, feather smoothly over next 48px (outside central 320px core)
            for x in range(72):
                v = 0 if x < 24 else int(round(255 * (x - 24) / 47.0))
                for y in range(240):
                    mp[x, y] = v
            top_pan.paste(pairs[idx][0], (x0, 0), mask)

    sm = (scroll_mode or "slowscroll").lower()
    if sm in ("pagescroll", "bouncescroll"):
        bot_pan = Image.new("RGB", (960, 240), dark_rgb)
        bot_pan.paste(pairs[0][1], (0, 0))
        bot_pan.paste(pairs[1][1], (320, 0))
        bot_pan.paste(pairs[2][1] if n >= 3 else (pairs[0][1] if sm == "bouncescroll" else pairs[1][1]), (640, 0))
    else:
        bot_pan = Image.new("RGB", (1008, 240), dark_rgb)
        if n == 2:
            bot_pan.paste(pairs[0][1], (0, 0))
            bot_pan.paste(pairs[1][1], (688, 0))
            bot_pan.paste(_crossfade_strip(pairs[0][1], pairs[1][1], 368), (320, 0))
        else:
            bot_pan.paste(pairs[0][1], (0, 0))
            bot_pan.paste(_crossfade_strip(pairs[0][1], pairs[1][1], 24), (320, 0))
            bot_pan.paste(pairs[1][1], (344, 0))
            bot_pan.paste(_crossfade_strip(pairs[1][1], pairs[2][1], 24), (664, 0))
            bot_pan.paste(pairs[2][1], (688, 0))

    return top_pan, bot_pan, pairs[0][0], pairs[0][1]


def analyze_image_framing(src_im: Image.Image, hinge_gap_px: int = 66) -> Dict[str, Any]:
    """Lightweight computer-vision aspect & hinge-avoidance framing analyzer (zero external AI)."""
    im = src_im.convert("RGB")
    w, h = im.size
    aspect = h / max(1, w)
    if aspect >= 1.08:
        rec_mode = "portrait_hinge"
        kind_label = "竖屏连续长图（保持上下一体跨转轴）"
    elif (w / max(1, h)) >= 2.15:
        rec_mode = "slowscroll"
        kind_label = "超宽全景图（1008×240 慢滚）"
    else:
        rec_mode = "slowscroll"
        kind_label = "常规横屏图（可慢滚或独立上下屏）"

    if rec_mode != "portrait_hinge":
        return {
            "width": w,
            "height": h,
            "aspect_h_over_w": round(aspect, 3),
            "recommended_mode": rec_mode,
            "label": kind_label,
            "recommended_offset_x": 0.0,
            "recommended_offset_y": 0.0,
            "recommended_zoom": 1.0,
        }

    # Compute row-wise edge/detail energy (high around eyes/face/linework) at working scale
    hinge = max(32, min(110, int(hinge_gap_px or 66)))
    total_h = 240 + hinge + 240
    scale = max(total_h / max(1, h), 320.0 / max(1, w))
    sw = max(32, int(round(w * scale)))
    sh = max(64, int(round(h * scale)))
    gray = np.asarray(im.resize((sw, sh), Image.Resampling.BILINEAR).convert("L"), dtype=np.float32)
    gx = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    gy = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    energy = gx + gy
    # Focus on central 70% horizontally where main character sits
    c0, c1 = int(sw * 0.15), max(int(sw * 0.85), int(sw * 0.15) + 1)
    row_e = energy[:, c0:c1].mean(axis=1)

    ey = max(0.0, (sh - total_h) / 2.0)
    span_y = max(ey, total_h * 0.35)
    best_oy = 0.0
    best_score = -1e9
    for oy in range(-45, 46, 3):
        dy = int(round((oy / 100.0) * span_y))
        py = int(round((total_h - sh) / 2.0)) + dy
        # Map canvas y -> source scaled row index r = y - py
        def band_energy(y0: int, y1: int) -> Tuple[float, float]:
            r0 = max(0, y0 - py)
            r1 = min(sh, y1 - py)
            cov = max(0, r1 - r0) / max(1, y1 - y0)
            val = float(row_e[r0:r1].mean()) if r1 > r0 else 0.0
            return val, cov

        top_e, top_cov = band_energy(24, 216)
        hinge_e, _ = band_energy(240, 240 + hinge)
        bot_e, bot_cov = band_energy(240 + hinge + 12, 480 + hinge - 12)
        # Prefer full coverage (no blank margins), strong detail in top+bottom, minimal detail cut by hinge!
        margin_pen = (2.0 - top_cov - bot_cov) * 80.0
        score = (top_e * 1.25 + bot_e * 0.65) - hinge_e * 1.35 - margin_pen - abs(oy) * 0.06
        if score > best_score:
            best_score = score
            best_oy = float(oy)

    return {
        "width": w,
        "height": h,
        "aspect_h_over_w": round(aspect, 3),
        "recommended_mode": "portrait_hinge",
        "label": f"{kind_label} · 已自动避开 {hinge}px 转轴区",
        "recommended_offset_x": 0.0,
        "recommended_offset_y": best_oy,
        "recommended_zoom": 1.0,
    }


def compose_slowscroll_panorama(
    frames_rgb: List[Image.Image],
    style: str = "triptych",
    feather_px: int = 48,
    dark_rgb: Tuple[int, int, int] = (12, 10, 28),
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    zoom: float = 1.0,
) -> Image.Image:
    """Compose a seamless 1008x240 3DS SlowScroll top panorama from 1 or 3 scenes."""
    pan_w, pan_h = 1008, 240
    if not frames_rgb:
        return Image.new("RGB", (pan_w, pan_h), dark_rgb)
    first = frames_rgb[0].convert("RGB")
    if first.width / max(1, first.height) >= 3.0 and len(frames_rgb) == 1:
        return fit_with_transform(first, pan_w, pan_h, offset_x, offset_y, zoom, dark_rgb)

    if style == "triptych" and len(frames_rgb) >= 3:
        fpx = max(8, min(96, int(feather_px)))
        seg_w = pan_w // 3  # 336
        p0 = fit_with_transform(frames_rgb[0], seg_w + fpx, pan_h, offset_x, offset_y, zoom, dark_rgb)
        p1 = fit_with_transform(frames_rgb[1], seg_w + fpx * 2, pan_h, offset_x, offset_y, zoom, dark_rgb)
        p2 = fit_with_transform(frames_rgb[2], seg_w + fpx, pan_h, offset_x, offset_y, zoom, dark_rgb)

        canvas = Image.new("RGB", (pan_w, pan_h), dark_rgb)
        canvas.paste(p0, (0, 0))

        grad = [int(round(255 * i / max(1, fpx - 1))) for i in range(fpx)]
        mask1 = Image.new("L", p1.size, 255)
        m1_px = mask1.load()
        for x in range(fpx):
            v = grad[x]
            for y in range(pan_h):
                m1_px[x, y] = v
        canvas.paste(p1, (seg_w - fpx // 2, 0), mask1)

        mask2 = Image.new("L", p2.size, 255)
        m2_px = mask2.load()
        for x in range(fpx):
            v = grad[x]
            for y in range(pan_h):
                m2_px[x, y] = v
        canvas.paste(p2, (seg_w * 2 - fpx // 2, 0), mask2)
        return canvas

    # Single-frame smooth mirrored ambient extension
    tile = fit_with_transform(first, 428, pan_h, offset_x, offset_y, zoom, dark_rgb)
    tile_flip = ImageOps.mirror(tile)
    pan = Image.new("RGB", (pan_w, pan_h), dark_rgb)
    pan.paste(tile, (0, 0))
    pan.paste(tile_flip, (428, 0))
    pan.paste(tile.crop((0, 0, pan_w - 856, pan_h)), (856, 0))
    return pan


def _make_icon(img: Image.Image, border_rgb: Tuple[int, int, int], size: int) -> Image.Image:
    ic = ImageOps.fit(img.convert("RGB"), (size, size), method=Image.Resampling.LANCZOS, centering=(0.5, 0.35))
    dr = ImageDraw.Draw(ic)
    bw = 2 if size >= 48 else 1
    for k in range(bw):
        dr.rectangle([k, k, size - 1 - k, size - 1 - k], outline=border_rgb)
    return ic


def _make_anemone_preview(top_400: Image.Image, bot_320: Image.Image, accent_rgb: Tuple[int, int, int], dark_rgb: Tuple[int, int, int]) -> Image.Image:
    prev = Image.new("RGB", (400, 480), dark_rgb)
    prev.paste(top_400, (0, 0))
    prev.paste(bot_320, (40, 240))
    dr = ImageDraw.Draw(prev)
    dr.line([(0, 239), (399, 239)], fill=accent_rgb)
    dr.rectangle([39, 240, 360, 479], outline=accent_rgb)
    return prev


def _make_hinge_mockup(top_400: Image.Image, bot_320: Image.Image, accent_rgb: Tuple[int, int, int], hinge_px: int = 56) -> Image.Image:
    mock = Image.new("RGB", (400, 240 + hinge_px + 240), (24, 24, 28))
    mock.paste(top_400, (0, 0))
    dr = ImageDraw.Draw(mock)
    dr.rectangle([0, 240, 399, 240 + hinge_px - 1], fill=(32, 34, 42))
    dr.line([(0, 240 + hinge_px // 2), (399, 240 + hinge_px // 2)], fill=(66, 70, 82), width=2)
    mock.paste(bot_320, (40, 240 + hinge_px))
    dr.rectangle([0, 0, 399, 239], outline=accent_rgb)
    dr.rectangle([39, 240 + hinge_px, 360, 240 + hinge_px + 239], outline=accent_rgb)
    return mock


def _write_theme_rc(
    rc_path: Path,
    short_title: str,
    long_title: str,
    publisher: str,
    top_frame: str,
    bottom_frame: str,
    pal: Dict[str, str],
    include_bgm: bool,
) -> None:
    p = {**DEFAULT_PALETTE, **(pal or {})}
    dark = _hex_to_kame(p["dark"])
    mid = _hex_to_kame(p["mid"])
    light = _hex_to_kame(p["light"])
    acc = _hex_to_kame(p["accent"])
    acc_l = _hex_to_kame(p["accent_light"])
    acc_d = _hex_to_kame(p["accent_dark"])
    cl_m = _hex_to_kame(p["close_main"])
    cl_l = _hex_to_kame(p["close_light"])
    txt = _hex_to_kame(p["text_main"])

    # ASCII-safe SMDH metadata for Anemone compatibility
    st = (short_title or "Custom Theme").encode("ascii", errors="ignore").decode("ascii").strip() or "Custom Theme"
    lt = (long_title or st).encode("ascii", errors="ignore").decode("ascii").strip() or st
    pub = (publisher or "Handheld Studio").encode("ascii", errors="ignore").decode("ascii").strip() or "Handheld Studio"

    lines = [
        "[info]",
        f"shorttitle = {st[:64]}",
        f"longtitle = {lt[:128]}",
        f"publisher = {pub[:64]}",
        "icon = icon48.png",
        "smallicon = icon24.png",
        "regions = regionfree",
        "flags = visible,allow3d,recordusage",
        "",
        "[frames]",
        "top.type = texture",
        f"top.frame = {top_frame}",
        "bottom.type = texture",
        f"bottom.frame = {bottom_frame}",
        "",
        "[textures]",
        "top.image = top.png",
        "bottom.image = bottom.png",
        "",
        "[colors]",
        f"cursorcolor.dark = {acc_d}",
        f"cursorcolor.main = {acc}",
        f"cursorcolor.light = {acc_l}",
        f"cursorcolor.glow = {acc_l}",
        f"foldercolor.dark = {dark}",
        f"foldercolor.main = {acc}",
        f"foldercolor.light = {acc_l}",
        f"foldercolor.shadow = {dark}",
        f"filecolor.dark = {dark}",
        f"filecolor.main = {mid}",
        f"filecolor.light = {light}",
        f"filecolor.shadow = {dark}cc",
        f"arrowbuttoncolor.dark = {dark}",
        f"arrowbuttoncolor.main = {light}",
        f"arrowbuttoncolor.light = {acc}",
        f"arrowbuttoncolor.shadow = {dark}cc",
        f"arrowcolor.border = {dark}",
        f"arrowcolor.unpressed = {acc_l}",
        "arrowcolor.pressed = 0xffffff",
        "open.textshadowpos = 1",
        f"open.dark = {dark}",
        f"open.main = {mid}",
        f"open.light = {acc}",
        f"open.shadow = {dark}cc",
        f"open.glow = {acc_l}",
        f"open.textshadow = {dark}",
        f"open.textmain = {txt}",
        "open.textselected = 0xffffff",
        "close.textshadowpos = 1",
        f"close.dark = {dark}",
        f"close.main = {cl_m}",
        f"close.light = {cl_l}",
        f"close.shadow = {dark}cc",
        f"close.glow = {cl_l}",
        f"close.textshadow = {dark}",
        f"close.textmain = {txt}",
        "close.textselected = 0xffffff",
        f"gametext.main = {mid}",
        f"gametext.light = {acc}",
        f"gametext.shadow = {dark}cc",
        f"gametext.textmain = {txt}",
        f"folderbgcolor.dark = {dark}",
        f"folderbgcolor.main = {mid}",
        f"folderbgcolor.light = {light}",
        f"folderbgcolor.shadow = {dark}cc",
        "folderarrowcolor.textshadowpos = 1",
        f"folderarrowcolor.dark = {dark}",
        f"folderarrowcolor.main = {light}",
        f"folderarrowcolor.light = {acc}",
        f"folderarrowcolor.shadow = {dark}cc",
        f"folderarrowcolor.glow = {acc_l}",
        f"folderarrowcolor.textshadow = {dark}",
        f"folderarrowcolor.textmain = {txt}",
        "folderarrowcolor.textselected = 0xffffff",
        f"bottomcornerbuttoncolor.dark = {dark}",
        f"bottomcornerbuttoncolor.main = {mid}",
        f"bottomcornerbuttoncolor.light = {acc}",
        f"bottomcornerbuttoncolor.shadow = {dark}",
        f"bottomcornerbuttoncolor.iconmain = {acc_l}",
        "bottomcornerbuttoncolor.iconlight = 0xffffff",
        "",
        "[audio]",
    ]
    if include_bgm:
        lines.append("bgm = bgm.bcstm")
    lines.append("")
    rc_path.write_text("\n".join(lines), encoding="utf-8")


def encode_safe_stereo_bcstm(
    audio_in: str | Path,
    out_bcstm: str | Path,
    start_sec: float = 0.0,
    max_sec: float = BCSTM_MAX_SAFE_DURATION_SEC,
    gain_db: float = -1.5,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Encodes STRICT stereo 16000 Hz DSP-ADPCM BCSTM <= 3,371,008 B and round-trip verifies it."""
    conv = resolve_tools().get("brstm_converter")
    if not conv:
        raise RuntimeError("brstm_converter not found")
    out_p = Path(out_bcstm)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    cur_max = min(float(max_sec or BCSTM_MAX_SAFE_DURATION_SEC), BCSTM_MAX_SAFE_DURATION_SEC)
    with tempfile.TemporaryDirectory(prefix="hts_bcstm_") as td:
        for attempt in range(4):
            wav_p = Path(td) / f"stereo16k_{attempt}.wav"
            if log_cb:
                log_cb(f"Preparing strict stereo 16kHz WAV (max {cur_max:.1f}s, gain {gain_db:+.1f} dB)...")
            prepare_stereo_wav(
                audio_in,
                wav_p,
                sample_rate=BCSTM_DEFAULT_SAMPLE_RATE,
                start_sec=start_sec,
                max_sec=cur_max,
                gain_db=gain_db,
            )
            res = subprocess.run(
                [conv, str(wav_p), "-o", str(out_p)],
                capture_output=True,
                text=True,
                timeout=90,
                **subproc_kwargs(),
            )
            if res.returncode != 0 or not out_p.exists():
                raise RuntimeError(f"brstm_converter failed: {res.stderr.strip()}")
            sz = out_p.stat().st_size
            if sz <= BCSTM_HARD_MAX_BYTES:
                break
            # Proportionally trim duration by 5% safety margin and retry
            cur_max = cur_max * (3_240_000 / sz)
            if log_cb:
                log_cb(f"BCSTM was {sz:,} B (> hard limit); tightening duration to {cur_max:.1f}s...")

    val = validate_3ds_bcstm(out_p, run_decode_test=True)
    if not val["passed"]:
        raise RuntimeError(f"BCSTM failed safety gate: {'; '.join(val['errors'])}")
    return val


def build_3ds_theme(
    proj: Dict[str, Any],
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    tools = resolve_tools()
    kame = tools.get("kame_tools")
    if not kame:
        raise RuntimeError("kame-tools binary not found")

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    pdir = project_dir(proj["id"])
    bdir = pdir / "build_3ds"
    bdir.mkdir(parents=True, exist_ok=True)

    cfg = proj["theme_3ds"]
    src = proj["source"]
    pal = {**DEFAULT_PALETTE, **(cfg.get("palette") or {})}
    dark_rgb = _hex_to_rgb(pal["dark"], (12, 10, 28))
    accent_rgb = _hex_to_rgb(pal["accent"], (38, 247, 217))

    # Resolve Top & Bottom source images (either override image or extracted from video)
    top_src_path = Path(cfg.get("top_image_override") or "")
    bot_src_path = Path(cfg.get("bottom_image_override") or "")
    vid_path = Path(src.get("video_path") or "")

    if not top_src_path.is_file():
        prev_existing = Path((proj.get("build") or {}).get("preview_3ds_path") or "")
        if not vid_path.is_file() and prev_existing.is_file() and (prev_existing.parent / "top.png").is_file():
            top_src_path = prev_existing.parent / "top.png"
        elif not vid_path.is_file():
            raise RuntimeError("No source video or top image available for 3DS build")
        else:
            top_src_path = bdir / "raw_top.png"
            _log(f"Extracting 3DS Top frame @ {cfg.get('top_time_sec', 15.0):.1f}s...")
            extract_frame(vid_path, float(cfg.get("top_time_sec", 15.0)), top_src_path, 1280, 720)

    if not bot_src_path.is_file():
        prev_existing = Path((proj.get("build") or {}).get("preview_3ds_path") or "")
        if not vid_path.is_file() and prev_existing.is_file() and (prev_existing.parent / "bottom.png").is_file():
            bot_src_path = prev_existing.parent / "bottom.png"
        elif not vid_path.is_file():
            bot_src_path = top_src_path
        else:
            bot_src_path = bdir / "raw_bottom.png"
            _log(f"Extracting 3DS Bottom frame @ {cfg.get('bottom_time_sec', 45.0):.1f}s...")
            extract_frame(vid_path, float(cfg.get("bottom_time_sec", 45.0)), bot_src_path, 1280, 720)

    top_im_raw = Image.open(top_src_path).convert("RGB")
    bot_im_raw = Image.open(bot_src_path).convert("RGB")
    # If falling back to already-padded 512x256/1024x256 built textures, crop active region cleanly
    if top_src_path.name == "top.png" and top_im_raw.size == (512, 256):
        top_im_raw = top_im_raw.crop((0, 0, 412, 240))
    elif top_src_path.name == "top.png" and top_im_raw.size == (1024, 256):
        top_im_raw = top_im_raw.crop((0, 0, 1008, 240))
    if bot_src_path.name == "bottom.png" and bot_im_raw.size == (512, 256):
        bot_im_raw = bot_im_raw.crop((0, 0, 320, 240))

    if cfg.get("top_crop_subtitle"):
        top_im_raw = _crop_subtitle_band(top_im_raw)
    if cfg.get("bottom_crop_subtitle"):
        bot_im_raw = _crop_subtitle_band(bot_im_raw)

    mode = cfg.get("mode", "slowscroll")
    hinge_gap = int(cfg.get("hinge_gap_px", 56))
    top_ox = float(cfg.get("top_offset_x", 0.0) or 0.0)
    top_oy = float(cfg.get("top_offset_y", 0.0) or 0.0)
    top_zm = float(cfg.get("top_zoom", 1.0) or 1.0)
    bot_ox = float(cfg.get("bottom_offset_x", 0.0) or 0.0)
    bot_oy = float(cfg.get("bottom_offset_y", 0.0) or 0.0)
    bot_zm = float(cfg.get("bottom_zoom", 1.0) or 1.0)

    if mode == "portrait_hinge":
        # Continuous dual-screen vertical portrait (1 to 3 pages) with physical hinge gap & unified X/Y/Zoom framing
        p_pages = cfg.get("portrait_pages")
        if isinstance(p_pages, list) and len(p_pages) >= 2:
            p_scroll = (cfg.get("portrait_scroll_mode") or "slowscroll").lower()
            if p_scroll not in ("slowscroll", "pagescroll", "bouncescroll"):
                p_scroll = "slowscroll"
            page_items: List[Tuple[Image.Image, float, float, float]] = []
            for pi, pspec in enumerate(p_pages[:3]):
                ov_p = Path((pspec.get("image_override") or "").strip())
                im_p = None
                if ov_p.is_file():
                    with Image.open(ov_p) as fim:
                        im_p = fim.convert("RGB")
                elif vid_path.is_file():
                    pt = float(pspec.get("time_sec", cfg.get("top_time_sec", 15.0)))
                    fp_p = bdir / f"raw_portrait_p{pi}.png"
                    _log(f"Extracting Portrait Hinge page {pi + 1}/{min(3, len(p_pages))} @ {pt:.1f}s...")
                    extract_frame(vid_path, pt, fp_p, 1280, 720)
                    with Image.open(fp_p) as fim:
                        im_p = fim.convert("RGB")
                else:
                    im_p = top_im_raw
                if cfg.get("top_crop_subtitle"):
                    im_p = _crop_subtitle_band(im_p)
                page_items.append((
                    im_p,
                    float(pspec.get("offset_x", top_ox if pi == 0 else 0.0) or 0.0),
                    float(pspec.get("offset_y", top_oy if pi == 0 else 0.0) or 0.0),
                    float(pspec.get("zoom", top_zm if pi == 0 else 1.0) or 1.0),
                ))
            top_pan, bot_pan, top_400_prev, bot_320 = compose_portrait_hinge_multipage(
                page_items, hinge_gap, accent_rgb, dark_rgb, scroll_mode=p_scroll
            )
            top_tex = _pad_pow2(top_pan, 1024, 256)
            bot_tex = _pad_pow2(bot_pan, 1024, 256)
            top_frame_type = "slowscroll"
            bot_frame_type = p_scroll
        else:
            if top_src_path != bot_src_path and top_src_path.name == "top.png":
                # Fallback if only pre-sliced top+bottom exist: stitch vertically first so continuity is preserved!
                stitched = Image.new("RGB", (400, 480), dark_rgb)
                stitched.paste(ImageOps.fit(top_im_raw, (400, 240), method=Image.Resampling.LANCZOS), (0, 0))
                stitched.paste(ImageOps.fit(bot_im_raw, (320, 240), method=Image.Resampling.LANCZOS), (40, 240))
                top_412, bot_320 = compose_portrait_hinge_pair(stitched, hinge_gap, top_ox, top_oy, top_zm, accent_rgb, dark_rgb)
            else:
                top_412, bot_320 = compose_portrait_hinge_pair(top_im_raw, hinge_gap, top_ox, top_oy, top_zm, accent_rgb, dark_rgb)
                bot_320 = _veil_bottom(bot_320, dark_rgb, accent_rgb, alpha=0.14)
            top_tex = _pad_pow2(top_412, 512, 256)
            bot_tex = _pad_pow2(bot_320, 512, 256)
            top_400_prev = top_412.crop((0, 0, 400, 240))
            top_frame_type = "single"
            bot_frame_type = "single"
    elif mode == "single":
        top_412 = fit_with_transform(top_im_raw, 412, 240, top_ox, top_oy, top_zm, dark_rgb)
        top_tex = _pad_pow2(top_412, 512, 256)
        top_400_prev = top_412.crop((0, 0, 400, 240))
        top_frame_type = "single"
    else:
        # slowscroll panoramic top (1008x240 padded to 1024x256)
        pan_style = (cfg.get("top_pan_style") or "triptych").lower()
        pan_times = cfg.get("top_pan_times")
        pan_frames: List[Image.Image] = [top_im_raw]
        if pan_style == "triptych" and vid_path.is_file() and not (cfg.get("top_image_override") or "").strip():
            if not isinstance(pan_times, list) or len(pan_times) < 3:
                t0 = float(cfg.get("top_time_sec", 15.0))
                dur = float(src.get("duration_sec") or 180.0)
                pan_times = [t0, min(max(0.0, dur - 1.0), t0 + 22.0), min(max(0.0, dur - 1.0), t0 + 44.0)]
            pan_frames = []
            for pi, pt in enumerate(pan_times[:3]):
                fp_i = bdir / f"raw_top_pan_{pi}.png"
                _log(f"Extracting SlowScroll Top panel {pi + 1}/3 @ {float(pt):.1f}s...")
                extract_frame(vid_path, float(pt), fp_i, 960, 540)
                im_i = Image.open(fp_i).convert("RGB")
                if cfg.get("top_crop_subtitle"):
                    im_i = _crop_subtitle_band(im_i)
                pan_frames.append(im_i)
        pan = compose_slowscroll_panorama(
            pan_frames,
            style=pan_style,
            feather_px=48,
            dark_rgb=dark_rgb,
            offset_x=top_ox,
            offset_y=top_oy,
            zoom=top_zm,
        )
        top_tex = _pad_pow2(pan, 1024, 256)
        top_400_prev = pan.crop((0, 0, 400, 240))
        top_frame_type = "slowscroll"

    # Bottom screen texture for non-portrait modes: supports single (1), pagescroll/bouncescroll (max 3x 320x240=960x240), or slowscroll (1008x240)
    if mode != "portrait_hinge":
        bot_mode = (cfg.get("bottom_mode") or "single").lower()
        if bot_mode in ("pagescroll", "bouncescroll", "slowscroll") and vid_path.is_file() and not (cfg.get("bottom_image_override") or "").strip():
            b_times = cfg.get("bottom_page_times")
            if not isinstance(b_times, list) or len(b_times) < 3:
                bt0 = float(cfg.get("bottom_time_sec", 45.0))
                dur = float(src.get("duration_sec") or 180.0)
                b_times = [bt0, min(max(0.0, dur - 1.0), bt0 + 22.0), min(max(0.0, dur - 1.0), bt0 + 44.0)]
            b_frames: List[Image.Image] = []
            for bi, bt in enumerate(b_times[:3]):
                fp_b = bdir / f"raw_bot_p{bi}.png"
                _log(f"Extracting 3DS Bottom frame {bi + 1}/3 ({bot_mode}) @ {float(bt):.1f}s...")
                extract_frame(vid_path, float(bt), fp_b, 960, 540)
                imb = Image.open(fp_b).convert("RGB")
                if cfg.get("bottom_crop_subtitle"):
                    imb = _crop_subtitle_band(imb)
                b_frames.append(imb)
            if bot_mode in ("pagescroll", "bouncescroll"):
                # Hardware max: 3 full 320x240 frames side-by-side = 960x240 inside 1024x256
                strip960 = Image.new("RGB", (960, 240), dark_rgb)
                tiles = [
                    _veil_bottom(fit_with_transform(bf, 320, 240, bot_ox, bot_oy, bot_zm, dark_rgb), dark_rgb, accent_rgb)
                    for bf in b_frames
                ]
                for ti, tile in enumerate(tiles):
                    strip960.paste(tile, (ti * 320, 0))
                bot_320 = tiles[0]
                bot_tex = _pad_pow2(strip960, 1024, 256)
                bot_frame_type = bot_mode
            else:
                bpan = compose_slowscroll_panorama(
                    b_frames, style="triptych", feather_px=48, dark_rgb=dark_rgb,
                    offset_x=bot_ox, offset_y=bot_oy, zoom=bot_zm,
                )
                bpan = _veil_bottom(bpan, dark_rgb, accent_rgb)
                bot_320 = bpan.crop((0, 0, 320, 240))
                bot_tex = _pad_pow2(bpan, 1024, 256)
                bot_frame_type = "slowscroll"
        else:
            bot_320 = _veil_bottom(fit_with_transform(bot_im_raw, 320, 240, bot_ox, bot_oy, bot_zm, dark_rgb), dark_rgb, accent_rgb)
            bot_tex = _pad_pow2(bot_320, 512, 256)
            bot_frame_type = "single"

    top_tex.save(bdir / "top.png", "PNG")
    bot_tex.save(bdir / "bottom.png", "PNG")
    _make_icon(top_im_raw, accent_rgb, 48).save(bdir / "icon48.png", "PNG")
    _make_icon(top_im_raw, accent_rgb, 24).save(bdir / "icon24.png", "PNG")

    prev_path = bdir / "preview.png"
    mock_path = bdir / "hinge_mockup.png"
    _make_anemone_preview(top_400_prev, bot_320, accent_rgb, dark_rgb).save(prev_path, "PNG")
    _make_hinge_mockup(top_400_prev, bot_320, accent_rgb, hinge_gap).save(mock_path, "PNG")

    # Audio BCSTM (with fast content-addressed cache & safe reuse from previous verified ZIP)
    include_bgm = bool(cfg.get("bgm_enabled", True))
    reuse_bgm = bool(cfg.get("reuse_existing_bgm", True))
    audio_src = Path(src.get("audio_path") or src.get("video_path") or "")
    bcstm_path = bdir / "bgm.bcstm"
    if include_bgm:
        start_s = float(cfg.get("bgm_start_sec", 0.0))
        max_s = float(cfg.get("bgm_max_sec", BCSTM_MAX_SAFE_DURATION_SEC))
        gain_db = float(cfg.get("bgm_gain_db", -1.5))
        reused = False
        cache_bcstm = None
        if audio_src.is_file():
            sig_raw = f"{audio_src.resolve()}|{audio_src.stat().st_size}|{audio_src.stat().st_mtime_ns}|{start_s:.2f}|{max_s:.2f}|{gain_db:.2f}"
            sig_hash = hashlib.sha256(sig_raw.encode("utf-8")).hexdigest()[:20]
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_bcstm = CACHE_DIR / f"bcstm_{sig_hash}.bcstm"
            if reuse_bgm and cache_bcstm.is_file():
                shutil.copy2(cache_bcstm, bcstm_path)
                _log(f"Reused cached stereo bgm.bcstm ({bcstm_path.stat().st_size/1024/1024:.2f} MB).")
                reused = True

        if not reused and reuse_bgm:
            prev_zip_str = (proj.get("build") or {}).get("zip_3ds_path") or ""
            prev_zip = Path(prev_zip_str) if prev_zip_str else None
            if prev_zip and prev_zip.is_file():
                try:
                    with zipfile.ZipFile(prev_zip, "r") as zf:
                        if "bgm.bcstm" in zf.namelist():
                            bcstm_path.write_bytes(zf.read("bgm.bcstm"))
                            vchk = validate_3ds_bcstm(bcstm_path, run_decode_test=False)
                            if vchk["passed"]:
                                if cache_bcstm is not None and not cache_bcstm.exists():
                                    shutil.copy2(bcstm_path, cache_bcstm)
                                _log(f"Reused verified stereo bgm.bcstm from {prev_zip.name} ({bcstm_path.stat().st_size/1024/1024:.2f} MB).")
                                reused = True
                except Exception:
                    pass

        if not reused:
            if audio_src.is_file():
                encode_safe_stereo_bcstm(
                    audio_src,
                    bcstm_path,
                    start_sec=start_s,
                    max_sec=max_s,
                    gain_db=gain_db,
                    log_cb=_log,
                )
                if cache_bcstm is not None:
                    shutil.copy2(bcstm_path, cache_bcstm)
            else:
                include_bgm = False
                if bcstm_path.exists():
                    bcstm_path.unlink()
    else:
        include_bgm = False
        if bcstm_path.exists():
            bcstm_path.unlink()

    rc_path = bdir / "theme.rc"
    _write_theme_rc(
        rc_path,
        short_title=proj.get("short_title") or proj["id"],
        long_title=proj.get("title") or proj["id"],
        publisher=proj.get("provider") or "Handheld Studio",
        top_frame=top_frame_type,
        bottom_frame=bot_frame_type,
        pal=pal,
        include_bgm=include_bgm,
    )

    raw_zip = bdir / "raw_kame.zip"
    zip_name = cfg.get("zip_name") or f"{proj['id']}.zip"
    if not zip_name.endswith(".zip"):
        zip_name += ".zip"
    final_zip = bdir / zip_name

    _log("Compiling 3DS theme via kame-tools...")
    res = subprocess.run(
        [kame, "make3dstheme", "-c", str(rc_path), "-o", str(raw_zip)],
        capture_output=True,
        text=True,
        timeout=60,
        **subproc_kwargs(),
    )
    if res.returncode != 0 or not raw_zip.exists():
        raise RuntimeError(f"kame-tools failed: {res.stderr.strip() or res.stdout.strip()}")

    with zipfile.ZipFile(raw_zip, "r") as zin, zipfile.ZipFile(final_zip, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            tname = "body_LZ.bin" if item.filename.lower() == "body_lz.bin" else item.filename
            comp = zipfile.ZIP_STORED if tname == "bgm.bcstm" else zipfile.ZIP_DEFLATED
            zout.writestr(tname, data, compress_type=comp)
        zout.write(prev_path, "preview.png", compress_type=zipfile.ZIP_DEFLATED)

    # Mandatory kame-tools round-trip extract check + full validator gate
    _log("Running strict 3DS pre-flight safety gate (CSTM stereo + decode + ZIP)...")
    vdir = bdir / "verify_extract"
    if vdir.exists():
        shutil.rmtree(vdir)
    vdir.mkdir(parents=True, exist_ok=True)
    ext_res = subprocess.run(
        [kame, "extract3dstheme", "-i", str(final_zip), "-o", str(vdir / "out.rc"), "-r", str(vdir)],
        capture_output=True,
        text=True,
        timeout=60,
        **subproc_kwargs(),
    )
    val = validate_3ds_zip(final_zip, require_bgm=include_bgm)
    val["checks"].append(
        {
            "name": "kame_roundtrip_extract",
            "ok": ext_res.returncode == 0 and (vdir / "out.rc").exists(),
            "detail": "kame-tools extract3dstheme round-trip OK" if ext_res.returncode == 0 else ext_res.stderr.strip()[:160],
            "severity": "error",
        }
    )
    val["errors"] = [c["detail"] for c in val["checks"] if not c["ok"] and c["severity"] == "error"]
    val["passed"] = len(val["errors"]) == 0

    proj["build"]["last_built_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    proj["build"]["zip_3ds_path"] = str(final_zip)
    proj["build"]["preview_3ds_path"] = str(prev_path)
    proj["build"]["hinge_mockup_path"] = str(mock_path)
    proj["build"]["validation_3ds"] = val
    proj["theme_3ds"]["preview_dirty"] = False
    save_project(proj)

    if not val["passed"]:
        raise RuntimeError("3DS safety gate FAILED: " + "; ".join(val["errors"]))
    _log(f"3DS build PASSED safety gate: {final_zip.name} ({final_zip.stat().st_size/1024/1024:.2f} MB)")
    return {"zip_path": str(final_zip), "validation": val}
