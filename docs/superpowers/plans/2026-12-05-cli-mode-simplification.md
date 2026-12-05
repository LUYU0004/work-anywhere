# CLI 模式交互简化 — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 217 的命令行工作区（页面收到 `provider: 'multi'`）去掉发送确认、合并新建流程、把会话列表里同一目录下各工具的项目合并成一个分组（沿用项目收纳）；Windows Codex 桌面版工作区保持不变。

**修订（2026-12-05）：** 设计第二节已改为保留分区、按目录合并分组并沿用项目收纳，新建弹窗的默认项目改为当前打开会话所在的目录。Task 2、Task 3 和 Task 4 已按修订更新。项目收纳（`docs/superpowers/plans/2026-12-05-project-folding.md`）在本分支上先实施，Task 3 建在它之上。

**Architecture:** 单文件页面 `apps/mobile/index.html`。`cliMode()` 判断工作区类型，`<html>` 上的 `cli-mode` 类负责 CLI 模式下的显示与隐藏；只在发送、新建、侧栏渲染和顶栏几处分支。桥接和云端 API 不改。

**Tech Stack:** 原生 HTML/CSS/JS；Playwright 浏览器测试；设计文档 `docs/superpowers/specs/2026-12-05-cli-mode-simplification-design.md`。

## Global Constraints

- 只改 `apps/mobile/index.html`、`apps/mobile/README.md` 和 `scripts/*.cjs`；`services/` 下的桥接和云端 API 不改。
- CLI 模式 ⇔ `workspaceProvider === 'multi'`，统一用 `cliMode()` 判断。
- Windows 桌面版模式的界面和行为不变。以下测试不改且必须通过：`test_activity_popup`、`test_desktop_enter_send`、`test_mobile_jobs`、`test_mobile_markdown`、`test_mobile_model_menu`、`test_mobile_models`、`test_mobile_navigation`、`test_mobile_session_list`、`test_mobile_sidebar`、`test_mobile_sync`、`test_mobile_theme`。
- CLI 模式的回复请求固定为 `mode: 'queue'`、`confirmed: true`；新建请求固定为 `mode: 'immediate'`、`confirmed: true`。
- CLI 模式的流程里不调用 `alert()`。
- 新增样式只使用主题已有变量（`--warn`、`--warn-soft`、`--warn-line`、`--ink`、`--search-bg`、`--search-border`），不写死颜色。
- 界面文字逐字使用：「发送」「排队发送」「在网页继续」「发送失败：」「＋ 新建任务」「新建任务」「开始执行」「工具」「模型」「默认」「电脑未连接 · 重试」「‹ 会话」「‹ 会话 · N」「继续你的工作」「Work Anywhere」。
- `apps/mobile/index.html` 保持 CRLF 换行；每个任务提交前执行下面的「换行规范化」。

## 开始之前

1. 工作区里不能有别人未提交的同名文件改动，否则每个任务的提交会把别人的工作一起带进去：

   ```sh
   cd /home/jghuang/work-anywhere
   git status --short -- apps/mobile scripts/*.cjs
   ```

   输出必须为空。不为空就停下来，请用户先提交或处理这些改动（例如主题改版、`test_mobile_handoff.cjs` 等）。

2. 浏览器测试环境（每个新终端都要设置）：

   ```sh
   export PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright
   export CHROME_PATH=/home/jghuang/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome
   ```

3. 全部浏览器测试（基线应全部为 ok）：

   ```sh
   for t in scripts/test_*.cjs; do node "$t" >/dev/null 2>&1 && echo "ok   $t" || echo "FAIL $t"; done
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

- Modify: `apps/mobile/index.html` — 模式判断、发送、新建弹窗、会话列表、样式。
- Modify: `apps/mobile/README.md` — 说明两种工作区的发送与列表行为。
- Create: `scripts/test_mobile_cli_send.cjs` — CLI 回复与新建（Task 1 创建，Task 2 追加）。
- Create: `scripts/test_mobile_cli_list.cjs` — CLI 会话列表（Task 3）。
- Modify: `scripts/test_mobile_handoff.cjs`、`scripts/test_mobile_streaming.cjs`、`scripts/test_mobile_providers.cjs` — 这三个测试运行在 CLI 模式，按新流程更新。
- Modify: `scripts/test_mobile_project_fold.cjs` — 项目收纳的测试，其 CLI 部分改为按目录计算（Task 3）。

---

### Task 1: CLI 回复直接发送

**Files:**
- Modify: `apps/mobile/index.html`
- Modify: `apps/mobile/README.md`
- Create: `scripts/test_mobile_cli_send.cjs`
- Modify: `scripts/test_mobile_handoff.cjs`、`scripts/test_mobile_streaming.cjs`

**Interfaces:**
- Produces（后续任务使用）：
  - `cliMode(): boolean` — `workspaceProvider==='multi'`。
  - `<html class="cli-mode">` — 在 `configureWorkspace` 中按 `cliMode()` 切换。
  - `composeError(text: string): void` — 显示或清除输入框上方的 `#composeError`。
  - `submitPath(): string`、`submitBody(mode: 'queue'|'immediate'): string` — 由全局 `pending` 生成请求路径和 JSON。
  - `afterSubmit(data: {job_id, thread_id?, status}): Promise<void>` — 提交被接受后的界面更新和任务跟踪（从原 `#confirmSend` 处理函数抽出，行为不变）。
  - `submitDirect(button: HTMLButtonElement, showError: (text)=>void, mode, onAccepted?: ()=>void): Promise<void>` — CLI 模式下不弹确认直接提交 `pending`。
  - CSS 类 `.compose-error`（警示色提示条）。

- [ ] **Step 1: 写失败的测试 `scripts/test_mobile_cli_send.cjs`**

```js
const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// On the CLI workspace (bridge reports provider 'multi') the composer sends straight away:
// no confirmation dialog, always queued, and errors show above the box instead of alert().
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:900}});page.setDefaultTimeout(5000);
 const errors=[],dialogs=[],posts=[];let failNext=null;
 page.on('pageerror',e=>errors.push(e.message));
 page.on('dialog',d=>{dialogs.push(d.message());void d.dismiss()});
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude')});
 const idle='11111111-1111-1111-1111-111111111111',busy='22222222-2222-2222-2222-222222222222';
 const listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}],projects:[
  {id:'claude-mat',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[
   {id:idle,title:'Idle chat',provider:'claude',model:'sonnet',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:300},
   {id:busy,title:'Busy chat',provider:'claude',model:'sonnet',status:{type:'active'},runtime_phase:'running',queued_count:0,updated_at:400}]}]};
 const models={models:[{id:'default',name:'Claude 默认',provider:'claude'},{id:'sonnet',name:'Sonnet',provider:'claude'},{id:'gpt-test',name:'GPT test',provider:'codex'}]};
 await page.route('**/*',async route=>{
  const request=route.request(),path=new URL(request.url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects')return route.fulfill({json:listing});
  if(path==='/api/codex/models')return route.fulfill({json:models});
  if(request.method()==='POST'){
   posts.push({path,body:JSON.parse(request.postData())});
   if(failNext){const error=failNext;failNext=null;return route.fulfill({status:409,json:{error}})}
   return route.fulfill({status:202,json:{job_id:String(posts.length).repeat(32),thread_id:path.endsWith('/turns')?path.split('/')[4]:'new-thread',status:'waiting'}});
  }
  if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[{id:'a1',role:'assistant',text:'上一轮的回复'}],next_cursor:null}});
  if(path.startsWith('/api/codex/jobs/'))return route.fulfill({json:{status:'waiting'}});
  return route.fulfill({json:{}});
 });
 const open=id=>page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},id);
 const confirmOpen=()=>page.evaluate(()=>document.querySelector('#confirmDialog').open);

 await page.goto('http://workanywhere.test/');
 await page.waitForFunction(()=>projects.length>0);
 await open(idle);await page.waitForSelector('[data-message-id="a1"]');

 // Reply to an idle session: no dialog, queued, confirmed, with the session's model.
 assert.equal(await page.locator('#send').innerText(),'发送');
 assert.equal(await page.locator('#clear').isVisible(),false,'the CLI composer has no clear button');
 assert.equal(await page.locator('#jobStatus').innerText(),'Enter 发送，Shift+Enter 换行。');
 await page.fill('#reply','把测试也跑一遍');await page.click('#send');
 await page.waitForFunction(()=>[...document.querySelectorAll('#messages .bubble.user')].some(n=>n.textContent.includes('把测试也跑一遍')));
 assert.equal(await confirmOpen(),false,'sending never opens the confirmation dialog');
 assert.equal(posts.length,1);
 assert.equal(posts[0].path,'/api/codex/threads/'+idle+'/turns');
 assert.deepEqual(posts[0].body,{text:'把测试也跑一遍',confirmed:true,model:'sonnet',mode:'queue'});
 assert.equal(await page.inputValue('#reply'),'');

 // A running session queues the message, and the button says so.
 await open(busy);
 assert.equal(await page.locator('#send').innerText(),'排队发送');

 // A rejected send keeps the text and explains why above the box, without alert().
 failNext='这条会话正在本机工具中运行，请等待完成后再续聊';
 await page.fill('#reply','再试一次');await page.locator('#reply').press('Enter');
 await page.waitForSelector('#composeError:not(.hidden)');
 assert.equal(await page.locator('#composeError').innerText(),'发送失败：这条会话正在本机工具中运行，请等待完成后再续聊');
 assert.equal(await page.inputValue('#reply'),'再试一次');
 assert.equal(posts.at(-1).body.mode,'queue');
 assert.deepEqual(dialogs,[],'no browser dialogs');
 await page.locator('#reply').press('End');await page.keyboard.type('！');
 assert.equal(await page.locator('#composeError').isVisible(),false,'typing clears the error');

 assert.deepEqual(errors,[]);
 console.log('PASS: CLI composer sends without confirmation, always queues, labels queued sends, shows errors inline');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
```

