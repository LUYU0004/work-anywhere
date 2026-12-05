# CLI 模式交互简化 — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 217 的命令行工作区（页面收到 `provider: 'multi'`）去掉发送确认、合并新建流程、把会话列表改为跨工具的「最近」平铺列表；Windows Codex 桌面版工作区保持不变。

**Architecture:** 单文件页面 `apps/mobile/index.html`。`cliMode()` 判断工作区类型，`<html>` 上的 `cli-mode` 类负责 CLI 模式下的显示与隐藏；只在发送、新建、侧栏渲染和顶栏几处分支。桥接和云端 API 不改。

**Tech Stack:** 原生 HTML/CSS/JS；Playwright 浏览器测试；设计文档 `docs/superpowers/specs/2026-12-05-cli-mode-simplification-design.md`。

## Global Constraints

- 只改 `apps/mobile/index.html`、`apps/mobile/README.md` 和 `scripts/*.cjs`；`services/` 下的桥接和云端 API 不改。
- CLI 模式 ⇔ `workspaceProvider === 'multi'`，统一用 `cliMode()` 判断。
- Windows 桌面版模式的界面和行为不变。以下测试不改且必须通过：`test_activity_popup`、`test_desktop_enter_send`、`test_mobile_jobs`、`test_mobile_markdown`、`test_mobile_model_menu`、`test_mobile_models`、`test_mobile_navigation`、`test_mobile_session_list`、`test_mobile_sidebar`、`test_mobile_sync`、`test_mobile_theme`。
- CLI 模式的回复请求固定为 `mode: 'queue'`、`confirmed: true`；新建请求固定为 `mode: 'immediate'`、`confirmed: true`。
- CLI 模式的流程里不调用 `alert()`。
- 新增样式只使用主题已有变量（`--warn`、`--warn-soft`、`--warn-line`、`--ink`、`--search-bg`、`--search-border`），不写死颜色。
- 界面文字逐字使用：「发送」「排队发送」「在网页继续」「发送失败：」「＋ 新建任务」「新建任务」「开始执行」「工具」「模型」「默认」「全部项目」「显示更早的 N 个会话」「电脑未连接 · 重试」「‹ 会话」「‹ 会话 · N」「继续你的工作」「Work Anywhere」。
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
  - `fillNewDialog(): void` — 按 `newTool` 重建工具按钮、项目和模型选项；项目优先保留与原选择相同的目录，否则取最近活动的项目。
  - `fillNewModels(): void`、`newError(text): void`、`newTool: string|null`、`toolProjects(tool): project[]`。

- [ ] **Step 1: 在 `scripts/test_mobile_cli_send.cjs` 追加新建任务的测试**

在 `assert.deepEqual(errors,[]);` 这一行之前插入：

