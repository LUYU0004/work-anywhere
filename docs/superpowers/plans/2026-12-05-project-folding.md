# 项目收纳 — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 侧栏只直接列出最近活动的 5 个项目分组，其余放进底部默认收起的「更早的项目 · N」折叠组；Windows 桌面版和 217 命令行两种工作区都生效。

**Architecture:** 单文件页面 `apps/mobile/index.html`。把 `renderSidebar()` 里逐个项目建分组的循环拆成 `projectGroup(project)`，渲染时取前 5 个直接放入列表，其余交给 `olderProjectsGroup(groups)` 包进一个 `<details id="olderProjects">`。折叠组的展开状态存在页面变量 `olderProjectsOpen`。列表指纹加入项目的活动顺序，旧项目有新活动时侧栏会重绘。

**Tech Stack:** 原生 HTML/CSS/JS；Playwright 浏览器测试；设计文档 `docs/superpowers/specs/2026-12-05-project-folding-design.md`。

## Global Constraints

- 只改 `apps/mobile/index.html` 和 `scripts/*.cjs`；`services/` 下的桥接和云端 API 不改。
- 直接列出的项目数 `foldAfter = 5`；渲染出的分组多于 6 个（`foldAfter + 1`）时才出现折叠组。
- 折叠组标记：`<details id="olderProjects" class="project-fold">`，`<summary>` 文字逐字为「更早的项目 · N」（中间为空格、中点 `·`、空格）。
- 折叠组默认收起；只有用户点击会改变展开状态；页面重新加载后回到收起。
- 新增样式只使用主题已有变量（`--line`、`--muted`、`--surface-hover`），不写死颜色；手机上折叠组标题至少 44px 高。
- 现有浏览器测试不改且全部通过（基线 14 个全部 ok，现有测试最多 4 个项目，不会触发收纳）。
- `apps/mobile/index.html` 保持 CRLF 换行；每个任务提交前执行下面的「换行规范化」。

## 开始之前

1. 工作区里不能有别人未提交的同名文件改动：

   ```sh
   cd /home/jghuang/work-anywhere
   git status --short -- apps/mobile scripts/*.cjs
   ```

   输出必须为空。不为空就停下来，请用户先处理。

2. 浏览器测试环境（每个新终端都要设置）：

   ```sh
   export PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright
   export CHROME_PATH=/home/jghuang/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome
   ```

3. 全部浏览器测试：

   ```sh
   for t in scripts/test_*.cjs; do timeout 120 node "$t" >/dev/null 2>&1 && echo "ok   $t" || echo "FAIL $t"; done
   ```

4. 换行规范化（编辑工具可能写入 LF，每个任务提交前都运行一次）：

   ```sh
   /home/jghuang/anaconda3/bin/python3 - <<'EOF'
   from pathlib import Path
   p = Path('apps/mobile/index.html')
   p.write_bytes(p.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
   EOF
   ```

## 文件

- Modify: `apps/mobile/index.html` — 样式（约第 83–90 行、第 177 行手机媒体查询）、侧栏渲染（约第 894、908–938 行）、列表指纹（约第 1004 行）。
- Create: `scripts/test_mobile_project_fold.cjs` — 收纳行为，`codex` 与 `multi` 两种工作区。

---

### Task 1: 收纳更早的项目

**Files:**
- Create: `scripts/test_mobile_project_fold.cjs`
- Modify: `apps/mobile/index.html`

**Interfaces:**
- Produces（页面内全局函数和变量，供以后的 CLI 简化计划使用）：
  - `projectsByActivity(list: Project[]): Project[]` — 按 `latestActivity` 降序返回新数组，不改原数组。
  - `hasProjectGroup(project: Project): boolean` — 项目是否渲染分组：没有会话，或至少一个会话不在「正在运行」「已结束 · 未读」里。
  - `foldProjects(list: Project[]): {listed: Project[], older: Project[]}` — 折叠规则的唯一来源：按活动排序、过滤出有分组的项目；多于 `foldAfter + 1` 个时前 `foldAfter` 个为 `listed`，其余为 `older`，否则全部 `listed`。
  - `projectGroup(project: Project): HTMLDetailsElement | null` — 一个项目的 `<details class="project">` 分组；`hasProjectGroup` 为假时返回 `null`。
  - `olderProjectsGroup(groups: HTMLDetailsElement[]): HTMLDetailsElement` — `#olderProjects` 折叠组。
  - `foldAfter = 5`（常量）、`olderProjectsOpen: boolean`（页面变量）。

- [ ] **Step 1: 写失败的测试**

创建 `scripts/test_mobile_project_fold.cjs`：

