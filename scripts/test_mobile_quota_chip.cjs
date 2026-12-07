const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// The composer shows the 5-hour and weekly quota next to the model button ("5h 15% · 周 50%"), so they are seen without
// opening the menu. A window the tool doesn't report is left out (Codex: "周 10%"); 80% or more turns that part orange;
// tapping it opens the model menu with the details. When the row runs short of room the labels go ("15% · 50%"), and
// when even that doesn't fit the chip hides, so the model name is never cut.
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
 const at=iso=>Date.parse(iso)/1000;
 const win=(windowDurationMins,usedPercent,resetsAt)=>({windowDurationMins,...(usedPercent===undefined?{}:{usedPercent}),...(resetsAt?{resetsAt:at(resetsAt)}:{})});
 const both=(session,weekly)=>({rateLimitsByLimitId:{0:{limitName:'Claude',primary:session,secondary:weekly}}});
 const today='2026-12-05T09:05:00+08:00',later='2026-12-09T12:00:00+08:00';
 let usage=both(win(300,15,today),win(10080,50,later));const errors=[];
 const context=await browser.newContext({viewport:{width:390,height:844},timezoneId:'Asia/Singapore'});
 const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 await page.clock.setFixedTime(new Date('2026-12-05T08:00:00+08:00'));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
 const serve=async route=>{
  const path=new URL(route.request().url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path.endsWith('/models'))return route.fulfill({json:{models:[{id:'claude-opus-5-5',name:'Opus 5.5'}]}});
  if(path==='/api/codex/usage')return route.fulfill({json:{usageByProvider:{claude:usage}}});
  if(path==='/api/codex/projects')return route.fulfill({json:{provider:'multi',multi_provider:true,providers:[{id:'claude',ready:true}],projects:[{id:'p',name:'Project',provider:'claude',threads:[{id:'11111111-1111-1111-1111-111111111111',title:'First',model:'claude-opus-5-5',provider:'claude',status:{type:'idle'}}]}]}});
  if(path.includes('/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
  return route.fulfill({json:{}});
 };
 await page.route('**/*',serve);
 await page.goto('http://workanywhere.test/');
 await page.locator('.project summary').click();await page.getByRole('button',{name:'First',exact:true}).click();
 const frames=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
 const setUsage=async payload=>{usage=payload;await page.waitForFunction(()=>!usageBusy);await page.evaluate(()=>loadUsage(true));await frames()};
 const chip=()=>page.evaluate(()=>{
  const chip=document.querySelector('#quotaChip'),label=document.querySelector('#modelButtonLabel');
  const shown=!!chip&&getComputedStyle(chip).display!=='none'&&chip.getBoundingClientRect().width>0;
  return {shown,text:shown?chip.innerText.replace(/\s+/g,' ').trim():'',
   warn:shown?[...chip.querySelectorAll('.quota-part')].map(part=>part.classList.contains('warning')):[],
   labelCut:label.scrollWidth>label.clientWidth,dot:getComputedStyle(document.querySelector('#modelButton'),'::after').content!=='none'};
 });
 await page.waitForFunction(()=>document.querySelector('#quotaChip')?.textContent.includes('%'));await frames();

 assert.deepEqual(await chip(),{shown:true,text:'5h 15% · 周 50%',warn:[false,false],labelCut:false,dot:false},'both windows, labelled, next to the model');
 assert.equal(await page.locator('#quotaChip').getAttribute('aria-label'),'5 小时额度已用 15%，09:05 重置；周额度已用 50%，12月9日 12:00 重置','the full reading for screen readers and hover');
 const box=await page.evaluate(()=>{const r=e=>document.querySelector(e).getBoundingClientRect();return {model:r('.model-picker'),chip:r('#quotaChip')}});
 assert.ok(box.chip.left>=box.model.right&&Math.abs((box.chip.top+box.chip.bottom)/2-(box.model.top+box.model.bottom)/2)<2,'right of the model button, on its line');

 await setUsage(both(win(300,15,today),win(10080,85,later)));
 assert.deepEqual((await chip()).warn,[false,true],'85% weekly: only that part turns orange');
 assert.equal(await page.locator('#quotaChip .quota-part.warning').evaluate(e=>{const probe=document.body.appendChild(document.createElement('i'));probe.style.color='var(--warn)';const warn=getComputedStyle(probe).color;probe.remove();return getComputedStyle(e).color===warn}),true);
 assert.equal((await chip()).dot,false,'no separate dot on the model button any more');

 await setUsage(both(undefined,win(10080,10,later)));
 assert.equal((await chip()).text,'周 10%','a tool without a 5-hour limit shows its weekly one only');
 await setUsage(both(win(300,undefined),win(10080,undefined)));
 assert.equal((await chip()).shown,false,'no numbers, no chip');
 await setUsage(both(win(300,15,today),win(10080,50,later)));

 await page.click('#quotaChip');
 assert.equal(await page.locator('#modelMenu').isVisible(),true,'tapping it opens the menu');
 assert.equal(await page.locator('#modelButton').getAttribute('aria-expanded'),'true');
 assert.match(await page.locator('#usage').innerText(),/5 小时额度\s+已用 15%\s+09:05 重置/,'the details are in the menu');
 await page.keyboard.press('Escape');await page.locator('#modelMenu').waitFor({state:'hidden'});

 // Narrow rows: labels go first, then the chip; the model name stays whole. While a turn runs and text is typed, the stop
 // button shows and 发送 reads 排队发送 (as on a real running session).
 const running=on=>page.evaluate(on=>{document.querySelector('#stop').classList.toggle('hidden',!on);document.querySelector('#send').textContent=on?'排队发送':'发送'},on);
 const at_=async(width,on)=>{await page.setViewportSize({width,height:800});await running(on);await frames();await frames();return chip()};
 const full={shown:true,text:'5h 15% · 周 50%',warn:[false,false],labelCut:false,dot:false},compact={...full,text:'15% · 50%'},none={shown:false,text:'',warn:[],labelCut:false,dot:false};
 assert.deepEqual(await at_(390,false),full,'390: whole');
 assert.deepEqual(await at_(390,true),compact,'390 queueing while running: numbers only');
 assert.deepEqual(await at_(375,false),full,'375: whole');
 assert.deepEqual(await at_(375,true),none,'375 queueing while running: hidden, model name whole');
 assert.deepEqual(await at_(375,false),full,'room again: the chip and its labels come back');
 assert.deepEqual(await at_(320,false),compact,'320: numbers only');
 assert.deepEqual(await at_(320,true),none,'320 queueing while running: hidden');
 assert.deepEqual(await at_(1280,true),full,'desktop');

 // A longer model name in a tight row: the chip gives way, the name stays whole.
 await at_(320,false);await page.evaluate(()=>{document.querySelector('#modelButtonLabel').textContent='Opus 5.5 · 1M context'});await frames();await frames();
 assert.deepEqual(await chip(),none,'a longer model name takes the room back');
 await page.evaluate(()=>{document.querySelector('#modelButtonLabel').textContent='Opus 5.5'});await frames();await frames();
 assert.deepEqual(await chip(),compact,'and returns it');

 // Opened straight at 320: the composer appears after the quota is read, and the chip still fits itself.
 const small=await browser.newContext({viewport:{width:320,height:640},timezoneId:'Asia/Singapore'}),narrow=await small.newPage();narrow.on('pageerror',e=>errors.push(e.message));
 await narrow.clock.setFixedTime(new Date('2026-12-05T08:00:00+08:00'));await narrow.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
 await narrow.route('**/*',serve);await narrow.goto('http://workanywhere.test/');
 await narrow.locator('.project summary').click();await narrow.getByRole('button',{name:'First',exact:true}).click();
 await narrow.waitForFunction(()=>document.querySelector('#quotaChip')?.textContent.includes('%'));
 await narrow.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
 assert.deepEqual(await narrow.evaluate(()=>{const chip=document.querySelector('#quotaChip'),label=document.querySelector('#modelButtonLabel');return [chip.dataset.fit,chip.innerText.replace(/\s+/g,' ').trim(),label.scrollWidth>label.clientWidth]}),['compact','15% · 50%',false],'opened at 320: numbers only, model name whole');
 await small.close();

 assert.deepEqual(errors,[]);
 console.log('PASS: quota chip next to the model: both windows, weekly only, warning part, opens the menu, shrinks then hides on narrow rows');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
