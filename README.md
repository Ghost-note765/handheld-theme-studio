# Handheld Theme Studio

100% local Mac OS X Aqua (2000) workstation (macOS & Windows) for creating, validating, and deploying **Nintendo 3DS (Anemone3DS)** themes and **PS Vita (`vtatheme.suprx`)** multi-page dynamic video themes.

## Local-Only Privacy & Architecture
- Runs strictly on `127.0.0.1` (localhost-only, zero cloud servers, zero telemetry, zero AI API calls).
- Works 100% offline with local MP4 / MP3 / M4A / PNG files and LAN FTP console deployment.
- Network is only used optionally when you paste a YouTube / Bilibili URL (`yt-dlp`) or run first-time Windows setup.

## Quick Start

### macOS
1. Place external CLI binaries (`kame-tools`, `brstm_converter`, `at9` + `libat9codec.dylib`, optional `yt-dlp`) in `bin/` (or on `PATH`).
2. Run `python3 build_app_bundle.py` once to generate `Handheld Theme Studio.app`, then double-click it (starts `http://127.0.0.1:18420` and opens your browser).
- Uses native macOS `AVFoundation` (`bin/hts-media`) and `afconvert` — zero `ffmpeg` required.

### Windows 10 / 11
1. First time only, right-click `scripts\setup_windows.ps1` → **Run with PowerShell** (installs `pillow`, `numpy`, `ffmpeg`, `yt-dlp.exe`, `at9.exe`, and checks `kame-tools.exe` + `brstm_converter.exe` in `bin\`).
2. Double-click **`Launch Handheld Theme Studio.vbs`** (silent, no CMD window) or `Launch Handheld Theme Studio.bat`.
- Uses `ffmpeg` / `ffprobe` backend automatically with `CREATE_NO_WINDOW` (no flashing console popups).

### CLI (macOS & Windows)
```bash
python3 -m studio serve --port 18420
python3 -m studio import-existing
python3 -m studio probe
python3 -m studio build <project_id> --target both
python3 -m studio validate /path/to/theme.zip
python3 -m studio deploy <project_id>
```

## Non-Bypassable Hardware Safety Gates

1. **3DS `bgm.bcstm` Anti-Freeze Gate**: Enforces strict Stereo (`ch=2`), `INFO=0x100`, `Track[0]=[0,1]`, DSP-ADPCM (`codec=2`), standard sample rate (`16000 Hz`), `<= 3,371,008 B`, and round-trip decode via `brstm_converter`. Mono BCSTM is unconditionally blocked.
2. **PS Vita VTA Gate**: Enforces `VTV1` header + frame-by-frame zlib decompression integrity, 8-bit indexed PNG (`mode=P`), clean `theme.xml` (`start="afterFade"`, no `<MusicUI>`), and `< 5 MiB` `bgm.at9`.
3. **Transactional PSV `app.db` Registration**: Downloads `/ur0:/shell/db/app.db` → saves timestamped backup in `workspace/backups/` → writes UTF-16-LE BLOBs → uploads with safe `8192`-byte FTP blocksize → reads back byte-for-byte SHA-256 + `PRAGMA integrity_check == ok` → auto-rolls back on any mismatch.

## Open-Source Credits & Licenses

See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and [`LICENSE`](LICENSE) (also accessible inside the app via **菜单栏 → 关于与开源声明**, **工具栏 → 开源致谢**, or **底栏 → 第三方开源声明**):

- **at9codec** by Slyfalco (MIT with attribution requirement):
  > Uses at9codec, an independent clean-room AT9 codec implementation written by Slyfalco - https://github.com/Slyfalco/at9codec
- **Vita-Theme-Architect / vtatheme (`vtatheme.suprx` & VTV1 format)** by Slyfalco — https://github.com/Slyfalco/Vita-Theme-Architect
- **kame-tools** by beelzy (GPL-3.0, isolated external CLI subprocess) — https://gitlab.com/beelzy/kame-tools
- **OpenRevolution (`brstm_converter`)** by I.C. / ic-scm (GPL-3.0, isolated external CLI subprocess) — https://github.com/ic-scm/OpenRevolution
- **Anemone3DS** by astronautlevel2 & contributors (format compatibility) — https://github.com/astronautlevel2/Anemone3DS
- **yt-dlp** (The Unlicense, optional external CLI subprocess — YouTube & Bilibili) — https://github.com/yt-dlp/yt-dlp
- **FFmpeg / FFprobe** (LGPL/GPL, optional Windows/Linux media backend subprocess) — https://ffmpeg.org
- **Pillow** (MIT-CMU) & **NumPy** (BSD-3-Clause)
- **UI Design Heritage**: Mac OS X Aqua Human Interface Guidelines (Preliminary, September 8, 2000).
