const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// A saved copy of a session is out of date when the bridge lists a different history_rev for it,
// even if the session itself has not changed: the page replaces it instead of mixing old and new ids.
const T='44444444-4444-4444-4444-444444444444',U='55555555-5555-5555-5555-555555555555';
let rev=null,tag='old';
const texts=[['user','跑测试'],['assistant','好的'],['user','再跑一次'],['assistant','完成了']];
const messages=()=>texts.map(([role,text],i)=>({id:`${T}:${tag}:${i}`,role,text,phase:role==='assistant'?'final_answer':null}));
const listing=()=>({provider:'multi',device:'217',providers:[{id:'gemini',name:'Gemini',ready:true}],projects:[{id:'gp',name:'proj',provider:'gemini',root:'/h/p',threads:[
 {id:T,title:'G',provider:'gemini',model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:100,...(rev?{history_rev:rev}:{})},
 {id:U,title:'Other',provider:'gemini',model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:90,...(rev?{history_rev:rev}:{})}]}]});
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
  const page=await (await browser.newContext({viewport:{width:390,height:844},isMobile:true})).newPage();page.setDefaultTimeout(5000);
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','gemini')});
  await page.route('**/*',route=>{
   const url=new URL(route.request().url()),path=url.pathname;
   if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   if(path==='/api/codex/projects')return route.fulfill({json:listing()});
   if(path==='/api/codex/threads/'+U)return route.fulfill({json:{messages:[{id:U+':x',role:'assistant',text:'另一条',phase:'final_answer'}],next_cursor:null}});
   if(path==='/api/codex/threads/'+T){const all=messages(),limit=+url.searchParams.get('limit')||all.length;return route.fulfill({json:{messages:all.slice(-limit),next_cursor:null}})}
   return route.fulfill({json:{}});
  });
  const shown=()=>page.evaluate(()=>[...document.querySelectorAll('#messages [data-message-id]')].map(n=>n.dataset.messageId.split(':')[1]));
  const open=async(id=T)=>{
   await page.waitForFunction(id=>typeof findThread==='function'&&!!findThread(id),id);
   await page.evaluate(id=>{const f=findThread(id);return openThread(f.project,f.thread)},id);
  };
  await page.goto('http://workanywhere.test/');await open();
  await page.waitForFunction(()=>document.querySelectorAll('#messages [data-message-id]').length===4);
  assert.deepEqual(await shown(),['old','old','old','old']);
  // Open another session last, so T's copy comes back from IndexedDB (with its time) rather than the last-session snapshot.
  await open(U);await page.waitForSelector(`[data-message-id="${U}:x"]`);await page.waitForTimeout(500);
  await page.click('#back');
  // The bridge now reads this history differently; the session itself is unchanged.
  rev=2;tag='new';
  await page.reload();
  // Background prefetch refreshes the out-of-format copy before the session is opened.
  await page.waitForFunction(id=>threadCache.get(id)?.rev===2&&threadCache.get(id).messages.every(m=>m.id.includes(':new:')),T);
  await open();
  await page.waitForFunction(()=>[...document.querySelectorAll('#messages [data-message-id]')].every(n=>n.dataset.messageId.includes(':new:')));
  await page.waitForTimeout(300);
  assert.deepEqual(await shown(),['new','new','new','new'],'a saved copy from another history format is replaced, not merged');
  // The format changes while the session is open: the next background sync loads a whole first page.
  rev=3;tag='newer';
  await page.evaluate(()=>queueSync({projects:true}));
  await page.waitForFunction(id=>findThread(id)?.thread.history_rev===3,T);
  await page.evaluate(()=>queueSync({history:true}));
  await page.waitForFunction(()=>[...document.querySelectorAll('#messages [data-message-id]')].every(n=>n.dataset.messageId.includes(':newer:')));
  await page.waitForTimeout(300);
  assert.deepEqual(await shown(),['newer','newer','newer','newer'],'an open session is reloaded whole after the format changes');
  // Same format from now on: background syncs merge as before.
  await page.evaluate(()=>queueSync({history:true}));await page.waitForTimeout(300);
  assert.deepEqual(await shown(),['newer','newer','newer','newer']);
  assert.deepEqual(errors,[]);
  console.log('history rev: ok');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
