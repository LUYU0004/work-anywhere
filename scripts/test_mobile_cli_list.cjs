const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// The CLI workspace keeps the 正在运行 / 已结束 · 未读 sections and project groups, but a group is a folder:
// every tool's sessions in that folder are listed together, and folding counts folders.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:900}});page.setDefaultTimeout(5000);
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude')});
 const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
 const thread=(n,title,provider,updated,extra={})=>({id:id(n),title,provider,model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:updated,...extra});
 const project=(projectId,name,provider,root,threads)=>({id:projectId,name,provider,root,threads});
 // Seven folders from ten projects: mat_llm (Claude + Codex), work-anywhere, two different MiniTrading folders
 // (one shared by Codex and Claude), notes (Claude + Gemini, ten sessions), blog and old.
 const listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}],projects:[
  project('claude-mat','mat_llm','claude','/home/u/mat_llm',[thread(1,'Claude idle','claude',300),thread(2,'Claude running','claude',500,{status:{type:'active'},runtime_phase:'running',queued_count:1})]),
  project('codex-mat','mat_llm','codex','/home/u/mat_llm',[thread(3,'Codex mat','codex',350)]),
  project('gemini-wa','work-anywhere','gemini','/home/u/work-anywhere',[thread(4,'Gemini done','gemini',400,{desktop_unread:true}),thread(5,'Gemini older','gemini',90)]),
  project('codex-trading','MiniTrading','codex','/home/u/trading/MiniTrading',[thread(6,'Trading codex','codex',70)]),
  project('claude-trading','MiniTrading','claude','/home/u/trading/MiniTrading',[thread(7,'Trading claude','claude',60)]),
  project('codex-others','MiniTrading','codex','/home/u/others/MiniTrading',[thread(8,'Others trading','codex',50)]),
  project('claude-notes','notes','claude','/home/u/notes',[11,12,13,14,15,16].map(n=>thread(n,'Note '+n,'claude',n+20))),
  project('gemini-notes','notes','gemini','/home/u/notes',[17,18,19,20].map(n=>thread(n,'Note '+n,'gemini',n+20))),
  project('gemini-blog','blog','gemini','/home/u/blog',[thread(21,'Blog draft','gemini',30)]),
  project('codex-old','old','codex','/home/u/old',[thread(22,'Old fix','codex',20)])]};
 let offline=false,listHits=0;
 await page.route('**/*',async route=>{
  const path=new URL(route.request().url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects'){listHits++;return offline?route.fulfill({status:503,json:{error:'此工作区尚未绑定电脑'}}):route.fulfill({json:listing})}
  if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'default',name:'默认',provider:'claude'}]}});
  if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
  return route.fulfill({json:{}});
 });
 const topNames=()=>page.locator('#projects > details.project > summary .project-name').allTextContents();
 const group=name=>page.locator('details.project').filter({has:page.locator('.project-name',{hasText:new RegExp('^'+name+'$')})});
 const titlesIn=name=>group(name).locator('.thread-title').allTextContents();
 const openGroup=name=>group(name).locator('summary').click();

 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');

 // Nothing from the old layout: no tool bar, running button, refresh button or footer.
 for(const selector of ['#providerSwitch','#runningSummary','#refresh','.side-foot'])assert.equal(await page.locator(selector).isVisible(),false,selector+' is hidden');
 assert.equal(await page.locator('#empty strong').textContent(),'继续你的工作');
 assert.equal(await page.locator('#threadProject').textContent(),'从左侧打开一条会话');
 assert.equal(await page.title(),'Work Anywhere');

 // Running and unread sessions of every tool stay on top, with their project and tool.
 assert.deepEqual(await page.locator('#runningTasks .thread-title').allTextContents(),['Claude running']);
 assert.equal(await page.locator('#runningTasks .thread-project-name').innerText(),'mat_llm');
 assert.equal(await page.locator('#runningTasks .thread-provider').getAttribute('data-provider'),'claude');
 assert.deepEqual(await page.locator('#completedTasks .thread-title').allTextContents(),['Gemini done']);
 assert.equal(await page.locator('#completedTasks .thread-provider').getAttribute('data-provider'),'gemini');

 // One group per folder whichever tool ran there, most recent first; same-named folders show their parent.
 assert.deepEqual(await topNames(),['mat_llm','work-anywhere','trading/MiniTrading','others/MiniTrading','notes']);
 assert.equal(await page.locator('#olderProjects > summary').innerText(),'更早的项目 · 2','folding counts folders, not projects: seven folders from ten projects');
 assert.deepEqual(await page.locator('#olderProjects details.project > summary .project-name').allTextContents(),['blog','old']);
 await openGroup('mat_llm');
 assert.deepEqual(await titlesIn('mat_llm'),['Codex mat','Claude idle'],'both tools, newest first; the running session is listed above only');
 assert.deepEqual(await group('mat_llm').locator('.thread-provider').evaluateAll(list=>list.map(n=>n.dataset.provider)),['codex','claude'],'every card shows its tool');
 assert.equal(await group('mat_llm').locator('.thread-project-name').count(),0,'cards inside a group do not repeat the project name');
 await openGroup('work-anywhere');
 assert.deepEqual(await titlesIn('work-anywhere'),['Gemini older'],'the unread session is listed above only');
 await openGroup('trading/MiniTrading');
 assert.deepEqual(await titlesIn('trading/MiniTrading'),['Trading codex','Trading claude']);
 await openGroup('notes');
 assert.deepEqual(await titlesIn('notes'),['Note 20','Note 19','Note 18','Note 17','Note 16','Note 15','Note 14','Note 13'],'eight at first, across tools');
 assert.equal(await group('notes').locator('.show-more').innerText(),'显示其余 2 个会话');

 // The open state belongs to the folder: it survives a list update that adds another tool's session there.
 listing.projects.push(project('gemini-mat','mat_llm','gemini','/home/u/mat_llm',[thread(23,'Gemini mat','gemini',320)]));
 await page.evaluate(()=>loadProjects(false));
 await page.waitForFunction(()=>projects.length===11);
 assert.equal(await group('mat_llm').evaluate(e=>e.open),true);
 assert.deepEqual(await titlesIn('mat_llm'),['Codex mat','Gemini mat','Claude idle']);

 // Search covers every tool and project.
 await page.fill('#sessionSearch','codex mat');
 assert.deepEqual(await page.locator('#searchResults .thread-title').allTextContents(),['Codex mat']);
 await page.fill('#sessionSearch','trading');
 assert.deepEqual(await page.locator('#searchResults .thread-title').allTextContents(),['Trading codex','Trading claude','Others trading']);
 await page.fill('#sessionSearch','');

 // A new task starts in the open session's folder.
 await group('trading/MiniTrading').locator('.thread').filter({hasText:'Trading claude'}).click();
 await page.waitForFunction(()=>selectedThread?.title==='Trading claude');
 await page.click('#newButton');
 assert.equal(await page.inputValue('#newProject'),'claude-trading','the open session\'s folder, not Claude\'s most recent project');
 await page.click('#newCancel');

 // On a phone the back button counts unread sessions other than the open one.
 await page.setViewportSize({width:390,height:844});
 assert.equal(await page.locator('#back').innerText(),'‹ 会话 · 1');
 await page.click('#back');
 await page.locator('#completedTasks .thread').click();
 await page.waitForFunction(()=>selectedThread?.title==='Gemini done');
 assert.equal(await page.locator('#back').innerText(),'‹ 会话','the open session is not counted');
 await page.click('#back');

 // Offline: the status line offers a retry that reloads the list at once.
 offline=true;await page.evaluate(()=>loadProjects(false));
 assert.equal(await page.locator('#connection').innerText(),'电脑未连接 · 重试');
 offline=false;const before=listHits;
 await page.click('#connection');
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='217 已连接',null,{timeout:1500});
 assert(listHits>before);

 assert.deepEqual(errors,[]);
 console.log('PASS: CLI list keeps the sections, merges each folder across tools, folds by folder, keeps open state per folder, searches across tools, starts new tasks in the open folder, counts unread on back, retries offline');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
