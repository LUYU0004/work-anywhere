const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// Two tabs of one browser share localStorage but keep their own sessionStorage.
// The device a tab is on belongs to that tab (like its open conversation): refreshing one tab
// must keep it on its own device, even after another tab switched to a different one.
const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
const thread=(n,title,provider,updated)=>({id:id(n),title,provider,model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:updated});
const providers=[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true}];
const machines=[{id:'217',label:'217'},{id:'218',label:'218'}];
const lists={
 '217':{provider:'multi',device:'217',providers,projects:[{id:'c-wa',name:'work-anywhere',provider:'claude',root:'/home/u/work-anywhere',threads:[thread(1,'Fix sync on 217','claude',300)]}]},
 '218':{provider:'multi',device:'218',providers,projects:[{id:'c-jev',name:'jev-rivals',provider:'claude',root:'/home/u/jev-rivals',threads:[thread(2,'Train on 218','claude',400)]}]},
};
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
  const errors=[],requests=[];
  const context=await browser.newContext({viewport:{width:1280,height:900}});
  await context.addInitScript(()=>{
   window.EventSource=class extends EventTarget{constructor(url){super();window.eventUrls=window.eventUrls||[];window.eventUrls.push(url)}close(){}};
   if(!localStorage.getItem('test-seeded')){
    localStorage.setItem('test-seeded','1');
    localStorage.setItem('workanywhere-provider','claude');
    localStorage.setItem('workanywhere-machines',JSON.stringify([{id:'217',label:'217'},{id:'218',label:'218'}]));
   }
  });
  await context.route('**/*',async route=>{
   const req=route.request(),url=new URL(req.url()),path=url.pathname,machine=url.searchParams.get('machine');
   if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   requests.push({path,machine});
   if(path==='/api/auth/session')return route.fulfill({json:{username:'jontyhuang',remembered:true}});
   if(path==='/api/preferences')return route.fulfill({json:{user:'jontyhuang',revision:1,settings:{theme:'gemini-light',sendMode:'fast',runningSend:'queued',fastDelivery:'queue'}}});
   if(path==='/api/codex/projects'){
    const name=machine||'217';
    return route.fulfill({json:{...lists[name],machines,machine:name}});
   }
   if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'default',name:'默认',provider:'claude'}]}});
   if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
   return route.fulfill({json:{}});
  });
  const pressed=page=>page.locator('#machineSwitch button[aria-pressed="true"]').getAttribute('data-machine');
  const newTab=async()=>{const page=await context.newPage();page.setDefaultTimeout(5000);page.on('pageerror',e=>errors.push(e.message));return page};

  // Tab A: switch to 218 and open one of its sessions.
  const tabA=await newTab();await tabA.goto('http://workanywhere.test/');await tabA.waitForSelector('.project summary');
  assert.equal(await pressed(tabA),'217');
  await tabA.locator('#machineSwitch button[data-machine="218"]').click();
  await tabA.waitForFunction(()=>currentMachine==='218'&&!projectBusy&&document.querySelector('#connection').textContent==='218 已连接');
  await tabA.locator('.project > summary').first().click();
  await tabA.locator('.thread').filter({hasText:'Train on 218'}).click();
  await tabA.waitForSelector('#shell.chat-open');
  await tabA.reload();await tabA.waitForSelector('.project summary');await tabA.waitForSelector('#shell.chat-open');
  assert.equal(await pressed(tabA),'218','A tab keeps its device after a reload');
  assert.equal(await tabA.evaluate(()=>selectedThread?.title),'Train on 218','A tab keeps its open conversation after a reload');

  // Tab B in the same browser: another device is chosen there, and localStorage follows tab B.
  const tabB=await newTab();await tabB.goto('http://workanywhere.test/');await tabB.waitForSelector('.project summary');
  assert.equal(await pressed(tabB),'218','A new tab starts from the last device chosen');
  await tabB.locator('#machineSwitch button[data-machine="217"]').click();
  await tabB.waitForFunction(()=>currentMachine==='217'&&!projectBusy&&document.querySelector('#connection').textContent==='217 已连接');
  assert.equal(await tabB.evaluate(()=>localStorage.getItem('workanywhere-machine')),'217');

  // Tab A refreshes again: its own device and conversation stay, though tab B last chose 217.
  requests.length=0;
  await tabA.reload();await tabA.waitForSelector('.project summary');await tabA.waitForSelector('#shell.chat-open');
  assert.equal(await pressed(tabA),'218','Refreshing A stays on A\'s device, not the device last chosen in B');
  assert.equal(await tabA.evaluate(()=>selectedThread?.title),'Train on 218','A\'s conversation stays open');
  // The page reads its own device without ?machine=; the only 217 request allowed is the background status poll.
  const screen=requests.filter(r=>r.path==='/api/codex/projects');
  assert.ok(screen.some(r=>r.machine===null||r.machine==='218'),'A\'s page reads 218: '+JSON.stringify(screen));
  assert.ok(screen.filter(r=>r.machine!==null&&r.machine!=='218').every(r=>r.machine==='217'),'no unexpected device reads: '+JSON.stringify(screen));

  // And B still keeps 217 after its own reload.
  await tabB.reload();await tabB.waitForSelector('.project summary');
  assert.equal(await pressed(tabB),'217','B keeps its own device after a reload');
  await tabA.close();await tabB.close();

  // A brand-new tab (no session state) still opens on the last device chosen anywhere.
  const tabC=await newTab();await tabC.goto('http://workanywhere.test/');await tabC.waitForSelector('.project summary');
  assert.equal(await pressed(tabC),'217','A new tab uses the shared last choice');
  await tabC.close();

  // An existing tab opened before workanywhere-machine was pinned in sessionStorage still keeps its
  // open conversation on 217 even after another tab overwrote localStorage.workanywhere-machine to 218.
  const legacyTab=await newTab();await legacyTab.goto('http://workanywhere.test/');await legacyTab.waitForSelector('.project summary');
  await legacyTab.locator('.project > summary').first().click();
  await legacyTab.locator('.thread').filter({hasText:'Fix sync on 217'}).click();
  await legacyTab.waitForSelector('#shell.chat-open');
  await legacyTab.evaluate(()=>{
   sessionStorage.removeItem('workanywhere-machine');
   sessionStorage.removeItem('working996-primary-target');
   localStorage.setItem('workanywhere-machine','218');
  });
  await legacyTab.reload();await legacyTab.waitForSelector('.project summary');await legacyTab.waitForSelector('#shell.chat-open');
  assert.equal(await pressed(legacyTab),'217','Legacy tab recovers its device from remembered working996-thread');
  assert.equal(await legacyTab.evaluate(()=>selectedThread?.title),'Fix sync on 217','Legacy tab keeps its open conversation across reload');

  // Closing split screen in another tab (shared localStorage workanywhere-split-open=0) must not drop
  // this tab's own split panes and open conversations when this tab reloads.
  await legacyTab.evaluate(()=>{localStorage.setItem('workanywhere-machine','217')});
  await legacyTab.locator('#splitToggle').click();
  await legacyTab.locator('#splitMenu button[data-pane-action="add-columns"]').click();
  await legacyTab.evaluate(t2=>{
   const target={id:t2,machine:'218',provider:'claude',user:'jontyhuang'};
   const rec=paneRecords.get('split');
   if(rec){rec.target=target;savePaneLayout();}
   localStorage.setItem('workanywhere-split-open','0');
  },id(2));
  await legacyTab.reload();await legacyTab.waitForSelector('.project summary');await legacyTab.waitForSelector('#shell.chat-open');
  await legacyTab.waitForSelector('#splitWindow');
  assert.equal(await legacyTab.evaluate(()=>selectedThread?.title),'Fix sync on 217','Primary conversation survives reload');
  assert.equal(await legacyTab.evaluate(()=>splitOpen&&paneLeaves().includes('split')),true,'Per-tab split layout survives another tab closing split screen');
  await legacyTab.close();

  assert.deepEqual(errors,[]);
  console.log('PASS: each tab keeps its device, primary conversation, and split layout across reload; shared choice only seeds new tabs');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
