"""PS Vita Dynamic Video Theme (VTA) Builder — Multi-page VTV1 zlib encoder,
8-bit indexed PNG generator, 48kHz AT9 BGM encoder, theme.xml composer,
and mandatory pre-flight safety validation.
"""
from __future__ import annotations

import math
import hashlib
import shutil
import struct
import subprocess
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .config import AT9_HARD_MAX_BYTES, CACHE_DIR, PSV_BASE_ICONS_DIR, resolve_tools, subproc_kwargs
from .media import extract_clip_rgba, extract_frame, prepare_stereo_wav
from .models import DEFAULT_PSV_BUBBLES, project_dir, save_project
from .validator import validate_psv_theme

PSV_REQUIRED_ICONS = [
    ("icon_web.png", (128, 128), "W"),
    ("icon_calendar.png", (128, 128), "C"),
    ("icon_photos.png", (128, 128), "P"),
    ("icon_mail.png", (128, 128), "M"),
    ("icon_friends.png", (128, 128), "F"),
    ("icon_cma.png", (128, 128), "A"),
    ("icon_messages.png", (128, 128), "G"),
    ("icon_music.png", (128, 128), "♪"),
    ("icon_near.png", (128, 128), "N"),
    ("icon_parental.png", (128, 128), "L"),
    ("icon_party.png", (128, 128), "Y"),
    ("icon_ps3link.png", (128, 128), "3"),
    ("icon_ps4link.png", (128, 128), "4"),
    ("icon_power.png", (128, 128), "O"),
    ("icon_settings.png", (128, 128), "S"),
    ("icon_trophy.png", (128, 128), "T"),
    ("icon_videos.png", (128, 128), "V"),
    ("icon_store.png", (128, 128), "B"),
    ("icon_welcome.png", (128, 128), "H"),
    ("icon_pano.png", (128, 128), "R"),
    ("icon_pkg.png", (128, 128), "K"),
    ("basePage.png", (22, 22), ""),
    ("curPage.png", (22, 22), "*"),
    ("notice.png", (120, 110), "!"),
    ("notices.png", (120, 110), "."),
]

PSV_ICON_SPECS: Dict[str, Tuple[int, int, str]] = {fn: (sz[0], sz[1], g) for fn, sz, g in PSV_REQUIRED_ICONS}
# Deterministic per-slot hue offsets (in degrees) so every icon stays distinct within a harmonized tone family
PSV_SLOT_HUE_OFFSETS: Dict[str, float] = {
    fn: ((idx * 37) % 11 - 5) * 8.0 for idx, (fn, _, _) in enumerate(PSV_REQUIRED_ICONS)
}


def _hex_to_rgb_psv(h: str, fallback: Tuple[int, int, int] = (51, 255, 204)) -> Tuple[int, int, int]:
    s = (h or "").strip().lstrip("#")
    if len(s) == 8:
        s = s[2:]
    if len(s) >= 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def _hex_to_argb_psv(h: str, fallback: str = "ff33ffcc") -> str:
    s = (h or "").strip().lstrip("#").lower()
    if len(s) == 6:
        return "ff" + s
    if len(s) == 8:
        return s
    return fallback


def _rgb_to_hsv_np(rgb: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    v = maxc
    deltac = maxc - minc
    s = np.where(maxc > 1e-6, deltac / np.maximum(maxc, 1e-6), 0.0)
    h = np.zeros_like(maxc)
    mask = deltac > 1e-6
    rc = np.where(mask, (maxc - r) / np.maximum(deltac, 1e-6), 0.0)
    gc = np.where(mask, (maxc - g) / np.maximum(deltac, 1e-6), 0.0)
    bc = np.where(mask, (maxc - b) / np.maximum(deltac, 1e-6), 0.0)
    h = np.where(mask & (r == maxc), bc - gc, h)
    h = np.where(mask & (g == maxc) & (r != maxc), 2.0 + rc - bc, h)
    h = np.where(mask & (b == maxc) & (r != maxc) & (g != maxc), 4.0 + gc - rc, h)
    h = (h / 6.0) % 1.0
    return h, s, v


def _hsv_to_rgb_np(h: np.ndarray, s: np.ndarray, v: np.ndarray) -> np.ndarray:
    i = np.floor(h * 6.0).astype(np.int32)
    f = (h * 6.0) - i
    p = v * (1.0 - s)
    q = v * (1.0 - s * f)
    t = v * (1.0 - s * (1.0 - f))
    i = i % 6
    r = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [v, q, p, p, t, v])
    g = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [t, v, v, q, p, p])
    b = np.select([i == 0, i == 1, i == 2, i == 3, i == 4, i == 5], [p, p, t, v, v, q])
    return np.stack([r, g, b], axis=-1)


def _eval_gradient_field(h: int, w: int, bcfg: Dict[str, Any]) -> np.ndarray:
    """Compute a smooth (h, w, 3) float32 [0..1] 2- or 3-stop gradient field (conic / linear / radial)."""
    c1 = np.array(_hex_to_rgb_psv(bcfg.get("grad_color1", "#38b6ff"), (56, 182, 255)), dtype=np.float32) / 255.0
    c2 = np.array(_hex_to_rgb_psv(bcfg.get("grad_color2", "#ff47c2"), (255, 71, 194)), dtype=np.float32) / 255.0
    use3 = bool(bcfg.get("grad_use3", False))
    c3 = np.array(_hex_to_rgb_psv(bcfg.get("grad_color3", "#ffe066"), (255, 224, 102)), dtype=np.float32) / 255.0
    angle = math.radians(float(bcfg.get("grad_angle", 135) or 0))
    style = (bcfg.get("grad_style") or "conic").strip().lower()

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / max(1.0, w - 1.0)) * 2.0 - 1.0
    ny = (yy / max(1.0, h - 1.0)) * 2.0 - 1.0

    if style == "radial":
        t = np.clip(np.sqrt(nx * nx + ny * ny) / 0.92, 0.0, 1.0)
    elif style == "linear":
        proj = nx * math.cos(angle) + ny * math.sin(angle)
        t = np.clip((proj + 1.0) * 0.5, 0.0, 1.0)
    else:  # seamless symmetric conic sweep around the circle (zero seam on neon rings!)
        ang = (np.arctan2(ny, nx) - angle) % (2.0 * math.pi)
        u = ang / (2.0 * math.pi)  # [0, 1)
        t = 1.0 - np.abs(2.0 * u - 1.0)  # 0 -> 1 -> 0 seamlessly

    if use3:
        t1 = np.clip(t * 2.0, 0.0, 1.0)[..., None]
        t2 = np.clip((t - 0.5) * 2.0, 0.0, 1.0)[..., None]
        low = c1 * (1.0 - t1) + c2 * t1
        high = c2 * (1.0 - t2) + c3 * t2
        return np.where(t[..., None] <= 0.5, low, high)
    return c1 * (1.0 - t[..., None]) + c2 * t[..., None]


