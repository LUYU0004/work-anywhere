# Command Output Folding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fold every run of consecutive tool-call messages in the chat into one summary row that expands to one line per call, and further to the full output.

**Architecture:** Page-only change in `apps/mobile/index.html`. Command bubbles stay direct children of `#messages`, because the sync code finds and replaces bubbles by `data-message-id` there. `foldCommands()` scans `#messages`, puts a `.command-group` button before each run, and sets `data-fold` (`hidden` | `line` | `open`) on each member. It runs from a `MutationObserver` on `#messages`, from `updateBubble()` for command messages, and from `renderActivity()`.

**Tech Stack:** Plain JS/CSS inside one HTML file; Playwright browser tests in `scripts/*.cjs`.

**Spec:** `docs/superpowers/specs/2026-12-05-command-fold-design.md`

## Global Constraints

- Only `apps/mobile/index.html` and the new `scripts/test_mobile_command_fold.cjs` change, plus a record in `docs/DEVELOPMENT-217.md`. No bridge or `app.py` changes.
- `apps/mobile/index.html` uses CRLF line endings. Edit it with the Edit tool. After every edit, `file apps/mobile/index.html` must still say `with CRLF line terminators` and `git diff --stat` must stay small. Never rewrite it with Python text mode.
- `updateBubble()` rewrites `className` on every call, so fold state lives in `data-fold`, never in a class.
- Summary text, in fixed order, joined by ` · `: `运行了 N 条命令`, `读了 N 个文件`, `改了 N 个文件`, `其他 N 项`. Show only the non-zero parts.
- Running label: `正在运行 · <first line of the run's last item>`.
- Shell tools: `Bash bash shell exec exec_command run_command`. Read tools: `Read read_file view_file NotebookRead`. Edit tools: `Edit MultiEdit Write NotebookEdit fileChange apply_patch replace_file_content multi_replace_file_content write_to_file`.
- Run browser tests with `PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright CHROME_PATH=/home/jghuang/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome`.
- Work in `/home/jghuang/work-anywhere/.worktrees/command-fold` on branch `command-fold`.

---

### Task 1: Group runs and show the summary row

**Files:**
- Create: `scripts/test_mobile_command_fold.cjs`
- Modify: `apps/mobile/index.html` (CSS after the `.bubble.command.streaming .role::after` rule; JS after `function bubble(...)`; one line in `updateBubble()` and one in `bubble()`)

**Interfaces:**
- Produces (globals in the page): `firstLine(text) -> string`, `commandKind(text) -> {kind:'run'|'read'|'edit'|'other', file?:string}`, `commandSummary(nodes) -> string`, `commandRuns(box) -> HTMLElement[][]`, `foldCommands() -> void`, `scheduleFoldCommands() -> void`, `expandedCommandGroups: Set<string>`, `openCommands: Set<string>`.
- Test helpers produced: `newPage(browser, mode, viewport) -> {page, errors}`, `open(page, id)`, `heads(page) -> string[]`, `fold(page, id) -> string|null`, constants `T1 T2 T3`.

- [ ] **Step 1: Write the failing test**

Create `scripts/test_mobile_command_fold.cjs`:

```js
const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// Consecutive tool calls fold into one summary row; see docs/superpowers/specs/2026-12-05-command-fold-design.md.
const T1='11111111-1111-1111-1111-111111111111',T2='22222222-2222-2222-2222-222222222222',T3='33333333-3333-3333-3333-333333333333';
const history={
 [T1]:[
  {id:'u1',role:'user',text:'检查一下'},
  {id:'a1',role:'assistant',phase:'commentary',text:'我先看一下'},
  {id:'c1',role:'command',phase:'command',text:'$ git status\nOn branch main'},
  {id:'c2',role:'command',phase:'command',text:'$ ls\nREADME.md\napp.py'},
  {id:'c3',role:'command',phase:'command',text:'$ npm test\n12 passing'},
  {id:'a2',role:'assistant',phase:'commentary',text:'再看文件'},
  {id:'c4',role:'command',phase:'command',text:'▶ Read · app.py'},
  {id:'c5',role:'command',phase:'command',text:'▶ Edit · app.py'},
  {id:'c6',role:'command',phase:'command',text:'▶ Edit · app.py'},
  {id:'a3',role:'assistant',phase:'final_answer',text:'完成了'}],
 [T2]:[{id:'b1',role:'assistant',phase:'final_answer',text:'另一条会话'}],
};
// T3: a long conversation with an older page, for the scroll checks.
let t1Status='idle';// checkRunning flips it so the periodic list refresh agrees with the test
const page3=[],older3=[];
for(let i=0;i<30;i++)page3.push({id:'t3a'+i,role:'assistant',phase:'commentary',text:'第 '+i+' 段说明\n'+'内容 '.repeat(20)},{id:'t3c'+i,role:'command',phase:'command',text:'$ step '+i+'\n'+'output\n'.repeat(8)});
for(let i=0;i<10;i++)older3.push({id:'t3o'+i,role:'assistant',phase:'commentary',text:'更早 '+i},{id:'t3oc'+i,role:'command',phase:'command',text:'$ old '+i+'\n'+'output\n'.repeat(8)});
function listing(mode){
 const threads=[T1,T2,T3].map((id,i)=>({id,title:['Fold','Other','Long'][i],status:{type:id===T1?t1Status:'idle'},updated_at:300-i,
  ...(mode==='multi'?{provider:'claude',model:'default',runtime_phase:'idle',queued_count:0}:{})}));
 return mode==='multi'
  ?{provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true}],projects:[{id:'claude-p',name:'proj',provider:'claude',root:'/home/u/proj',threads}]}
  :{projects:[{id:'p',name:'proj',threads}]};
}
async function newPage(browser,mode,viewport){
 const page=await browser.newPage(viewport);page.setDefaultTimeout(5000);
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude')});
 await page.route('**/*',async route=>{
  const url=new URL(route.request().url()),path=url.pathname,id=path.split('/')[4];
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects')return route.fulfill({json:listing(mode)});
  if(path==='/api/codex/threads/'+T3)return route.fulfill({json:url.searchParams.get('cursor')?{messages:older3,next_cursor:null}:{messages:page3,next_cursor:'older'}});
  if(path.startsWith('/api/codex/threads/')&&history[id])return route.fulfill({json:{messages:history[id],next_cursor:null}});
  return route.fulfill({json:{}});
 });
 await page.goto('http://workanywhere.test/');
 await page.waitForFunction(id=>typeof findThread==='function'&&!!findThread(id),T1);
 return {page,errors};
}
const open=async(page,id)=>{
 await page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},id);
 const count=(id===T3?page3:history[id]).length;
 await page.waitForFunction(count=>document.querySelectorAll('#messages [data-message-id]').length>=count,count);
};
const heads=page=>page.locator('#messages > .command-group .command-group-text').allTextContents();
const fold=(page,id)=>page.locator(`[data-message-id="${id}"]`).getAttribute('data-fold');

async function checkSummaries(page,label){
 await open(page,T1);
 assert.deepEqual(await heads(page),['运行了 3 条命令','读了 1 个文件 · 改了 1 个文件'],label+': one summary per run');
 for(const id of ['c1','c2','c3','c4','c5','c6']){
  assert.equal(await fold(page,id),'hidden',label+': '+id+' starts folded');
  assert.equal(await page.locator(`[data-message-id="${id}"]`).isVisible(),false,label+': '+id+' is hidden');
 }
 for(const id of ['u1','a1','a2','a3'])assert.equal(await page.locator(`[data-message-id="${id}"]`).isVisible(),true,label+': '+id+' stays visible');
 assert.equal(await page.locator('#messages > .command-group').first().getAttribute('aria-expanded'),'false');
 // The summary row sits directly before the first command of its run.
 assert.equal(await page.evaluate(()=>document.querySelector('[data-message-id="c1"]').previousElementSibling.classList.contains('command-group')),true);
 const summaries=await page.evaluate(()=>[
  commandSummary([{_rawText:'▶ Bash'},{_rawText:'$ ls'},{_rawText:'▶ Agent · review'},{_rawText:'▶ Write'},{_rawText:'▶ Write'}]),
  commandSummary([{_rawText:'▶ view_file · a.py'},{_rawText:'▶ Read · a.py'},{_rawText:'▶ Read · b.py'}])]);
 assert.deepEqual(summaries,['运行了 2 条命令 · 改了 2 个文件 · 其他 1 项','读了 2 个文件'],label+': categories and de-duplication');
}

(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
  const phone={viewport:{width:390,height:844},isMobile:true},desktop={viewport:{width:1280,height:900}};
  {
   const {page,errors}=await newPage(browser,'multi',phone);
   await checkSummaries(page,'multi phone');
   assert((await page.locator('#messages > .command-group').first().boundingBox()).height>=44,'phone summary rows are at least 44px tall');
   // Later tasks add their checks here.
   assert.deepEqual(errors,[]);await page.close();
  }
  {
   const {page,errors}=await newPage(browser,'codex',desktop);
   await checkSummaries(page,'codex desktop');
   assert.deepEqual(errors,[]);await page.close();
  }
  console.log('command fold: ok');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/jghuang/work-anywhere/.worktrees/command-fold && PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright CHROME_PATH=/home/jghuang/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome node scripts/test_mobile_command_fold.cjs`
