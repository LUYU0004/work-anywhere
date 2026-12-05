# 新 logo「光标星球」— 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把网页侧栏、空白页的字母「W」和 iOS 的「WA」换成「光标星球」logo；网页 logo 跟着主题变色，并加上随主题切换的标签页图标。

**Architecture:** 网页仍是单文件。logo 的形状以 SVG data URI 写进 `:root` 的 `--brand-mark`，两处 `::before` 用它做 CSS `mask`，再用主题已有的 `--text-gradient` 填色，所以换主题时自动变色。网页里没有底板。标签页图标是 `<head>` 里的 `<link id="favicon">`，由首帧前的 `#themeBoot` 和切换时的 `applyTheme` 设置。iOS 图标以 `apps/ios/AppIcon.svg` 为源文件（渐变底 + 白色星球），用无头 Chromium 渲染成 1024 px PNG；`create_project.py` 不再用 Pillow 画图。

**Tech Stack:** 原生 HTML/CSS/JS；Playwright 浏览器测试；Python 标准库 `unittest`。

**设计文档:** `docs/superpowers/specs/2026-12-05-logo-redesign-design.md`

> **执行后的改动：** 4 个任务按本计划完成后（到 58188ef），用户在真实页面里看了觉得「光标星球」不好看，改选「开口轨道」。实现结构不变：`--brand-mark` 遮罩、主题渐变、`#favicon` 切换、AppIcon.svg 渲染、测试都沿用。变的只是四个 SVG，也就是网页标识、两个标签页图标和 `apps/ios/AppIcon.svg`，以及 `AppIcon.png`。最终的形状以设计文档为准；下文代码里的星球 SVG 只是执行时的历史记录。

## Global Constraints

- 在仓库根目录 `/home/jghuang/work-anywhere` 执行所有命令。
- 浏览器测试和渲染脚本需要两个环境变量（每个新终端都先执行）：
  `export PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright CHROME_PATH=$HOME/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome`
- Python 用 `/home/jghuang/anaconda3/bin/python3`。
- `apps/mobile/index.html` 保持 CRLF 换行；下面的修改脚本按字节读写，新增的行用 `\r\n`。
- 主题设置值不变：`gemini-light`（默认）、`gemini-dark`、`auto`、`classic`。
- 网页上的 logo 只有形状 + `var(--text-gradient)` 填色：不要背景色、圆角、阴影，也不要按主题单独定义 logo 颜色（用户明确要求：简单、没有底板、颜色跟着主题走）。
- 只改本计划列出的文件；`services/api/app.py`、`scripts/publish_cloud.py`、bridge 都不动。
- 工作区里可能有别的会话未提交的改动：每次提交只 `git add` 本任务列出的文件，不要用 `git add -A`、`git commit -a` 或 `git stash`。
- 开始 Task 1 前运行 `git status --short apps/mobile/index.html`：如果有输出（别人未提交的改动），停下来问用户。
- 不发布上线。发布由用户确认后另行操作。

## 文件

- Modify: `apps/mobile/index.html` — `:root` 的 `--brand-mark`、删除旧的 `--brand-gradient`/`--brand-shadow`、`.brand:before`、`.empty:before`、`<head>` 的 favicon 和 `#themeBoot`、`applyTheme`。
- Create: `scripts/test_mobile_logo.cjs` — 网页 logo 与标签页图标的浏览器测试。
- Create: `apps/ios/AppIcon.svg` — iOS App 图标源文件。
- Create: `scripts/render_app_icon.cjs` — 把 `AppIcon.svg` 渲染成 PNG。
- Modify: `apps/ios/create_project.py` — 删除 Pillow 画图，只写 `Contents.json`。
- Modify: `apps/ios/Working996/Assets.xcassets/AppIcon.appiconset/AppIcon.png` — 重新渲染。
- Create: `scripts/test_app_icon.py` — 检查 PNG 尺寸、格式和内容。
- Modify: `docs/DEVELOPMENT-217.md` — 追加本次改动记录。

