"""Media ingestion, native macOS AVFoundation frame/clip extraction,
RIFF-safe stereo WAV preparation, and deterministic scene/flash/subtitle analysis.
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

from .config import (
    BIN_DIR,
    active_audio_backend,
    active_media_backend,
    ensure_dirs,
    resolve_tools,
    subproc_kwargs,
)

SWIFT_MEDIA_SRC = r'''
import AVFoundation
import CoreGraphics
import CoreImage
import Foundation
import ImageIO
import UniformTypeIdentifiers

func fail(_ msg: String) -> Never {
    fputs("ERR: \(msg)\n", stderr)
    exit(1)
}

func savePNG(_ cg: CGImage, to path: String) -> Bool {
    guard let dest = CGImageDestinationCreateWithURL(
        URL(fileURLWithPath: path) as CFURL,
        UTType.png.identifier as CFString, 1, nil
    ) else { return false }
    CGImageDestinationAddImage(dest, cg, nil)
    return CGImageDestinationFinalize(dest)
}

let args = CommandLine.arguments
if args.count < 3 {
    fail("Usage: hts-media <probe|frame|strip|clip> ...")
}

let cmd = args[1]
let videoPath = args[2]
let asset = AVURLAsset(url: URL(fileURLWithPath: videoPath))

if cmd == "probe" {
    let dur = CMTimeGetSeconds(asset.duration)
    var w: Double = 0
    var h: Double = 0
    var fps: Double = 24.0
    if let vt = asset.tracks(withMediaType: .video).first {
        let nat = vt.naturalSize.applying(vt.preferredTransform)
        w = abs(Double(nat.width))
        h = abs(Double(nat.height))
        if vt.nominalFrameRate > 0 {
            fps = Double(vt.nominalFrameRate)
        }
    }
    let isPortrait = h > w && w > 0
    let json = "{\"duration\":\(dur.isFinite ? dur : 0),\"width\":\(Int(round(w))),\"height\":\(Int(round(h))),\"fps\":\(fps),\"is_portrait\":\(isPortrait ? "true" : "false")}"
    print(json)
    exit(0)
}

let gen = AVAssetImageGenerator(asset: asset)
gen.appliesPreferredTrackTransform = true
gen.requestedTimeToleranceBefore = CMTime(seconds: 0.08, preferredTimescale: 600)
gen.requestedTimeToleranceAfter = CMTime(seconds: 0.08, preferredTimescale: 600)

if cmd == "frame" {
    if args.count < 7 { fail("Usage: hts-media frame <video> <sec> <out_png> <max_w> <max_h>") }
    let sec = Double(args[3]) ?? 0.0
    let outPath = args[4]
    let maxW = Double(args[5]) ?? 960.0
    let maxH = Double(args[6]) ?? 540.0
    gen.maximumSize = CGSize(width: maxW, height: maxH)
    do {
        let cg = try gen.copyCGImage(at: CMTime(seconds: max(0.0, sec), preferredTimescale: 600), actualTime: nil)
        if !savePNG(cg, to: outPath) { fail("Failed to write PNG") }
        print("{\"ok\":true,\"width\":\(cg.width),\"height\":\(cg.height)}")
    } catch {
        fail("copyCGImage failed at \(sec)s: \(error)")
    }
    exit(0)
}

if cmd == "strip" {
    if args.count < 7 { fail("Usage: hts-media strip <video> <count> <out_dir> <max_w> <max_h>") }
    let count = max(1, Int(args[3]) ?? 24)
    let outDir = args[4]
    let maxW = Double(args[5]) ?? 320.0
    let maxH = Double(args[6]) ?? 180.0
    try? FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)
    let dur = max(1.0, CMTimeGetSeconds(asset.duration))
    gen.maximumSize = CGSize(width: maxW, height: maxH)
    let startMargin = min(dur * 0.04, 4.0)
    let endMargin = min(dur * 0.04, 6.0)
    let usable = max(0.5, dur - startMargin - endMargin)
    var items: [String] = []
    for i in 0..<count {
        let frac = count > 1 ? Double(i) / Double(count - 1) : 0.5
        let t = startMargin + usable * frac
        let fname = String(format: "f_%02d.png", i)
        let fpath = (outDir as NSString).appendingPathComponent(fname)
        if let cg = try? gen.copyCGImage(at: CMTime(seconds: t, preferredTimescale: 600), actualTime: nil) {
            if savePNG(cg, to: fpath) {
                items.append("{\"index\":\(i),\"time\":\(String(format: "%.2f", t)),\"file\":\"\(fname)\",\"width\":\(cg.width),\"height\":\(cg.height)}")
            }
        }
    }
    print("[" + items.joined(separator: ",") + "]")
    exit(0)
}

if cmd == "clip" {
    if args.count < 9 { fail("Usage: hts-media clip <video> <start_sec> <frames> <fps> <w> <h> <out_rgba>") }
    let startSec = Double(args[3]) ?? 0.0
    let nFrames = max(1, Int(args[4]) ?? 21)
    let fps = max(1.0, Double(args[5]) ?? 6.0)
    let W = max(16, Int(args[6]) ?? 480)
    let H = max(16, Int(args[7]) ?? 272)
    let outRaw = args[8]
    gen.requestedTimeToleranceBefore = CMTime(seconds: 0.04, preferredTimescale: 600)
    gen.requestedTimeToleranceAfter = CMTime(seconds: 0.04, preferredTimescale: 600)
    gen.maximumSize = CGSize(width: max(W, 480), height: max(H, 272))
    let ctx = CIContext()
    let cs = CGColorSpaceCreateDeviceRGB()
    FileManager.default.createFile(atPath: outRaw, contents: nil)
    guard let fh = FileHandle(forWritingAtPath: outRaw) else { fail("Cannot open \(outRaw)") }
    var buf = [UInt8](repeating: 0, count: W * H * 4)
    var written = 0
    for i in 0..<nFrames {
        let t = max(0.0, startSec + Double(i) / fps)
        if let cg = try? gen.copyCGImage(at: CMTime(seconds: t, preferredTimescale: 600), actualTime: nil) {
            let ci = CIImage(cgImage: cg)
            let s = max(CGFloat(W) / ci.extent.width, CGFloat(H) / ci.extent.height)
            let scaled = ci.transformed(by: CGAffineTransform(scaleX: s, y: s))
            let cx = (scaled.extent.width - CGFloat(W)) * 0.5
            let cy = (scaled.extent.height - CGFloat(H)) * 0.5
            let cropped = scaled.cropped(
                to: CGRect(x: scaled.extent.minX + cx, y: scaled.extent.minY + cy, width: CGFloat(W), height: CGFloat(H))
            ).transformed(by: CGAffineTransform(translationX: -(scaled.extent.minX + cx), y: -(scaled.extent.minY + cy)))
            ctx.render(cropped, toBitmap: &buf, rowBytes: W * 4, bounds: CGRect(x: 0, y: 0, width: W, height: H), format: .RGBA8, colorSpace: cs)
            fh.write(Data(buf))
            written += 1
        }
    }
    fh.closeFile()
    print("{\"ok\":true,\"written\":\(written),\"width\":\(W),\"height\":\(H)}")
    exit(0)
}

fail("Unknown command: \(cmd)")
'''


def ensure_media_helper() -> str:
    ensure_dirs()
    bin_path = BIN_DIR / "hts-media"
    src_path = BIN_DIR / "hts_media.swift"
    need_compile = not bin_path.exists()
    if not src_path.exists() or src_path.read_text(encoding="utf-8") != SWIFT_MEDIA_SRC:
        src_path.write_text(SWIFT_MEDIA_SRC, encoding="utf-8")
        need_compile = True
    if need_compile:
        swiftc = resolve_tools().get("swiftc") or "/usr/bin/swiftc"
        res = subprocess.run(
            [swiftc, "-O", str(src_path), "-o", str(bin_path)],
            capture_output=True,
            text=True,
            timeout=90,
            **subproc_kwargs(),
        )
        if res.returncode != 0:
            raise RuntimeError(f"Failed to compile hts-media helper: {res.stderr}")
    return str(bin_path)


def _require_ffmpeg() -> Tuple[str, str]:
    t = resolve_tools()
    ff, fp = t.get("ffmpeg"), t.get("ffprobe")
    if not ff or not fp:
        raise RuntimeError(
            "ffmpeg/ffprobe not found. On Windows run scripts\\setup_windows.ps1 or place ffmpeg.exe & ffprobe.exe in bin\\."
        )
    return ff, fp


def _probe_video_ffmpeg(video_path: str | Path) -> Dict[str, Any]:
    _, fp = _require_ffmpeg()
    res = subprocess.run(
        [
            fp,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,avg_frame_rate:stream_tags=rotate:stream_side_data=rotation:format=duration",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        **subproc_kwargs(),
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {res.stderr.strip()}")
    data = json.loads(res.stdout)
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    dur = float(fmt.get("duration") or 0.0)
    w = h = 0
    fps = 24.0
    if streams:
        st = streams[0]
        w = int(st.get("width") or 0)
        h = int(st.get("height") or 0)
        # Check rotation metadata (90 / -90 / 270 swaps displayed w & h)
        rot = 0
        try:
            rot = int(float((st.get("tags") or {}).get("rotate") or 0))
        except Exception:
            pass
        for sd in st.get("side_data_list") or []:
            if "rotation" in sd:
                try:
                    rot = int(float(sd["rotation"]))
                except Exception:
                    pass
        if abs(rot) % 180 == 90:
            w, h = h, w
        rate_str = st.get("avg_frame_rate") or st.get("r_frame_rate") or "24/1"
        if "/" in rate_str:
            num, den = rate_str.split("/", 1)
            if float(den) > 0:
                fps = float(num) / float(den)
        elif rate_str:
            fps = float(rate_str)
    return {
        "duration": round(dur, 3),
        "duration_sec": round(dur, 3),
        "width": w,
        "height": h,
        "fps": round(fps, 3),
        "is_portrait": bool(h > w and w > 0),
    }


def _extract_frame_ffmpeg(
    video_path: str | Path,
    time_sec: float,
    out_png: Path,
    max_w: int,
    max_h: int,
) -> Path:
    ff, _ = _require_ffmpeg()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    vf = f"scale='min({max_w},iw)':'min({max_h},ih)':force_original_aspect_ratio=decrease"
    res = subprocess.run(
        [
            ff,
            "-y",
            "-v",
            "error",
            "-ss",
            f"{max(0.0, time_sec):.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            vf,
            str(out_png),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        **subproc_kwargs(),
    )
    if res.returncode != 0 or not out_png.exists():
        raise RuntimeError(f"ffmpeg extract_frame failed at {time_sec}s: {res.stderr.strip()}")
    return out_png


def _extract_clip_rgba_ffmpeg(
    video_path: str | Path,
    start_sec: float,
    n_frames: int,
    fps: float,
    width: int,
    height: int,
    out_rgba: Path,
) -> int:
    ff, _ = _require_ffmpeg()
    out_rgba.parent.mkdir(parents=True, exist_ok=True)
    dur = (n_frames / max(1.0, fps)) + 0.5
    vf = f"fps={fps:.3f},scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
    res = subprocess.run(
        [
            ff,
            "-y",
            "-v",
            "error",
            "-ss",
            f"{max(0.0, start_sec):.3f}",
            "-i",
            str(video_path),
            "-t",
            f"{dur:.3f}",
            "-vf",
            vf,
            "-frames:v",
            str(n_frames),
            "-pix_fmt",
            "rgba",
            "-f",
            "rawvideo",
            str(out_rgba),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        **subproc_kwargs(),
    )
    if res.returncode != 0 or not out_rgba.exists():
        raise RuntimeError(f"ffmpeg extract_clip_rgba failed: {res.stderr.strip()}")
    frame_bytes = width * height * 4
    written = out_rgba.stat().st_size // frame_bytes if frame_bytes > 0 else 0
    return int(written)


def _extract_strip_ffmpeg(
    video_path: str | Path,
    out_dir: Path,
    count: int,
    max_w: int = 320,
    max_h: int = 180,
) -> List[Dict[str, Any]]:
    meta = _probe_video_ffmpeg(video_path)
    dur = max(1.0, float(meta.get("duration") or 1.0))
    start_margin = min(dur * 0.04, 4.0)
    end_margin = min(dur * 0.04, 6.0)
    usable = max(0.5, dur - start_margin - end_margin)
    items: List[Dict[str, Any]] = []
    for i in range(count):
        frac = (i / (count - 1)) if count > 1 else 0.5
        t = start_margin + usable * frac
        fname = f"f_{i:02d}.png"
        fpath = out_dir / fname
        try:
            _extract_frame_ffmpeg(video_path, t, fpath, max_w, max_h)
            with Image.open(fpath) as im:
                iw, ih = im.size
            items.append({"index": i, "time": round(t, 2), "file": fname, "width": iw, "height": ih})
        except Exception:
            continue
    return items


def _mp4_mvhd_duration(video_path: Path) -> Optional[float]:
    """Read true movie duration from MP4/MOV moov->mvhd box headers in O(1) I/O.
    Fixes macOS AVFoundation doubling duration on fragmented YouTube DASH MP4s (mvhd + moof).
    """
    if video_path.suffix.lower() not in (".mp4", ".m4v", ".mov", ".m4a"):
        return None
    try:
        file_size = video_path.stat().st_size
        with open(video_path, "rb") as f:
            pos = 0
            while pos + 8 <= file_size:
                f.seek(pos)
                hdr = f.read(8)
                if len(hdr) < 8:
                    break
                sz, tag = struct.unpack(">I4s", hdr)
                hdr_len = 8
                if sz == 1:
                    ext = f.read(8)
                    if len(ext) < 8:
                        break
                    sz = struct.unpack(">Q", ext)[0]
                    hdr_len = 16
                elif sz == 0:
                    sz = file_size - pos
                if sz < hdr_len:
                    break
                if tag == b"moov":
                    end_moov = min(file_size, pos + sz)
                    cpos = pos + hdr_len
                    while cpos + 8 <= end_moov:
                        f.seek(cpos)
                        chdr = f.read(8)
                        if len(chdr) < 8:
                            break
                        csz, ctag = struct.unpack(">I4s", chdr)
                        chdr_len = 8
                        if csz == 1:
                            cext = f.read(8)
                            if len(cext) < 8:
                                break
                            csz = struct.unpack(">Q", cext)[0]
                            chdr_len = 16
                        elif csz == 0:
                            csz = end_moov - cpos
                        if csz < chdr_len:
                            break
                        if ctag == b"mvhd":
                            payload = f.read(min(36, csz - chdr_len))
                            if len(payload) >= 20:
                                ver = payload[0]
                                if ver == 0:
                                    ts, dur = struct.unpack(">II", payload[12:20])
                                elif ver == 1 and len(payload) >= 32:
                                    ts, dur = struct.unpack(">IQ", payload[20:32])
                                else:
                                    return None
                                if ts > 0 and dur > 0:
                                    return round(dur / float(ts), 3)
                            return None
                        cpos += csz
                    return None
                pos += sz
    except Exception:
        return None
    return None


def probe_video(video_path: str | Path) -> Dict[str, Any]:
    if active_media_backend() == "ffmpeg":
        info = _probe_video_ffmpeg(video_path)
    else:
        helper = ensure_media_helper()
        res = subprocess.run(
            [helper, "probe", str(video_path)],
            capture_output=True,
            text=True,
            timeout=30,
            **subproc_kwargs(),
        )
        if res.returncode != 0:
            raise RuntimeError(f"probe_video failed: {res.stderr.strip()}")
        info = json.loads(res.stdout.strip())
    dur = float(info.get("duration_sec") or info.get("duration") or 0.0)
    mvhd_dur = _mp4_mvhd_duration(Path(video_path))
    if mvhd_dur and mvhd_dur > 1.0 and (dur <= 0.0 or dur > mvhd_dur * 1.45):
        dur = mvhd_dur
    info["duration"] = round(dur, 3)
    info["duration_sec"] = round(dur, 3)
    return info


def extract_frame(
    video_path: str | Path,
    time_sec: float,
    out_png: str | Path,
    max_w: int = 960,
    max_h: int = 540,
) -> Path:
    out_p = Path(out_png)
    if active_media_backend() == "ffmpeg":
        return _extract_frame_ffmpeg(video_path, time_sec, out_p, max_w, max_h)
    helper = ensure_media_helper()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [helper, "frame", str(video_path), f"{max(0.0, time_sec):.3f}", str(out_p), str(max_w), str(max_h)],
        capture_output=True,
        text=True,
        timeout=30,
        **subproc_kwargs(),
    )
    if res.returncode != 0 or not out_p.exists():
        raise RuntimeError(f"extract_frame failed at {time_sec}s: {res.stderr.strip()}")
    return out_p


def extract_clip_rgba(
    video_path: str | Path,
    start_sec: float,
    n_frames: int,
    fps: float,
    width: int,
    height: int,
    out_rgba: str | Path,
) -> int:
    out_p = Path(out_rgba)
    if active_media_backend() == "ffmpeg":
        return _extract_clip_rgba_ffmpeg(video_path, start_sec, n_frames, fps, width, height, out_p)
    helper = ensure_media_helper()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            helper,
            "clip",
            str(video_path),
            f"{max(0.0, start_sec):.3f}",
            str(n_frames),
            f"{fps:.3f}",
            str(width),
            str(height),
            str(out_p),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        **subproc_kwargs(),
    )
    if res.returncode != 0:
        raise RuntimeError(f"extract_clip_rgba failed: {res.stderr.strip()}")
    info = json.loads(res.stdout.strip())
    return int(info.get("written", 0))


def analyze_frame_metrics(img_path: Path) -> Dict[str, Any]:
    """Deterministic Flash-Frame Guard + Subtitle-Risk Detector + Visual Interest Score."""
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        arr = np.asarray(rgb, dtype=np.float32)
    # ITU-R BT.601 luma
    luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    mean_luma = float(luma.mean())
    std_luma = float(luma.std())

    # Color saturation vibrancy
    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    sat = float(((mx - mn) / np.maximum(mx, 1.0)).mean())

    # Flash / black / near-white transition guard (exact rule from hardware QA)
    is_dark_flash = mean_luma < 12.0 or (mean_luma < 24.0 and std_luma < 14.0)
    is_white_flash = mean_luma > 240.0 or (mean_luma > 228.0 and std_luma < 14.0)
    is_flash = is_dark_flash or is_white_flash

    # Subtitle risk heuristic: high-contrast horizontal edges concentrated in bottom 18% band
    h, w = luma.shape
    bot = luma[int(h * 0.80) : int(h * 0.96), int(w * 0.12) : int(w * 0.88)]
    mid = luma[int(h * 0.35) : int(h * 0.65), int(w * 0.12) : int(w * 0.88)]
    if bot.size > 0 and mid.size > 0:
        bot_edges = float((np.abs(np.diff(bot, axis=1)) > 35.0).mean())
        mid_edges = float((np.abs(np.diff(mid, axis=1)) > 35.0).mean())
        # Crisp bright/dark text strokes in bottom band relative to center
        bot_extreme = float(((bot > 225.0) | (bot < 25.0)).mean())
        subtitle_risk = bot_edges > 0.085 and bot_edges > mid_edges * 1.25 and bot_extreme > 0.12
    else:
        subtitle_risk = False

    # Visual interest score (penalizes flashes/fades and subtitles)
    luma_balance = 1.0 - abs(mean_luma - 125.0) / 140.0
    score = (std_luma / 65.0) * 0.55 + sat * 0.30 + max(0.0, luma_balance) * 0.25
    if is_flash:
        score *= 0.05
    if subtitle_risk:
        score *= 0.78

    return {
        "mean_luma": round(mean_luma, 1),
        "std_luma": round(std_luma, 1),
        "saturation": round(sat, 3),
        "is_flash": bool(is_flash),
        "flash_kind": "dark" if is_dark_flash else ("white" if is_white_flash else None),
        "subtitle_risk": bool(subtitle_risk),
        "interest_score": round(float(score), 3),
    }


def generate_filmstrip_and_autopick(
    video_path: str | Path,
    out_dir: str | Path,
    count: int = 24,
    num_psv_pages: int = 7,
) -> Dict[str, Any]:
    od = Path(out_dir)
    od.mkdir(parents=True, exist_ok=True)
    if active_media_backend() == "ffmpeg":
        raw_items = _extract_strip_ffmpeg(video_path, od, count=count, max_w=320, max_h=180)
    else:
        helper = ensure_media_helper()
        res = subprocess.run(
            [helper, "strip", str(video_path), str(count), str(od), "320", "180"],
            capture_output=True,
            text=True,
            timeout=90,
            **subproc_kwargs(),
        )
        if res.returncode != 0:
            raise RuntimeError(f"Filmstrip generation failed: {res.stderr.strip()}")
        raw_items = json.loads(res.stdout.strip())
    items: List[Dict[str, Any]] = []
    for it in raw_items:
        fp = od / it["file"]
        m = analyze_frame_metrics(fp)
        it.update(m)
        items.append(it)

    # Pick 7 chronologically distributed non-flash scenes for PSV
    good = [it for it in items if not it["is_flash"]] or items
    n = len(items)
    psv_picks: List[Dict[str, Any]] = []
    if n > 0:
        bucket_size = max(1, n / num_psv_pages)
        for p in range(num_psv_pages):
            lo = int(round(p * bucket_size))
            hi = int(round((p + 1) * bucket_size))
            bucket = [x for x in items[lo : max(lo + 1, hi)] if not x["is_flash"]]
            if not bucket:
                bucket = items[lo : max(lo + 1, hi)] or good
            best = max(bucket, key=lambda x: x["interest_score"])
            psv_picks.append(
                {"page": p + 1, "start_sec": round(float(best["time"]), 1), "label": f"Scene {p + 1}"}
            )

    # Pick 2 distinct best scenes for 3DS Top & Bottom
    sorted_good = sorted(good, key=lambda x: x["interest_score"], reverse=True)
    top_sec = float(sorted_good[0]["time"]) if sorted_good else 10.0
    bot_sec = top_sec
    for cand in sorted_good[1:]:
        if abs(float(cand["time"]) - top_sec) >= 12.0:
            bot_sec = float(cand["time"])
            break
    if bot_sec == top_sec and len(sorted_good) > 1:
        bot_sec = float(sorted_good[1]["time"])

    # Extract harmonious color palette from the top-picked frame
    palette = extract_palette_from_image(od / sorted_good[0]["file"]) if sorted_good else None

    return {
        "filmstrip": items,
        "recommended_3ds": {"top_time_sec": round(top_sec, 1), "bottom_time_sec": round(bot_sec, 1)},
        "recommended_psv_pages": psv_picks,
        "recommended_palette": palette,
    }


def extract_palette_from_image(img_path: Path) -> Dict[str, str]:
    """Extract a clean, readable 3DS UI theme palette from a representative frame."""
    with Image.open(img_path) as im:
        small = im.convert("RGB").resize((64, 36), Image.Resampling.BILINEAR)
        q = small.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
        pal = q.getpalette() or []
        colors = [(pal[i * 3], pal[i * 3 + 1], pal[i * 3 + 2]) for i in range(min(8, len(pal) // 3))]

    def sat_luma(c: Tuple[int, int, int]) -> Tuple[float, float]:
        r, g, b = c[0] / 255.0, c[1] / 255.0, c[2] / 255.0
        mx, mn = max(r, g, b), min(r, g, b)
        sat = (mx - mn) / mx if mx > 0.01 else 0.0
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        return sat, luma

    def to_hex(c: Tuple[int, int, int]) -> str:
        return f"#{max(0, min(255, int(c[0]))):02x}{max(0, min(255, int(c[1]))):02x}{max(0, min(255, int(c[2]))):02x}"

    def scale(c: Tuple[int, int, int], f: float, add: int = 0) -> Tuple[int, int, int]:
        return (
            max(0, min(255, int(c[0] * f + add))),
            max(0, min(255, int(c[1] * f + add))),
            max(0, min(255, int(c[2] * f + add))),
        )

    if not colors:
        return {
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

    # Pick most vibrant color for accent (boosted so it's readable)
    accent = max(colors, key=lambda c: sat_luma(c)[0] * (1.0 - abs(sat_luma(c)[1] - 0.55)))
    if sat_luma(accent)[0] < 0.18:
        accent = (64, 196, 255)
    # Ensure accent isn't too dark
    if sat_luma(accent)[1] < 0.42:
        accent = scale(accent, 1.35, 38)

    dark_src = min(colors, key=lambda c: sat_luma(c)[1])
    dark = scale(dark_src, 0.25, 10)
    mid = scale(dark_src, 0.42, 22)
    light = scale(dark_src, 0.62, 38)
    accent_light = scale(accent, 0.65, 92)
    accent_dark = scale(accent, 0.48, 0)
    return {
        "dark": to_hex(dark),
        "mid": to_hex(mid),
        "light": to_hex(light),
        "accent": to_hex(accent),
        "accent_light": to_hex(accent_light),
        "accent_dark": to_hex(accent_dark),
        "close_main": "#a31458",
        "close_light": "#ff3896",
        "text_main": "#f4faff",
    }


def normalize_media_url(raw: str) -> Tuple[str, str]:
    """Extracts and normalizes YouTube / Bilibili / b23.tv / bare BV/av inputs.
    Returns (clean_url, platform) where platform is 'bilibili' | 'youtube' | 'generic'.
    """
    text = (raw or "").strip()
    if not text:
        return "", "generic"

    # Extract first http(s) URL if user pasted Bilibili mobile/web share text
    m_url = re.search(r"https?://[^\s<>\"'】）]+", text)
    if m_url:
        url = m_url.group(0).rstrip(".,;:!?，。；：！？】）)")
    else:
        # Support bare BV / av IDs (e.g. "BV1CF4m1j7t1" or "BV1CF4m1j7t1?p=2")
        m_bv = re.search(r"\b(BV[0-9A-Za-z]{10}|av\d+)(\?p=\d+)?\b", text, re.IGNORECASE)
        if m_bv:
            vid = m_bv.group(1)
            part = m_bv.group(2) or ""
            url = f"https://www.bilibili.com/video/{vid}{part}"
        else:
            url = text

    low = url.lower()
    if any(d in low for d in ("bilibili.com", "b23.tv", "acg.tv", "bili2233.cn")):
        # Strip noisy tracking query params while preserving ?p=<num> for multi-P videos
        m_p = re.search(r"[?&](p=\d+)", url)
        if "bilibili.com/video/" in low:
            base = url.split("?", 1)[0].rstrip("/")
            url = f"{base}?{m_p.group(1)}" if m_p else base
        return url, "bilibili"
    if any(d in low for d in ("youtube.com", "youtu.be")):
        return url, "youtube"
    return url, "generic"


def download_media_url(
    url: str,
    out_dir: str | Path,
    cookies_browser: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Downloads separate H.264 MP4 video + M4A audio from YouTube, Bilibili (BV/b23.tv/multi-P),
    or any yt-dlp-supported site without requiring ffmpeg.
    """
    tools = resolve_tools()
    ytdlp = tools.get("yt_dlp")
    node = tools.get("node")
    if not ytdlp:
        raise RuntimeError("yt-dlp not found. Configure HTS_YT_DLP or install yt-dlp.")

    clean_url, platform = normalize_media_url(url)
    if not clean_url:
        raise RuntimeError("Empty media URL")

    od = Path(out_dir)
    od.mkdir(parents=True, exist_ok=True)

    base_cmd = [ytdlp, "--no-playlist", "--no-warnings"]
    if platform == "youtube" and node:
        base_cmd += ["--js-runtimes", f"node:{node}"]
    if platform == "bilibili":
        base_cmd += ["--referer", "https://www.bilibili.com/"]
    cb = (cookies_browser or "").strip().lower()
    if cb in ("chrome", "safari", "edge", "firefox", "brave", "chromium"):
        base_cmd += ["--cookies-from-browser", cb]

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    plat_label = {"bilibili": "Bilibili", "youtube": "YouTube"}.get(platform, "Web")
    _log(f"Fetching {plat_label} metadata ({clean_url})...")
    meta_res = subprocess.run(
        base_cmd + ["--dump-single-json", clean_url],
        capture_output=True,
        text=True,
        timeout=60,
        **subproc_kwargs(),
    )
    title = ""
    if meta_res.returncode == 0 and meta_res.stdout.strip():
        try:
            mj = json.loads(meta_res.stdout.strip().splitlines()[-1])
            title = mj.get("title", "")
        except Exception:
            pass

    video_out = od / "source_video.mp4"
    audio_out = od / "source_audio.m4a"

    # Prefer H.264 (avc1) MP4 <=720p (fallback <=1080p avc1) for native macOS AVFoundation speed
    vid_fmt = (
        "bestvideo[height<=720][vcodec^=avc1][ext=mp4]/"
        "bestvideo[height<=1080][vcodec^=avc1][ext=mp4]/"
        "bestvideo[height<=720][ext=mp4]/"
        "best[ext=mp4]/best"
    )
    _log(f"Downloading {plat_label} H.264 video (<=720p, separate stream)...")
    v_res = subprocess.run(
        base_cmd + ["-f", vid_fmt, "-o", str(video_out), "--force-overwrites", clean_url],
        capture_output=True,
        text=True,
        timeout=300,
        **subproc_kwargs(),
    )
    if v_res.returncode != 0 or not video_out.exists():
        raise RuntimeError(f"{plat_label} video download failed: {v_res.stderr.strip()[-320:]}")

    _log(f"Downloading {plat_label} M4A audio stream...")
    a_res = subprocess.run(
        base_cmd
        + [
            "-f",
            "bestaudio[ext=m4a]/bestaudio",
            "-o",
            str(audio_out),
            "--force-overwrites",
            clean_url,
        ],
        capture_output=True,
        text=True,
        timeout=240,
        **subproc_kwargs(),
    )
    if a_res.returncode != 0 or not audio_out.exists():
        # Fall back to video file itself if it contains muxed audio
        audio_out = video_out

    return {
        "title": title,
        "platform": platform,
        "clean_url": clean_url,
        "video_path": str(video_out),
        "audio_path": str(audio_out),
    }


