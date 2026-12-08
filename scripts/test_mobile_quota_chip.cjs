const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// On the CLI workspace, next to the model button the composer (#quota) shows the selected tool's 5-hour and weekly quota
// as two small rings (the desktop workspace keeps the admin's single weekly ring: test_desktop_matches_admin.cjs), each with a
// short label and what the menu rows say: "5h 15%", "周 50%"; a window past its reset reads 待更新, one the tool doesn't
// have 无此限制. Only the tool's own windows count: an extra group (agy's Claude/GPT models) never stands in for them.
// 80% or more turns that ring orange, and the model button's dot warns when any window in the menu runs low. The full
// reading is the accessible name and tooltip; tapping the rings opens the model menu with the details. With no number the
// rings' place says why (暂无额度数据 here; every reason, machine switches and tools in test_mobile_quota_always.cjs). Short of
// room the text goes first (the rings' 5h/周, then 整理's label), then the numbers, the model button's caret, the row's spare
// padding; then the bare rings draw closer and smaller, then stack, and only last go, so the model name is never cut.
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
 const at=iso=>Date.parse(iso)/1000;
 const win=(windowDurationMins,usedPercent,resetsAt)=>({windowDurationMins,...(usedPercent===undefined?{}:{usedPercent}),...(resetsAt?{resetsAt:at(resetsAt)}:{})});
 const both=(session,weekly)=>({rateLimitsByLimitId:{0:{limitName:'Claude',primary:session,secondary:weekly}}});
 const today='2026-12-05T09:05:00+08:00',later='2026-12-09T12:00:00+08:00',past='2026-12-05T07:00:00+08:00';
 const idle='11111111-1111-1111-1111-111111111111',busy='22222222-2222-2222-2222-222222222222';
 let usage=both(win(300,15,today),win(10080,50,later));const errors=[];
 const serve=async route=>{
  const path=new URL(route.request().url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path.endsWith('/models'))return route.fulfill({json:{models:[{id:'claude-opus-5-5',name:'Opus 5.5'}]}});
  if(path==='/api/codex/usage')return route.fulfill({json:{usageByProvider:{claude:usage}}});
  if(path==='/api/codex/projects')return route.fulfill({json:{provider:'multi',multi_provider:true,providers:[{id:'claude',ready:true}],projects:[{id:'p',name:'Project',provider:'claude',threads:[
   {id:idle,title:'First',model:'claude-opus-5-5',provider:'claude',status:{type:'idle'}},
   {id:busy,title:'Running',model:'claude-opus-5-5',provider:'claude',status:{type:'active'},runtime_phase:'running'}]}]}});
  if(path.includes('/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
  return route.fulfill({json:{}});
 };
 const start=async viewport=>{
  const context=await browser.newContext({viewport,timezoneId:'Asia/Singapore'}),page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  await page.clock.setFixedTime(new Date('2026-12-05T08:00:00+08:00'));
  // 运行中发送 · 排队, for the composer's widest label (排队发送) while a turn runs.
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-running-send','queued')});
  await page.route('**/*',serve);await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length>0);
  return {context,page};
 };
 // What is shown is checked on a wide row; how the rings give way on narrow ones is checked further down.
 const {page}=await start({width:1280,height:900});
 const open=id=>page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},id);
 const frames=(p=page)=>p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
 const setUsage=async payload=>{usage=payload;await page.waitForFunction(()=>!usageBusy);await page.evaluate(()=>loadUsage(true));await frames()};
 // What the rings show: per ring its state, label and value as far as visible, and its fill.
 const rings=(p=page)=>p.evaluate(()=>{
  const box=document.querySelector('#quota'),shown=getComputedStyle(box).display!=='none'&&box.getBoundingClientRect().width>0,seen=e=>!!e&&getComputedStyle(e).display!=='none';
  return {shown,items:shown?[...box.querySelectorAll('.quota-item')].map(item=>({state:['warning','refilled','unlimited'].find(c=>item.classList.contains(c))||'',
   text:[...item.querySelectorAll('.quota-label,.quota-value')].filter(seen).map(e=>e.textContent).join(' '),ring:seen(item.querySelector('.quota-ring')),
   fill:item.querySelector('.quota-ring').style.getPropertyValue('--used')})):[],
   dot:document.querySelector('#modelButton').classList.contains('quota-warning')};
 });
 const menuRows=()=>page.evaluate(()=>[...document.querySelectorAll('#usageDetail .usage-row')].map(row=>row.textContent.replace(/\s+/g,' ').trim()));
 const item=(text,fill,state='')=>({state,text,ring:true,fill});
 await open(idle);
 await page.waitForFunction(()=>document.querySelector('#quota .quota-value'));await frames();

 assert.deepEqual(await rings(),{shown:true,items:[item('5h 15%','15%'),item('周 50%','50%')],dot:false},'both windows, labelled, as used, like the menu');
 assert.deepEqual(await menuRows(),['5 小时额度 已用 15% 09:05 重置','周额度 已用 50% 12月9日 12:00 重置']);
 const said='5 小时额度已用 15%，09:05 重置；周额度已用 50%，12月9日 12:00 重置';
 assert.equal(await page.locator('#quota').getAttribute('aria-label'),said,'the full reading for screen readers');
 assert.equal(await page.locator('#quota').getAttribute('title'),said,'and as the tooltip');
 const box=await page.evaluate(()=>{const r=e=>document.querySelector(e).getBoundingClientRect();return {model:r('#modelButton'),usage:r('#quota')}});
 assert.ok(box.usage.left>=box.model.right&&Math.abs((box.usage.top+box.usage.bottom)/2-(box.model.top+box.model.bottom)/2)<2,'right of the model button, on its line');
 const colour=(selector,variable)=>page.locator(selector).first().evaluate((e,variable)=>{const probe=document.body.appendChild(document.createElement('i'));probe.style.color='var('+variable+')';const c=getComputedStyle(probe).color;probe.remove();return getComputedStyle(e).color===c},variable);
 assert.equal(await colour('#quota .quota-item','--accent'),true,'an ordinary reading in the accent colour');

 // 80% or more: that ring turns orange, and the model button warns.
 await setUsage(both(win(300,15,today),win(10080,85,later)));
 assert.deepEqual(await rings(),{shown:true,items:[item('5h 15%','15%'),item('周 85%','85%','warning')],dot:true});
 assert.equal(await colour('#quota .quota-item.warning','--warn'),true,'in the warning colour');
 await setUsage(both(win(300,85,today),win(10080,50,later)));
 assert.deepEqual(await rings(),{shown:true,items:[item('5h 85%','85%','warning'),item('周 50%','50%')],dot:true},'the 5-hour one too');

 // A tool without a 5-hour limit (Codex) still gets both rings: the missing one says so, as in the menu.
 await setUsage(both(undefined,win(10080,10,later)));
 assert.deepEqual(await rings(),{shown:true,items:[item('5h 无此限制','0%','unlimited'),item('周 10%','10%')],dot:false});
 assert.deepEqual(await menuRows(),['5 小时额度 无此限制','周额度 已用 10% 12月9日 12:00 重置']);
 assert.equal(await page.locator('#quota').getAttribute('aria-label'),'5 小时额度无此限制；周额度已用 10%，12月9日 12:00 重置');
 await setUsage(both(win(300,15,today)));
 assert.deepEqual((await rings()).items.map(i=>i.text),['5h 15%','周 无此限制']);
 // No numbers at all: no rings, and their place says so.
 const none=async()=>({...await rings(),text:await page.locator('#quota').innerText(),name:await page.locator('#quota').getAttribute('aria-label')});
 await setUsage(both(win(300,undefined),win(10080,undefined)));
 assert.deepEqual(await none(),{shown:true,items:[],dot:false,text:'暂无额度数据',name:'Claude Code 暂无额度数据'},'no numbers: no rings, a muted reason');

 // Past its reset the window was refilled: 待更新 until the next read, as in the menu, empty and not warning.
 await setUsage(both(win(300,15,today),win(10080,95,past)));
 assert.deepEqual(await rings(),{shown:true,items:[item('5h 15%','15%'),item('周 待更新','0%','refilled')],dot:false});
 assert.deepEqual(await menuRows(),['5 小时额度 已用 15% 09:05 重置','周额度 待更新']);
 assert.equal(await page.locator('#quota').getAttribute('aria-label'),'5 小时额度已用 15%，09:05 重置；周额度待更新');

 // agy's extra group is a quota of its own: picked by group, it never takes the place of the tool's windows.
 const extra={limitName:'Claude/GPT',extra:true,primary:win(10080,90,later)};
 await setUsage({rateLimitsByLimitId:{0:extra,1:{limitName:'Gemini',primary:win(300,10,today),secondary:win(10080,40,later)}}});
 assert.deepEqual(await rings(),{shown:true,items:[item('5h 10%','10%'),item('周 40%','40%')],dot:true},'the tool\'s own windows, though the extra group comes first; its 90% warns on the model button');
 assert.deepEqual(await menuRows(),['5 小时额度 已用 10% 09:05 重置','周额度 已用 40% 12月9日 12:00 重置','Claude/GPT 5 小时额度 无此限制','Claude/GPT 周额度 已用 90% 12月9日 12:00 重置']);
 await setUsage({rateLimitsByLimitId:{0:extra,1:{limitName:'Gemini',primary:win(300,10,today)}}});
 assert.deepEqual((await rings()).items.map(i=>i.text),['5h 10%','周 无此限制'],'no weekly window of its own: the extra group\'s does not stand in');
 await setUsage({rateLimitsByLimitId:{0:extra}});
 assert.deepEqual(await none(),{shown:true,items:[],dot:true,text:'暂无额度数据',name:'Claude Code 暂无额度数据'},'only the extra group: no rings of the tool\'s own (its 90% still warns on the model button)');

 // Why a read is old or missing follows the reading in the tooltip, and is the menu box's tooltip.
 await setUsage({...both(win(300,15,today),win(10080,50,later)),stale:true});
 assert.deepEqual(await page.evaluate(()=>[document.querySelector('#quota').title,document.querySelector('#usageDetail').title]),[said+'\n额度为上次读取结果，刷新暂未成功','额度为上次读取结果，刷新暂未成功']);
 await setUsage({...both(win(300,15,today),win(10080,50,later)),reason:'Claude 额度每小时读取一次'});
 assert.equal(await page.locator('#quota').getAttribute('title'),said+'\nClaude 额度每小时读取一次','the bridge\'s reason wins');
 await setUsage(both(win(300,15,today),win(10080,50,later)));
 assert.equal(await page.locator('#quota').getAttribute('title'),said);

 // Tapping the rings opens the model menu with the details.
 await page.click('#quota');
 assert.equal(await page.locator('#modelMenu').isVisible(),true,'tapping them opens the menu');
 assert.equal(await page.locator('#quota').getAttribute('aria-expanded'),'true');
 assert.match(await page.locator('#usageDetail').innerText(),/5 小时额度\s+已用 15%\s+09:05 重置/,'the details are in the menu');
 await page.keyboard.press('Escape');await page.locator('#modelMenu').waitFor({state:'hidden'});
 assert.equal(await page.locator('#quota').getAttribute('aria-expanded'),'false');

 // Short of room the labels go first (5h/周, then 整理's text), then the numbers, the caret, the spare padding, then the bare
 // rings draw closer and smaller (snug) and stand one above the other (stack), and only then go; nothing overlaps and the
 // model name stays whole. A name too long to be whole even without the rings is cut either way: the rings stay.
 // Idle with an empty box, and running with text typed (整理, the stop button and 排队发送 all showing).
 const layout=(p=page)=>p.evaluate(()=>{
  const row=document.querySelector('#composerWrap .compose-actions'),r=row.getBoundingClientRect(),label=document.querySelector('#modelButtonLabel');
  const items=[...row.children].filter(e=>!e.classList.contains('compose-spacer')).map(e=>e.classList.contains('model-picker')?e.querySelector('#modelButton'):e)
   .filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0).map(e=>({id:e.id,box:e.getBoundingClientRect()}));
  const overlaps=[];for(const [i,a] of items.entries())for(const b of items.slice(i+1))if(a.box.right>b.box.left+0.5&&b.box.right>a.box.left+0.5)overlaps.push(a.id+'/'+b.id);
  return {fit:row.dataset.fit,inside:items.every(({box})=>box.left>=r.left-0.5&&box.right<=r.right+0.5),overlaps,labelCut:label.scrollWidth>label.clientWidth,page:document.documentElement.scrollWidth};
 });
 const state=async(width,running)=>{
  await page.setViewportSize({width,height:800});await open(running?busy:idle);await page.fill('#reply',running?'再加一个测试':'');await frames();await frames();
  if(running)assert.deepEqual(await page.evaluate(()=>[document.querySelector('#send').textContent,!document.querySelector('#stop').classList.contains('hidden'),!document.querySelector('#rewriteDraft').classList.contains('hidden')]),['排队发送',true,true]);
  return {...await layout(),rings:(await rings()).items.map(i=>i.ring?i.text||'○':'')};
 };
 const fits=(fit,width,rings)=>({fit,inside:true,overlaps:[],labelCut:false,page:width,rings});
 const full=['5h 15%','周 50%'],values=['15%','50%'],bare=['○','○'];
 assert.deepEqual(await state(1280,false),fits('',1280,full),'1280: whole');
 assert.deepEqual(await state(1280,true),fits('',1280,full),'1280 running with text: whole');
 assert.deepEqual(await state(390,false),fits('',390,full),'390: whole');
 // The trimmed caret (8px, the admin's) leaves room to keep it at 390.
 assert.deepEqual(await state(390,true),fits('labels tool values',390,bare),'390 running with text: the rings alone, 整理 an icon');
 assert.deepEqual(await state(360,false),fits('labels',360,values),'360: numbers only');
 assert.deepEqual(await state(320,false),fits('labels tool values',320,bare),'320: the rings alone');
 assert.deepEqual(await state(320,true),fits('labels tool values caret tight snug',320,bare),'320 running with text: 整理 an icon, no caret, a tighter row, the bare rings closer together');
 assert.deepEqual(await state(390,false),fits('',390,full),'room again: labels and numbers come back');
 // With the labels gone the full reading is still the accessible name and tooltip.
 await state(360,false);
 assert.equal(await page.locator('#quota').getAttribute('aria-label'),said);
 // A longer model name in a tight row: the rings give way, the name stays whole.
 const named=async name=>{await page.evaluate(name=>{document.querySelector('#modelButtonLabel').textContent=name},name);await frames();await frames();const {fit,labelCut}=await layout();return {fit,labelCut,rings:(await rings()).items.map(i=>i.text||'○')}};
 assert.deepEqual(await named('Opus 5.5 · 1M context'),{fit:'labels tool values',labelCut:false,rings:bare},'a longer model name takes the room back: the rings alone');
 assert.deepEqual(await named('Opus 5.5 · 1M context · extended'),{fit:'labels tool values caret tight snug stack',labelCut:false,rings:bare},'longer still: the bare rings stand one above the other');
 const stacked=await page.evaluate(()=>[...document.querySelectorAll('#quota .quota-ring')].map(ring=>{const r=ring.getBoundingClientRect();return [Math.round(r.left),Math.round(r.top),Math.round(r.width)]}));
 assert.ok(stacked.length===2&&stacked[0][0]===stacked[1][0]&&stacked[1][1]>=stacked[0][1]+14&&stacked[0][2]===14,'one 14px ring above the other: '+JSON.stringify(stacked));
 assert.deepEqual(await named('Opus 5.5 · 1M context · extended1'),{fit:'labels tool values caret tight snug stack quota',labelCut:false,rings:[]},'a little longer: only then the rings go');
 assert.deepEqual(await named('Opus 5.5 · 1M context · extended thinking'),{fit:'labels tool values caret tight snug stack',labelCut:true,rings:bare},'too long to be whole even without them: cut either way, so the rings stay');
 assert.deepEqual(await named('Opus 5.5'),{fit:'labels',labelCut:false,rings:values},'and returns it');

 // Opened straight at 320: the composer appears after the quota is read, and the row still fits itself.
 const narrow=await start({width:320,height:640});
 await narrow.page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},idle);
 await narrow.page.waitForFunction(()=>document.querySelector('#quota .quota-value'));await frames(narrow.page);
 assert.deepEqual(await layout(narrow.page),{fit:'labels tool values',inside:true,overlaps:[],labelCut:false,page:320},'opened at 320: rings alone, model name whole');
 await narrow.context.close();

 assert.deepEqual(errors,[]);
 console.log('PASS: 5-hour and weekly rings next to the model: menu values (待更新, 无此限制), own windows only, warning, full reading, open the menu, give way on narrow rows');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
