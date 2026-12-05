# Work Anywhere · iPhone App

这是独立的 iOS 16+ Xcode 工程，包含 SwiftUI 登录界面和 WKWebView。首次输入 996 的账号密码后，密码保存在这台 iPhone 的钥匙串中；工程内没有密码或 API key。网页仍由 `https://996.oridock.com` 提供，项目、会话和 Codex 执行继续使用现有服务。任务内容在文字框中输入，也可以使用手机输入法自带的语音转文字。

## 在自己的 iPhone 安装

1. 在 Mac 下载并解压 [WorkAnywhere-iOS.zip](https://996.oridock.com/downloads/WorkAnywhere-iOS.zip)，用 Xcode 打开 `Working996.xcodeproj`。
2. 在 Xcode 的 **Settings → Accounts** 登录你的 Apple ID。选中 `Working996` target，在 **Signing & Capabilities** 开启 **Automatically manage signing**，Team 选择自己的 **Personal Team**。如果 Bundle Identifier 冲突，改为你独有的值。
3. 用数据线连接 iPhone，信任这台 Mac。在 iPhone 的 **设置 → 隐私与安全性 → 开发者模式** 中开启开发者模式并重启。
4. 在 Xcode 顶部选择这台 iPhone，点击 **Run（▶）**。首次构建和签名完成后，App 会安装在手机上。打开 App，输入现有 996 账号密码即可。

普通 Apple ID 可以完成个人真机测试。免费签名的安装配置文件有效期为 7 天，到期后在 Xcode 重新运行安装。要通过 TestFlight 或 App Store 分发，需要 Apple Developer Program。

当前工程在 Windows 上生成并做了静态检查，必须在 Mac 的 Xcode 编译，并在真机验证首次登录、输入法文字输入、切后台恢复及会话续接。`create_project.py` 可重新生成工程文件，只用 Python 标准库；已提交的 `.xcodeproj` 可直接打开。App 图标的源文件是 `apps/ios/AppIcon.svg`，改图标后运行 `node scripts/render_app_icon.cjs` 重新生成 `AppIcon.png`（需要 Playwright 和 Chromium，见脚本开头的环境变量）。