Expected: FAIL with `AssertionError ... multi phone: one summary per run` (actual `[]`).

- [ ] **Step 3: Add the CSS**

In `apps/mobile/index.html`, directly after the line that starts with `    .bubble.command.streaming .role::after{`, insert:

```css
    .command-group{align-self:flex-start;display:inline-flex;align-items:center;gap:6px;max-width:100%;min-height:32px;padding:4px 10px 4px 6px;border:0;border-radius:10px;background:transparent;color:var(--muted);font-size:12px;line-height:1.4;text-align:left}
    .command-group:hover{background:var(--surface-hover)}
    .command-group-arrow{flex:none;width:14px;height:14px;transition:transform .15s}
    .command-group[aria-expanded="true"] .command-group-arrow{transform:rotate(90deg)}
    .command-group-text{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .command-group.running .command-group-text::before{content:"";display:inline-block;width:6px;height:6px;margin-right:6px;border-radius:50%;background:var(--ok-dot);vertical-align:middle;animation:stream-pulse 1.2s ease-in-out infinite}
    .bubble.command[data-fold="hidden"]{display:none}
    .bubble.command[data-fold="line"]{min-height:32px;padding:6px 10px 6px 26px;max-height:none;overflow:hidden;border-color:transparent;border-radius:8px;background:transparent;color:var(--muted);cursor:pointer}
    .bubble.command[data-fold="line"]:hover{background:var(--surface-hover)}
    .bubble.command[data-fold="line"] .role{display:none}
    .bubble.command[data-fold="line"] .message-body{white-space:pre;overflow:hidden;text-overflow:ellipsis;max-height:1.5em}
    .bubble.command[data-fold="open"]{cursor:pointer}
    @media(max-width:700px){.command-group{min-height:44px}}
```

- [ ] **Step 4: Add the folding code**

Directly after the closing `  }` of `function bubble(role,text,parent,id,phase,streaming=false,animate=false){`, insert:

```js
  // Consecutive tool calls fold into one summary row (docs/superpowers/specs/2026-12-05-command-fold-design.md).
  // Command bubbles stay direct children of #messages, which the sync code relies on: each run gets a .command-group
  // button in front, and its members carry data-fold (hidden | line | open) because updateBubble() rewrites className.
  const expandedCommandGroups=new Set(),openCommands=new Set();let foldThreadId=null,foldQueued=false;
  const shellTools=new Set(['Bash','bash','shell','exec','exec_command','run_command']);
  const readTools=new Set(['Read','read_file','view_file','NotebookRead']);
  const editTools=new Set(['Edit','MultiEdit','Write','NotebookEdit','fileChange','apply_patch','replace_file_content','multi_replace_file_content','write_to_file']);
  function firstLine(text){return String(text||'').split('\n',1)[0].trim()}
  function commandKind(text){
    const line=firstLine(text);
    if(line.startsWith('$ '))return {kind:'run'};
    const match=/^▶ ([^·]+?)(?: · (.*))?$/.exec(line),tool=match?.[1]||'',file=match?.[2]||'';
    if(shellTools.has(tool))return {kind:'run'};
    if(readTools.has(tool))return {kind:'read',file};
    if(editTools.has(tool))return {kind:'edit',file};
    return {kind:'other'};
  }
  function commandSummary(nodes){
    let runs=0,others=0,unnamedReads=0,unnamedEdits=0;const reads=new Set(),edits=new Set();
    for(const node of nodes){
      const {kind,file}=commandKind(node._rawText);
      if(kind==='run')runs++;
      else if(kind==='read'){if(file)reads.add(file);else unnamedReads++}
      else if(kind==='edit'){if(file)edits.add(file);else unnamedEdits++}
      else others++;
    }
    const read=reads.size+unnamedReads,edit=edits.size+unnamedEdits;
    return [runs&&'运行了 '+runs+' 条命令',read&&'读了 '+read+' 个文件',edit&&'改了 '+edit+' 个文件',others&&'其他 '+others+' 项'].filter(Boolean).join(' · ');
  }
  function commandRuns(box){
    const runs=[];let run=null;
    for(const node of box.children){
      if(node.classList.contains('command-group'))continue;
      if(node.classList.contains('bubble')&&node.classList.contains('command')){if(!run)runs.push(run=[]);run.push(node)}
      else run=null;
    }
    return runs;
  }
  function setFoldAttr(node,name,value){if(node.getAttribute(name)===value)return false;node.setAttribute(name,value);return true}
  function foldCommands(){
    foldQueued=false;
    const box=$('messages');if(!box)return;
    const threadId=selectedThread?.id||pendingNewThreadId||null;
    if(threadId!==foldThreadId){foldThreadId=threadId;expandedCommandGroups.clear();openCommands.clear()}
    const runs=commandRuns(box),keep=new Set();
    for(const run of runs){
      const ids=run.map(node=>node.dataset.messageId).filter(Boolean),expanded=ids.some(id=>expandedCommandGroups.has(id));
      if(expanded)for(const id of ids)expandedCommandGroups.add(id);
      let head=run[0].previousElementSibling;
      if(!head?.classList.contains('command-group')||keep.has(head)){
        head=document.createElement('button');head.type='button';head.className='command-group';
        head.innerHTML='<svg class="command-group-arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg><span class="command-group-text"></span>';
        box.insertBefore(head,run[0]);
      }
      keep.add(head);
      const text=commandSummary(run),label=head.querySelector('.command-group-text');
      if(label.textContent!==text)label.textContent=text;
      setFoldAttr(head,'aria-expanded',String(expanded));
      for(const node of run){
        const state=expanded?(openCommands.has(node.dataset.messageId)?'open':'line'):'hidden';
        setFoldAttr(node,'data-fold',state);
        if(state!=='hidden'){setFoldAttr(node,'role','button');setFoldAttr(node,'tabindex','0');setFoldAttr(node,'aria-expanded',String(state==='open'))}
      }
    }
    for(const node of [...box.children])if(node.classList.contains('command-group')&&!keep.has(node))node.remove();
  }
  function scheduleFoldCommands(){if(foldQueued)return;foldQueued=true;queueMicrotask(foldCommands)}
  const foldObserver=new MutationObserver(()=>{foldCommands();foldObserver.takeRecords()});
  foldObserver.observe($('messages'),{childList:true});
```