---

### Task 1: 侧栏和空白页换成跟随主题变色的新 logo

**Files:**
- Create: `scripts/test_mobile_logo.cjs`
- Modify: `apps/mobile/index.html`（第 22、35、48 行的主题变量；第 62 行 `.brand:before`；第 133 行 `.empty:before`）

**Interfaces:**
- Produces: CSS 变量 `--brand-mark`（`url("data:image/svg+xml,…")`），只在 `:root` 定义；`--brand-gradient`、`--brand-shadow` 从所有主题块删除。
- Produces: `scripts/test_mobile_logo.cjs`，其中的 `GEMINI='rgb(66, 133, 244)'`、`CLASSIC='rgb(30, 113, 80)'`（两套 `--text-gradient` 的起始色，浏览器计算样式里的写法）以及 `choose`、`expectLogo` 两个辅助函数供 Task 2 使用。

- [ ] **Step 1: 写失败的测试**

创建 `scripts/test_mobile_logo.cjs`：

```js
const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// The brand mark is the cursor-planet silhouette painted with the theme's text gradient, so it changes colour with the theme.
const GEMINI='rgb(66, 133, 244)',CLASSIC='rgb(30, 113, 80)';
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:800}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
 await page.route('**/*',async route=>{
 const path=new URL(route.request().url()).pathname;
 if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
 if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
 if(path==='/api/codex/projects')return route.fulfill({json:{projects:[{id:'p',name:'Project',threads:[{id:'11111111-1111-1111-1111-111111111111',title:'First',status:{type:'idle'}}]}]}});
 return route.fulfill({json:{}});
 });
 const mark=selector=>page.evaluate(selector=>{const s=getComputedStyle(document.querySelector(selector),'::before');return {content:s.content,image:s.backgroundImage,colour:s.backgroundColor,shadow:s.boxShadow,mask:s.maskImage||s.webkitMaskImage,width:s.width,height:s.height}},selector);
 const token=name=>page.evaluate(name=>getComputedStyle(document.documentElement).getPropertyValue(name).trim(),name);
 const choose=async value=>{await page.click('#settingsButton');await page.locator(`#settingsDialog input[name="theme"][value="${value}"]`).check();await page.click('#settingsClose');};
 const expectLogo=async(colour,label)=>{
  for(const selector of ['.brand','#empty']){
   const m=await mark(selector);
   assert.equal(m.content,'""',`${label}: ${selector} no longer shows the letter W`);
   assert.ok(m.mask.startsWith('url("data:image/svg+xml'),`${label}: ${selector} is cut to the planet shape`);
   assert.ok(m.image.startsWith('linear-gradient(')&&m.image.includes(colour),`${label}: ${selector} is painted with the theme gradient`);
   assert.equal(m.colour,'rgba(0, 0, 0, 0)',`${label}: ${selector} has no background tile`);
   assert.equal(m.shadow,'none',`${label}: ${selector} has no tile shadow`);
  }
 };

 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 await expectLogo(GEMINI,'gemini-light');
 assert.deepEqual([(await mark('.brand')).width,(await mark('.brand')).height],['30px','30px']);
 assert.deepEqual([(await mark('#empty')).width,(await mark('#empty')).height],['52px','52px']);
 assert.equal(await token('--brand-gradient'),'','the old W gradient is gone');
 assert.equal(await token('--brand-shadow'),'','the old W shadow is gone');

 await choose('gemini-dark');
 await expectLogo(GEMINI,'gemini-dark');
 await choose('classic');
 await expectLogo(CLASSIC,'classic');
 await choose('gemini-light');
 await expectLogo(GEMINI,'back to gemini-light');
 assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `node scripts/test_mobile_logo.cjs`
Expected: 退出码 1，输出 `AssertionError [ERR_ASSERTION]: gemini-light: .brand no longer shows the letter W`，`actual: '"W"'`。