- [ ] **Step 2: 运行，确认失败**

Run: `node scripts/test_mobile_cli_send.cjs`
Expected: FAIL，`AssertionError [ERR_ASSERTION]: the CLI composer has no clear button`

- [ ] **Step 3: 加模式判断和 `cli-mode` 类**

在 `apps/mobile/index.html` 中把

```js
  function visibleProjects(){return workspaceProvider==='multi'?projects.filter(p=>p.provider===activeProvider):projects}
```

替换为

```js
  // The 217 workspace runs CLI tools through claude_bridge.py ('multi'); the Windows workspace runs Codex Desktop.
  // Only the CLI workspace gets the simplified flows; the Codex Desktop page stays as it was.
  function cliMode(){return workspaceProvider==='multi'}
  function visibleProjects(){return workspaceProvider==='multi'?projects.filter(p=>p.provider===activeProvider):projects}
```

把 `workspaceProvider=data.provider||'codex';` 替换为

```js
workspaceProvider=data.provider||'codex';document.documentElement.classList.toggle('cli-mode',cliMode());refreshHint();
```

- [ ] **Step 4: 加提示条标记和样式**

把 `<div class="composer"><textarea id="reply"` 替换为

```html
<div id="composeError" class="compose-error hidden" role="alert"></div><div class="composer"><textarea id="reply"
```

把 `  </style>` 替换为

```css
    .compose-error{font-size:12px;color:var(--warn);background:var(--warn-soft);border:1px solid var(--warn-line);border-radius:16px;padding:10px 14px;margin:0 0 8px;line-height:1.55}.cli-mode #clear{display:none!important}
  </style>
```

- [ ] **Step 5: 发送按钮文字和底部提示**

把 `$('send').textContent=handoff?'在网页继续':'发送';` 替换为

```js
$('send').textContent=handoff?'在网页继续':(cliMode()&&selectedThread&&(isRunning(selectedThread)||selectedThread.queued_count)?'排队发送':'发送');
```

把 `if(enterSends())$('jobStatus').textContent='Enter 发送，Shift+Enter 换行；发送前会显示确认。';` 替换为

```js
  // The hint only changes with the workspace type, so job status text written to #jobStatus is not overwritten.
  let hintMode=null;
  function refreshHint(){
    const cli=cliMode();if(hintMode===cli)return;hintMode=cli;
    $('jobStatus').textContent=enterSends()?(cli?'Enter 发送，Shift+Enter 换行。':'Enter 发送，Shift+Enter 换行；发送前会显示确认。'):(cli?'可以用手机输入法的语音输入。':'可以用手机输入法的语音输入；发送前会显示确认。');
  }
  refreshHint();
```

- [ ] **Step 6: 抽出提交函数，CLI 直接发送**

把以 `  $('confirmSend').onclick=async()=>{` 开头的整行替换为下面三段（桌面版确认框的行为不变，只是复用抽出的函数）：

```js
  $('confirmSend').onclick=async()=>{if(!pending)return;const editor=$('confirmText');pending.text=editor.value.trim();if(!pending.text){editor.setCustomValidity('请输入任务内容');editor.reportValidity();editor.focus();return}const button=$('confirmSend'),origLabel=button.textContent;button.disabled=true;button.textContent='发送中…';editor.disabled=true;$('confirmBack').disabled=true;try{const data=await api(submitPath(),{method:'POST',headers:{'Content-Type':'application/json'},body:submitBody(pending.kind==='new'?'immediate':document.querySelector('input[name=deliveryMode]:checked').value)});$('confirmDialog').close();$('newDialog').close();await afterSubmit(data)}catch(error){alert('发送失败：'+error.message)}finally{button.disabled=false;button.textContent=origLabel;editor.disabled=false;$('confirmBack').disabled=false}}
  function submitPath(){return pending.kind==='new'?'/api/codex/projects/'+pending.projectId+'/threads':'/api/codex/threads/'+pending.threadId+'/turns'}
  function submitBody(mode){return JSON.stringify({text:pending.text,confirmed:true,...(pending.model?{model:pending.model}:{}),...(pending.continueFrom?{continue_from:pending.continueFrom}:{}),mode})}
  // Shows an accepted submission in the conversation and starts tracking its job.
  async function afterSubmit(data){jobId=data.job_id;jobCursor=0;jobIsNew=pending.kind==='new';jobThreadId=data.thread_id||pending.threadId||null;jobProjectId=pending.projectId||selectedProject?.id;sessionStorage.setItem('working996-job',jobId);sessionStorage.setItem('working996-job-new',String(jobIsNew));sessionStorage.setItem('working996-job-thread',jobThreadId||'');sessionStorage.setItem('working996-job-project',jobProjectId||'');if(pending.continueFrom){$('reply').value='';resizeReply()}if(jobIsNew){selectedThread=null;sessionStorage.removeItem('working996-thread');$('threadTitle').textContent='新任务执行中';$('threadProject').textContent=pending.projectName;$('empty').classList.add('hidden');$('composerWrap').classList.add('hidden');$('messages').replaceChildren();$('shell').classList.add('chat-open')}else{$('reply').value='';resizeReply();$('send').disabled=true}const live=$('live');live.replaceChildren();stickToBottom=true;if(jobIsNew)bubble('user',pending.text,live,null,null,false,true);else rememberSent(jobThreadId,pending.text,jobId);const statusNode=bubble('system',data.status==='waiting'?'任务已收到，等待执行':'正在送达 '+agentName+'…',live,null,null,false,true);statusNode.dataset.liveStatus='1';scrollToBottom(false);if(!cliMode())$('jobStatus').textContent=agentName+' 正在执行…';pending=null;await pollJob();if(jobId)queueSync({jobs:true})}
  // CLI workspaces submit straight away: the box the user typed in is the review step, and errors show inline.
  let directBusy=false;
  async function submitDirect(button,showError,mode,onAccepted=()=>{}){
    if(directBusy||!pending)return;directBusy=true;showError('');button.disabled=true;
    try{const data=await api(submitPath(),{method:'POST',headers:{'Content-Type':'application/json'},body:submitBody(mode)});onAccepted();await afterSubmit(data)}
    catch(error){pending=null;showError('发送失败：'+error.message)}
    finally{directBusy=false;button.disabled=false}
  }
  function composeError(text){$('composeError').textContent=text;$('composeError').classList.toggle('hidden',!text)}
```

把以 `  $('send').onclick=()=>{` 开头的整行替换为

```js
  $('send').onclick=()=>{if(!selectedThread||!$('reply').value.trim()){if(cliMode()){$('reply').focus();return}alert('请先输入任务');return}pending=selectedThread.desktop_only?{kind:'new',projectId:selectedProject.id,projectName:selectedProject.name,title:selectedThread.title,continueFrom:selectedThread.id,text:$('reply').value.trim(),model:$('modelSelect').value}:{kind:'reply',threadId:selectedThread.id,projectName:selectedProject.name,title:selectedThread.title,text:$('reply').value.trim(),model:$('modelSelect').value};if(cliMode())void submitDirect($('send'),composeError,pending.kind==='new'?'immediate':'queue');else showConfirmation()};
```

- [ ] **Step 7: 清除提示，状态行不再显示投递状态**

把 `$('reply').addEventListener('input',resizeReply);` 替换为

```js
$('reply').addEventListener('input',()=>{resizeReply();composeError('')});
```

把 `if(clearDraft){$('reply').value='';resizeReply()}` 替换为

```js
composeError('');if(clearDraft){$('reply').value='';resizeReply()}
```

把 `        $('jobStatus').textContent='发送失败，请查看提示';` 替换为

```js
        if(!cliMode())$('jobStatus').textContent='发送失败，请查看提示';
```

把 `}else if(visible)$('jobStatus').textContent=` 替换为 `}else if(visible&&!cliMode())$('jobStatus').textContent=`。

- [ ] **Step 8: 运行新测试，确认通过**

Run: `node scripts/test_mobile_cli_send.cjs`
Expected: `PASS: CLI composer sends without confirmation, always queues, labels queued sends, shows errors inline`

- [ ] **Step 9: 更新 `scripts/test_mobile_handoff.cjs`（在网页继续不再弹确认）**

把

```js
 await page.fill('#reply','再采一批新数据');await page.click('#send');
 assert.equal(await page.locator('#confirmTarget').innerText(),'新会话 · 接续「Creating MATARIA-GYM Environment Ideas」');
 assert.equal(await visible('#deliveryModes'),false);
 await page.click('#confirmSend');
 await page.waitForFunction(()=>!document.querySelector('#confirmDialog').open);
 assert.equal(posts.length,1);
```