```js
 // New task: pick tool, project and model in one dialog, then start without a confirmation step.
 listing.projects.push(
  {id:'claude-trading',name:'MiniTrading',provider:'claude',root:'/home/u/trading/MiniTrading',threads:[{id:'33333333-3333-3333-3333-333333333333',title:'Claude trading',provider:'claude',status:{type:'idle'},updated_at:100}]},
  {id:'codex-mat',name:'mat_llm',provider:'codex',root:'/home/u/mat_llm',threads:[{id:'44444444-4444-4444-4444-444444444444',title:'Codex mat',provider:'codex',status:{type:'idle'},updated_at:250}]},
  {id:'codex-trading',name:'MiniTrading',provider:'codex',root:'/home/u/trading/MiniTrading',threads:[{id:'55555555-5555-5555-5555-555555555555',title:'Codex trading',provider:'codex',status:{type:'idle'},updated_at:200}]},
  {id:'codex-others',name:'MiniTrading',provider:'codex',root:'/home/u/others/MiniTrading',threads:[{id:'66666666-6666-6666-6666-666666666666',title:'Codex others',provider:'codex',status:{type:'idle'},updated_at:150}]});
 await page.evaluate(()=>loadProjects(false));
 await page.click('#newButton');
 assert.equal(await page.locator('#newDialog h2').innerText(),'新建任务');
 assert.equal(await page.locator('#newReview').innerText(),'开始执行');
 assert.deepEqual(await page.locator('#newTool button').evaluateAll(list=>list.map(b=>[b.dataset.provider,b.getAttribute('aria-pressed')])),[['codex','false'],['gemini','false'],['claude','true']]);
 assert.deepEqual(await page.locator('#newProject option').allTextContents(),['mat_llm','MiniTrading']);
 assert.deepEqual(await page.locator('#newModel option').allTextContents(),['默认','Sonnet']);

 await page.click('#newTool [data-provider="codex"]');
 assert.deepEqual(await page.locator('#newProject option').allTextContents(),['mat_llm','trading/MiniTrading','others/MiniTrading']);
 assert.equal(await page.inputValue('#newProject'),'codex-mat','switching tools keeps the same folder');
 assert.deepEqual(await page.locator('#newModel option').allTextContents(),['默认','GPT test']);
 assert.equal(await page.evaluate(()=>localStorage.getItem('workanywhere-provider')),'codex');
 await page.selectOption('#newProject','codex-trading');await page.selectOption('#newModel','gpt-test');
 await page.fill('#newTask','整理交易日志');
 const before=posts.length;await page.click('#newReview');
 await page.waitForFunction(()=>!document.querySelector('#newDialog').open);
 assert.equal(await confirmOpen(),false,'starting a task never opens the confirmation dialog');
 assert.equal(posts.length,before+1);
 assert.equal(posts.at(-1).path,'/api/codex/projects/codex-trading/threads');
 assert.deepEqual(posts.at(-1).body,{text:'整理交易日志',confirmed:true,model:'gpt-test',mode:'immediate'});
 assert.equal(await page.locator('#threadTitle').innerText(),'新任务执行中');

 await page.click('#newButton');
 assert.equal(await page.locator('#newTool [aria-pressed="true"]').getAttribute('data-provider'),'codex','the last tool is remembered');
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
  let newTool=null;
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
    const list=toolProjects(newTool),label=folderLabels(list),select=$('newProject'),previousRoot=projects.find(p=>p.id===select.value)?.root;
    select.replaceChildren();for(const project of list)select.add(new Option(label(project),project.id));
    const chosen=list.find(p=>p.root&&p.root===previousRoot)||list[0];if(chosen)select.value=chosen.id;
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
$('newButton').onclick=()=>{if(cliMode()){newTool=workspaceTools.includes(activeProvider)?activeProvider:(workspaceTools[0]||null);$('newProject').value='';$('newModel').value='';newError(projects.length?'':'电脑尚未连接');fillNewDialog();void loadModels().then(()=>{if($('newDialog').open)fillNewModels()});$('newDialog').showModal();return}
```

把 `$('newReview').onclick=()=>{` 替换为

```js
$('newReview').onclick=()=>{if(cliMode()){const project=projects.find(p=>p.id===$('newProject').value),text=$('newTask').value.trim();if(!project){newError('请选择项目');return}if(!text){newError('请填写任务内容');$('newTask').focus();return}pending={kind:'new',projectId:project.id,projectName:project.name,text,model:$('newModel').value};void submitDirect($('newReview'),newError,'immediate',()=>{$('newDialog').close();$('newTask').value=''});return}
```

把 `$('reply').addEventListener('input',()=>{resizeReply();composeError('')});` 替换为

