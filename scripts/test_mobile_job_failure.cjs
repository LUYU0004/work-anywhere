const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// A message that never ran comes back to the box with 指令发送失败. One that ran and then failed (say on a usage
// limit an hour in) did part of the work: the box is left alone, and the session's history shows the reason.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const errors=[],jobs={};let posts=0;
 const idle='11111111-1111-1111-1111-111111111111';
 const listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true}],projects:[{id:'claude-mat',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[
  {id:idle,title:'Idle chat',provider:'claude',model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:300}]}]};
 const page=await browser.newPage({viewport:{width:390,height:800}});page.setDefaultTimeout(5000);
 page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude')});
 await page.route('**/*',async route=>{
  const request=route.request(),path=new URL(request.url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects')return route.fulfill({json:listing});
  if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'default',name:'默认',provider:'claude'}]}});
  if(request.method()==='POST'){posts++;const id=String(posts).repeat(32);jobs[id]={status:'waiting'};return route.fulfill({status:202,json:{job_id:id,thread_id:idle,status:'waiting'}})}
  if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
  if(path.startsWith('/api/codex/jobs/')){const id=path.split('/')[4];return route.fulfill({json:{id,thread_id:idle,...jobs[id]}})}
  return route.fulfill({json:{}});
 });
 await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length>0);
 await page.evaluate(id=>{const f=findThread(id);return openThread(f.project,f.thread)},idle);
 const send=async text=>{await page.fill('#reply',text);await page.click('#send');await page.waitForFunction(()=>document.querySelector('#confirmDialog').open);await page.click('#confirmSend');await page.waitForFunction(()=>document.querySelector('#reply').value===''&&!document.querySelector('#confirmDialog').open)};
 const notices=()=>page.locator('#live .bubble').allTextContents();

 // Never ran: the message comes back, with the reason.
 await send('第一条');
 jobs['1'.repeat(32)]={status:'failed',error:'这条会话正在本机工具中运行，请等待完成后再续聊',input_text:'第一条'};
 await page.evaluate(()=>pollTrackedJobs());
 await page.waitForFunction(()=>document.querySelector('#reply').value==='第一条');
 assert.ok((await notices()).some(t=>t.includes('指令发送失败：这条会话正在本机工具中运行')));

 // Ran, then failed: nothing comes back and no 指令发送失败.
 await page.fill('#reply','');await page.evaluate(()=>$('live').replaceChildren());
 await send('第二条');
 await page.fill('#reply','正在写的下一条');
 jobs['2'.repeat(32)]={status:'failed',error:"AI 执行未成功：You've hit your 5-hour limit · resets 3am",input_text:'第二条',started_at:1796500000};
 await page.evaluate(()=>pollTrackedJobs());
 await page.waitForFunction(id=>!trackedJobs[id],'2'.repeat(32));
 assert.equal(await page.inputValue('#reply'),'正在写的下一条','the box is left alone');
 assert.ok(!(await notices()).some(t=>t.includes('指令发送失败')),'a run that started is not reported as a failed send');

 assert.deepEqual(errors,[]);
 console.log('ok');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
