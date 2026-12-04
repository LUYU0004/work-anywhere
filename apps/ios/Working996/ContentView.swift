import SwiftUI
import WebKit

struct ContentView: View {
    @ObservedObject var model: WebAppModel

    var body: some View {
        Group {
            if model.showsWeb {
                VStack(spacing: 0) {
                    HStack {
                        Text("Work Anywhere").font(.headline)
                        Spacer()
                        if model.isLoading { ProgressView().controlSize(.small) }
                        Button { model.refresh() } label: {
                            Image(systemName: "arrow.clockwise")
                        }
                        .accessibilityLabel("刷新")
                        Menu {
                            Button("退出登录", role: .destructive) { model.signOut() }
                        } label: {
                            Image(systemName: "ellipsis.circle")
                        }
                        .accessibilityLabel("更多")
                    }
                    .padding(.horizontal, 16)
                    .frame(height: 44)
                    .background(Color(red: 0.97, green: 0.98, blue: 0.99))
                    WebViewContainer(webView: model.webView)
                }
            } else {
                login
            }
        }
        .tint(Color(red: 0.09, green: 0.50, blue: 0.46))
    }

    private var login: some View {
        VStack(alignment: .leading, spacing: 18) {
            Spacer()
            Text("Work Anywhere").font(.largeTitle.bold())
            Text("连接你的 Codex 会话").foregroundStyle(.secondary)
            TextField("账号", text: $model.username)
                .textContentType(.username)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .textFieldStyle(.roundedBorder)
            SecureField("密码", text: $model.password)
                .textContentType(.password)
                .textFieldStyle(.roundedBorder)
            if let error = model.errorMessage {
                Text(error).font(.footnote).foregroundStyle(.red)
            }
            Button(action: model.connect) {
                Text("连接").frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            Text("登录后可以查看电脑上的任务，用输入法填写内容，并在确认后执行。")
                .font(.footnote).foregroundStyle(.secondary)
            Spacer()
            Spacer()
        }
        .padding(28)
        .background(Color(red: 0.97, green: 0.98, blue: 0.99))
    }
}

private struct WebViewContainer: UIViewRepresentable {
    let webView: WKWebView

    func makeUIView(context: Context) -> WKWebView { webView }
    func updateUIView(_ view: WKWebView, context: Context) {}
}
