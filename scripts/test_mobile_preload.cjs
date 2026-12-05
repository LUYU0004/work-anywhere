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

// The page's IndexedDB records, without creating the database when the page has not.
const readDb=page=>page.evaluate(async()=>{
 if(!(await indexedDB.databases()).some(db=>db.name==='workanywhere'))return null;
 const db=await new Promise((resolve,reject)=>{const request=indexedDB.open('workanywhere');request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error)});
 try{return await new Promise((resolve,reject)=>{const request=db.transaction('threads').objectStore('threads').getAll();request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error)})}
 finally{db.close()}
});
async function dbUntil(page,check,what){
 const end=Date.now()+4000;
 for(;;){const rows=await readDb(page);if(rows&&check(rows))return rows;if(Date.now()>end)throw new Error('timed out waiting for '+what+': '+JSON.stringify(rows&&rows.map(r=>r.id)));await sleep(50)}
}
const byId=(rows,id)=>rows.find(row=>row.id===id);
const prefetchAll=(page,ids)=>page.evaluate(async ids=>{for(const id of ids){prefetchThread(id);await prefetchCache.get(id)}},ids);

async function localCache(browser){
 const {context,page,server,errors}=await start(browser,[thread(1),thread(2),thread(3)]);
 try{
  await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length===1);
  await openSession(page,tid(2));await page.waitForSelector(`[data-message-id="m-${tid(2)}"]`);
  await openSession(page,tid(1));await page.waitForSelector(`[data-message-id="m-${tid(1)}"]`);
  let rows=await dbUntil(page,rows=>byId(rows,tid(1))&&byId(rows,tid(2)),'both opened sessions');
  const first=byId(rows,tid(1));
  assert.deepEqual(Object.keys(first).sort(),['id','messages','nextCursor','updatedAt','usedAt']);
  assert.deepEqual(first.messages,[{id:'m-'+tid(1),role:'assistant',text:'Reply of '+tid(1)}]);
  assert.equal(first.updatedAt,1001000,"the list's activity time when the content was read");

  // A reply the computer has not confirmed yet stays out of the stored copy.
  await page.evaluate(id=>rememberSent(id,'draft not yet confirmed','job1'),tid(1));
  await page.evaluate(()=>queueSync({history:true}));
  rows=await dbUntil(page,rows=>byId(rows,tid(1)).usedAt>first.usedAt,'the synced session to be stored again');
  assert.deepEqual(byId(rows,tid(1)).messages.map(m=>m.id),['m-'+tid(1)]);
  assert(await page.evaluate(id=>threadCache.get(id).messages.some(m=>m.pending),tid(1)),'the page itself still shows it');

  // After a reload, a stored session that was not the last one opens from the cache, without a placeholder.
  const release=server.hold(e=>e.path==='/api/codex/threads/'+tid(2));
  try{
   await page.reload();
   await page.waitForFunction(id=>threadCache.has(id),tid(2));
   await page.evaluate(id=>{const found=findThread(id);void openThread(found.project,found.thread)},tid(2));
   await page.waitForSelector(`[data-message-id="m-${tid(2)}"]`);
   assert.equal(await page.locator('.skeleton-list').count(),0,'no placeholder for a stored session');
  }finally{release()}
  await page.waitForFunction(()=>!historyBusy&&!projectBusy);await sleep(200);

  // Twenty sessions at most: the least recently used go first, in memory and in IndexedDB.
  const many=Array.from({length:22},(_,i)=>tid(100+i));
  await prefetchAll(page,many);
  rows=await dbUntil(page,rows=>rows.length===20&&byId(rows,many[21]),'twenty stored sessions');
  assert.deepEqual(rows.map(r=>r.id).sort(),many.slice(2).sort());
  assert.equal(await page.evaluate(()=>threadCache.size),20);

  // A session over 1 MB is not stored.
  server.reply=id=>({messages:[{id:'big-'+id,role:'assistant',text:'x'.repeat(1100000)}],next_cursor:null});
  await prefetchAll(page,[tid(200)]);
  server.reply=id=>({messages:[{id:'m-'+id,role:'assistant',text:'Reply of '+id}],next_cursor:null});
  await prefetchAll(page,[tid(201)]);
  rows=await dbUntil(page,rows=>byId(rows,tid(201)),'the session stored after the large one');
  assert.equal(byId(rows,tid(200)),undefined);
  assert(await page.evaluate(id=>threadCache.has(id),tid(200)),'the large session is still kept in memory');

  // Signing out deletes the database along with the other stored data.
  await page.evaluate(()=>$('signOut').click());
  await page.waitForURL('**/login');
  assert.equal(await readDb(page),null,'the workanywhere database is deleted');
  assert.equal(await page.evaluate(()=>localStorage.getItem('workanywhere-swr-thread')),null);
  assert.deepEqual(errors,[]);
 }finally{await context.close()}
}

async function withoutIndexedDb(browser){
 const {context,page,errors}=await start(browser,[thread(1)]);
 try{
  await context.addInitScript(()=>{Object.defineProperty(window,'indexedDB',{configurable:true,get(){throw new DOMException('blocked','SecurityError')}})});
  await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length===1);
  assert.equal(await page.evaluate(()=>{try{void indexedDB;return 'available'}catch{return 'blocked'}}),'blocked');
  await openSession(page,tid(1));await page.waitForSelector(`[data-message-id="m-${tid(1)}"]`);
  await page.reload();await page.waitForSelector(`[data-message-id="m-${tid(1)}"]`);
  await page.evaluate(()=>$('signOut').click());await page.waitForURL('**/login');
  assert.deepEqual(errors,[]);
 }finally{await context.close()}
}

(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
  await switchingBack(browser);
  await reopening(browser);
  await localCache(browser);
  await withoutIndexedDb(browser);
  console.log('PASS: switching back syncs before the stream reconnects and again after; a reload requests the open session with the list, once; sessions are kept in IndexedDB (20 at most, under 1 MB, no unconfirmed replies) and deleted on sign-out');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
