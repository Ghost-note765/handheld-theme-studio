"""Builds shareable, zero-personal-data release packages for friends:
1. dist/Handheld-Theme-Studio-v<ver>-macos-arm64.zip
   - Fully self-contained signed Swift WKWebView .app (bundles studio/, web/,
     arm64 bin/ tools, PIL + numpy pydeps, and writes user data to
     ~/Library/Application Support/HandheldThemeStudio).
2. dist/Handheld-Theme-Studio-v<ver>-win64-portable.zip
   - Clean Windows 10/11 portable bundle with one-click setup_windows.ps1
     and silent .vbs launcher.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
VERSION = "1.2.1"

MAC_GUIDE = """影格 / Shadow Cube / シャドウキューブ — macOS (Apple Silicon) 独立便携版使用说明
==============================================================

1. 首次打开（防 macOS 拦截提示）
   本工具为本地开源自签名应用，未交 Apple 开发者年费。首次打开若提示「无法验证开发者 / 已损坏」：
   - 方法 A：按住 Control 键点击「Shadow Cube.app」（中文系统显示为「影格」）→ 点「打开」→ 确认打开。
   - 方法 B：打开「终端」执行一次去除隔离属性即可：
     xattr -cr "把App拖到这里"

2. 数据存放与完全离线运行
   - 本软件 100% 本地运行（仅监听 127.0.0.1），不上传任何文件。
   - 你新建的项目、掌机 IP 配置和 PSV app.db 备份保存在：
     ~/Library/Application Support/HandheldThemeStudio/
   - 把本地 MP4 / MP3 / 图片拖入即可离线制作 3DS & PS Vita 主题。
   - 如需拉取 YouTube 视频，建议本机安装 Node.js（brew install node）；B站（BV / b23.tv / 分享文案）免 Node 直接可用。

3. 快捷键
   - Cmd+R：刷新界面
   - Cmd+B：在系统默认浏览器另开页面
   - Cmd+Q：退出窗口并自动关闭本地服务

4. 开源致谢与许可
   详见包内 THIRD_PARTY_NOTICES.md 与应用内「开源致谢」弹窗。
   特别鸣谢：at9codec (Slyfalco, MIT)、Vita-Theme-Architect (Slyfalco)、
   kame-tools (beelzy, GPL-3.0)、OpenRevolution (GPL-3.0)、yt-dlp (Unlicense)。
"""

WIN_GUIDE = """影格 / Shadow Cube / シャドウキューブ — Windows 10/11 便携版使用说明
==================================================

1. 首次安装环境（仅需一次）
   右键点击 scripts\\setup_windows.ps1 → 选择「使用 PowerShell 运行」：
   - 自动安装 Python 依赖（pillow、numpy）、FFmpeg、Node.js、yt-dlp.exe 与 at9.exe。
   - 3DS 编码器（kame-tools.exe、brstm_converter.exe）按脚本最后提示放入 bin\\ 目录即可。

2. 日常启动
   - 双击「Launch Shadow Cube.vbs」（静默无黑框，自动拉起本地工作站并打开浏览器）。
   - 或双击「Launch Shadow Cube.bat」。

3. 完全本地运行
   - 仅监听 127.0.0.1:18420，零云端上传；项目与掌机配置存在本目录 workspace\\ 下。

4. 开源致谢与许可
   详见 THIRD_PARTY_NOTICES.md 与 LICENSE。
"""


WIN_STANDALONE_GUIDE = """影格 / Shadow Cube / シャドウキューブ — Windows 10/11 (x64) 独立便携版使用说明
===================================================================

本压缩包为「零环境配置、解压即用」的 Windows x64 完整独立版：
已内置 Python 3.12 Embeddable（含 Pillow、NumPy）以及全套外部编码工具：
- bin\\ffmpeg.exe / ffprobe.exe（音视频解码与抽帧）
- bin\\yt-dlp.exe（Bilibili / YouTube 素材拉取）
- bin\\at9.exe + at9codec.dll（PS Vita bgm.at9 音频编码）
- bin\\kame-tools.exe（3DS body_LZ.bin / info.smdh 打包与回环安检）
- bin\\brstm_converter.exe（3DS 严格立体声 bgm.bcstm 编码与回环解码安检）