```js
const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// Only the five most recently active project groups are listed; the rest wait in a collapsed
// "更早的项目 · N" group that keeps its open state across list updates and resets on reload.
const now=Math.floor(Date.now()/1000);
const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
// Project i has one idle task, last active i hours ago, so P1 is the most recent.
const project=(i,provider)=>({id:'p'+i,name:'P'+i,...(provider?{provider}:{}),threads:[{id:id(i),title:'Task '+i,status:{type:'idle'},updated_at:now-i*3600,...(provider?{provider}:{})}]});
const range=(from,to)=>Array.from({length:to-from+1},(_,k)=>from+k);
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
 try{
 let listing={projects:range(1,8).map(i=>project(i))};const errors=[];
 const openPage=async options=>{
  const page=await browser.newPage(options);page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
  await page.route('**/*',async route=>{
   const path=new URL(route.request().url()).pathname;
   if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   if(path==='/api/codex/projects')return route.fulfill({json:listing});
   if(path.includes('/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
   return route.fulfill({json:{status:'waiting'}});
  });
  return page;
 };
 let page=await openPage({viewport:{width:1280,height:900}});
 const topNames=()=>page.locator('#projects > details.project > summary .project-name').allTextContents();
 const olderNames=()=>page.locator('#olderProjects details.project > summary .project-name').allTextContents();
 const older=()=>page.locator('#olderProjects');
 const olderLabel=()=>page.locator('#olderProjects > summary').innerText();
 const olderOpen=()=>older().evaluate(e=>e.open);
 const groupIn=name=>page.locator('#olderProjects details.project').filter({has:page.locator('.project-name',{hasText:new RegExp('^'+name+'$')})});
 // Ask the page to reload the list, wait until it has the new data, then let the redraw settle.
 const sync=async(ready,arg)=>{await page.evaluate(()=>queueSync({projects:true}));await page.waitForFunction(ready,arg);await page.waitForTimeout(150)};

 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 assert.equal(await older().count(),1,'more than six project groups fold the older ones');
 assert.deepEqual(await topNames(),['P1','P2','P3','P4','P5'],'the five most recently active projects stay listed');
 assert.equal(await olderLabel(),'更早的项目 · 3');
 assert.deepEqual(await olderNames(),['P6','P7','P8']);
 assert.equal(await olderOpen(),false,'the older group starts collapsed');

 listing={projects:range(1,6).map(i=>project(i))};
 await sync(()=>projects.length===6);
 assert.equal(await older().count(),0,'six groups are all listed: folding one would save no row');
 assert.deepEqual(await topNames(),['P1','P2','P3','P4','P5','P6']);

 listing={projects:range(1,8).map(i=>project(i))};
 await sync(()=>projects.length===8);
 listing.projects[7].threads[0].updated_at=now;// only P8's activity time changes
 await sync(t=>projects.find(p=>p.id==='p8')?.threads[0].updated_at===t,now);
 assert.deepEqual(await topNames(),['P8','P1','P2','P3','P4'],'a folded project with new activity returns to the top five');
 assert.deepEqual(await olderNames(),['P5','P6','P7']);

 await page.locator('#olderProjects > summary').click();
 assert.equal(await olderOpen(),true);
 await groupIn('P6').locator('summary').click();
 assert.deepEqual(await groupIn('P6').locator('.thread-title').allTextContents(),['Task 6'],'a project inside the older group opens as usual');
 listing.projects[0].threads[0].title='Task 1 renamed';
 await sync(()=>projects.some(p=>p.threads.some(t=>t.title==='Task 1 renamed')));
 assert.equal(await olderOpen(),true,'the older group stays open after a list update');
 assert.equal(await groupIn('P6').evaluate(e=>e.open),true,'a project opened inside it stays open too');

 Object.assign(listing.projects[6].threads[0],{status:{type:'active'},runtime_phase:'running'});// P7 starts running
 await sync(()=>projects.some(p=>p.threads.some(t=>t.title==='Task 7'&&t.status?.type==='active')));
 assert.deepEqual(await page.locator('#runningTasks .thread-title').allTextContents(),['Task 7'],'a running task of a folded project shows under 正在运行');
 assert.equal(await olderLabel(),'更早的项目 · 2','P7 has no task left to list, so its group drops out');

 await page.fill('#sessionSearch','Task 6');
 assert.deepEqual(await page.locator('#searchResults .thread-title').allTextContents(),['Task 6'],'search reaches folded projects');
 assert.equal(await older().count(),0,'search results replace the groups');
 await page.fill('#sessionSearch','');
 assert.equal(await olderOpen(),true,'clearing the search brings the older group back as it was');

 await page.locator('#olderProjects > summary').click();
 assert.equal(await olderOpen(),false);
 await page.locator('#runningTasks .thread').filter({hasText:'Task 7'}).click();
 await page.waitForFunction(()=>selectedThread?.title==='Task 7');
 assert.equal(await olderOpen(),false,'opening a session of a folded project does not expand the older group');

 await page.locator('#olderProjects > summary').click();
 assert.equal(await olderOpen(),true);
 await page.reload();await page.waitForSelector('#olderProjects');
 assert.equal(await olderOpen(),false,'a reload starts with the older group collapsed');
 await page.close();

 // Phones: the older group is a full touch target.
 page=await openPage({viewport:{width:390,height:844},isMobile:true});
 await page.goto('http://workanywhere.test/');await page.waitForSelector('#olderProjects > summary');
 assert((await page.locator('#olderProjects > summary').boundingBox()).height>=44,'the older group is at least 44px tall on phones');
 await page.close();

 // CLI workspace: folding counts only the projects of the tool on screen.
 listing={provider:'multi',providers:[{id:'codex',name:'Codex',ready:true},{id:'claude',name:'Claude Code',ready:true}],
  projects:[...range(1,3).map(i=>project(i,'codex')),...range(4,10).map(i=>project(i,'claude'))]};
 page=await openPage({viewport:{width:1280,height:900}});
 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 await page.locator('#providerSwitch [data-provider="claude"]').click();
 assert.deepEqual(await topNames(),['P4','P5','P6','P7','P8'],'seven Claude projects: five listed');
 assert.equal(await olderLabel(),'更早的项目 · 2');
 await page.locator('#providerSwitch [data-provider="codex"]').click();
 assert.equal(await older().count(),0,'three Codex projects need no folding, even with ten projects in all');
 assert.deepEqual(await topNames(),['P1','P2','P3']);

 assert.deepEqual(errors,[]);
 console.log('PASS: folds projects past the five most recent, six stay listed, revived projects return, open state survives updates and search, running tasks stay visible, reload collapses, 44px on phones, counted per tool');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `node scripts/test_mobile_project_fold.cjs`
Expected: FAIL，`AssertionError ... more than six project groups fold the older ones`（`0 !== 1`）。

- [ ] **Step 3: 拆出分组函数、加入折叠组**

在 `apps/mobile/index.html` 中：

(a) 约第 894 行，把

```js
  const openProjects=new Set(),expandedProjects=new Set(),groupPreview=8;
