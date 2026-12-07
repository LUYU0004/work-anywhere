const fs=require('fs'),assert=require('assert'),{execFileSync}=require('child_process');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// The desktop workspace (the admin's Windows Codex Desktop bridge: no 'multi' provider) must stay the admin's page
// (ac922ec): a single weekly ring next to the model and no quota rows in the model menu, no 整理 button in the composer,
// every send through his confirmation dialog with 整理表达, no 待继续 even when a listing carries a followup, and the
// composer row as he laid it out. Where git still has ac922ec, the page is also compared with his, side by side.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const errors=[],posts=[];let usage,page;
 const now=Math.floor(Date.now()/1000);
 const idle='11111111-1111-1111-1111-111111111111',busy='22222222-2222-2222-2222-222222222222',waiting='33333333-3333-3333-3333-333333333333';
 const thread=(id,title,extra={})=>({id,title,model:'gpt-5.5',status:{type:'idle'},updated_at:now-600,...extra});
 // As desktop_bridge.py lists it: no provider at all, and here a followup it must not get (the API judges CLI workspaces only).
 const listing={device:'Windows',projects:[{id:'p1',name:'work-anywhere',threads:[thread(idle,'整理首页布局'),thread(busy,'修复同步问题',{status:{type:'active'},updated_at:now-60}),
  thread(waiting,'需要确认的会话',{followup:{kind:'question',rev:'r1'},updated_at:now-1200})]},{id:'p2',name:'MiniTrading',threads:[thread('44444444-4444-4444-4444-444444444444','回测脚本',{updated_at:now-7200})]}]};
 const windows=(session,weekly)=>({rateLimitsByLimitId:{codex:{limitName:'Codex',primary:{windowDurationMins:300,usedPercent:session,resetsAt:now+3600},secondary:{windowDurationMins:10080,usedPercent:weekly,resetsAt:now+86400*2}}}});
 const start=async(html,viewport={width:1280,height:900})=>{
  page=await browser.newPage({viewport});page.setDefaultTimeout(5000);
  page.on('pageerror',e=>errors.push(e.message));page.on('dialog',d=>void d.dismiss());
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
  await page.route('**/*',async route=>{
   const request=route.request(),path=new URL(request.url()).pathname;
   if(path==='/')return route.fulfill({contentType:'text/html',body:html});
   if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   if(path==='/api/codex/projects')return route.fulfill({json:listing});
   if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'gpt-5.5',name:'GPT-5.5'},{id:'gpt-5.5-max',name:'GPT-5.5 Max'}]}});
   if(path==='/api/codex/usage')return route.fulfill({json:usage});
   if(request.method()==='POST'){
    posts.push({path,body:JSON.parse(request.postData())});
    if(path==='/api/draft/rewrite')return route.fulfill({json:{text:'请把首页布局再整理一下。'}});
    return route.fulfill({status:202,json:{job_id:'j'.repeat(32),thread_id:idle,status:'waiting'}});
   }
   if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[{id:'a1',role:'assistant',text:'上一轮的回复'}],next_cursor:null}});
   if(path.startsWith('/api/codex/jobs/'))return route.fulfill({json:{status:'waiting'}});
   return route.fulfill({json:{}});
  });
  await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length>0);
 };
 const frames=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
 // Slides and fades done (the running label's pulse never is), so both pages are measured at rest.
 const settled=async()=>{await frames();await page.evaluate(()=>Promise.all(document.getAnimations().filter(a=>a.effect?.getComputedTiming().iterations!==Infinity).map(a=>a.finished.catch(()=>{}))));await frames()};
 const open=async id=>{await page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},id);await page.waitForSelector('[data-message-id="a1"]');await frames()};
 const setUsage=async payload=>{usage=payload;await page.waitForFunction(()=>!usageBusy);await page.evaluate(()=>loadUsage(true));await frames()};
 const ours=fs.readFileSync('apps/mobile/index.html','utf8');

 usage=windows(35,62);
 await start(ours);
 assert.equal(await page.evaluate(()=>cliMode()),false,'a listing without the multi provider is the desktop workspace');
 assert.equal(await page.evaluate(()=>document.documentElement.classList.contains('cli-mode')),false);

 // No 待继续: no section, no label, and the session stays in its project.
 await page.waitForSelector('#runningTasks');
 assert.deepEqual(await page.evaluate(()=>[document.querySelector('#followupTasks'),document.querySelector('.followup-label'),document.querySelector('.followup-done')]),[null,null,null],'no 待继续 on the desktop workspace');
 await page.locator('.project summary').first().click();
 assert.equal(await page.locator('#projects .thread[data-thread-id="'+waiting+'"]').getAttribute('aria-label'),'需要确认的会话','listed in its project like any other session');

 // A single weekly ring: what is left of the week; the 5-hour window shows nowhere.
 await open(idle);await setUsage(windows(35,62));
 const quota=()=>page.evaluate(()=>{
  const usage=document.querySelector('#usage'),ring=usage.querySelector('.weekly-ring'),shown=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).display!=='none';
  return {tag:usage.tagName,role:usage.getAttribute('role'),name:usage.getAttribute('aria-label'),shown:shown(usage),
   ring:ring&&[ring.getAttribute('role'),ring.getAttribute('aria-label'),ring.getAttribute('aria-valuenow'),ring.style.getPropertyValue('--remaining')],
   number:usage.querySelector('.weekly-number')?.textContent??null,warning:!!usage.querySelector('.usage-week.warning'),title:usage.title,
   rings:document.querySelector('#quota').childElementCount,quotaShown:shown(document.querySelector('#quota')),
   menuRows:document.querySelector('#usageDetail').childElementCount,dot:document.querySelector('#modelButton').classList.contains('quota-warning')};
 });
 assert.deepEqual(await quota(),{tag:'DIV',role:'status',name:'本周剩余额度',shown:true,ring:['progressbar','本周剩余额度','38','38%'],number:'38%',warning:false,title:'',
  rings:0,quotaShown:false,menuRows:0,dot:false},'the admin\'s weekly ring, and nothing of the CLI rings or menu rows');
 // His warning: 20% or less left of the week; a 5-hour window running low does not count.
 await setUsage(windows(95,10));
 assert.deepEqual(await quota().then(q=>[q.number,q.warning,q.dot]),['90%',false,false],'a low 5-hour window does not warn');
 await setUsage(windows(10,85));
 assert.deepEqual(await quota().then(q=>[q.number,q.warning,q.dot]),['15%',true,true],'15% left warns on the ring and the model button');
 await setUsage({...windows(10,50),stale:true});
 assert.equal((await quota()).title,'额度为上次读取结果，刷新暂未成功','a stale read in the ring\'s tooltip');
 await setUsage({rateLimitsByLimitId:{codex:{primary:{windowDurationMins:300,usedPercent:20}}}});
 assert.deepEqual(await quota().then(q=>[q.shown,q.ring,q.rings,q.dot]),[false,null,0,false],'no weekly window, no ring');
 await setUsage(windows(35,62));

 // The model menu lists the models only; the ring is a status, not a button into the menu.
 await page.click('#modelButton');await frames();
 assert.equal(await page.evaluate(()=>document.querySelector('#modelMenu').innerText.replace(/\s+/g,' ').trim()),'模型 GPT-5.5 GPT-5.5 Max','no quota rows in the menu');
 await page.keyboard.press('Escape');
 await page.click('#usage');await frames();
 assert.equal(await page.locator('#modelMenu').isVisible(),false,'tapping the ring opens nothing');

 // No 整理 in the composer, with or without text, idle or running; the row is the admin's (no fitting).
 const composer=()=>page.evaluate(()=>{const row=document.querySelector('.compose-actions'),tool=document.querySelector('#rewriteDraft');
  return {tool:!tool.classList.contains('hidden')||tool.getClientRects().length>0,fit:row.hasAttribute('data-fit'),send:document.querySelector('#send').textContent,stop:!document.querySelector('#stop').classList.contains('hidden')}});
 assert.deepEqual(await composer(),{tool:false,fit:false,send:'发送',stop:false});
 await page.fill('#reply','嗯那个首页再整理下');await frames();
 assert.deepEqual(await composer(),{tool:false,fit:false,send:'发送',stop:false},'text in the box brings no 整理 button');
 for(const width of [390,320]){await page.setViewportSize({width,height:844});await frames();assert.deepEqual(await composer(),{tool:false,fit:false,send:'发送',stop:false},'nor at '+width+'px')}
 await page.setViewportSize({width:1280,height:900});

 // Sending goes through his confirmation dialog, whose 整理表达 rewrites the text there; nothing is sent before 确认.
 await page.click('#send');
 assert.equal(await page.evaluate(()=>document.querySelector('#confirmDialog').open),true,'send opens the confirmation dialog');
 assert.deepEqual(posts,[],'nothing sent yet');
 assert.equal(await page.locator('#confirmTarget').textContent(),'当前会话 · 整理首页布局');
 assert.equal(await page.inputValue('#confirmText'),'嗯那个首页再整理下');
 assert.equal(await page.locator('#rewrite').innerText(),'整理表达');
 await page.click('#rewrite');await page.waitForFunction(()=>!document.querySelector('#undoRewrite').classList.contains('hidden'));
 assert.equal(await page.inputValue('#confirmText'),'请把首页布局再整理一下。','the dialog\'s text is rewritten');
 assert.equal(await page.locator('#rewriteMessage').textContent(),'已整理，可修改后发送。');
 assert.deepEqual(posts,[{path:'/api/draft/rewrite',body:{text:'嗯那个首页再整理下'}}],'only the rewrite was asked for');
 await page.click('#undoRewrite');
 assert.equal(await page.inputValue('#confirmText'),'嗯那个首页再整理下','撤销 puts the original back');
 await page.click('#confirmSend');await page.waitForFunction(()=>!document.querySelector('#confirmDialog').open);
 assert.deepEqual(posts[1],{path:'/api/codex/threads/'+idle+'/turns',body:{text:'嗯那个首页再整理下',confirmed:true,model:'gpt-5.5',mode:'immediate'}},'confirmed, it is sent');
 // A running conversation: still 发送 and the dialog, never ■ 停止 or 排队发送.
 await open(busy);
 assert.deepEqual(await composer(),{tool:false,fit:false,send:'发送',stop:false},'a running conversation keeps 发送');
 await page.fill('#reply','继续');await frames();
 assert.deepEqual(await composer(),{tool:false,fit:false,send:'发送',stop:false});
 await page.click('#send');assert.equal(await page.evaluate(()=>document.querySelector('#confirmDialog').open),true);
 await page.click('#confirmBack');await page.fill('#reply','');
 await page.close();

 // Side by side with the admin's page, where git still has it: what is on screen must be the same.
 let admin=null;try{admin=execFileSync('git',['show','ac922ec:apps/mobile/index.html'],{encoding:'utf8',stdio:['ignore','pipe','ignore']})}catch{}
 if(admin){
  const capture=async(html,width)=>{
   usage=windows(35,62);await start(html,{width,height:width<500?844:900});await page.waitForSelector('#runningTasks');
   await page.evaluate(()=>loadUsage(true));await page.waitForFunction(()=>!usageBusy);await frames();
   const shot=async()=>{await settled();return page.evaluate(()=>{
    const shown=e=>e.getClientRects().length>0&&getComputedStyle(e).visibility!=='hidden',box=e=>{const r=e.getBoundingClientRect();return [r.left,r.top,r.width,r.height].map(Math.round).join(',')};
    return {sidebar:[...document.querySelectorAll('#projects .activity-heading,#projects .project-name,#projects .thread')].filter(shown).map(e=>(e.getAttribute('aria-label')||e.textContent).replace(/\s+/g,' ').trim()),
     composer:[...document.querySelectorAll('.compose-actions > *, .compose-actions .model-button, .compose-actions .usage-week > *')].filter(shown).map(e=>(e.className||e.id)+' '+box(e)+' '+e.textContent.replace(/\s+/g,' ').trim()),
     reply:box(document.querySelector('#reply')),menu:shown(document.querySelector('#modelMenu'))?document.querySelector('#modelMenu').innerText.replace(/\s+/g,' ').trim():null,
     dialog:[...document.querySelectorAll('dialog')].filter(d=>d.open).map(d=>d.id+' '+box(d)+' '+d.innerText.replace(/\s+/g,' ').trim()),hint:document.querySelector('#jobStatus').textContent};
   })};
   const states=[await shot()];
   await open(idle);states.push(await shot());
   await page.fill('#reply','嗯那个首页再整理下');await frames();states.push(await shot());
   await page.click('#modelButton');await frames();states.push(await shot());await page.keyboard.press('Escape');
   await page.click('#send');await frames();states.push(await shot());
   await page.click('#rewrite');await page.waitForFunction(()=>!document.querySelector('#undoRewrite').classList.contains('hidden'));states.push(await shot());
   await page.click('#confirmBack');await page.fill('#reply','');
   await open(busy);await page.fill('#reply','继续');await frames();states.push(await shot());
   await page.close();return states;
  };
  for(const width of [390,1280]){
   const theirs=await capture(admin,width),mine=await capture(ours,width);
   const names=['list','open','with text','model menu','confirm','rewritten','running with text'];
   for(const [i,name] of names.entries()){
    const differs=Object.keys(theirs[i]).filter(key=>JSON.stringify(mine[i][key])!==JSON.stringify(theirs[i][key]));
    assert.deepEqual(differs,[],`${name} at ${width}px looks as on the admin's page:\n`+differs.map(key=>key+'\n admin: '+JSON.stringify(theirs[i][key])+'\n ours:  '+JSON.stringify(mine[i][key])).join('\n'));
   }
  }
 }else console.log('note: ac922ec is not in this checkout; skipped the side-by-side comparison');
 assert.deepEqual(errors,[]);
 console.log('PASS: desktop workspace is the admin\'s page: one weekly ring, no menu rows, no 整理 button, the confirmation dialog with 整理表达, no 待继续'+(admin?', same as ac922ec at 390/1280':''));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