替换为

```js
 // On the CLI workspace "在网页继续" starts the new session straight away, without a confirmation dialog.
 await page.fill('#reply','再采一批新数据');await page.click('#send');
 await page.waitForFunction(()=>document.querySelector('#threadTitle').textContent==='新任务执行中');
 assert.equal(await page.evaluate(()=>document.querySelector('#confirmDialog').open),false);
 assert.equal(posts.length,1);
```

- [ ] **Step 10: 更新 `scripts/test_mobile_streaming.cjs`（Ctrl+Enter 直接发送）**

在服务端的 `if (url.pathname === '/api/codex/projects/p1/threads' && req.method === 'POST') {` 这一行之前插入：

```js
    if (/^\/api\/codex\/threads\/[^/]+\/turns$/.test(url.pathname) && req.method === 'POST') {
      res.writeHead(202, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ job_id: 'cccccccccccccccccccccccccccccccc', status: 'waiting' }));
    }
    if (url.pathname === '/api/codex/jobs/cccccccccccccccccccccccccccccccc') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ id: 'cccccccccccccccccccccccccccccccc', thread_id: snapThreadId, status: 'delivered', events: [], next: 0 }));
    }
```

把

```js
    // Verify Ctrl+Enter shortcut opens confirmation dialog cleanly.
    await page.fill('#reply', 'Shortcut submit test');
    await page.locator('#reply').press('Control+Enter');
    await page.waitForFunction(() => document.querySelector('#confirmDialog').open);
    assert.equal(await page.locator('#confirmText').inputValue(), 'Shortcut submit test');
    await page.click('#confirmBack');
```

替换为

```js
    // Ctrl+Enter sends straight away on the CLI workspace: no confirmation dialog.
    await page.fill('#reply', 'Shortcut submit test');
    await page.locator('#reply').press('Control+Enter');
    await page.waitForFunction(() => [...document.querySelectorAll('#messages .bubble.user')].some(n => n.textContent.includes('Shortcut submit test')));
    assert.equal(await page.evaluate(() => document.querySelector('#confirmDialog').open), false, 'no confirmation dialog on the CLI workspace');
    assert.equal(await page.inputValue('#reply'), '');
```

- [ ] **Step 11: 更新 `apps/mobile/README.md`**

把 `输入文字或使用手机输入法语音输入，核对后可选择立即插入当前任务或排队等待当前任务结束。` 替换为

```markdown
输入文字或使用手机输入法语音输入。连接 Windows Codex 桌面版的工作区在发送前确认，并可选择立即插入当前任务或排队等待当前任务结束；连接 217 命令行工具的工作区直接发送，会话运行中时自动排队，失败原因显示在输入框上方。
```

- [ ] **Step 12: 换行规范化，运行全部浏览器测试**

运行「开始之前」第 4 步的规范化命令，再运行第 3 步的循环。
Expected: 全部为 `ok`（含新的 `test_mobile_cli_send.cjs`）。

- [ ] **Step 13: Commit**

```bash
git add apps/mobile/index.html apps/mobile/README.md scripts/test_mobile_cli_send.cjs scripts/test_mobile_handoff.cjs scripts/test_mobile_streaming.cjs
git commit -m "Send replies straight away on CLI workspaces

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: CLI 新建任务（一个弹窗选工具、项目、模型）

**Files:**
- Modify: `apps/mobile/index.html`
- Modify: `apps/mobile/README.md`
- Modify: `scripts/test_mobile_cli_send.cjs`、`scripts/test_mobile_providers.cjs`、`scripts/test_mobile_streaming.cjs`

**Interfaces:**
- Consumes: `cliMode()`、`submitDirect(button, showError, mode, onAccepted)`、`.compose-error`（Task 1）。
- Produces（Task 3 使用）：
  - `workspaceTools: string[]` — 就绪的工具 id，顺序为 `['codex','gemini','claude']` 中 `ready` 的项。
  - `folderLabels(list: {name, root?, id?}[]): (item)=>string` — 返回取名函数：同名且目录不同的项显示「上级目录/目录名」，否则显示 `name`。
  - `fillNewDialog(): void` — 按 `newTool` 重建工具按钮、项目和模型选项；项目取所选工具在 `newRoot` 目录下的项目，没有时取所选工具最近活动的项目。
  - `newRoot: string|null` — 弹窗优先选中的目录。打开弹窗时为当前打开会话（`selectedThread`）所在项目的 `root`，没有打开会话时为 `null`；用户在弹窗里改选项目后改为所选项目的 `root`，之后切换工具也保留这个目录。
  - `fillNewModels(): void`、`newError(text): void`、`newTool: string|null`、`toolProjects(tool): project[]`。

默认项目规则（设计第一节「新建任务」）：默认为当前打开的会话所在目录下、所选工具的项目；没有打开会话或所选工具在该目录下没有项目时，取所选工具最近活动的项目。注意新任务开始后 `afterSubmit` 会把 `selectedThread` 置空但不清 `selectedProject`，所以「有没有打开会话」必须看 `selectedThread`。

- [ ] **Step 1: 在 `scripts/test_mobile_cli_send.cjs` 追加新建任务的测试**

在 `assert.deepEqual(errors,[]);` 这一行之前插入：

```js
 // New task: pick tool, project and model in one dialog, then start without a confirmation step.
 // The default project is the open session's folder for the chosen tool, else that tool's most recent project.
 listing.projects.push(
  {id:'claude-trading',name:'MiniTrading',provider:'claude',root:'/home/u/trading/MiniTrading',threads:[{id:'33333333-3333-3333-3333-333333333333',title:'Claude trading',provider:'claude',status:{type:'idle'},updated_at:500}]},
  {id:'codex-mat',name:'mat_llm',provider:'codex',root:'/home/u/mat_llm',threads:[{id:'44444444-4444-4444-4444-444444444444',title:'Codex mat',provider:'codex',status:{type:'idle'},updated_at:120}]},
  {id:'codex-trading',name:'MiniTrading',provider:'codex',root:'/home/u/trading/MiniTrading',threads:[{id:'55555555-5555-5555-5555-555555555555',title:'Codex trading',provider:'codex',status:{type:'idle'},updated_at:200}]},
  {id:'codex-others',name:'MiniTrading',provider:'codex',root:'/home/u/others/MiniTrading',threads:[{id:'66666666-6666-6666-6666-666666666666',title:'Codex others',provider:'codex',status:{type:'idle'},updated_at:150}]},
  {id:'gemini-notes',name:'notes',provider:'gemini',root:'/home/u/notes',threads:[{id:'77777777-7777-7777-7777-777777777777',title:'Gemini notes',provider:'gemini',status:{type:'idle'},updated_at:50}]},
  {id:'gemini-old',name:'old',provider:'gemini',root:'/home/u/old',threads:[{id:'88888888-8888-8888-8888-888888888888',title:'Gemini old',provider:'gemini',status:{type:'idle'},updated_at:10}]});
 await page.evaluate(()=>loadProjects(false));
 // The open session is 'Busy chat' in claude-mat (/home/u/mat_llm); claude's most recent project is claude-trading.
 await page.click('#newButton');
 assert.equal(await page.locator('#newDialog h2').innerText(),'新建任务');
 assert.equal(await page.locator('#newReview').innerText(),'开始执行');
 assert.deepEqual(await page.locator('#newTool button').evaluateAll(list=>list.map(b=>[b.dataset.provider,b.getAttribute('aria-pressed')])),[['codex','false'],['gemini','false'],['claude','true']]);
 assert.deepEqual(await page.locator('#newProject option').allTextContents(),['MiniTrading','mat_llm']);
 assert.equal(await page.inputValue('#newProject'),'claude-mat','defaults to the open session\'s folder, not the most recent project');
 assert.deepEqual(await page.locator('#newModel option').allTextContents(),['默认','Sonnet']);

 await page.click('#newTool [data-provider="codex"]');
 assert.deepEqual(await page.locator('#newProject option').allTextContents(),['trading/MiniTrading','others/MiniTrading','mat_llm']);
 assert.equal(await page.inputValue('#newProject'),'codex-mat','the chosen tool\'s project in the open session\'s folder');
 assert.deepEqual(await page.locator('#newModel option').allTextContents(),['默认','GPT test']);
 assert.equal(await page.evaluate(()=>localStorage.getItem('workanywhere-provider')),'codex');
 await page.click('#newTool [data-provider="gemini"]');
 assert.deepEqual(await page.locator('#newProject option').allTextContents(),['notes','old']);
 assert.equal(await page.inputValue('#newProject'),'gemini-notes','a tool with no project in that folder falls back to its most recent project');
 assert.deepEqual(await page.locator('#newModel option').allTextContents(),['默认']);
 await page.click('#newTool [data-provider="codex"]');
 await page.selectOption('#newProject','codex-others');
 await page.click('#newTool [data-provider="claude"]');
 assert.equal(await page.inputValue('#newProject'),'claude-trading','claude has no project in the picked folder');
 await page.click('#newTool [data-provider="codex"]');
 assert.equal(await page.inputValue('#newProject'),'codex-others','switching tools keeps the folder the user picked');
 await page.selectOption('#newModel','gpt-test');
 await page.fill('#newTask','整理交易日志');
 const before=posts.length;await page.click('#newReview');
 await page.waitForFunction(()=>!document.querySelector('#newDialog').open);
 assert.equal(await confirmOpen(),false,'starting a task never opens the confirmation dialog');
 assert.equal(posts.length,before+1);
 assert.equal(posts.at(-1).path,'/api/codex/projects/codex-others/threads');
 assert.deepEqual(posts.at(-1).body,{text:'整理交易日志',confirmed:true,model:'gpt-test',mode:'immediate'});
 assert.equal(await page.locator('#threadTitle').innerText(),'新任务执行中');

 // No session is open now (the new task's page is showing), so the tool's most recent project is the default.
 await page.click('#newButton');
 assert.equal(await page.locator('#newTool [aria-pressed="true"]').getAttribute('data-provider'),'codex','the last tool is remembered');
 assert.equal(await page.inputValue('#newProject'),'codex-trading','with no open session the tool\'s most recent project is chosen');
 assert.equal(await page.inputValue('#newModel'),'','the model starts at 默认 again');
 assert.equal(await page.inputValue('#newTask'),'','a started task leaves the box empty');
 failNext='项目目录已不存在，只能查看历史';
 await page.fill('#newTask','另一个任务');await page.click('#newReview');
 await page.waitForSelector('#newError:not(.hidden)');
 assert.equal(await page.locator('#newError').innerText(),'发送失败：项目目录已不存在，只能查看历史');
 assert.equal(await page.evaluate(()=>document.querySelector('#newDialog').open),true,'the dialog stays open on failure');
 assert.equal(await page.inputValue('#newTask'),'另一个任务');
 await page.click('#newCancel');
 assert.deepEqual(dialogs,[],'no browser dialogs');