```js
$('reply').addEventListener('input',()=>{resizeReply();composeError('')});$('newTask').addEventListener('input',()=>newError(''));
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

### Task 3: CLI 会话列表（跨工具的最近列表）

**Files:**
- Modify: `apps/mobile/index.html`
- Modify: `apps/mobile/README.md`
- Create: `scripts/test_mobile_cli_list.cjs`
- Modify: `scripts/test_mobile_providers.cjs`（重写）、`scripts/test_mobile_streaming.cjs`、`scripts/test_mobile_handoff.cjs`

**Interfaces:**
- Consumes: `cliMode()`（Task 1）；`folderLabels(list)`、`fillNewDialog()`（Task 2）。
- Produces:
  - `projectFilter: string` — 当前筛选的目录（`root`，`''` 为全部）；`recentLimit: number` — 当前显示条数，默认 30。
  - `folders(): {key, name, root, latest}[]` — 按目录合并后的项目，按最近活动降序。
  - `renderRecent()`、`renderProjectFilter(list, label)`、`renderBackLabel()`。
  - `threadButton(project, thread, showProject=false, projectName=project.name)` — 新增第 4 个参数，卡片上显示的项目名。

- [ ] **Step 1: 写失败的测试 `scripts/test_mobile_cli_list.cjs`**

```js
const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// The CLI workspace shows one list of every session across tools and projects, newest first.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:900}});page.setDefaultTimeout(5000);
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
 const id=n=>String(n).padStart(8,'0')+'-0000-0000-0000-000000000000';
 const thread=(n,title,provider,updated,extra={})=>({id:id(n),title,provider,model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:updated,...extra});
 const listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}],projects:[
  {id:'claude-mat',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[thread(1,'Claude idle','claude',300),thread(2,'Claude running','claude',500,{status:{type:'active'},runtime_phase:'running',queued_count:1})]},
  {id:'codex-mat',name:'mat_llm',provider:'codex',root:'/home/u/mat_llm',threads:[thread(3,'Codex old','codex',100)]},
  {id:'gemini-wa',name:'work-anywhere',provider:'gemini',root:'/home/u/work-anywhere',threads:[thread(4,'Gemini done','gemini',400,{desktop_unread:true})]},
  {id:'codex-others',name:'MiniTrading',provider:'codex',root:'/home/u/others/MiniTrading',threads:[thread(5,'Others trading','codex',50)]},
  {id:'claude-trading',name:'MiniTrading',provider:'claude',root:'/home/u/trading/MiniTrading',threads:[thread(6,'Trading claude','claude',60)]},
  {id:'claude-bulk',name:'bulk',provider:'claude',root:'/home/u/bulk',threads:Array.from({length:35},(_,i)=>thread(100+i,'Bulk '+i,'claude',1+i))}]};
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
 const titles=()=>page.locator('#recentList .thread-title').allTextContents();
 const card=title=>page.locator('#recentList .thread').filter({has:page.locator('.thread-title',{hasText:new RegExp('^'+title+'$')})});

 await page.goto('http://workanywhere.test/');await page.waitForSelector('#recentList .thread');

 // Nothing from the old layout: no tool bar, running button, refresh button or footer.
 for(const selector of ['#providerSwitch','#runningSummary','#refresh','.side-foot'])assert.equal(await page.locator(selector).isVisible(),false,selector+' is hidden');
 assert.equal(await page.locator('#empty strong').innerText(),'继续你的工作');
 assert.equal(await page.title(),'Work Anywhere');

 // Every tool and project in one list, newest first, 30 at a time.
 assert.deepEqual((await titles()).slice(0,6),['Claude running','Gemini done','Claude idle','Codex old','Trading claude','Others trading']);
 assert.equal(await page.locator('#recentList .thread').count(),30);
 assert.equal(await page.locator('#recentList .show-more').innerText(),'显示更早的 11 个会话');
 await page.click('#recentList .show-more');
 assert.equal(await page.locator('#recentList .thread').count(),41);
 assert.equal(await page.locator('#recentList .show-more').count(),0);
 assert.equal(await page.locator('#recentList .thread-provider').count(),41,'every card shows its tool');
 assert.equal(await card('Codex old').locator('.thread-provider').getAttribute('data-provider'),'codex');

 // Status stays on the card instead of moving it to another section.
 assert.equal(await card('Claude running').locator('.task-label').innerText(),'运行中 · 1 待执行');
 assert.equal(await card('Gemini done').locator('.done-dot').count(),1);

 // One folder is one project whichever tool ran in it; same-named folders show their parent.
 assert.equal(await card('Codex old').locator('.thread-project-name').innerText(),'mat_llm');
 assert.equal(await card('Others trading').locator('.thread-project-name').innerText(),'others/MiniTrading');
 assert.equal(await card('Trading claude').locator('.thread-project-name').innerText(),'trading/MiniTrading');
 assert.deepEqual(await page.locator('#projectFilter option').allTextContents(),['全部项目','mat_llm','work-anywhere','trading/MiniTrading','others/MiniTrading','bulk']);
 await page.selectOption('#projectFilter','/home/u/mat_llm');
 assert.deepEqual(await titles(),['Claude running','Claude idle','Codex old']);
 await page.selectOption('#projectFilter','');

 // Search covers every tool and project.
 await page.fill('#sessionSearch','codex old');assert.deepEqual(await titles(),['Codex old']);
 await page.fill('#sessionSearch','others');assert.deepEqual(await titles(),['Others trading']);
 await page.fill('#sessionSearch','');

 // A session that stops running keeps its place and turns unread.
 const running=listing.projects[0].threads[1];running.status={type:'idle'};running.runtime_phase='idle';running.queued_count=0;
 await page.evaluate(()=>loadProjects(false));
 assert.equal((await titles())[0],'Claude running');
 assert.equal(await card('Claude running').locator('.task-label').count(),0);
 assert.equal(await card('Claude running').locator('.done-dot').count(),1);

 // On a phone the back button counts unread sessions other than the open one.
 await page.setViewportSize({width:390,height:844});
 await card('Claude idle').click();
 await page.waitForFunction(()=>document.querySelector('#shell').classList.contains('chat-open'));
 assert.equal(await page.locator('#back').innerText(),'‹ 会话 · 2');
 await page.click('#back');

 // Offline: the status line offers a retry that reloads the list at once.
 offline=true;await page.evaluate(()=>loadProjects(false));
 assert.equal(await page.locator('#connection').innerText(),'电脑未连接 · 重试');
 offline=false;const before=listHits;
 await page.click('#connection');
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='217 已连接',null,{timeout:1500});
 assert(listHits>before);

 assert.deepEqual(errors,[]);
 console.log('PASS: CLI list mixes tools newest first, pages by 30, keeps status in place, merges folders, filters by project, searches across tools, counts unread on back, retries offline');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