def _apply_bubble_color_grade(
    im: Image.Image, bcfg: Dict[str, Any], keep_alpha: bool = False, filename: str = ""
) -> Image.Image:
    hue = float(bcfg.get("hue_shift", 0) or 0)
    sat = max(0.0, min(200.0, float(bcfg.get("saturation", 100) if bcfg.get("saturation") is not None else 100))) / 100.0
    bri = max(40.0, min(160.0, float(bcfg.get("brightness", 100) if bcfg.get("brightness") is not None else 100))) / 100.0
    mode = (bcfg.get("tint_mode") or "hsv").strip().lower()
    if mode == "hsv" and abs(hue) < 0.5 and abs(sat - 1.0) < 0.01 and abs(bri - 1.0) < 0.01:
        return im.convert("RGBA") if keep_alpha else im.convert("RGB")

    rgba = im.convert("RGBA")
    arr = np.asarray(rgba, dtype=np.float32)
    rgb = arr[..., :3] / 255.0
    alpha = arr[..., 3:4]

    if mode == "gradient":
        c_dark = np.array(_hex_to_rgb_psv(bcfg.get("tint_dark", "#101224"), (16, 18, 36)), dtype=np.float32) / 255.0
        grad_rgb = _eval_gradient_field(arr.shape[0], arr.shape[1], bcfg)
        lum = np.clip((0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) * bri, 0.0, 1.0)
        mid = np.clip(lum / 0.78, 0.0, 1.0)[..., None]
        hi = np.clip((lum - 0.78) / 0.22, 0.0, 1.0)[..., None]
        out_rgb = c_dark * (1.0 - mid) + grad_rgb * mid
        out_rgb = out_rgb * (1.0 - hi * 0.72) + np.ones(3, dtype=np.float32) * (hi * 0.72)
        if abs(hue) >= 0.5 or abs(sat - 1.0) >= 0.01:
            h, s, v = _rgb_to_hsv_np(out_rgb)
            out_rgb = _hsv_to_rgb_np((h + hue / 360.0) % 1.0, np.clip(s * sat, 0.0, 1.0), v)
    elif mode == "harmonize":
        # Cohesive multi-color tone: keeps each icon & inner detail in distinct analogous hues around tint_color,
        # while subtly tinting dark interiors to tint_dark so all 21 bubbles feel bespoke yet varied!
        c_dark = np.array(_hex_to_rgb_psv(bcfg.get("tint_dark", "#101224"), (16, 18, 36)), dtype=np.float32) / 255.0
        c_acc = np.array(_hex_to_rgb_psv(bcfg.get("tint_color", "#33ffcc"), (51, 255, 204)), dtype=np.float32) / 255.0
        th, ts, _ = _rgb_to_hsv_np(c_acc.reshape(1, 1, 3))
        target_h = (float(th[0, 0]) + hue / 360.0) % 1.0
        slot_deg = PSV_SLOT_HUE_OFFSETS.get(filename, 0.0)
        h0, s0, v0 = _rgb_to_hsv_np(rgb)
        # Signed angular offset of each source pixel relative to CyberGirl's cyan anchor (~0.48)
        rel = ((h0 - 0.48 + 0.5) % 1.0) - 0.5  # [-0.5, +0.5]
        # Compress full rainbow into a lush +/- 48 deg analogous palette + per-bubble slot offset (+/- 32 deg)
        h_new = (target_h + rel * 0.27 + (slot_deg / 360.0)) % 1.0
        s_new = np.clip(s0 * (0.72 + 0.35 * float(ts[0, 0])) * sat, 0.0, 1.0)
        v_new = np.clip(v0 * bri, 0.0, 1.0)
        fg_rgb = _hsv_to_rgb_np(h_new, s_new, v_new)
        # Lift dark interior toward theme's tint_dark while leaving bright neon strokes crisp
        lum = np.clip(v0, 0.0, 1.0)[..., None]
        dark_w = np.clip((0.28 - lum) / 0.28, 0.0, 1.0)
        out_rgb = fg_rgb * (1.0 - dark_w * 0.85) + c_dark * (dark_w * 0.85)
    elif mode == "duotone":
        c_dark = np.array(_hex_to_rgb_psv(bcfg.get("tint_dark", "#101224"), (16, 18, 36)), dtype=np.float32) / 255.0
        c_acc = np.array(_hex_to_rgb_psv(bcfg.get("tint_color", "#33ffcc"), (51, 255, 204)), dtype=np.float32) / 255.0
        lum = np.clip((0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) * bri, 0.0, 1.0)
        # Smooth 3-stop ramp: dark -> accent -> specular white highlight
        mid = np.clip(lum / 0.78, 0.0, 1.0)[..., None]
        hi = np.clip((lum - 0.78) / 0.22, 0.0, 1.0)[..., None]
        out_rgb = c_dark * (1.0 - mid) + c_acc * mid
        out_rgb = out_rgb * (1.0 - hi * 0.78) + np.ones(3, dtype=np.float32) * (hi * 0.78)
        if abs(hue) >= 0.5 or abs(sat - 1.0) >= 0.01:
            h, s, v = _rgb_to_hsv_np(out_rgb)
            out_rgb = _hsv_to_rgb_np((h + hue / 360.0) % 1.0, np.clip(s * sat, 0.0, 1.0), v)
    elif mode == "mono_tint":
        c_acc = np.array(_hex_to_rgb_psv(bcfg.get("tint_color", "#33ffcc"), (51, 255, 204)), dtype=np.float32) / 255.0
        th, ts, _ = _rgb_to_hsv_np(c_acc.reshape(1, 1, 3))
        h0, s0, v0 = _rgb_to_hsv_np(rgb)
        h_new = np.full_like(h0, (float(th[0, 0]) + hue / 360.0) % 1.0)
        s_new = np.clip(np.maximum(s0 * 0.75, 0.32) * float(ts[0, 0]) * sat, 0.0, 1.0)
        v_new = np.clip(v0 * bri, 0.0, 1.0)
        out_rgb = _hsv_to_rgb_np(h_new, s_new, v_new)
    else:
        h, s, v = _rgb_to_hsv_np(rgb)
        h = (h + hue / 360.0) % 1.0
        s = np.clip(s * sat, 0.0, 1.0)
        v = np.clip(v * bri, 0.0, 1.0)
        out_rgb = _hsv_to_rgb_np(h, s, v)

    out_u8 = np.clip(out_rgb * 255.0, 0, 255).astype(np.uint8)
    if keep_alpha:
        out_rgba = np.concatenate([out_u8, np.clip(alpha, 0, 255).astype(np.uint8)], axis=-1)
        return Image.fromarray(out_rgba, "RGBA")
    return Image.fromarray(out_u8, "RGB")


