# API

`app.py` 是 996 私人测试版的最小 HTTP 服务。Nginx 对所有路径执行 Basic Auth；服务仅监听本机 `127.0.0.1:18996`。提供项目列表、文件列表、确认后启动任务、状态、事件和代码差异接口。每次只允许运行一个 Codex 任务。

`/api/codex/*` 通过云服务器的回环地址和 SSH 隧道访问登录账号自己的桥接服务。`/etc/voiceide-workspaces.json` 中，一个账号可以只有一个桥接（`bridge_port`、`bridge_token_file`），也可以用 `machines` 列出多台机器；请求带 `?machine=<id>` 时转发到那台机器，不带时转发到第一台。`/api/codex/projects` 的响应附带 `machines`（只有 `id` 和 `label`）和 `machine`。桥接令牌只在服务端和本机保存，浏览器拿不到。归档的项目分组按登录账号保存在云端（`VOICEIDE_PREFERENCES`，默认 `/var/lib/voiceide/preferences/`，每个账号一个 JSON 文件），由 `POST /api/codex/archive` 修改，`/api/codex/projects` 的响应附带 `archived_projects`，桥接离线时也有。Codex 左侧会话保留在 Windows，本项目不把完整会话和源码同步到云服务器。

任务输入和 Codex 回复都是文字。手机语音输入由用户自己的输入法完成，服务不接收录音。

尚未实现多用户账号、持久会话、任务取消和逐步审批。公网使用前应换成正式身份系统与更完整的执行隔离。