```

- [ ] **Step 2: 运行，确认失败**

Run: `node scripts/test_mobile_cli_list.cjs`
Expected: FAIL，`TimeoutError: page.waitForSelector: Timeout 5000ms exceeded`（等待 `#recentList .thread`）

- [ ] **Step 3: 标记和样式**

把 `<nav id="projects" class="projects"` 替换为（筛选框放在搜索框和列表之间）

```html
<div class="project-filter-wrap"><select id="projectFilter" aria-label="按项目筛选"><option value="">全部项目</option></select></div><nav id="projects" class="projects"
```

把 `.new-tool{margin:0}#newError{margin:14px 0 0}` 替换为

```css
.new-tool{margin:0}#newError{margin:14px 0 0}.project-filter-wrap{display:none}.cli-mode .project-filter-wrap{display:block;margin:0 16px 8px}#projectFilter{height:40px;padding:0 14px;border:1px solid var(--search-border);border-radius:999px;background:var(--search-bg);color:var(--ink);font-size:14px}.cli-mode #refresh,.cli-mode #runningSummary,.cli-mode .side-foot,.cli-mode #providerSwitch{display:none!important}.status.retry{cursor:pointer;text-decoration:underline;text-underline-offset:3px}@media(max-width:700px){#projectFilter{font-size:16px}}
```

- [ ] **Step 4: 卡片显示合并后的项目名**

把 `function threadButton(project,thread,showProject=false){` 替换为 `function threadButton(project,thread,showProject=false,projectName=project.name){`。

把 `projectLabel.textContent=project.name;` 替换为 `projectLabel.textContent=projectName;`。

- [ ] **Step 5: 最近列表**

把 `function renderSidebar(){` 替换为