- [ ] **Step 3: 修改样式**

保存为会话临时目录里的 `logo_css.py`（不要放进仓库），在仓库根目录运行 `/home/jghuang/anaconda3/bin/python3 <临时目录>/logo_css.py`：

```python
from pathlib import Path

# The cursor-planet silhouette. It is only a shape: CSS paints it with the theme's --text-gradient.
MARK = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Cdefs%3E%3Cmask id='k' maskUnits='userSpaceOnUse' x='0' y='0' width='100' height='100'%3E%3Crect width='100' height='100' fill='%23fff'/%3E%3Cellipse cx='50' cy='50' rx='29' ry='46' fill='none' stroke='%23000' stroke-width='4'/%3E%3Cpath d='M36 37 48 50 36 63' fill='none' stroke='%23000' stroke-width='8.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3Crect x='51' y='58' width='15' height='7.5' rx='3.75' fill='%23000'/%3E%3C/mask%3E%3C/defs%3E%3Ccircle cx='50' cy='50' r='46' fill='%23fff' mask='url(%23k)'/%3E%3C/svg%3E"

path = Path('apps/mobile/index.html')
text = path.read_bytes().decode('utf-8')


def replace(old, new):
    global text
    assert text.count(old) == 1, ('expected exactly one match', old[:80])
    text = text.replace(old, new)


# :root: the shape replaces the old W gradient and shadow (Gemini dark and classic inherit it)
replace('--brand-gradient:linear-gradient(135deg,#4285f4,#9b72cb 55%,#d96570);--brand-shadow:0 4px 14px #4285f433;',
        '--brand-mark:url("' + MARK + '");')
# Gemini dark and classic only overrode the old gradient/shadow
replace('--brand-shadow:0 4px 14px #00000066;', '')
replace('--brand-gradient:linear-gradient(135deg,#2fa574,#16603f);--brand-shadow:0 4px 12px #1e715040;', '')
replace('.brand:before{content:"W";display:grid;place-items:center;flex:none;width:30px;height:30px;margin-right:10px;border-radius:9px;background:var(--brand-gradient);color:#fff;font-size:16px;font-weight:800;letter-spacing:0;box-shadow:var(--brand-shadow),inset 0 1px 0 #ffffff40}',
        '.brand:before{content:"";display:block;flex:none;width:30px;height:30px;margin-right:10px;background:var(--text-gradient);-webkit-mask:var(--brand-mark) center/contain no-repeat;mask:var(--brand-mark) center/contain no-repeat}')
replace('.empty:before{content:"W";display:grid;place-items:center;flex:none;width:52px;height:52px;margin:0 auto 20px;border-radius:16px;background:var(--brand-gradient);color:#fff;font-size:26px;font-weight:800;letter-spacing:0;box-shadow:var(--brand-shadow),inset 0 1px 0 #ffffff40}',
        '.empty:before{content:"";display:block;width:52px;height:52px;margin:0 auto 20px;background:var(--text-gradient);-webkit-mask:var(--brand-mark) center/contain no-repeat;mask:var(--brand-mark) center/contain no-repeat}')
path.write_bytes(text.encode('utf-8'))
print('updated', path)
```

Expected: 输出 `updated apps/mobile/index.html`；任何 `AssertionError` 说明文件和计划不一致，停下来报告。

- [ ] **Step 4: 运行测试，确认通过**

Run: `node scripts/test_mobile_logo.cjs && node scripts/test_mobile_theme.cjs && echo PASS`
Expected: `PASS`

Run: `/home/jghuang/anaconda3/bin/python3 -c "s=open('apps/mobile/index.html','rb').read();print(s.count(b'\n')==s.count(b'\r\n'))"`
Expected: `True`（仍全部是 CRLF）

- [ ] **Step 5: 提交**

```bash
git add apps/mobile/index.html scripts/test_mobile_logo.cjs
git commit -m "Show the cursor-planet logo in the theme gradient"
```

