import Cocoa
import WebKit

let APP_TITLE = "客户洞察分析系统"
let APP_BUNDLE_ID = "com.lingxing.customer-insight"
let APP_VERSION = "0.29.7"
let APP_PORT = 8766
let FDA_SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"

extension Notification.Name {
    static let ciOpenPermission = Notification.Name("ci.open.permission")
}

struct ProbeResult {
    enum Kind {
        case ok
        case noFullDiskAccess
        case wecomNotRunning
        case debugAuth
        case failure
    }
    let kind: Kind
    let message: String
}

@main
final class AppDelegate: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var webView: WKWebView!
    var serverProcess: Process?
    var logHandle: FileHandle?
    var dataDir: URL!
    var supportDir: URL!
    var resourcesDir: URL!

    var backendScriptURL: URL { resourcesDir.appendingPathComponent("backend/app/server.py") }
    var wecomURL: URL { resourcesDir.appendingPathComponent("bin/wecom-local") }

    var activeDownloads: [WKDownload] = []
    var isQuitting = false
    var backendReused = false
    var pollAttempts = 0
    var initialPermissionChecked = false
    var permissionController: PermissionWindowController?

    static let shared = AppDelegate()

    static func main() {
        let app = NSApplication.shared
        app.delegate = AppDelegate.shared
        app.setActivationPolicy(.regular)
        app.run()
    }

    // MARK: - Lifecycle

    func applicationDidFinishLaunching(_ notification: Notification) {
        let others = NSRunningApplication.runningApplications(withBundleIdentifier: APP_BUNDLE_ID)
            .filter { $0.processIdentifier != ProcessInfo.processInfo.processIdentifier && !$0.isTerminated }
        if let other = others.first {
            other.activate(options: [.activateAllWindows])
            NSApp.terminate(nil)
            return
        }

        buildMainMenu()
        guard preparePathsAndData() else { return }
        buildWindow()
        showLoadingPage()

        NSApp.activate(ignoringOtherApps: true)

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let useExisting = self?.existingServerAvailable() ?? false
            DispatchQueue.main.async {
                guard let self = self else { return }
                if useExisting {
                    self.backendReused = true
                    self.appendLog("复用已在运行的本应用本地服务（端口 \(APP_PORT)）")
                    self.loadApp()
                } else {
                    self.spawnBackend()
                }
            }
        }

        DispatchQueue.main.asyncAfter(deadline: .now() + 1.4) { [weak self] in
            self?.checkPermissionOnLaunch()
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        appendLog("所有窗口已关闭，退出应用")
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        appendLog("应用即将退出")
        if let p = serverProcess, p.isRunning {
            p.terminate()
            let deadline = Date().addingTimeInterval(0.6)
            while p.isRunning && Date() < deadline {
                usleep(50_000)
            }
            if p.isRunning {
                kill(p.processIdentifier, SIGKILL)
            }
        } else if backendReused {
            postShutdownSync()
        }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag { window?.makeKeyAndOrderFront(nil) }
        return true
    }

    // MARK: - Paths & logs

    func preparePathsAndData() -> Bool {
        let fm = FileManager.default
        guard let res = Bundle.main.resourceURL else {
            showFatal("应用资源目录缺失，请重新安装应用。")
            return false
        }
        resourcesDir = res
        let py = res.appendingPathComponent("python/bin/python3")
        let srv = res.appendingPathComponent("backend/app/server.py")
        guard fm.isExecutableFile(atPath: py.path) && fm.fileExists(atPath: srv.path) else {
            showFatal("应用包不完整：缺少内置运行环境或服务程序。\n预期路径：\(py.path)\n请重新构建/安装「\(APP_TITLE).app」。")
            return false
        }
        guard let appSupport = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask).first else {
            showFatal("无法定位用户的应用支持目录。")
            return false
        }
        supportDir = appSupport.appendingPathComponent("LingxingCustomerInsight", isDirectory: true)
        dataDir = supportDir.appendingPathComponent("data", isDirectory: true)
        do {
            try fm.createDirectory(at: dataDir, withIntermediateDirectories: true)
        } catch {
            showFatal("无法创建数据目录：\(dataDir.path)\n\(error.localizedDescription)")
            return false
        }
        let logURL = dataDir.appendingPathComponent("launcher.log")
        if let attrs = try? fm.attributesOfItem(atPath: logURL.path),
           let size = attrs[.size] as? NSNumber, size.intValue > 2_000_000 {
            let old = dataDir.appendingPathComponent("launcher.log.1")
            try? fm.removeItem(at: old)
            try? fm.moveItem(at: logURL, to: old)
        }
        if !fm.fileExists(atPath: logURL.path) {
            fm.createFile(atPath: logURL.path, contents: nil)
        }
        logHandle = try? FileHandle(forWritingTo: logURL)
        logHandle?.seekToEndOfFile()
        return true
    }

    func appendLog(_ text: String) {
        let df = DateFormatter()
        df.dateFormat = "yyyy-MM-dd HH:mm:ss"
        let line = "[\(df.string(from: Date()))] \(text)\n"
        if let data = line.data(using: .utf8) {
            logHandle?.write(data)
        }
    }

    func tailLog(_ maxLines: Int = 6) -> String {
        let logURL = dataDir.appendingPathComponent("launcher.log")
        guard let fh = try? FileHandle(forReadingFrom: logURL) else { return "" }
        defer { try? fh.close() }
        let size = (try? fh.seekToEnd()) ?? 0
        let start = size > 6000 ? size - 6000 : 0
        try? fh.seek(toOffset: start)
        let data = (try? fh.readToEnd()) ?? Data()
        let s = String(data: data, encoding: .utf8) ?? ""
        return s.split(separator: "\n").suffix(maxLines).joined(separator: "\n")
    }

    func showFatal(_ message: String) {
        let alert = NSAlert()
        alert.alertStyle = .critical
        alert.messageText = "\(APP_TITLE) 无法启动"
        alert.informativeText = message
        alert.addButton(withTitle: "好")
        alert.runModal()
        NSApp.terminate(nil)
    }

    // MARK: - Menu & window

    func buildMainMenu() {
        let main = NSMenu()

        let appItem = NSMenuItem()
        main.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "关于 \(APP_TITLE)", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        let permItem = NSMenuItem(title: "权限与数据源…", action: #selector(openPermissionWindow), keyEquivalent: "p")
        permItem.target = self
        appMenu.addItem(permItem)
        let dataItem = NSMenuItem(title: "打开数据目录", action: #selector(openDataDirectory), keyEquivalent: "")
        dataItem.target = self
        appMenu.addItem(dataItem)
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "隐藏 \(APP_TITLE)", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        let hideOthers = NSMenuItem(title: "隐藏其他", action: #selector(NSApplication.hideOtherApplications(_:)), keyEquivalent: "h")
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(hideOthers)
        appMenu.addItem(withTitle: "全部显示", action: #selector(NSApplication.unhideAllApplications(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "退出 \(APP_TITLE)", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        let editItem = NSMenuItem()
        main.addItem(editItem)
        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "复制", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu

        let viewItem = NSMenuItem()
        main.addItem(viewItem)
        let viewMenu = NSMenu(title: "显示")
        let reloadItem = NSMenuItem(title: "重新载入页面", action: #selector(reloadPage), keyEquivalent: "r")
        reloadItem.target = self
        viewMenu.addItem(reloadItem)
        viewItem.submenu = viewMenu

        let helpItem = NSMenuItem()
        main.addItem(helpItem)
        let helpMenu = NSMenu(title: "帮助")
        let helpPerm = NSMenuItem(title: "权限与数据源…", action: #selector(openPermissionWindow), keyEquivalent: "")
        helpPerm.target = self
        helpMenu.addItem(helpPerm)
        helpItem.submenu = helpMenu

        NSApp.mainMenu = main
    }

    func buildWindow() {
        let rect = NSRect(x: 0, y: 0, width: 1440, height: 920)
        let style: NSWindow.StyleMask = [.titled, .closable, .miniaturizable, .resizable]
        window = NSWindow(contentRect: rect, styleMask: style, backing: .buffered, defer: false)
        window.title = APP_TITLE
        window.minSize = NSSize(width: 1100, height: 700)
        window.setFrameAutosaveName("LingxingCustomerInsightMainWindow")
        window.isReleasedWhenClosed = false
        window.tabbingMode = .disallowed
        window.center()

        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .default()
        cfg.userContentController.add(self, name: "openExternal")
        cfg.userContentController.add(self, name: "quitApp")
        cfg.userContentController.add(self, name: "permissionHelp")

        webView = WKWebView(frame: window.contentView!.bounds, configuration: cfg)
        webView.autoresizingMask = [.width, .height]
        webView.uiDelegate = self
        webView.navigationDelegate = self
        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
    }

    @objc func reloadPage() {
        if webView.url == nil { showLoadingPage() } else { webView.reload() }
    }

    @objc func openDataDirectory() {
        NSWorkspace.shared.open(dataDir)
    }

    @objc func openPermissionWindow() {
        showPermissionWindow(autoCheck: true)
    }

    // MARK: - Pages

    func showLoadingPage() {
        let html = """
        <!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>
        html,body{height:100%;margin:0;background:#f3f5fa;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif;color:#334155}
        .box{height:100%;display:flex;align-items:center;justify-content:center}
        .inner{text-align:center}
        .spin{width:34px;height:34px;border-radius:50%;border:3px solid #dbe3ef;border-top-color:#2563eb;margin:0 auto 18px;animation:r .9s linear infinite}
        @keyframes r{to{transform:rotate(360deg)}}
        .t{font-size:18px;font-weight:700;margin-bottom:8px}.s{font-size:13px;color:#64748b}
        </style></head><body><div class="box"><div class="inner"><div class="spin"></div><div class="t">正在启动 \(APP_TITLE)</div><div class="s">正在加载内置服务与本地数据…</div></div></div></body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    func showErrorPage(_ message: String) {
        let safe = message
            .replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\n", with: "<br>")
        let logPath = dataDir.appendingPathComponent("launcher.log").path
        let html = """
        <!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>
        html,body{height:100%;margin:0;background:#f3f5fa;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif;color:#334155}
        .box{height:100%;display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box}
        .card{max-width:680px;background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:28px 30px;box-shadow:0 12px 40px rgba(15,23,42,.08)}
        h1{font-size:19px;margin:0 0 10px}.m{font-size:13px;line-height:1.7;color:#475569;word-break:break-word}
        .p{margin-top:14px;font-size:12px;color:#94a3b8;word-break:break-all}
        button{margin-top:18px;padding:8px 16px;border-radius:8px;border:1px solid #cbd5e1;background:#fff;cursor:pointer;font-size:13px}
        </style></head><body><div class="box"><div class="card"><h1>本地服务启动失败</h1><div class="m">\(safe)</div><div class="m" style="margin-top:12px;white-space:pre-wrap">\(self.escapeHTML(self.tailLog(8)))</div><div class="p">日志文件：\(self.escapeHTML(logPath))</div><button onclick="window.webkit.messageHandlers.permissionHelp.postMessage('')">打开权限与数据源</button></div></div></body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    func escapeHTML(_ s: String) -> String {
        s.replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
    }

    // MARK: - Backend

    func existingServerAvailable() -> Bool {
        let sem = DispatchSemaphore(value: 0)
        var healthy = false
        let url = URL(string: "http://127.0.0.1:\(APP_PORT)/api/health")!
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 1.2)
        req.httpMethod = "GET"
        URLSession.shared.dataTask(with: req) { data, _, _ in
            if let data = data,
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               (obj["app"] as? String) == "customer-insight",
               (obj["version"] as? String) == APP_VERSION {
                healthy = true
            }
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 1.6)

        if healthy { return true }

        // 端口上有旧版本/残留服务：如果是本应用的旧版本，先让其优雅退出，避免绑定失败
        fetchHealthSync()?.forEach { key, value in
            if key == "pid", let pid = value as? Int, pid > 1 {
                kill(pid_t(pid), SIGTERM)
                usleep(900_000)
            }
        }
        return false
    }

    func fetchHealthSync() -> [String: Any]? {
        let sem = DispatchSemaphore(value: 0)
        var result: [String: Any]?
        let url = URL(string: "http://127.0.0.1:\(APP_PORT)/api/health")!
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 1.0)
        req.httpMethod = "GET"
        URLSession.shared.dataTask(with: req) { data, _, _ in
            if let data = data,
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               (obj["app"] as? String) == "customer-insight" {
                result = obj
            }
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 1.3)
        return result
    }

    func spawnBackend() {
        let p = Process()
        p.executableURL = resourcesDir.appendingPathComponent("python/bin/python3")
        p.arguments = [backendScriptURL.path, String(APP_PORT)]
        var env = ProcessInfo.processInfo.environment
        for k in ["PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "VIRTUAL_ENV"] {
            env.removeValue(forKey: k)
        }
        env["CI_DATA_DIR"] = dataDir.path
        env["WECOM_BIN"] = wecomURL.path
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONUTF8"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        p.environment = env
        p.currentDirectoryURL = dataDir
        p.standardInput = FileHandle.nullDevice
        if let lh = logHandle {
            p.standardOutput = lh
            p.standardError = lh
        }
        p.terminationHandler = { [weak self] proc in
            DispatchQueue.main.async { self?.backendTerminated(proc) }
        }
        do {
            try p.run()
            serverProcess = p
            appendLog("启动本地服务 pid=\(p.processIdentifier)：\(p.executableURL?.path ?? "") \(p.arguments?.joined(separator: " ") ?? "")")
            pollHealth(attemptsLeft: 120)
        } catch {
            appendLog("启动本地服务失败：\(error.localizedDescription)")
            showErrorPage("无法启动内置本地服务：\(error.localizedDescription)")
        }
    }

    func pollHealth(attemptsLeft: Int) {
        if attemptsLeft <= 0 {
            showErrorPage("本地服务启动超时（端口 \(APP_PORT) 未响应）。")
            return
        }
        if let p = serverProcess, !p.isRunning, p.terminationStatus != 0 {
            showErrorPage("本地服务异常退出（退出码 \(p.terminationStatus)）。")
            return
        }
        let url = URL(string: "http://127.0.0.1:\(APP_PORT)/api/health")!
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 1.0)
        req.httpMethod = "GET"
        URLSession.shared.dataTask(with: req) { [weak self] data, _, _ in
            var ok = false
            if let data = data,
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               (obj["app"] as? String) == "customer-insight" {
                ok = true
            }
            DispatchQueue.main.async {
                guard let self = self else { return }
                if ok {
                    self.loadApp()
                } else {
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) {
                        self.pollHealth(attemptsLeft: attemptsLeft - 1)
                    }
                }
            }
        }.resume()
    }

    func loadApp() {
        guard let url = URL(string: "http://127.0.0.1:\(APP_PORT)/#/dashboard") else { return }
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 15)
        req.httpMethod = "GET"
        webView.load(req)
    }

    func backendTerminated(_ proc: Process) {
        appendLog("本地服务退出，退出码 \(proc.terminationStatus)")
        if isQuitting {
            NSApp.terminate(nil)
            return
        }
        if proc.terminationStatus == 0 {
            isQuitting = true
            NSApp.terminate(nil)
            return
        }
        if webView.url?.absoluteString.contains("127.0.0.1:\(APP_PORT)") == true {
            showErrorPage("本地服务异常退出（退出码 \(proc.terminationStatus)）。\n请查看日志或重新打开应用。")
        }
    }

    func postShutdownSync() {
        let sem = DispatchSemaphore(value: 0)
        let url = URL(string: "http://127.0.0.1:\(APP_PORT)/api/shutdown")!
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 1.0)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = "{}".data(using: .utf8)
        URLSession.shared.dataTask(with: req) { _, _, _ in sem.signal() }.resume()
        _ = sem.wait(timeout: .now() + 1.2)
    }

    func quitFromUI() {
        isQuitting = true
        if let p = serverProcess, p.isRunning {
            p.terminate()
        } else if backendReused {
            postShutdownSync()
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
            NSApp.terminate(nil)
        }
    }

    // MARK: - JS bridge

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        switch message.name {
        case "openExternal":
            if let s = message.body as? String, let url = URL(string: s),
               let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https" {
                NSWorkspace.shared.open(url)
            }
        case "quitApp":
            quitFromUI()
        case "permissionHelp":
            showPermissionWindow(autoCheck: true)
        default:
            break
        }
    }

    // MARK: - WKUIDelegate

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url, let scheme = url.scheme?.lowercased(),
           scheme == "http" || scheme == "https" {
            NSWorkspace.shared.open(url)
        }
        return nil
    }

    // MARK: - WKUIDelegate · 文件选择面板
    // WKWebView 不会自动弹出系统文件选择框，必须实现该回调；
    // 否则网页里的 <input type="file">（如客户列表「选择表格文件」）点击后不会有任何反应。
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.title = "选择要导入的表格文件"
        panel.message = "支持 Excel（.xlsx / .xlsm / .xls）与 CSV / TSV 表格"
        panel.prompt = "选择"
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.resolvesAliases = true
        let finish: (NSApplication.ModalResponse) -> Void = { response in
            completionHandler(response == .OK ? panel.urls : nil)
        }
        if let w = window, w.isVisible {
            panel.beginSheetModal(for: w, completionHandler: finish)
        } else {
            finish(panel.runModal())
        }
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = APP_TITLE
        alert.informativeText = message
        alert.addButton(withTitle: "好")
        if let w = window {
            alert.beginSheetModal(for: w) { _ in completionHandler() }
        } else {
            alert.runModal()
            completionHandler()
        }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = APP_TITLE
        alert.informativeText = message
        alert.addButton(withTitle: "确定")
        alert.addButton(withTitle: "取消")
        if let w = window {
            alert.beginSheetModal(for: w) { resp in completionHandler(resp == .alertFirstButtonReturn) }
        } else {
            let resp = alert.runModal()
            completionHandler(resp == .alertFirstButtonReturn)
        }
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String,
                 defaultText: String?, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (String?) -> Void) {
        let alert = NSAlert()
        alert.messageText = prompt
        alert.addButton(withTitle: "确定")
        alert.addButton(withTitle: "取消")
        let input = NSTextField(frame: NSRect(x: 0, y: 0, width: 280, height: 24))
        input.stringValue = defaultText ?? ""
        alert.accessoryView = input
        if let w = window {
            alert.beginSheetModal(for: w) { resp in
                completionHandler(resp == .alertFirstButtonReturn ? input.stringValue : nil)
            }
        } else {
            let resp = alert.runModal()
            completionHandler(resp == .alertFirstButtonReturn ? input.stringValue : nil)
        }
    }

    // MARK: - Navigation & downloads

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let url = navigationAction.request.url, let scheme = url.scheme?.lowercased() {
            if scheme == "http" || scheme == "https" {
                let host = url.host?.lowercased() ?? ""
                if host != "127.0.0.1" && host != "localhost" {
                    NSWorkspace.shared.open(url)
                    decisionHandler(.cancel)
                    return
                }
            }
        }
        if navigationAction.shouldPerformDownload {
            decisionHandler(.download)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if let http = navigationResponse.response as? HTTPURLResponse,
           let cd = http.value(forHTTPHeaderField: "Content-Disposition")?.lowercased(),
           cd.contains("attachment") {
            decisionHandler(.download)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        appendLog("页面加载完成：\(webView.url?.absoluteString ?? "")")
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        appendLog("页面加载失败：\(error.localizedDescription)")
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        appendLog("页面连接失败：\(error.localizedDescription)")
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
        activeDownloads.append(download)
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
        activeDownloads.append(download)
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        var name = suggestedFilename.trimmingCharacters(in: .whitespacesAndNewlines)
        if name.isEmpty || name == "Unknown" { name = "download.csv" }
        let panel = NSSavePanel()
        panel.nameFieldStringValue = name
        panel.canCreateDirectories = true
        panel.isExtensionHidden = false
        if let w = window {
            panel.beginSheetModal(for: w) { resp in
                completionHandler(resp == .OK ? panel.url : nil)
            }
        } else {
            completionHandler(panel.runModal() == .OK ? panel.url : nil)
        }
    }

    func downloadDidFinish(_ download: WKDownload) {
        activeDownloads.removeAll { $0 === download }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        activeDownloads.removeAll { $0 === download }
        let alert = NSAlert()
        alert.messageText = "下载失败"
        alert.informativeText = error.localizedDescription
        alert.addButton(withTitle: "好")
        if let w = window { alert.beginSheetModal(for: w) { _ in } } else { alert.runModal() }
    }

    // MARK: - Permission check

    func containerTmpReadable() -> Bool? {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let tmp = "\(home)/Library/Containers/com.tencent.WeWorkMac/Data/tmp"
        if !FileManager.default.fileExists(atPath: tmp) { return nil }
        do {
            _ = try FileManager.default.contentsOfDirectory(atPath: tmp)
            return true
        } catch {
            return false
        }
    }

    func classifyProbeResult(ok: Bool, text: String) -> ProbeResult {
        if ok { return ProbeResult(kind: .ok, message: "数据源正常") }
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let low = t.lowercased()
        if t.contains("Operation not permitted") || t.contains("os error 1") || t.contains("完全磁盘访问权限") {
            return ProbeResult(kind: .noFullDiskAccess, message: "系统拒绝读取企业微信本地数据（Operation not permitted）")
        }
        if low.contains("not running") || t.contains("未检测到正在运行的企业微信") || t.contains("pgrep") {
            return ProbeResult(kind: .wecomNotRunning, message: "未检测到正在运行的企业微信桌面端，请先打开并登录企业微信")
        }
        if low.contains("lldb") || low.contains("sudo") || low.contains("debug") || t.contains("授权") {
            return ProbeResult(kind: .debugAuth, message: t.isEmpty ? "本地读取组件尚未完成授权" : String(t.prefix(400)))
        }
        return ProbeResult(kind: .failure, message: t.isEmpty ? "数据源检测失败" : String(t.prefix(400)))
    }

    // 统一通过内置后端执行 wecom-local（后端内部有全局锁），避免原生进程与后端并发调用
    // 触发 wecom-local「同一时刻只能跑一个会话」的 "failed to read WeCom runtime" 误报。
    func probeWecomAccess(completion: @escaping (ProbeResult) -> Void) {
        probeWecomAccess(attemptsLeft: 10, completion: completion)
    }

    private func probeWecomAccess(attemptsLeft: Int, completion: @escaping (ProbeResult) -> Void) {
        guard let url = URL(string: "http://127.0.0.1:\(APP_PORT)/api/settings/test-wecom") else {
            completion(ProbeResult(kind: .failure, message: "数据源检测地址无效"))
            return
        }
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalAndRemoteCacheData, timeoutInterval: 130)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = "{}".data(using: .utf8)
        URLSession.shared.dataTask(with: req) { [weak self] data, _, _ in
            if let data = data,
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let ok = obj["ok"] as? Bool {
                let text = (obj["text"] as? String) ?? ""
                let result = self?.classifyProbeResult(ok: ok, text: text)
                    ?? ProbeResult(kind: .failure, message: text.isEmpty ? "数据源检测失败" : text)
                DispatchQueue.main.async { completion(result) }
                return
            }
            // 后端可能还在启动中：短暂重试，避免把“本地服务未就绪”误判成权限问题
            if attemptsLeft > 0 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { [weak self] in
                    self?.probeWecomAccess(attemptsLeft: attemptsLeft - 1, completion: completion)
                }
            } else {
                let r = ProbeResult(kind: .failure, message: "本地服务尚未就绪，无法检测数据源，请稍后点「重新检测」")
                DispatchQueue.main.async { completion(r) }
            }
        }.resume()
    }

    func checkPermissionOnLaunch() {
        guard !initialPermissionChecked else { return }
        initialPermissionChecked = true
        let quick = containerTmpReadable()
        appendLog("启动权限预检：containerReadable=\(quick.map { String($0) } ?? "missing")，开始检测数据源")
        probeWecomAccess { [weak self] result in
            guard let self = self else { return }
            self.appendLog("权限检测结果：\(result.kind) \(result.message)")
            switch result.kind {
            case .noFullDiskAccess, .debugAuth, .wecomNotRunning:
                self.showPermissionWindow(autoCheck: false, preloaded: result)
            case .ok, .failure:
                break
            }
        }
    }

    func showPermissionWindow(autoCheck: Bool, preloaded: ProbeResult? = nil) {
        if permissionController == nil {
            permissionController = PermissionWindowController(delegate: self)
        }
        permissionController?.present()
        if let r = preloaded {
            permissionController?.update(result: r)
        } else if autoCheck {
            permissionController?.setChecking(true)
            probeWecomAccess { [weak self] result in
                self?.permissionController?.update(result: result)
                if result.kind == .ok { self?.webView.reload() }
            }
        }
    }

    func recheckPermission() {
        permissionController?.setChecking(true)
        probeWecomAccess { [weak self] result in
            guard let self = self else { return }
            self.permissionController?.update(result: result)
            if result.kind == .ok {
                self.appendLog("完全磁盘访问权限检测通过")
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { self.webView.reload() }
            }
        }
    }
}