```

并把最后的 `console.log('PASS: CLI composer sends without confirmation, always queues, labels queued sends, shows errors inline');` 改为

```js
 console.log('PASS: CLI composer sends without confirmation, always queues, labels queued sends, shows errors inline; new tasks pick tool, project and model in one step');
```

- [ ] **Step 2: 运行，确认失败**

Run: `node scripts/test_mobile_cli_send.cjs`
Expected: FAIL，`AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:` 实际值为 `'新建 Claude Code 任务'`，期望 `'新建任务'`

- [ ] **Step 3: 新建弹窗标记和样式**

把

```html
<dialog id="newDialog"><h2>新建 Codex 任务</h2><label class="field" for="newProject">项目</label><select id="newProject"></select><label class="field" for="newTask">任务内容</label><textarea id="newTask" placeholder="描述要 Codex 完成的任务"></textarea><div class="dialog-actions">
```

替换为

```html
<dialog id="newDialog"><h2>新建 Codex 任务</h2><div id="newToolField" class="hidden"><span id="newToolLabel" class="field">工具</span><div id="newTool" class="provider-switch new-tool" role="group" aria-labelledby="newToolLabel"></div></div><label class="field" for="newProject">项目</label><select id="newProject"></select><div id="newModelField" class="hidden"><label class="field" for="newModel">模型</label><select id="newModel"></select></div><label class="field" for="newTask">任务内容</label><textarea id="newTask" placeholder="描述要 Codex 完成的任务"></textarea><div id="newError" class="compose-error hidden" role="alert"></div><div class="dialog-actions">
```

把 `.cli-mode #clear{display:none!important}` 替换为

```css
.cli-mode #clear{display:none!important}.new-tool{margin:0}#newError{margin:14px 0 0}
```

- [ ] **Step 4: 记录就绪的工具，弹窗文字随模式变化**

把 `let workspaceFingerprint='';` 替换为 `let workspaceFingerprint='',workspaceTools=[];`。

把 `const available=['codex','gemini','claude'].map(id=>data.providers?.find(p=>p.id===id)||{id,name:providerNames[id],ready:id===workspaceProvider});` 替换为

```js
const available=['codex','gemini','claude'].map(id=>data.providers?.find(p=>p.id===id)||{id,name:providerNames[id],ready:id===workspaceProvider});workspaceTools=available.filter(p=>p.ready).map(p=>p.id);
```

把 `$('newButton').textContent='＋ 新建 '+agentName+' 任务';` 替换为

```js
$('newButton').textContent=cliMode()?'＋ 新建任务':'＋ 新建 '+agentName+' 任务';
```

把 `$('newDialog').querySelector('h2').textContent='新建 '+agentName+' 任务';` 替换为

```js
$('newDialog').querySelector('h2').textContent=cliMode()?'新建任务':'新建 '+agentName+' 任务';$('newReview').textContent=cliMode()?'开始执行':'核对任务';$('newToolField').classList.toggle('hidden',!cliMode());$('newModelField').classList.toggle('hidden',!cliMode());
```

把 `$('newTask').placeholder='描述要 '+agentName+' 完成的任务';` 替换为

```js
$('newTask').placeholder=cliMode()?'描述要完成的任务':'描述要 '+agentName+' 完成的任务';
```

- [ ] **Step 5: 新建弹窗的选择逻辑**

把 `function refreshNewProjects(){const select=$('newProject'),previous=select.value;` 替换为

```js
function refreshNewProjects(){if(cliMode()){if($('newDialog').open)fillNewDialog();return}const select=$('newProject'),previous=select.value;
```

把 `  const providerNames={codex:'Codex',gemini:'Gemini',claude:'Claude Code'};` 替换为下面的代码，最后一行保留原来的 `providerNames` 定义：

```js
  // CLI workspaces pick the tool, project and model in the new-task dialog and start without a confirmation step.
  let newTool=null,newRoot=null;
  function toolProjects(tool){return projects.filter(p=>p.provider===tool).sort((a,b)=>latestActivity(b)-latestActivity(a))}
  // A folder's display name, with its parent directory when another listed folder has the same name.
  function folderLabels(list){
    const roots=new Map();for(const item of list){const set=roots.get(item.name)||new Set();set.add(item.root||item.id);roots.set(item.name,set)}
    return item=>roots.get(item.name)?.size>1&&item.root?item.root.split('/').filter(Boolean).slice(-2).join('/'):item.name;
  }
  function renderNewTools(){
    const bar=$('newTool');bar.replaceChildren();
    for(const id of workspaceTools){const button=document.createElement('button');button.type='button';button.dataset.provider=id;button.setAttribute('aria-pressed',String(id===newTool));button.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+providerIcons[id]+'</svg>';const label=document.createElement('span');label.textContent=providerNames[id];button.append(label);button.onclick=()=>{if(newTool===id)return;newTool=id;activeProvider=id;try{localStorage.setItem('workanywhere-provider',id)}catch{}newError('');fillNewDialog()};bar.append(button)}
  }
  function fillNewDialog(){
    renderNewTools();
    const list=toolProjects(newTool),label=folderLabels(list),select=$('newProject');
    select.replaceChildren();for(const project of list)select.add(new Option(label(project),project.id));
    const chosen=list.find(p=>p.root&&p.root===newRoot)||list[0];if(chosen)select.value=chosen.id;
    fillNewModels();
  }
  function fillNewModels(){
    const select=$('newModel'),previous=select.value;select.replaceChildren(new Option('默认',''));
    for(const model of (modelList||[]).filter(m=>m.provider===newTool&&m.id!=='default'))select.add(new Option(model.name,model.id));
    select.value=[...select.options].some(option=>option.value===previous)?previous:'';
  }
  function newError(text){$('newError').textContent=text;$('newError').classList.toggle('hidden',!text)}
  const providerNames={codex:'Codex',gemini:'Gemini',claude:'Claude Code'};
```

- [ ] **Step 6: 打开和提交**

把 `$('newButton').onclick=()=>{` 替换为

```js
$('newButton').onclick=()=>{if(cliMode()){newTool=workspaceTools.includes(activeProvider)?activeProvider:(workspaceTools[0]||null);newRoot=selectedThread?selectedProject?.root||null:null;$('newModel').value='';newError(projects.length?'':'电脑尚未连接');fillNewDialog();void loadModels().then(()=>{if($('newDialog').open)fillNewModels()});$('newDialog').showModal();return}
```

把 `$('newReview').onclick=()=>{` 替换为

```js
$('newReview').onclick=()=>{if(cliMode()){const project=projects.find(p=>p.id===$('newProject').value),text=$('newTask').value.trim();if(!project){newError('请选择项目');return}if(!text){newError('请填写任务内容');$('newTask').focus();return}pending={kind:'new',projectId:project.id,projectName:project.name,text,model:$('newModel').value};void submitDirect($('newReview'),newError,'immediate',()=>{$('newDialog').close();$('newTask').value=''});return}
```

把 `$('reply').addEventListener('input',()=>{resizeReply();composeError('')});` 替换为

```js
$('reply').addEventListener('input',()=>{resizeReply();composeError('')});$('newTask').addEventListener('input',()=>newError(''));$('newProject').addEventListener('change',()=>{if(cliMode())newRoot=projects.find(p=>p.id===$('newProject').value)?.root||null});
```

