import SwiftUI
import WebKit

@MainActor
final class WebAppModel: NSObject, ObservableObject, WKNavigationDelegate, WKUIDelegate {
    private static let host = "996.oridock.com"
    static let site = URL(string: "https://996.oridock.com")!

    @Published var username = ""
    @Published var password = ""
    @Published var showsWeb = false
    @Published var isLoading = false
    @Published var errorMessage: String?

    let webView: WKWebView

    override init() {
        let configuration = WKWebViewConfiguration()
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        webView = WKWebView(frame: .zero, configuration: configuration)
        super.init()
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        if let saved = CredentialStore.load() {
            username = saved.username
            password = saved.password
            connect()
        }
    }

    func connect() {
        username = username.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !username.isEmpty, !password.isEmpty else {
            errorMessage = "请输入账号和密码。"
            return
        }
        errorMessage = nil
        isLoading = true
        showsWeb = true
        webView.load(URLRequest(url: Self.site, cachePolicy: .reloadIgnoringLocalCacheData))
    }

    func refresh() {
        webView.reloadFromOrigin()
    }

    func signOut() {
        CredentialStore.clear()
        password = ""
        showsWeb = false
        isLoading = false
        webView.stopLoading()
        webView.loadHTMLString("", baseURL: nil)
    }

    func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge,
                 completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodHTTPBasic,
              challenge.protectionSpace.host == Self.host else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        guard challenge.previousFailureCount == 0 else {
            CredentialStore.clear()
            errorMessage = "账号或密码不正确，请重新输入。"
            isLoading = false
            showsWeb = false
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        completionHandler(.useCredential,
                          URLCredential(user: username, password: password, persistence: .forSession))
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard webView.url?.host == Self.host else { return }
        isLoading = false
        errorMessage = nil
        CredentialStore.save(username: username, password: password)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        guard showsWeb else { return }
        isLoading = false
        showsWeb = false
        if errorMessage == nil { errorMessage = "连接失败：\(error.localizedDescription)" }
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else {
            decisionHandler(.cancel)
            return
        }
        if (url.scheme == "https" && url.host == Self.host) || url.scheme == "about" {
            decisionHandler(.allow)
        } else {
            if action.navigationType == .linkActivated { UIApplication.shared.open(url) }
            decisionHandler(.cancel)
        }
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url, navigationAction.targetFrame == nil {
            if url.scheme == "https" && url.host == Self.host {
                webView.load(navigationAction.request)
            } else {
                UIApplication.shared.open(url)
            }
        }
        return nil
    }

}
