# 新 logo「开口轨道」— 设计

日期：2026-12-05　范围：`apps/mobile/index.html`、iOS App 图标及相关脚本和测试；bridge 和云端 API 不变。

## 目标

现在的标识只是渐变方块里的字母「W」（网页）和深绿方块里的「WA」（iOS），没有表达产品含义，网页也没有标签页图标。换成一个能体现「Work Anywhere：随时随地遥控电脑写代码」的图形标识，并统一用到网页和 iOS App。

本设计取代 `2026-12-05-theme-redesign-design.md` 中「品牌标识仍为现有的 W，只改颜色」一条。

## 图形

**开口轨道**：一条不封口的圆形轨道，缺口在右上方，缺口里有一颗卫星圆点；轨道中间是终端提示符 `>_`。轨道和卫星代表「信号到得了任何地方」，`>_` 代表「写代码」。

第一版是「光标星球」：一个实心星球，镂空出竖向经线椭圆和 `>_`。实现后放进真实页面一看，用户觉得不好看（经线把圆切成三瓣，像硬币）。之后用户从六个备选里选了现在这一版，备选的预览是 `.superpowers/brainstorm/logo-v2/options.png`。

和用户确定的三条原则：

- **简单**：只有一种颜色，没有立体渐变、柔光和经纬网格。
- **没有底板**：网页上不放背景色、圆角方块或阴影。带底色的方块在换主题时显得突兀。
- **颜色跟着主题走**：网页上用主题的文字渐变 `--text-gradient` 上色，和侧栏「Anywhere」文字同一套颜色。Gemini 浅色和深色是 `linear-gradient(74deg,#4285f4,#9b72cb 35%,#d96570 70%)`，经典绿是 `linear-gradient(90deg,#1e7150,#2fa574)`。

形状源码（viewBox `0 0 100 100`；白色部分是形状，其余透明）：

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <g fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round">
    <path d="M91.67 44.72A42 42 0 1 1 55.28 8.33" stroke-width="7"/>
    <path d="M35 36 48 50 35 64" stroke-width="9.5"/>
  </g>
  <circle cx="79.7" cy="20.3" r="6.5" fill="#fff"/>
  <rect x="52" y="58" width="16" height="8.5" rx="4.25" fill="#fff"/>
</svg>
```

轨道的参数：
- 半径 42，线宽 7。
- 缺口以右上 45° 方向为中心，两端圆头之间留出 66°。
- 卫星在 45° 方向的轨道线上，半径 6.5。

### 版本

| 版本 | 用途 | 做法 |
|---|---|---|
| 网页标识 | 侧栏 30 px、空白页 52 px | 上面的形状作为 CSS `mask`，用 `var(--text-gradient)` 填色，所有主题共用一个形状 |
| 标签页·Gemini | 浏览器标签页图标（Gemini 浅色 / 深色 / 跟随系统） | 加粗版，16 px 下更清楚：轨道半径 40、线宽 10（`M89.63 44.55A40 40 0 1 1 55.45 10.37`），缺口 60°；卫星 `cx=78.28 cy=21.72 r=8.5`；提示符 `<path d="M34 35 47 50 34 65" stroke-width="11"/>` 加 `<rect x="52" y="59" width="17" height="10" rx="5"/>`。形状放在 mask 里，用 SVG 线性渐变填一个满版方块：渐变方向 `x1=0 y1=.64 x2=1 y2=.36`（近似 CSS 的 74deg），色标 `0 #4285f4 / .35 #9b72cb / .7 #d96570` |
| 标签页·经典绿 | 浏览器标签页图标（经典绿） | 同上的形状，水平渐变 `#1e7150 → #2fa574` |
| iOS | App 图标 | 满版渐变底（左上到右下：`0 #4285f4 / .55 #9b72cb / 1 #d96570`），白色形状（网页同款）缩放到 62% 居中；不带圆角，由系统裁切 |

SVG 里一律不出现 `%` 字符，因为 `%` 放进 data URI 会被当成转义符。

预览图（不提交）：
- `.superpowers/brainstorm/logo-v2/options.png`：六个备选。
- `.superpowers/brainstorm/logo-v2/shots/`：真实页面截图，以及标签页和 iOS 图标的效果。

## 网页（`apps/mobile/index.html`）