---

### Task 2: 随主题切换的标签页图标

**Files:**
- Modify: `apps/mobile/index.html`（`<head>` 里 `#themeBoot` 之前插入一行；`#themeBoot` 末尾；`applyTheme` 中 `meta[name="theme-color"]` 那一行之后）
- Modify: `scripts/test_mobile_logo.cjs`

**Interfaces:**
- Consumes: Task 1 的 `scripts/test_mobile_logo.cjs`（`GEMINI`、`CLASSIC`、`choose`、`expectLogo`）。
- Produces: `<link id="favicon" rel="icon" type="image/svg+xml" href="…" data-default="…" data-classic="…">`；`#themeBoot` 和 `applyTheme(setting, save)` 都按「`classic` 用 `data-classic`，其余用 `data-default`」设置它的 `href`。Gemini 版的 data URI 含 `4285f4`，绿色版含 `1e7150`。

- [ ] **Step 1: 写失败的测试**

在 `scripts/test_mobile_logo.cjs` 里做三处修改。

在 ` const choose=…` 这一行之前加一行：

```js
 const favicon=()=>page.evaluate(()=>document.getElementById('favicon')?.href||'');
```

把

```js
 await expectLogo(GEMINI,'gemini-light');
 assert.deepEqual([(await mark('.brand')).width,(await mark('.brand')).height],['30px','30px']);
```

改成

```js
 await expectLogo(GEMINI,'gemini-light');
 assert.ok((await favicon()).startsWith('data:image/svg+xml'),'the page has an SVG tab icon');
 assert.ok((await favicon()).includes('4285f4'),'the tab icon starts with the Gemini gradient');
 assert.deepEqual([(await mark('.brand')).width,(await mark('.brand')).height],['30px','30px']);
```

把

```js
 await choose('classic');
 await expectLogo(CLASSIC,'classic');
```

改成

```js
 await choose('classic');
 await expectLogo(CLASSIC,'classic');
 assert.ok((await favicon()).includes('1e7150'),'the tab icon turns green with the classic theme');
 await page.reload();await page.waitForSelector('.project summary');
 assert.ok((await favicon()).includes('1e7150'),'a reload in classic starts with the green tab icon');
 await page.emulateMedia({colorScheme:'dark'});
 await choose('auto');
 assert.ok((await favicon()).includes('4285f4'),'auto mode uses the Gemini tab icon');
 await page.emulateMedia({colorScheme:'light'});
 await page.waitForFunction(()=>document.documentElement.dataset.theme==='gemini-light');
 assert.ok((await favicon()).includes('4285f4'),'and keeps it when the system turns light');
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `node scripts/test_mobile_logo.cjs`
Expected: 退出码 1，输出 `AssertionError [ERR_ASSERTION]: the page has an SVG tab icon`。

- [ ] **Step 3: 加入标签页图标**

保存为会话临时目录里的 `logo_favicon.py`，在仓库根目录运行 `/home/jghuang/anaconda3/bin/python3 <临时目录>/logo_favicon.py`：

```python
from pathlib import Path

