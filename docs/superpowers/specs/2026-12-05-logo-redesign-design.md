# 新 logo「光标星球」— 设计

日期：2026-12-05　范围：`apps/mobile/index.html`、iOS App 图标及相关脚本和测试；bridge 和云端 API 不变。

## 目标

现在的标识只是渐变方块里的字母「W」（网页）和深绿方块里的「WA」（iOS），没有表达产品含义，网页也没有标签页图标。换成一个能体现「Work Anywhere：随时随地遥控电脑写代码」的图形标识，并统一用到网页和 iOS App。

本设计取代 `2026-12-05-theme-redesign-design.md` 中「品牌标识仍为现有的 W，只改颜色」一条。

## 图形

**光标星球**：深色夜空方块底板上，一颗带柔光的渐变星球，表面是白色终端提示符 `>_`，并淡淡画出一条经线、一条纬线。星球代表「任何地方」，`>_` 代表「写代码」。

所有版本都画在 `0 0 100 100` 的 viewBox 里。下面是标准版（蓝紫）的源码，其余版本只在注明处不同：

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0d1330"/><stop offset="1" stop-color="#1c1240"/></linearGradient>
    <linearGradient id="glow" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#4f8bff"/><stop offset=".5" stop-color="#a77bf0"/><stop offset="1" stop-color="#ff7a9a"/></linearGradient>
    <radialGradient id="planet" cx=".32" cy=".28" r=".85"><stop offset="0" stop-color="#9ec0ff"/><stop offset=".35" stop-color="#6d7cf0"/><stop offset=".7" stop-color="#9a5fd6"/><stop offset="1" stop-color="#d9607e"/></radialGradient>
    <filter id="blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="6"/></filter>
  </defs>
  <rect width="100" height="100" rx="23" fill="url(#sky)"/>
  <circle cx="50" cy="50" r="30" fill="url(#glow)" filter="url(#blur)" opacity=".45"/>
  <circle cx="50" cy="50" r="29" fill="url(#planet)"/>
  <path d="M50 21C37 32 37 68 50 79M50 21C63 32 63 68 50 79M21 50H79" fill="none" stroke="#fff" stroke-opacity=".18" stroke-width="1.5"/>
  <path d="M38 40 48 50 38 60" fill="none" stroke="#fff" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>
  <rect x="51.5" y="57" width="12" height="5" rx="2.5" fill="#fff"/>
</svg>
```

### 版本

| 版本 | 用途 | 与标准版的区别 |
|---|---|---|
| 标准·蓝紫 | 侧栏、空白页（Gemini 浅色 / 深色 / 跟随系统） | — |
| 标准·绿 | 侧栏、空白页（经典绿） | `sky` 为 `#0d2a1f→#12382a`；`glow` 为 `#3fd29a→#a8e86a`（两个色标），透明度 `.4`；`planet` 色标为 `#a6efc9 / .4 #3cb282 / .75 #1e7150 / 1 #11452f` |
| 简化·蓝紫 | 浏览器标签页图标 | 去掉外发光和经纬线；星球 `r="39"`；提示符为 `<path d="M32 35 46 50 32 65" stroke-width="9.5" …/>` 加 `<rect x="51" y="58" width="19" height="8.5" rx="4.25"/>` |
| 简化·绿 | 浏览器标签页图标（经典绿） | 简化版的形状 + 标准·绿的 `sky`、`planet` 颜色 |
| iOS | App 图标 | 底板为满版方形（`rect` 不带 `rx`，圆角由系统裁切）；外发光 `r="31"`、星球 `r="30"`；经纬线和提示符整体以 (50,50) 为中心放大 1.035 倍 |

预览图（不提交）：`.superpowers/brainstorm/3347266-1796453013/final-sheet.png`。

## 网页（`apps/mobile/index.html`）

