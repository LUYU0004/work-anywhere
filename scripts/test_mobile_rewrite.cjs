const fs=require('fs'),os=require('os'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// 整理表达 in the send confirmation dialog of the CLI workspace (bridge reports provider 'multi'): rewrite, undo,
// failure, edits and session changes during a rewrite, queueing after it, a failed send, and the phone layouts.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:900}});page.setDefaultTimeout(5000);
 const errors=[],dialogs=[],posts=[];let failNext=null,hold=null;
 page.on('pageerror',e=>errors.push(e.message));
 page.on('dialog',d=>{dialogs.push(d.message());void d.dismiss()});
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude')});
 const idle='11111111-1111-1111-1111-111111111111',busy='22222222-2222-2222-2222-222222222222',local='12121212-1212-1212-1212-121212121212';
 const listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}],projects:[
  {id:'claude-mat',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[
   {id:idle,title:'Idle chat',provider:'claude',model:'sonnet',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:300},
   {id:busy,title:'Busy chat',provider:'claude',model:'sonnet',status:{type:'active'},runtime_phase:'running',queued_count:0,updated_at:400},
   {id:local,title:'Terminal chat',provider:'claude',model:'sonnet',status:{type:'active'},runtime_phase:'running',queued_count:0,updated_at:350,external_active:true}]}]};
 const models={models:[{id:'default',name:'Claude 默认',provider:'claude'},{id:'sonnet',name:'Sonnet',provider:'claude'},{id:'gpt-test',name:'GPT test',provider:'codex'}]};
 await page.route('**/*',async route=>{
  const request=route.request(),path=new URL(request.url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects')return route.fulfill({json:listing});
  if(path==='/api/codex/models')return route.fulfill({json:models});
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
 });
 const open=id=>page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},id);
 const confirmOpen=()=>page.evaluate(()=>document.querySelector('#confirmDialog').open);
 // The next POST is answered only when the returned function is called, as on a slow connection.
 const holdNextPost=()=>{let release;hold=new Promise(resolve=>release=resolve);return release};
 const posted=async count=>{for(let i=0;posts.length<count;i++){assert(i<250,'the POST never arrived');await page.waitForTimeout(20)}};
 const shownTexts=()=>page.locator('#messages .bubble, #live .bubble').allTextContents();

 await page.goto('http://workanywhere.test/');
 await page.waitForFunction(()=>projects.length>0);
 await open(idle);await page.waitForSelector('[data-message-id="a1"]');



 await page.fill('#reply','嗯那个，加个整理按钮，不要自动发送。');
 const original=await page.inputValue('#reply');
 await page.click('#send');assert.equal(await confirmOpen(),true);assert.equal(posts.length,0);
 assert.equal(await page.locator('#confirmDialog #rewrite').count(),1);
 assert.equal(await page.locator('.compose-actions #rewrite').count(),0);
 await page.click('#rewrite');await page.waitForSelector('#undoRewrite:visible');
 assert.equal(await page.inputValue('#confirmText'),'请添加整理按钮，不自动发送。');
 assert.deepEqual(posts,[{path:'/api/draft/rewrite',body:{text:original}}]);
 await page.click('#undoRewrite');assert.equal(await page.inputValue('#confirmText'),original);
 failNext='API 不可用';await page.click('#rewrite');await page.waitForFunction(()=>document.querySelector('#rewriteError').textContent==='API 不可用');
 assert.equal(await page.inputValue('#confirmText'),original);
 let release=holdNextPost();await page.click('#rewrite');await posted(3);
 await page.fill('#confirmText','后来改的要求');release();await page.waitForTimeout(150);
 assert.equal(await page.inputValue('#confirmText'),'后来改的要求');
 release=holdNextPost();await page.click('#rewrite');await posted(4);await page.click('#confirmBack');
 await open(busy);await page.fill('#reply','另一会话草稿');release();await page.waitForTimeout(150);
 assert.equal(await page.inputValue('#reply'),'另一会话草稿');
 assert.equal(await page.locator('#send').innerText(),'排队发送');
 await page.click('#send');assert.equal(await confirmOpen(),true);
 assert.equal(await page.locator('input[name=deliveryMode]:checked').inputValue(),'queue');
 await page.click('#rewrite');await page.waitForSelector('#undoRewrite:visible');
 assert(posts.every(p=>p.path==='/api/draft/rewrite'));
 await page.setViewportSize({width:390,height:844});
 assert.equal(await page.locator('#undoRewrite').isVisible(),true);
 let box=await page.locator('#rewrite').boundingBox();assert(box.x>=0&&box.x+box.width<=390);
 await page.screenshot({path:os.tmpdir()+'/rewrite-dialog-mobile.png'});
 await page.setViewportSize({width:320,height:740});
 box=await page.locator('#rewrite').boundingBox();assert(box.x>=0&&box.x+box.width<=320);
 await page.click('#confirmSend');await posted(6);assert(posts[5].path.endsWith('/turns'));assert.equal(posts[5].body.text,'请添加整理按钮，不自动发送。');assert.equal(posts[5].body.mode,'queue');
 await page.waitForFunction(()=>!document.querySelector('#confirmDialog').open);
 await page.fill('#reply','失败时保留');await page.click('#send');failNext='无法发送';await page.click('#confirmSend');
 await page.waitForFunction(()=>document.querySelector('#rewriteError').textContent.includes('无法发送'));
 assert.equal(await confirmOpen(),true);assert.equal(await page.inputValue('#confirmText'),'失败时保留');
 assert.deepEqual(errors,[]);console.log('confirmation dialog rewrite, undo, failure, editing, cancel, queue submission and mobile layouts passed');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
