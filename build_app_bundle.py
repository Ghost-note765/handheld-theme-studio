"""Builds a real native compiled macOS Swift WKWebView .app bundle
(Handheld Theme Studio.app), ad-hoc signed with codesign, so it behaves identically
to native macOS apps: dedicated window, clean server lifecycle on Cmd+Q, zero stale
browser cache, and zero LaunchServices background process reaping.
"""
from __future__ import annotations

import shutil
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

    mask = Image.new("L", (size, size), 0)
    mdr = ImageDraw.Draw(mask)
    mdr.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=255)
    im.putalpha(mask)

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

    bw = max(2, size // 48)
    odr.rounded_rectangle(
        [int(size * 0.22), int(size * 0.24), int(size * 0.78), int(size * 0.51)],
        radius=max(3, size // 28),
        fill=(14, 24, 42, 235),
        outline=(220, 244, 255, 240),
        width=bw,
    )
    odr.rounded_rectangle(
        [int(size * 0.28), int(size * 0.34), int(size * 0.72), int(size * 0.41)],
        radius=max(2, size // 48),
        fill=(62, 244, 222, 240),
    )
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


def swift_app_source(studio_dir: str) -> str:
    escaped = studio_dir.replace("\\", "\\\\").replace('"', '\\"')
    return f'''import Cocoa
import WebKit

final class StudioAppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {{
    var window: NSWindow!
    var webView: WKWebView!
    var serverProc: Process?
    let studioDir = "{escaped}"
    let port = ProcessInfo.processInfo.environment["HTS_PORT"] ?? "18420"
    var serverURL: URL {{ URL(string: "http://127.0.0.1:\\(port)")! }}
    var statusURL: URL {{ URL(string: "http://127.0.0.1:\\(port)/api/status")! }}

    func applicationDidFinishLaunching(_ notification: Notification) {{
        setupMenu()
        setupWindow()
        ensureServerAndLoad()
    }}

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {{
        return true
    }}

    func applicationWillTerminate(_ notification: Notification) {{
        if let proc = serverProc, proc.isRunning {{
            proc.terminate()
        }}
    }}

    private func setupMenu() {{
        let mainMenu = NSMenu()
        let appMenuItem = NSMenuItem()
        mainMenu.addItem(appMenuItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Reload Window", action: #selector(reloadPage), keyEquivalent: "r")
        appMenu.addItem(withTitle: "Open in Browser", action: #selector(openInBrowser), keyEquivalent: "b")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Quit Handheld Theme Studio", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appMenuItem.submenu = appMenu

        let editMenuItem = NSMenuItem()
        mainMenu.addItem(editMenuItem)
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu

        NSApp.mainMenu = mainMenu
    }}

    private func setupWindow() {{
        let frame = NSRect(x: 0, y: 0, width: 1400, height: 880)
        window = NSWindow(
            contentRect: frame,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "Handheld Theme Studio"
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
        font-family:'Lucida Grande',-apple-system,sans-serif;background:linear-gradient(180deg,#3c77b8,#244f88);color:#fff;">
        <div style="text-align:center;"><h3>Handheld Theme Studio</h3><p style="opacity:0.9;">正在启动本地工作站服务 (127.0.0.1)…</p></div>
        </body></html>
        """, baseURL: nil)
    }}

    private func ensureServerAndLoad() {{
        checkServerReady {{ [weak self] ready in
            guard let self = self else {{ return }}
            if ready {{
                DispatchQueue.main.async {{ self.loadStudio() }}
            }} else {{
                self.startPythonServer()
                self.pollUntilReady(attemptsLeft: 45)
            }}
        }}
    }}

    private func startPythonServer() {{
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        proc.arguments = ["-m", "studio", "serve", "--port", port]
        proc.currentDirectoryURL = URL(fileURLWithPath: studioDir)
        let logDir = URL(fileURLWithPath: studioDir).appendingPathComponent("workspace")
        try? FileManager.default.createDirectory(at: logDir, withIntermediateDirectories: true)
        let logFile = logDir.appendingPathComponent("server.log")
        if !FileManager.default.fileExists(atPath: logFile.path) {{
            FileManager.default.createFile(atPath: logFile.path, contents: nil)
        }}
        if let fh = try? FileHandle(forWritingTo: logFile) {{
            fh.seekToEndOfFile()
            proc.standardOutput = fh
            proc.standardError = fh
        }}
        do {{
            try proc.run()
            self.serverProc = proc
        }} catch {{
            DispatchQueue.main.async {{
                self.webView.loadHTMLString("<h3>Failed to start local Python server: \\(error)</h3>", baseURL: nil)
            }}
        }}
    }}

    private func checkServerReady(completion: @escaping (Bool) -> Void) {{
        var req = URLRequest(url: statusURL)
        req.timeoutInterval = 1.0
        req.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        URLSession.shared.dataTask(with: req) {{ _, resp, _ in
            if let http = resp as? HTTPURLResponse, http.statusCode == 200 {{
                completion(true)
            }} else {{
                completion(false)
            }}
        }}.resume()
    }}

    private func pollUntilReady(attemptsLeft: Int) {{
        if attemptsLeft <= 0 {{
            DispatchQueue.main.async {{
                self.webView.loadHTMLString("<h3>本地服务启动超时，请查看 workspace/server.log</h3>", baseURL: nil)
            }}
            return
        }}
        checkServerReady {{ [weak self] ready in
            guard let self = self else {{ return }}
            if ready {{
                DispatchQueue.main.async {{ self.loadStudio() }}
            }} else {{
                DispatchQueue.global().asyncAfter(deadline: .now() + 0.2) {{
                    self.pollUntilReady(attemptsLeft: attemptsLeft - 1)
                }}
            }}
        }}
    }}

    private func loadStudio() {{
        var req = URLRequest(url: serverURL)
        req.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        webView.load(req)
    }}

    @objc func reloadPage() {{
        loadStudio()
    }}

    @objc func openInBrowser() {{
        NSWorkspace.shared.open(serverURL)
    }}

    // Open external target="_blank" links (e.g. GitHub credits) in default system browser
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {{
        if let url = navigationAction.request.url {{
            NSWorkspace.shared.open(url)
        }}
        return nil
    }}
}}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = StudioAppDelegate()
app.delegate = delegate
app.run()
'''


def build_app_bundle() -> Path:
    if APP_DIR.exists():
        shutil.rmtree(APP_DIR)
    macos_dir = APP_DIR / "Contents" / "MacOS"
    res_dir = APP_DIR / "Contents" / "Resources"
    macos_dir.mkdir(parents=True, exist_ok=True)
    res_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="hts_bundle_") as td:
        td_path = Path(td)
        # 1. Generate .icns via macOS iconutil
        iconset = td_path / "AppIcon.iconset"
        iconset.mkdir()
        for sz in (16, 32, 128, 256, 512):
            render_aqua_icon(sz).save(iconset / f"icon_{sz}x{sz}.png")
            render_aqua_icon(sz * 2).save(iconset / f"icon_{sz}x{sz}@2x.png")
        subprocess.check_call(
            ["/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(res_dir / "AppIcon.icns")]
        )

        # 2. Compile real native macOS WKWebView executable via swiftc
        swift_file = td_path / "main.swift"
        swift_file.write_text(swift_app_source(str(ROOT)), encoding="utf-8")
        bin_out = macos_dir / "HandheldThemeStudio"
        subprocess.check_call(
            [
                "/usr/bin/swiftc",
                "-O",
                "-framework",
                "Cocoa",
                "-framework",
                "WebKit",
                str(swift_file),
                "-o",
                str(bin_out),
            ]
        )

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
  <string>1.0.3</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0.3</string>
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
    (APP_DIR / "Contents" / "Info.plist").write_text(info_plist, encoding="utf-8")

    # 3. Ad-hoc sign so macOS LaunchServices & Finder treat it identically to SaveVault.app
    subprocess.check_call(["/usr/bin/codesign", "--force", "--deep", "--sign", "-", str(APP_DIR)])
    print(f"Built signed native macOS WKWebView app: {APP_DIR}")
    return APP_DIR


if __name__ == "__main__":
    build_app_bundle()
