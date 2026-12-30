"""Handheld Theme Studio — Cross-platform configuration & external tool discovery (macOS / Windows / Linux)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"
PLATFORM_NAME = "windows" if IS_WINDOWS else ("macos" if IS_MACOS else "linux")

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"
BIN_DIR = ROOT_DIR / "bin"
ASSETS_DIR = ROOT_DIR / "assets"
PSV_BASE_ICONS_DIR = ASSETS_DIR / "psv_base_icons"
WORKSPACE_DIR = Path(os.environ.get("HTS_WORKSPACE", str(ROOT_DIR / "workspace")))
PROJECTS_DIR = WORKSPACE_DIR / "projects"
BACKUPS_DIR = WORKSPACE_DIR / "backups"
CACHE_DIR = WORKSPACE_DIR / "cache"
CONSOLES_FILE = WORKSPACE_DIR / "consoles.json"

# Optional external directory for importing legacy 3DS/PSV theme collections
_IMPORT_DIR_ENV = os.environ.get("HTS_IMPORT_DIR", "").strip()
DEFAULT_SCRATCH_DIR = Path(_IMPORT_DIR_ENV) if _IMPORT_DIR_ENV else None

DEFAULT_PORT = int(os.environ.get("HTS_PORT", "18420"))

# Strict hardware safety limits (verified on real 3DS & PS Vita hardware)
BCSTM_HARD_MAX_BYTES = 3_371_008
BCSTM_SAFE_TARGET_BYTES = 3_265_408
BCSTM_ALLOWED_SAMPLE_RATES = (16000, 22050, 24000, 32000, 44100, 48000)
BCSTM_DEFAULT_SAMPLE_RATE = 16000
BCSTM_MAX_SAFE_DURATION_SEC = 175.0

AT9_HARD_MAX_BYTES = 5_242_880
PSV_FTP_DB_BLOCKSIZE = 8192  # Prevents ftpvita 32KB tail truncation on app.db!


def subproc_kwargs() -> Dict[str, Any]:
    """Suppress flashing CMD windows on Windows when spawning CLI tools."""
    if IS_WINDOWS and hasattr(subprocess, "CREATE_NO_WINDOW"):
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def ensure_dirs() -> None:
    for d in (BIN_DIR, WORKSPACE_DIR, PROJECTS_DIR, BACKUPS_DIR, CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _exe_names(base: str) -> List[str]:
    if IS_WINDOWS:
        return [f"{base}.exe", base] if not base.lower().endswith(".exe") else [base]
    return [base]


def _find_tool(env_key: str, extra_candidates: List[str], bin_names: List[str]) -> str | None:
    if os.environ.get(env_key):
        p = Path(os.environ[env_key])
        if p.is_file():
            return str(p)

    # Check local studio bin/ and bin/win64/ first (portable offline bundle!)
    search_dirs = [BIN_DIR, BIN_DIR / ("win64" if IS_WINDOWS else "macos")]
    for d in search_dirs:
        for bn in bin_names:
            for nm in _exe_names(bn):
                p = d / nm
                if p.is_file():
                    return str(p)

    for c in extra_candidates:
        p = Path(c)
        if p.is_file():
            return str(p)

    for bn in bin_names:
        found = shutil.which(bn)
        if found:
            return found
    return None


def resolve_tools() -> Dict[str, Any]:
    mac_node = ["/opt/homebrew/bin/node", "/usr/local/bin/node"] if IS_MACOS else []

    tools: Dict[str, Any] = {
        "kame_tools": _find_tool("HTS_KAME_TOOLS", [], ["kame-tools"]),
        "brstm_converter": _find_tool("HTS_BRSTM_CONVERTER", [], ["brstm_converter"]),
        "at9": _find_tool("HTS_AT9", [], ["at9", "at9tool"]),
        "yt_dlp": _find_tool("HTS_YT_DLP", [], ["yt-dlp"]),
        "node": _find_tool("HTS_NODE", mac_node, ["node"]),
        "ffmpeg": _find_tool("HTS_FFMPEG", ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"], ["ffmpeg"]),
        "ffprobe": _find_tool("HTS_FFPROBE", ["/opt/homebrew/bin/ffprobe", "/usr/local/bin/ffprobe"], ["ffprobe"]),
        "afconvert": _find_tool("HTS_AFCONVERT", ["/usr/bin/afconvert"], ["afconvert"]) if IS_MACOS else None,
        "swiftc": _find_tool("HTS_SWIFTC", ["/usr/bin/swiftc"], ["swiftc"]) if IS_MACOS else None,
        "hts_media": str(BIN_DIR / "hts-media") if (IS_MACOS and (BIN_DIR / "hts-media").is_file()) else None,
    }
    return tools


def active_media_backend(tools: Dict[str, Any] | None = None) -> str:
    forced = os.environ.get("HTS_MEDIA_BACKEND", "").strip().lower()
    if forced in ("avfoundation", "ffmpeg"):
        return forced
    t = tools if tools is not None else resolve_tools()
    if IS_MACOS and (t.get("hts_media") or t.get("swiftc")):
        return "avfoundation"
    if t.get("ffmpeg") and t.get("ffprobe"):
        return "ffmpeg"
    return "avfoundation" if IS_MACOS else "ffmpeg"


def active_audio_backend(tools: Dict[str, Any] | None = None) -> str:
    t = tools if tools is not None else resolve_tools()
    if IS_MACOS and t.get("afconvert"):
        return "afconvert"
    return "ffmpeg"


def required_tool_keys(tools: Dict[str, Any] | None = None) -> List[str]:
    t = tools if tools is not None else resolve_tools()
    req = ["kame_tools", "brstm_converter", "at9"]
    if active_media_backend(t) == "ffmpeg" or active_audio_backend(t) == "ffmpeg":
        req.extend(["ffmpeg", "ffprobe"])
    else:
        req.append("afconvert")
    return req


CREDITS = [
    {
        "name": "at9codec",
        "author": "Slyfalco",
        "url": "https://github.com/Slyfalco/at9codec",
        "license": "MIT (with attribution requirement)",
        "role": "PS Vita bgm.at9 音频编码（外部子进程）",
        "notice": "Uses at9codec, an independent clean-room AT9 codec implementation written by Slyfalco - https://github.com/Slyfalco/at9codec",
    },
    {
        "name": "Vita-Theme-Architect / vtatheme (VTV1)",
        "author": "Slyfalco",
        "url": "https://github.com/Slyfalco/Vita-Theme-Architect",
        "license": "Community Format / Plugin",
        "role": "PS Vita 多页动态壁纸 VTV1 容器格式与 vtatheme.suprx 规范",
        "notice": "Multi-page animated LiveArea wallpaper container (VTV1) and <m_vtaExtensions> XML schema designed for vtatheme.suprx.",
    },
    {
        "name": "kame-tools",
        "author": "beelzy",
        "url": "https://gitlab.com/beelzy/kame-tools",
        "license": "GPL-3.0 (external subprocess)",
        "role": "3DS body_LZ.bin / info.smdh 主题打包与回环解包校验",
        "notice": "3DS theme compiler invoked strictly as an isolated external CLI subprocess.",
    },
    {
        "name": "OpenRevolution (brstm_converter)",
        "author": "I.C. / ic-scm",
        "url": "https://github.com/ic-scm/OpenRevolution",
        "license": "GPL-3.0 (external subprocess)",
        "role": "3DS 严格立体声 bgm.bcstm 编码与解码回环安检",
        "notice": "BCSTM stereo DSP-ADPCM encoder & round-trip decode verifier invoked as an isolated external CLI subprocess.",
    },
    {
        "name": "Anemone3DS",
        "author": "astronautlevel2 & contributors",
        "url": "https://github.com/astronautlevel2/Anemone3DS",
        "license": "GPL-3.0 (format compatibility)",
        "role": "3DS 主题包目录与 /Themes/*.zip 兼容规范",
        "notice": "Output ZIP structure targets Anemone3DS theme installer conventions (no Anemone3DS code bundled).",
    },
    {
        "name": "yt-dlp",
        "author": "yt-dlp contributors",
        "url": "https://github.com/yt-dlp/yt-dlp",
        "license": "The Unlicense (optional subprocess)",
        "role": "可选 YouTube / Bilibili 视频与音频拉流",
        "notice": "Optional external media downloader invoked as an isolated CLI subprocess.",
    },
    {
        "name": "FFmpeg / FFprobe",
        "author": "FFmpeg Project",
        "url": "https://ffmpeg.org",
        "license": "LGPL / GPL (optional subprocess)",
        "role": "Windows / Linux 本地视频抽帧与音频解码后端",
        "notice": "Used on Windows/Linux for local video frame/clip extraction and audio decoding.",
    },
    {
        "name": "Pillow & NumPy",
        "author": "Pillow / NumPy Contributors",
        "url": "https://python-pillow.org",
        "license": "MIT-CMU / BSD-3-Clause",
        "role": "双屏排版、RGB565 模拟、256 色量化与闪帧/字幕算法",
        "notice": "Python imaging (Pillow) and numerical array processing (NumPy) libraries.",
    },
    {
        "name": "Mac OS X Aqua Human Interface Guidelines (2000)",
        "author": "Apple Computer, Inc.",
        "url": "https://aresluna.org/ui-style-guides/",
        "license": "Historical Design Reference",
        "role": "界面控件尺寸、抽屉、蓝条选项卡与拟物视觉致敬",
        "notice": "Interface metrics & visual grammar inspired by Mac OS X Aqua HIG (Preliminary, Sept 8, 2000).",
    },
]
