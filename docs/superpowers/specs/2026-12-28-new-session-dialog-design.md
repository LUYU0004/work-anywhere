# 新建会话 / 新建任务弹窗优化

2026-12-28，Jonty 提出「新建会话的界面很丑」，确认两个弹窗一起改（CLI 的「新建会话」和桌面端的「新建任务」）。

## 范围

`apps/mobile/index.html` 里的 `#newDialog`：CLI 工作区和桌面工作区共用同一套 DOM 与样式，字段、文案、按钮 id、提交流程都不变。

- CLI：工具、项目、模型、Fast 加速（Codex）、会话名称；按钮 清空 / 取消 / 创建。
- 桌面：项目、模型、Fast 加速（Codex）、任务内容；按钮 清空 / 取消 / 核对任务（或 开始执行）。

## 改动

1. **标题区**：标题左侧加圆角图标徽章，标题下加一行小字副标题（`#newSubtitle`，按 CLI / 桌面切换，补 en/ja 翻译词条）。`h2` 文本保持不变。
2. **表单层次**：标签统一为 12px 加粗、收紧与控件的间距；组间距统一。工具分段条占满整行、40px 高。项目与模型下拉套一层 `.new-select`，用 CSS 自绘箭头，统一圆角、边框与 hover/focus 态。会话名称 / 任务内容为主输入，略放大内边距。Fast 加速改成浅底卡片行。
3. **底部操作区**：表单与按钮之间加细分隔线；清空放左侧（`margin-right:auto`），右侧是 取消 + 胶囊形主按钮。
4. **手机端**：对话框最大高度 90dvh、内容可滚动，保持底部安全区。
5. **主题**：只用现有 CSS 变量，gemini-light / gemini-dark / classic / orange 自动适配；hover 规则沿用 `:where(html:not(.cli-mode),html.desktop-multi,body.can-hover)`。

## 约束与测试

- `test_mobile_new_session_title.cjs`：`h2` 文本、按钮文案、`#newTitle` 与 `#newProject` 同宽、高度 40–56px、无重叠、不横向滚动。
- `test_desktop_matches_admin.cjs`：桌面工作区与 admin 页面（`ada3b8b`）并排比较，把打开的 `#newDialog` 记为有意差异（与 `activityDialog` 一样只保留 id）。
- 其他引用 `#newTask` / `#newTitle` / `#newCancel` / `#newReview` / `#newClear` 的测试保持不变。