# Tab icons: the planet without the meridian ellipse, in each theme's gradient.
TAB_GEMINI = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Cdefs%3E%3ClinearGradient id='g' x1='0' y1='.64' x2='1' y2='.36'%3E%3Cstop offset='0' stop-color='%234285f4'/%3E%3Cstop offset='.35' stop-color='%239b72cb'/%3E%3Cstop offset='.7' stop-color='%23d96570'/%3E%3C/linearGradient%3E%3Cmask id='k' maskUnits='userSpaceOnUse' x='0' y='0' width='100' height='100'%3E%3Crect width='100' height='100' fill='%23fff'/%3E%3Cpath d='M32 34 47 50 32 66' fill='none' stroke='%23000' stroke-width='10' stroke-linecap='round' stroke-linejoin='round'/%3E%3Crect x='52' y='60' width='19' height='9' rx='4.5' fill='%23000'/%3E%3C/mask%3E%3C/defs%3E%3Ccircle cx='50' cy='50' r='48' fill='url(%23g)' mask='url(%23k)'/%3E%3C/svg%3E"
TAB_CLASSIC = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Cdefs%3E%3ClinearGradient id='g' x1='0' y1='0' x2='1' y2='0'%3E%3Cstop offset='0' stop-color='%231e7150'/%3E%3Cstop offset='1' stop-color='%232fa574'/%3E%3C/linearGradient%3E%3Cmask id='k' maskUnits='userSpaceOnUse' x='0' y='0' width='100' height='100'%3E%3Crect width='100' height='100' fill='%23fff'/%3E%3Cpath d='M32 34 47 50 32 66' fill='none' stroke='%23000' stroke-width='10' stroke-linecap='round' stroke-linejoin='round'/%3E%3Crect x='52' y='60' width='19' height='9' rx='4.5' fill='%23000'/%3E%3C/mask%3E%3C/defs%3E%3Ccircle cx='50' cy='50' r='48' fill='url(%23g)' mask='url(%23k)'/%3E%3C/svg%3E"

path = Path('apps/mobile/index.html')
text = path.read_bytes().decode('utf-8')


def replace(old, new):
    global text
    assert text.count(old) == 1, ('expected exactly one match', old[:80])
    text = text.replace(old, new)


link = ('<link id="favicon" rel="icon" type="image/svg+xml" href="' + TAB_GEMINI +
        '" data-default="' + TAB_GEMINI + '" data-classic="' + TAB_CLASSIC + '">')
# its own line before the theme boot script, so the script can find it before the first paint
replace('  <script id="themeBoot">', '  ' + link + '\r\n  <script id="themeBoot">')
replace("if(m)m.content={'gemini-light':'#f0f4f9','gemini-dark':'#1e1f20',classic:'#f7f8f5'}[t]})()</script>",
        "if(m)m.content={'gemini-light':'#f0f4f9','gemini-dark':'#1e1f20',classic:'#f7f8f5'}[t];"
        "var f=document.getElementById('favicon');if(f)f.href=t==='classic'?f.dataset.classic:f.dataset.default})()</script>")
replace("""    document.querySelector('meta[name="theme-color"]')?.setAttribute('content',themeColors[theme]);\r\n""",
        """    document.querySelector('meta[name="theme-color"]')?.setAttribute('content',themeColors[theme]);\r\n"""
        """    const favicon=$('favicon');if(favicon)favicon.href=theme==='classic'?favicon.dataset.classic:favicon.dataset.default;\r\n""")
path.write_bytes(text.encode('utf-8'))
print('updated', path)
```

Expected: 输出 `updated apps/mobile/index.html`。

- [ ] **Step 4: 运行测试，确认通过**

Run: `node scripts/test_mobile_logo.cjs && node scripts/test_mobile_theme.cjs && echo PASS`
Expected: `PASS`

Run: `/home/jghuang/anaconda3/bin/python3 -c "s=open('apps/mobile/index.html','rb').read();print(s.count(b'\n')==s.count(b'\r\n'))"`
Expected: `True`

- [ ] **Step 5: 提交**

```bash
git add apps/mobile/index.html scripts/test_mobile_logo.cjs
git commit -m "Add a tab icon that follows the colour theme"
```

---

### Task 3: iOS App 图标

**Files:**
- Create: `scripts/test_app_icon.py`
- Create: `apps/ios/AppIcon.svg`
- Create: `scripts/render_app_icon.cjs`
- Modify: `apps/ios/create_project.py:1`（文档字符串）、`:7`（删除 Pillow 导入）、`:135-143`（删除画图）
- Modify: `apps/ios/Working996/Assets.xcassets/AppIcon.appiconset/AppIcon.png`

**Interfaces:**
- Produces: `node scripts/render_app_icon.cjs [source.svg] [target.png]`，默认把 `apps/ios/AppIcon.svg` 渲染到 `apps/ios/Working996/Assets.xcassets/AppIcon.appiconset/AppIcon.png`。

- [ ] **Step 1: 写失败的测试**

创建 `scripts/test_app_icon.py`：

```python
import json
from pathlib import Path
import struct
import unittest
import zlib