- [ ] **Step 7: 运行新测试，确认通过**

Run: `node scripts/test_mobile_cli_send.cjs`
Expected: `PASS: ... new tasks pick tool, project and model in one step`

- [ ] **Step 8: 更新 `scripts/test_mobile_providers.cjs`**

把

```js
 assert.equal(await page.locator('#newDialog h2').innerText(),'新建 Claude Code 任务');
```

替换为

```js
 assert.equal(await page.locator('#newDialog h2').innerText(),'新建任务');
 assert.equal(await page.locator('#newTool [aria-pressed="true"]').getAttribute('data-provider'),'claude');
```

- [ ] **Step 9: 更新 `scripts/test_mobile_streaming.cjs`（新建不再经过确认框）**

在新建任务那一段里删除 `    await page.click('#confirmSend');` 这一行（它紧跟在 `    await page.click('#newReview');` 之后）。

- [ ] **Step 10: 更新 `apps/mobile/README.md`**

把上一个任务写入的 `失败原因显示在输入框上方。` 替换为

```markdown
失败原因显示在输入框上方；新建任务时在同一个对话框里选择工具、项目和模型后直接开始。
```

- [ ] **Step 11: 换行规范化，运行全部浏览器测试**

Expected: 全部为 `ok`。

- [ ] **Step 12: Commit**

```bash
git add apps/mobile/index.html apps/mobile/README.md scripts/test_mobile_cli_send.cjs scripts/test_mobile_providers.cjs scripts/test_mobile_streaming.cjs
git commit -m "Pick tool, project and model in one step for new CLI tasks

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: CLI 会话列表（按目录合并的项目分组）

本任务在项目收纳（`docs/superpowers/plans/2026-12-05-project-folding.md`，已在 main 上：330ce16，以及「只在收纳集合变化时重绘侧栏」的 0c8994a）之上实施，复用它产出的 `foldProjects`、`projectGroup`、`olderProjectsGroup`、`foldAfter`。

**Files:**
- Modify: `apps/mobile/index.html`
- Modify: `apps/mobile/README.md`（CRLF）
- Create: `scripts/test_mobile_cli_list.cjs`
- Modify: `scripts/test_mobile_providers.cjs`（整个重写，CRLF）、`scripts/test_mobile_streaming.cjs`、`scripts/test_mobile_project_fold.cjs`

换行：`apps/mobile/index.html`、`apps/mobile/README.md`、`scripts/test_mobile_providers.cjs` 是 CRLF，其余几个测试文件是 LF。改完后每个文件保持原来的换行；用 `git diff --stat main` 和 `git diff --ignore-cr-at-eol --stat main` 对照，两者的行数必须相同。

**Interfaces:**
- Consumes:
  - `cliMode()`（Task 1）；`folderLabels(list)`（Task 2）。
  - `foldProjects(list): {listed, older}`、`projectGroup(project)`、`olderProjectsGroup(groups)`、`foldAfter`（项目收纳）。`foldProjects` 按最近活动排序，前 `foldAfter` 个分组和仍有会话在运行或有未读结果的分组列在外面，其余放进「更早的项目」。`projectGroup` 只用到 `project.id`（展开状态的键）、`project.name`、`project.threads`，并把 `project` 原样交给 `populateProjectGroup`。
- Produces:
  - `folderProjects(source=projects): Folder[]` — CLI 模式下每个目录一个分组（`loadProjects` 计算指纹时传入新数据 `next`）：`{id:'folder:'+目录, name, root, threads, owners}`。`threads` 是该目录下所有工具的会话；`owners` 是 `Map<threadId, project>`，卡片打开会话时用会话自己的项目；`name` 是目录名，同名不同目录时为「上级目录/目录名」。
  - `providerBadge(project, thread): HTMLSpanElement` — 会话所用工具的小图标（`.thread-provider`）。
  - `threadButton(project, thread, showProject=false, toolIcon=false)` — 新增第 4 个参数：标题前显示工具图标，不显示项目名（目录分组里的卡片）。
  - `renderBackLabel(): void` — 手机返回键文字。

规则（设计第二节）：
- 结构和 Windows 桌面版相同：「正在运行」「已结束 · 未读」两个分区、项目分组、「更早的项目 · N」。三个工具的会话都列出，不再按工具切换。
- 同一 `project.root` 的项目合并成一个分组，展开状态以目录为键；组内按 `activityTime` 降序混排三个工具的会话，先显示 8 条；收纳的「前 5 个」按目录计算。
- 组内卡片显示工具图标、标题、时间和状态，不重复项目名；顶部分区和搜索结果的卡片和现在一样显示项目名和工具图标。

- [ ] **Step 1: 写失败的测试 `scripts/test_mobile_cli_list.cjs`**

```js
const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// The CLI workspace keeps the 正在运行 / 已结束 · 未读 sections and project groups, but a group is a folder:
// every tool's sessions in that folder are listed together, and folding counts folders.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:900}});page.setDefaultTimeout(5000);
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude')});
 const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
 const thread=(n,title,provider,updated,extra={})=>({id:id(n),title,provider,model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:updated,...extra});
 const project=(projectId,name,provider,root,threads)=>({id:projectId,name,provider,root,threads});
 // Seven folders from ten projects: mat_llm (Claude + Codex), work-anywhere, two different MiniTrading folders
 // (one shared by Codex and Claude), notes (Claude + Gemini, ten sessions), blog and old.
 const listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}],projects:[
  project('claude-mat','mat_llm','claude','/home/u/mat_llm',[thread(1,'Claude idle','claude',300),thread(2,'Claude running','claude',500,{status:{type:'active'},runtime_phase:'running',queued_count:1})]),
  project('codex-mat','mat_llm','codex','/home/u/mat_llm',[thread(3,'Codex mat','codex',350)]),
  project('gemini-wa','work-anywhere','gemini','/home/u/work-anywhere',[thread(4,'Gemini done','gemini',400,{desktop_unread:true}),thread(5,'Gemini older','gemini',90)]),
  project('codex-trading','MiniTrading','codex','/home/u/trading/MiniTrading',[thread(6,'Trading codex','codex',70)]),
  project('claude-trading','MiniTrading','claude','/home/u/trading/MiniTrading',[thread(7,'Trading claude','claude',60)]),
  project('codex-others','MiniTrading','codex','/home/u/others/MiniTrading',[thread(8,'Others trading','codex',50)]),
  project('claude-notes','notes','claude','/home/u/notes',[11,12,13,14,15,16].map(n=>thread(n,'Note '+n,'claude',n+20))),
  project('gemini-notes','notes','gemini','/home/u/notes',[17,18,19,20].map(n=>thread(n,'Note '+n,'gemini',n+20))),
  project('gemini-blog','blog','gemini','/home/u/blog',[thread(21,'Blog draft','gemini',30)]),
  project('codex-old','old','codex','/home/u/old',[thread(22,'Old fix','codex',20)])]};
 let offline=false,listHits=0;
 await page.route('**/*',async route=>{
  const path=new URL(route.request().url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects'){listHits++;return offline?route.fulfill({status:503,json:{error:'此工作区尚未绑定电脑'}}):route.fulfill({json:listing})}
  if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'default',name:'默认',provider:'claude'}]}});
  if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
  return route.fulfill({json:{}});
 });
 const topNames=()=>page.locator('#projects > details.project > summary .project-name').allTextContents();
 const group=name=>page.locator('details.project').filter({has:page.locator('.project-name',{hasText:new RegExp('^'+name+'$')})});
 const titlesIn=name=>group(name).locator('.thread-title').allTextContents();
 const openGroup=name=>group(name).locator('summary').click();

 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');

 // Nothing from the old layout: no tool bar, running button, refresh button or footer.
 for(const selector of ['#providerSwitch','#runningSummary','#refresh','.side-foot'])assert.equal(await page.locator(selector).isVisible(),false,selector+' is hidden');
 assert.equal(await page.locator('#empty strong').textContent(),'继续你的工作');
 assert.equal(await page.locator('#threadProject').textContent(),'从左侧打开一条会话');
 assert.equal(await page.title(),'Work Anywhere');

 // Running and unread sessions of every tool stay on top, with their project and tool.
 assert.deepEqual(await page.locator('#runningTasks .thread-title').allTextContents(),['Claude running']);
 assert.equal(await page.locator('#runningTasks .thread-project-name').innerText(),'mat_llm');
 assert.equal(await page.locator('#runningTasks .thread-provider').getAttribute('data-provider'),'claude');
 assert.deepEqual(await page.locator('#completedTasks .thread-title').allTextContents(),['Gemini done']);
 assert.equal(await page.locator('#completedTasks .thread-provider').getAttribute('data-provider'),'gemini');

 // One group per folder whichever tool ran there, most recent first; same-named folders show their parent.
 assert.deepEqual(await topNames(),['mat_llm','work-anywhere','trading/MiniTrading','others/MiniTrading','notes']);
 assert.equal(await page.locator('#olderProjects > summary').innerText(),'更早的项目 · 2','folding counts folders, not projects: seven folders from ten projects');
 assert.deepEqual(await page.locator('#olderProjects details.project > summary .project-name').allTextContents(),['blog','old']);
 await openGroup('mat_llm');
 assert.deepEqual(await titlesIn('mat_llm'),['Codex mat','Claude idle'],'both tools, newest first; the running session is listed above only');
 assert.deepEqual(await group('mat_llm').locator('.thread-provider').evaluateAll(list=>list.map(n=>n.dataset.provider)),['codex','claude'],'every card shows its tool');
 assert.equal(await group('mat_llm').locator('.thread-project-name').count(),0,'cards inside a group do not repeat the project name');
 await openGroup('work-anywhere');
 assert.deepEqual(await titlesIn('work-anywhere'),['Gemini older'],'the unread session is listed above only');
 await openGroup('trading/MiniTrading');
 assert.deepEqual(await titlesIn('trading/MiniTrading'),['Trading codex','Trading claude']);
 await openGroup('notes');
 assert.deepEqual(await titlesIn('notes'),['Note 20','Note 19','Note 18','Note 17','Note 16','Note 15','Note 14','Note 13'],'eight at first, across tools');
 assert.equal(await group('notes').locator('.show-more').innerText(),'显示其余 2 个会话');

 // The open state belongs to the folder: it survives a list update that adds another tool's session there.
 listing.projects.push(project('gemini-mat','mat_llm','gemini','/home/u/mat_llm',[thread(23,'Gemini mat','gemini',320)]));
 await page.evaluate(()=>loadProjects(false));
 await page.waitForFunction(()=>projects.length===11);
 assert.equal(await group('mat_llm').evaluate(e=>e.open),true);
 assert.deepEqual(await titlesIn('mat_llm'),['Codex mat','Gemini mat','Claude idle']);

 // Search covers every tool and project.
 await page.fill('#sessionSearch','codex mat');
 assert.deepEqual(await page.locator('#searchResults .thread-title').allTextContents(),['Codex mat']);
 await page.fill('#sessionSearch','trading');
 assert.deepEqual(await page.locator('#searchResults .thread-title').allTextContents(),['Trading codex','Trading claude','Others trading']);
 await page.fill('#sessionSearch','');

 // A new task starts in the open session's folder.
 await group('trading/MiniTrading').locator('.thread').filter({hasText:'Trading claude'}).click();
 await page.waitForFunction(()=>selectedThread?.title==='Trading claude');
 await page.click('#newButton');
 assert.equal(await page.inputValue('#newProject'),'claude-trading','the open session\'s folder, not Claude\'s most recent project');
 await page.click('#newCancel');

 // On a phone the back button counts unread sessions other than the open one.
 await page.setViewportSize({width:390,height:844});
 assert.equal(await page.locator('#back').innerText(),'‹ 会话 · 1');
 await page.click('#back');
 await page.locator('#completedTasks .thread').click();
 await page.waitForFunction(()=>selectedThread?.title==='Gemini done');
 assert.equal(await page.locator('#back').innerText(),'‹ 会话','the open session is not counted');
 await page.click('#back');

 // Offline: the status line offers a retry that reloads the list at once.
 offline=true;await page.evaluate(()=>loadProjects(false));
 assert.equal(await page.locator('#connection').innerText(),'电脑未连接 · 重试');
 offline=false;const before=listHits;
 await page.click('#connection');
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='217 已连接',null,{timeout:1500});
 assert(listHits>before);

 assert.deepEqual(errors,[]);
 console.log('PASS: CLI list keeps the sections, merges each folder across tools, folds by folder, keeps open state per folder, searches across tools, starts new tasks in the open folder, counts unread on back, retries offline');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