- **形状变量**：在 `:root` 新增 `--brand-mark: url("data:image/svg+xml,…")`，所有主题共用；颜色直接用各主题已有的 `--text-gradient`，不需要按主题定义 logo。
- **侧栏和空白页**：`.brand:before`（30 px）和 `.empty:before`（52 px）不再显示文字「W」，改为 `content:""`、`display:block`、`background:var(--text-gradient)`，以及 `-webkit-mask` 和 `mask` 都设为 `var(--brand-mark) center/contain no-repeat`。没有背景色、圆角和阴影；尺寸、间距和布局不变。
- **清理**：`--brand-gradient` 和 `--brand-shadow` 只被这两处使用，改完后从所有主题块里删除（`:root`、Gemini 深色、经典绿）。
- **标签页图标**：在 `<head>` 中、`#themeBoot` 脚本之前加入 `<link id="favicon" rel="icon" type="image/svg+xml">`，属性 `data-default`、`data-classic` 分别存放两个标签页版的 data URI。`#themeBoot` 解析出主题后设置 `href`（`classic` 用绿色版，其余用 Gemini 版），保证首帧就正确；`applyTheme` 每次切换（包括「跟随系统」随系统变化）时同步更新。
- **data URI 编码**：SVG 用单引号属性，`#` 写作 `%23`，`<` `>` 写作 `%3C` `%3E`，不做 base64。
- 不新增需要服务器提供的文件，`services/api/app.py` 和 `scripts/publish_cloud.py` 不变。
- 保持 CRLF 换行。

## iOS App 图标

- 新增 `apps/ios/AppIcon.svg`：上表中的 iOS 版，是 App 图标的源文件。
- 新增 `scripts/render_app_icon.cjs`：用 Playwright 和无头 Chromium（与浏览器测试一样读取 `PLAYWRIGHT_MODULE`、`CHROME_PATH` 环境变量）把 `AppIcon.svg` 截成 1024×1024 的 PNG，写入 `apps/ios/Working996/Assets.xcassets/AppIcon.appiconset/AppIcon.png`。Chromium 截图本身是不带透明通道的 RGB PNG（color type 2），符合 App 图标要求。
- `apps/ios/create_project.py`：删除用 Pillow 画「WA」的代码和 `PIL` 导入，只写 `Contents.json`。如果 `AppIcon.png` 不存在，打印一行提示，告诉使用者运行 `scripts/render_app_icon.cjs`。不要在 217 上运行这个脚本做验证：仓库里的工程文件是 Windows 生成的 CRLF 换行，在 Linux 上重新生成会产生只有换行差异的改动。
- 新图标在 Xcode 重新编译安装后才会出现在手机上。服务器上供下载的 `WorkAnywhere-iOS.zip` 不在本次范围内。

## 测试

- 新增 `scripts/test_mobile_logo.cjs`（写法同 `test_mobile_theme.cjs`）：
  - 侧栏 `.brand` 和空白页 `.empty` 的 `::before` 文字为空，`mask-image` 是 SVG data URI，`background-image` 是线性渐变，背景色透明，没有阴影；尺寸为 30 px 和 52 px；
  - Gemini 浅色和深色的渐变以 `#4285f4` 开头，切到 `classic` 后变成以 `#1e7150` 开头的绿色渐变，切回后恢复；`--brand-gradient`、`--brand-shadow` 不再存在；
  - `#favicon` 首次加载即存在且为 Gemini 版；切到 `classic` 变绿色版，刷新后仍是绿色版；`auto` 模式下随 `prefers-color-scheme` 切换始终是 Gemini 版；
  - 无页面错误。
- 新增 `scripts/test_app_icon.py`（只用标准库读 PNG）：`AppIcon.png` 为 1024×1024、8 位、color type 2，左上角是渐变起始色 `#4285f4`；`Contents.json` 引用它。
- 现有浏览器测试和 Python 测试全部通过。
- 截图自查：三套主题 × 1440×900 与 390×844，看侧栏标识和空白页标识的颜色是否与「Anywhere」文字一致、没有底色方块。

## 上线

网页只发布 `index.html`（`scripts/publish_cloud.py --deploy`），发布前与用户确认；bridge 不重启。

logo 改动基于已提交的主题改版（14e0b33）。CLI 模式简化和侧栏项目折叠（见同日的设计）也在改 `index.html` 的侧栏；实现时以最新 main 为准，只改标识相关的规则、`<head>` 和 `applyTheme`，不动侧栏其余结构。
