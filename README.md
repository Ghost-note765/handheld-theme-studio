# 影格 · Shadow Cube · シャドウキューブ

Mac OS X Aqua (2000) 风格的本地掌机主题与动态壁纸工作站，一站完成 **Nintendo 3DS（Anemone3DS）** 与 **PS Vita（`vtatheme.suprx` 动态壁纸）** 的选帧、构图、实机预览、防变砖安检与局域网 FTP 批量推送。支持 **macOS（Apple Silicon）** 与 **Windows 10/11**，内置简体中文（影格）/ 繁體中文（影格）/ English（Shadow Cube）/ 日本語（シャドウキューブ）。

> **Shadow Cube** (**影格** / **シャドウキューブ**) — A 100% local Mac OS X Aqua (2000) workstation for creating, validating, and deploying **Nintendo 3DS (Anemone3DS)** themes and **PS Vita (`vtatheme.suprx`)** multi-page dynamic video themes.

## 下载与快速开始 / Download & Quick Start

普通用户推荐直接前往 [**Releases**](https://github.com/Ghost-note765/handheld-theme-studio/releases) 下载对应系统的便携压缩包：

- **macOS (Apple Silicon)**：下载 `Shadow-Cube-v1.2.1-macos-arm64.zip`，解压后双击 `Shadow Cube.app`（中文系统显示为 **影格**，日文显示 **シャドウキューブ**，内置工具链与 Python 依赖，免装 `ffmpeg`）。首次若遇系统拦截，右键 → 打开，或终端执行 `xattr -cr "Shadow Cube.app"`。
- **Windows 10 / 11**：下载 `Shadow-Cube-v1.2.1-win64-portable.zip`，首次右键运行 `scripts\setup_windows.ps1` 安装依赖，日常双击 `Launch Shadow Cube.vbs` 无黑框启动。

### 从源码运行 / Run from Source

```bash
pip install -r requirements.txt
# macOS: 生成本地 .app 后双击，或直接起本地服务
python3 build_app_bundle.py
python3 -m studio serve --port 18420
```

## 核心特性 / Highlights

- **100% 本地离线优先**：仅监听 `127.0.0.1`，零云端上传、零遥测；支持本地 MP4 / MP3 / M4A / PNG，也支持粘贴 YouTube / B站（BV / `b23.tv` / 分P / 分享文案）自动拉流抽帧。
- **真实 3DS / 2DS 家族实机预览**：收录 New 3DS LL / New 3DS 小三 / Old 3DS LL / Old 3DS 小三 / New 2DS LL 共 18 款考据实机壳色（按真实展开内面、边框、按键与物理转轴比例还原），支持 `★` 一键收藏与壳体按键交互、TN/IPS 屏幕滤镜、双屏直拖构图与竖屏跨轴连图。
- **PS Vita 多页动态壁纸 & 气泡工坊**：支持多页 VTV1 循环片段编排、流畅度预算、15 种 `vtatheme` 翻页动效试看、21 个系统应用气泡与消息气泡实时调色/渐变/单项换图。
- **不可绕过的硬件安全闸门**：
  1. **3DS `bgm.bcstm` 防死机安检**：强制立体声（`ch=2`）、`INFO=0x100`、`Track[0]=[0,1]`、`16000 Hz` DSP-ADPCM、`<= 3.21 MiB` 与回环解码核验，单声道直接拦截。
  2. **PS Vita VTA 安检**：校验 `VTV1` 逐帧 zlib 解压、8-bit 索引 PNG、`theme.xml` 与 `< 5 MiB` `bgm.at9`。
  3. **PSV `app.db` 事务写入与自动回滚**：推送前先备份 `app.db` 至本地，按安全 `8192` 字节块上传后逐字节回读校验 SHA-256 与 SQLite 完整性，异常自动回滚。
- **多机并行增量推送**：支持同时勾选多台 3DS 与 PS Vita 并行 FTP 推送，按 SHA-256 增量跳过未改动大文件。

## CLI 命令

```bash
python3 -m studio serve --port 18420
python3 -m studio import-existing
python3 -m studio probe
python3 -m studio build <project_id> --target both
python3 -m studio validate /path/to/theme.zip
python3 -m studio deploy <project_id>
```

## 开源致谢与许可 / Credits & Licenses

详见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 与 [`LICENSE`](LICENSE)：

- **at9codec** by Slyfalco (MIT with attribution):
  > Uses at9codec, an independent clean-room AT9 codec implementation written by Slyfalco - https://github.com/Slyfalco/at9codec
- **Vita-Theme-Architect / vtatheme (`vtatheme.suprx` & VTV1)** by Slyfalco — https://github.com/Slyfalco/Vita-Theme-Architect
- **kame-tools** by beelzy (GPL-3.0, external CLI subprocess) — https://gitlab.com/beelzy/kame-tools
- **OpenRevolution (`brstm_converter`)** by I.C. / ic-scm (GPL-3.0, external CLI subprocess) — https://github.com/ic-scm/OpenRevolution
- **Anemone3DS** by astronautlevel2 & contributors — https://github.com/astronautlevel2/Anemone3DS
- **yt-dlp** (The Unlicense) — https://github.com/yt-dlp/yt-dlp
- **FFmpeg / FFprobe** (LGPL/GPL) — https://ffmpeg.org
- **Pillow** (MIT-CMU) & **NumPy** (BSD-3-Clause)
- **UI Design Heritage**: Mac OS X Aqua Human Interface Guidelines (Preliminary, September 8, 2000).