```js
  // CLI workspaces: one list of every session, newest first; status badges change in place.
  let projectFilter='',recentLimit=30;
  function folders(){
    const map=new Map();
    for(const project of projects){const key=project.root||project.id,entry=map.get(key)||{key,name:project.name,root:project.root,latest:0};entry.latest=Math.max(entry.latest,latestActivity(project));map.set(key,entry)}
    return [...map.values()].sort((a,b)=>b.latest-a.latest);
  }
  function renderProjectFilter(list,label){
    const select=$('projectFilter'),fingerprint=JSON.stringify(list.map(folder=>[folder.key,label(folder)]));
    if(select._fingerprint!==fingerprint){select._fingerprint=fingerprint;select.replaceChildren(new Option('全部项目',''));for(const folder of list)select.add(new Option(label(folder),folder.key))}
    select.value=projectFilter;
  }
  function renderBackLabel(){
    const unread=Object.keys(completionUnread).filter(id=>id!==selectedThread?.id&&findThread(id)).length;
    $('back').textContent=unread?'‹ 会话 · '+unread:'‹ 会话';
    $('back').setAttribute('aria-label',unread?'返回会话列表，'+unread+' 个会话有新消息':'返回会话列表');
  }
  function renderRecent(){
    const nav=$('projects'),prevScroll=nav.scrollTop||0,query=$('sessionSearch').value.trim().toLowerCase();
    const list=folders(),label=folderLabels(list);
    if(projectFilter&&!list.some(folder=>folder.key===projectFilter))projectFilter='';
    renderProjectFilter(list,label);
    const entries=projects.flatMap(project=>project.threads.map(thread=>({project,thread})))
      .filter(({project})=>!projectFilter||(project.root||project.id)===projectFilter)
      .filter(({project,thread})=>!query||(thread.title||'').toLowerCase().includes(query)||label(project).toLowerCase().includes(query))
      .sort((a,b)=>byRecent(a.thread,b.thread));
    const limit=Math.max(recentLimit,entries.findIndex(({thread})=>thread.id===selectedThread?.id)+1);
    const section=document.createElement('section');section.className='activity-section';section.id='recentList';
    for(const {project,thread} of entries.slice(0,limit))section.append(threadButton(project,thread,true,label(project)));
    if(entries.length>limit){const more=document.createElement('button');more.type='button';more.className='show-more';more.textContent='显示更早的 '+Math.min(30,entries.length-limit)+' 个会话';more.onclick=()=>{recentLimit=limit+30;renderSidebar()};section.append(more)}
    if(!entries.length){const empty=document.createElement('div');empty.className='search-empty';empty.textContent=query?'没有找到匹配的会话':'还没有会话';section.append(empty)}
    nav.replaceChildren(section);nav.scrollTop=prevScroll;renderBackLabel();
  }
  $('projectFilter').addEventListener('change',()=>{projectFilter=$('projectFilter').value;recentLimit=30;renderSidebar();$('projects').scrollTop=0});
  function renderSidebar(){if(cliMode())return renderRecent();
```

把 `$('sessionSearch').addEventListener('input',()=>{renderSidebar();$('projects').scrollTop=0});` 替换为

```js
$('sessionSearch').addEventListener('input',()=>{recentLimit=30;renderSidebar();$('projects').scrollTop=0});
```

- [ ] **Step 6: 列表刷新覆盖全部工具，打开会话时更新返回键**

在 `loadProjects` 中把 `next.filter(p=>workspaceProvider!=='multi'||p.provider===activeProvider).map(` 替换为 `next.map(`（CLI 列表显示全部工具，指纹必须覆盖全部工具的会话）。

把 `$('projects').textContent='打开装有 Codex 的电脑后点击刷新。'` 替换为 `$('projects').textContent=cliMode()?'电脑未连接。':'打开装有 Codex 的电脑后点击刷新。'`。

把 `highlightActiveThread(thread.id);await showThread()}` 替换为 `highlightActiveThread(thread.id);if(cliMode())renderBackLabel();await showThread()}`。

- [ ] **Step 7: 离线重试**

把 `function setConnection(text,kind){$('connection').textContent=text;$('connection').className='status '+kind}` 替换为

