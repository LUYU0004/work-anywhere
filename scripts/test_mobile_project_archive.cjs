const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// Archived project groups wait in a collapsed "已归档 · N" group at the bottom of the sidebar; every other
// group is listed. The archive is kept by the cloud and comes back with the project list.
const now=Math.floor(Date.now()/1000);
const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
const range=(from,to)=>Array.from({length:to-from+1},(_,k)=>from+k);
// Project i has one idle task, last active i hours ago, so P1 is the most recent.
const project=(i,provider,n=i)=>({id:(provider?provider+'-':'')+'p'+i,name:'P'+i,...(provider?{provider,root:'/home/u/p'+i}:{}),
 threads:[{id:id(n),title:(provider==='codex'?'Codex ':'Task ')+i,status:{type:'idle'},updated_at:now-i*3600,...(provider?{provider}:{})}]});
// Codex Desktop keys a group by project id. A CLI workspace keys it by folder, shared by every tool that ran there:
// Claude has P1–P8, Codex has P2 and P3.
const backends={
 codex:{key:i=>'p'+i,listing:()=>({projects:range(1,8).map(i=>project(i))})},
 multi:{key:i=>'folder:/home/u/p'+i,listing:()=>({provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true}],
  projects:[...range(1,8).map(i=>project(i,'claude')),...[2,3].map(i=>project(i,'codex',20+i))]})}
};

(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true});
 try{for(const kind of Object.keys(backends))await run(browser,kind)}finally{await browser.close()}
 console.log('PASS: archived groups fold at the bottom for codex and multi, no automatic folding, cloud list and cache drive the first paint, fold state is the user\'s');
})().catch(error=>{console.error(error);process.exit(1)});

