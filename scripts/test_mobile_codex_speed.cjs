const fs = require('node:fs');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME_PATH, headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 390, height: 844}});
    const tid = '00000000-0000-4000-8000-000000000001', posts = [], errors = [];
    let fastSupported = true;
    page.setDefaultTimeout(5000);
    page.on('pageerror', e => errors.push(e.message));
    await page.addInitScript(() => {
      window.EventSource = class extends EventTarget { close() {} };
      localStorage.setItem('workanywhere-provider', 'codex');
      localStorage.setItem('workanywhere-send-mode', 'fast');
    });
    await page.route('**/*', route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (path === '/') return route.fulfill({contentType: 'text/html', body: fs.readFileSync('apps/mobile/index.html','utf8')});
      if (path === '/assets/markdown-it.min.js') return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
      if (path.endsWith('/models')) return route.fulfill({json:{models:[
        {id:'default',name:'Codex 默认',provider:'codex'},
        {id:'model-a',name:'Model A',provider:'codex',...(fastSupported?{fast_tier:'priority'}:{})},
        {id:'plain',name:'Plain',provider:'codex'}
      ]}});
      if (path.endsWith('/projects')) return route.fulfill({json:{provider:'multi',providers:[{id:'codex',ready:true}],projects:[
        {id:'p',name:'Project',root:'/repo',provider:'codex',threads:[{id:tid,provider:'codex',title:'First',model:'model-a',status:{type:'idle'}}]}
      ]}});
      if (request.method()==='POST') {
        posts.push({path,body:request.postDataJSON()});
        return route.fulfill({status:409,json:{error:'测试已记录请求'}});
      }
      if(path.includes('/threads/')) return route.fulfill({json:{messages:[],next_cursor:null}});
      return route.fulfill({json:{}});
    });
    const open = async () => {
      await page.goto('http://workanywhere.test');
      await page.waitForFunction(() => projects.length && modelList?.length);
      await page.evaluate(id => {const found=findThread(id);return openThread(found.project,found.thread)}, tid);
    };
    await open();
    await page.click('#modelButton');
    const picker = page.locator('#threadSpeed');
    assert.equal(await picker.inputValue(),'');
    await picker.selectOption('fast');
    assert.match(await page.locator('#modelButtonLabel').textContent(),/Fast/);
    await page.keyboard.press('Escape');
    await page.fill('#reply','test fast');
    await page.click('#send');
    await page.waitForFunction(()=>!directBusy);
    assert.equal(posts.at(-1).body.speed,'fast');
    await open();
    await page.click('#modelButton');
    assert.equal(await picker.inputValue(),'fast');
    fs.mkdirSync('artifacts',{recursive:true});
    await page.screenshot({path:'artifacts/codex-fast-mobile.png',animations:'disabled'});
    await page.locator('#modelOptions [data-value="plain"]').click();
    await page.click('#modelButton');
    assert.equal(await picker.isVisible(),false);
    await page.keyboard.press('Escape');
    await page.click('#back');
    await page.click('#newButton');
    await page.selectOption('#newModel','model-a');
    await page.selectOption('#newSpeed','standard');
    await page.fill('#newTask','test standard');
    await page.click('#newReview');
    await page.waitForFunction(()=>!directBusy);
    assert.equal(posts.at(-1).path,'/api/codex/projects/p/threads');
    assert.equal(posts.at(-1).body.speed,'standard');
    await page.keyboard.press('Escape');
    await page.click('#quickModelButton');
    await page.locator('#quickModelOptions [data-value="model-a"]').click();
    await page.click('#quickModelButton');
    assert.equal(await page.inputValue('#quickSpeed'),'standard');
    await page.selectOption('#quickSpeed','fast');
    await page.keyboard.press('Escape');
    await page.fill('#quickReply','test quick');
    await page.click('#quickSend');
    await page.waitForFunction(()=>!quickChatBusy);
    assert.equal(posts.at(-1).path,'/api/codex/quick-chat');
    assert.equal(posts.at(-1).body.speed,'fast');
    await page.click('#quickModelButton');
    await page.selectOption('#quickSpeed','');
    await page.fill('#quickReply','use native speed again');
    await page.click('#quickSend');
    await page.waitForFunction(()=>!quickChatBusy);
    assert.equal(posts.at(-1).body.speed,undefined);
    await page.click('#quickModelButton');
    await page.selectOption('#quickSpeed','fast');
    fastSupported=false;
    await open();
    await page.click('#modelButton');
    assert.equal(await picker.isVisible(),false);
    await page.keyboard.press('Escape');
    await page.fill('#reply','old bridge');
    await page.click('#send');
    await page.waitForFunction(()=>!directBusy);
    assert.equal(posts.at(-1).body.speed,undefined);
    assert.deepEqual(errors,[]);
    console.log('PASS: Codex speed in replies, new tasks and quick chat, remembered choices and capability filtering');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