def _star_points(cx: float, cy: float, r_out: float, r_in: float, pts: int = 5) -> List[Tuple[float, float]]:
    out = []
    for i in range(pts * 2):
        ang = -math.pi / 2 + i * math.pi / pts
        r = r_out if i % 2 == 0 else r_in
        out.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    return out


def _heart_points(cx: float, cy: float, scale: float) -> List[Tuple[float, float]]:
    pts = []
    for k in range(36):
        t = k * 2 * math.pi / 36
        x = 16 * (math.sin(t) ** 3)
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * scale, cy + y * scale))
    return pts


def _render_procedural_notice(is_active: bool, shape: str, bcfg: Dict[str, Any]) -> Image.Image:
    """Render a crisp 2x-supersampled 120x110 PS Vita corner notification bubble."""
    W, H = 240, 220
    dark = _hex_to_rgb_psv(bcfg.get("tint_dark", "#101224"), (16, 18, 36))
    acc = _hex_to_rgb_psv(bcfg.get("tint_color", "#33ffcc"), (51, 255, 204))
    glow = _hex_to_rgb_psv(bcfg.get("notice_glow_color", bcfg.get("tint_color", "#33ffcc")), acc)

    # Rich radial backdrop (Vita crops top-right corner arc)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dist = np.sqrt(((xx - W * 0.54) / (W * 0.65)) ** 2 + ((yy - H * 0.44) / (H * 0.65)) ** 2)
    f = np.clip(1.0 - dist, 0.0, 1.0)[..., None]
    c_in = np.array(acc if is_active else tuple(int(d * 0.55 + a * 0.45) for d, a in zip(dark, acc)), dtype=np.float32)
    c_out = np.array(tuple(int(d * 0.72 + g * 0.28) for d, g in zip(dark, glow)) if is_active else dark, dtype=np.float32)
    bg = np.clip(c_out * (1.0 - f) + c_in * f, 0, 255).astype(np.uint8)
    im = Image.fromarray(bg, "RGB").convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)

    cx, cy = 128, 96
    fill_main = (*acc, 225) if is_active else (*tuple(int(d * 0.35 + a * 0.65) for d, a in zip(dark, acc)), 190)
    rim_col = (255, 255, 255, 235) if is_active else (*acc, 210)
    if shape == "star":
        dr.polygon(_star_points(cx, cy, 56, 26, 5), fill=fill_main, outline=rim_col)
    elif shape == "heart":
        dr.polygon(_heart_points(cx, cy + 4, 2.9), fill=fill_main, outline=rim_col)
    elif shape == "diamond":
        dr.polygon([(cx, cy - 54), (cx + 50, cy), (cx, cy + 54), (cx - 50, cy)], fill=fill_main, outline=rim_col)
    elif shape == "cat":
        dr.polygon([(cx - 42, cy - 10), (cx - 48, cy - 56), (cx - 10, cy - 34)], fill=fill_main, outline=rim_col)
        dr.polygon([(cx + 42, cy - 10), (cx + 48, cy - 56), (cx + 10, cy - 34)], fill=fill_main, outline=rim_col)
        dr.ellipse([cx - 46, cy - 36, cx + 46, cy + 44], fill=fill_main, outline=rim_col, width=5)
    else:  # circle
        dr.ellipse([cx - 50, cy - 50, cx + 50, cy + 50], fill=fill_main, outline=rim_col, width=6)

    # Top glass gloss
    dr.ellipse([cx - 38, cy - 44, cx + 38, cy - 2], fill=(255, 255, 255, 72))
    out = Image.alpha_composite(im, ov).convert("RGB")
    return out.resize((120, 110), Image.Resampling.LANCZOS)