ICONSET = Path(__file__).resolve().parents[1] / 'apps/ios/Working996/Assets.xcassets/AppIcon.appiconset'


def png_header_and_first_pixel(data):
    """Return (width, height, bit depth, colour type, first RGB pixel) using only the standard library."""
    assert data[:8] == b'\x89PNG\r\n\x1a\n', 'not a PNG'
    width, height, depth, colour = struct.unpack('>IIBB', data[16:26])
    position, compressed = 8, b''
    while position < len(data):
        length, kind = struct.unpack('>I4s', data[position:position + 8])
        if kind == b'IDAT':
            compressed += data[position + 8:position + 8 + length]
        position += 12 + length
    raw = zlib.decompress(compressed)
    # Byte 0 is the first row's filter type. For the first pixel of the first row every
    # PNG filter predicts zero, so bytes 1-3 are the pixel itself.
    return width, height, depth, colour, tuple(raw[1:4])


class AppIconTests(unittest.TestCase):
    def test_icon_is_an_opaque_1024_png_listed_in_the_catalog(self):
        width, height, depth, colour, _ = png_header_and_first_pixel((ICONSET / 'AppIcon.png').read_bytes())
        self.assertEqual((width, height, depth, colour), (1024, 1024, 8, 2), 'iOS wants 1024x1024 RGB without alpha')
        images = json.loads((ICONSET / 'Contents.json').read_text(encoding='utf-8'))['images']
        self.assertEqual([image['filename'] for image in images], ['AppIcon.png'])

    def test_icon_is_the_full_bleed_brand_gradient_not_the_old_letters(self):
        *_, corner = png_header_and_first_pixel((ICONSET / 'AppIcon.png').read_bytes())
        # The gradient starts at #4285f4 in the top-left corner; the old icon had a light margin there.
        for channel, expected in zip(corner, (0x42, 0x85, 0xf4)):
            self.assertLessEqual(abs(channel - expected), 12, f'corner {corner} should be the gradient start #4285f4')


if __name__ == '__main__':
    unittest.main()
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `/home/jghuang/anaconda3/bin/python3 -m unittest scripts/test_app_icon.py -v`
Expected: `test_icon_is_an_opaque_1024_png_listed_in_the_catalog ... ok`，`test_icon_is_the_full_bleed_brand_gradient_not_the_old_letters ... FAIL`（`corner (247, 248, 245)`）。

- [ ] **Step 3: 创建图标源文件**

创建 `apps/ios/AppIcon.svg`，内容如下（满版渐变底 + 白色星球，圆角由 iOS 裁切）：

```svg
<svg xmlns='http://www.w3.org/2000/svg' width='1024' height='1024' viewBox='0 0 100 100'>
<defs>
<linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>
<stop offset='0' stop-color='#4285f4'/>
<stop offset='.55' stop-color='#9b72cb'/>
<stop offset='1' stop-color='#d96570'/>
</linearGradient>
<mask id='k' maskUnits='userSpaceOnUse' x='0' y='0' width='100' height='100'>
<rect width='100' height='100' fill='#fff'/>
<ellipse cx='50' cy='50' rx='29' ry='46' fill='none' stroke='#000' stroke-width='4'/>
<path d='M36 37 48 50 36 63' fill='none' stroke='#000' stroke-width='8.5' stroke-linecap='round' stroke-linejoin='round'/>
<rect x='51' y='58' width='15' height='7.5' rx='3.75' fill='#000'/>
</mask>
</defs>
<rect width='100' height='100' fill='url(#g)'/>
<g transform='translate(50 50) scale(.62) translate(-50 -50)'>
<circle cx='50' cy='50' r='46' fill='#fff' mask='url(#k)'/>
</g>
</svg>
```