```js
  function setConnection(text,kind){
    const node=$('connection'),retry=cliMode()&&kind==='offline';
    node.textContent=retry?'电脑未连接 · 重试':text;node.className='status '+kind+(retry?' retry':'');
    if(retry){node.setAttribute('role','button');node.tabIndex=0}else{node.removeAttribute('role');node.removeAttribute('tabindex')}
  }
  $('connection').addEventListener('click',()=>{if($('connection').classList.contains('retry'))loadProjects(false)});
  $('connection').addEventListener('keydown',event=>{if((event.key==='Enter'||event.key===' ')&&$('connection').classList.contains('retry')){event.preventDefault();loadProjects(false)}});
```

- [ ] **Step 8: 空白页、页面标题，以及新建弹窗默认取筛选的项目**

把 `document.title='Work Anywhere · '+agentName;` 替换为

```js
document.title=cliMode()&&!selectedThread?'Work Anywhere':'Work Anywhere · '+agentName;if(cliMode()&&!$('shell').classList.contains('chat-open'))$('threadProject').textContent='从左侧打开一条会话';
```

把 `$('projects').setAttribute('aria-label',agentName+' 项目和会话');` 替换为 `$('projects').setAttribute('aria-label',cliMode()?'最近会话':agentName+' 项目和会话');`。

把 `$('empty').querySelector('strong').textContent='继续你的 '+agentName+' 工作';` 替换为 `$('empty').querySelector('strong').textContent=cliMode()?'继续你的工作':'继续你的 '+agentName+' 工作';`。

在 `fillNewDialog` 中把 `const chosen=list.find(p=>p.root&&p.root===previousRoot)||list[0];` 替换为

```js
const chosen=list.find(p=>p.root&&p.root===previousRoot)||list.find(p=>p.root&&p.root===projectFilter)||list[0];
```

- [ ] **Step 9: 运行新测试，确认通过**

Run: `node scripts/test_mobile_cli_list.cjs`
Expected: `PASS: CLI list mixes tools newest first, ...`

- [ ] **Step 10: 重写 `scripts/test_mobile_providers.cjs`**

整个文件替换为：

```js
const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// The Codex Desktop workspace keeps its tool bar; the CLI workspace ('multi') drops it, lists every tool's
// sessions together and picks the tool when a task is created.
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
 assert.deepEqual(await page.locator('#recentList .thread-title').allTextContents(),['Codex history','Claude history']);
 await page.getByRole('button',{name:'Codex history',exact:true}).click();
 assert.equal(await page.locator('#threadTitle').innerText(),'Codex history');
 assert.equal(await page.locator('#modelSelect option[value="sonnet"]').count(),0);
 await page.click('#back');await page.click('#newButton');
 assert.equal(await page.locator('#newDialog h2').innerText(),'新建任务');
 assert.deepEqual(await page.locator('#newTool button').evaluateAll(list=>list.map(b=>b.dataset.provider)),['codex','claude'],'tools that are not ready are not offered');
 assert.equal(await page.locator('#newTool [aria-pressed="true"]').getAttribute('data-provider'),'codex','the last tool used is the default');
 assert.equal(await page.locator('#newProject').inputValue(),'codex-project');
 await page.click('#newCancel');await page.setViewportSize({width:320,height:700});assert(await page.evaluate(()=>document.documentElement.scrollWidth===320));
 assert.deepEqual(errors,[]);console.log('PASS: Codex Desktop keeps its tool bar; CLI lists all tools together, filters models by the open session, offers only ready tools for new tasks, 320px');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
```

（桌面版工作区只有 Codex 就绪，`activeProvider` 被纠正为 `codex`；切换到 CLI 后仍是 `codex`，所以新建默认 Codex。）

- [ ] **Step 11: 更新 `scripts/test_mobile_streaming.cjs`（列表结构变化）**

把