```

- [ ] **Step 2: 运行，确认失败**

Run: `node scripts/test_mobile_cli_list.cjs`
Expected: FAIL，`AssertionError [ERR_ASSERTION]: #providerSwitch is hidden`

- [ ] **Step 3: 样式**

把 `.new-tool{margin:0}#newError{margin:14px 0 0}` 替换为

```css
.new-tool{margin:0}#newError{margin:14px 0 0}.cli-mode #refresh,.cli-mode #runningSummary,.cli-mode .side-foot,.cli-mode #providerSwitch{display:none!important}.status.retry{cursor:pointer;text-decoration:underline;text-underline-offset:3px}.thread-title>.thread-provider{margin-right:6px;vertical-align:-2px}
```

- [ ] **Step 4: 卡片的工具图标**

把 `  function threadButton(project,thread,showProject=false){` 替换为

```js
  // The tool that ran a session, as a small labelled icon.
  function providerBadge(project,thread){
    const provider=thread.provider||project.provider||(workspaceProvider==='multi'?'codex':workspaceProvider),brand=document.createElement('span');
    brand.className='thread-provider';brand.dataset.provider=provider;brand.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(providerIcons[provider]||providerIcons.codex)+'</svg>';
    brand.title=providerNames[provider]||'Codex';brand.setAttribute('aria-label',brand.title);brand.setAttribute('role','img');return brand;
  }
  function threadButton(project,thread,showProject=false,toolIcon=false){
```

再把 `threadButton` 里从 `name.className='thread-name';if(showProject){` 开始、到 `name.append(title);` 为止的这一段（同一行内）替换为

```js
name.className='thread-name';if(showProject){const context=document.createElement('span'),projectLabel=document.createElement('span');context.className='thread-project';projectLabel.className='thread-project-name';projectLabel.textContent=project.name;context.append(providerBadge(project,thread),projectLabel);name.append(context)}const title=document.createElement('span');title.className='thread-title';title.textContent=archived?thread.title.slice(0,-archivedSuffix.length):thread.title;if(toolIcon)title.prepend(providerBadge(project,thread));name.append(title);
```

（原来的图标代码搬进 `providerBadge`，行为不变。）

- [ ] **Step 5: 按目录合并的分组**

(a) 把 `  function visibleProjects(){return workspaceProvider==='multi'?projects.filter(p=>p.provider===activeProvider):projects}` 替换为

```js
  // Both workspaces list every project: the CLI workspace shows all of its tools together.
  function visibleProjects(){return projects}
```

(b) 在 `populateProjectGroup` 里，把 `    if(group._populated)return;group._populated=true;` 替换为

```js
    if(group._populated)return;group._populated=true;
    // A folder group's cards open each session with its own project, and show the tool instead of the project name.
    const card=thread=>project.owners?threadButton(project.owners.get(thread.id),thread,false,true):threadButton(project,thread);
```

并把同一函数里的 `frag.append(threadButton(project,thread))` 改为 `frag.append(card(thread))`，`rest.append(threadButton(project,thread))` 改为 `rest.append(card(thread))`。

(c) 在 `  function renderSidebar(){` 这一行之前插入：

```js
  // CLI workspaces: one group per folder, whichever tools ran there. A folder stands in for a project in
  // projectGroup(): its id keys the open state, its threads are every tool's sessions in the folder, and
  // owners maps each session back to its own project.
  function folderProjects(source=projects){
    const folders=new Map();
    for(const project of source){
      const key=project.root||project.id;let folder=folders.get(key);
      if(!folder){folder={id:'folder:'+key,name:project.name,root:project.root,threads:[],owners:new Map()};folders.set(key,folder)}
      for(const thread of project.threads){folder.threads.push(thread);folder.owners.set(thread.id,project)}
    }
    const list=[...folders.values()],label=folderLabels(list),names=list.map(label);
    list.forEach((folder,index)=>{folder.name=names[index]});
    return list;
  }
  // Phones: the back button counts the other sessions with unread results.
  function renderBackLabel(){
    const unread=Object.keys(completionUnread).filter(id=>id!==selectedThread?.id&&findThread(id)).length;
    $('back').textContent=unread?'‹ 会话 · '+unread:'‹ 会话';
    $('back').setAttribute('aria-label',unread?'返回会话列表，'+unread+' 个会话有新消息':'返回会话列表');
  }
```

(d) 在 `renderSidebar()` 里，把顶部分区循环中的这三行

```js
      const scoped=items.filter(e=>workspaceProvider!=='multi'||e.project.provider===activeProvider);
      if(!scoped.length)continue;const section=document.createElement('section'),head=document.createElement('div');section.className='activity-section';section.id=id;head.className='activity-heading';head.textContent=title+' · '+scoped.length;section.append(head);
      for(const {project,thread} of scoped)section.append(threadButton(project,thread,true));fragment.append(section);
```

替换为

```js
      if(!items.length)continue;const section=document.createElement('section'),head=document.createElement('div');section.className='activity-section';section.id=id;head.className='activity-heading';head.textContent=title+' · '+items.length;section.append(head);
      for(const {project,thread} of items)section.append(threadButton(project,thread,true));fragment.append(section);
```

(e) 同一函数里：

- 把 `foldProjects(visibleProjects())` 改为 `foldProjects(cliMode()?folderProjects():visibleProjects())`（即 `const {listed,older}=query?{listed:[],older:[]}:foldProjects(...)` 这一行）。
- 把 `    else nav.textContent='没有找到 '+agentName+' 项目';` 替换为 `    else nav.textContent=cliMode()?'还没有项目':'没有找到 '+agentName+' 项目';`。
- 把 `    nav.scrollTop=prevScroll;` 替换为 `    nav.scrollTop=prevScroll;if(cliMode())renderBackLabel();`。

