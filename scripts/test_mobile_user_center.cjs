// Check the optimized user center: profile/organization banner, four tabs,
// merged device/update panel and tucked low-frequency entries at wide and phone widths.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const workspace = fs.readFileSync('apps/mobile/index.html', 'utf8');
const base = 'https://workspace.test';
const tid = '22222222-2222-4222-8222-000000000001';

async function check(browser, width) {
  const mobile = width < 720, errors = [];
  const page = await browser.newPage({viewport:{width,height:860}, isMobile:mobile, hasTouch:mobile});
  page.setDefaultTimeout(12000);
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => {
    localStorage.setItem('workanywhere-provider','codex');
    window.EventSource = class extends EventTarget { close(){} };
  });
  await page.route('**/*', async route => {
    const {pathname} = new URL(route.request().url());
    if (pathname === '/') return route.fulfill({contentType:'text/html', body: workspace});
    const replies = {
      '/api/health': {ok:true,user:'alice'},
      '/api/auth/session': {remembered:true, username:'alice'},
      '/api/org': {org:'Mataria', self:'alice', self_name:'alice', members:[
        {id:'alice',name:'alice'},{id:'bob',name:'bob'},{id:'carol',name:'carol'},
        {id:'dave',name:'dave'},{id:'erin',name:'erin'},{id:'frank',name:'frank'}]},
      '/api/preferences': {user:'alice',revision:1,settings:{theme:'gemini-light',sendMode:'fast',runningSend:'queued',fastDelivery:'queue'}},
      '/api/machines': {machines:[{id:'217',label:'dev'}]},
      '/api/codex/models': {models:[{id:'gpt',name:'GPT',provider:'codex'}]},
      '/api/codex/projects': {provider:'multi',providers:[{id:'codex',name:'Codex',ready:true}],
        projects:[{id:'p',name:'Project',root:'/demo',provider:'codex',threads:[
          {id:tid,title:'Session',provider:'codex',model:'gpt',runtime_phase:'idle',updated_at:Date.now()/1000}]}]}
    };
    return route.fulfill({json: replies[pathname] || {}});
  });
  await page.goto(base + '/');
  await page.waitForSelector('details.project');
  await page.click('#settingsButton');
  await page.waitForSelector('#settingsDialog[open]');
  assert.equal(await page.textContent('#settingsTitle'), '用户中心');
  const tabs = await page.locator('.settings-nav [role=tab]').allTextContents();
  assert.deepEqual(tabs, ['常用','默认模型','外观','设备与更新']);
  assert(await page.locator('.settings-nav').evaluate(n => n.scrollWidth <= n.clientWidth + 1), 'tabs overflow at '+width);
  await page.waitForFunction(() => document.getElementById('accountBannerMeta').textContent.includes('Mataria'));
  assert.equal(await page.textContent('#accountBannerName'), 'alice');
  assert.match(await page.textContent('#accountBannerMeta'), /Mataria · 6 位成员/);
  assert.equal(await page.locator('.account-banner a[href="/org"]').count(), 1);
  assert.equal(await page.locator('.account-banner a[href="/meetings"]').count(), 1);
  assert.equal(await page.locator('#prefs-updates').count(), 0);
  await page.click('#tab-devices');
  assert(await page.locator('#prefs-devices').isVisible());
  assert(await page.locator('#updateMachine').isVisible());
  await page.click('#tab-general');
  assert.equal(await page.locator('#moreSettings #projectPinsSettings').count(), 1);
  assert.equal(await page.locator('#moreSettings #forwardSettings').count(), 1);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME_PATH, headless: true});
  try {
    for (const width of [1280, 390]) await check(browser, width);
    console.log('PASS user center banner, four tabs, merged updates and tucked entries at 1280/390');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exit(1); });