- [ ] **Step 5: Hook `bubble()` and `updateBubble()`**

In `function bubble(...)`, change

```js
    if(streaming)item.dataset.streaming='1';
```

to

```js
    if(streaming)item.dataset.streaming='1';
    if(role==='command')item.dataset.fold='hidden';
```

(new command bubbles are laid out folded from the start, so nothing flashes open).

In `function updateBubble(...)`, change

```js
    if(role==='command'&&streaming)item.scrollTop=item.scrollHeight;
```

to

```js
    if(role==='command'){if(streaming)item.scrollTop=item.scrollHeight;scheduleFoldCommands()}
```

`updateBubble()` is a hoisted function called before the `const` declarations run only if a bubble is built during script start-up. Check with `grep -n "bubble(" apps/mobile/index.html` that no top-level code creates a bubble before the folding block; if one does, move the folding block above it.

- [ ] **Step 6: Run the test to verify it passes**

Run the command from Step 2. Expected: `command fold: ok`.
Then: `file apps/mobile/index.html` shows `with CRLF line terminators`; `git diff --stat` shows only `apps/mobile/index.html` with roughly 70 added lines.

- [ ] **Step 7: Commit**

```bash
git add apps/mobile/index.html scripts/test_mobile_command_fold.cjs
git commit -m "Fold consecutive tool calls into one summary row

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Expand the run, open one item, keep the state

**Files:**
- Modify: `scripts/test_mobile_command_fold.cjs` (new `checkExpand` function, called in the phone block)
- Modify: `apps/mobile/index.html` (event handlers after the folding block)

**Interfaces:**
- Consumes: `foldCommands()`, `commandRuns()`, `expandedCommandGroups`, `openCommands` from Task 1.
- Produces: `toggleCommandGroup(head) -> void`, `toggleCommand(node) -> void`.

- [ ] **Step 1: Write the failing test**

In `scripts/test_mobile_command_fold.cjs`, add after `checkSummaries`:

```js
async function checkExpand(page){
 await open(page,T1);
 const head=page.locator('#messages > .command-group').first(),c1=page.locator('[data-message-id="c1"]'),c3=page.locator('[data-message-id="c3"]');
 await head.click();
 assert.equal(await head.getAttribute('aria-expanded'),'true');
 for(const id of ['c1','c2','c3'])assert.equal(await fold(page,id),'line',id+' shows as one line');
 for(const id of ['c4','c5','c6'])assert.equal(await fold(page,id),'hidden','the other run stays folded');
 assert((await c1.boundingBox()).height<40,'a line item is one line tall');
 assert.equal(await c1.getAttribute('aria-expanded'),'false');
 await c3.click();
 assert.equal(await fold(page,'c3'),'open');
 assert.equal(await c3.getAttribute('aria-expanded'),'true');
 assert((await c3.boundingBox()).height>40,'an open item shows the whole output');
 // A click that ends a text selection inside the output keeps it open, so the output can be copied.
 await page.evaluate(()=>{
  const body=document.querySelector('[data-message-id="c3"] .message-body'),range=document.createRange();
  range.selectNodeContents(body);getSelection().removeAllRanges();getSelection().addRange(range);
  body.dispatchEvent(new MouseEvent('click',{bubbles:true}));
 });
 assert.equal(await fold(page,'c3'),'open','selecting text does not close the item');
 await page.evaluate(()=>getSelection().removeAllRanges());
 await c3.click();
 assert.equal(await fold(page,'c3'),'line');
 // Keyboard: Enter and Space toggle a line item.
 await c1.focus();await page.keyboard.press('Enter');
 assert.equal(await fold(page,'c1'),'open');
 await page.keyboard.press(' ');
 assert.equal(await fold(page,'c1'),'line');
 // State survives a full re-render of the history (the nodes are replaced).
 await c3.click();
 await page.evaluate(()=>{document.querySelector('[data-message-id="c3"]')._oldNode=true;return loadHistory(false)});
 await page.waitForFunction(()=>!document.querySelector('[data-message-id="c3"]')._oldNode);
 assert.equal(await fold(page,'c3'),'open','an open item stays open after re-rendering');
 assert.equal(await fold(page,'c1'),'line','an expanded run stays expanded after re-rendering');
 // Switching conversations folds everything again.
 await open(page,T2);await open(page,T1);
 for(const id of ['c1','c3'])assert.equal(await fold(page,id),'hidden','switching conversations folds again');
 // The summary row toggles back.
 await head.click();await head.click();
 assert.equal(await fold(page,'c1'),'hidden');
 assert.equal(await head.getAttribute('aria-expanded'),'false');
}
```

In the phone block, replace `// Later tasks add their checks here.` with:

```js
   await checkExpand(page);
   // Later tasks add their checks here.
```

- [ ] **Step 2: Run test to verify it fails**

Run the Task 1 command. Expected: FAIL at `assert.equal(await head.getAttribute('aria-expanded'),'true')` (actual `'false'`).

- [ ] **Step 3: Implement the handlers**

Directly after `foldObserver.observe($('messages'),{childList:true});` insert:

```js
  function toggleCommandGroup(head){
    const run=commandRuns($('messages')).find(run=>run[0].previousElementSibling===head);if(!run)return;
    const expand=head.getAttribute('aria-expanded')!=='true';
    for(const node of run){const id=node.dataset.messageId;if(!id)continue;if(expand)expandedCommandGroups.add(id);else{expandedCommandGroups.delete(id);openCommands.delete(id)}}
    foldCommands();
  }
  function toggleCommand(node){
    const id=node.dataset.messageId;if(!id)return;
    if(openCommands.has(id))openCommands.delete(id);else openCommands.add(id);
    foldCommands();
  }
  const foldableCommand='.bubble.command[data-fold="line"],.bubble.command[data-fold="open"]';
  $('messages').addEventListener('click',event=>{
    const head=event.target.closest('.command-group');
    if(head){toggleCommandGroup(head);return}
    const node=event.target.closest(foldableCommand);
    // A click that ends a text selection inside the output must not close it.
    if(node&&!String(getSelection?.()||''))toggleCommand(node);
  });
  $('messages').addEventListener('keydown',event=>{
    if(event.key!=='Enter'&&event.key!==' ')return;
    if(!event.target.matches?.(foldableCommand))return;
    event.preventDefault();toggleCommand(event.target);
  });
```

- [ ] **Step 4: Run the test to verify it passes**

Run the Task 1 command. Expected: `command fold: ok`. Check `file apps/mobile/index.html` still reports CRLF.

- [ ] **Step 5: Commit**