- [ ] **Step 6: 列表刷新覆盖全部工具，打开会话时更新返回键**

在 `loadProjects` 中，把这几行

```js
      // The set of folded projects is part of the fingerprint: new activity alone can move a project in or out of the older group.
      // The order among listed groups is not, so terminals that keep rewriting their files do not redraw the sidebar.
      const scopedNext=next.filter(p=>workspaceProvider!=='multi'||p.provider===activeProvider);
      const fingerprint=JSON.stringify([activeProvider,scopedNext.map(p=>[p.id,p.name,p.threads.map(t=>[t.id,t.title,t.status,t.runtime_phase,t.model,t.queued_count,completionUnread[t.id]])]),foldProjects(scopedNext).older.map(p=>p.id).sort(),next.reduce((acc,p)=>acc+p.threads.filter(t=>isRunning(t)).length,0),Object.keys(completionUnread).length]);
```

替换为（列表不再按工具筛选，指纹覆盖全部工具的会话；CLI 模式按目录收纳，指纹里的收纳集合也按目录算，和侧栏一致）

```js
      // The set of folded groups is part of the fingerprint: new activity alone can move a group in or out of the older group.
      // The order among listed groups is not, so terminals that keep rewriting their files do not redraw the sidebar.
      // The CLI workspace folds folders across every tool, so the fingerprint folds the same groups the sidebar shows.
      const fingerprint=JSON.stringify([next.map(p=>[p.id,p.name,p.threads.map(t=>[t.id,t.title,t.status,t.runtime_phase,t.model,t.queued_count,completionUnread[t.id]])]),foldProjects(cliMode()?folderProjects(next):next).older.map(p=>p.id).sort(),next.reduce((acc,p)=>acc+p.threads.filter(t=>isRunning(t)).length,0),Object.keys(completionUnread).length]);
```

把 `$('projects').textContent='打开装有 Codex 的电脑后点击刷新。'` 替换为 `$('projects').textContent=cliMode()?'电脑未连接。':'打开装有 Codex 的电脑后点击刷新。'`。

把 `highlightActiveThread(thread.id);await showThread()}` 替换为 `highlightActiveThread(thread.id);if(cliMode())renderBackLabel();await showThread()}`。

- [ ] **Step 7: 离线重试**

把 `  function setConnection(text,kind){$('connection').textContent=text;$('connection').className='status '+kind}` 替换为

```js
  function setConnection(text,kind){
    const node=$('connection'),retry=cliMode()&&kind==='offline';
    node.textContent=retry?'电脑未连接 · 重试':text;node.className='status '+kind+(retry?' retry':'');
    if(retry){node.setAttribute('role','button');node.tabIndex=0}else{node.removeAttribute('role');node.removeAttribute('tabindex')}
  }
  $('connection').addEventListener('click',()=>{if($('connection').classList.contains('retry'))loadProjects(false)});
  $('connection').addEventListener('keydown',event=>{if((event.key==='Enter'||event.key===' ')&&$('connection').classList.contains('retry')){event.preventDefault();loadProjects(false)}});
```

- [ ] **Step 8: 空白页和页面标题**

在 `configureProvider` 里：

- 把 `    document.title='Work Anywhere · '+agentName;` 替换为

  ```js
      document.title=cliMode()&&!selectedThread?'Work Anywhere':'Work Anywhere · '+agentName;if(cliMode()&&!$('shell').classList.contains('chat-open'))$('threadProject').textContent='从左侧打开一条会话';
  ```

- 把 `$('projects').setAttribute('aria-label',agentName+' 项目和会话');` 替换为 `$('projects').setAttribute('aria-label',cliMode()?'项目和会话':agentName+' 项目和会话');`。
- 把 `$('empty').querySelector('strong').textContent='继续你的 '+agentName+' 工作';` 替换为 `$('empty').querySelector('strong').textContent=cliMode()?'继续你的工作':'继续你的 '+agentName+' 工作';`。

在 `resetChatPane` 里，把 `$('threadProject').textContent='从左侧打开 '+agentName+' 任务';` 替换为 `$('threadProject').textContent=cliMode()?'从左侧打开一条会话':'从左侧打开 '+agentName+' 任务';`。

（`chat-open` 的判断让「新任务执行中」页面的项目名不被覆盖。）

- [ ] **Step 9: 运行新测试，确认通过**

Run: `node scripts/test_mobile_cli_list.cjs`
Expected: `PASS: CLI list keeps the sections, merges each folder across tools, ...`

- [ ] **Step 10: 重写 `scripts/test_mobile_providers.cjs`（保持 CRLF）**

整个文件替换为下面的内容，写完后把换行转换为 CRLF：

```js
const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// The Codex Desktop workspace keeps its tool bar; the CLI workspace ('multi') drops it, lists every tool's
// projects together and picks the tool when a task is created.
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
 const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
 await page.route('**/*',async route=>{
 const path=new URL(route.request().url()).pathname;
 if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
 if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
 if(path.endsWith('/models'))return route.fulfill({json:{models:[{id:'model-a',name:'Model A'},{id:'model-b',name:'Model B'}]}});
 if(path==='/api/codex/projects')return route.fulfill({json:{projects:[{id:'p',name:'Project',threads:[{id:'11111111-1111-1111-1111-111111111111',title:'First',model:'model-a',status:{type:'idle'}}]}]}});
 if(path.includes('/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
 return route.fulfill({json:{status:'waiting'}});
 });
 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 assert.equal(await page.locator('#providerSwitch svg').count(),3);assert(await page.locator('#providerSwitch [data-provider="codex"]').isEnabled());
 assert(await page.locator('#refresh').isVisible(),'the Codex Desktop page keeps its refresh button');
 await page.evaluate(()=>{
  projects=[{id:'claude-project',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[{id:'11111111-1111-1111-1111-111111111111',title:'Claude history',provider:'claude',model:'default',status:{type:'idle'},updated_at:100}]}, {id:'codex-project',name:'robot_rl',provider:'codex',root:'/home/u/robot_rl',threads:[{id:'22222222-2222-2222-2222-222222222222',title:'Codex history',provider:'codex',model:'gpt-test',status:{type:'idle'},updated_at:200}]}];
  modelList=[{id:'default',name:'Claude default',provider:'claude'},{id:'sonnet',name:'Sonnet',provider:'claude'},{id:'default',name:'Codex default',provider:'codex'},{id:'gpt-test',name:'GPT test',provider:'codex'}];
  configureWorkspace({provider:'multi',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini · 待登录',ready:false}]});renderSidebar();refreshNewProjects();
 });
 assert.equal(await page.locator('#providerSwitch').isVisible(),false,'no tool bar on the CLI workspace');
 assert.deepEqual(await page.locator('.project summary .project-name').allTextContents(),['robot_rl','mat_llm'],'every tool\'s projects are listed together');
 await page.locator('.project summary').first().click();await page.getByRole('button',{name:'Codex history',exact:true}).click();
 assert.equal(await page.locator('#threadTitle').innerText(),'Codex history');
 assert.equal(await page.locator('#modelSelect option[value="sonnet"]').count(),0);
 await page.click('#back');await page.click('#newButton');
 assert.equal(await page.locator('#newDialog h2').innerText(),'新建任务');
 assert.deepEqual(await page.locator('#newTool button').evaluateAll(list=>list.map(b=>b.dataset.provider)),['codex','claude'],'tools that are not ready are not offered');
 assert.equal(await page.locator('#newTool [aria-pressed="true"]').getAttribute('data-provider'),'codex','the last tool used is the default');
 assert.equal(await page.locator('#newProject').inputValue(),'codex-project');
 await page.click('#newCancel');await page.setViewportSize({width:320,height:700});assert(await page.evaluate(()=>document.documentElement.scrollWidth===320));
 assert.deepEqual(errors,[]);console.log('PASS: Codex Desktop keeps its tool bar; CLI lists every tool\'s projects together, filters models by the open session, offers only ready tools for new tasks, 320px');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
```

（桌面版工作区只有 Codex 就绪，`activeProvider` 被纠正为 `codex`；切换到 CLI 后仍是 `codex`，所以新建默认 Codex。）

- [ ] **Step 11: 更新 `scripts/test_mobile_streaming.cjs`（CLI 模式没有工具切换）**

删除以下整段：

```js
    // Verify switching provider on desktop clears the previous provider's open chat pane.
    await page.setViewportSize({ width: 1100, height: 800 });
    await page.locator('#providerSwitch [data-provider="claude"]').click();
    await page.waitForFunction(() => !document.querySelector('#empty').classList.contains('hidden')
      && document.querySelector('#composerWrap').classList.contains('hidden')
      && document.querySelectorAll('#messages .bubble').length === 0);

```

并把最后的 PASS 文字中的 `, desktop provider reset` 删除。其余断言不变（这个测试只有一个项目，按目录合并后仍是一个分组）。

- [ ] **Step 12: 更新 `scripts/test_mobile_project_fold.cjs`（CLI 模式按目录计算）**

把从 ` // CLI workspace: folding counts only the projects of the tool on screen.` 开始、到 ` assert.deepEqual(await topNames(),['P1','P2','P3']);` 为止的整段替换为

