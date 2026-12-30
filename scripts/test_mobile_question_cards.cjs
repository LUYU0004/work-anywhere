const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// 提问卡片: a turn waiting on a question (Gemini ask_question, Claude AskUserQuestion, Codex request_user_input) shows a
// card with its choices, an optional free-text answer, 提交回答 / 跳过, and answers the bridge at
// /threads/<id>/questions/<qid>. Answered elsewhere or over, the card gives way to a short note.
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 const errors=[],posts=[];
 const waiting='11111111-1111-1111-1111-111111111111',idle='22222222-2222-2222-2222-222222222222',multi='33333333-3333-3333-3333-333333333333';
 const thread=(id,title,extra={})=>({id,title,provider:'claude',model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:300,...extra});
 const providers=[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}];
 const listing=()=>({provider:'multi',device:'217',providers,projects:[
  {id:'claude-notes',name:'notes',provider:'claude',root:'/home/u/notes',threads:[
   thread(waiting,'等回答的会话',{status:{type:'active'},runtime_phase:'running',questions_pending:1,question_at:300}),
   thread(multi,'多选的会话',{status:{type:'active'},runtime_phase:'running',questions_pending:1,question_at:300}),
   thread(idle,'普通会话')]}]});
 let questionReply=null;
 const single={id:'q-1',kind:'gemini',title:'Gemini 想问你',message:'The agent has a question.',status:'pending',
  questions:[{id:'q1',title:'搭建哪部分？',header:'',multi:false,options:[{value:'1',label:'本机环境',description:''},{value:'2',label:'远端沙箱',description:'下面用'}],other:true,other_label:'Other'}]};
 const several={id:'q-2',kind:'claude',title:'Claude 想问你',message:'',status:'pending',
  questions:[{id:'q1',title:'要启用哪些？',header:'Features',multi:true,options:[{value:'Alpha',label:'Alpha',description:'第一项'},{value:'Beta',label:'Beta',description:''}],other:true},
             {id:'q2',title:'备注？',header:'Note',multi:false,options:[],other:true}]};
 const history=()=>({[waiting]:[{id:'u1',role:'user',text:'帮我搭建'},{id:'question:q-1',role:'question',text:single.title,question:single}],
  [multi]:[{id:'u2',role:'user',text:'配置'},{id:'question:q-2',role:'question',text:several.title,question:several}],
  [idle]:[{id:'a1',role:'assistant',text:'上一轮的回复'}]});
 const openPage=async(width=1280)=>{
  const page=await browser.newPage({viewport:{width,height:900}});page.setDefaultTimeout(5000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}};localStorage.setItem('workanywhere-provider','claude');localStorage.setItem('workanywhere-send-mode','fast')});
  await page.route('**/*',async route=>{
   const request=route.request(),path=new URL(request.url()).pathname;
   if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   if(path==='/api/codex/projects')return route.fulfill({json:listing()});
   if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'default',name:'默认',provider:'claude'}]}});
   if(request.method()==='POST'){
    const body=JSON.parse(request.postData()||'null');posts.push({path,body});
    if(path.includes('/questions/')){
     if(questionReply)return route.fulfill(questionReply);
     return route.fulfill({json:{question:{id:path.split('/').pop(),status:'answered'}}});
    }
    return route.fulfill({status:202,json:{job_id:String(posts.length).padStart(32,'0'),thread_id:path.split('/')[4],status:'waiting'}});
   }
   if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:history()[path.split('/')[4]]||[],next_cursor:null}});
   if(path.startsWith('/api/codex/jobs/'))return route.fulfill({json:{status:'running'}});
   return route.fulfill({json:{}});
  });
  await page.goto('http://workanywhere.test/');await page.waitForFunction(()=>projects.length>0);
  return page;
 };
 const open=(page,id)=>page.evaluate(id=>{const found=findThread(id);return openThread(found.project,found.thread)},id);
 const frames=page=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));

 // The list says a session waits for an answer.
 let page=await openPage();
 await page.locator('.project > summary').first().click();
 assert.equal(await page.locator(`#projects .project .thread[data-thread-id="${waiting}"] .task-label`).innerText(),'等你回答');

 // A single-choice question: the card shows the question, its options and a free-text answer, and posts the value.
 await open(page,waiting);await page.waitForSelector('.question-card');
 assert.deepEqual(await page.locator('.question-card').evaluate(c=>({title:c.querySelector('.question-card-title').textContent,
  message:c.querySelector('.question-card-message').textContent,legend:c.querySelector('legend').textContent,
  options:[...c.querySelectorAll('.question-option')].map(o=>o.textContent),placeholder:c.querySelector('textarea').placeholder,
  buttons:[...c.querySelectorAll('button')].map(b=>b.textContent)})),
  {title:'Gemini 想问你',message:'The agent has a question.',legend:'搭建哪部分？',options:['本机环境','远端沙箱下面用'],placeholder:'Other',buttons:['跳过','提交回答']});
 assert.equal(await page.locator('.question-card .question-option input[type="radio"]').count(),2);
 await page.screenshot({path:'/tmp/wa-question-1280.png'});
 // Nothing picked yet: the form says what is missing and posts nothing.
 await page.click('.question-card button[type="submit"]');
 assert.equal(await page.locator('.question-card .question-feedback').innerText(),'请为每个问题选择或填写回答');
 assert.equal(posts.length,0);
 await page.locator('.question-card .question-option input').nth(1).check();
 await page.click('.question-card button[type="submit"]');
 await page.waitForFunction(()=>document.querySelector('.question-card .question-feedback').textContent.startsWith('回答已提交'));
 assert.deepEqual(posts.at(-1),{path:`/api/codex/threads/${waiting}/questions/q-1`,body:{answers:{q1:['2']}}});
 assert.equal(await page.locator('.question-card .question-actions').isVisible(),false,'actions go once answered');
 await page.close();

 // Several questions: checkboxes pick many, free text rides along, and 跳过 sends skip.
 page=await openPage(390);
 await open(page,multi);await page.waitForSelector('.question-card');
 assert.equal(await page.locator('.question-card .question-option input[type="checkbox"]').count(),2);
 assert.equal(await page.locator('.question-card fieldset').count(),2);
 assert.equal(await page.locator('.question-card').evaluate(c=>c.scrollWidth<=c.clientWidth+1),true,'fits at 390');
 await page.screenshot({path:'/tmp/wa-question-390.png'});
 await page.locator('.question-card .question-option input').nth(0).check();
 await page.locator('.question-card .question-option input').nth(1).check();
 const areas=page.locator('.question-card textarea');
 await areas.nth(0).fill('再加一个');
 await areas.nth(1).fill('没有备注');
 await page.click('.question-card button[type="submit"]');
 await page.waitForFunction(()=>document.querySelector('.question-card .question-feedback').textContent.startsWith('回答已提交'));
 assert.deepEqual(posts.at(-1),{path:`/api/codex/threads/${multi}/questions/q-2`,body:{answers:{q1:['Alpha','Beta','再加一个'],q2:['没有备注']}}});
 await page.close();

 // 跳过 sends skip; an answer that comes too late says so and the card gives way to a short note.
 page=await openPage();
 await open(page,waiting);await page.waitForSelector('.question-card');
 await page.click('.question-card button[data-busy], .question-card .question-actions button.secondary');
 await page.waitForFunction(()=>document.querySelector('.question-card .question-feedback').textContent.startsWith('已跳过'));
 assert.deepEqual(posts.at(-1),{path:`/api/codex/threads/${waiting}/questions/q-1`,body:{skip:true}});
 await page.close();

 page=await openPage();
 await open(page,waiting);await page.waitForSelector('.question-card');
 questionReply={status:409,json:{error:'这个问题已经回答过，或者这一轮已经结束'}};
 await page.locator('.question-card .question-option input').nth(0).check();
 await page.click('.question-card button[type="submit"]');
 await page.waitForFunction(()=>!document.querySelector('.question-card')&&document.querySelector('[data-message-id="question:q-1"]').textContent.includes('已经回答过'));
 await page.close();
 questionReply=null;

 // Not waiting (no questions_pending in the list): the card's controls stay disabled until the list says so.
 page=await openPage();
 await page.evaluate(()=>{const t=findThread('33333333-3333-3333-3333-333333333333').thread;t.questions_pending=0;});
 await page.evaluate(()=>{syncQuestionCards()});
 await open(page,multi);await page.waitForSelector('.question-card');await frames(page);
 assert.equal(await page.locator('.question-card input').first().isDisabled(),true,'controls wait for the list to say the session waits');
 await page.close();

 assert.deepEqual(errors,[]);
 console.log('PASS: 提问卡片 for a waiting turn — choices, free text, 提交回答 / 跳过 posting to /questions/<id>, multi-select and several questions, 409 explained, 390/1280');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
