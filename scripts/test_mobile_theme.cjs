const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Program Files/WindowsApps/OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0/app/resources/cua_node/bin/node_modules/playwright');
// The colour theme is chosen in Settings, applies at once, survives a reload and can follow the system.
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:800}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
 await page.route('**/*',async route=>{
 const path=new URL(route.request().url()).pathname;
 if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
 if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
 if(path==='/api/codex/projects')return route.fulfill({json:{projects:[{id:'p',name:'Project',threads:[{id:'11111111-1111-1111-1111-111111111111',title:'First',status:{type:'idle'}}]}]}});
 return route.fulfill({json:{}});
 });
 const theme=()=>page.evaluate(()=>document.documentElement.dataset.theme);
 const token=name=>page.evaluate(name=>getComputedStyle(document.documentElement).getPropertyValue(name).trim(),name);
 const metaColor=()=>page.locator('meta[name="theme-color"]').getAttribute('content');
 const pick=value=>page.locator(`#settingsDialog input[name="theme"][value="${value}"]`).check();
 const choose=async value=>{await page.click('#settingsButton');await pick(value);await page.click('#settingsClose');};

 await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 assert.equal(await theme(),'gemini-light','Gemini light is the default');
 assert.equal(await metaColor(),'#f0f4f9');
 assert.equal(await token('--accent'),'#0b57d0');

 await page.click('#settingsButton');await pick('gemini-dark');
 assert.equal(await page.locator('#settingsDialog').evaluate(e=>e.open),true,'the dialog stays open after a pick');
 assert.equal(await theme(),'gemini-dark','a choice applies at once');
 assert.equal(await metaColor(),'#1e1f20');
 assert.equal(await page.evaluate(()=>localStorage.getItem('workanywhere-theme')),'gemini-dark');
 await page.click('#settingsClose');
 await page.reload();await page.waitForSelector('.project summary');
 assert.equal(await theme(),'gemini-dark','the choice survives a reload');
 await page.click('#settingsButton');
 assert.equal(await page.locator('#settingsDialog input[value="gemini-dark"]').isChecked(),true);
 await page.click('#settingsClose');

 await page.emulateMedia({colorScheme:'dark'});
 await choose('auto');
 assert.equal(await theme(),'gemini-dark','auto follows a dark system');
 await page.emulateMedia({colorScheme:'light'});
 await page.waitForFunction(()=>document.documentElement.dataset.theme==='gemini-light');
 assert.equal(await page.evaluate(()=>localStorage.getItem('workanywhere-theme')),'auto');

 await choose('classic');
 assert.equal(await theme(),'classic');
 assert.equal(await token('--accent'),'#1e7150','classic keeps the original green');
 await page.emulateMedia({colorScheme:'dark'});await page.waitForTimeout(100);
 assert.equal(await theme(),'classic','a fixed theme ignores the system setting');

 await page.evaluate(()=>localStorage.setItem('workanywhere-theme','bogus'));
 await page.reload();await page.waitForSelector('.project summary');
 assert.equal(await theme(),'gemini-light','an unknown stored value falls back to the default');
 assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