1. 启动方式（无需安装 Python，无需配置环境变量）
   - 解压到任意目录后，直接双击「Launch Shadow Cube.vbs」。
   - 将以无黑框静默方式启动本地工作站（127.0.0.1:18420），并自动打开系统默认浏览器。
   - 若双击「Launch Shadow Cube.bat」，同样会优先调用包内自带的嵌入式 Python 与 bin\\ 工具。

2. 完全本地运行与数据存放
   - 本软件 100% 本地运行（仅监听 127.0.0.1），不上传任何个人文件。
   - 你创建的项目、掌机 IP 配置与备份均保存在本目录的 workspace\\ 文件夹下。
   - 拖拽本地 MP4 / MP3 / 图片即可完全离线制作 3DS & PS Vita 动态主题。
   - 注：B 站视频（BV / b23.tv / 分享文案）直接可用；如需拉取 YouTube，可按需安装 Node.js。

3. 开源致谢与许可
   详见包内 LICENSE、THIRD_PARTY_NOTICES.md、assets\\AT9CODEC_LICENSE.txt 与 bin\\LICENSE.*.txt。
   特别鸣谢：at9codec (Slyfalco, MIT)、Vita-Theme-Architect (Slyfalco)、
   kame-tools (beelzy, GPL-3.0)、OpenRevolution (GPL-3.0)、FFmpeg、yt-dlp (Unlicense)。
