# 在 217 开发 Work Anywhere

源码目录：`/home/jghuang/work-anywhere`。该目录是当前开发版本的独立 Git 仓库，包含尚未提交到原开发仓库的最新修复。

在手机工作区选择 Codex、Gemini 或 Claude，再打开 `work-anywhere` 项目即可新建开发会话。三个工具操作同一份源码；避免同时修改同一个文件。

主要入口：

- `apps/mobile/index.html`：手机界面。
- `services/api/app.py`：云端 API 和工作区路由。
- `services/bridge/claude_bridge.py`：217 上的多工具桥接。
- `services/bridge/native_sessions.py`：原生会话历史读取。
- `services/bridge/claude_account.py`：Claude 模型和额度同步。

Python 验证使用 `/home/jghuang/anaconda3/bin/python3`：

```sh
python3 scripts/test_claude_bridge.py
python3 scripts/test_native_sessions.py
python3 scripts/test_claude_account.py
```

浏览器测试脚本支持 `PLAYWRIGHT_MODULE` 和 `CHROME_PATH` 环境变量，默认路径来自原 Windows 开发设备；在 Linux 运行前需指向本机安装的 Playwright 和浏览器。

本目录用于开发；修改不会自动覆盖线上服务。当前运行的桥接位于 `~/.local/share/workanywhere/`，独立配置位于 `~/.config/workanywhere/`。云端发布需要由原管理员安排。源码包不包含管理员私钥、生产密码或其他用户的会话记录。

完成修改后提交到本地 Git，记录验证结果及部署要求，便于合并回主开发版本。目前未配置 GitHub 远端。
