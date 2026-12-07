const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// Next to the model button the composer shows what is left of the weekly quota (a small ring and "50%"), the admin's
// indicator. It reads the tool's own weekly window: an extra group (agy's Claude/GPT models) never stands in for it, and
// a window past its reset shows as refilled until the next read. 20% or less left turns it orange. The model button's
// dot warns when any window in the menu runs low, the 5-hour one included; the menu has every window's details.
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
 const at=iso=>Date.parse(iso)/1000;
 const win=(windowDurationMins,usedPercent,resetsAt)=>({windowDurationMins,...(usedPercent===undefined?{}:{usedPercent}),...(resetsAt?{resetsAt:at(resetsAt)}:{})});
 const both=(session,weekly)=>({rateLimitsByLimitId:{0:{limitName:'Claude',primary:session,secondary:weekly}}});
 const today='2026-12-05T09:05:00+08:00',later='2026-12-09T12:00:00+08:00',past='2026-12-05T07:00:00+08:00';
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
 const indicator=()=>page.evaluate(()=>{
  const box=document.querySelector('#usage'),week=box.querySelector('.usage-week'),shown=getComputedStyle(box).display!=='none'&&box.getBoundingClientRect().width>0;
  return {shown,left:shown?week.querySelector('.weekly-number').textContent:'',ring:shown?week.querySelector('.weekly-ring').getAttribute('aria-valuenow'):null,
   warn:shown&&week.classList.contains('warning'),dot:document.querySelector('#modelButton').classList.contains('quota-warning')};
 });
 const menuRows=()=>page.evaluate(()=>[...document.querySelectorAll('#usageDetail .usage-row')].map(row=>row.textContent.replace(/\s+/g,' ').trim()));
 await page.waitForFunction(()=>document.querySelector('#usage .weekly-number'));await frames();

 assert.deepEqual(await indicator(),{shown:true,left:'50%',ring:'50',warn:false,dot:false},'the weekly window, as what is left');
 assert.equal(await page.locator('#usage .weekly-ring').getAttribute('aria-label'),'本周剩余额度');
 const box=await page.evaluate(()=>{const r=e=>document.querySelector(e).getBoundingClientRect();return {model:r('.model-picker'),usage:r('#usage')}});
 assert.ok(box.usage.left>=box.model.right&&Math.abs((box.usage.top+box.usage.bottom)/2-(box.model.top+box.model.bottom)/2)<2,'right of the model button, on its line');

 await setUsage(both(win(300,15,today),win(10080,85,later)));
 assert.deepEqual(await indicator(),{shown:true,left:'15%',ring:'15',warn:true,dot:true},'15% left: orange, and the model button warns');
 assert.equal(await page.locator('#usage .usage-week').evaluate(e=>{const probe=document.body.appendChild(document.createElement('i'));probe.style.color='var(--warn)';const warn=getComputedStyle(probe).color;probe.remove();return getComputedStyle(e).color===warn}),true);
 await setUsage(both(win(300,85,today),win(10080,50,later)));
 assert.deepEqual(await indicator(),{shown:true,left:'50%',ring:'50',warn:false,dot:true},'a low 5-hour window warns on the model button, where the menu shows it');

 // A tool without a weekly limit shows no indicator; the menu still lists both windows.
 await setUsage(both(win(300,15,today)));
 assert.equal((await indicator()).shown,false,'no weekly window, no indicator');
 assert.deepEqual(await menuRows(),['5 小时额度 已用 15% 09:05 重置','周额度 无此限制']);
 await setUsage(both(win(300,undefined),win(10080,undefined)));
 assert.equal((await indicator()).shown,false,'no numbers, no indicator');

 // agy's extra group is a quota of its own: it never takes the place of the tool's weekly window.
 const extra={limitName:'Claude/GPT',extra:true,primary:win(10080,90,later)};
 await setUsage({rateLimitsByLimitId:{0:extra,1:{limitName:'Gemini',primary:win(300,10,today),secondary:win(10080,40,later)}}});
 assert.deepEqual(await indicator(),{shown:true,left:'60%',ring:'60',warn:false,dot:true},'the main weekly window, though the extra group comes first; its 90% shows in the menu');
 assert.deepEqual(await menuRows(),['5 小时额度 已用 10% 09:05 重置','周额度 已用 40% 12月9日 12:00 重置','Claude/GPT 5 小时额度 无此限制','Claude/GPT 周额度 已用 90% 12月9日 12:00 重置']);
 await setUsage({rateLimitsByLimitId:{0:extra,1:{limitName:'Gemini',primary:win(300,10,today)}}});
 assert.equal((await indicator()).shown,false,'with no weekly window of its own the tool shows none');

 // Past its reset the window was refilled: the old percent would mislead until the next read.
 await setUsage(both(win(300,15,today),win(10080,95,past)));
 assert.deepEqual(await indicator(),{shown:true,left:'100%',ring:'100',warn:false,dot:false},'a refilled window shows as full');
 assert.equal(await page.locator('#usage .weekly-reset').textContent(),'已重置，待更新');
 assert.deepEqual(await menuRows(),['5 小时额度 已用 15% 09:05 重置','周额度 待更新']);

 // Why a read is old or missing is on the indicator and the menu box alike.
 await setUsage({...both(win(300,15,today),win(10080,50,later)),stale:true});
 assert.deepEqual(await page.evaluate(()=>[document.querySelector('#usage').title,document.querySelector('#usageDetail').title]),['额度为上次读取结果，刷新暂未成功','额度为上次读取结果，刷新暂未成功']);
 await setUsage({...both(win(300,15,today),win(10080,50,later)),reason:'Claude 额度每小时读取一次'});
 assert.equal(await page.locator('#usage').getAttribute('title'),'Claude 额度每小时读取一次','the bridge\'s reason wins');
 await setUsage(both(win(300,15,today),win(10080,50,later)));

 // The model button opens the menu with the details.
 await page.click('#modelButton');
 assert.equal(await page.locator('#modelMenu').isVisible(),true);
 assert.match(await page.locator('#usageDetail').innerText(),/5 小时额度\s+已用 15%\s+09:05 重置/,'the details are in the menu');
 await page.keyboard.press('Escape');await page.locator('#modelMenu').waitFor({state:'hidden'});

 // Narrow rows, also while a turn runs and text is typed (stop button shown, 发送 reads 排队发送): nothing spills out.
 const running=on=>page.evaluate(on=>{document.querySelector('#stop').classList.toggle('hidden',!on);document.querySelector('#send').textContent=on?'排队发送':'发送'},on);
 for(const [width,on] of [[390,false],[390,true],[320,false],[320,true],[1280,true]]){
  await page.setViewportSize({width,height:800});await running(on);await frames();
  const layout=await page.evaluate(()=>{const row=document.querySelector('.compose-actions'),usage=document.querySelector('#usage').getBoundingClientRect(),r=row.getBoundingClientRect();
   return {page:document.documentElement.scrollWidth,inside:usage.left>=r.left&&usage.right<=r.right+0.5,row:row.scrollWidth<=row.clientWidth+0.5}});
  assert.deepEqual(layout,{page:width,inside:true,row:true},`${width}px${on?' while running':''}: the indicator stays in the row`);
 }

 assert.deepEqual(errors,[]);
 console.log('PASS: the weekly indicator next to the model: what is left, warning, main window only, refilled, reasons, details in the menu, fits narrow rows');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