"""


def portable_swift_source() -> str:
    return r'''import Cocoa
import WebKit

final class PortableStudioDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    var serverProc: Process?
    let port = ProcessInfo.processInfo.environment["HTS_PORT"] ?? "18420"
    var serverURL: URL { URL(string: "http://127.0.0.1:\(port)/?native=1")! }
    var statusURL: URL { URL(string: "http://127.0.0.1:\(port)/api/status")! }

    var appResourceDir: URL {
        Bundle.main.resourceURL!.appendingPathComponent("app", isDirectory: true)
    }
    var pydepsDir: URL {
        Bundle.main.resourceURL!.appendingPathComponent("pydeps", isDirectory: true)
    }
    var workspaceDir: URL {
        let appSup = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
        return appSup.appendingPathComponent("HandheldThemeStudio", isDirectory: true)
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMenu()
        setupWindow()
        ensureServerAndLoad()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let proc = serverProc, proc.isRunning {
            proc.terminate()
        }
    }

    private func setupMenu() {
        let mainMenu = NSMenu()
        let appMenuItem = NSMenuItem()
        mainMenu.addItem(appMenuItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Save Project", action: #selector(triggerSave), keyEquivalent: "s")
        appMenu.addItem(withTitle: "Reload Window", action: #selector(reloadPage), keyEquivalent: "r")
        appMenu.addItem(withTitle: "Open in Browser", action: #selector(openInBrowser), keyEquivalent: "b")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Quit Shadow Cube", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appMenuItem.submenu = appMenu

        let editMenuItem = NSMenuItem()
        mainMenu.addItem(editMenuItem)
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(withTitle: "Undo", action: #selector(triggerUndo), keyEquivalent: "z")
        editMenu.addItem(withTitle: "Redo", action: #selector(triggerRedo), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu

        NSApp.mainMenu = mainMenu
    }

    private func setupWindow() {
        let frame = NSRect(x: 0, y: 0, width: 1400, height: 880)
        window = NSWindow(
            contentRect: frame,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "影格 · Shadow Cube"
        window.minSize = NSSize(width: 1080, height: 680)
        window.center()

        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        webView = WKWebView(frame: frame, configuration: cfg)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.autoresizingMask = [.width, .height]
        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        webView.loadHTMLString("""
        <html><body style="margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
        font-family:'Lucida Grande',-apple-system,sans-serif;background:linear-gradient(180deg,#c46b94,#873b60);color:#fff;">
        <div style="text-align:center;"><h3>影格 · Shadow Cube</h3><p style="opacity:0.92;">正在启动本地工作站服务 (127.0.0.1)…</p></div>
        </body></html>
        """, baseURL: nil)
    }

    private func ensureServerAndLoad() {
        checkServerReady { [weak self] ready in
            guard let self = self else { return }
            if ready {
                DispatchQueue.main.async { self.loadStudio() }
            } else {
                self.startPythonServer()
                self.pollUntilReady(attemptsLeft: 50)
            }
        }
    }

    private func startPythonServer() {
        try? FileManager.default.createDirectory(at: workspaceDir, withIntermediateDirectories: true)
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        proc.arguments = ["-m", "studio", "serve", "--port", port]
        proc.currentDirectoryURL = appResourceDir

        var env = ProcessInfo.processInfo.environment
        env["HTS_WORKSPACE"] = workspaceDir.path
        let existingPyPath = env["PYTHONPATH"] ?? ""
        env["PYTHONPATH"] = existingPyPath.isEmpty ? pydepsDir.path : "\(pydepsDir.path):\(existingPyPath)"
        let existingPath = env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin"
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:\(existingPath)"
        proc.environment = env

        let logFile = workspaceDir.appendingPathComponent("server.log")
        if !FileManager.default.fileExists(atPath: logFile.path) {
            FileManager.default.createFile(atPath: logFile.path, contents: nil)
        }
        if let fh = try? FileHandle(forWritingTo: logFile) {
            fh.seekToEndOfFile()
            proc.standardOutput = fh
            proc.standardError = fh
        }
        do {
            try proc.run()
            self.serverProc = proc
        } catch {
            DispatchQueue.main.async {
                self.webView.loadHTMLString("<h3>启动本地 Python 失败: \(error)<br/>请先安装 Apple Command Line Tools (xcode-select --install)</h3>", baseURL: nil)
            }
        }
    }

    private func checkServerReady(completion: @escaping (Bool) -> Void) {
        var req = URLRequest(url: statusURL)
        req.timeoutInterval = 1.0
        req.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        URLSession.shared.dataTask(with: req) { _, resp, _ in
            if let http = resp as? HTTPURLResponse, http.statusCode == 200 {
                completion(true)
            } else {
                completion(false)
            }
        }.resume()
    }

    private func pollUntilReady(attemptsLeft: Int) {
        if attemptsLeft <= 0 {
            DispatchQueue.main.async {
                self.webView.loadHTMLString(
                    "<h3>本地服务启动超时</h3><p>请确认已安装 macOS Python 3（终端执行 xcode-select --install），日志见：~/Library/Application Support/HandheldThemeStudio/server.log</p>",
                    baseURL: nil
                )
            }
            return
        }
        checkServerReady { [weak self] ready in
            guard let self = self else { return }
            if ready {
                DispatchQueue.main.async { self.loadStudio() }
            } else {
                DispatchQueue.global().asyncAfter(deadline: .now() + 0.2) {
                    self.pollUntilReady(attemptsLeft: attemptsLeft - 1)
                }
            }
        }
    }

    private func loadStudio() {
        var req = URLRequest(url: serverURL)
        req.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        webView.load(req)
    }

    @objc func reloadPage() { loadStudio() }
    @objc func openInBrowser() { NSWorkspace.shared.open(serverURL) }
    @objc func triggerUndo() { webView?.evaluateJavaScript("window.__htsShortcut && window.__htsShortcut('undo')", completionHandler: nil) }
    @objc func triggerRedo() { webView?.evaluateJavaScript("window.__htsShortcut && window.__htsShortcut('redo')", completionHandler: nil) }
    @objc func triggerSave() { webView?.evaluateJavaScript("window.__htsShortcut && window.__htsShortcut('save')", completionHandler: nil) }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url {
            NSWorkspace.shared.open(url)
        }
        return nil
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = PortableStudioDelegate()
app.delegate = delegate
app.run()
'''


def copy_pydeps(pydeps_dir: Path) -> None:
    import PIL
    import numpy

    pydeps_dir.mkdir(parents=True, exist_ok=True)
    site_root = Path(PIL.__file__).resolve().parent.parent
    for pkg_name in ("PIL", "numpy", "pillow.libs", "numpy.libs"):
        src = site_root / pkg_name
        if src.is_dir():
            shutil.copytree(
                src,
                pydeps_dir / pkg_name,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests", "testing", "*.a", "include"),
            )
    # Also copy dist-info metadata for PIL & numpy for clean introspection
    for di in site_root.glob("*.dist-info"):
        if di.name.lower().startswith(("pillow-", "numpy-")):
            shutil.copytree(di, pydeps_dir / di.name)


def build_macos_portable_zip() -> Path:
    from build_app_bundle import render_aqua_icon

    DIST.mkdir(parents=True, exist_ok=True)
    out_zip = DIST / f"Shadow-Cube-v{VERSION}-macos-arm64.zip"
    if out_zip.exists():
        out_zip.unlink()

    with tempfile.TemporaryDirectory(prefix="hts_rel_mac_") as td:
        stage = Path(td) / f"Shadow-Cube-v{VERSION}-macos-arm64"
        app_dir = stage / "Shadow Cube.app"
        macos_dir = app_dir / "Contents" / "MacOS"
        res_dir = app_dir / "Contents" / "Resources"
        res_app = res_dir / "app"
        res_bin = res_app / "bin"
        macos_dir.mkdir(parents=True, exist_ok=True)
        res_bin.mkdir(parents=True, exist_ok=True)

        # 1. Generate #A3 AppIcon.icns
        iconset = Path(td) / "AppIcon.iconset"
        iconset.mkdir()
        for sz in (16, 32, 128, 256, 512):
            render_aqua_icon(sz).save(iconset / f"icon_{sz}x{sz}.png")
            render_aqua_icon(sz * 2).save(iconset / f"icon_{sz}x{sz}@2x.png")
        subprocess.check_call(
            ["/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(res_dir / "AppIcon.icns")]
        )

        # 2. Compile portable Swift WKWebView executable
        swift_src = Path(td) / "main.swift"
        swift_src.write_text(portable_swift_source(), encoding="utf-8")
        subprocess.check_call(
            [
                "/usr/bin/swiftc",
                "-O",
                "-framework",
                "Cocoa",
                "-framework",
                "WebKit",
                str(swift_src),
                "-o",
                str(macos_dir / "HandheldThemeStudio"),
            ]
        )

        # 3. Copy clean studio code, web UI, license files, and verified arm64 binaries
        shutil.copytree(ROOT / "studio", res_app / "studio", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copytree(ROOT / "web", res_app / "web")
        (res_app / "assets").mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "assets" / "AT9CODEC_LICENSE.txt", res_app / "assets" / "AT9CODEC_LICENSE.txt")
        for doc in ("LICENSE", "THIRD_PARTY_NOTICES.md", "README.md"):
            shutil.copy2(ROOT / doc, res_app / doc)
            shutil.copy2(ROOT / doc, stage / doc)
        (stage / "使用说明-macOS.txt").write_text(MAC_GUIDE, encoding="utf-8")

        for bname in ("kame-tools", "brstm_converter", "at9", "libat9codec.dylib", "hts-media", "yt-dlp"):
            bp = ROOT / "bin" / bname
            if bp.is_file():
                dst = res_bin / bname
                shutil.copy2(bp, dst)
                if not bname.endswith(".dylib"):
                    dst.chmod(0o755)

        # 4. Bundle PIL + NumPy for macOS /usr/bin/python3 (3.9 arm64)
        copy_pydeps(res_dir / "pydeps")

        # 5. Info.plist
        info_plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>Shadow Cube</string>
  <key>CFBundleDisplayName</key>
  <string>Shadow Cube</string>
  <key>CFBundleIdentifier</key>
  <string>io.github.ghost-note765.handheld-theme-studio</string>
  <key>CFBundleVersion</key>
  <string>{VERSION}</string>
  <key>CFBundleShortVersionString</key>
  <string>{VERSION}</string>
  <key>LSHasLocalizedDisplayName</key>
  <true/>
  <key>CFBundleExecutable</key>
  <string>HandheldThemeStudio</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>LSMinimumSystemVersion</key>
  <string>12.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
</dict>
</plist>
"""
        (app_dir / "Contents" / "Info.plist").write_text(info_plist, encoding="utf-8")

        # Localized macOS Finder / Dock display names
        for loc, loc_name in [
            ("zh-Hans", "影格"),
            ("zh-Hant", "影格"),
            ("en", "Shadow Cube"),
            ("ja", "シャドウキューブ"),
        ]:
            lproj = res_dir / f"{loc}.lproj"
            lproj.mkdir(parents=True, exist_ok=True)
            (lproj / "InfoPlist.strings").write_text(
                f'CFBundleDisplayName = "{loc_name}";\nCFBundleName = "{loc_name}";\n',
                encoding="utf-8",
            )

        # 6. Ad-hoc sign the self-contained bundle
        subprocess.check_call(["/usr/bin/codesign", "--force", "--deep", "--sign", "-", str(app_dir)])

        # 7. Clean-room verification: import studio + PIL + numpy with PYTHONNOUSERSITE=1!
        env = dict(os.environ)
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONPATH"] = str(res_dir / "pydeps")
        env["HTS_WORKSPACE"] = str(Path(td) / "clean_ws")
        chk = subprocess.run(
            [
                "/usr/bin/python3",
                "-c",
                "import PIL, numpy, studio.config as c; t=c.resolve_tools(); "
                "req=c.required_tool_keys(t); miss=[k for k in req if not t.get(k)]; "
                "assert not miss, f'Missing tools: {miss}'; "
                "print('CLEANROOM_OK:', PIL.__file__, 'tools:', req)",
            ],
            cwd=str(res_app),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        print(chk.stdout.strip())

        # 8. Zip preserving macOS permissions & symlinks via ditto
        subprocess.check_call(
            ["/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(stage), str(out_zip)]
        )

    print(f"Built macOS portable ZIP: {out_zip} ({out_zip.stat().st_size / 1024 / 1024:.2f} MB)")
    return out_zip


def build_windows_portable_zip() -> Path:
    DIST.mkdir(parents=True, exist_ok=True)
    out_zip = DIST / f"Shadow-Cube-v{VERSION}-win64-portable.zip"
    if out_zip.exists():
        out_zip.unlink()

    prefix = f"Shadow-Cube-v{VERSION}-win64"
    files_to_pack = [
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "README.md",
        "requirements.txt",
        "Launch Shadow Cube.bat",
        "Launch Shadow Cube.vbs",
        "scripts/launch_windows.py",
        "scripts/setup_windows.ps1",
        "assets/AT9CODEC_LICENSE.txt",
    ]
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{prefix}/使用说明-Windows.txt", WIN_GUIDE.encode("utf-8"))
        for rel in files_to_pack:
            p = ROOT / rel
            if p.is_file():
                zf.write(p, f"{prefix}/{rel}")
        for folder in ("studio", "web"):
            for fp in sorted((ROOT / folder).rglob("*")):
                if fp.is_file() and "__pycache__" not in fp.parts and not fp.name.endswith(".pyc"):
                    zf.write(fp, f"{prefix}/{fp.relative_to(ROOT).as_posix()}")

    print(f"Built Windows portable ZIP: {out_zip} ({out_zip.stat().st_size / 1024:.1f} KB)")
    return out_zip


def _is_excluded_standalone_path(rel_parts: tuple[str, ...], name: str) -> bool:
    low_parts = {p.lower() for p in rel_parts}
    low_name = name.lower()
    if low_parts & {"__pycache__", ".git", "workspace", "dist", ".venv", "venv", "tests", "testing"}:
        return True
    if low_name.endswith((".pyc", ".pyo", ".log", ".pdb")) or low_name in (".ds_store", "thumbs.db", "consoles.json", "prefs.json"):
        return True
    return False


def build_windows_standalone_zip(
    python_dir: Path | None = None,
    bin_dir: Path | None = None,
    include_tests: bool = False,
) -> Path:
    """Builds a fully self-contained, zero-config Windows x64 standalone ZIP."""
    DIST.mkdir(parents=True, exist_ok=True)
    py_src = (python_dir or (ROOT / "python")).resolve()
    bin_src = (bin_dir or (ROOT / "bin")).resolve()

    required_bins = [
        "ffmpeg.exe",
        "ffprobe.exe",
        "yt-dlp.exe",
        "at9.exe",
        "at9codec.dll",
        "kame-tools.exe",
        "brstm_converter.exe",
    ]
    missing_bins = [b for b in required_bins if not (bin_src / b).is_file()]
    if missing_bins:
        raise FileNotFoundError(f"Missing required Windows binaries in {bin_src}: {missing_bins}")
    if not (py_src / "python.exe").is_file() or not (py_src / "pythonw.exe").is_file():
        raise FileNotFoundError(f"Embedded Python not found in {py_src}")

    out_zip = DIST / f"Shadow-Cube-v{VERSION}-win64-standalone.zip"
    if out_zip.exists():
        out_zip.unlink()

    prefix = f"Shadow-Cube-v{VERSION}-win64-standalone"
    files_to_pack = [
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "README.md",
        "requirements.txt",
        "Launch Shadow Cube.bat",
        "Launch Shadow Cube.vbs",
        "scripts/launch_windows.py",
        "scripts/setup_windows.ps1",
        "assets/AT9CODEC_LICENSE.txt",
    ]

    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr(f"{prefix}/使用说明-Windows.txt", WIN_STANDALONE_GUIDE.encode("utf-8"))

        for rel in files_to_pack:
            p = ROOT / rel
            if p.is_file():
                zf.write(p, f"{prefix}/{rel}")

        code_folders = ["studio", "web"] + (["tests"] if include_tests else [])
        for folder in code_folders:
            base = ROOT / folder
            if not base.is_dir():
                continue
            for fp in sorted(base.rglob("*")):
                if not fp.is_file():
                    continue
                rel_p = fp.relative_to(ROOT)
                if folder != "tests" and _is_excluded_standalone_path(rel_p.parts, fp.name):
                    continue
                if folder == "tests" and ("__pycache__" in rel_p.parts or fp.name.endswith((".pyc", ".pyo"))):
                    continue
                zf.write(fp, f"{prefix}/{rel_p.as_posix()}")

        # Bundle verified Windows x64 bin/ tools and third-party licenses
        for fp in sorted(bin_src.rglob("*")):
            if not fp.is_file():
                continue
            rel_p = fp.relative_to(bin_src)
            if _is_excluded_standalone_path(rel_p.parts, fp.name):
                continue
            zf.write(fp, f"{prefix}/bin/{rel_p.as_posix()}")

        # Bundle embedded Python 3.12 + pillow + numpy (stripping caches & test suites)
        for fp in sorted(py_src.rglob("*")):
            if not fp.is_file():
                continue
            rel_p = fp.relative_to(py_src)
            if _is_excluded_standalone_path(rel_p.parts, fp.name):
                continue
            # Strip unused numpy C headers/static libs to save space
            if any(part.lower() in ("include", "f2py", "doc") for part in rel_p.parts):
                continue
            if fp.suffix.lower() in (".a", ".lib", ".h", ".hpp"):
                continue
            zf.write(fp, f"{prefix}/python/{rel_p.as_posix()}")

    print(f"Built Windows standalone ZIP: {out_zip} ({out_zip.stat().st_size / 1024 / 1024:.2f} MB)")
    return out_zip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Shadow Cube release packages")
    parser.add_argument("--macos", action="store_true", help="Build macOS arm64 portable ZIP")
    parser.add_argument("--win-portable", action="store_true", help="Build light Windows portable ZIP")
    parser.add_argument("--win-standalone", action="store_true", help="Build zero-config Windows x64 standalone ZIP")
    parser.add_argument("--python-dir", type=Path, default=None, help="Path to staged embedded Python directory")
    parser.add_argument("--bin-dir", type=Path, default=None, help="Path to staged Windows bin directory")
    parser.add_argument("--include-tests", action="store_true", help="Include tests/ in standalone ZIP")
    args = parser.parse_args(argv)

    if not (args.macos or args.win_portable or args.win_standalone):
        if sys.platform == "darwin":
            build_macos_portable_zip()
        build_windows_portable_zip()
        return 0

    if args.macos:
        build_macos_portable_zip()
    if args.win_portable:
        build_windows_portable_zip()
    if args.win_standalone:
        build_windows_standalone_zip(
            python_dir=args.python_dir,
            bin_dir=args.bin_dir,
            include_tests=args.include_tests,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
