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

## 2026-12-04 卡顿排查与修复

确认并修复的原因：

- 原生 Claude/Codex JSONL 历史在每次刷新时完整重读。增加按文件签名失效的解析缓存，最多保留 8 个会话，估算数据总量上限 8 MiB；追加、替换、截断文件后重新读取。SQLite 历史和 Gemini 的桥接消息仍实时读取。
- 历史解析和 HTTP 响应写入原来持有桥接全局状态锁，会阻塞列表、任务状态和执行进度。现在只在锁内复制状态，文件读取与网络写入均在锁外执行。
- 手机端原来依次等待列表、任务、历史刷新。现在分别跟踪三种请求；慢列表或任务请求不会阻止当前会话继续同步，同类请求仍合并。GET 在 15 秒后超时，读取失败后延迟 3 秒重试；恢复 SSE 连接时主动同步。任务提交不自动重试。

实测样本为本机一份 41.4 MB 的 Codex 历史，676 条可见消息：旧服务最近消息接口三次耗时 439.3、389.9、438.2 ms；新代码在隔离的本地 HTTP 服务中缓存命中后五次耗时 34.74、2.35、1.96、2.03、1.96 ms，中位数 2.03 ms，返回内容与旧解析结果一致。首次读取或文件变化仍需完整解析，测试不包含公网链路、手机渲染或模型首字延迟，不能视为整段响应的加速比例。

验证命令：

```sh
/home/jghuang/anaconda3/bin/python3 -m unittest discover -s scripts -p 'test_*.py'
/home/jghuang/anaconda3/bin/python3 -m unittest discover -s services/runner -p 'test_*.py'
node scripts/test_mobile_jobs.cjs
node scripts/test_mobile_sync.cjs
node scripts/test_mobile_markdown.cjs
node scripts/test_mobile_models.cjs
node scripts/test_mobile_providers.cjs
node scripts/test_activity_popup.cjs
git -c core.whitespace=cr-at-eol diff --check
```

浏览器检查需设置 `PLAYWRIGHT_MODULE` 和 `CHROME_PATH`；本次使用 Playwright 1.58.2 和本机 Chromium。新增测试覆盖历史缓存失效、慢历史不阻塞列表、列表和任务同时阻塞时连续同步两次消息、请求合并、读取失败恢复及 GET 超时。Windows 桥接的模型投递测试在 Linux 下模拟 `CREATE_NO_WINDOW`，不修改实际 Windows 进程启动行为。

发布涉及三份运行文件：

- 本机：将 `services/bridge/claude_bridge.py`、`services/bridge/native_sessions.py` 发布到 `~/.local/share/workanywhere/`，在无运行任务时重启 `workanywhere-claude.service`。
- 云端：由管理员将 `apps/mobile/index.html` 发布到 `/opt/voice-ide/apps/mobile/index.html`，再刷新手机页面。云端 API 本次没有改动。

本次仅修改和验证开发仓库，未覆盖运行文件、重启桥接或发布云端。排查会话本身由桥接服务执行，立即重启会中断它。部署前备份上述运行文件；回滚时恢复文件并在无运行任务时重启桥接。

仍存在的延迟来源：设备按顺序执行任务，长任务会推迟后续任务；本机原生会话发现间隔为 4 秒；模型和公网链路延迟未在本次测量中定位。

## 2026-12-04 真流式输出（Gemini / Codex / Claude）

排查确认“回复突然整段窜出来”的 4 层原因：

- **Gemini（`agy`）**：`agy -p ... --output-format stream-json` 本身已逐块输出 `step_update`（`step_type: agent_response`, `text_delta`），但桥接原先只监听 `init` 和最后的 `result`，丢弃了全部中间增量。
- **Codex**：`codex exec --json` 仅在整条消息完成后输出 `item.completed`，不发送 token 增量。改为通过 `codex app-server --stdio`（`initialize` → `thread/start` 或 `thread/resume` → `turn/start`）接收实时 `item/agentMessage/delta`。
- **Claude Code**：原先缺少 `--include-partial-messages`，仅在整段生成后发送 `assistant` 事件。开启后实时解析 `stream_event` 中的 `content_block_delta`（`text_delta`）。
- **传输与前端渲染**：原先每次变化都写盘 `state.json` 后通过 SSE 只发布尔标记 `changes`，前端防抖 120 ms 再发 GET 拉取历史（且原生会话会读取仅含完整消息的磁盘记录），并整块替换气泡 DOM。现改为：
  - 桥接通过现有 `/events?thread=<id>` SSE 直接推送内存中的 `event: stream`（`delta` / `snapshot` / `done` / `clear`），逐 token 不写盘、不触发 HTTP GET 往返，慢客户端自动合并连续增量；同时在 `GET /threads/<id>` 叠加当前进行中的实时片段，避免切屏或刷新丢字。
  - 前端监听 `stream` 事件并按 ~35 ms / 动画帧节流原地更新气泡 Markdown，自动跟随底部但尊重用户上滑阅读；流结束后在历史同步时按 ID 或文本原地对齐（兼容 Codex rollout 历史 ID），无重复气泡。
  - 云端 `services/api/app.py` 的 `/api/codex/events` 已逐行透传并设置 `X-Accel-Buffering: no`，本次无需改动云端 API。

