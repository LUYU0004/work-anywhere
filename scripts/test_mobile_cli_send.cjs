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