// MARK: - Permission window

final class PermissionWindowController: NSObject {
    weak var delegate: AppDelegate?
    let window: NSWindow
    let statusLabel = NSTextField(wrappingLabelWithString: "")
    let spinner = NSProgressIndicator()
    let openButton = NSButton(title: "打开系统设置", target: nil, action: nil)
    let recheckButton = NSButton(title: "重新检测", target: nil, action: nil)
    let closeButton = NSButton(title: "稍后", target: nil, action: nil)
    var checking = false

    init(delegate: AppDelegate) {
        self.delegate = delegate
        let rect = NSRect(x: 0, y: 0, width: 580, height: 400)
        window = NSWindow(contentRect: rect, styleMask: [.titled, .closable], backing: .buffered, defer: false)
        super.init()
        window.title = "权限与数据源"
        window.isReleasedWhenClosed = false
        window.center()

        guard let cv = window.contentView else { return }
        cv.wantsLayer = true

        let icon = NSImageView(frame: NSRect(x: 28, y: 320, width: 56, height: 56))
        icon.image = NSApp.applicationIconImage
        icon.imageScaling = .scaleProportionallyUpOrDown
        cv.addSubview(icon)

        let title = NSTextField(labelWithString: "需要授予「完全磁盘访问权限」")
        title.font = NSFont.systemFont(ofSize: 18, weight: .semibold)
        title.frame = NSRect(x: 98, y: 346, width: 450, height: 26)
        cv.addSubview(title)

        let subtitle = NSTextField(labelWithString: "让权限归属于整个「\(APP_TITLE)」应用，而不是单独的脚本进程。")
        subtitle.font = NSFont.systemFont(ofSize: 12)
        subtitle.textColor = .secondaryLabelColor
        subtitle.frame = NSRect(x: 98, y: 322, width: 450, height: 18)
        cv.addSubview(subtitle)

        let body = NSTextField(wrappingLabelWithString:
            "为了读取本机企业微信的聊天记录，需要把「\(APP_TITLE)」本身加入系统权限：\n\n" +
            "1. 点击「打开系统设置」\n" +
            "2. 在「隐私与安全性 → 完全磁盘访问权限」中打开或添加「\(APP_TITLE)」（如有「+」号，选择「应用程序」里的本应用；首次可能需要输入 Mac 登录密码）\n" +
            "3. 回到本窗口点击「重新检测」；如果仍提示未授权，请完全退出并重新打开本应用\n\n" +
            "该权限仅用于读取企业微信本地数据；未授权时同步聊天记录会失败。")
        body.font = NSFont.systemFont(ofSize: 13)
        body.textColor = .labelColor
        body.frame = NSRect(x: 32, y: 146, width: 516, height: 162)
        cv.addSubview(body)

        statusLabel.font = NSFont.systemFont(ofSize: 13, weight: .medium)
        statusLabel.textColor = .secondaryLabelColor
        statusLabel.frame = NSRect(x: 56, y: 80, width: 492, height: 42)
        statusLabel.maximumNumberOfLines = 2
        statusLabel.lineBreakMode = .byWordWrapping
        cv.addSubview(statusLabel)

        spinner.style = .spinning
        spinner.controlSize = .small
        spinner.isDisplayedWhenStopped = false
        spinner.frame = NSRect(x: 32, y: 91, width: 18, height: 18)
        cv.addSubview(spinner)

        openButton.target = self
        openButton.action = #selector(openSettings)
        openButton.bezelStyle = .rounded
        openButton.frame = NSRect(x: 32, y: 18, width: 130, height: 32)
        cv.addSubview(openButton)

        recheckButton.target = self
        recheckButton.action = #selector(recheck)
        recheckButton.bezelStyle = .rounded
        recheckButton.frame = NSRect(x: 174, y: 18, width: 110, height: 32)
        cv.addSubview(recheckButton)

        closeButton.target = self
        closeButton.action = #selector(closeWindow)
        closeButton.bezelStyle = .rounded
        closeButton.frame = NSRect(x: 438, y: 18, width: 110, height: 32)
        cv.addSubview(closeButton)

        statusLabel.stringValue = "点击「重新检测」检查当前权限状态"
    }