```js
    // Closed project accordion lazily defers rendering its thread buttons until opened.
    await page.waitForSelector('.project summary');
    assert.equal(await page.locator('.project .thread').count(), 0, 'closed project should lazily defer thread buttons');
    await page.locator('.project summary').click();
    // Running threads are listed only under "正在运行", not again inside their project group.
    assert.deepEqual(await page.locator('.project .thread-title').allTextContents(), ['Idle test']);
    await page.locator('#runningTasks .thread').filter({ hasText: 'Stream test' }).click();
```

替换为

```js
    // The CLI workspace lists every session newest first; running ones keep their place and carry a badge.
    await page.waitForSelector('#recentList .thread');
    assert.deepEqual(await page.locator('#recentList .thread-title').allTextContents(), ['Stream test', 'Snapshot test', 'Idle test']);
    await page.locator('#recentList .thread').filter({ hasText: 'Stream test' }).click();
```

把两处 `document.querySelector('.project .thread')._sidebarKeep` 都改为 `document.querySelector('#recentList .thread')._sidebarKeep`。

把 `await page.locator('#runningTasks .thread').filter({ hasText: 'Snapshot test' }).click();` 替换为 `await page.locator('#recentList .thread').filter({ hasText: 'Snapshot test' }).click();`。

删除以下整段（CLI 模式没有工具切换）：

```js
    // Verify switching provider on desktop clears the previous provider's open chat pane.
    await page.setViewportSize({ width: 1100, height: 800 });
    await page.locator('#providerSwitch [data-provider="claude"]').click();
    await page.waitForFunction(() => !document.querySelector('#empty').classList.contains('hidden')
      && document.querySelector('#composerWrap').classList.contains('hidden')
      && document.querySelectorAll('#messages .bubble').length === 0);
```

并把最后的 PASS 文字中的 `, desktop provider reset` 删除。

- [ ] **Step 12: 更新 `scripts/test_mobile_handoff.cjs`（不再需要展开项目）**

把 `await page.goto('http://workanywhere.test/');await page.locator('.project summary').click();` 替换为 `await page.goto('http://workanywhere.test/');`。

- [ ] **Step 13: 更新 `apps/mobile/README.md`**

把 `新建任务时在同一个对话框里选择工具、项目和模型后直接开始。` 替换为

```markdown
新建任务时在同一个对话框里选择工具、项目和模型后直接开始。命令行工作区的会话列表把所有工具和项目的会话按最近活动排在一起，同一目录算一个项目，可按项目筛选。
```

- [ ] **Step 14: 换行规范化，运行全部浏览器测试**

Expected: 全部为 `ok`（含 `test_mobile_cli_list.cjs`）。

- [ ] **Step 15: Commit**

```bash
git add apps/mobile/index.html apps/mobile/README.md scripts/test_mobile_cli_list.cjs scripts/test_mobile_providers.cjs scripts/test_mobile_streaming.cjs scripts/test_mobile_handoff.cjs
git commit -m "List all CLI sessions together, newest first, with a project filter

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
git -c core.whitespace=cr-at-eol diff HEAD~3 --check
file apps/mobile/index.html
```

Expected: 浏览器测试全部 `ok`；Python 测试 `OK`；`diff --check` 无输出；`file` 输出包含 `with CRLF line terminators`，且不出现 `with CRLF, LF line terminators`。

- [ ] **Step 2: 检查新增样式只用了已验证过对比度的变量组合**

```sh
grep -o '\.compose-error{[^}]*}' apps/mobile/index.html
grep -o '#projectFilter{[^}]*}' apps/mobile/index.html
```

Expected: `.compose-error` 为 `color:var(--warn);background:var(--warn-soft)`（与 `.handoff-note` 相同，主题改版时已核对 ≥ 4.5:1）；`#projectFilter` 为 `background:var(--search-bg);color:var(--ink)`（与搜索框相同）。

- [ ] **Step 3: 四套配色截图**

把下面的脚本保存为仓库外的 `shot_cli.cjs`（例如 `$(mktemp -d)/shot_cli.cjs`），在仓库根目录运行 `node <脚本路径> <输出目录>`：

