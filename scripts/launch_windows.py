"""Zero-console Windows launcher for 影格 / Shadow Cube.

Prioritizes the bundled embedded Python (python\\pythonw.exe) and bundled bin\\
tools so the standalone package runs cleanly on any Windows 10/11 x64 PC
without requiring a system Python installation or modified PATH.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _show_error(message: str, title: str = "影格 / Shadow Cube") -> None:
    if os.environ.get("HTS_NO_GUI_ALERT") == "1":
        sys.stderr.write(f"{title}: {message}\n")
        return
    try:
        ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
    except Exception:
        sys.stderr.write(f"{title}: {message}\n")


def _server_ready(status_url: str, timeout: float = 0.8) -> bool:
    try:
        req = urllib.request.Request(status_url, headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _pick_server_python() -> Path:
    for rel in ("python/pythonw.exe", "python/python.exe"):
        cand = ROOT / rel
        if cand.is_file():
            return cand
    cur = Path(sys.executable)
    if cur.name.lower() == "python.exe":
        pw = cur.with_name("pythonw.exe")
        if pw.is_file():
            return pw
    return cur


def _open_browser(url: str) -> None:
    if os.environ.get("HTS_NO_BROWSER") == "1":
        return
    try:
        os.startfile(url)  # type: ignore[attr-defined]
    except Exception:
        try:
            webbrowser.open(url)
        except Exception:
            pass


def main() -> int:
    port = (os.environ.get("HTS_PORT") or "18420").strip() or "18420"
    url = f"http://127.0.0.1:{port}"
    status_url = f"{url}/api/status"

    if _server_ready(status_url):
        _open_browser(url)
        return 0

    workspace = Path(os.environ.get("HTS_WORKSPACE") or str(ROOT / "workspace"))
    workspace.mkdir(parents=True, exist_ok=True)
    log_path = workspace / "server.log"

    env = dict(os.environ)
    env["HTS_WORKSPACE"] = str(workspace)
    env["HTS_PORT"] = port
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    extra_paths = [str(p) for p in (ROOT / "bin", ROOT / "python") if p.is_dir()]
    old_path = env.get("PATH", "")
    env["PATH"] = os.pathsep.join(extra_paths + ([old_path] if old_path else []))

    server_py = _pick_server_python()
    flags = 0
    if sys.platform == "win32":
        flags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )

    try:
        with open(log_path, "ab") as log_fh:
            log_fh.write(
                f"\n--- Launch {time.strftime('%Y-%m-%d %H:%M:%S')} ({server_py}) ---\n".encode("utf-8")
            )
            log_fh.flush()
            proc = subprocess.Popen(
                [str(server_py), "-m", "studio", "serve", "--port", port],
                cwd=str(ROOT),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log_fh,
                stderr=log_fh,
                creationflags=flags,
                close_fds=True,
            )
    except Exception as exc:
        _show_error(f"无法启动本地工作站服务：\n{exc}\n\nPython: {server_py}")
        return 1

    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        if _server_ready(status_url, timeout=0.6):
            _open_browser(url)
            return 0
        if proc.poll() is not None:
            break
        time.sleep(0.2)

    tail = ""
    try:
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-600:].strip()
    except Exception:
        pass
    _show_error(
        f"本地服务未能在 127.0.0.1:{port} 启动。\n\n日志文件：{log_path}\n\n{tail}"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