    func present() {
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc func openSettings() {
        if let url = URL(string: FDA_SETTINGS_URL) {
            NSWorkspace.shared.open(url)
        }
        statusLabel.stringValue = "已打开系统设置。请开启「\(APP_TITLE)」的权限，然后回来点「重新检测」。"
        statusLabel.textColor = .systemOrange
    }

    @objc func recheck() {
        delegate?.recheckPermission()
    }

    @objc func closeWindow() {
        window.orderOut(nil)
    }

    func setChecking(_ on: Bool) {
        checking = on
        openButton.isEnabled = !on
        recheckButton.isEnabled = !on
        closeButton.isEnabled = true
        if on {
            spinner.startAnimation(nil)
            statusLabel.stringValue = "正在检测权限与企业微信数据源，请稍候…"
            statusLabel.textColor = .secondaryLabelColor
        } else {
            spinner.stopAnimation(nil)
        }
    }

    func update(result: ProbeResult) {
        checking = false
        openButton.isEnabled = true
        recheckButton.isEnabled = true
        spinner.stopAnimation(nil)
        switch result.kind {
        case .ok:
            statusLabel.stringValue = "✅ 已授权：应用可以正常读取企业微信本地数据"
            statusLabel.textColor = .systemGreen
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.9) { [weak self] in
                self?.window.orderOut(nil)
            }
        case .noFullDiskAccess:
            statusLabel.stringValue = "未授权：读取企业微信本地数据被系统拒绝（Operation not permitted）"
            statusLabel.textColor = .systemRed
        case .wecomNotRunning:
            statusLabel.stringValue = "请先打开并登录企业微信，再点「重新检测」"
            statusLabel.textColor = .systemOrange
        case .debugAuth:
            statusLabel.stringValue = String(result.message.prefix(180))
            statusLabel.textColor = .systemOrange
        case .failure:
            statusLabel.stringValue = "检测失败：\(result.message)"
            statusLabel.textColor = .systemRed
        }
    }
}
