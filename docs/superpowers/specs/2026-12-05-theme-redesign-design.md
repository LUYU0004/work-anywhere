# 网页配色主题、Gemini 风格布局与模型选择器 — 设计

日期：2026-12-05　范围：仅 `apps/mobile/index.html` 及其浏览器测试；bridge 和云端 API 不变。

## 目标

1. 模型选择器从输入框上方的灰色原生下拉框，改成输入框内的胶囊按钮 + 自定义菜单。
2. 整体布局与配色改为参考 Gemini 网页的风格：扁平、圆润、留白多，强调色为蓝色，品牌元素用蓝→紫→粉渐变。
3. 新增「设置」面板，用户可在四种配色间切换，选择保存在本机。

## 主题系统

- 样式中所有写死的颜色改为语义变量，在 `:root` 定义。变量按用途命名，例如 `--bg`、`--surface`、`--surface-hover`、`--ink`、`--ink-2`、`--muted`、`--line`、`--accent`、`--on-accent`、`--accent-soft`、`--on-accent-soft`、`--user-bubble`、`--on-user-bubble`、`--code-bg`、`--cmd-bg`、`--cmd-ink`、`--warn`、`--warn-soft`、`--ok`、`--shadow`、`--brand-gradient`。
- 每套配色是 `html[data-theme="…"]` 下的一组变量取值：
  - `gemini-light`（默认）：白底；侧栏浅蓝灰；强调色 Google 蓝；用户气泡浅蓝灰、深色文字。
  - `gemini-dark`：近黑底；深灰侧栏；浅蓝强调色。
  - `classic`：现有的绿色配色，数值与改造前一致。
- 设置值为 `gemini-light`、`gemini-dark`、`auto`、`classic` 之一，存于 `localStorage['workanywhere-theme']`。`auto` 按 `prefers-color-scheme` 解析为 `gemini-light` 或 `gemini-dark`，系统切换时实时跟随。
- `<head>` 内联脚本在首次渲染前设置 `data-theme` 和 `<meta name="theme-color">`，避免闪烁。读不到存储或值无效时用 `gemini-light`。
- 不使用外部字体或 Google 的图标与商标；品牌标识仍为现有的 “W”，只改颜色。

## 布局

- 侧栏：纯色背景，无渐变；「＋ 新建」为胶囊按钮；刷新按钮旁增加 ⚙ 设置按钮；工具切换为胶囊分段；搜索框为无边框的填充圆角输入框。
- 会话列表：扁平行，无卡片边框和阴影；标题一行、末尾显示时间；运行中、未读等标记保留；当前会话用 `--accent-soft` 圆角色块高亮；hover 用 `--surface-hover`。
- 对话区：标题栏无分隔线；用户消息为浅色圆角气泡；AI 回复无气泡；表格、引用、行内代码、代码块、命令输出均使用主题变量；空白页显示大号渐变问候。
- 输入区：一个大圆角面板（填充色），上方输入框，底部一行左侧模型胶囊、右侧「清空」和「发送」。发送按钮保留文字，以便显示「在网页继续」等状态。

## 模型选择器

- 保留 `<select id="modelSelect">` 作为状态来源（视觉隐藏），现有 `fillModels`、`rememberModel`、`modelPreference` 逻辑不变。
- 新增 `#modelButton`：显示当前模型名称和工具图标，`aria-haspopup="menu"`、`aria-expanded`。
- 新增 `#modelMenu`：顶部为额度区（原 `#usage` 移入，周额度显示进度条，≥80% 时为警示色），下方列出 `#modelSelect` 的选项，为 `role="menuitemradio"` 按钮，当前项 `aria-checked="true"` 并打勾。选择后设置 `modelSelect.value` 并触发 `change`，关闭菜单，焦点回到按钮。
- 打开菜单时调用 `loadModels()`；读取失败时在菜单中显示原有的错误提示，可再次打开重试。
- 宽度 >700px 时菜单在按钮上方弹出；≤700px 时为底部弹出面板并带遮罩。点击外部、按 Esc 或选择后关闭。

## 设置面板

- `<dialog id="settingsDialog">`，标题「设置」，「配色」一栏为四个单选卡片（Gemini 浅色、Gemini 深色、跟随系统、经典绿），每张卡片带小色块预览。点击立即生效并保存。

## 测试

- 新增 `scripts/test_mobile_theme.cjs`：默认主题；在设置中切换后立即生效且刷新后保持；`auto` 随 `prefers-color-scheme` 切换；`classic` 生效；无页面错误。
- 新增 `scripts/test_mobile_model_menu.cjs`：按钮显示当前模型；菜单列出模型并勾选当前项；选择后 `#modelSelect` 值与每会话记忆更新；菜单显示额度；Esc 关闭。
- 现有浏览器测试按新界面调整，全部通过。
- 四种配色在 1440×900 与 390×844 下截图自查；正文与次要文字对比度满足 WCAG AA（≥4.5:1）。

## 上线

只发布网页（`scripts/publish_cloud.py --deploy`），发布前与用户确认。bridge 不重启。
