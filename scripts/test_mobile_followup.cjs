const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// Sessions the cloud judged as still needing the user stay in 待继续 under the running and unread sections, even
// after they are read, until 完成 (taken off at once, put back when the cloud refuses) or a new turn.
const shots='/tmp/wa-followup-shots';
(async()=>{
 fs.mkdirSync(shots,{recursive:true});
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:900}});page.setDefaultTimeout(5000);
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude')});
 const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
 const now=Math.floor(Date.now()/1000);
 const thread=(n,title,updated,extra={})=>({id:id(n),title,provider:'claude',model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:now-updated,...extra});
 const followup=(kind,rev='r'+kind)=>({followup:{kind,rev}});
 const running={status:{type:'active'},runtime_phase:'running'};
 const listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true}],projects:[
  {id:'claude-wa',name:'work-anywhere',provider:'claude',root:'/home/u/work-anywhere',threads:[
   thread(1,'部署到云端之前先确认一下页面上的登录流程',120,followup('question')),
   thread(2,'跑测试',60,{...followup('blocked'),desktop_unread:true}),
   thread(3,'正在改样式',30,{...running,...followup('confirm')}),
   thread(4,'整理日志',600,followup('unfinished')),
   thread(5,'普通会话',90)]},
  {id:'claude-mat',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[
   thread(6,'发布数据集',300,followup('confirm')),thread(7,'旧任务',900)]}]};
 const posts=[];let holdDone=null,failDone=false;
 await page.route('**/*',async route=>{
  const request=route.request(),url=new URL(request.url()),path=url.pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects')return route.fulfill({json:listing});
  if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'default',name:'默认',provider:'claude'}]}});
  if(request.method()==='POST'&&path.endsWith('/followup')){
   posts.push({path,search:url.search,body:JSON.parse(request.postData())});
   if(holdDone)await holdDone;
   return failDone?route.fulfill({status:500,json:{error:'暂时无法保存'}}):route.fulfill({json:{ok:true}});
  }
  if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[{id:'u',role:'user',text:'问'},{id:'a',role:'assistant',phase:'final_answer',text:'答'}],next_cursor:null}});
  return route.fulfill({json:{}});
 });
 const frames=()=>page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 const sections=()=>page.locator('#projects > section.activity-section').evaluateAll(nodes=>nodes.map(n=>n.id+':'+n.querySelector('.activity-heading').textContent));
 const titles=section=>page.locator('#'+section+' .thread-title').allTextContents();
 const labels=section=>page.locator('#'+section+' .thread').evaluateAll(rows=>rows.map(row=>row.querySelector('.thread-title').textContent+'='+(row.querySelector('.followup-label')?.textContent||'')));
 const group=name=>page.locator('details.project').filter({has:page.locator('.project-name',{hasText:new RegExp('^'+name+'$')})});
 const reload=()=>page.evaluate(()=>loadProjects(true));

 await page.goto('http://workanywhere.test/');await page.waitForSelector('#followupTasks');await frames();

 // 正在运行 → 已结束 · 未读 → 待继续 → the projects. A running session never shows its judgement.
 assert.deepEqual(await sections(),['runningTasks:正在运行 · 1','completedTasks:已结束 · 未读 · 1','followupTasks:待继续 · 3']);
 const order=await page.locator('#projects > *').evaluateAll(nodes=>nodes.map(n=>n.id||n.className));
 assert.deepEqual(order.slice(0,3),['runningTasks','completedTasks','followupTasks']);
 assert(order.slice(3).every(name=>name==='project'),'the projects follow');
 assert.deepEqual(await labels('runningTasks'),['正在改样式=']);
 assert.deepEqual(await labels('completedTasks'),['跑测试=出错了'],'an unread session with a judgement shows its label');
 assert.deepEqual(await labels('followupTasks'),['部署到云端之前先确认一下页面上的登录流程=等你回答','发布数据集=等你确认','整理日志=还没做完'],'most recent first');
 assert.equal(await page.locator('#followupTasks .followup-done').count(),3);
 assert.equal(await page.locator('#completedTasks .followup-done').count(),0,'完成 belongs to 待继续 only');
 assert.equal(await page.locator('#followupTasks .thread-project-name').first().textContent(),'work-anywhere');
 assert.match(await page.locator('#followupTasks .thread').first().getAttribute('aria-label'),/等你回答/);
 // Sessions listed above are not repeated in their projects, and the counts leave them out.
 await group('work-anywhere').locator('summary').click();await group('mat_llm').locator('summary').click();
 assert.deepEqual(await group('work-anywhere').locator('.thread-title').allTextContents(),['普通会话']);
 assert.equal(await group('work-anywhere').locator('.project-count').textContent(),'1');
 assert.deepEqual(await group('mat_llm').locator('.thread-title').allTextContents(),['旧任务']);
 await page.screenshot({path:shots+'/desktop-1280.png'});

 // Reading an unread session moves it to 待继续 rather than back into its project.
 await page.locator('#completedTasks .thread').click();
 await page.waitForFunction(id=>selectedThread?.id===id&&!completionUnread[id],id(2));await frames();
 assert.deepEqual(await sections(),['runningTasks:正在运行 · 1','followupTasks:待继续 · 4']);
 assert.deepEqual(await labels('followupTasks'),['跑测试=出错了','部署到云端之前先确认一下页面上的登录流程=等你回答','发布数据集=等你确认','整理日志=还没做完']);
 // Opening a 待继续 session keeps it there.
 await page.locator('#followupTasks .thread').filter({hasText:'整理日志'}).click();
 await page.waitForFunction(id=>selectedThread?.id===id,id(4));await reload();await frames();
 assert.equal(await page.locator('#followupTasks .activity-heading').textContent(),'待继续 · 4');
 assert.equal(await page.locator('#followupTasks .thread.active .thread-title').textContent(),'整理日志');

 // 完成 takes the session off at once, then tells the cloud which turn it was for.
 let release;holdDone=new Promise(resolve=>{release=resolve});
 await page.locator('#followupTasks .followup-row').filter({hasText:'发布数据集'}).locator('.followup-done').click();
 await frames();
 assert.deepEqual(await titles('followupTasks'),['跑测试','部署到云端之前先确认一下页面上的登录流程','整理日志'],'gone before the cloud answers');
 assert.deepEqual(await group('mat_llm').locator('.thread-title').allTextContents(),['发布数据集','旧任务'],'back in its project');
 for(let i=0;i<250&&!posts.length;i++)await new Promise(resolve=>setTimeout(resolve,20));
 assert.deepEqual(posts.map(p=>[p.path,p.body]),[['/api/codex/threads/'+id(6)+'/followup',{rev:'rconfirm'}]]);
 // A list that still carries the judgement (read before the cloud stored 完成) does not bring it back meanwhile.
 await reload();await frames();
 assert.deepEqual(await titles('followupTasks'),['跑测试','部署到云端之前先确认一下页面上的登录流程','整理日志']);
 release();holdDone=null;
 delete listing.projects[1].threads[0].followup;
 await reload();await frames();
 assert.equal(await page.locator('#followupTasks .activity-heading').textContent(),'待继续 · 3');
 assert.equal(await page.locator('#archiveFailure').isVisible(),false);

 // A refused 完成 puts the session back and says so.
 failDone=true;
 await page.locator('#followupTasks .followup-row').filter({hasText:'整理日志'}).locator('.followup-done').click();
 await page.waitForFunction(()=>!document.querySelector('#archiveFailure').classList.contains('hidden'));await frames();
 assert.equal(await page.locator('#archiveFailure').textContent(),'标记完成失败，请重试');
 assert.deepEqual(await titles('followupTasks'),['跑测试','部署到云端之前先确认一下页面上的登录流程','整理日志'],'put back');
 assert.equal(posts.length,2);
 failDone=false;

 // A new judgement that arrives with a background refresh is shown; a session that starts running leaves 待继续.
 Object.assign(listing.projects[0].threads[4],followup('question','r5'));
 Object.assign(listing.projects[0].threads[0],running);
 await reload();await frames();
 assert.deepEqual(await labels('runningTasks'),['部署到云端之前先确认一下页面上的登录流程=','正在改样式=']);
 assert.deepEqual(await titles('followupTasks'),['跑测试','普通会话','整理日志']);
 // Its finished turn, judged done, does not come back to 待继续.
 Object.assign(listing.projects[0].threads[0],{status:{type:'idle'},runtime_phase:'idle',updated_at:now});delete listing.projects[0].threads[0].followup;
 await reload();await frames();
 assert(!(await titles('followupTasks')).includes('部署到云端之前先确认一下页面上的登录流程'));

 // Rows keep their layout on a phone and on a wide screen: the label sits on the project line, the title gives way
 // to the time, and 完成 stays whole beside them.
 // Its next turn needs an answer again: once read, it is back in 待继续.
 Object.assign(listing.projects[0].threads[0],followup('question','r1b'));
 await reload();await frames();
 assert.deepEqual(await labels('completedTasks'),['部署到云端之前先确认一下页面上的登录流程=等你回答']);
 await page.locator('#completedTasks .thread').click();
 await page.waitForFunction(id=>!completionUnread[id],id(1));
 for(const [width,height] of [[390,844],[1280,900]]){
  await page.setViewportSize({width,height});
  if(width<700&&await page.locator('#back').isVisible())await page.click('#back');
  await frames();
  const rows=await page.locator('#followupTasks .followup-row').evaluateAll(rows=>rows.map(row=>{
   const box=node=>node?.getBoundingClientRect(),r=box(row),title=row.querySelector('.thread-title'),label=row.querySelector('.followup-label'),
     time=row.querySelector('.thread-time'),done=row.querySelector('.followup-done'),nav=box(document.querySelector('#projects'));
   const project=row.querySelector('.thread-project');
   return {title:title.textContent,row:[r.left,r.right],labelOnProjectLine:label.parentElement===project,projectName:row.querySelector('.thread-project-name').getBoundingClientRect().width,nav:[nav.left,nav.right],label:[box(label).left,box(label).right,box(label).height],
     time:time?[box(time).left,box(time).right]:null,done:[box(done).left,box(done).right,box(done).top,box(done).bottom],rowBox:[r.top,r.bottom],
     titleRight:box(title).right,clipped:title.scrollWidth>title.clientWidth,labelWrapped:label.scrollWidth>label.clientWidth,doneText:done.textContent,overflow:row.scrollWidth>row.clientWidth};
  }));
  assert.equal(rows.length,4,width+': four rows');
  for(const row of rows){
   const where=width+'px '+row.title;
   assert(row.row[0]>=row.nav[0]-0.5&&row.row[1]<=row.nav[1]+0.5,where+': row inside the list');
   assert(!row.overflow,where+': nothing spills out of the row');
   assert(row.done[1]<=row.row[1]+0.5,where+': 完成 inside the row');
   assert(row.done[2]>=row.rowBox[0]-0.5&&row.done[3]<=row.rowBox[1]+0.5,where+': 完成 within the row height');
   assert(!row.labelWrapped&&row.label[2]<24,where+': label on one line');
   assert(row.labelOnProjectLine,where+': label on the project line');
   assert(row.projectName>20,where+': project name still readable');
   if(row.time){assert(row.titleRight<=row.time[0]+0.5,where+': title stops before the time');assert(row.time[1]<=row.done[0]+0.5,where+': time before 完成')}
   assert(row.label[1]<=row.done[0]+0.5,where+': label before 完成');
   assert.equal(row.doneText,'完成');
  }
  assert(rows.some(row=>row.clipped),width+': the long title is cut');
  const long=rows.find(row=>row.clipped),room=long.titleRight-long.row[0];assert(room>(width<700?200:120),width+': the long title keeps its room ('+Math.round(room)+'px)');
  await page.screenshot({path:shots+'/followup-'+width+'.png'});
 }

 assert.deepEqual(errors,[]);
 console.log('PASS: 待继续 below running and unread, labels, stays after reading, 完成 with optimistic removal and rollback, running excluded, 390px and 1280px rows');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
