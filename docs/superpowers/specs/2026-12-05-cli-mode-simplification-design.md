# CLI 模式交互简化 — 设计

日期：2026-12-05　范围：仅 `apps/mobile/index.html` 及其浏览器测试；bridge 和云端 API 不变。

## 背景与范围规则

同一个网页服务两位用户，云端按登录账号路由到各自的桥接（`services/api/app.py` 的 `workspace()`）：

- Windows + Codex 桌面版，走 `desktop_bridge.py`，页面收到 `provider: 'codex'`。
- 217 + 命令行工具（Claude Code、Codex、Gemini），走 `claude_bridge.py`，页面收到 `provider: 'multi'`。

现有界面把两套后端的选项都摆了出来。本设计只改 CLI 模式：

- `workspaceProvider === 'multi'` 时为 CLI 模式，用一个函数 `cliMode()` 判断。首屏由缓存的项目快照决定模式，避免闪烁。
- 其他情况（Windows 桌面版）的界面和行为保持现状，相关测试不改且必须通过。
- 只在发送、新建、侧栏渲染和顶栏几处分支，不复制两套界面。

## 一、发送

### 回复当前会话

- 点「发送」或在电脑上按 Enter，直接提交到 `/api/codex/threads/:id/turns`，不打开 `#confirmDialog`。请求仍带 `confirmed: true`，点发送即视为确认。
- `mode` 恒为 `queue`。`claude_bridge.submit` 只用 `mode` 拒绝「会话运行中 + immediate」，两种 `mode` 创建的任务完全相同；恒用 `queue` 可避免会话刚开始运行时被拒绝。
- 会话运行中或有排队时，发送按钮显示「排队发送」，否则显示「发送」。`desktop_only` 会话仍显示「在网页继续」，按现有逻辑带 `continue_from` 新开会话，同样不弹确认。
- 提交成功：清空输入框，显示用户气泡和「正在送达」状态（沿用 `rememberSent` 和实时状态气泡）。
- 提交失败（请求出错）：输入框上方的 `#composeError`（`role="alert"`）显示「发送失败：原因」，原文恢复到输入框；再次输入或发送时清除。不调用 `alert()`。
- 投递后失败（`pollTrackedJobs` 收到 `failed`）：保留现有的系统气泡和草稿回填。
- 底部提示：电脑上显示「Enter 发送，Shift+Enter 换行」，手机上仍隐藏。
- 隐藏「清空」按钮。

### 新建任务

- 侧栏按钮文字为「＋ 新建任务」。
- `#newDialog` 在 CLI 模式下依次为：
  - **工具**：Claude / Codex / Gemini 分段按钮，只列 `ready` 的工具。默认取 `localStorage['workanywhere-provider']`，选择后写回。
  - **项目**：只列所选工具已有的项目（bridge 的项目是「工具 + 目录」组合，新建只能用已有组合），按最近活动排序。默认为列表当前筛选的项目；没有筛选或该工具下没有这个项目时，取最近活动的项目。同名不同目录的项目附上一级目录名。
  - **模型**：所选工具的模型，首项「默认」，选「默认」时不传 `model`。
  - **任务内容**。
- 主按钮「开始执行」直接提交到 `/api/codex/projects/:id/threads`，不经过 `#confirmDialog`。失败时在弹窗内显示错误，弹窗不关闭。
- 提交成功后的「新任务执行中」页面和自动跳转保持现状。

## 二、会话列表

- 不显示 `#providerSwitch`。`activeProvider` 只用作新建任务的默认工具。
- 列表包含所有工具、所有项目的会话，按 `activityTime` 降序排列；去掉「正在运行」「已结束 · 未读」两个分区和项目折叠分组。
- 每张卡片显示项目名、工具图标、时间和状态（运行中 / 等待执行 / 排队 N、未读点、已归档）。状态变化时卡片原地更新，不移动位置，顺序只随活动时间变化。
- **项目合并**：按 `project.root` 把同一目录的项目合并，显示名为目录名；同名但目录不同时显示「上级目录/目录名」。
- **项目筛选**：列表顶部为 `#projectFilter` 下拉框，选项为「全部项目」和合并后的项目（按最近活动排序）。只在本次页面内有效，刷新后回到「全部项目」。
- **搜索**：匹配会话标题和项目名，覆盖全部工具，与项目筛选叠加。
- **分页**：先显示 30 条，末尾的「显示更早的 N 个会话」每次多显示 30 条。当前打开的会话在 30 条之后时，扩展到包含它。
- 隐藏：`#runningSummary` 按钮及 `#activityDialog`、刷新按钮 `#refresh`、页脚 `.side-foot`。
- 手机返回键：默认为「‹ 会话」；其他会话有未读时显示「‹ 会话 · N」，N 为除当前会话外的未读数。
- 连接状态：离线时 `#connection` 显示「电脑未连接 · 重试」，点击后调用 `loadProjects(false)`；在线时不可点击。
- 没有选中会话时，空白页标题为「继续你的工作」，页面标题为「Work Anywhere」。

## 三、与主题改版的关系

同一文件正在按 `2026-12-05-theme-redesign-design.md` 及其计划改版：重写样式、在刷新按钮后加设置按钮、把模型选择器改成输入框内的菜单。本设计在主题改版完成后实施，基于改版后的标记：

- 保留设置按钮；CLI 模式下只隐藏刷新按钮。
- 隐藏「清空」时，不影响模型菜单和发送按钮的位置。
- 新建弹窗里的工具按钮和模型、项目下拉框使用主题变量。
- 新增的 `#composeError` 和 `#projectFilter` 使用主题变量，四套配色下对比度符合 WCAG AA。

## 测试

新增：

- `scripts/test_mobile_cli_send.cjs`（模拟 `provider: 'multi'`）：
  - 发送不打开确认框，请求为 `mode: 'queue'`、`confirmed: true`，并带当前模型。
  - 会话运行中时，按钮显示「排队发送」。
  - 提交失败时显示 `#composeError`，原文恢复，且没有触发浏览器对话框。
  - `desktop_only` 会话直接提交，请求带 `continue_from`。
  - 「清空」按钮不可见。
  - 新建弹窗：切换工具后项目和模型列表随之变化；「开始执行」只提交一次，提交到所选工具的项目；失败时在弹窗内提示。
- `scripts/test_mobile_cli_list.cjs`：
  - 没有工具切换、运行中按钮和刷新按钮。
  - 三个工具的会话混排，按时间排序。
  - 运行中、未读状态原地显示；状态变化时卡片不换位置。
  - 同一目录的项目合并；同名不同目录的项目能区分。
  - 项目筛选和跨工具搜索。
  - 第 30 条之后出现「显示更早」。
  - 返回键显示未读数。
  - 离线时点击「重试」会重新读取列表。

现有：

- Windows 桌面版模式的测试不改且全部通过：`test_mobile_jobs`、`test_mobile_models`、`test_activity_popup`、`test_mobile_sidebar`、`test_mobile_session_list`、`test_mobile_navigation`、`test_mobile_sync`、`test_mobile_markdown`、`test_desktop_enter_send`。
- 使用 `multi` 的测试按新流程更新：`test_mobile_providers`、`test_mobile_streaming`、`test_mobile_handoff`。
- Python 测试不受影响，照常全部运行。

## 上线

只发布网页（`scripts/publish_cloud.py --deploy`），发布前与用户确认。bridge 不改、不重启。发布后 Windows 用户的界面不变。
