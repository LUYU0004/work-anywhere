const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// Like the official apps: while a web task runs, an empty composer's button stops it; once there is text the
// button queues it and a small stop button stays beside it. Stopping hands queued messages back to the box.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const errors=[];
 const busy='22222222-2222-2222-2222-222222222222',idle='11111111-1111-1111-1111-111111111111',local='12121212-1212-1212-1212-121212121212',vscode='13131313-1313-1313-1313-131313131313',codexOpen='14141414-1414-1414-1414-141414141414';
 const thread=(id,title,running,extra={})=>({id,title,provider:'claude',model:'default',status:{type:running?'active':'idle'},runtime_phase:running?'running':'idle',queued_count:0,updated_at:300,...extra});
 const providers=[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}];
 const cli={provider:'multi',device:'217',providers,projects:[{id:'claude-mat',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[
  thread(busy,'Busy chat',true),thread(idle,'Idle chat',false),thread(local,'Terminal chat',true,{external_active:true}),thread(vscode,'Open in VS Code',false,{local_open:true}),{...thread(codexOpen,'Codex open in VS Code',false,{local_open:true}),provider:'codex'}]}]};
 const windows={provider:'codex',device:'Windows',projects:[{id:'p1',name:'work',threads:[{...thread(busy,'Busy desktop chat',true),provider:'codex'}]}]};
 let listing=cli,stopReply={status:200,json:{stopped:'s'.repeat(32),cancelled:[]}};
 const posts=[],jobs={};
 const openPage=async()=>{
  const page=await browser.newPage({viewport:{width:390,height:800}});page.setDefaultTimeout(5000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude')});
  await page.route('**/*',async route=>{
   const request=route.request(),path=new URL(request.url()).pathname;
   if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   if(path==='/api/codex/projects')return route.fulfill({json:listing});
   if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'default',name:'默认',provider:'claude'}]}});
   if(request.method()==='POST'){
    posts.push({path,body:JSON.parse(request.postData()||'null')});
    if(path.endsWith('/stop'))return route.fulfill(stopReply);
    const id=String(posts.length).repeat(32);jobs[id]='waiting';
    return route.fulfill({status:202,json:{job_id:id,thread_id:path.split('/')[4],status:'waiting'}});
   }
   if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[{id:'a1',role:'assistant',text:'进行中的回复'}],next_cursor:null}});
   if(path.startsWith('/api/codex/jobs/')){const id=path.split('/')[4];return route.fulfill({json:{id,status:jobs[id]||'waiting',thread_id:busy}})}
   return route.fulfill({json:{}});
  });
  await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length>0);
  return page;
 };
 const open=(page,id)=>page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},id);
 const sendText=page=>page.locator('#send').innerText();
 const stopShown=page=>page.locator('#stop').isVisible();

 let page=await openPage();
 // A running session with an empty composer: the send button stops it.
 await open(page,busy);await page.waitForSelector('[data-message-id="a1"]');
 assert.equal(await sendText(page),'■ 停止');
 assert.equal(await page.locator('#send').getAttribute('data-mode'),'stop');
 assert.equal(await stopShown(page),false);
 // Typing turns it back into a queue button, with the small stop button beside it.
 await page.fill('#reply','再加一个测试');
 assert.equal(await sendText(page),'排队发送');
 assert.equal(await stopShown(page),true);
 assert.equal(await page.locator('#stop').getAttribute('aria-label'),'停止');
 // 排队发送 opens the confirmation dialog first, set to queue.
 await page.click('#send');await page.waitForFunction(()=>document.querySelector('#confirmDialog').open);
 assert.equal(await page.locator('input[name=deliveryMode]:checked').inputValue(),'queue');
 await page.click('#confirmSend');
 await page.waitForFunction(()=>[...document.querySelectorAll('#messages .bubble.user')].some(n=>n.textContent.includes('再加一个测试')));
 const queuedJob='1'.repeat(32);
 assert.equal(posts.at(-1).body.mode,'queue');
 await page.waitForFunction(()=>!document.querySelector('#confirmDialog').open);
 assert.equal(await sendText(page),'■ 停止','the box is empty again after queueing');

 // Stopping: the queued message comes back to the box and its pending bubble goes away.
 stopReply={status:200,json:{stopped:'s'.repeat(32),cancelled:['再加一个测试']}};
 await page.click('#send');
 await page.waitForFunction(()=>document.querySelector('#reply').value==='再加一个测试');
 assert.deepEqual(posts.at(-1),{path:'/api/codex/threads/'+busy+'/stop',body:{}});
 jobs[queuedJob]='cancelled';
 await page.evaluate(()=>pollTrackedJobs());
 await page.waitForFunction(id=>!document.querySelector('[data-message-id="local:'+id+'"]')&&!trackedJobs[id],queuedJob);
 assert.equal(await page.locator('.bubble').filter({hasText:'发送失败'}).count(),0,'a cancelled message is not reported as a failure');

 // The small stop button stops too, and queued texts go in front of what is being typed.
 stopReply={status:200,json:{stopped:'s'.repeat(32),cancelled:['第一条','第二条']}};
 await page.fill('#reply','正在写的');await page.click('#stop');
 await page.waitForFunction(()=>document.querySelector('#reply').value.startsWith('第一条'));
 assert.equal(await page.inputValue('#reply'),'第一条\n\n第二条\n\n正在写的');

 // A failed stop says why above the box.
 stopReply={status:503,json:{error:'本机 Codex 未连接'}};
 await page.fill('#reply','');await page.click('#send');
 await page.waitForFunction(()=>!document.querySelector('#composeError').classList.contains('hidden'));
 assert.equal(await page.locator('#composeError').innerText(),'停止失败：本机 Codex 未连接');

 // Nothing to stop on an idle session, nor on one running in a terminal on the computer.
 await open(page,idle);
 assert.equal(await sendText(page),'发送');
 assert.equal(await stopShown(page),false);
 assert.notEqual(await page.locator('#send').getAttribute('data-mode'),'stop');
 assert.equal(await page.locator('#localNote').isVisible(),false);
 await open(page,local);
 assert.equal(await sendText(page),'终端运行中');
 assert.equal(await stopShown(page),false);
 assert.equal(await page.locator('#localNote').isVisible(),false,'a session running on the computer says so instead');
 // Open on the computer but idle: the web can send, and says the open window won't see it until reopened.
 await open(page,vscode);
 assert.equal(await sendText(page),'发送');
 assert.equal(await page.locator('#localNote').isVisible(),true);
 assert.match(await page.locator('#localNote').innerText(),/回到电脑后请重新打开/);
 // Codex will not open a thread another window holds, so its note says to close it there first.
 await open(page,codexOpen);
 assert.match(await page.locator('#localNote').innerText(),/Codex 不允许两边同时打开/);
 await page.close();

 // The Windows Codex desktop workspace has no stop.
 listing=windows;page=await openPage();
 await open(page,busy);await page.fill('#reply','');
 assert.notEqual(await sendText(page),'■ 停止');
 assert.equal(await stopShown(page),false);
 await page.close();

 assert.deepEqual(errors,[]);
 console.log('ok');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