验证结果（全部通过）：

- `/home/jghuang/anaconda3/bin/python3 -m unittest discover -s scripts -p 'test_*.py'`（25 项通过，新增 Gemini/Claude/Codex 流式 SSE、历史叠加、重连 snapshot、跨会话隔离用例）
- `/home/jghuang/anaconda3/bin/python3 -m unittest discover -s services/runner -p 'test_*.py'`（1 项通过）
- Playwright 浏览器测试（7 项通过，新增 `scripts/test_mobile_streaming.cjs` 真实 `EventSource` 端到端验证）
- `git -c core.whitespace=cr-at-eol diff --check` 无告警

部署要求（本次仅提交到开发仓库，未覆盖运行中服务，避免中断当前会话）：

- 本机：将 `services/bridge/claude_bridge.py`（及上次未发布的 `services/bridge/native_sessions.py`）发布到 `~/.local/share/workanywhere/`，在无运行任务时重启 `workanywhere-claude.service`。
- 云端：由管理员将 `apps/mobile/index.html` 发布到 `/opt/voice-ide/apps/mobile/index.html` 后刷新网页。

## 2026-12-04 全仓排查与稳定性/流畅度升级

全仓检查并修复以下问题：

- **原生会话与 SQLite（`services/bridge/native_sessions.py`）**：
  - 修复多处 `with sqlite3.connect(...)` 未显式关闭连接导致的 FD 泄漏（改为 `contextlib.closing`）。
  - 修复 `gemini_history()` 重复发送短消息（如“继续”）时从首次匹配截断中间历史的问题，改为按尾部后缀对齐。
  - 按数据源隔离 `discover()` / `gemini_discover()` 异常，并清理已删除会话的元数据缓存。
- **217 桥接（`services/bridge/claude_bridge.py`）**：
  - 升级为按会话串行、跨会话最多 4 并发执行（`claim_job` + 多 worker），输出 `runtime_phase`（`running` / `waiting` / `idle`），不同工具与会话不再互相阻塞。
  - 修复 Codex `app-server` 收到未预期服务端请求时可能死锁的问题，立即返回 `-32601` 错误响应。
  - 捕获子进程 `stderr` 尾行与 CLI 返回的错误原因，失败提示更明确；自动裁剪超过 200 条的旧已完成任务，防止 `state.json` 无限膨胀；读取原生历史捕获 `sqlite3.Error` 自动降级；HTTP 服务启用 `daemon_threads` 和 `allow_reuse_address`。
- **云端 API / 账号额度 / 桌面桥接 / iOS**：
  - `services/api/app.py`：非 JSON 的桥接 HTTP 错误不再抛 500，`/api/codex/events` 读令牌异常归入 503，`events.jsonl` 容忍半行写入，支持 `VOICEIDE_ALLOWED_ORIGIN` 环境变量并启用 `daemon_threads`。
  - `services/bridge/claude_account.py`：容错异常 `resets_at` 时间戳与缺失凭据字段。
  - `services/bridge/desktop_bridge.py`：启用 `daemon_threads` 和 `allow_reuse_address`。
  - `apps/ios/Working996/WebAppModel.swift`：补齐 `createWebViewWith`，修复 iOS 端点击 `target="_blank"` Markdown 链接无响应问题。
- **网页端（`apps/mobile/index.html`）**：
  - 修复桌面端切换 AI 工具时右侧仍残留旧工具聊天内容和旧 SSE 订阅的问题；SSE 重连后立刻恢复标题栏同步状态。
  - 输入框支持自动换行与多行自增高（最高 132px），支持 `Ctrl/Cmd+Enter` 快捷提交与确认。
