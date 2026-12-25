import UIKit
import WebKit

@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?

    func application(_ a: UIApplication, didFinishLaunchingWithOptions o: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        Engine.shared.register()                    // iOS wants this before the launch is over
        Engine.shared.start()
        window = UIWindow(frame: UIScreen.main.bounds)
        window?.rootViewController = PageController()
        window?.makeKeyAndVisible()
        return true
    }

    func applicationWillEnterForeground(_ a: UIApplication) { Engine.shared.call("front") }
    func applicationDidBecomeActive(_ a: UIApplication) { Engine.shared.call("front") }
    func applicationDidEnterBackground(_ a: UIApplication) { Engine.shared.leave() }
}

/// Shows Wick's page. The page comes from inside the app and can load nothing from anywhere else.
final class PageController: UIViewController, WKURLSchemeHandler, WKScriptMessageHandlerWithReply, WKNavigationDelegate {
    private static let rules = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    private var web: WKWebView!
    private var gone = Set<ObjectIdentifier>()

    override func viewDidLoad() {
        super.viewDidLoad()
        let c = WKWebViewConfiguration()
        c.setURLSchemeHandler(self, forURLScheme: "wick")
        c.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "wick")
        c.websiteDataStore = .nonPersistent()
        web = WKWebView(frame: view.bounds, configuration: c)
        web.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        web.navigationDelegate = self
        web.scrollView.contentInsetAdjustmentBehavior = .never      // the page itself leaves room for the notch
        web.isOpaque = false
        web.backgroundColor = .clear
        view.backgroundColor = UIColor { $0.userInterfaceStyle == .dark ? UIColor(red: 0.071, green: 0.082, blue: 0.106, alpha: 1) : UIColor(red: 0.953, green: 0.957, blue: 0.945, alpha: 1) }
        view.addSubview(web)
        load()
    }

    private func load() { web.load(URLRequest(url: URL(string: "wick://app/")!)) }

    // iOS may end the page's process to save memory. The bots run on in the app.
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { load() }

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction) async -> WKNavigationActionPolicy {
        a.request.url?.scheme == "wick" ? .allow : .cancel
    }

    func webView(_ w: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url else { return }
        let name = url.path.count > 1 ? String(url.path.dropFirst()) : "index.html", id = ObjectIdentifier(task)
        gone.remove(id)
        Engine.shared.call("page", name) { [self] data in
            if gone.remove(id) != nil { return }
            let why = Engine.shared.problem.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
            let body = data ?? Data(name == "index.html" ? "<!doctype html><meta name=viewport content='width=device-width'><p style='font:18px system-ui;padding:80px 24px'>\(Engine.name) could not start. \(why)</p>".utf8 : "".utf8)
            let type = ["html": "text/html", "css": "text/css", "js": "text/javascript", "svg": "image/svg+xml"][url.pathExtension] ?? "text/html"
            let head = ["Content-Type": type + "; charset=utf-8", "Content-Security-Policy": data == nil ? "default-src 'none'; style-src 'unsafe-inline'" : PageController.rules, "Cache-Control": "no-store"]
            task.didReceive(HTTPURLResponse(url: url, statusCode: body.isEmpty ? 404 : 200, httpVersion: "HTTP/1.1", headerFields: head)!)
            task.didReceive(body)
            task.didFinish()
        }
    }

    func webView(_ w: WKWebView, stop task: WKURLSchemeTask) { gone.insert(ObjectIdentifier(task)) }

    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage, replyHandler: @escaping @MainActor (Any?, String?) -> Void) {
        guard let m = message.body as? [String: Any], let what = m["what"] as? String, message.frameInfo.isMainFrame else { return replyHandler(nil, "Unknown request") }
        let arg = m["arg"] as? String ?? ""
        switch what {
        case "state", "do":
            Engine.shared.call(what, arg) { replyHandler($0.map { String(decoding: $0, as: UTF8.self) } ?? "{\"error\": \"The app could not start\"}", nil) }
        case "open":
            if let u = URL(string: arg), u.scheme == "https" { UIApplication.shared.open(u) }
            replyHandler("{}", nil)
        case "settings":
            UIApplication.shared.open(URL(string: UIApplication.openSettingsURLString)!)
            replyHandler("{}", nil)
        default: replyHandler(nil, "Unknown request")
        }
    }
}
