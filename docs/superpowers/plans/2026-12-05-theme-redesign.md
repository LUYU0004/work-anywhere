# 配色主题、Gemini 风格布局与模型菜单 — 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 `apps/mobile/index.html` 改成可切换配色（Gemini 浅色/深色/跟随系统/经典绿）的 Gemini 风格界面，并把模型下拉框换成输入框内的胶囊按钮 + 菜单。

**Architecture:** 单文件页面。样式改为“语义颜色变量 + `html[data-theme]` 取值表”；`<head>` 内联脚本在首帧前设置主题；设置对话框写 `localStorage['workanywhere-theme']`。模型菜单是 `#modelSelect`（保留为隐藏的状态来源）之上的一层自定义 UI。

**Tech Stack:** 原生 HTML/CSS/JS；Playwright 浏览器测试（`PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright`，`CHROME_PATH=~/.cache/ms-playwright/chromium-1234/*/chrome`）。

## Global Constraints

- 只改 `apps/mobile/index.html` 与 `scripts/*.cjs`；bridge、云端 API 不变。
- 主题设置值：`gemini-light`（默认）、`gemini-dark`、`auto`、`classic`；存储键 `workanywhere-theme`。
- 不加载外部字体、图片或 Google 图标/商标；品牌标识仍为 “W”。
- 发送按钮保留文字（`#send` 的 innerText 为「发送」或「在网页继续」）。
- 正文与次要文字对比度 ≥ 4.5:1。
- `index.html` 保持 CRLF 换行。

## 文件

- Modify: `apps/mobile/index.html` — 样式、`<head>` 主题脚本、设置对话框、模型菜单。
- Create: `scripts/test_mobile_theme.cjs` — 主题切换与持久化。
- Create: `scripts/test_mobile_model_menu.cjs` — 模型菜单。
- Modify: `scripts/test_mobile_models.cjs` — 用菜单代替 `selectOption('#modelSelect')`。

---

### Task 1: 主题系统 + 设置面板 + Gemini 风格样式

**Interfaces:**
- Produces: `applyTheme(setting)`（JS，设置 `data-theme`、`data-theme-setting`、`<meta name=theme-color>` 并保存）；`#settingsButton`、`#settingsDialog`、`input[name=theme]`（四个值）。
- CSS 变量（各主题均定义）：`--bg --sidebar-bg --surface --surface-hover --surface-strong --card --ink --ink-2 --muted --line --line-strong --accent --accent-hover --on-accent --accent-soft --on-accent-soft --primary-bg --user-bubble --on-user-bubble --composer-bg --search-bg --code-bg --code-ink --pre-bg --pre-ink --pre-line --cmd-bg --cmd-ink --cmd-muted --ok --ok-soft --ok-dot --warn --warn-soft --warn-line --prov-gemini --prov-claude --table-head --table-stripe --skeleton-a --skeleton-b --scrollbar --backdrop --shadow-sm --shadow-md --shadow-lg --brand-gradient --text-gradient --theme-color`。

主题取值：

