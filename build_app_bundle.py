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

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
APP_DIR = ROOT / "Shadow Cube.app"


def _make_diag_grad(size: int, stops: list[tuple[float, tuple[int, int, int]]]) -> Image.Image:
    coords = np.linspace(0.0, 1.0, size, dtype=np.float32)
    yy, xx = np.meshgrid(coords, coords, indexing="ij")
    tgrid = xx * 0.52 + yy * 0.48
    rgb = np.zeros((size, size, 3), dtype=np.float32)
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        mask = (tgrid >= t0) & (tgrid <= t1)
        f = np.clip((tgrid[mask] - t0) / max(1e-5, t1 - t0), 0.0, 1.0)[:, None]
        rgb[mask] = np.array(c0, dtype=np.float32) * (1.0 - f) + np.array(c1, dtype=np.float32) * f
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    arr[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    arr[:, :, 3] = 255
    return Image.fromarray(arr)


def render_a3_master_1024() -> Image.Image:
    """#A3 Sakura Pink x Mint Pop — 3DS + PS Vita Dual-Handheld Official App Icon (1024x1024)."""
    sz = 1024
    p = int(sz * 0.07)
    r = int(sz * 0.225)
    mask = Image.new("L", (sz, sz), 0)
    ImageDraw.Draw(mask).rounded_rectangle([p, p, sz - p, sz - p], radius=r, fill=255)

    bg = _make_diag_grad(sz, [(0.0, (255, 208, 232)), (0.52, (218, 236, 255)), (1.0, (164, 244, 232))])
    canvas = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    sh = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([p, p + 18, sz - p, sz - p + 18], radius=r, fill=(10, 18, 34, 95))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=24))
    canvas = Image.alpha_composite(canvas, sh)

    bg.putalpha(mask)
    canvas = Image.alpha_composite(canvas, bg)

    # Top gloss + rim
    gloss = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    gdr = ImageDraw.Draw(gloss)
    gdr.ellipse([int(sz * 0.14), int(sz * 0.085), int(sz * 0.86), int(sz * 0.43)], fill=(255, 255, 255, 76))
    gdr.rounded_rectangle([p, p, sz - p, sz - p], radius=r, outline=(214, 138, 186, 230), width=9)
    gm = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    gm.paste(gloss, (0, 0), mask)
    canvas = Image.alpha_composite(canvas, gm)

    # Soft shadow under handhelds
    dsh = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    ddr = ImageDraw.Draw(dsh)
    ddr.rounded_rectangle([144, 224, 694, 518], radius=146, fill=(8, 16, 32, 90))
    ddr.rounded_rectangle([416, 412, 870, 848], radius=46, fill=(8, 16, 32, 110))
    dsh = dsh.filter(ImageFilter.GaussianBlur(radius=20))
    canvas = Image.alpha_composite(canvas, dsh)

    ov = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)

    # Back-Left: PS Vita
    dr.rounded_rectangle([144, 212, 694, 506], radius=146, fill=(62, 74, 118, 248), outline=(255, 232, 244, 255), width=11)
    dr.rounded_rectangle([240, 250, 598, 468], radius=18, fill=(28, 32, 58, 255), outline=(184, 202, 242, 230), width=5)
    dr.polygon([(366, 304), (366, 414), (464, 359)], fill=(114, 248, 226, 255))
    for i, bh in enumerate([32, 62, 42]):
        dr.rounded_rectangle([490 + i * 24, 359 - bh // 2, 504 + i * 24, 359 + bh // 2], radius=7, fill=(184, 202, 242, 230))
    dr.ellipse([174, 336, 218, 380], fill=(184, 202, 242, 230), outline=(255, 232, 244, 255), width=4)
    dr.ellipse([620, 336, 664, 380], fill=(184, 202, 242, 230), outline=(255, 232, 244, 255), width=4)
    dr.ellipse([186, 286, 206, 306], fill=(114, 248, 226, 255))
    dr.ellipse([632, 286, 652, 306], fill=(114, 248, 226, 255))

    # Front-Right: Nintendo 3DS
    dr.rounded_rectangle([416, 400, 870, 838], radius=46, fill=(255, 246, 252, 255), outline=(238, 116, 178, 250), width=11)
    dr.ellipse([632, 416, 654, 438], fill=(238, 116, 178, 250))
    dr.ellipse([824, 420, 840, 436], fill=(56, 224, 128, 255))
    dr.rounded_rectangle([456, 446, 830, 608], radius=16, fill=(32, 26, 52, 255), outline=(238, 116, 178, 250), width=6)
    dr.rounded_rectangle([488, 488, 798, 566], radius=16, fill=(104, 244, 224, 245))
    dr.rounded_rectangle([438, 624, 848, 646], radius=11, fill=(246, 198, 224, 255))
    dr.rounded_rectangle([504, 666, 782, 804], radius=14, fill=(32, 26, 52, 255), outline=(238, 116, 178, 250), width=6)
    for c in range(4):
        bx = 532 + c * 58
        col = (255, 128, 194, 245) if c in (1, 2) else (104, 244, 224, 245)
        dr.rounded_rectangle([bx, 702, bx + 42, 744], radius=9, fill=col)
    dr.rounded_rectangle([540, 764, 746, 782], radius=9, fill=(255, 128, 194, 245))
    # Colored ABXY + Circle Pad
    dr.ellipse([812, 688, 830, 706], fill=(42, 134, 238, 255))
    dr.ellipse([812, 728, 830, 746], fill=(246, 202, 42, 255))
    dr.ellipse([792, 708, 810, 726], fill=(56, 198, 92, 255))
    dr.ellipse([832, 708, 850, 726], fill=(238, 66, 72, 255))
    dr.ellipse([440, 696, 486, 742], fill=(246, 198, 224, 255), outline=(238, 116, 178, 250), width=4)

    return Image.alpha_composite(canvas, ov)


_MASTER_ICON: Image.Image | None = None


def render_aqua_icon(size: int) -> Image.Image:
    global _MASTER_ICON
    if _MASTER_ICON is None:
        _MASTER_ICON = render_a3_master_1024()
    return _MASTER_ICON.resize((size, size), Image.Resampling.LANCZOS)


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
    var serverURL: URL {{ URL(string: "http://127.0.0.1:\\(port)/?native=1")! }}
    var browserURL: URL {{ URL(string: "http://127.0.0.1:\\(port)")! }}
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
    }}

    private func setupWindow() {{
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
        font-family:'Lucida Grande',-apple-system,sans-serif;background:linear-gradient(180deg,#3c77b8,#244f88);color:#fff;">
        <div style="text-align:center;"><h3>影格 · Shadow Cube</h3><p style="opacity:0.9;">正在启动本地工作站服务 (127.0.0.1)…</p></div>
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

    @objc func triggerUndo() {{
        webView?.evaluateJavaScript("window.__htsShortcut && window.__htsShortcut('undo')", completionHandler: nil)
    }}

    @objc func triggerRedo() {{
        webView?.evaluateJavaScript("window.__htsShortcut && window.__htsShortcut('redo')", completionHandler: nil)
    }}

    @objc func triggerSave() {{
        webView?.evaluateJavaScript("window.__htsShortcut && window.__htsShortcut('save')", completionHandler: nil)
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
        # Also export crisp 128x128 web favicon/about icon (#A3)
        render_aqua_icon(128).save(ROOT / "web" / "favicon.png", "PNG")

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
  <string>Shadow Cube</string>
  <key>CFBundleDisplayName</key>
  <string>Shadow Cube</string>
  <key>CFBundleIdentifier</key>
  <string>io.github.ghost-note765.handheld-theme-studio</string>
  <key>CFBundleVersion</key>
  <string>1.2.1</string>
  <key>CFBundleShortVersionString</key>
  <string>1.2.1</string>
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
    (APP_DIR / "Contents" / "Info.plist").write_text(info_plist, encoding="utf-8")

    # Localized macOS Finder / Dock app names: zh -> 影格, en -> Shadow Cube, ja -> シャドウキューブ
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

    # 3. Ad-hoc sign so macOS LaunchServices & Finder treat it identically to SaveVault.app
    subprocess.check_call(["/usr/bin/codesign", "--force", "--deep", "--sign", "-", str(APP_DIR)])
    print(f"Built signed native macOS WKWebView app: {APP_DIR}")
    return APP_DIR


if __name__ == "__main__":
    build_app_bundle()
