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