- [ ] **Step 4: 创建渲染脚本**

创建 `scripts/render_app_icon.cjs`：

```js
const fs=require('fs'),path=require('path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// Renders apps/ios/AppIcon.svg to the 1024×1024 opaque PNG that the Xcode asset catalog uses.
const root=path.resolve(__dirname,'..');
const source=process.argv[2]||path.join(root,'apps/ios/AppIcon.svg');
const target=process.argv[3]||path.join(root,'apps/ios/Working996/Assets.xcassets/AppIcon.appiconset/AppIcon.png');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1024,height:1024},deviceScaleFactor:1});
  await page.setContent('<!doctype html><style>html,body{margin:0;background:#000}svg{display:block;width:1024px;height:1024px}</style>'+fs.readFileSync(source,'utf8'));
  await page.screenshot({path:target,clip:{x:0,y:0,width:1024,height:1024}});
  console.log('Wrote '+target);
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
```

- [ ] **Step 5: 让 `create_project.py` 不再画图**

在 `apps/ios/create_project.py` 中：

第 1 行的文档字符串改为 `"""Regenerate the dependency-free Work Anywhere Xcode project; the icon comes from scripts/render_app_icon.cjs."""`。

删除第 7 行 `from PIL import Image, ImageDraw, ImageFont` 以及它后面的那一个空行。

把

```python
image = Image.new("RGB", (1024, 1024), (247, 248, 245))
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((92, 92, 932, 932), radius=210, fill=(46, 60, 52))
font_paths = (Path("C:/Windows/Fonts/segoeuib.ttf"),
              Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"))
font_path = next((path for path in font_paths if path.exists()), None)
font = ImageFont.truetype(str(font_path), 300) if font_path else ImageFont.load_default()
draw.text((512, 505), "WA", font=font, anchor="mm", fill=(255, 255, 255))
image.save(icon_dir / "AppIcon.png")
```

替换为

```python
if not (icon_dir / "AppIcon.png").is_file():
    print("AppIcon.png is missing: run `node scripts/render_app_icon.cjs` to draw it from apps/ios/AppIcon.svg")
```

- [ ] **Step 6: 渲染图标，确认测试通过**

Run: `node scripts/render_app_icon.cjs`
Expected: `Wrote /home/jghuang/work-anywhere/apps/ios/Working996/Assets.xcassets/AppIcon.appiconset/AppIcon.png`

Run: `/home/jghuang/anaconda3/bin/python3 -m unittest scripts/test_app_icon.py -v`
Expected: 两项都是 `ok`。

Run: `/home/jghuang/anaconda3/bin/python3 -c "import ast;ast.parse(open('apps/ios/create_project.py').read());print('ok')" && grep -c -E '^(from|import) PIL' apps/ios/create_project.py`
Expected: `ok`，然后 `0`。

不要在 217 上运行 `create_project.py` 本身：仓库里的工程文件是 Windows 生成的 CRLF 换行，在 Linux 上重新生成会把 4 个文件全部改成 LF，产生无意义的差异。

用 Read 工具打开 `apps/ios/Working996/Assets.xcassets/AppIcon.appiconset/AppIcon.png` 看一眼：满版蓝紫粉渐变底（左上蓝、右下粉），中间是白色星球，星球上镂空出竖向椭圆和 `>_`。

- [ ] **Step 7: 提交**

```bash
git add scripts/test_app_icon.py apps/ios/AppIcon.svg scripts/render_app_icon.cjs apps/ios/create_project.py apps/ios/Working996/Assets.xcassets/AppIcon.appiconset/AppIcon.png
git commit -m "Draw the iOS app icon from the cursor-planet SVG"
```

---

### Task 4: 全量回归、截图自查和开发记录

