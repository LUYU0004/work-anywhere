const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
 const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true});let posts=[],firstModel='model-a';const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
 await page.route('**/*',async route=>{
 const path=new URL(route.request().url()).pathname;
 if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
 if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
 if(path.endsWith('/models'))return route.fulfill({json:{models:[{id:'model-a',name:'Model A'},{id:'model-b',name:'Model B'}]}});
 if(route.request().method()==='POST'){posts.push(route.request().postDataJSON());return route.fulfill({json:{job_id:'11111111111111111111111111111111',status:'waiting'}})}
 if(path==='/api/codex/projects')return route.fulfill({json:{projects:[{id:'p',name:'Project',threads:[{id:'11111111-1111-1111-1111-111111111111',title:'First',model:firstModel,status:{type:'idle'}},{id:'22222222-2222-2222-2222-222222222222',title:'Second',model:'model-b',status:{type:'idle'}}]}]}});
 if(path.includes('/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
 return route.fulfill({json:{status:'waiting'}});
 });
 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');assert.equal(await page.locator('#providerSwitch svg').count(),3);assert(await page.locator('[data-provider="codex"]').isEnabled());
 await page.evaluate(()=>{
  projects=[{id:'claude-project',name:'mat_llm',provider:'claude',threads:[{id:'11111111-1111-1111-1111-111111111111',title:'Claude history',provider:'claude',model:'default',status:{type:'idle'}}]}, {id:'codex-project',name:'robot_rl',provider:'codex',threads:[{id:'22222222-2222-2222-2222-222222222222',title:'Codex history',provider:'codex',model:'gpt-test',status:{type:'idle'}}]}];
  modelList=[{id:'default',name:'Claude default',provider:'claude'},{id:'sonnet',name:'Sonnet',provider:'claude'},{id:'default',name:'Codex default',provider:'codex'},{id:'gpt-test',name:'GPT test',provider:'codex'}];
  configureWorkspace({provider:'multi',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini · 待登录',ready:false}]});renderSidebar();refreshNewProjects();
 });
 await page.locator('[data-provider="claude"]').click();assert.equal(await page.locator('.project summary').count(),1);assert.match(await page.locator('.project summary').innerText(),/mat_llm/);
 assert(await page.locator('[data-provider="gemini"]').isDisabled());
 await page.locator('[data-provider="codex"]').click();assert.match(await page.locator('.project summary').innerText(),/robot_rl/);
 await page.locator('.project summary').click();await page.getByRole('button',{name:'Codex history',exact:true}).click();
 assert.equal(await page.locator('#threadTitle').innerText(),'Codex history');
 assert.equal(await page.locator('#modelSelect option[value="sonnet"]').count(),0);
 await page.click('#back');await page.locator('[data-provider="claude"]').click();assert.equal(await page.locator('#newButton').innerText(),'＋ 新建会话');await page.click('#newButton');
 assert.equal(await page.locator('#newDialog h2').innerText(),'新建任务');
 assert.equal(await page.locator('#newTool [aria-pressed="true"]').getAttribute('data-provider'),'claude');
 assert.equal(await page.locator('#newProject').inputValue(),'claude-project');
 await page.click('#newCancel');await page.setViewportSize({width:320,height:700});assert(await page.evaluate(()=>document.documentElement.scrollWidth===320));
 assert.deepEqual(errors,[]);console.log('PASS: provider switching, native history navigation, model filtering, scoped new tasks, Gemini pending, 320px');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
