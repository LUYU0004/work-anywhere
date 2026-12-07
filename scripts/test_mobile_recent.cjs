const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// CLI workspaces list sessions active in the last 24 hours in 「24 小时内」, under the running and unread sections
// and above the projects, newest first and not repeated in their projects. They go back to their projects once
// 24 hours have passed.
const shots='/tmp/wa-recent-shots';
(async()=>{
 fs.mkdirSync(shots,{recursive:true});
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:900}});page.setDefaultTimeout(5000);
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const now=Math.floor(Date.parse('2026-12-07T18:00:00+08:00')/1000);
 await page.clock.setFixedTime(new Date(now*1000));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude')});
 const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
 const hours=3600;
 const thread=(n,title,ago,extra={})=>({id:id(n),title,provider:'claude',model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:now-ago,...extra});
 const running={status:{type:'active'},runtime_phase:'running'};
 const listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true}],projects:[
  {id:'claude-wa',name:'work-anywhere',provider:'claude',root:'/home/u/work-anywhere',threads:[
   thread(1,'部署到云端之前先确认一下页面上的登录流程和额度显示是否正常',20*60),
   thread(2,'跑测试',60,{desktop_unread:true}),
   thread(3,'正在改样式',30,running),
   thread(4,'整理日志',23*hours),
   thread(5,'上周的会话',3*24*hours)]},
  {id:'claude-mat',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[
   thread(6,'发布数据集',3*hours),thread(7,'昨天之前',25*hours)]}]};
 await page.route('**/*',async route=>{
  const path=new URL(route.request().url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects')return route.fulfill({json:listing});
  if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'default',name:'默认',provider:'claude'}]}});
  if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[{id:'u',role:'user',text:'问'},{id:'a',role:'assistant',phase:'final_answer',text:'答'}],next_cursor:null}});
  return route.fulfill({json:{}});
 });
 const frames=()=>page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 const sections=()=>page.locator('#projects > section.activity-section').evaluateAll(nodes=>nodes.map(n=>n.id+':'+n.querySelector('.activity-heading').textContent));
 const titles=section=>page.locator('#'+section+' .thread-title').allTextContents();
 const group=name=>page.locator('details.project').filter({has:page.locator('.project-name',{hasText:new RegExp('^'+name+'$')})});
 const reload=()=>page.evaluate(()=>loadProjects(true));

 await page.goto('http://workanywhere.test/');await page.waitForSelector('#recentTasks');await frames();

 // 运行中 → 已结束 · 未读 → 24 小时内 → the projects.
 assert.deepEqual(await sections(),['runningTasks:运行中 · 1','completedTasks:已结束 · 未读 · 1','recentTasks:24 小时内 · 3']);
 const order=await page.locator('#projects > *').evaluateAll(nodes=>nodes.map(n=>n.id||n.className));
 assert.deepEqual(order.slice(0,3),['runningTasks','completedTasks','recentTasks']);
 assert(order.slice(3).every(name=>name==='project'),'the projects follow');
 assert.deepEqual(await titles('recentTasks'),['部署到云端之前先确认一下页面上的登录流程和额度显示是否正常','发布数据集','整理日志'],'newest first, across projects');
 assert.deepEqual(await page.locator('#recentTasks .thread-project-name').allTextContents(),['work-anywhere','mat_llm','work-anywhere'],'each row names its project');
 assert.equal(await page.evaluate(()=>document.querySelectorAll('.followup-label,.followup-done,#followupTasks').length),0,'no 待继续 left');
 // Not repeated in their projects; the counts leave them out.
 await group('work-anywhere').locator('summary').click();await group('mat_llm').locator('summary').click();
 assert.deepEqual(await group('work-anywhere').locator('.thread-title').allTextContents(),['上周的会话']);
 assert.equal(await group('work-anywhere').locator('.project-count').textContent(),'1');
 assert.deepEqual(await group('mat_llm').locator('.thread-title').allTextContents(),['昨天之前']);
 await page.screenshot({path:shots+'/desktop-1280.png'});

 // Reading an unread session moves it to 24 小时内, and opening one there keeps it there.
 await page.locator('#completedTasks .thread').click();
 await page.waitForFunction(id=>selectedThread?.id===id&&!completionUnread[id],id(2));await frames();
 assert.deepEqual(await sections(),['runningTasks:运行中 · 1','recentTasks:24 小时内 · 4']);
 assert.deepEqual((await titles('recentTasks'))[0],'跑测试');
 await page.locator('#recentTasks .thread').filter({hasText:'整理日志'}).click();
 await page.waitForFunction(id=>selectedThread?.id===id,id(4));await reload();await frames();
 assert.equal(await page.locator('#recentTasks .thread.active .thread-title').textContent(),'整理日志');

 // A session that finishes running joins 24 小时内 once read; one worked on again in the terminal joins at once.
 Object.assign(listing.projects[0].threads[2],{status:{type:'idle'},runtime_phase:'idle'});
 Object.assign(listing.projects[1].threads[1],{updated_at:now-5*60});
 await reload();await frames();
 // (A finished turn first shows as unread, so 正在改样式 may sit there instead.)
 const after=(await titles('recentTasks')).filter(title=>title!=='正在改样式');
 assert.deepEqual(after,['跑测试','昨天之前','部署到云端之前先确认一下页面上的登录流程和额度显示是否正常','发布数据集','整理日志'],'terminal activity brings an older session back to the top, in order');
 assert.deepEqual(await group('mat_llm').locator('.thread-title').allTextContents(),[],'and out of its project');

 // Two hours later 整理日志 is past 24 hours: back in its project on the next refresh.
 await page.clock.setFixedTime(new Date((now+2*hours)*1000));await reload();await frames();
 assert(!(await titles('recentTasks')).includes('整理日志'),'older than 24 hours leaves the section');
 assert.deepEqual(await group('work-anywhere').locator('.thread-title').allTextContents(),['整理日志','上周的会话']);

 // Rows fit on a phone and on a wide screen.
 for(const [width,height] of [[390,844],[1280,900]]){
  await page.setViewportSize({width,height});
  if(width<700&&await page.locator('#back').isVisible())await page.click('#back');
  await frames();
  const rows=await page.locator('#recentTasks .thread').evaluateAll(rows=>rows.map(row=>{const r=row.getBoundingClientRect(),nav=document.querySelector('#projects').getBoundingClientRect();
   return {title:row.querySelector('.thread-title').textContent,inside:r.left>=nav.left-0.5&&r.right<=nav.right+0.5,overflow:row.scrollWidth>row.clientWidth+0.5}}));
  assert(rows.length>=4,width+': rows listed');
  for(const row of rows){assert(row.inside,width+'px '+row.title+': inside the list');assert(!row.overflow,width+'px '+row.title+': nothing spills out')}
  await page.screenshot({path:shots+'/recent-'+width+'.png'});
 }

 // Searching lists matches only, without the sections.
 await page.fill('#sessionSearch','发布');await frames();
 assert.equal(await page.locator('#recentTasks').count(),0,'search hides the sections');
 await page.fill('#sessionSearch','');await frames();

 assert.deepEqual(errors,[]);
 console.log('PASS: 24 小时内 under running and unread, newest first, not repeated in projects, read and terminal sessions join, leaves after 24 hours, 390px and 1280px rows');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
