# 权限模式与网页批准 — 设计

日期：2026-12-08　范围：`services/bridge/claude_bridge.py`、`services/api/app.py`、`apps/mobile/index.html` 及测试。

Jonty 要求像 T3 Code 一样，在模型菜单里选择 AI 是否需要先问再做，并在网页上批准。

## 模式（每个会话单独记住；新会话默认用上次选的；默认完全放权）

| 页面 | Claude（`claude -p`） | Codex（app-server：approvalPolicy / sandbox） |
| --- | --- | --- |
| 完全放权 | `--permission-mode bypassPermissions` | `never` / `danger-full-access` |
| 自动审核 | `auto` + `--permission-prompt-tool stdio` | `on-request` / `workspace-write` + `approvalsReviewer: auto_review` |
| 自动接受改文件 | `acceptEdits` + stdio | `on-request` / `workspace-write` |
| 每步需批准 | `manual` + stdio | `untrusted` / `read-only` |

Gemini（agy）在后台模式没有询问通道（实测直接执行），始终完全放权，菜单里其余项置灰。

## 流程

- Claude 需要批准时在 stdout 发 `control_request`（`can_use_tool`），桥接回 `control_response`（`allow` + `updatedInput` 或 `deny` + 说明）；`AskUserQuestion`、`TodoWrite` 直接放行。Codex 发 `item/commandExecution|fileChange|permissions/requestApproval`，桥接回 `accept / acceptForSession / decline`。
- 桥接把等待中的请求记在任务上：列表里会话带 `approvals_pending`，历史末尾是 `role: approval` 的卡片消息。`POST /threads/<id>/approvals/<aid>` `{decision: allow|allow_session|deny}` 回答；云端 `/api/codex/threads/<id>/approvals/<aid>` 按 `?machine=` 转发（含内网设备）。
- 「本会话都允许」：Claude 在这一轮里同一工具不再问；Codex 用 `acceptForSession`。
- 停止或失败的轮次里未回答的请求标为过期。
- 页面：模型菜单「权限」四项（仅 CLI 工作区）；非完全放权时模型旁有盾牌标记；发送时仅在与电脑默认不同时带 `permission`；等待批准的会话在列表、标题栏、「最近」里显示「等你批准」并计入新消息；卡片显示命令或文件和改动，按钮「允许 / 本会话都允许 / 拒绝」。

## 验证

单元测试（桥接 7 项、云端 1 项、页面 `test_mobile_approvals.cjs`）；218 上用真实 Claude（写文件允许、命令拒绝）和 Codex（命令允许）走通，「自动审核」下常规命令不问。
