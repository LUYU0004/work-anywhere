# 停止按钮 — 设计

日期：2026-12-06　范围：`apps/mobile/index.html`、`services/api/app.py`、`services/bridge/claude_bridge.py` 及其测试。Windows 的 `desktop_bridge.py` 不变。

## 背景

网页任务不再有 30 分钟上限（main `8edfa72`），卡住或不想要的任务只能在机器上结束进程或重启桥接。Jonty 要一个和官方应用一样的停止按钮：ChatGPT、Claude 网页版在生成时把发送按钮换成停止；Claude Code、Codex 在运行时可以排队消息，按 Esc 中断，排队的消息回到输入框。

## 一、按钮

只在 CLI 工作区（`cliMode()`）显示。会话在电脑终端运行时（`external_active`，显示「终端运行中」）不显示：那个进程不是网页启动的。

- 会话有网页任务在跑（`isRunning(selectedThread)`），输入框为空：`#send` 变成「■ 停止」（`data-mode="stop"`），点它停止。
- 会话在跑，输入框有文字：`#send` 是「排队发送」，旁边显示小按钮 `#stop`（方块图标，`aria-label="停止"`），点它停止。
- 不在跑：`#send` 为「发送」，`#stop` 隐藏。
- 输入框内容变化时立即刷新这两种状态。
- 停止请求发出后到返回前，两个停止入口都禁用，避免重复点。

## 二、停止做什么

`POST /api/codex/threads/<id>/stop`（云端转发到桥接的 `POST /threads/<id>/stop`，按 `machine` 参数选择机器，与发送消息的路由相同的来源和 JSON 检查）。

桥接：

- 这个会话所有「等待中」的网页任务改为 `cancelled`，按提交顺序收集它们的文字。
- 正在运行的任务记 `cancel_requested`，然后中断：
  - Codex：向 app-server 发 `turn/interrupt`（`threadId`、`turnId`），与 VS Code 的停止相同。还不知道 turn id 时直接结束进程组。
  - Claude、Gemini：对进程组发 SIGTERM。
  - 10 秒后进程还在，发 SIGKILL。
- 运行中的任务结束后，若 `cancel_requested`：状态为 `cancelled`（不是 `failed`），会话末尾加一条 `role: 'system'`、`phase: 'turn_interrupted'`、文字「已停止」的消息。已经输出的内容保留，会话可以继续发消息。
- 返回 `200 {"stopped": <任务 id 或 null>, "cancelled": ["排队文字", ...]}`。没有可停的任务时 `stopped` 为 null、`cancelled` 为空（幂等：任务刚好结束时点停止不报错）。

网页收到结果：

- `cancelled` 的文字按顺序用空行连接，接在输入框现有文字前面放回输入框；对应的本地待发气泡移除。
- 立即同步列表、历史和任务。「已停止」那行来自历史，用现有的 `.bubble.turn_interrupted`（橙色）样式。
- 失败时在输入框上方显示「停止失败：<原因>」。
- 任务跟踪（`trackedJobs`、`jobId`）把 `cancelled` 当作结束状态，不再轮询，也不提示失败。

## 三、测试

- 桥接（`scripts/test_claude_bridge.py`）：停止运行中的 Claude 任务会结束进程组，状态 `cancelled`，加「已停止」；Codex 任务发 `turn/interrupt`；等待中的任务被取消并按顺序返回文字，之后不会被执行；没有任务时返回 `stopped: null`；10 秒不退出时补发 SIGKILL（时间可注入）。
- 云端（`services/api/` 测试）：路由转发到桥接并带上机器参数；来源和内容类型检查；非法 id 返回 404。
- 网页（新增 `scripts/test_mobile_stop.cjs`）：运行中且输入为空时显示「■ 停止」，输入文字后变「排队发送」并出现 `#stop`；点停止发出请求，返回的排队文字回到输入框、本地待发气泡消失；不在跑时没有停止入口；终端运行中的会话和 Windows（`provider: 'codex'`）工作区没有停止入口；`cancelled` 的任务停止轮询且不报错。

现有测试全部通过。

## 四、上线

网页和 `services/api/` 用 `scripts/publish_cloud.py --deploy --from-head` 发布；218 桥接直接替换重启；217 桥接用 `deploy-bridge-when-idle.sh` 等空闲后替换重启。顺序：先桥接、后网页，网页上线时桥接已支持停止接口（桥接先上线时旧网页没有按钮，不受影响）。Jonty 已同意开发后直接上线。
