# Third-Party Open-Source Notices & Attributions

影格 / Shadow Cube (シャドウキューブ) orchestrates and integrates with the following open-source
projects and community formats. All external CLI encoders/tools are invoked as
isolated external subprocesses and remain subject to their respective licenses.

1. **at9codec** — by Slyfalco
   - Repository: https://github.com/Slyfalco/at9codec
   - License: MIT (with attribution requirement)
   - Notice:
     > Uses at9codec, an independent clean-room AT9 codec implementation written by Slyfalco - https://github.com/Slyfalco/at9codec
   - Usage: Encodes 48 kHz stereo PCM WAV audio into PS Vita `bgm.at9` (`--vita-system-bgm --loop`).

2. **Vita-Theme-Architect / vtatheme (`vtatheme.suprx` & VTV1 container format)** — by Slyfalco
   - Repository: https://github.com/Slyfalco/Vita-Theme-Architect
   - Usage: PS Vita multi-page animated wallpaper format (`VTV1` zlib-compressed 256-color frames and `<m_vtaExtensions>` `theme.xml` schema).

3. **kame-tools** — by beelzy
   - Repository: https://gitlab.com/beelzy/kame-tools
   - License: GPL-3.0 (invoked strictly as an external CLI subprocess)
   - Usage: Compiles `theme.rc` + textures + `bgm.bcstm` into Nintendo 3DS `body_LZ.bin` & `info.smdh`, and performs round-trip extraction checks.

4. **OpenRevolution (`brstm_converter`)** — by I.C. / ic-scm
   - Repository: https://github.com/ic-scm/OpenRevolution
   - License: GPL-3.0 (invoked strictly as an external CLI subprocess)
   - Usage: Encodes strict stereo 16 kHz DSP-ADPCM `bgm.bcstm` and runs mandatory round-trip decode verification before 3DS deployment.

5. **Anemone3DS** — by astronautlevel2 & contributors
   - Repository: https://github.com/astronautlevel2/Anemone3DS
   - License: GPL-3.0 (format compatibility only; no code bundled)
   - Usage: Target 3DS `/Themes/*.zip` layout (`body_LZ.bin`, `info.smdh`, `bgm.bcstm`, `preview.png`).

6. **yt-dlp** — by yt-dlp contributors
   - Repository: https://github.com/yt-dlp/yt-dlp
   - License: The Unlicense (optional external CLI subprocess)
   - Usage: Optional YouTube & Bilibili separate video/audio stream downloader.

7. **FFmpeg / FFprobe** — by the FFmpeg project
   - Website: https://ffmpeg.org
   - License: LGPL-2.1+ / GPL (optional external CLI subprocess on Windows/Linux)
   - Usage: Local video probing, frame/clip extraction, and audio decoding on Windows/Linux.

8. **Pillow (PIL Fork)** — by Jeffrey A. Clark & contributors
   - Website: https://python-pillow.org
   - License: MIT-CMU
   - Usage: Image compositing, palette extraction, RGB565 simulation, and 8-bit indexed PNG / VTV1 quantization.

9. **NumPy** — by NumPy developers
   - Website: https://numpy.org
   - License: BSD-3-Clause
   - Usage: Deterministic flash-frame / subtitle-risk analysis, PCM16 stereo audio trimming/fading, and fast pixel operations.

10. **Mac OS X Aqua Human Interface Guidelines (Preliminary, September 8, 2000)** — Apple Computer, Inc.
    - Historical UI design reference tribute for window metrics, sliding drawers, tabs, pill gel buttons, and modal sheets.
