"""PS Vita Dynamic Video Theme (VTA) Builder — Multi-page VTV1 zlib encoder,
8-bit indexed PNG generator, 48kHz AT9 BGM encoder, theme.xml composer,
and mandatory pre-flight safety validation.
"""
from __future__ import annotations

import hashlib
import shutil
import struct
import subprocess
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from xml.sax.saxutils import escape as xml_escape

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .config import AT9_HARD_MAX_BYTES, CACHE_DIR, PSV_BASE_ICONS_DIR, resolve_tools, subproc_kwargs
from .media import extract_clip_rgba, extract_frame, prepare_stereo_wav
from .models import project_dir, save_project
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
    ("basePage.png", (24, 24), ""),
    ("curPage.png", (24, 24), "*"),
    ("notice.png", (48, 48), "!"),
    ("notices.png", (48, 48), "."),
]


def _ensure_psv_icons(out_dir: Path, accent_rgb=(51, 255, 204), dark_rgb=(16, 18, 30)) -> None:
    """Copies user base icons if available, otherwise generates clean-room 8-bit indexed icons."""
    if PSV_BASE_ICONS_DIR.is_dir():
        for icon in PSV_BASE_ICONS_DIR.glob("*.png"):
            dst = out_dir / icon.name
            if not dst.exists():
                shutil.copy2(icon, dst)

    for fname, (w, h), glyph in PSV_REQUIRED_ICONS:
        dst = out_dir / fname
        if dst.exists():
            continue
        im = Image.new("RGB", (w, h), dark_rgb)
        dr = ImageDraw.Draw(im)
        pad = max(2, w // 12)
        dr.ellipse([pad, pad, w - pad - 1, h - pad - 1], fill=dark_rgb, outline=accent_rgb, width=max(2, w // 24))
        if glyph == "*":
            dr.ellipse([w // 4, h // 4, w - w // 4, h - h // 4], fill=accent_rgb)
        elif w >= 48:
            dr.ellipse([w // 3, h // 3, w - w // 3, h - h // 3], outline=accent_rgb, width=max(2, w // 32))
        to_index8_png(im, dst)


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
    <m_dateColor>{accent_hex}</m_dateColor>
    <m_dateLayout>2</m_dateLayout>
    <m_filePath>lockscreen.png</m_filePath>
    <m_notifyBgColor>{dark_hex}</m_notifyBgColor>
    <m_notifyBorderColor>{accent_hex}</m_notifyBorderColor>
    <m_notifyFontColor>ffffffff</m_notifyFontColor>
  </StartScreenProperty>
  <InfomationBarProperty>
    <m_barColor>{dark_hex}</m_barColor>
    <m_indicatorColor>{accent_hex}</m_indicatorColor>
    <m_noticeFontColor>ffffffff</m_noticeFontColor>
    <m_noticeGlowColor>{accent_hex}</m_noticeGlowColor>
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

    # Copy base standalone system icons (or generate clean-room 8-bit indexed fallbacks)
    _ensure_psv_icons(out_dir)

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
    save_project(proj)

    if not val["passed"]:
        raise RuntimeError("PS Vita safety gate FAILED: " + "; ".join(val["errors"]))
    _log(
        f"PSV build PASSED safety gate: {tid} ({len(pages)} pages, fluidity={val['meta']['fluidity']['rating']}, {val['meta']['fluidity']['total_mb']} MB)"
    )
    return {"theme_dir": str(out_dir), "validation": val}