async function run(browser,kind){
 const {key,listing:fresh}=backends[kind];
 const mock={listing:fresh(),cloud:[],offline:false,listHits:0,holdList:null};
 const errors=[];
 const openPage=async options=>{
  const page=await browser.newPage(options);page.setDefaultTimeout(5000);page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};if(!localStorage.getItem('workanywhere-provider'))localStorage.setItem('workanywhere-provider','claude')});
  await page.route('**/*',async route=>{
   const path=new URL(route.request().url()).pathname;
   if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   if(path==='/api/codex/projects'){
    mock.listHits++;if(mock.holdList)await mock.holdList;
    return mock.offline?route.fulfill({status:503,json:{error:'本机 Codex 未连接',online:false,archived_projects:[...mock.cloud]}})
     :route.fulfill({json:{...mock.listing,archived_projects:[...mock.cloud]}});
   }
   if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
   return route.fulfill({json:{}});
  });
  return page;
 };
 let page=await openPage({viewport:{width:1280,height:900}});
 const names=selector=>page.locator(selector+' details.project > summary .project-name').allTextContents();
 const topNames=()=>page.locator('#projects > details.project > summary .project-name').allTextContents();
 const archivedNames=()=>names('#archivedProjects');
 const fold=()=>page.locator('#archivedProjects');
 const foldLabel=()=>page.locator('#archivedProjects > summary').innerText();
 const foldOpen=()=>fold().evaluate(e=>e.open);
 const groupIn=name=>page.locator('#archivedProjects details.project').filter({has:page.locator('.project-name',{hasText:new RegExp('^'+name+'$')})});
 // Ask the page to reload the list, wait for the request, then let the redraw settle.
 const sync=async()=>{const before=mock.listHits;await page.evaluate(()=>queueSync({projects:true}));for(let k=0;k<200&&mock.listHits<=before;k++)await page.waitForTimeout(10);await page.waitForTimeout(200)};
 const label=kind+': ';

 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 assert.deepEqual(await topNames(),['P1','P2','P3','P4','P5','P6','P7','P8'],label+'with nothing archived every group is listed');
 assert.equal(await page.locator('#olderProjects').count(),0,label+'no automatic folding');
 assert.equal(await fold().count(),0,label+'no archived group without archived projects');

 mock.cloud=[key(7),key(3)];await sync();
 assert.deepEqual(await topNames(),['P1','P2','P4','P5','P6','P8'],label+'archived groups leave the list');
 assert.equal(await foldLabel(),'已归档 · 2');
 assert.deepEqual(await archivedNames(),['P3','P7'],label+'most recent first inside the archived group');
 assert.equal(await foldOpen(),false,label+'the archived group starts collapsed');
 assert.equal(await page.locator('#projects > details.project-fold').last().getAttribute('id'),'archivedProjects','it is the last item');

 mock.listing.projects.find(p=>p.name==='P7').threads[0].updated_at=now;await sync();
 assert.deepEqual((await archivedNames()).sort(),['P3','P7'],label+'new activity does not take a project out of the archive');

 await page.locator('#archivedProjects > summary').click();
 assert.equal(await foldOpen(),true);
 await groupIn('P3').locator('summary').click();
 assert.deepEqual(await groupIn('P3').locator('.thread-title').allTextContents(),['Task 3'],label+'an archived project opens as usual');
 mock.listing.projects[0].threads[0].title='Task 1 renamed';await sync();
 await page.waitForFunction(()=>projects.some(p=>p.threads.some(t=>t.title==='Task 1 renamed')));
 assert.equal(await foldOpen(),true,label+'the archived group stays open after a list update');
 assert.equal(await groupIn('P3').evaluate(e=>e.open),true,label+'so does a project opened inside it');

 Object.assign(mock.listing.projects.find(p=>p.name==='P7').threads[0],{status:{type:'active'},runtime_phase:'running'});await sync();
 assert.deepEqual(await page.locator('#runningTasks .thread-title').allTextContents(),['Task 7'],label+'a running task of an archived project shows under 正在运行');
 assert.equal(await foldLabel(),'已归档 · 1','P7 has no task left to list, so its group drops out of the count');

 await page.fill('#sessionSearch','Task 3');
 assert.deepEqual(await page.locator('#searchResults .thread-title').allTextContents(),['Task 3'],label+'search reaches archived projects');
 assert.equal(await fold().count(),0,label+'search results replace the groups');
 await page.fill('#sessionSearch','');
 assert.equal(await foldOpen(),true,label+'clearing the search brings the archived group back as it was');

 await page.locator('#archivedProjects > summary').click();
 await page.locator('#runningTasks .thread').filter({hasText:'Task 7'}).click();
 await page.waitForFunction(()=>selectedThread?.title==='Task 7');
 assert.equal(await foldOpen(),false,label+'opening a session of an archived project does not expand the archived group');

 if(kind==='multi'){
  // The archive is per folder: P3 is archived for Codex too.
  await page.locator('#providerSwitch [data-provider="codex"]').click();
  assert.deepEqual(await topNames(),['P2'],label+'Codex lists its unarchived folder');
  assert.deepEqual(await archivedNames(),['P3'],label+'the folder archived under Claude is archived under Codex');
  await page.locator('#providerSwitch [data-provider="claude"]').click();
 }

 // The computer goes offline: the cloud still answers with the archive.
 mock.offline=true;mock.cloud=[key(3),key(5)];await page.evaluate(()=>loadProjects(false));
 await page.waitForFunction(()=>document.querySelector('#archivedProjects > summary')?.textContent==='已归档 · 2');
 assert.deepEqual(await archivedNames(),['P3','P5'],label+'an offline answer still updates the archive');
 mock.offline=false;mock.cloud=[key(3)];await page.evaluate(()=>loadProjects(false));
 await page.waitForFunction(()=>document.querySelector('#archivedProjects > summary')?.textContent==='已归档 · 1');

 // The cached list carries the archive: the first paint, before the list answers, already folds P3.
 await page.locator('#archivedProjects > summary').click();
 let release;mock.holdList=new Promise(resolve=>{release=resolve});
 await page.reload();await page.waitForSelector('#archivedProjects');
 assert.deepEqual(await archivedNames(),['P3'],label+'the first paint has the cached archive');
 assert.equal(await foldOpen(),false,label+'a reload starts with the archived group collapsed');
 mock.holdList=null;release();
 await page.close();

 // Phones: the archived group is a full touch target.
 page=await openPage({viewport:{width:390,height:844},isMobile:true});
 await page.goto('http://workanywhere.test/');await page.waitForSelector('#archivedProjects > summary');
 assert((await page.locator('#archivedProjects > summary').boundingBox()).height>=44,label+'the archived group is at least 44px tall on phones');
 await page.close();

 assert.deepEqual(errors,[]);
}
