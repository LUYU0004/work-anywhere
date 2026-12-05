const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// Only the five most recently active project groups are listed; the rest wait in a collapsed
// "更早的项目 · N" group that keeps its open state across list updates and resets on reload.
const now=Math.floor(Date.now()/1000);
const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
// Project i has one idle task, last active i hours ago, so P1 is the most recent.
const project=(i,provider)=>({id:'p'+i,name:'P'+i,...(provider?{provider}:{}),threads:[{id:id(i),title:'Task '+i,status:{type:'idle'},updated_at:now-i*3600,...(provider?{provider}:{})}]});
const range=(from,to)=>Array.from({length:to-from+1},(_,k)=>from+k);
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
 try{
 let listing={projects:range(1,8).map(i=>project(i))};const errors=[];
 const openPage=async options=>{
  const page=await browser.newPage(options);page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
  await page.route('**/*',async route=>{
   const path=new URL(route.request().url()).pathname;
   if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   if(path==='/api/codex/projects')return route.fulfill({json:listing});
   if(path.includes('/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
   return route.fulfill({json:{status:'waiting'}});
  });
  return page;
 };
 let page=await openPage({viewport:{width:1280,height:900}});
 const topNames=()=>page.locator('#projects > details.project > summary .project-name').allTextContents();
 const olderNames=()=>page.locator('#olderProjects details.project > summary .project-name').allTextContents();
 const older=()=>page.locator('#olderProjects');
 const olderLabel=()=>page.locator('#olderProjects > summary').innerText();
 const olderOpen=()=>older().evaluate(e=>e.open);
 const groupIn=name=>page.locator('#olderProjects details.project').filter({has:page.locator('.project-name',{hasText:new RegExp('^'+name+'$')})});
 // Ask the page to reload the list, wait until it has the new data, then let the redraw settle.
 const sync=async(ready,arg)=>{await page.evaluate(()=>queueSync({projects:true}));await page.waitForFunction(ready,arg);await page.waitForTimeout(150)};

 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 assert.equal(await older().count(),1,'more than six project groups fold the older ones');
 assert.deepEqual(await topNames(),['P1','P2','P3','P4','P5'],'the five most recently active projects stay listed');
 assert.equal(await olderLabel(),'更早的项目 · 3');
 assert.deepEqual(await olderNames(),['P6','P7','P8']);
 assert.equal(await olderOpen(),false,'the older group starts collapsed');

 listing={projects:range(1,6).map(i=>project(i))};
 await sync(()=>projects.length===6);
 assert.equal(await older().count(),0,'six groups are all listed: folding one would save no row');
 assert.deepEqual(await topNames(),['P1','P2','P3','P4','P5','P6']);

 listing={projects:range(1,8).map(i=>project(i))};
 await sync(()=>projects.length===8);
 listing.projects[7].threads[0].updated_at=now;// only P8's activity time changes
 await sync(t=>projects.find(p=>p.id==='p8')?.threads[0].updated_at===t,now);
 assert.deepEqual(await topNames(),['P8','P1','P2','P3','P4'],'a folded project with new activity returns to the top five');
 assert.deepEqual(await olderNames(),['P5','P6','P7']);

 // Two sessions in different listed projects take turns being newest, as terminals do while they write.
 // Only the folded set matters for a redraw, so the listed groups must stay the same nodes.
 await page.evaluate(()=>{for(const g of document.querySelectorAll('#projects > details.project'))g.dataset.tag='kept'});
 for(let k=1;k<=4;k++){
  const stamp=now+k*10;
  listing.projects[0].threads[0].updated_at=stamp+(k%2);
  listing.projects[1].threads[0].updated_at=stamp+1-(k%2);
  await sync(t=>projects.find(p=>p.id==='p1')?.threads[0].updated_at===t,stamp+(k%2));
 }
 assert.equal(await page.locator('#projects > details.project[data-tag="kept"]').count(),5,'reordering among the listed groups does not redraw the sidebar');
 assert.deepEqual((await olderNames()),['P5','P6','P7']);

 await page.locator('#olderProjects > summary').click();
 assert.equal(await olderOpen(),true);
 await groupIn('P6').locator('summary').click();
 assert.deepEqual(await groupIn('P6').locator('.thread-title').allTextContents(),['Task 6'],'a project inside the older group opens as usual');
 listing.projects[0].threads[0].title='Task 1 renamed';
 await sync(()=>projects.some(p=>p.threads.some(t=>t.title==='Task 1 renamed')));
 assert.equal(await olderOpen(),true,'the older group stays open after a list update');
 assert.equal(await groupIn('P6').evaluate(e=>e.open),true,'a project opened inside it stays open too');

 Object.assign(listing.projects[6].threads[0],{status:{type:'active'},runtime_phase:'running'});// P7 starts running
 await sync(()=>projects.some(p=>p.threads.some(t=>t.title==='Task 7'&&t.status?.type==='active')));
 assert.deepEqual(await page.locator('#runningTasks .thread-title').allTextContents(),['Task 7'],'a running task of a folded project shows under 正在运行');
 assert.equal(await olderLabel(),'更早的项目 · 2','P7 has no task left to list, so its group drops out');

 await page.fill('#sessionSearch','Task 6');
 assert.deepEqual(await page.locator('#searchResults .thread-title').allTextContents(),['Task 6'],'search reaches folded projects');
 assert.equal(await older().count(),0,'search results replace the groups');
 await page.fill('#sessionSearch','');
 assert.equal(await olderOpen(),true,'clearing the search brings the older group back as it was');

 await page.locator('#olderProjects > summary').click();
 assert.equal(await olderOpen(),false);
 // P5 is folded and the test has not opened its group; opening one of its sessions must not expand anything.
 assert.equal(await groupIn('P5').evaluate(e=>e.open),false);
 await page.fill('#sessionSearch','Task 5');
 await page.locator('#searchResults .thread').filter({hasText:'Task 5'}).click();
 await page.waitForFunction(()=>selectedThread?.title==='Task 5');
 await page.fill('#sessionSearch','');
 assert.equal(await olderOpen(),false,'opening a session of a folded project does not expand the older group');
 assert.equal(await groupIn('P5').evaluate(e=>e.open),false,'nor the project group of that session');

 await page.locator('#olderProjects > summary').click();
 assert.equal(await olderOpen(),true);
 await page.reload();await page.waitForSelector('#olderProjects');
 assert.equal(await olderOpen(),false,'a reload starts with the older group collapsed');
 await page.close();

 // Phones: the older group is a full touch target.
 page=await openPage({viewport:{width:390,height:844},isMobile:true});
 await page.goto('http://workanywhere.test/');await page.waitForSelector('#olderProjects > summary');
 assert((await page.locator('#olderProjects > summary').boundingBox()).height>=44,'the older group is at least 44px tall on phones');
 await page.close();

 // CLI workspace: the tool bar picks whose projects are listed, and folding counts only that tool's folders.
 listing={provider:'multi',providers:[{id:'codex',name:'Codex',ready:true},{id:'claude',name:'Claude Code',ready:true}],
  projects:[...range(1,3).map(i=>project(i,'codex')),...range(4,10).map(i=>project(i,'claude'))]};
 page=await openPage({viewport:{width:1280,height:900}});
 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 await page.locator('#providerSwitch [data-provider="claude"]').click();
 assert.deepEqual(await topNames(),['P4','P5','P6','P7','P8'],'seven Claude projects: five listed');
 assert.equal(await olderLabel(),'更早的项目 · 2');

 // Listed Claude folders take turns being newest: no redraw here either.
 await page.evaluate(()=>{for(const g of document.querySelectorAll('#projects > details.project'))g.dataset.tag='kept'});
 for(let k=1;k<=4;k++){
  const stamp=now+k*10;
  listing.projects[3].threads[0].updated_at=stamp+(k%2);
  listing.projects[4].threads[0].updated_at=stamp+1-(k%2);
  await sync(t=>projects.find(p=>p.id==='p4')?.threads[0].updated_at===t,stamp+(k%2));
 }
 assert.equal(await page.locator('#projects > details.project[data-tag="kept"]').count(),5,'reordering among listed Claude folders does not redraw the sidebar');

 // P9 turns newer than P7: it joins the Claude top five, though counted across both tools it would stay folded.
 listing.projects[8].threads[0].updated_at=now-23400;
 await sync(t=>projects.find(p=>p.id==='p9')?.threads[0].updated_at===t,now-23400);
 assert.deepEqual(await topNames(),['P5','P4','P6','P9','P7'],'the sidebar redraws when the picked tool\'s folded set changes');
 assert.deepEqual(await olderNames(),['P8','P10']);

 await page.locator('#providerSwitch [data-provider="codex"]').click();
 assert.equal(await older().count(),0,'three Codex projects need no folding, even with ten projects in all');
 assert.deepEqual(await topNames(),['P1','P2','P3']);

 assert.deepEqual(errors,[]);
 console.log('PASS: folds projects past the five most recent, six stay listed, revived projects return, open state survives updates and search, running tasks stay visible, reload collapses, 44px on phones, counted per tool');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
