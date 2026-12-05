const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// Session preload: switching back and reloading request content without waiting on each other,
// sessions are kept in IndexedDB, and running, unread and recent sessions are prefetched.
const html=fs.readFileSync('apps/mobile/index.html','utf8'),markdownJs=fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8');
const tid=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(check,what,ms=4000){const end=Date.now()+ms;while(!check()){if(Date.now()>end)throw new Error('timed out waiting for '+what);await sleep(20)}}
const thread=(n,extra={})=>({id:tid(n),title:'Session '+n,status:{type:'idle'},updated_at:1000+n,...extra});

// A browser context with its own mocked backend and an empty IndexedDB.
async function start(browser,threads){
 const server={listing:{projects:[{id:'p',name:'Project',threads}]},log:[],holds:[],active:0,peak:0,delay:0,
  reply:id=>({messages:[{id:'m-'+id,role:'assistant',text:'Reply of '+id}],next_cursor:null}),
  hold(match){let release;const promise=new Promise(resolve=>release=resolve),entry={match,promise};server.holds.push(entry);return()=>{server.holds.splice(server.holds.indexOf(entry),1);release()}},
  threadRequests(id,from=0){return server.log.slice(from).filter(e=>e.path==='/api/codex/threads/'+id)},
  mark(name){server.log.push({mark:name})}};
 const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true});
 await context.addInitScript(()=>{
  window.__streams=[];
  window.EventSource=class extends EventTarget{constructor(url){super();this.url=url;window.__streams.push(this)}close(){this.closed=true}open(){this.onopen?.(new Event('open'));this.dispatchEvent(new Event('ready'))}};
 });
 await context.route('**/*',async route=>{
  const url=new URL(route.request().url()),path=url.pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:html});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:markdownJs});
  if(path==='/login')return route.fulfill({contentType:'text/html',body:'<!doctype html><title>login</title>'});
  const entry={path,query:url.search};server.log.push(entry);
  for(const h of [...server.holds])if(h.match(entry))await h.promise;
  if(path==='/api/codex/projects')return route.fulfill({json:server.listing});
  if(path.startsWith('/api/codex/threads/')){
   server.active++;server.peak=Math.max(server.peak,server.active);
   try{if(server.delay)await sleep(server.delay);return await route.fulfill({json:server.reply(path.split('/').pop())})}finally{server.active--}
  }
  if(path==='/api/auth/session')return route.fulfill({json:{remembered:true}});
  return route.fulfill({json:{}});
 });
 const page=await context.newPage();page.setDefaultTimeout(5000);
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 return {context,page,server,errors};
}
const openSession=(page,id)=>page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},id);
const openStream=page=>page.evaluate(()=>window.__streams.at(-1).open());
const setHidden=(page,hidden)=>page.evaluate(hidden=>{
 Object.defineProperty(document,'hidden',{configurable:true,get:()=>hidden});
 Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>hidden?'hidden':'visible'});
 document.dispatchEvent(new Event('visibilitychange'));
},hidden);

async function switchingBack(browser){
 const {context,page,server,errors}=await start(browser,[thread(1)]);
 try{
  await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length===1);
  await openSession(page,tid(1));await page.waitForSelector(`[data-message-id="m-${tid(1)}"]`);
  await openStream(page);await sleep(300);
  await setHidden(page,true);
  const from=server.log.length,streams=await page.evaluate(()=>window.__streams.length);
  await setHidden(page,false);
  await until(()=>server.threadRequests(tid(1),from).length>0,'the session request before the stream connects');
  assert(server.log.slice(from).some(e=>e.path==='/api/codex/projects'),'the list is synced right away too');
  assert.equal(await page.evaluate(()=>window.__streams.length),streams+1,'the stream reconnects in parallel');
  server.mark('open');await openStream(page);
  const opened=server.log.findIndex(e=>e.mark==='open');
  await until(()=>server.threadRequests(tid(1),opened).length>0,'one more session request after the stream connects');
  assert.deepEqual(errors,[]);
 }finally{await context.close()}
}

async function reopening(browser){
 const {context,page,server,errors}=await start(browser,[thread(1),thread(2)]);
 try{
  await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length===1);
  await openSession(page,tid(1));await page.waitForSelector(`[data-message-id="m-${tid(1)}"]`);
  const release=server.hold(e=>e.path==='/api/codex/projects'),from=server.log.length;
  try{
   await page.reload();
   await until(()=>server.threadRequests(tid(1),from).length>0,'the session request while the list is still loading');
   assert(server.log.slice(from).some(e=>e.path==='/api/codex/projects'),'the list was requested too');
  }finally{release()}
  await page.waitForFunction(()=>!projectBusy&&projects.length===1&&!historyBusy);await sleep(500);
  assert.equal(server.threadRequests(tid(1),from).length,1,'the session is not requested again once the list arrives');
  assert.deepEqual(errors,[]);
 }finally{await context.close()}
}

(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
  await switchingBack(browser);
  await reopening(browser);
  console.log('PASS: switching back syncs before the stream reconnects and again after; a reload requests the open session with the list, once');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