| 变量 | gemini-light | gemini-dark | classic |
|---|---|---|---|
| --bg | #ffffff | #131314 | #ffffff |
| --sidebar-bg | #f0f4f9 | #1e1f20 | linear-gradient(180deg,#edf3ee 0,#f5f6f3 240px) |
| --surface | #f0f4f9 | #1e1f20 | #eef2ee |
| --surface-hover | #e2e7ee | #2b2c2f | #e4eae5 |
| --surface-strong | #dde3ea | #333537 | #dde4de |
| --card | #ffffff | #28292a | #ffffff |
| --ink | #1f1f1f | #e3e3e3 | #1c211e |
| --ink-2 | #444746 | #c4c7c5 | #3d4540 |
| --muted | #5e6368 | #9aa0a6 | #5c645f |
| --line | #e1e5ea | #3c4043 | #e1e6e1 |
| --line-strong | #c4c7c5 | #5f6368 | #d3dad5 |
| --accent | #0b57d0 | #a8c7fa | #1e7150 |
| --accent-hover | #0842a0 | #d3e3fd | #1a6a4a |
| --on-accent | #ffffff | #062e6f | #ffffff |
| --accent-soft | #d3e3fd | #1f3760 | #dcefe3 |
| --on-accent-soft | #041e49 | #d3e3fd | #14523a |
| --primary-bg | #0b57d0 | #a8c7fa | linear-gradient(180deg,#23845d,#1a6a4a) |
| --user-bubble | #e9eef6 | #333537 | linear-gradient(135deg,#23845d,#1a6a4a) |
| --on-user-bubble | #1f1f1f | #e3e3e3 | #ffffff |
| --composer-bg | #f0f4f9 | #1e1f20 | #f3f6f3 |
| --search-bg | #e9eef6 | #282a2c | #ffffff |
| --code-bg / --code-ink | #e9eef6 / #1f1f1f | #2b2c2f / #e3e3e3 | #edf1ed / #22302a |
| --pre-bg / --pre-ink / --pre-line | #f0f4f9 / #1f1f1f / #e1e5ea | #1e1f20 / #e3e3e3 / #3c4043 | #1c2420 / #e3eae5 / #1c2420 |
| --cmd-bg / --cmd-ink / --cmd-muted | #1e1f20 / #e3e3e3 / #9aa0a6 | #0e0f10 / #d6d6d6 / #9aa0a6 | #1c2420 / #d3ddd6 / #9fb5a8 |
| --ok / --ok-soft / --ok-dot | #146c2e / #c4eed0 / #1e8e3e | #81c995 / #1e3a2a / #6dd58c | #1f6847 / #e0f0e6 / #23915f |
| --warn / --warn-soft / --warn-line | #9c4110 / #fdf0e6 / #f4d3bd | #f0a77a / #3a2a1f / #5a3d2a | #95562a / #fbf4ec / #efd9c3 |
| --prov-gemini / --prov-claude | #3b6fe0 / #b0603a | #8ab4f8 / #e3926a | #4a64c8 / #b0603a |
| --table-head / --table-stripe | #f0f4f9 / #f8fafd | #1e1f20 / #18191a | #eef3ef / #fafbf8 |
| --skeleton-a / --skeleton-b | #eef1f5 / #f6f8fb | #232425 / #2b2c2e | #eef1eb / #f6f8f4 |
| --scrollbar | #c4c7c5 | #5f6368 | #c9d1cb |
| --backdrop | #20212466 | #00000099 | #121a1566 |
| --brand-gradient | linear-gradient(135deg,#4285f4,#9b72cb 55%,#d96570) | 同左 | linear-gradient(135deg,#2fa574,#16603f) |
| --text-gradient | linear-gradient(74deg,#4285f4,#9b72cb 35%,#d96570 70%) | 同左 | linear-gradient(90deg,#1e7150,#2fa574) |
| --theme-color | #f0f4f9 | #1e1f20 | #f7f8f5 |

深色主题另设 `color-scheme:dark`。

- [x] **Step 1: 写失败的测试 `scripts/test_mobile_theme.cjs`**（全新加载为 `gemini-light`，meta theme-color 为 `#f0f4f9`；点 `#settingsButton` 打开 `#settingsDialog`；选 `gemini-dark` 立即生效、写入存储，刷新后仍为深色且单选已勾选；选 `auto` 后 `page.emulateMedia({colorScheme:'dark'|'light'})` 实时切换；选 `classic` 后 `--accent` 为 `#1e7150`；无页面错误）。
- [x] **Step 2: 运行，确认因 `#settingsButton` 不存在而失败。**
- [x] **Step 3: `<head>` 加主题脚本**（在 `<meta name="theme-color">` 之后）：读取存储，非法值退回 `gemini-light`，`auto` 按 `matchMedia('(prefers-color-scheme: dark)')` 解析，设置 `data-theme`、`data-theme-setting` 和 meta。
- [x] **Step 4: 重写 `<style>`**：保留现有 240 条规则的全部选择器与行为（动画、移动端媒体查询、markdown、流式指示、问卷、骨架屏、跳到底部、复制按钮），颜色全部改用上表变量；布局按设计改为 Gemini 风格：
  - 侧栏无边框、`--sidebar-bg`；新建按钮为 `--surface-strong` 胶囊；图标按钮为 44px 圆形；工具切换与搜索框为胶囊。
  - `.thread` 扁平行：无边框和阴影，圆角 20px，`.thread-name` 为两列网格（标题单行省略 + 右侧 meta），`.thread-project` 跨整行；hover `--surface-hover`；`.active` 用 `--accent-soft`/`--on-accent-soft`，去掉左侧竖条。
  - 标题栏无分隔线；用户气泡 `--user-bubble`，圆角 22px 6px 22px 22px；空白页标题为渐变文字。
  - 输入区：`.composer` 改为纵向圆角 28px 面板（`--composer-bg`），输入框在上，`.compose-actions` 为底部整行。
  - 主按钮 `--primary-bg` 胶囊；对话框 `--card`、圆角 28px。
- [x] **Step 5: 加设置按钮与对话框**：`.side-actions` 中刷新按钮后加 `#settingsButton`（齿轮 SVG，`aria-label="设置"`）；新增 `#settingsDialog`（标题「设置」、关闭按钮 `#settingsClose`、`fieldset.theme-options` 内四个 `label.theme-option`，每个含 `input[type=radio][name=theme]`、`.theme-swatch[data-swatch]` 色块和名称）。JS：`applyTheme(setting)`；打开时勾选当前值；`change` 时应用；`auto` 时监听系统切换。
- [x] **Step 6: 运行 `test_mobile_theme.cjs` 与全部现有浏览器测试，全部通过。**

### Task 2: 模型胶囊按钮与菜单

**Interfaces:**
- Consumes: Task 1 的变量；现有 `fillModels`、`refreshModelPicker`、`rememberModel`、`loadModels`、`renderUsage`、`modelStatus`。
- Produces: `#modelButton`（`aria-haspopup="menu"`、`aria-expanded`）、`#modelButtonLabel`、`#modelMenu`（`role="menu"`）、`#modelOptions` 内 `button[role=menuitemradio][data-value]`、`#usageBar`；JS `syncModelButton()`、`openModelMenu()`、`closeModelMenu(focusButton)`。

- [x] **Step 1: 写失败的测试 `scripts/test_mobile_model_menu.cjs`**（按钮显示当前模型名；点开后菜单可见、`aria-expanded=true`，列出全部模型且当前项 `aria-checked=true`，菜单内有额度文字和进度条；点另一个模型后菜单关闭、按钮文字和 `#modelSelect` 值更新、`modelPreference` 记住；再次打开后按 Esc 关闭且焦点回到按钮；点外部关闭；390px 宽度下菜单 `position:fixed` 贴底）。
- [x] **Step 2: 运行，确认因 `#modelButton` 不存在而失败。**
- [x] **Step 3: 改标记**：删除 `.model-row`；`#modelStatus` 留在输入区上方；`#modelSelect` 移到 `.composer` 后并加 `class="visually-hidden" tabindex="-1" aria-hidden="true"`；`.compose-actions` 首部放 `.model-picker`（按钮 + 菜单，菜单内含 `#usage`、`.usage-bar>#usageBar`、`#modelOptions`），之后 `.compose-spacer`、`#clear`、`#send`。
- [x] **Step 4: JS**：`refreshModelPicker` 末尾调用 `syncModelButton()`；按钮点击切换菜单并调用 `loadModels()`；`openModelMenu` 按 `#modelSelect` 的非禁用选项生成菜单项；选择时设置值、派发 `change`、关闭；Esc/外部点击关闭；上下方向键移动焦点；`renderUsage` 同时设置 `#usageBar` 宽度与按钮 `quota-warning` 类；去掉 `modelSelect.onfocus`。
- [x] **Step 5: 更新 `scripts/test_mobile_models.cjs`**：`selectOption` 改为 `#modelButton` → 点击 `Model B` 菜单项。
- [x] **Step 6: 运行全部浏览器测试，全部通过。**

### Task 3: 视觉与对比度自查、发布

- [x] **Step 1:** 用截图脚本在四种设置下截取 1440×900 和 390×844（对话页、列表页、模型菜单、设置面板），逐张检查。
- [x] **Step 2:** 在浏览器内读取各主题变量，计算 `--ink/--ink-2/--muted` 对 `--bg/--surface`、`--on-accent` 对 `--accent`、`--on-accent-soft` 对 `--accent-soft`、`--on-user-bubble` 对 `--user-bubble`、`--ok` 对 `--ok-soft`、`--warn` 对 `--warn-soft`、`--cmd-ink` 对 `--cmd-bg` 的对比度，全部 ≥ 4.5:1，不达标则调色。
- [x] **Step 3:** Python 全量测试与全部浏览器测试通过；`index.html` 为 CRLF。
- [x] **Step 4:** 向用户确认后执行 `python3 scripts/publish_cloud.py --deploy`，核对线上哈希。
