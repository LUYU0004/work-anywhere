const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// On a phone the user often sends a reply and wants to go straight back to the session list. A reply goes through the
// confirmation dialog, which stays until the bridge answers: a failure shows there with the text kept, so nothing
// is lost behind the user's back and the list has nothing to report.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true});page.setDefaultTimeout(5000);
 const errors=[],dialogs=[],posts=[];let failNext=null,hold=null;
 page.on('pageerror',e=>errors.push(e.message));
 page.on('dialog',d=>{dialogs.push(d.message());void d.dismiss()});
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude')});
 const idle='11111111-1111-1111-1111-111111111111',other='22222222-2222-2222-2222-222222222222';
 const listing={provider:'multi',device:'217',providers:[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true}],projects:[
  {id:'claude-mat',name:'mat_llm',provider:'claude',root:'/home/u/mat_llm',threads:[
   {id:idle,title:'Idle chat',provider:'claude',model:'sonnet',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:300},
   {id:other,title:'Other chat',provider:'claude',model:'sonnet',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:200}]}]};
 const models={models:[{id:'default',name:'Claude 默认',provider:'claude'},{id:'sonnet',name:'Sonnet',provider:'claude'}]};
 await page.route('**/*',async route=>{
  const request=route.request(),path=new URL(request.url()).pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
  if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
  if(path==='/api/codex/projects')return route.fulfill({json:listing});
  if(path==='/api/codex/models')return route.fulfill({json:models});
  if(request.method()==='POST'){
   posts.push({path,body:JSON.parse(request.postData())});
   if(hold){const wait=hold;hold=null;await wait}
   if(failNext){const error=failNext;failNext=null;return route.fulfill({status:409,json:{error}})}
   return route.fulfill({status:202,json:{job_id:String(posts.length).repeat(32),thread_id:path.split('/')[4],status:'waiting'}});
  }
  if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[{id:'a1',role:'assistant',text:'上一轮的回复'}],next_cursor:null}});
  if(path.startsWith('/api/codex/jobs/'))return route.fulfill({json:{status:'waiting'}});
  return route.fulfill({json:{}});
 });
 const thread=id=>page.locator(`#projects .thread[data-thread-id="${id}"]`);
 const holdNextPost=()=>{let release;hold=new Promise(resolve=>release=resolve);return release};
 const posted=async count=>{for(let i=0;posts.length<count;i++){assert(i<250,'the POST never arrived');await page.waitForTimeout(20)}};
 const confirmOpen=()=>page.evaluate(()=>document.querySelector('#confirmDialog').open);
 const confirmSend=async()=>{await page.waitForFunction(()=>document.querySelector('#confirmDialog').open);await page.click('#confirmSend')};
 // Send from a session and try to go back to the list before the bridge answers.
 const sendAndTryBack=async(id,text,error)=>{
  await thread(id).click();await page.waitForSelector('#composerWrap:not(.hidden)');
  const release=holdNextPost(),sent=posts.length;failNext=error;
  await page.fill('#reply',text);await page.click('#send');await confirmSend();
  await posted(sent+1);
  await assert.rejects(page.click('#back',{timeout:300}),'the list cannot be reached while the reply is on its way');
  assert.equal(await confirmOpen(),true);
  return release;
 };
 const failure=page.locator('#sendFailure');

 await page.goto('http://workanywhere.test/');
 await page.waitForFunction(()=>projects.length>0);
 await page.locator('#projects details.project > summary').click();
 assert.equal(await failure.isVisible(),false);

 // The send fails: the dialog says why and still holds the text.
 let release=await sendAndTryBack(idle,'手机上写的回复','电脑暂时连不上');
 release();
 await page.waitForSelector('#rewriteError:not(.hidden)');
 assert.equal(await page.locator('#rewriteError').innerText(),'发送失败：电脑暂时连不上');
 assert.equal(await page.inputValue('#confirmText'),'手机上写的回复');
 // Going back to edit leaves the text in the box, and sending it again works.
 await page.click('#confirmBack');
 assert.equal(await page.inputValue('#reply'),'手机上写的回复');
 let before=posts.length;await page.click('#send');await confirmSend();
 await posted(before+1);
 assert.deepEqual(posts.at(-1).body,{text:'手机上写的回复',confirmed:true,model:'sonnet',mode:'queue'});
 await page.waitForFunction(()=>document.querySelector('#reply').value===''&&!document.querySelector('#confirmDialog').open);
 await page.click('#back');
 assert.equal(await failure.isVisible(),false,'the list has nothing to report');

 // A send that goes through closes the dialog, and the list shows no notice.
 release=await sendAndTryBack(idle,'这条会成功',null);
 release();
 await page.waitForFunction(job=>job in trackedJobs,String(posts.length).repeat(32));
 await page.waitForFunction(()=>!document.querySelector('#confirmDialog').open);
 await page.click('#back');
 assert.equal(await failure.isVisible(),false);

 // Leaving after a failure: the error was shown in the dialog, so the list does not repeat it,
 // and another session's box is not touched.
 release=await sendAndTryBack(idle,'给空闲会话的','任务内容为空或过长');
 release();
 await page.waitForSelector('#rewriteError:not(.hidden)');
 assert.equal(await page.locator('#rewriteError').innerText(),'发送失败：任务内容为空或过长');
 await page.click('#confirmBack');await page.click('#back');
 assert.equal(await failure.isVisible(),false,'the error was already shown in the dialog');
 await thread(other).click();
 assert.equal(await page.inputValue('#reply'),'');
 assert.equal(await page.locator('#composeError').isVisible(),false);

 assert.deepEqual(dialogs,[],'no browser dialogs');
 assert.deepEqual(errors,[]);
 console.log('PASS: a reply that fails says so in the dialog, which holds the text until the bridge answers');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