def _render_procedural_page_dot(is_cur: bool, shape: str, bcfg: Dict[str, Any]) -> Image.Image:
    """Render a crisp 4x-supersampled 22x22 RGBA PS Vita page indicator dot."""
    S = 88
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    acc = _hex_to_rgb_psv(bcfg.get("indicator_color", bcfg.get("tint_color", "#33ffcc")), (51, 255, 204))
    cx = cy = S // 2
    fill = (*acc, 248) if is_cur else (235, 242, 255, 130)
    outline = (255, 255, 255, 240) if is_cur else (*acc, 185)
    r = 30 if is_cur else 21
    if shape == "star":
        dr.polygon(_star_points(cx, cy, r + 4, (r + 4) * 0.45, 4), fill=fill, outline=outline)
    elif shape == "diamond":
        dr.polygon([(cx, cy - r - 2), (cx + r + 2, cy), (cx, cy + r + 2), (cx - r - 2, cy)], fill=fill, outline=outline)
    elif shape == "heart":
        dr.polygon(_heart_points(cx, cy + 2, r / 15.0), fill=fill, outline=outline)
    elif shape == "square":
        dr.rounded_rectangle([cx - r, cy - r, cx + r, cy + r], radius=8, fill=fill, outline=outline, width=4)
    else:
        dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=outline, width=4)
    return im.resize((22, 22), Image.Resampling.LANCZOS)


def _apply_bubble_ring(im: Image.Image, filename: str, bcfg: Dict[str, Any]) -> Image.Image:
    ring = (bcfg.get("ring_style") or "none").strip().lower()
    if ring == "none" or filename in ("basePage.png", "curPage.png"):
        return im
    acc = _hex_to_rgb_psv(bcfg.get("tint_color", "#33ffcc"), (51, 255, 204))
    w, h = im.size
    S = 2
    ov = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)

    if filename in ("notices.png", "notice.png"):
        # Curved inner glow accent suited to PS Vita's top-right notification bubble
        if ring in ("neon", "double"):
            dr.arc([12, -40, w * S + 40, h * S - 12], start=90, end=185, fill=(*acc, 220), width=7)
            if ring == "double":
                dr.arc([24, -28, w * S + 28, h * S - 24], start=90, end=185, fill=(255, 255, 255, 195), width=3)
        elif ring == "glossy":
            dr.ellipse([28, 10, w * S - 14, h * S // 2], fill=(255, 255, 255, 58))
        elif ring == "pixel":
            for deg in range(96, 180, 10):
                ang = math.radians(deg)
                px = int(w * S - 10 + math.cos(ang) * (w * S * 0.72))
                py = int(10 + math.sin(ang) * (h * S * 0.72))
                dr.rectangle([px - 4, py - 4, px + 4, py + 4], fill=(*acc, 225))
    else:
        # 128x128 LiveArea bubble (inscribed inside r=58px so Vita circular crop never clips ring!)
        cx = cy = (w * S) // 2
        r = 114  # 57px in 128px space
        if ring == "glossy":
            dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255, 210), width=6)
            dr.ellipse([cx - r + 14, cy - r + 10, cx + r - 14, cy - 6], fill=(255, 255, 255, 52))
        elif ring == "neon":
            glow_layer = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
            ImageDraw.Draw(glow_layer).ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*acc, 210), width=14)
            glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=6))
            ov = Image.alpha_composite(ov, glow_layer)
            dr = ImageDraw.Draw(ov)
            dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255, 235), width=4)
        elif ring == "double":
            dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*acc, 235), width=6)
            dr.ellipse([cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14], outline=(255, 255, 255, 210), width=3)
        elif ring == "pixel":
            for k in range(28):
                ang = k * 2 * math.pi / 28
                px = int(round(cx + math.cos(ang) * (r - 2)))
                py = int(round(cy + math.sin(ang) * (r - 2)))
                col = (*acc, 240) if k % 2 == 0 else (255, 255, 255, 225)
                dr.rectangle([px - 5, py - 5, px + 5, py + 5], fill=col)

    ov_small = ov.resize((w, h), Image.Resampling.LANCZOS)
    return Image.alpha_composite(im.convert("RGBA"), ov_small).convert("RGB")