```

改为

```js
  const openProjects=new Set(),expandedProjects=new Set(),groupPreview=8,foldAfter=5;let olderProjectsOpen=false;
```

(b) 在 `function renderSidebar(){` 这一行之前（`renderSearchResults` 函数结束之后）插入：

```js
  function projectsByActivity(list){return [...list].sort((a,b)=>latestActivity(b)-latestActivity(a))}
  // One collapsible group per project; null when every task of the project is already listed above.
  function hasProjectGroup(project){return !project.threads.length||project.threads.some(thread=>!listedAbove(thread))}
  // The fold rule: only the most recently active groups are listed, and folding a single group would save no row.
  function foldProjects(list){
    const groups=projectsByActivity(list).filter(hasProjectGroup);
    return groups.length>foldAfter+1?{listed:groups.slice(0,foldAfter),older:groups.slice(foldAfter)}:{listed:groups,older:[]};
  }
  function projectGroup(project){
    if(!hasProjectGroup(project))return null;
    const listed=project.threads.filter(thread=>!listedAbove(thread));
    const group=document.createElement('details'),head=document.createElement('summary'),label=document.createElement('span'),count=document.createElement('span'),latest=latestActivity(project);group.className='project';group.dataset.projectId=project.id;
    group.open=openProjects.has(project.id);label.className='project-name';label.textContent=project.name;count.className='project-count';count.textContent=String(listed.length);head.append(label);
    if(latest){const time=document.createElement('span');time.className='project-time';time.dataset.time=String(latest);time.textContent=relativeTime(latest);head.append(time)}
    head.append(count);group.append(head);
    if(group.open)populateProjectGroup(group,project);
    head.addEventListener('click',()=>populateProjectGroup(group,project));// fill before the group opens, so it never shows empty
    group.addEventListener('toggle',()=>{if(!group.isConnected)return;if(group.open){openProjects.add(project.id);populateProjectGroup(group,project)}else openProjects.delete(project.id)});
    return group;
  }
  // Past the most recently active projects, the rest wait in one group the user opens. Like project groups,
  // only the user's own click opens or closes it; the state lasts until the page reloads.
  function olderProjectsGroup(groups){
    const fold=document.createElement('details'),head=document.createElement('summary');
    fold.id='olderProjects';fold.className='project-fold';fold.open=olderProjectsOpen;head.textContent='更早的项目 · '+groups.length;fold.append(head,...groups);
    fold.addEventListener('toggle',()=>{if(fold.isConnected)olderProjectsOpen=fold.open});
    return fold;
  }
```

(c) 在 `renderSidebar()` 里，把从 `for(const project of query?[]:[...visibleProjects()].sort(` 开始、到对应的 `fragment.append(group);` 和循环的 `}` 为止的整段（约 11 行）替换为：

```js
    const {listed,older}=query?{listed:[],older:[]}:foldProjects(visibleProjects());
    fragment.append(...listed.map(projectGroup));
    if(older.length)fragment.append(olderProjectsGroup(older.map(projectGroup)));
```

紧随其后的 `if(visibleProjects().length||fragment.childNodes.length)nav.replaceChildren(fragment);` 保持不变。

- [ ] **Step 4: 让折叠集合变化触发重绘**

约第 1004 行（`loadProjects` 内），把

```js
      const fingerprint=JSON.stringify([activeProvider,next.filter(p=>workspaceProvider!=='multi'||p.provider===activeProvider).map(p=>[p.id,p.name,p.threads.map(t=>[t.id,t.title,t.status,t.runtime_phase,t.model,t.queued_count,completionUnread[t.id]])]),next.reduce((acc,p)=>acc+p.threads.filter(t=>isRunning(t)).length,0),Object.keys(completionUnread).length]);
```

改为

```js
      // The set of folded projects is part of the fingerprint: new activity alone can move a project in or out of the older group.
      // The order among listed groups is not, so terminals that keep rewriting their files do not redraw the sidebar.
      const scopedNext=next.filter(p=>workspaceProvider!=='multi'||p.provider===activeProvider);
      const fingerprint=JSON.stringify([activeProvider,scopedNext.map(p=>[p.id,p.name,p.threads.map(t=>[t.id,t.title,t.status,t.runtime_phase,t.model,t.queued_count,completionUnread[t.id]])]),foldProjects(scopedNext).older.map(p=>p.id).sort(),next.reduce((acc,p)=>acc+p.threads.filter(t=>isRunning(t)).length,0),Object.keys(completionUnread).length]);
```

- [ ] **Step 5: 样式**

约第 83–90 行，逐条把折叠组标题加入现有的项目标题规则，并新增一行：

| 原文 | 改为 |
|---|---|
| `.project summary{list-style:none;` | `.project summary,.project-fold>summary{list-style:none;` |
| `.project summary:before{content:"";` | `.project summary:before,.project-fold>summary:before{content:"";` |
| `.project[open] summary:before{` | `.project[open] summary:before,.project-fold[open]>summary:before{` |
| `.project summary::-webkit-details-marker{display:none}` | `.project summary::-webkit-details-marker,.project-fold>summary::-webkit-details-marker{display:none}` |
| `.project summary:hover{background:var(--surface-hover)}` | `.project summary:hover,.project-fold>summary:hover{background:var(--surface-hover)}` |

在 `.project summary:hover,...` 这一行之后新增一行（同样 4 个空格缩进）：

```css
    .project-fold{margin:8px 0 0;padding-top:6px;border-top:1px solid var(--line)}.project-fold>summary{color:var(--muted)}
```

第 177 行手机媒体查询里，把 `.project summary{min-height:44px}` 改为 `.project summary,.project-fold>summary{min-height:44px}`。

选择器必须用 `>`：折叠组里嵌套着项目分组，写成 `.project-fold summary` 会把里面项目的标题也改成次要色。

- [ ] **Step 6: 运行测试，确认通过**

Run: `node scripts/test_mobile_project_fold.cjs`
Expected: `PASS: folds projects past the five most recent, ...`

如果只有「a folded project with new activity returns to the top five」失败，检查 Step 4 是否生效。

- [ ] **Step 7: 全部浏览器测试**

运行「开始之前」第 3 步的循环。
Expected: 15 行全部为 `ok`（原有 14 个 + `test_mobile_project_fold.cjs`）。

- [ ] **Step 8: 换行规范化并提交**

运行「开始之前」第 4 步，然后：

```bash
git -c core.whitespace=cr-at-eol diff --check
file apps/mobile/index.html   # 应含 "with CRLF line terminators"
git add apps/mobile/index.html scripts/test_mobile_project_fold.cjs
git commit -m "Fold all but the five most recent projects in the sidebar

Projects past the five most recently active wait in a collapsed
\"更早的项目 · N\" group at the bottom; six or fewer are all listed.
The list fingerprint now includes the set of folded projects, so new
activity alone moves a project back to the top.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: 视觉检查与发布

**Files:**
- 无代码改动（视觉检查发现问题时回到 Task 1 的样式修改，并重新跑 Task 1 Step 6–8）。

**Interfaces:**
- Consumes: Task 1 的 `#olderProjects`、`.project-fold`。

- [ ] **Step 1: 截图四套配色**

在临时目录生成截图（脚本不放进仓库）：

```bash
SHOTS=$(mktemp -d)
cat > "$SHOTS/shoot.cjs" <<'EOF'
const fs=require('fs'),path=require('path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE);
const out=process.argv[2],root=process.argv[3],now=Math.floor(Date.now()/1000);
const listing={projects:Array.from({length:9},(_,k)=>({id:'p'+k,name:'project-'+(k+1),threads:[{id:'00000000-0000-4000-8000-'+String(k).padStart(12,'0'),title:'Task '+(k+1),status:{type:'idle'},updated_at:now-(k+1)*7200}]}))};
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
 for(const theme of ['gemini-light','gemini-dark','classic'])for(const [label,viewport,mobile] of [['desktop',{width:1280,height:800},false],['phone',{width:390,height:844},true]]){
  const page=await browser.newPage({viewport,isMobile:mobile});
  await page.addInitScript(t=>{localStorage.setItem('workanywhere-theme',t);window.EventSource=class extends EventTarget{close(){}}},theme);
  await page.route('**/*',route=>{const p=new URL(route.request().url()).pathname;
   if(p==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(root,'apps/mobile/index.html'),'utf8')});
   if(p==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync(path.join(root,'apps/mobile/vendor/markdown-it.min.js'),'utf8')});
   if(p==='/api/codex/projects')return route.fulfill({json:listing});
   return route.fulfill({json:{status:'waiting'}})});
  await page.goto('http://workanywhere.test/');await page.waitForSelector('#olderProjects');
  await page.screenshot({path:path.join(out,theme+'-'+label+'-closed.png')});
  await page.click('#olderProjects > summary');await page.click('#olderProjects details.project > summary');
  await page.screenshot({path:path.join(out,theme+'-'+label+'-open.png')});
  await page.close();
 }
 await browser.close();
})();
EOF
node "$SHOTS/shoot.cjs" "$SHOTS" "$PWD" && ls "$SHOTS"/*.png
```

`auto` 跟随系统，取值与 `gemini-light` / `gemini-dark` 相同，不单独截图。

- [ ] **Step 2: 逐张查看截图**

用 Read 工具打开 12 张 PNG，逐项确认：

- 收起时：项目 5 下方有一条分隔线，下面是「更早的项目 · 4」，文字比项目名淡但清晰可读，左侧箭头朝右。
- 展开时：箭头朝下；里面的项目行与上方项目行对齐、样式相同（项目名颜色不是次要色）；展开的项目里会话缩进与上方一致。
- 手机上没有横向滚动，标题行高度与项目行一致。
- 深色主题下分隔线可见，不刺眼。

有问题就回到 Task 1 Step 5 调整样式（只用主题变量），重跑 Task 1 Step 6–8 并重新截图。

- [ ] **Step 3: 发布前确认**

停下来请用户确认发布，并说明：Windows 桌面版用户的侧栏也会变化（项目超过 6 个时，第 6 个起收进「更早的项目」）。

- [ ] **Step 4: 发布网页**

用户确认后：

```bash
git status --short -- apps/mobile   # 应为空，确保发布的就是已提交版本
/home/jghuang/anaconda3/bin/python3 scripts/publish_cloud.py --deploy --from-head
```

Expected: 命令成功结束。若提示线上基线冲突，按 `docs/CLOUD-PUBLISH.md`「版本冲突及回滚」处理，不要强行覆盖，并告诉用户。bridge 不改、不重启。

---

## 之后

`docs/superpowers/plans/2026-12-05-cli-mode-simplification.md`（7171612）是按修订前的 CLI 简化设计写的：其 Task 3（单一列表、`#projectFilter`、30 条分页）、Task 2 中新建弹窗默认取 `projectFilter` 的部分、Task 4 中检查 `#projectFilter` 样式的部分，都要在本计划完成后按修订后的设计第二节重写，复用本计划产出的 `projectsByActivity`、`projectGroup`、`olderProjectsGroup`。其 Task 1 不受影响。
