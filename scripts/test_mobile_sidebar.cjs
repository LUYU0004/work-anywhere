const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// A task listed under "正在运行" or "已结束 · 未读" is not listed again inside its project group.
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
 const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
 await page.route('**/*',async route=>{
 const path=new URL(route.request().url()).pathname;
 if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
 if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
 if(path==='/api/codex/projects')return route.fulfill({json:{projects:[
  {id:'p',name:'Project',threads:[
   {id:'11111111-1111-1111-1111-111111111111',title:'Running task',status:{type:'active'},runtime_phase:'running'},
   {id:'22222222-2222-2222-2222-222222222222',title:'Unread task',status:{type:'idle'}},
   {id:'33333333-3333-3333-3333-333333333333',title:'Idle task',status:{type:'idle'}}]},
  {id:'solo',name:'Solo project',threads:[
   {id:'44444444-4444-4444-4444-444444444444',title:'Only task',status:{type:'active'},runtime_phase:'running'}]},
  {id:'empty',name:'Empty project',threads:[]}]}});
 if(path.includes('/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
 return route.fulfill({json:{status:'waiting'}});
 });
 const titles=selector=>page.locator(selector+' .thread-title').allTextContents();
 const groups=()=>page.locator('.project summary').allInnerTexts();

 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 await page.evaluate(()=>{completionUnread['22222222-2222-2222-2222-222222222222']='1';renderSidebar()});
 for(const summary of await page.locator('.project summary').all())await summary.click();
 assert.deepEqual((await titles('#runningTasks')).sort(),['Only task','Running task']);
 assert.deepEqual(await titles('#completedTasks'),['Unread task']);
 assert.deepEqual(await titles('.project'),['Idle task'],'project groups should hold only tasks not listed above');
 assert.deepEqual(await groups(),['Project\n1','Empty project\n0'],'a project whose every task is listed above should not show an empty group');
 assert.equal(await page.locator('#projects .thread-title').filter({hasText:/^Running task$/}).count(),1,'a running task is listed once');

 await page.evaluate(()=>{projects[0].threads[0].status={type:'idle'};projects[0].threads[0].runtime_phase='idle';renderSidebar()});
 assert.deepEqual((await titles('.project')).sort(),['Idle task','Running task'],'a finished task returns to its project group');
 assert.deepEqual(await groups(),['Project\n2','Empty project\n0']);
 assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
