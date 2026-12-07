const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// A CLI workspace with many sessions is too big for the list cache, so the page remembers the workspace type on
// its own: the next load starts in CLI mode before the bridge answers instead of showing the desktop page first.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:900}});page.setDefaultTimeout(5000);
 const errors=[],dialogs=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on('dialog',d=>{dialogs.push(d.message());void d.dismiss()});
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
 // 600 sessions with long titles: far past the 128 KB list cache.
 const threads=Array.from({length:600},(_,i)=>({id:'00000000-0000-4000-8000-'+String(i).padStart(12,'0'),title:'Session '+i+' '+'x'.repeat(200),provider:'claude',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:1000-i}));
 let listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}],projects:[
  {id:'claude-big',name:'big',provider:'claude',root:'/home/u/big',threads},
  {id:'gemini-notes',name:'notes',provider:'gemini',root:'/home/u/notes',threads:[{id:'77777777-7777-7777-7777-777777777777',title:'Gemini notes',provider:'gemini',status:{type:'idle'},updated_at:50}]}]};
 let held=null;// while set, the list request waits for it
 await page.route('**/*',async route=>{
  const path=new URL(route.request().url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects'){if(held)await held;return route.fulfill({json:listing})}
  return route.fulfill({json:{}});
 });
 const stored=key=>page.evaluate(key=>localStorage.getItem(key),key);
 const holdList=()=>{let release;held=new Promise(resolve=>release=resolve);return()=>{held=null;release()}};
 const cli=()=>page.evaluate(()=>document.documentElement.classList.contains('cli-mode'));

 await page.goto('http://workanywhere.test/');
 await page.waitForFunction(()=>projects.length===2);
 assert.equal(await stored('workanywhere-swr-projects'),null,'the list is too big to cache');
 assert.equal(await stored('workanywhere-workspace-provider'),'multi','but the workspace type is remembered');

 // Next load, with no list cache: CLI mode from the start, and the remembered tool stays the new-task default.
 await page.evaluate(()=>{localStorage.setItem('workanywhere-workspace-provider','multi');localStorage.setItem('workanywhere-provider','gemini');localStorage.removeItem('workanywhere-swr-projects')});
 let release=holdList();
 await page.reload();
 assert.equal(await page.evaluate(()=>projects.length),0,'the bridge has not answered yet');
 assert.equal(await cli(),true);
 assert.equal(await page.locator('#refresh').isVisible(),false);
 assert.equal(await page.title(),'Work Anywhere','CLI title before the bridge answers');
 assert.equal(await page.locator('#newButton').getAttribute('aria-label'),'新建会话');
 release();
 await page.waitForFunction(()=>projects.length===2);
 await page.click('#newButton');
 assert.equal(await page.locator('#newTool [aria-pressed="true"]').getAttribute('data-provider'),'gemini','the remembered tool is the dialog default');
 assert.equal(await stored('workanywhere-provider'),'gemini');
 await page.click('#newCancel');

 // A workspace that turns out to be the desktop one switches back, and is remembered as such.
 listing={provider:'codex',device:'Windows',projects:[{id:'p1',name:'P1',threads:[{id:'11111111-1111-1111-1111-111111111111',title:'Task 1',status:{type:'idle'},updated_at:10}]}]};
 await page.evaluate(()=>localStorage.removeItem('workanywhere-swr-projects'));
 await page.reload();
 await page.waitForFunction(()=>projects.length===1);
 assert.equal(await cli(),false);
 assert.equal(await stored('workanywhere-workspace-provider'),'codex');
 await page.evaluate(()=>localStorage.removeItem('workanywhere-swr-projects'));
 release=holdList();
 await page.reload();
 assert.equal(await cli(),false,'the desktop workspace starts as before');
 assert.equal(await page.locator('#refresh').isVisible(),true);
 assert.equal(await page.title(),'Work Anywhere · Codex');
 assert.equal(await page.locator('#newButton').getAttribute('aria-label'),'新建会话');
 release();
 await page.waitForFunction(()=>projects.length===1);

 assert.deepEqual(dialogs,[],'no browser dialogs');
 assert.deepEqual(errors,[]);
 console.log('PASS: the workspace type is remembered apart from the list cache, so a large CLI workspace starts in CLI mode and keeps its new-task tool');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