def render_psv_bubble_asset(filename: str, bubbles_cfg: Optional[Dict[str, Any]] = None) -> Image.Image:
    """Render any of the 25 PS Vita bubble/notification/page-dot assets with custom overrides,
    hue/saturation/brightness shifting, duotone/mono tinting, procedural shapes, and ring overlays.
    """
    bcfg = {**DEFAULT_PSV_BUBBLES, **(bubbles_cfg or {})}
    spec = PSV_ICON_SPECS.get(filename)
    w, h, glyph = spec if spec else (128, 128, "")
    is_page_dot = filename in ("basePage.png", "curPage.png")
    is_notice = filename in ("notices.png", "notice.png")

    custom_map = bcfg.get("custom_icons") or {}
    custom_path = Path(custom_map.get(filename) or "") if custom_map.get(filename) else None

    if custom_path and custom_path.is_file():
        with Image.open(custom_path) as cim:
            if is_page_dot:
                im = ImageOps.fit(cim.convert("RGBA"), (w, h), method=Image.Resampling.LANCZOS)
            else:
                im = ImageOps.fit(cim.convert("RGB"), (w, h), method=Image.Resampling.LANCZOS)
        # Apply global grade + ring so custom uploads can also harmonize if desired
        im = _apply_bubble_color_grade(im, bcfg, keep_alpha=is_page_dot, filename=filename)
        return _apply_bubble_ring(im, filename, bcfg)

    if is_notice and (bcfg.get("notice_shape") or "base") != "base":
        im = _render_procedural_notice(filename == "notice.png", bcfg["notice_shape"], bcfg)
        return _apply_bubble_ring(im, filename, bcfg)

    if is_page_dot and (bcfg.get("page_dot_shape") or "base") != "base":
        return _render_procedural_page_dot(filename == "curPage.png", bcfg["page_dot_shape"], bcfg)

    base_fp = PSV_BASE_ICONS_DIR / filename
    if base_fp.is_file():
        with Image.open(base_fp) as bim:
            im = bim.convert("RGBA") if is_page_dot else bim.convert("RGB")
        if im.size != (w, h):
            im = ImageOps.fit(im, (w, h), method=Image.Resampling.LANCZOS)
        im = _apply_bubble_color_grade(im, bcfg, keep_alpha=is_page_dot, filename=filename)
        return _apply_bubble_ring(im, filename, bcfg)

    # Clean-room fallback if base asset directory is absent
    dark = _hex_to_rgb_psv(bcfg.get("tint_dark", "#101224"), (16, 18, 36))
    acc = _hex_to_rgb_psv(bcfg.get("tint_color", "#33ffcc"), (51, 255, 204))
    if is_page_dot:
        return _render_procedural_page_dot(filename == "curPage.png", "circle", bcfg)
    if is_notice:
        return _render_procedural_notice(filename == "notice.png", "circle", bcfg)
    im = Image.new("RGB", (w, h), dark)
    dr = ImageDraw.Draw(im)
    pad = max(2, w // 12)
    dr.ellipse([pad, pad, w - pad - 1, h - pad - 1], fill=dark, outline=acc, width=max(2, w // 24))
    dr.ellipse([w // 3, h // 3, w - w // 3, h - h // 3], outline=acc, width=max(2, w // 32))
    return _apply_bubble_ring(im, filename, bcfg)


def save_psv_bubble_asset(im: Image.Image, filename: str, out_path: Path) -> Path:
    if filename in ("basePage.png", "curPage.png"):
        im.convert("RGBA").save(out_path, format="PNG", optimize=True)
        return out_path
    to_index8_png(im, out_path)
    # Enforce Sony / vtatheme hard 64 KB icon limit
    if out_path.stat().st_size > 65536:
        q = im.convert("RGB").quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        q.save(out_path, format="PNG", optimize=True)
    return out_path


def _ensure_psv_icons(
    out_dir: Path,
    bubbles_cfg: Optional[Dict[str, Any]] = None,
) -> None:
    """Render all 25 PS Vita system icons, notification bubbles, and page dots honoring custom styles."""
    for fname, _, _ in PSV_REQUIRED_ICONS:
        im = render_psv_bubble_asset(fname, bubbles_cfg)
        save_psv_bubble_asset(im, fname, out_dir / fname)


def to_index8_png(im: Image.Image, out_path: Path) -> Path:
    q = im.convert("RGB").quantize(
        colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG
    )
    q.save(out_path, format="PNG", optimize=True)
    return out_path


def write_vtv(frames_rgb: List[Image.Image], width: int, height: int, fps: float, out_path: Path) -> Dict[str, Any]:
    if not frames_rgb:
        raise ValueError("No frames provided for VTV1 encoding")

    # Global shared 256-color palette sampled across the clip -> flicker-free & crisp
    sample_idx = np.linspace(0, len(frames_rgb) - 1, min(8, len(frames_rgb)), dtype=int)
    mos = Image.new("RGB", (width * len(sample_idx), height))
    for k, si in enumerate(sample_idx):
        mos.paste(frames_rgb[int(si)], (k * width, 0))
    pal_im = mos.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    pal_rgb = pal_im.getpalette() or []
    if len(pal_rgb) < 768:
        pal_rgb = pal_rgb + [0] * (768 - len(pal_rgb))
    pal_rgba = bytearray(1024)
    for c in range(256):
        pal_rgba[4 * c + 0] = pal_rgb[3 * c + 0]
        pal_rgba[4 * c + 1] = pal_rgb[3 * c + 1]
        pal_rgba[4 * c + 2] = pal_rgb[3 * c + 2]
        pal_rgba[4 * c + 3] = 255

    frame_blobs: List[bytes] = []
    for im in frames_rgb:
        q = im.quantize(palette=pal_im, dither=Image.Dither.NONE)
        pix = q.tobytes()
        if len(pix) != width * height:
            raise RuntimeError(f"Frame pixel size mismatch: {len(pix)} != {width * height}")
        zdata = zlib.compress(bytes(pal_rgba) + pix, level=4)
        frame_blobs.append(struct.pack("<II", 1, len(zdata)) + zdata)

    cur_off = 32 + (len(frame_blobs) + 1) * 4
    offsets: List[int] = []
    for b in frame_blobs:
        offsets.append(cur_off)
        cur_off += len(b)
    offsets.append(cur_off)

    fps_k = int(round(fps * 1000))
    with open(out_path, "wb") as f:
        f.write(struct.pack("<4sHHIIIIII", b"VTV1", width, height, len(frame_blobs), fps_k, 0, 0, 0, 0))
        for off in offsets:
            f.write(struct.pack("<I", off))
        for b in frame_blobs:
            f.write(b)

    return {
        "file": out_path.name,
        "frames": len(frame_blobs),
        "fps": fps,
        "size_bytes": out_path.stat().st_size,
        "max_frame_kb": round(max(len(b) for b in frame_blobs) / 1024.0, 1),
    }


def encode_psv_at9(
    audio_in: str | Path,
    out_at9: str | Path,
    gain_db: float = -6.0,
    max_sec: Optional[float] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Path:
    at9_bin = resolve_tools().get("at9")
    if not at9_bin:
        raise RuntimeError("at9 encoder binary not found")
    out_p = Path(out_at9)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hts_at9_") as td:
        wav_p = Path(td) / "bgm_48k.wav"
        if log_cb:
            log_cb(f"Preparing 48kHz stereo WAV for PS Vita AT9 (gain {gain_db:+.1f} dB)...")
        prepare_stereo_wav(audio_in, wav_p, sample_rate=48000, max_sec=max_sec, gain_db=gain_db)
        if log_cb:
            log_cb("Encoding ATRAC9 via at9codec (--vita-system-bgm --loop; full songs may take ~1-2 min)...")
        res = subprocess.run(
            [at9_bin, "encode", "--vita-system-bgm", "--loop", str(wav_p), str(out_p)],
            capture_output=True,
            text=True,
            timeout=420,
            **subproc_kwargs(),
        )
        if res.returncode != 0 or not out_p.exists():
            raise RuntimeError(f"at9 encode failed: {res.stderr.strip() or res.stdout.strip()}")
    return out_p


VTA_VALID_SCROLL_EFFECTS = {
    "stay_put", "stairs", "cascade", "wave", "chomp", "vortex", "scatter",
    "cube_out", "cube_in", "hinge", "card", "blinds", "spin", "shrink", "fade",
}
VTA_VALID_EASES = {"linear", "in", "out", "inOut", "outBack"}
VTA_VALID_MOTION = {"off", "float", "turn", "both"}
VTA_VALID_LAYOUT = {"grid", "book", "sphere", "sphereInside"}
VTA_VALID_APP_FX = {"stock", "cube_in", "shrink"}


def _build_custom_animations_xml(anim_cfg: Optional[Dict[str, Any]]) -> str:
    """Build spec-compliant <m_customAnimations> XML for vtatheme.suprx (Slyfalco/vtatheme)."""
    if not anim_cfg:
        return ""
    scroll_fx = str(anim_cfg.get("scroll_effect") or "stock").strip()
    ease = str(anim_cfg.get("scroll_ease") or "out").strip()
    if ease not in VTA_VALID_EASES:
        ease = "out"
    try:
        intensity = max(0.2, min(2.0, float(anim_cfg.get("scroll_intensity", 1.0))))
    except Exception:
        intensity = 1.0
    motion = str(anim_cfg.get("motion_depth") or "off").strip()
    if motion not in VTA_VALID_MOTION:
        motion = "off"
    layout = str(anim_cfg.get("icon_layout") or "grid").strip()
    if layout not in VTA_VALID_LAYOUT:
        layout = "grid"
    app_fx = str(anim_cfg.get("app_page_effect") or "stock").strip()
    if app_fx not in VTA_VALID_APP_FX:
        app_fx = "stock"

    children: List[str] = []
    scroll_attr = ""
    if scroll_fx == "random":
        scroll_attr = ' scroll="1"'
        children.append(
            f'        <ScrollAnimation id="1" effects="cube_out cascade wave card" random="1" intensity="{intensity:.2f}" ease="{ease}"/>'
        )
    elif scroll_fx in VTA_VALID_SCROLL_EFFECTS:
        scroll_attr = ' scroll="1"'
        children.append(
            f'        <ScrollAnimation id="1" effects="{scroll_fx}" intensity="{intensity:.2f}" ease="{ease}"/>'
        )
    if motion != "off":
        children.append(f'        <MotionDepth style="{motion}" strength="normal"/>')
    if layout != "grid":
        children.append(f'        <IconLayout layout="{layout}" strength="normal" folders="grid"/>')
    if app_fx != "stock":
        children.append(f'        <AppPageAnimation effects="{app_fx}"/>')

    if not children:
        return ""
    return f"""      <m_customAnimations{scroll_attr}>
{chr(10).join(children)}
      </m_customAnimations>\n"""


def _build_theme_xml(
    theme_id: str,
    title: str,
    provider: str,
    vtv_files: List[str],
    include_bgm: bool,
    accent_hex: str = "ff33ffcc",
    dark_hex: str = "ff090812",
    anim_cfg: Optional[Dict[str, Any]] = None,
) -> str:
    bg_params = []
    effects = []
    for idx, vtv_name in enumerate(vtv_files, 1):
        bg_params.append(
            f"""      <BackgroundParam>
        <m_thumbnailFilePath>bg{idx}t.png</m_thumbnailFilePath>
        <m_imageFilePath>bg{idx}.png</m_imageFilePath>
        <m_waveType>11</m_waveType>
        <m_hideImage>1</m_hideImage>
        <m_effects>{idx}</m_effects>
        <m_fontColor>ffebfffc</m_fontColor>
        <m_fontShadow>1</m_fontShadow>
      </BackgroundParam>"""
        )
        effects.append(
            f"""        <Effect id="{idx}" image="{xml_escape(vtv_name)}" attach="background" depth="behindImage" hideWave="1" start="afterFade">
          <Track>
            <Key t="0" x="480" y="272" size="960 544" alpha="1"/>
            <Key t="10" x="480" y="272" size="960 544" alpha="1"/>
          </Track>
        </Effect>"""
        )

    bgm_tag = "    <m_bgmFilePath>bgm.at9</m_bgmFilePath>\n" if include_bgm else ""
    safe_title = xml_escape(title or theme_id)
    safe_prov = xml_escape(provider or "Handheld Studio")
    safe_tid = xml_escape(theme_id)

    bcfg = {**DEFAULT_PSV_BUBBLES, **((anim_cfg or {}).get("bubbles") or {})}
    bar_col = _hex_to_argb_psv(bcfg.get("bar_color") or "", dark_hex)
    ind_col = _hex_to_argb_psv(bcfg.get("indicator_color") or "", accent_hex)
    nf_col = _hex_to_argb_psv(bcfg.get("notice_font_color") or "", "ffffffff")
    ng_col = _hex_to_argb_psv(bcfg.get("notice_glow_color") or "", accent_hex)
    nbg_col = _hex_to_argb_psv(bcfg.get("notify_bg_color") or "", dark_hex)
    nbd_col = _hex_to_argb_psv(bcfg.get("notify_border_color") or "", accent_hex)
    nft_col = _hex_to_argb_psv(bcfg.get("notify_font_color") or "", "ffffffff")

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<theme format-ver="01.00" package="0">
  <InfomationProperty>
    <m_contentVer>01.00</m_contentVer>
    <m_homePreviewFilePath>preview_page.png</m_homePreviewFilePath>
    <m_packageImageFilePath>preview_thumbnail.png</m_packageImageFilePath>
    <m_provider>
      <m_default>{safe_prov}</m_default>
      <m_param></m_param>
    </m_provider>
    <m_startPreviewFilePath>preview_lockscreen.png</m_startPreviewFilePath>
    <m_title>
      <m_default>{safe_title}</m_default>
      <m_param></m_param>
    </m_title>
  </InfomationProperty>
  <StartScreenProperty>
    <m_dateColor>{ind_col}</m_dateColor>
    <m_dateLayout>2</m_dateLayout>
    <m_filePath>lockscreen.png</m_filePath>
    <m_notifyBgColor>{nbg_col}</m_notifyBgColor>
    <m_notifyBorderColor>{nbd_col}</m_notifyBorderColor>
    <m_notifyFontColor>{nft_col}</m_notifyFontColor>
  </StartScreenProperty>
  <InfomationBarProperty>
    <m_barColor>{bar_col}</m_barColor>
    <m_indicatorColor>{ind_col}</m_indicatorColor>
    <m_noticeFontColor>{nf_col}</m_noticeFontColor>
    <m_noticeGlowColor>{ng_col}</m_noticeGlowColor>
    <m_noNoticeFilePath>notices.png</m_noNoticeFilePath>
    <m_newNoticeFilePath>notice.png</m_newNoticeFilePath>
  </InfomationBarProperty>
  <HomeProperty>
    <m_bgParam>
{chr(10).join(bg_params)}
    </m_bgParam>
    <m_basePageFilePath>basePage.png</m_basePageFilePath>
    <m_curPageFilePath>curPage.png</m_curPageFilePath>
{bgm_tag}    <m_browser><m_iconFilePath>icon_web.png</m_iconFilePath></m_browser>
    <m_calendar><m_iconFilePath>icon_calendar.png</m_iconFilePath></m_calendar>
    <m_camera><m_iconFilePath>icon_photos.png</m_iconFilePath></m_camera>
    <m_email><m_iconFilePath>icon_mail.png</m_iconFilePath></m_email>
    <m_friend><m_iconFilePath>icon_friends.png</m_iconFilePath></m_friend>
    <m_hostCollabo><m_iconFilePath>icon_cma.png</m_iconFilePath></m_hostCollabo>
    <m_message><m_iconFilePath>icon_messages.png</m_iconFilePath></m_message>
    <m_music><m_iconFilePath>icon_music.png</m_iconFilePath></m_music>
    <m_near><m_iconFilePath>icon_near.png</m_iconFilePath></m_near>
    <m_parental><m_iconFilePath>icon_parental.png</m_iconFilePath></m_parental>
    <m_party><m_iconFilePath>icon_party.png</m_iconFilePath></m_party>
    <m_ps3Link><m_iconFilePath>icon_ps3link.png</m_iconFilePath></m_ps3Link>
    <m_ps4Link><m_iconFilePath>icon_ps4link.png</m_iconFilePath></m_ps4Link>
    <m_power><m_iconFilePath>icon_power.png</m_iconFilePath></m_power>
    <m_settings><m_iconFilePath>icon_settings.png</m_iconFilePath></m_settings>
    <m_trophy><m_iconFilePath>icon_trophy.png</m_iconFilePath></m_trophy>
    <m_video><m_iconFilePath>icon_videos.png</m_iconFilePath></m_video>
    <m_vtaExtensions themeId="{safe_tid}">
      <m_systemIcons>
        <m_store><m_iconFilePath>icon_store.png</m_iconFilePath></m_store>
        <m_welcomePark><m_iconFilePath>icon_welcome.png</m_iconFilePath></m_welcomePark>
        <m_panoramicCamera><m_iconFilePath>icon_pano.png</m_iconFilePath></m_panoramicCamera>
        <m_packageInstaller><m_iconFilePath>icon_pkg.png</m_iconFilePath></m_packageInstaller>
      </m_systemIcons>
      <m_effects>
{chr(10).join(effects)}
      </m_effects>
{_build_custom_animations_xml(anim_cfg)}    </m_vtaExtensions>
  </HomeProperty>
</theme>
"""


def build_psv_theme(
    proj: Dict[str, Any],
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    src = proj["source"]
    cfg = proj["theme_psv"]
    vid_path = Path(src.get("video_path") or "")
    if not vid_path.is_file():
        raise RuntimeError("No source video available for PS Vita dynamic theme build")

    pdir = project_dir(proj["id"])
    tid = cfg.get("theme_id") or f"{proj['id']}_vta"
    out_dir = pdir / "build_psv" / tid
    out_dir.mkdir(parents=True, exist_ok=True)

    # Render all 25 PS Vita system icons, notification bubbles & page dots with active style/hue/custom overrides
    _ensure_psv_icons(out_dir, cfg.get("bubbles"))

    res_str = cfg.get("resolution", "480x272")
    if res_str == "320x176":
        w, h = 320, 176
    elif res_str == "400x224":
        w, h = 400, 224
    else:
        w, h = 480, 272
    fps = float(cfg.get("fps", 6))
    n_frames = int(cfg.get("clip_frames", 21))
    pages = cfg.get("pages") or [{"page": 1, "start_sec": 15.0, "label": "Page 1"}]

    vtv_files: List[str] = []
    first_still: Optional[Image.Image] = None

    with tempfile.TemporaryDirectory(prefix="hts_psv_clips_") as td:
        for idx, pg in enumerate(pages, 1):
            start_sec = float(pg.get("start_sec", 15.0))
            if pg.get("end_sec") is not None and float(pg["end_sec"]) > start_sec + 0.4:
                pg_dur = float(pg["end_sec"]) - start_sec
                pg_frames = max(6, min(64, int(round(pg_dur * fps))))
            elif pg.get("duration_sec") is not None and float(pg["duration_sec"]) >= 0.5:
                pg_dur = float(pg["duration_sec"])
                pg_frames = max(6, min(64, int(round(pg_dur * fps))))
            else:
                pg_frames = n_frames
                pg_dur = pg_frames / max(1.0, fps)

            vtv_name = "bg_loop.vtv" if idx == 1 else f"bg_loop{idx}.vtv"
            vtv_files.append(vtv_name)
            raw_rgba = Path(td) / f"p{idx}.rgba"
            still_png = Path(td) / f"p{idx}_still.png"

            _log(f"PSV Page {idx}/{len(pages)}: extracting {pg_frames}f @ {fps:.0f}fps ({w}x{h}) [{start_sec:.1f}s -> {start_sec + pg_dur:.1f}s]...")
            written = extract_clip_rgba(vid_path, start_sec, pg_frames, fps, w, h, raw_rgba)
            if written <= 0:
                raise RuntimeError(f"Failed to extract video frames at {start_sec}s")
            arr = np.fromfile(raw_rgba, dtype=np.uint8).reshape(written, h, w, 4)[:, :, :, :3]
            frames_rgb = [Image.fromarray(arr[i]) for i in range(written)]
            write_vtv(frames_rgb, w, h, fps, out_dir / vtv_name)

            # High-res static fallback + thumbnail (8-bit indexed PNG)
            extract_frame(vid_path, start_sec + min(1.2, (written / max(1.0, fps)) * 0.4), still_png, 960, 544)
            still_im = Image.open(still_png).convert("RGB")
            if first_still is None:
                first_still = still_im.copy()
            to_index8_png(ImageOps.fit(still_im, (960, 512), method=Image.Resampling.LANCZOS), out_dir / f"bg{idx}.png")
            to_index8_png(ImageOps.fit(still_im, (360, 192), method=Image.Resampling.LANCZOS), out_dir / f"bg{idx}t.png")

    if first_still is None:
        raise RuntimeError("No still frame generated for PSV previews")

    to_index8_png(ImageOps.fit(first_still, (960, 512), method=Image.Resampling.LANCZOS), out_dir / "lockscreen.png")
    to_index8_png(ImageOps.fit(first_still, (480, 272), method=Image.Resampling.LANCZOS), out_dir / "preview_page.png")
    to_index8_png(ImageOps.fit(first_still, (480, 272), method=Image.Resampling.LANCZOS), out_dir / "preview_lockscreen.png")
    to_index8_png(ImageOps.fit(first_still, (226, 128), method=Image.Resampling.LANCZOS), out_dir / "preview_thumbnail.png")

    include_bgm = bool(cfg.get("bgm_enabled", True))
    reuse_bgm = bool(cfg.get("reuse_existing_bgm", True))
    audio_src = Path(src.get("audio_path") or src.get("video_path") or "")
    at9_out = out_dir / "bgm.at9"
    if include_bgm:
        gain_db = float(cfg.get("bgm_gain_db", -6.0))
        max_sec = cfg.get("bgm_max_sec")
        reused = False

        # 1. Fast reuse from global content-addressed AT9 cache
        cache_at9 = None
        if audio_src.is_file():
            sig_raw = f"{audio_src.resolve()}|{audio_src.stat().st_size}|{audio_src.stat().st_mtime_ns}|{gain_db:.2f}|{max_sec}"
            sig_hash = hashlib.sha256(sig_raw.encode("utf-8")).hexdigest()[:20]
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_at9 = CACHE_DIR / f"at9_{sig_hash}.at9"
            if reuse_bgm and cache_at9.is_file() and cache_at9.stat().st_size <= AT9_HARD_MAX_BYTES:
                shutil.copy2(cache_at9, at9_out)
                _log(f"Reused cached bgm.at9 ({at9_out.stat().st_size/1024/1024:.2f} MB) — skipped 2-min AT9 re-encode!")
                reused = True

        # 2. Reuse already-built valid bgm.at9 from current or previously imported PSV theme folder
        if not reused and reuse_bgm:
            prev_dir_str = (proj.get("build") or {}).get("dir_psv_path") or ""
            candidates = [at9_out]
            if prev_dir_str:
                candidates.append(Path(prev_dir_str) / "bgm.at9")
            for cand in candidates:
                if cand.is_file() and 4096 < cand.stat().st_size <= AT9_HARD_MAX_BYTES:
                    hd = cand.read_bytes()[:12]
                    if hd[:4] == b"RIFF" and hd[8:12] == b"WAVE":
                        if cand.resolve() != at9_out.resolve():
                            shutil.copy2(cand, at9_out)
                        if cache_at9 is not None and not cache_at9.exists():
                            shutil.copy2(at9_out, cache_at9)
                        _log(f"Reused verified existing bgm.at9 from {cand.parent.name} ({at9_out.stat().st_size/1024/1024:.2f} MB)!")
                        reused = True
                        break

        # 3. Fresh encode only when truly needed
        if not reused:
            if audio_src.is_file():
                encode_psv_at9(audio_src, at9_out, gain_db=gain_db, max_sec=float(max_sec) if max_sec else None, log_cb=_log)
                if cache_at9 is not None:
                    shutil.copy2(at9_out, cache_at9)
            else:
                include_bgm = False
    else:
        include_bgm = False

    pal = proj.get("theme_3ds", {}).get("palette") or {}
    accent_argb = "ff" + pal.get("accent", "#33ffcc").lstrip("#")[:6]
    dark_argb = "ff" + pal.get("dark", "#090812").lstrip("#")[:6]

    xml_str = _build_theme_xml(
        theme_id=tid,
        title=f"{proj.get('title', tid)} ({len(pages)}P Video)",
        provider=proj.get("provider") or "Handheld Studio",
        vtv_files=vtv_files,
        include_bgm=include_bgm,
        accent_hex=accent_argb,
        dark_hex=dark_argb,
        anim_cfg=cfg,
    )
    (out_dir / "theme.xml").write_text(xml_str, encoding="utf-8")

    _log("Running strict PS Vita pre-flight safety gate (VTV1 zlib + 8-bit PNG + XML + AT9)...")
    val = validate_psv_theme(out_dir)

    proj["build"]["last_built_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    proj["build"]["dir_psv_path"] = str(out_dir)
    proj["build"]["validation_psv"] = val
    for pg in proj.get("theme_psv", {}).get("pages") or []:
        if isinstance(pg, dict):
            pg["clip_dirty"] = False
    save_project(proj)

    if not val["passed"]:
        raise RuntimeError("PS Vita safety gate FAILED: " + "; ".join(val["errors"]))
    _log(
        f"PSV build PASSED safety gate: {tid} ({len(pages)} pages, fluidity={val['meta']['fluidity']['rating']}, {val['meta']['fluidity']['total_mb']} MB)"
    )
    return {"theme_dir": str(out_dir), "validation": val}