```js
 // CLI workspace: every tool's projects are listed together, so folding counts all ten folders.
 listing={provider:'multi',providers:[{id:'codex',name:'Codex',ready:true},{id:'claude',name:'Claude Code',ready:true}],
  projects:[...range(1,3).map(i=>project(i,'codex')),...range(4,10).map(i=>project(i,'claude'))]};
 page=await openPage({viewport:{width:1280,height:900}});
 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 assert.deepEqual(await topNames(),['P1','P2','P3','P4','P5'],'ten projects across two tools: five listed');
 assert.equal(await olderLabel(),'更早的项目 · 5');
```

并把最后 PASS 文字中的 `counted per tool` 改为 `counted across tools`。

- [ ] **Step 13: 更新 `apps/mobile/README.md`（保持 CRLF）**

把 `新建任务时在同一个对话框里选择工具、项目和模型后直接开始。` 替换为

```markdown
新建任务时在同一个对话框里选择工具、项目和模型后直接开始；会话列表不分工具，同一目录下各工具的会话合并在一个项目分组里。两种工作区的侧栏都只直接列出最近活动的 5 个项目，项目超过 6 个时其余收进「更早的项目」。
```

- [ ] **Step 14: 换行规范化，运行全部浏览器测试**

只对 `apps/mobile/index.html` 运行换行规范化；按本任务开头的「换行」检查其他文件。
Expected: 全部 17 个浏览器测试为 `ok`（含 `test_mobile_cli_list.cjs`）。

- [ ] **Step 15: Commit**

```bash
git add apps/mobile/index.html apps/mobile/README.md scripts/test_mobile_cli_list.cjs scripts/test_mobile_providers.cjs scripts/test_mobile_streaming.cjs scripts/test_mobile_project_fold.cjs
git commit -m "List every CLI tool's sessions together, one group per folder

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: 全量验证、视觉检查、发布

**Files:** 不改仓库文件（截图脚本放在仓库外的临时目录）。

- [ ] **Step 1: 全量测试**

```sh
for t in scripts/test_*.cjs; do node "$t" >/dev/null 2>&1 && echo "ok   $t" || echo "FAIL $t"; done
/home/jghuang/anaconda3/bin/python3 -m unittest discover -s scripts -p 'test_*.py'
/home/jghuang/anaconda3/bin/python3 -m unittest discover -s services/runner -p 'test_*.py'
git -c core.whitespace=cr-at-eol diff main --check
file apps/mobile/index.html
```

Expected: 浏览器测试全部 `ok`；Python 测试 `OK`；`diff --check` 无输出；`file` 输出包含 `with CRLF line terminators`，且不出现 `with CRLF, LF line terminators`。

- [ ] **Step 2: 检查新增样式只用了主题变量**

```sh
grep -o '\.compose-error{[^}]*}' apps/mobile/index.html
grep -o '\.status\.retry{[^}]*}\|\.thread-title>\.thread-provider{[^}]*}\|\.project-fold{[^}]*}\|\.project-fold>summary{[^}]*}' apps/mobile/index.html
```

Expected: `.compose-error` 为 `color:var(--warn);background:var(--warn-soft)`（与 `.handoff-note` 相同，主题改版时已核对 ≥ 4.5:1）；其余规则只出现 `var(--line)`、`var(--muted)`，没有写死的颜色。

- [ ] **Step 3: 截图（含项目收纳）**

把下面的脚本保存为仓库外的 `shot_cli.cjs`（例如 `$(mktemp -d)/shot_cli.cjs`），在仓库根目录运行 `node <脚本路径> <输出目录>`：

```js
// Usage (from the repo root): node shot_cli.cjs <output-dir>
const fs=require('fs'),path=require('path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE);
const out=process.argv[2];fs.mkdirSync(out,{recursive:true});
const now=Math.floor(Date.now()/1000);
const t=(id,title,provider,ago,extra={})=>({id,title,provider,model:'default',status:{type:'idle'},updated_at:now-ago,...extra});
// CLI: seven folders from nine projects, so five are listed and two are folded.
const cli={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}],projects:[
 {id:'c1',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[t('t1','整理实验结果并写进展报告','claude',60,{status:{type:'active'},runtime_phase:'running',queued_count:1}),t('t2','修复数据加载的内存泄漏','claude',3600)]},
 {id:'x0',name:'mat_llm',provider:'codex',root:'/home/u/mat_llm',threads:[t('t6','补充评测脚本','codex',1800)]},
 {id:'g1',name:'work-anywhere',provider:'gemini',root:'/home/u/work-anywhere',threads:[t('t5','页面改版','gemini',600,{desktop_unread:true}),t('t7','整理接口文档','gemini',5400)]},
 {id:'x1',name:'MiniTrading',provider:'codex',root:'/home/u/others/MiniTrading',threads:[t('t3','回测脚本加手续费','codex',7200)]},
 {id:'x2',name:'MiniTrading',provider:'codex',root:'/home/u/trading/MiniTrading',threads:[t('t4','整理交易日志','codex',86400)]},
 ...['notes','blog','paper'].map((name,k)=>({id:'n'+k,name,provider:'claude',root:'/home/u/'+name,threads:[t('n'+k+'t',name+' 的会话','claude',172800*(k+1))]}))]};
// Codex Desktop: nine projects, so the Windows sidebar folds four of them.
const desktop={projects:Array.from({length:9},(_,k)=>({id:'p'+k,name:'project-'+(k+1),threads:[t('00000000-0000-4000-8000-'+String(k).padStart(12,'0'),'Task '+(k+1),undefined,(k+1)*7200)]}))};
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
 for(const theme of ['gemini-light','gemini-dark','classic'])for(const [w,h] of [[1440,900],[390,844]])for(const [kind,listing] of [['cli',cli],['desktop',desktop]]){
  const page=await browser.newPage({viewport:{width:w,height:h},isMobile:w<700});
  await page.addInitScript(t=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-theme',t)},theme);
  await page.route('**/*',route=>{const request=route.request(),p=new URL(request.url()).pathname;
   if(p==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(p==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   if(p==='/api/codex/projects')return route.fulfill({json:listing});
   if(p==='/api/codex/models')return route.fulfill({json:{models:[{id:'sonnet',name:'Sonnet',provider:'claude'},{id:'gpt-test',name:'GPT test',provider:'codex'}]}});
   if(request.method()==='POST')return route.fulfill({status:409,json:{error:'这条会话正在本机工具中运行，请等待完成后再续聊'}});
   if(p.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[{id:'u',role:'user',text:'继续'},{id:'a',role:'assistant',text:'好的，已经完成第一步。'}],next_cursor:null}});
   return route.fulfill({json:{}})});
  const name=s=>path.join(out,theme+'-'+w+'-'+kind+'-'+s+'.png');
  await page.goto('http://workanywhere.test/');await page.waitForSelector('#olderProjects');
  await page.locator('#projects > details.project > summary').first().click();
  await page.screenshot({path:name('list')});
  await page.click('#olderProjects > summary');await page.locator('#olderProjects details.project > summary').first().click();
  await page.screenshot({path:name('fold')});
  if(kind==='cli'){
   await page.locator('#projects > details.project .thread').first().click();await page.waitForSelector('[data-message-id="a"]');
   await page.fill('#reply','再试一次');await page.click('#send');await page.waitForSelector('#composeError:not(.hidden)');
   await page.screenshot({path:name('error')});
   if(w<700)await page.click('#back');
   await page.click('#newButton');await page.screenshot({path:name('new')});
  }
  await page.close();
 }
 await browser.close();
})().catch(e=>{console.error(e);process.exitCode=1});
```

`auto` 跟随系统，取值与 `gemini-light` / `gemini-dark` 相同，不单独截图。

Expected: 输出目录里有 36 张图。逐张检查：
- CLI 列表：顶部分区的卡片显示项目名和工具图标；目录分组里的卡片标题前有工具图标、不重复项目名；同名目录显示「上级目录/目录名」。
- 收纳（两种工作区）：第 5 个分组下方有一条分隔线，下面是「更早的项目 · N」，文字比项目名淡但清晰可读；展开后箭头朝下，里面的项目行与上方对齐、项目名不是次要色；深色主题下分隔线可见。
- 错误条可读；新建弹窗的工具按钮、项目、模型排列整齐；手机宽度下没有横向滚动，收纳标题行与项目行同高。

有问题回到对应任务修正并重新运行测试。

- [ ] **Step 4: 发布（先征得用户同意）**

向用户说明：只发布网页；桥接不改、不重启；Windows 用户的发送和新建不变，但侧栏也会收纳（项目超过 6 个时，第 6 个起收进「更早的项目」）。用户同意后：

```sh
/home/jghuang/anaconda3/bin/python3 scripts/publish_cloud.py --deploy --from-head
/home/jghuang/anaconda3/bin/python3 scripts/publish_cloud.py
```

Expected: 两条命令都输出 JSON；第二条（只读查看线上版本）里 `hashes` 中 `apps/mobile/index.html` 的值与第一条发布结果中的值相同。发布被拒绝（基线冲突）时不要用 `--prepare` 跳过，按 `docs/CLOUD-PUBLISH.md` 先合并线上改动。