- **主题变量**：新增 `--brand-logo`（标准版的 SVG data URI）和 `--brand-logo-shadow`。`:root` 给蓝紫版，Gemini 深色沿用 `:root` 的 `--brand-logo`，`classic` 覆盖为绿色版。`--brand-logo-shadow`：Gemini 浅色 `0 2px 8px #0d133026`；Gemini 深色 `0 0 0 1px #ffffff1f`（细描边，免得深色底板融进深色侧栏）；经典绿 `0 2px 8px #0d2a1f26`。
- **侧栏和空白页**：`.brand:before`（30 px）和 `.empty:before`（52 px）不再显示文字「W」：`content:""`，背景为 `var(--brand-logo) center/cover no-repeat`，圆角分别为 7px 和 12px（底板 rx 23% 换算），阴影用 `var(--brand-logo-shadow)`。尺寸、间距和布局不变。
- **清理**：`--brand-gradient` 和 `--brand-shadow` 只被这两处使用，改完后从所有主题块里删除。`--text-gradient`（「Anywhere」文字渐变）保留不动。
- **标签页图标**：在 `<head>` 中、`#themeBoot` 脚本之前加入 `<link id="favicon" rel="icon" type="image/svg+xml">`，属性 `data-default`、`data-classic` 分别存放两个简化版的 data URI。`#themeBoot` 解析出主题后设置 `href`（`classic` 用绿色版，其余用蓝紫版），保证首帧就正确；`applyTheme` 每次切换（包括「跟随系统」随系统变化）时同步更新。
- **data URI 编码**：SVG 用单引号属性，`#` 写作 `%23`，`<` `>` 写作 `%3C` `%3E`，不做 base64。
- 不新增需要服务器提供的文件，`services/api/app.py` 和 `scripts/publish_cloud.py` 不变。
- 保持 CRLF 换行。

## iOS App 图标

- 新增 `apps/ios/AppIcon.svg`：上表中的 iOS 版，是 App 图标的源文件。
- 新增 `scripts/render_app_icon.cjs`：用 Playwright 和无头 Chromium（与浏览器测试一样读取 `PLAYWRIGHT_MODULE`、`CHROME_PATH` 环境变量）把 `AppIcon.svg` 截成 1024×1024 的 PNG，写入 `apps/ios/Working996/Assets.xcassets/AppIcon.appiconset/AppIcon.png`。Chromium 截图本身是不带透明通道的 RGB PNG（color type 2），符合 App 图标要求。
- `apps/ios/create_project.py`：删除用 Pillow 画「WA」的代码和 `PIL` 导入，只写 `Contents.json`。如果 `AppIcon.png` 不存在，打印一行提示，告诉使用者运行 `scripts/render_app_icon.cjs`。
- 新图标在 Xcode 重新编译安装后才会出现在手机上。服务器上供下载的 `WorkAnywhere-iOS.zip` 不在本次范围内。

## 测试

- 新增 `scripts/test_mobile_logo.cjs`（写法同 `test_mobile_theme.cjs`）：
  - 侧栏 `.brand` 和空白页 `.empty` 的 `::before` 文字为空，`background-image` 是 SVG data URI；
  - 默认主题用蓝紫版，切到 `classic` 后两处都换成绿色版，切回后恢复；
  - `#favicon` 首次加载即存在且为蓝紫版；切到 `classic` 变绿色版；`auto` 模式下随 `prefers-color-scheme` 切换仍为蓝紫版；
  - 无页面错误。
- 现有浏览器测试和 Python 测试全部通过。
- 新增 `scripts/test_app_icon.py`（只用标准库读 PNG 头）：`AppIcon.png` 为 1024×1024、8 位、color type 2；`Contents.json` 引用它。
- 截图自查：三套主题 × 1440×900 与 390×844，看侧栏标识、空白页标识和深色主题下的描边。

## 上线

网页只发布 `index.html`（`scripts/publish_cloud.py --deploy`），发布前与用户确认；bridge 不重启。

logo 改动基于已提交的主题改版（14e0b33）。CLI 模式简化和侧栏项目折叠（见同日的两份设计）也在改 `index.html` 的侧栏；实现时以最新 main 为准，只改标识相关的规则、`<head>` 和 `applyTheme`，不动侧栏其余结构。
