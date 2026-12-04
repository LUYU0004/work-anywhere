# Voice IDE（暂定名）

面向手机的语音项目工作台。选择项目，口述任务，核对转写和目标分支，点击确认后由 Codex 执行；在手机上查看进度、文件差异和测试结果，再决定下一步。

这是独立项目。叨咪 Daomee 的源码和心理支持对话保留在兄弟目录 `../knowyou`，线上仍运行于 `/opt/knowyou`。本项目私人测试版通过 `https://996.oridock.com` 访问。

## 项目边界

- 输入：语音转文字、编辑后的任务描述、项目和分支选择。
- 执行：受限工作区内的 Codex 任务；任务的启动、进度、取消、恢复和结果由本项目管理。
- 输出：屏幕文字、文件树、代码差异、测试结果和需要用户决定的事项。不做语音播报。
- 数据：独立账号、任务记录、凭据和运行目录。不得读取或复用叨咪的对话历史、体验口令或 API 密钥。

初版工作流和技术边界见 [docs/PRODUCT.md](docs/PRODUCT.md) 与 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 目录

- `apps/mobile/`：手机网页工作台。
- `apps/ios/`：可用 Xcode 打开并安装到 iPhone 的 Working 996 App 工程；安装步骤见 [apps/ios/README.md](apps/ios/README.md)。
- `services/api/`：私人测试版的项目、任务和事件接口。
- `services/runner/`：确认后运行的 Codex CLI 适配器；云端离线与真实任务验证通过。

本地目录：`C:\Users\wanli\Documents\ChatGPT\voice-ide`。云端源码目录：`/opt/voice-ide`。