**Files:**
- Modify: `docs/DEVELOPMENT-217.md`（文末追加）

- [ ] **Step 1: 跑全部测试**

Run: `/home/jghuang/anaconda3/bin/python3 -m unittest discover -s scripts -p 'test_*.py' 2>&1 | tail -3`
Expected: 最后一行 `OK`。如有失败，照实记录输出并停下来报告；不要用 `git stash` 或 `git checkout` 去对比（工作区里可能有别的会话未提交的改动），也不要顺手修与本计划无关的测试。

Run: `for t in scripts/test_*.cjs; do node "$t" >/dev/null 2>&1 && echo "PASS $t" || echo "FAIL $t"; done`
Expected: 每行都是 `PASS`。

- [ ] **Step 2: 截图自查**

把下面的脚本保存为会话临时目录里的 `shot_logo.cjs`（不放进仓库），在仓库根目录运行 `node <临时目录>/shot_logo.cjs <临时目录>`：

```js
const fs=require('fs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE);
// Screenshots of the brand mark in every theme, desktop and phone, for a visual check.
const out=process.argv[2]||'.';
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
 try{
  for(const [w,h] of [[1440,900],[390,844]])for(const theme of ['gemini-light','gemini-dark','classic']){
   const page=await browser.newPage({viewport:{width:w,height:h},deviceScaleFactor:2});
   await page.addInitScript(t=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-theme',t)},theme);
   await page.route('**/*',route=>{const path=new URL(route.request().url()).pathname;
    if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
    if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
    if(path==='/api/codex/projects')return route.fulfill({json:{projects:[{id:'p',name:'Project',threads:[{id:'11111111-1111-1111-1111-111111111111',title:'First',status:{type:'idle'}}]}]}});
    return route.fulfill({json:{}})});
   await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');await page.waitForTimeout(300);
   await page.screenshot({path:`${out}/logo-${theme}-${w}.png`});await page.close();
  }
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
```

用 Read 工具逐张查看 6 张截图，确认：
- 侧栏左上角是 30 px 的星球 logo，不再有字母 W；桌面版空白页中间是 52 px 的 logo；
- logo 的颜色和侧栏「Anywhere」文字一致：Gemini 浅色、深色是蓝紫粉渐变，经典绿是绿色渐变；
- 星球周围没有底色方块、圆角或阴影；
- 布局、间距和改动前一致。

- [ ] **Step 3: 追加开发记录**

在 `docs/DEVELOPMENT-217.md` 文末追加：

```markdown

## 2026-12-05 新 logo：光标星球

网页侧栏和空白页的字母「W」、iOS 的「WA」换成「光标星球」：一个实心星球，镂空出经线椭圆和终端提示符 `>_`。设计见 `docs/superpowers/specs/2026-12-05-logo-redesign-design.md`。

- 网页：形状以 SVG data URI 写在 `:root` 的 `--brand-mark`，用 CSS `mask` 裁出形状，再用主题的 `--text-gradient` 填色，所以和「Anywhere」文字同色、换主题自动变色；没有底板。新增随主题切换的标签页图标（`#favicon`，首帧前由 `#themeBoot` 设置，切换时由 `applyTheme` 更新）。不新增服务器文件，发布方式不变。
- iOS：图标源文件是 `apps/ios/AppIcon.svg`（渐变底 + 白色星球），用 `node scripts/render_app_icon.cjs` 渲染成 `AppIcon.png`；`create_project.py` 不再依赖 Pillow。新图标需要在 Xcode 重新编译安装后才会出现在手机上。
- 测试：新增 `scripts/test_mobile_logo.cjs`、`scripts/test_app_icon.py`。

部署要求：只发布 `apps/mobile/index.html`（`scripts/publish_cloud.py --deploy`），发布前与用户确认；bridge 不重启。
```

- [ ] **Step 4: 提交**

```bash
git add docs/DEVELOPMENT-217.md
git commit -m "Record the cursor-planet logo in the development log"
```