```bash
git add apps/mobile/index.html scripts/test_mobile_command_fold.cjs
git commit -m "Expand a folded run to one line per call and open single outputs

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Show what is running

**Files:**
- Modify: `scripts/test_mobile_command_fold.cjs` (new `checkRunning`)
- Modify: `apps/mobile/index.html` (`foldCommands()` label logic; `renderActivity()`)

**Interfaces:**
- Consumes: `foldCommands()`, `scheduleFoldCommands()`, `firstLine()`, page globals `selectedThread`, `isRunning(thread)`, `renderActivity()`, `handleStreamEvent(data)`.
- Produces: `nextMessageAfter(node) -> Element|null`.

- [ ] **Step 1: Write the failing test**

Add after `checkExpand`:

```js
async function checkRunning(page){
 await open(page,T1);
 const last=()=>page.locator('#messages > .command-group').last();
 const lastText=()=>last().locator('.command-group-text').textContent();
 t1Status='active';
 await page.evaluate(()=>{selectedThread.status={type:'active'};renderActivity()});
 assert.deepEqual(await heads(page),['运行了 3 条命令','读了 1 个文件 · 改了 1 个文件'],'runs followed by a reply are finished');
 const stream=data=>page.evaluate(data=>handleStreamEvent({thread_id:selectedThread.id,role:'command',phase:'command',...data}),data);
 await stream({op:'delta',id:'job:tool:1',delta:'▶ Bash'});
 await page.waitForFunction(()=>document.querySelectorAll('#messages > .command-group').length===3);
 assert.equal(await lastText(),'正在运行 · ▶ Bash');
 assert.equal(await last().evaluate(node=>node.classList.contains('running')),true);
 await stream({op:'done',id:'job:tool:1',final_id:'job:tool:1',text:'$ pytest -q'});
 await page.waitForFunction(()=>document.querySelector('#messages > .command-group:last-of-type .command-group-text')?.textContent==='正在运行 · $ pytest -q');
 await stream({op:'done',id:'job:tool:1',final_id:'job:tool:1',text:'$ pytest -q\n3 passed'});
 assert.equal(await lastText(),'正在运行 · $ pytest -q','the label uses the first line only');
 t1Status='idle';
 await page.evaluate(()=>{selectedThread.status={type:'idle'};renderActivity()});
 await page.waitForFunction(()=>!document.querySelector('#messages > .command-group.running'));
 assert.equal(await lastText(),'运行了 1 条命令');
}
```

In the phone block, replace `// Later tasks add their checks here.` with:

```js
   await checkRunning(page);
   // Later tasks add their checks here.
```

- [ ] **Step 2: Run test to verify it fails**

Run the Task 1 command. Expected: FAIL with `'运行了 1 条命令' !== '正在运行 · ▶ Bash'`.

- [ ] **Step 3: Implement**

In `foldCommands()`, change

```js
    const runs=commandRuns(box),keep=new Set();
```

to

```js
    const runs=commandRuns(box),keep=new Set(),running=!!selectedThread&&isRunning(selectedThread);
```

and change

```js
      const text=commandSummary(run),label=head.querySelector('.command-group-text');
      if(label.textContent!==text)label.textContent=text;
```

to

```js
      // A run is live while one of its calls streams, or while the conversation runs and nothing follows the run.
      const lastNode=run[run.length-1],live=run.some(node=>node.classList.contains('streaming'))||(running&&!nextMessageAfter(lastNode));
      const text=live?'正在运行 · '+firstLine(lastNode._rawText):commandSummary(run),label=head.querySelector('.command-group-text');
      if(label.textContent!==text)label.textContent=text;
      if(head.classList.contains('running')!==live)head.classList.toggle('running',live);
```

Add above `function foldCommands(){`:

```js
  function nextMessageAfter(node){let next=node.nextElementSibling;while(next?.classList.contains('command-group'))next=next.nextElementSibling;return next}
```

In `function renderActivity(){`, change

```js
    refreshComposerMode();
  }
```

(the end of `renderActivity`) to

```js
    refreshComposerMode();scheduleFoldCommands();
  }
```

- [ ] **Step 4: Run the test to verify it passes**

Run the Task 1 command. Expected: `command fold: ok`. Check CRLF with `file`.

- [ ] **Step 5: Commit**

```bash
git add apps/mobile/index.html scripts/test_mobile_command_fold.cjs
git commit -m "Show the running command on a folded run

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Keep the scroll position steady

**Files:**
- Modify: `scripts/test_mobile_command_fold.cjs` (new `checkScroll`)
- Modify: `apps/mobile/index.html` (`foldCommands()`)

**Interfaces:**
- Consumes: `foldCommands()`, page globals `stickToBottom`, `scrollToBottom(smooth)`, `lastScrollTop`, `#history` (the scrolling viewport), `#older` (load-older button).
- Produces: `firstVisibleMessage(box, viewport) -> {node, top}|null`.

- [ ] **Step 1: Write the failing test**

Add after `checkRunning`:

```js
async function checkScroll(page){
 // Safari has no scroll anchoring; switch Chromium's off so the test sees what an iPhone sees.
 await page.addStyleTag({content:'#history{overflow-anchor:none}'});
 const viewport=page.locator('#history');
 const distance=()=>viewport.evaluate(v=>v.scrollHeight-v.scrollTop-v.clientHeight);
 await open(page,T3);
 await page.waitForTimeout(100);
 assert((await distance())<4,'a freshly opened conversation sits at the bottom');
 // A new run arriving at the bottom keeps the view at the bottom.
 await page.evaluate(()=>handleStreamEvent({op:'done',thread_id:selectedThread.id,id:'t3new',final_id:'t3new',role:'command',phase:'command',text:'$ tail\n'+'x\n'.repeat(30)}));
 await page.waitForTimeout(50);
 assert((await distance())<4,'stays at the bottom after a new command');
 // Scrolled up: loading older messages (which brings new summary rows above) must not move what is on screen.
 await viewport.evaluate(v=>{v.scrollTop=0;v.dispatchEvent(new Event('scroll'))});
 await page.waitForFunction(()=>!stickToBottom);
 const anchor=await page.evaluate(()=>{
  const v=document.querySelector('#history'),top=v.getBoundingClientRect().top;
  const node=[...document.querySelectorAll('#messages > [data-message-id]')].find(n=>n.offsetHeight&&n.getBoundingClientRect().bottom>top+40);
  return {id:node.dataset.messageId,top:node.getBoundingClientRect().top};
 });
 await page.click('#older');
 await page.waitForSelector('[data-message-id="t3oc9"]',{state:'attached'});
 await page.waitForTimeout(100);
 const after=await page.evaluate(id=>document.querySelector(`[data-message-id="${id}"]`).getBoundingClientRect().top,anchor.id);
 assert(Math.abs(after-anchor.top)<=2,`loading older messages moved the view by ${after-anchor.top}px`);
 assert.equal((await heads(page)).length>=2,true);
}
```

In the phone block, replace `// Later tasks add their checks here.` with:

```js
   await checkScroll(page);
```

- [ ] **Step 2: Run test to verify it fails**

Run the Task 1 command. Expected: FAIL with `loading older messages moved the view by NNpx`: the older page brings ten new summary rows (one before each `t3ocN`) above what is on screen.

- [ ] **Step 3: Implement**

Add above `function foldCommands(){`:

```js
  function firstVisibleMessage(box,viewport){
    const top=viewport.getBoundingClientRect().top;
    for(const node of box.children){if(node.dataset.fold==='hidden')continue;const rect=node.getBoundingClientRect();if(rect.height&&rect.bottom>top)return {node,top:rect.top}}
    return null;
  }
```

In `foldCommands()`, the DOM is only written through `box.insertBefore`, `setFoldAttr`, `label.textContent=`, `classList.toggle` and `node.remove()`. Record the anchor before the first write and restore it after. Replace the body of `foldCommands()` from `const runs=commandRuns(box)` to the end with this version (same logic, plus `touch()` before each write and the restore at the end):

```js
    const viewport=$('history');let anchor,changed=false;
    // Safari has no scroll anchoring: remember what is on screen before the first change and put it back afterwards.
    const touch=()=>{if(!changed){changed=true;anchor=stickToBottom||!viewport?null:firstVisibleMessage(box,viewport)}};
    const runs=commandRuns(box),keep=new Set(),running=!!selectedThread&&isRunning(selectedThread);
    for(const run of runs){
      const ids=run.map(node=>node.dataset.messageId).filter(Boolean),expanded=ids.some(id=>expandedCommandGroups.has(id));
      if(expanded)for(const id of ids)expandedCommandGroups.add(id);
      let head=run[0].previousElementSibling;
      if(!head?.classList.contains('command-group')||keep.has(head)){
        touch();
        head=document.createElement('button');head.type='button';head.className='command-group';
        head.innerHTML='<svg class="command-group-arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg><span class="command-group-text"></span>';
        box.insertBefore(head,run[0]);
      }
      keep.add(head);
      // A run is live while one of its calls streams, or while the conversation runs and nothing follows the run.
      const lastNode=run[run.length-1],live=run.some(node=>node.classList.contains('streaming'))||(running&&!nextMessageAfter(lastNode));
      const text=live?'正在运行 · '+firstLine(lastNode._rawText):commandSummary(run),label=head.querySelector('.command-group-text');
      if(label.textContent!==text){touch();label.textContent=text}
      if(head.classList.contains('running')!==live)head.classList.toggle('running',live);
      setFoldAttr(head,'aria-expanded',String(expanded));
      for(const node of run){
        const state=expanded?(openCommands.has(node.dataset.messageId)?'open':'line'):'hidden';
        if(node.dataset.fold!==state){touch();node.dataset.fold=state}
        if(state!=='hidden'){setFoldAttr(node,'role','button');setFoldAttr(node,'tabindex','0');setFoldAttr(node,'aria-expanded',String(state==='open'))}
      }
    }
    for(const node of [...box.children])if(node.classList.contains('command-group')&&!keep.has(node)){touch();node.remove()}
    if(!changed||!viewport)return;
    if(stickToBottom)scrollToBottom(false);
    else if(anchor?.node.isConnected){viewport.scrollTop+=anchor.node.getBoundingClientRect().top-anchor.top;lastScrollTop=viewport.scrollTop}
```

