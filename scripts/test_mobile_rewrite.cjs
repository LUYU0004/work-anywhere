const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// 整理表达 in the send confirmation dialog, which the desktop Codex workspace (no 'multi' provider) still goes through
// for replies and new tasks: rewrite, undo, failure, edits during a rewrite, cancelling, sending after it, a failed
// send, and the phone layouts. The rewrite never sends anything by itself.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const errors=[],dialogs=[],posts=[];let failNext=null,hold=null,listing,page;
 const idle='11111111-1111-1111-1111-111111111111';
 const serve=async route=>{
  const request=route.request(),path=new URL(request.url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects')return route.fulfill({json:listing});
  if(path==='/api/codex/models')return route.fulfill({json:{models:[]}});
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
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
  await page.route('**/*',serve);
  await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length>0);
 };
 const open=id=>page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},id);
 const confirmOpen=()=>page.evaluate(()=>document.querySelector('#confirmDialog').open);
 // The next POST is answered only when the returned function is called, as on a slow connection.
 const holdNextPost=()=>{let release;hold=new Promise(resolve=>release=resolve);return release};
 const posted=async count=>{for(let i=0;posts.length<count;i++){assert(i<250,'the POST never arrived');await page.waitForTimeout(20)}};
 const frames=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));

 // The desktop Codex workspace: a reply opens the confirmation dialog, where the draft can be rewritten.
 await start({projects:[{id:'p',name:'Project',threads:[{id:idle,title:'Idle chat',status:{type:'idle'}}]}]});
 await open(idle);await page.waitForSelector('[data-message-id="a1"]');
 await page.fill('#reply','嗯那个，加个整理按钮，不要自动发送。');
 const original=await page.inputValue('#reply');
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
 let release=holdNextPost();await page.click('#rewrite');await posted(3);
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
 let sent=posts.length;
 await page.click('#rewrite');await page.waitForSelector('#undoRewrite:visible');
 assert.equal(await page.inputValue('#confirmText'),'请添加整理按钮，不自动发送。');
 assert.deepEqual(posts.slice(sent),[{path:'/api/draft/rewrite',body:{text:'那个，新开一个任务，嗯，整理一下'}}]);
 await page.click('#undoRewrite');assert.equal(await page.inputValue('#confirmText'),'那个，新开一个任务，嗯，整理一下');
 await page.click('#rewrite');await page.waitForSelector('#undoRewrite:visible');
 sent=posts.length;await page.click('#confirmSend');await posted(sent+1);
 assert.deepEqual(posts.at(-1),{path:'/api/codex/projects/p/threads',body:{text:'请添加整理按钮，不自动发送。',confirmed:true,mode:'immediate'}});
 await page.close();

 assert.deepEqual(dialogs,[],'no browser dialogs');
 assert.deepEqual(errors,[]);console.log('PASS: 整理表达 in the confirmation dialog (desktop Codex replies and new tasks): rewrite, undo, failure, editing, cancel, no auto-send, sending, phone layouts');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
