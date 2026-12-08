const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// 整理表达 rewrites a draft through /api/draft/rewrite and never sends anything by itself. In an existing conversation on
// the CLI workspace it is the composer's 整理 button (撤销 after a rewrite, until the box is edited again); the desktop Codex
// workspace (no 'multi' provider) is the admin's page: no 整理 in the composer, and replies and new tasks go through his
// confirmation dialog, which has 整理表达.
// Covered: success, undo, failure, edits/clearing/sending/switching during a rewrite, cancelling, and phone layouts.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const errors=[],dialogs=[],posts=[];let failNext=null,hold=null,listing,page;
 const idle='11111111-1111-1111-1111-111111111111',busy='22222222-2222-2222-2222-222222222222';
 const serve=async route=>{
  const request=route.request(),path=new URL(request.url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects')return route.fulfill({json:listing});
  if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'default',name:'Claude 默认',provider:'claude'},{id:'sonnet',name:'Sonnet',provider:'claude'}]}});
  if(request.method()==='POST'){
   posts.push({path,body:JSON.parse(request.postData())});
   if(hold){const wait=hold;hold=null;await wait}
   if(failNext){const error=failNext;failNext=null;return route.fulfill({status:409,json:{error}})}
   if(path==='/api/draft/rewrite')return route.fulfill({json:{text:'请添加整理按钮，不自动发送。'}});
   return route.fulfill({status:202,json:{job_id:String(posts.length).repeat(32),thread_id:path.endsWith('/turns')?path.split('/')[4]:'new-thread',status:'waiting'}});
  }
  if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[{id:'a1',role:'assistant',text:'上一轮的回复'}],next_cursor:null}});
  if(path.startsWith('/api/codex/jobs/'))return route.fulfill({json:{status:'waiting'}});
  return route.fulfill({json:{}});
 };
 const start=async(workspace,viewport={width:1280,height:900})=>{
  listing=workspace;page=await browser.newPage({viewport});page.setDefaultTimeout(5000);
  page.on('pageerror',e=>errors.push(e.message));page.on('dialog',d=>{dialogs.push(d.message());void d.dismiss()});
  // 运行中发送 · 排队, for the composer's widest label (排队发送) while a turn runs.
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-running-send','queued')});
  await page.route('**/*',serve);
  await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length>0);
 };
 const open=id=>page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},id);
 const confirmOpen=()=>page.evaluate(()=>document.querySelector('#confirmDialog').open);
 // The next POST is answered only when the returned function is called, as on a slow connection.
 const holdNextPost=()=>{let release;hold=new Promise(resolve=>release=resolve);return release};
 const posted=async count=>{for(let i=0;posts.length<count;i++){assert(i<250,'the POST never arrived');await page.waitForTimeout(20)}};
 const frames=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
 const tool=()=>page.evaluate(()=>{const b=document.querySelector('#rewriteDraft');return {shown:!b.classList.contains('hidden')&&b.getClientRects().length>0,name:b.getAttribute('aria-label'),text:b.textContent.trim(),disabled:b.disabled}});
 const idleTool={shown:true,name:'整理表达',text:'整理',disabled:false},undoTool={shown:true,name:'撤销整理',text:'撤销',disabled:false};
 // Everything in the composer's button row is on screen, inside the row, clear of its neighbours, with the model name whole.
 const composerLayout=()=>page.evaluate(()=>{
  const row=document.querySelector('#reply').nextElementSibling,r=row.getBoundingClientRect(),label=document.querySelector('#modelButtonLabel');
  const items=[...row.children].filter(e=>!e.classList.contains('compose-spacer')).map(e=>e.classList.contains('model-picker')?e.querySelector('#modelButton'):e)
   .filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0).map(e=>({id:e.id,box:e.getBoundingClientRect()}));
  const overlaps=[];for(const [i,a] of items.entries())for(const b of items.slice(i+1))if(a.box.right>b.box.left+0.5&&b.box.right>a.box.left+0.5&&a.box.bottom>b.box.top+0.5&&b.box.bottom>a.box.top+0.5)overlaps.push(a.id+'/'+b.id);
  return {inside:items.every(({box})=>box.left>=r.left-0.5&&box.right<=r.right+0.5),overlaps,labelCut:label.scrollWidth>label.clientWidth,page:document.documentElement.scrollWidth,
   tool:items.some(item=>item.id==='rewriteDraft')};
 });

 // The CLI workspace: 整理 in the composer rewrites the open conversation's draft; nothing goes through a dialog.
 await start({provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true}],projects:[
  {id:'claude-mat',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[
   {id:idle,title:'Idle chat',provider:'claude',model:'sonnet',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:300},
   {id:busy,title:'Busy chat',provider:'claude',model:'sonnet',status:{type:'active'},runtime_phase:'running',queued_count:0,updated_at:400}]}]},{width:1280,height:900});
 await open(idle);await page.waitForSelector('[data-message-id="a1"]');
 assert.equal((await tool()).shown,false,'no 整理 on an empty box');
 await page.fill('#reply','嗯那个，加个整理按钮，不要自动发送。');
 const draft=await page.inputValue('#reply');
 assert.deepEqual(await tool(),idleTool,'整理 shows once there is text');
 assert.equal(await page.locator('#confirmDialog #rewrite').isVisible(),false);
 // Success: the box gets the result and the button offers 撤销; nothing is sent.
 await page.getByRole('button',{name:'整理表达',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('#rewriteDraft').dataset.state==='undo');
 assert.equal(await page.inputValue('#reply'),'请添加整理按钮，不自动发送。');
 assert.deepEqual(await tool(),undoTool);
 assert.deepEqual(posts,[{path:'/api/draft/rewrite',body:{text:draft}}],'only the draft is sent, to be rewritten');
 assert.equal(await confirmOpen(),false,'no dialog either');
 // 撤销 puts the original back.
 await page.click('#rewriteDraft');
 assert.equal(await page.inputValue('#reply'),draft);assert.deepEqual(await tool(),idleTool);
 // 撤销 lasts until the user edits again.
 await page.click('#rewriteDraft');await page.waitForFunction(()=>document.querySelector('#rewriteDraft').dataset.state==='undo');
 await page.locator('#reply').press('End');await page.keyboard.type('！');
 assert.equal(await page.inputValue('#reply'),'请添加整理按钮，不自动发送。！');assert.deepEqual(await tool(),idleTool,'editing drops 撤销');
 // A failure keeps the text and says so briefly; typing clears the notice.
 await page.fill('#reply',draft);
 failNext='API 不可用';await page.click('#rewriteDraft');
 await page.waitForSelector('#composeError:not(.hidden)');
 assert.equal(await page.locator('#composeError').innerText(),'整理失败：API 不可用，原文已保留。');
 assert.equal(await page.inputValue('#reply'),draft);assert.deepEqual(await tool(),idleTool);
 await page.locator('#reply').press('End');await page.keyboard.type('。');
 assert.equal(await page.locator('#composeError').isVisible(),false);
 // Editing while it runs cancels it: the late result does not overwrite the newer text.
 let release=holdNextPost(),sent=posts.length;await page.click('#rewriteDraft');await posted(sent+1);
 assert.deepEqual(await tool(),{shown:true,name:'正在整理表达',text:'整理中…',disabled:true});
 await page.fill('#reply','后来改的要求');assert.deepEqual(await tool(),idleTool,'typing cancels the rewrite');
 release();await page.waitForTimeout(150);
 assert.equal(await page.inputValue('#reply'),'后来改的要求');assert.deepEqual(await tool(),idleTool);
 // Clearing the box while it runs: the button goes and the box stays empty.
 release=holdNextPost();sent=posts.length;await page.click('#rewriteDraft');await posted(sent+1);
 await page.fill('#reply','');assert.equal((await tool()).shown,false);
 release();await page.waitForTimeout(150);
 assert.equal(await page.inputValue('#reply'),'');assert.equal((await tool()).shown,false);
 // Sending while it runs sends what is in the box, straight away, and the late result does not come back.
 await page.fill('#reply','原样发出去');
 release=holdNextPost();sent=posts.length;await page.click('#rewriteDraft');await posted(sent+1);
 await page.locator('#reply').press('Enter');
 await posted(sent+2);release();
 await page.waitForFunction(()=>[...document.querySelectorAll('#messages .bubble.user')].some(n=>n.textContent.includes('原样发出去')));
 assert.deepEqual(posts.at(-1),{path:'/api/codex/threads/'+idle+'/turns',body:{text:'原样发出去',confirmed:true,model:'sonnet',mode:'queue'}});
 await page.waitForTimeout(150);
 assert.equal(await page.inputValue('#reply'),'');assert.equal(await confirmOpen(),false);
 // Switching conversation while it runs: the other conversation's draft is left alone.
 await page.fill('#reply',draft);
 release=holdNextPost();sent=posts.length;await page.click('#rewriteDraft');await posted(sent+1);
 await open(busy);await page.fill('#reply','另一会话草稿');release();await page.waitForTimeout(150);
 assert.equal(await page.inputValue('#reply'),'另一会话草稿');assert.deepEqual(await tool(),idleTool);
 assert.equal(await page.locator('#send').innerText(),'排队发送');
 // While a turn runs: rewrite, then queue the result with 排队发送.
 await page.click('#rewriteDraft');await page.waitForFunction(()=>document.querySelector('#rewriteDraft').dataset.state==='undo');
 assert.equal(await page.inputValue('#reply'),'请添加整理按钮，不自动发送。');
 assert(posts.every(p=>p.path==='/api/draft/rewrite'||p.body.text==='原样发出去'),'整理 never sends a message by itself');
 // Phone layouts: idle with text, running with text, and 撤销 after a rewrite all fit the row.
 await open(idle);await page.fill('#reply',draft);
 for(const width of [390,320]){
  await page.setViewportSize({width,height:780});
  await open(idle);await page.fill('#reply',draft);await frames();
  assert.deepEqual(await composerLayout(),{inside:true,overlaps:[],labelCut:false,page:width,tool:false},width+'px, idle with text');
  await open(busy);await page.fill('#reply',draft);await frames();
  assert.equal(await page.locator('#send').innerText(),'排队发送');assert.equal(await page.locator('#stop').isVisible(),true);
  assert.deepEqual(await composerLayout(),{inside:true,overlaps:[],labelCut:false,page:width,tool:false},width+'px, running with text');
  await page.click('#draftActionsButton');await page.click('#draftActionsRewrite');await page.waitForFunction(()=>document.querySelector('#rewriteDraft').dataset.state==='undo');await frames();
  assert.deepEqual(await composerLayout(),{inside:true,overlaps:[],labelCut:false,page:width,tool:false},width+'px, 撤销 after a rewrite');
  await page.click('#draftActionsButton');assert.equal(await page.locator('#draftActionsRewrite').innerText(),'撤销整理');await page.keyboard.press('Escape');
 }
 assert.deepEqual(dialogs,[],'no browser dialogs');
 await page.close();

 posts.length=0;
 // The desktop Codex workspace: a reply opens the confirmation dialog, where the draft can be rewritten.
 await start({projects:[{id:'p',name:'Project',threads:[{id:idle,title:'Idle chat',status:{type:'idle'}}]}]});
 await open(idle);await page.waitForSelector('[data-message-id="a1"]');
 await page.fill('#reply','嗯那个，加个整理按钮，不要自动发送。');
 const original=await page.inputValue('#reply');
 assert.equal((await tool()).shown,false,'no 整理 in the desktop composer, as on the admin\'s page: his dialog has 整理表达');
 await page.click('#send');assert.equal(await confirmOpen(),true);assert.equal(posts.length,0);
 assert.equal(await page.locator('#confirmDialog #rewrite').count(),1);
 await page.click('#rewrite');await page.waitForSelector('#undoRewrite:visible');
 assert.equal(await page.inputValue('#confirmText'),'请添加整理按钮，不自动发送。');
 assert.deepEqual(posts,[{path:'/api/draft/rewrite',body:{text:original}}],'only the draft is sent, to be rewritten');
 assert.equal(await confirmOpen(),true,'nothing is sent by the rewrite');
 await page.click('#undoRewrite');assert.equal(await page.inputValue('#confirmText'),original);
 // A failure keeps the text and says why.
 failNext='API 不可用';await page.click('#rewrite');await page.waitForFunction(()=>document.querySelector('#rewriteError').textContent==='API 不可用');
 assert.equal(await page.inputValue('#confirmText'),original);
 // Editing while it runs: the late result does not overwrite the newer text.
 release=holdNextPost();await page.click('#rewrite');await posted(3);
 await page.fill('#confirmText','后来改的要求');release();await page.waitForTimeout(150);
 assert.equal(await page.inputValue('#confirmText'),'后来改的要求');
 // Cancelling the dialog while it runs: the box keeps what was written, and the late result is dropped.
 release=holdNextPost();await page.click('#rewrite');await posted(4);await page.click('#confirmBack');
 release();await page.waitForTimeout(150);
 assert.equal(await page.inputValue('#reply'),'后来改的要求');
 await page.fill('#reply',original);await page.click('#send');
 await page.click('#rewrite');await page.waitForSelector('#undoRewrite:visible');
 assert(posts.every(p=>p.path==='/api/draft/rewrite'));
 // Phone layouts: the dialog's buttons stay on screen.
 await page.setViewportSize({width:390,height:844});await frames();
 assert.equal(await page.locator('#undoRewrite').isVisible(),true);
 let box=await page.locator('#rewrite').boundingBox();assert(box.x>=0&&box.x+box.width<=390);
 await page.setViewportSize({width:320,height:740});await frames();
 box=await page.locator('#rewrite').boundingBox();assert(box.x>=0&&box.x+box.width<=320);
 // Confirming sends the rewritten text.
 await page.click('#confirmSend');await posted(6);assert(posts[5].path.endsWith('/turns'));
 assert.equal(posts[5].body.text,'请添加整理按钮，不自动发送。');assert.equal(posts[5].body.mode,'immediate');
 await page.waitForFunction(()=>!document.querySelector('#confirmDialog').open);
 // A failed send keeps the dialog open with the text.
 await page.fill('#reply','失败时保留');await page.click('#send');failNext='无法发送';await page.click('#confirmSend');
 await page.waitForFunction(()=>document.querySelector('#rewriteError').textContent.includes('无法发送'));
 assert.equal(await confirmOpen(),true);assert.equal(await page.inputValue('#confirmText'),'失败时保留');
 await page.click('#confirmBack');

 // A new task goes through the same dialog after 核对任务, 整理表达 included.
 await page.setViewportSize({width:1280,height:900});
 await page.click('#newButton');await page.fill('#newTask','那个，新开一个任务，嗯，整理一下');await page.click('#newReview');
 assert.equal(await confirmOpen(),true);assert.equal(await page.locator('#confirmTarget').innerText(),'新会话 · Project');
 sent=posts.length;
 await page.click('#rewrite');await page.waitForSelector('#undoRewrite:visible');
 assert.equal(await page.inputValue('#confirmText'),'请添加整理按钮，不自动发送。');
 assert.deepEqual(posts.slice(sent),[{path:'/api/draft/rewrite',body:{text:'那个，新开一个任务，嗯，整理一下'}}]);
 await page.click('#undoRewrite');assert.equal(await page.inputValue('#confirmText'),'那个，新开一个任务，嗯，整理一下');
 await page.click('#rewrite');await page.waitForSelector('#undoRewrite:visible');
 sent=posts.length;await page.click('#confirmSend');await posted(sent+1);
 assert.deepEqual(posts.at(-1),{path:'/api/codex/projects/p/threads',body:{text:'请添加整理按钮，不自动发送。',confirmed:true,mode:'immediate'}});
 await page.close();

 assert.deepEqual(dialogs,[],'no browser dialogs');
 assert.deepEqual(errors,[]);console.log('PASS: 整理 in the CLI composer (none on desktop) and 整理表达 in the confirmation dialog (desktop Codex replies and new tasks): rewrite, undo, failure, editing, clearing, sending, switching, no auto-send, 320/390 layouts');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