Keep the first lines of `foldCommands()` (`foldQueued=false;`, the `box` lookup and the thread-switch reset) unchanged.

- [ ] **Step 4: Run the test to verify it passes**

Run the Task 1 command. Expected: `command fold: ok`. Check CRLF with `file`.

- [ ] **Step 5: Commit**

```bash
git add apps/mobile/index.html scripts/test_mobile_command_fold.cjs
git commit -m "Keep the view steady when folded runs change height

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Full regression and record

**Files:**
- Modify: `docs/DEVELOPMENT-217.md` (append a section)

- [ ] **Step 1: Run every test**

```bash
cd /home/jghuang/work-anywhere/.worktrees/command-fold
export PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright CHROME_PATH=/home/jghuang/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome
PY=/home/jghuang/anaconda3/bin/python3
$PY -m unittest discover -s scripts -p 'test_*.py'
$PY -m unittest discover -s services/api -p 'test_*.py'
$PY -m unittest discover -s services/runner -p 'test_*.py'
for f in scripts/test_*.cjs; do [ $f = scripts/test_web_login.cjs ] && continue; node "$f" >/tmp/wa-t.log 2>&1 || { echo "FAIL $f"; tail -20 /tmp/wa-t.log; }; done
$PY scripts/test_web_login.py
git -c core.whitespace=cr-at-eol diff --check main
```

Expected: all OK, no `FAIL` lines, no whitespace warnings. A failing existing test that asserted a command bubble is visible must be updated to expand the run first, not by weakening the fold.

- [ ] **Step 2: Check it by eye**

Take phone and desktop screenshots of T1 folded, expanded and with one item open (add a temporary `page.screenshot({path:'/tmp/wa-fold-*.png'})` in a scratch copy of the test, not in the committed test) and look at them in both the light and the dark theme (`localStorage.setItem('workanywhere-theme','dark')` in an init script). Fix spacing or colour problems in the CSS from Task 1.

- [ ] **Step 3: Record**

Append to `docs/DEVELOPMENT-217.md`:

```markdown

## 2026-12-05 命令输出折叠

会话里连续的工具调用（命令、读文件、改文件等）默认合成一行摘要，例如「运行了 5 条命令 · 读了 2 个文件」。点摘要后每项显示一行，点某一项才显示完整命令和输出；会话运行中，最后一组显示「正在运行 · 当前命令」。对所有工具和两种后端都生效。设计见 `docs/superpowers/specs/2026-12-05-command-fold-design.md`。

改动：只改 `apps/mobile/index.html`。命令气泡仍是 `#messages` 的直接子元素，每组前插入 `.command-group` 按钮，组员用 `data-fold`（`hidden`、`line`、`open`）表示状态；`foldCommands()` 由 `#messages` 上的 `MutationObserver`、`updateBubble()`（命令消息）和 `renderActivity()` 触发；改动高度时自己恢复滚动位置（Safari 没有滚动锚定）。保持 CRLF 换行。

验证：新增 `scripts/test_mobile_command_fold.cjs`（手机 CLI 工作区与电脑 Windows 工作区：分组与摘要、展开与单项输出、选中文字不收回、键盘、重新渲染保留状态、切换会话收起、运行中提示、停在底部、加载更早消息时视口不动）。其余测试全部通过。

部署只需发布 `apps/mobile/index.html`，桥接不重启。
```

- [ ] **Step 4: Commit**

```bash
git add docs/DEVELOPMENT-217.md
git commit -m "Record the command output folding

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Merging into main and publishing happen only after Jonty agrees. Before merging, run `git log main..command-fold` and `git log command-fold..main`, merge main into the branch, rerun Step 1, and check the live hashes with `python3 scripts/publish_cloud.py` (no arguments).