```js
// Usage (from the repo root): node shot_cli.cjs <output-dir>
const fs=require('fs'),path=require('path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE);
const out=process.argv[2];fs.mkdirSync(out,{recursive:true});
const now=Date.now()/1000;
const listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}],projects:[
 {id:'c1',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[{id:'t1',title:'整理实验结果并写进展报告',provider:'claude',model:'default',status:{type:'active'},runtime_phase:'running',queued_count:1,updated_at:now-60},{id:'t2',title:'修复数据加载的内存泄漏',provider:'claude',model:'default',status:{type:'idle'},updated_at:now-3600}]},
 {id:'x1',name:'MiniTrading',provider:'codex',root:'/home/u/others/MiniTrading',threads:[{id:'t3',title:'回测脚本加手续费',provider:'codex',model:'default',status:{type:'idle'},updated_at:now-7200}]},
 {id:'x2',name:'MiniTrading',provider:'codex',root:'/home/u/trading/MiniTrading',threads:[{id:'t4',title:'整理交易日志',provider:'codex',model:'default',status:{type:'idle'},updated_at:now-86400}]},
 {id:'g1',name:'work-anywhere',provider:'gemini',root:'/home/u/work-anywhere',threads:[{id:'t5',title:'页面改版',provider:'gemini',model:'default',status:{type:'idle'},desktop_unread:true,updated_at:now-600}]}]};
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
 for(const theme of ['gemini-light','gemini-dark','auto','classic'])for(const [w,h] of [[1440,900],[390,844]]){
  const page=await browser.newPage({viewport:{width:w,height:h}});
  await page.addInitScript(t=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-theme',t)},theme);
  await page.route('**/*',route=>{const request=route.request(),p=new URL(request.url()).pathname;
   if(p==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(p==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   if(p==='/api/codex/projects')return route.fulfill({json:listing});
   if(p==='/api/codex/models')return route.fulfill({json:{models:[{id:'sonnet',name:'Sonnet',provider:'claude'},{id:'gpt-test',name:'GPT test',provider:'codex'}]}});
   if(request.method()==='POST')return route.fulfill({status:409,json:{error:'这条会话正在本机工具中运行，请等待完成后再续聊'}});
   if(p.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[{id:'u',role:'user',text:'继续'},{id:'a',role:'assistant',text:'好的，已经完成第一步。'}],next_cursor:null}});
   return route.fulfill({json:{}})});
  const name=s=>path.join(out,theme+'-'+w+'-'+s+'.png');
  await page.goto('http://workanywhere.test/');await page.waitForSelector('#recentList .thread');
  await page.screenshot({path:name('list')});
  await page.locator('#recentList .thread').nth(1).click();await page.waitForSelector('[data-message-id="a"]');
  await page.fill('#reply','再试一次');await page.click('#send');await page.waitForSelector('#composeError:not(.hidden)');
  await page.screenshot({path:name('error')});
  if(w<700)await page.click('#back');
  await page.click('#newButton');await page.screenshot({path:name('new')});
  await page.close();
 }
 await browser.close();
})().catch(e=>{console.error(e);process.exitCode=1});
```

Expected: 输出目录里有 24 张图。逐张检查：列表卡片显示项目名、工具图标、状态；筛选框在搜索框下方；错误条可读；新建弹窗的工具按钮、项目、模型排列整齐；手机宽度下没有横向滚动。有问题回到对应任务修正并重新运行测试。

- [ ] **Step 4: 发布（先征得用户同意）**

向用户说明：只发布网页；桥接不改、不重启；Windows 用户的界面不变。用户同意后：

```sh
/home/jghuang/anaconda3/bin/python3 scripts/publish_cloud.py --deploy --from-head
/home/jghuang/anaconda3/bin/python3 scripts/publish_cloud.py
```

Expected: 两条命令都输出 JSON；第二条（只读查看线上版本）里 `hashes` 中 `apps/mobile/index.html` 的值与第一条发布结果中的值相同。发布被拒绝（基线冲突）时不要用 `--prepare` 跳过，按 `docs/CLOUD-PUBLISH.md` 先合并线上改动。
