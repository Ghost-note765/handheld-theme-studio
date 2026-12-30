"""Builds the double-clickable Handheld Theme Studio.app macOS bundle
with a glossy Aqua-style AppIcon.icns generated programmatically via Pillow + iconutil.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
APP_DIR = ROOT / "Handheld Theme Studio.app"


def render_aqua_icon(size: int) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    pad = int(size * 0.06)
    r = int(size * 0.22)
    x0, y0, x1, y1 = pad, pad, size - pad, size - pad

    # Glossy Aqua blue rounded squircle gradient
    for y in range(y0, y1):
        t = (y - y0) / max(1, (y1 - y0))
        if t < 0.48:
            f = t / 0.48
            col = (
                int(180 * (1 - f) + 64 * f),
                int(228 * (1 - f) + 156 * f),
                int(255 * (1 - f) + 245 * f),
                255,
            )
        else:
            f = (t - 0.48) / 0.52
            col = (
                int(32 * (1 - f) + 115 * f),
                int(116 * (1 - f) + 206 * f),
                int(224 * (1 - f) + 255 * f),
                255,
            )
        dr.line([(x0, y), (x1, y)], fill=col)

    # Mask into rounded rectangle
    mask = Image.new("L", (size, size), 0)
    mdr = ImageDraw.Draw(mask)
    mdr.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=255)
    im.putalpha(mask)

    # Outer glossy border & top specular gel highlight
    overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    odr = ImageDraw.Draw(overlay)
    odr.ellipse(
        [int(size * 0.14), int(size * 0.09), int(size * 0.86), int(size * 0.42)],
        fill=(255, 255, 255, 92),
    )
    odr.rounded_rectangle(
        [x0, y0, x1, y1],
        radius=r,
        outline=(22, 74, 148, 220),
        width=max(2, size // 64),
    )

    # Stylized 3DS dual-screen + Vita emblem
    bw = max(2, size // 48)
    # Top 3DS wide screen
    odr.rounded_rectangle(
        [int(size * 0.22), int(size * 0.24), int(size * 0.78), int(size * 0.51)],
        radius=max(3, size // 28),
        fill=(14, 24, 42, 235),
        outline=(220, 244, 255, 240),
        width=bw,
    )
    # Vibrant cyan/magenta waveform bar inside top screen
    odr.rounded_rectangle(
        [int(size * 0.28), int(size * 0.34), int(size * 0.72), int(size * 0.41)],
        radius=max(2, size // 48),
        fill=(62, 244, 222, 240),
    )
    # Bottom 3DS screen
    odr.rounded_rectangle(
        [int(size * 0.28), int(size * 0.59), int(size * 0.72), int(size * 0.80)],
        radius=max(3, size // 32),
        fill=(14, 24, 42, 235),
        outline=(185, 226, 255, 235),
        width=bw,
    )
    odr.rounded_rectangle(
        [int(size * 0.35), int(size * 0.67), int(size * 0.65), int(size * 0.72)],
        radius=max(2, size // 48),
        fill=(255, 118, 186, 235),
    )
    return Image.alpha_composite(im, overlay)


def build_app_bundle() -> Path:
    if APP_DIR.exists():
        shutil.rmtree(APP_DIR)
    macos_dir = APP_DIR / "Contents" / "MacOS"
    res_dir = APP_DIR / "Contents" / "Resources"
    macos_dir.mkdir(parents=True, exist_ok=True)
    res_dir.mkdir(parents=True, exist_ok=True)

    # Generate .icns via macOS iconutil
    with tempfile.TemporaryDirectory(prefix="hts_icon_") as td:
        iconset = Path(td) / "AppIcon.iconset"
        iconset.mkdir()
        for sz in (16, 32, 128, 256, 512):
            render_aqua_icon(sz).save(iconset / f"icon_{sz}x{sz}.png")
            render_aqua_icon(sz * 2).save(iconset / f"icon_{sz}x{sz}@2x.png")
        subprocess.check_call(["/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(res_dir / "AppIcon.icns")])

    info_plist = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>Handheld Theme Studio</string>
  <key>CFBundleDisplayName</key>
  <string>Handheld Theme Studio</string>
  <key>CFBundleIdentifier</key>
  <string>io.github.ghost-note765.handheld-theme-studio</string>
  <key>CFBundleVersion</key>
  <string>1.0.0</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0.0</string>
  <key>CFBundleExecutable</key>
  <string>launch</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>LSUIElement</key>
  <false/>
</dict>
</plist>
"""
    (APP_DIR / "Contents" / "Info.plist").write_text(info_plist, encoding="utf-8")

    launch_sh = f"""#!/bin/zsh
set -euo pipefail
STUDIO_DIR="{ROOT}"
PORT="${{HTS_PORT:-18420}}"
URL="http://127.0.0.1:${{PORT}}"
LOG_FILE="${{STUDIO_DIR}}/workspace/server.log"
mkdir -p "${{STUDIO_DIR}}/workspace"

# If already running, just open the browser tab and exit
if /usr/bin/curl -sf "${{URL}}/api/status" >/dev/null 2>&1; then
  /usr/bin/open "${{URL}}"
  exit 0
fi

# Open browser once localhost server is ready
(
  for _ in $(seq 1 40); do
    if /usr/bin/curl -sf "${{URL}}/api/status" >/dev/null 2>&1; then
      /usr/bin/open "${{URL}}"
      exit 0
    fi
    sleep 0.2
  done
) >/dev/null 2>&1 &

# Keep server as foreground main process so macOS LaunchServices never reaps it
cd "${{STUDIO_DIR}}"
exec /usr/bin/python3 -m studio serve --port "${{PORT}}" >>"${{LOG_FILE}}" 2>&1
"""
    launch_path = macos_dir / "launch"
    launch_path.write_text(launch_sh, encoding="utf-8")
    launch_path.chmod(launch_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"Built macOS launcher bundle: {APP_DIR}")
    return APP_DIR


if __name__ == "__main__":
    build_app_bundle()