# Backwards-compatible alias
download_youtube = download_media_url


def read_riff_pcm16_stereo(wav_path: str | Path) -> Tuple[int, int, bytes]:
    """Direct RIFF chunk parser — handles WAVE_FORMAT_EXTENSIBLE (65534) from macOS afconvert."""
    data = Path(wav_path).read_bytes()
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError(f"Not a valid RIFF WAVE file: {wav_path}")
    pos = 12
    channels = 0
    sample_rate = 0
    pcm = b""
    while pos + 8 <= len(data):
        cid = data[pos : pos + 4]
        csz = struct.unpack_from("<I", data, pos + 4)[0]
        cstart = pos + 8
        if cid == b"fmt ":
            channels = struct.unpack_from("<H", data, cstart + 2)[0]
            sample_rate = struct.unpack_from("<I", data, cstart + 4)[0]
        elif cid == b"data":
            pcm = data[cstart : cstart + csz]
        pos = cstart + csz + (csz & 1)
    if not pcm or channels <= 0 or sample_rate <= 0:
        raise ValueError(f"Incomplete WAV chunks in {wav_path}")
    return channels, sample_rate, pcm


def write_clean_pcm16_wav(out_path: str | Path, sample_rate: int, channels: int, pcm: bytes) -> Path:
    """Writes standard PCM format-1 WAV (universally accepted by brstm_converter and at9)."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    byte_rate = sample_rate * channels * 2
    block_align = channels * 2
    data_size = len(pcm)
    riff_size = 36 + data_size
    hdr = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        riff_size,
        b"WAVE",
        b"fmt ",
        16,
        1,  # Standard PCM (NEVER 65534)
        channels,
        sample_rate,
        byte_rate,
        block_align,
        16,
        b"data",
        data_size,
    )
    out.write_bytes(hdr + pcm)
    return out


def prepare_stereo_wav(
    audio_in: str | Path,
    wav_out: str | Path,
    sample_rate: int = 16000,
    start_sec: float = 0.0,
    max_sec: Optional[float] = None,
    gain_db: float = 0.0,
) -> Dict[str, Any]:
    """Converts audio (m4a/mp3/wav/mp4) into clean stereo PCM16 WAV (afconvert on macOS, ffmpeg on Windows/Linux)."""
    out_p = Path(wav_out)
    raw_p = out_p.with_suffix(".afraw.wav")
    out_p.parent.mkdir(parents=True, exist_ok=True)

    backend = active_audio_backend()
    if backend == "afconvert":
        afconvert = resolve_tools().get("afconvert") or "/usr/bin/afconvert"
        res = subprocess.run(
            [afconvert, "-f", "WAVE", "-d", f"LEI16@{sample_rate}", "-c", "2", str(audio_in), str(raw_p)],
            capture_output=True,
            text=True,
            timeout=90,
            **subproc_kwargs(),
        )
        if res.returncode != 0 or not raw_p.exists():
            raise RuntimeError(f"afconvert failed: {res.stderr.strip()}")
    else:
        ff, _ = _require_ffmpeg()
        res = subprocess.run(
            [
                ff,
                "-y",
                "-v",
                "error",
                "-i",
                str(audio_in),
                "-vn",
                "-ac",
                "2",
                "-ar",
                str(sample_rate),
                "-c:a",
                "pcm_s16le",
                "-f",
                "wav",
                str(raw_p),
            ],
            capture_output=True,
            text=True,
            timeout=120,
            **subproc_kwargs(),
        )
        if res.returncode != 0 or not raw_p.exists():
            raise RuntimeError(f"ffmpeg audio decode failed: {res.stderr.strip()}")

    ch, sr, pcm = read_riff_pcm16_stereo(raw_p)
    try:
        raw_p.unlink()
    except OSError:
        pass

    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    if ch == 1:
        # Force stereo duplication — NEVER allow mono!
        samples = np.repeat(samples[:, None], 2, axis=1)
        ch = 2
    else:
        n_frames = len(samples) // ch
        samples = samples[: n_frames * ch].reshape(n_frames, ch)[:, :2]
        ch = 2

    start_idx = max(0, int(round(start_sec * sr)))
    if start_idx < len(samples):
        samples = samples[start_idx:]

    trimmed = False
    if max_sec is not None and max_sec > 0:
        max_frames = int(round(max_sec * sr))
        if len(samples) > max_frames:
            samples = samples[:max_frames].copy()
            trimmed = True

    # Apply gain
    if abs(gain_db) > 0.01:
        mult = 10.0 ** (gain_db / 20.0)
        samples = samples * mult

    # Gentle fade-out (1.5s) at tail when trimmed so loop seam is smooth
    fade_len = min(len(samples) // 4, int(sr * (1.5 if trimmed else 0.15)))
    if fade_len > 16:
        ramp = np.linspace(1.0, 0.0, fade_len, dtype=np.float32)[:, None]
        samples[-fade_len:] *= ramp

    # Soft clip protection
    samples = np.clip(samples, -32767.0, 32767.0).astype(np.int16)
    write_clean_pcm16_wav(out_p, sr, 2, samples.tobytes())
    return {
        "path": str(out_p),
        "sample_rate": sr,
        "channels": 2,
        "duration_sec": round(len(samples) / sr, 2),
        "trimmed": trimmed,
    }
