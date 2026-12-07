const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// A signed-out Gemini is shown as 待登录 (not 未接入) and cannot be picked; the page uses another tool meanwhile and
// goes back to the saved choice on the next list load once Gemini is ready again, unless the user picked another tool.
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
 const errors=[];let gemini;
 const signedOut={id:'gemini',name:'Gemini · 待登录',ready:false,status:'signed_out'},ready={id:'gemini',name:'Gemini',ready:true};
 const thread=(id,provider,title)=>({id,title,model:'default',provider,status:{type:'idle'},updated_at:1});
 const open=async()=>{
  const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true});page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};if(!sessionStorage.getItem('seeded')){sessionStorage.setItem('seeded','1');localStorage.setItem('workanywhere-provider','gemini')}});
  await page.route('**/*',async route=>{
   const path=new URL(route.request().url()).pathname;
   if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   if(path==='/api/codex/projects')return route.fulfill({json:{provider:'multi',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},gemini],projects:[
    {id:'c',name:'codex_proj',provider:'codex',root:'/c',threads:[thread('22222222-2222-2222-2222-222222222222','codex','Codex chat')]},
    {id:'g',name:'gemini_proj',provider:'gemini',root:'/g',threads:[thread('33333333-3333-3333-3333-333333333333','gemini','Gemini chat')]},
    {id:'a',name:'claude_proj',provider:'claude',root:'/a',threads:[thread('11111111-1111-1111-1111-111111111111','claude','Claude chat')]}]}});
   if(path.includes('/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
   return route.fulfill({json:{}});
  });
  await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');return page;
 };
 const state=page=>page.evaluate(()=>{const button=document.querySelector('#providerSwitch [data-provider="gemini"]');
  return {active:activeProvider,pressed:document.querySelector('#providerSwitch [aria-pressed="true"]')?.dataset.provider,disabled:button.disabled,title:button.title,
   listed:[...document.querySelectorAll('.project summary .project-name')].map(e=>e.textContent),saved:localStorage.getItem('workanywhere-provider')}});
 const reload=async(page,background)=>{await page.evaluate(b=>loadProjects(b),background);await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))};

 gemini=signedOut;let page=await open();
 assert.deepEqual(await state(page),{active:'codex',pressed:'codex',disabled:true,title:'Gemini · 待登录',listed:['codex_proj'],saved:'gemini'},'signed out: 待登录, another tool for now, the saved choice is kept');
 await page.evaluate(()=>renderToolBadges());
 assert.equal((await state(page)).title,'Gemini · 待登录','the badge pass keeps the reason');
 gemini=ready;await reload(page,true);
 assert.deepEqual(await state(page),{active:'gemini',pressed:'gemini',disabled:false,title:'Gemini',listed:['gemini_proj'],saved:'gemini'},'ready again: back to Gemini on a background list load, without a reload');

 gemini=signedOut;await reload(page,true);
 assert.equal((await state(page)).active,'codex');
 await page.locator('#providerSwitch [data-provider="claude"]').click();
 gemini=ready;await reload(page,true);
 assert.deepEqual(await state(page),{active:'claude',pressed:'claude',disabled:false,title:'Gemini',listed:['claude_proj'],saved:'claude'},'a tool the user picked meanwhile stays');

 await page.evaluate(()=>localStorage.setItem('workanywhere-provider','codex'));await reload(page,true);
 assert.equal((await state(page)).active,'claude','a choice made in another tab does not pull this one over');

 await page.locator('#providerSwitch [data-provider="gemini"]').click();gemini=signedOut;await reload(page,true);
 assert.equal((await state(page)).active,'codex');
 await page.locator('#providerSwitch [data-provider="codex"]').click();
 gemini=ready;await reload(page,true);
 assert.deepEqual([(await state(page)).active,(await state(page)).saved],['codex','codex'],'pressing the tool the page fell back to makes it the choice');

 await page.locator('#providerSwitch [data-provider="gemini"]').click();gemini=signedOut;await reload(page,true);
 await page.locator('.project summary').first().click().catch(()=>{});await page.getByText('Codex chat').first().click();
 await page.waitForFunction(()=>selectedThread?.provider==='codex');
 gemini=ready;await reload(page,true);
 assert.deepEqual(await page.evaluate(()=>[activeProvider,selectedThread?.title]),['codex','Codex chat'],'an open session keeps its tool and sidebar');
 await page.evaluate(()=>{selectedThread=null});await reload(page,true);
 assert.equal((await state(page)).active,'gemini','back to the saved tool once no session is open');

 gemini={id:'gemini',name:'Gemini',ready:false};await reload(page,false);
 assert.equal((await state(page)).title,'Gemini · 未接入','a tool that is not set up is still 未接入');
 assert.deepEqual(errors,[]);console.log('PASS: signed-out Gemini shows 待登录, the page falls back and returns to the saved tool once Gemini is ready');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
