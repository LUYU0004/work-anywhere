// Cross-device convergence for account-level settings that older account records lack,
// plus live refresh of the open "默认模型" tab when another device changes a default.
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

(async () => {
  const child = spawn(process.env.PYTHON || 'python3', ['-u', 'scripts/test_user_preferences.py', '--browser-fixture'], {stdio: ['pipe', 'pipe', 'pipe']});
  let stderr = '', browser;
  const contexts = [], errors = [];
  child.stderr.on('data', d => { stderr += d; });
  const waiting = [], received = [];
  readline.createInterface({input: child.stdout}).on('line', line => {
    const data = JSON.parse(line);
    if (waiting.length) waiting.shift()(data);
    else received.push(data);
  });
  const next = () => received.length ? Promise.resolve(received.shift()) : new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(stderr || 'fixture timeout')), 15000);
    waiting.push(data => { clearTimeout(timer); resolve(data); });
  });
  const command = body => { const r = next(); child.stdin.write(JSON.stringify(body) + '\n'); return r; };

  try {
    const fixture = await next();
    const base = 'http://127.0.0.1:' + fixture.port;
    browser = await chromium.launch({executablePath: process.env.CHROME_PATH || undefined, headless: true});
    const machines = [{id: '217', label: 'Linux 217'}, {id: '218', label: 'Desktop 218'}];
    const projects = machine => ({
      provider: 'multi', device: machine, machines, machine,
      providers: [{id: 'codex', name: 'Codex', ready: true}, {id: 'gemini', name: 'Gemini', ready: true}, {id: 'claude', name: 'Claude Code', ready: true}],
      projects: [],
    });
    const models = {models: [
      {provider: 'codex', id: 'codex-test', name: 'Codex Test', reasoning_efforts: ['low', 'medium', 'high'], default_effort: 'medium'},
      {provider: 'claude', id: 'claude-test', name: 'Claude Test'},
      {provider: 'gemini', id: 'gemini-test', name: 'Gemini Test'},
    ]};

    // An account record saved before optional settings were synced: base keys only.
    const seedCtx = await browser.newContext();
    contexts.push(seedCtx);
    await seedCtx.addCookies([{name: 'lab-session', value: fixture.sessions.jontyhuang, domain: '127.0.0.1', path: '/'}]);
    const seeded = await seedCtx.request.post(base + '/api/preferences', {
      headers: {Origin: base},
      data: {settings: {theme: 'classic', sendMode: 'fast', runningSend: 'steer', fastDelivery: 'queue', uiLanguage: 'zh-CN'}},
    });
    assert.equal(seeded.status(), 200);

    async function openDevice({legacy = {}} = {}) {
      const context = await browser.newContext({viewport: {width: 1280, height: 900}});
      contexts.push(context);
      await context.addCookies([{name: 'lab-session', value: fixture.sessions.jontyhuang, domain: '127.0.0.1', path: '/'}]);
      const page = await context.newPage();
      page.setDefaultTimeout(8000);
      page.on('pageerror', e => errors.push(e.message));
      await page.addInitScript(seed => {
        window.EventSource = class extends EventTarget { close() {} };
        if (!sessionStorage.getItem('pc-seeded')) {
          for (const [k, v] of Object.entries(seed)) localStorage.setItem(k, v);
          sessionStorage.setItem('pc-seeded', '1');
        }
      }, {'workanywhere-machines': JSON.stringify(machines), 'workanywhere-machine': '217', ...legacy});
      await page.route('**/api/codex/**', async route => {
        const url = new URL(route.request().url());
        const m = url.searchParams.get('machine') || '217';
        if (url.pathname === '/api/codex/projects') return route.fulfill({json: projects(m)});
        if (url.pathname === '/api/codex/models') return route.fulfill({json: models});
        return route.fulfill({json: {}});
      });
      await page.goto(base);
      await saved(page);
      await page.waitForSelector('#providerSwitch button[data-provider="claude"]');
      return {context, page};
    }
    async function saved(page) {
      await page.waitForFunction(() => !!accountPreferencesUser && !preferenceBusy && !Object.keys(pendingPreferences).length);
    }
    const store = async () => (await command({op: 'reload-store'})).jontyhuang.settings;

    // 1. A fresh device must not invent optional values on a legacy account record.
    const fresh = await openDevice();
    await new Promise(r => setTimeout(r, 300));
    let persisted = await store();
    assert.equal(persisted.providerMode, undefined, 'fresh device leaves missing providerMode alone');
    assert.equal(persisted.defaultPermission, undefined, 'fresh device leaves missing defaultPermission alone');
    assert.equal(await fresh.page.locator('#providerModeOptions input[value="single"]').isChecked(), true, 'fresh device stays single');

    // 2. A device carrying a legacy local choice publishes it once; the fresh device converges.
    const legacy = await openDevice({legacy: {
      'workanywhere-cli-providers-mode': 'multi',
      'workanywhere-cli-providers': '["claude","codex"]',
      'workanywhere-permissions': '{"default":"ask"}',
    }});
    await legacy.page.waitForFunction(() => accountPreferences?.providerMode === 'multi' && accountPreferences?.defaultPermission === 'ask');
    await saved(legacy.page);
    await fresh.page.evaluate(() => syncAccountPreferences());
    await fresh.page.waitForFunction(() => accountPreferences?.providerMode === 'multi' && accountPreferences?.defaultPermission === 'ask');
    persisted = await store();
    assert.equal(persisted.providerMode, 'multi', 'legacy sidebar mode is backfilled to the account');
    assert.equal(persisted.defaultPermission, 'ask', 'legacy default permission is backfilled to the account');
    await fresh.page.click('#settingsButton');
    assert.equal(await fresh.page.locator('#providerModeOptions input[value="multi"]').isChecked(), true, 'fresh device UI adopts synced sidebar mode');
    await fresh.page.click('#settingsClose');
    // Reload keeps the converged account values.
    await legacy.page.reload();
    await saved(legacy.page);
    assert.equal(await legacy.page.evaluate(() => accountPreferences?.providerMode), 'multi');
    assert.equal(await legacy.page.evaluate(() => accountPreferences?.defaultPermission), 'ask');

    // 3. An open "默认模型" tab refreshes when another device changes a default model.
    await fresh.page.click('#settingsButton');
    await fresh.page.click('#tab-models');
    const freshSelect = fresh.page.locator('#modelDefaultRows select[data-tool="codex"]');
    await freshSelect.waitFor();
    assert.equal(await freshSelect.inputValue(), '');
    const modelSelect = legacy.page.locator('#modelDefaultRows select[data-tool="codex"]');
    if (!await legacy.page.locator('#settingsDialog').evaluate(el => el.open)) await legacy.page.click('#settingsButton');
    await legacy.page.click('#tab-models');
    await modelSelect.waitFor();
    await modelSelect.selectOption('codex-test');
    await saved(legacy.page);
    await fresh.page.evaluate(() => syncAccountPreferences());
    await fresh.page.waitForFunction(() => accountPreferences?.['model:codex:217'] === 'codex-test');
    await fresh.page.waitForFunction(() => document.querySelector('#modelDefaultRows select[data-tool="codex"]')?.value === 'codex-test');
    assert.equal(await freshSelect.inputValue(), 'codex-test', 'open default-model tab shows the synced default');

    assert.deepEqual(errors, []);
    console.log('PASS: legacy optional preferences converge across devices and the open default-model tab refreshes on sync');
  } finally {
    for (const ctx of contexts) await ctx.close();
    if (browser) await browser.close();
    if (child.exitCode === null) {
      const stopped = new Promise(resolve => child.once('exit', resolve));
      child.stdin.end('{"op":"stop"}\n');
      await stopped;
    }
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
