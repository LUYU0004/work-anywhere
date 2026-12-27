// Organization hub and Team workspace: links, room list, room chat and create flow.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const orgHtml = fs.readFileSync('apps/mobile/org.html', 'utf8');
const orgJs = fs.readFileSync('apps/mobile/org.js', 'utf8');
const teamHtml = fs.readFileSync('apps/mobile/team.html', 'utf8');
const teamJs = fs.readFileSync('apps/mobile/team.js', 'utf8');
const roomId = 'a'.repeat(32);
const base = 'https://workspace.test';

async function check(browser, width) {
  const mobile = width < 720, errors = [], posts = [];
  const page = await browser.newPage({viewport: {width, height: 860}, isMobile: mobile, hasTouch: mobile});
  page.setDefaultTimeout(12000);
  page.on('pageerror', error => errors.push(error.message));
  let room = {id: roomId, title: '发布讨论', host: 'alice', members: ['alice', 'bob'], state: 'open',
    messages: [{user: 'alice', text: '先看接口', at: 1700000000}], draft: null, busy: false,
    standby: [], agent_status: {}, people: {alice: {name: 'Alice'}, bob: {name: 'Bob'}}};
  await page.route('**/*', async route => {
    const {pathname} = new URL(route.request().url());
    if (pathname === '/org') return route.fulfill({contentType: 'text/html', body: orgHtml});
    if (pathname === '/assets/org.js') return route.fulfill({contentType: 'text/javascript', body: orgJs});
    if (pathname === '/team') return route.fulfill({contentType: 'text/html', body: teamHtml});
    if (pathname === '/assets/team.js') return route.fulfill({contentType: 'text/javascript', body: teamJs});
    if (pathname === '/api/org') return route.fulfill({json: {org: 'Mataria', self: 'alice', self_name: 'Alice',
      members: [{id: 'alice', name: 'Alice'}, {id: 'bob', name: 'Bob'}], meetings: []}});
    if (pathname === '/api/team/work') return route.fulfill({json: {org: 'Mataria', user: 'alice', display_name: 'Alice',
      users: [{id: 'bob', name: 'Bob'}], items: [{kind: 'room', id: roomId, title: '发布讨论', host: 'alice',
        members: ['alice', 'bob'], state: 'open', created: 1700000000, message_count: 1,
        last_text: '先看接口', last_user: 'alice'}]}});
    if (pathname === `/api/team/work/rooms/${roomId}`) return route.fulfill({json: room});
    if (pathname === `/api/team/work/rooms/${roomId}/message` && route.request().method() === 'POST') {
      const body = JSON.parse(route.request().postData() || '{}');
      posts.push({path: pathname, body});
      room = {...room, messages: [...room.messages, {user: 'alice', text: body.text, at: 1700000001}]};
      return route.fulfill({json: {ok: true}});
    }
    if (pathname === `/api/team/work/rooms/${roomId}/assistant` || pathname === `/api/team/work/rooms/${roomId}/suggest`)
      return route.fulfill({json: {busy: false}});
    if (pathname === '/api/team/work/rooms' && route.request().method() === 'POST') {
      const body = JSON.parse(route.request().postData() || '{}');
      posts.push({path: pathname, body});
      return route.fulfill({json: {id: 'b'.repeat(32)}});
    }
    return route.fulfill({json: {}});
  });

  await page.goto(base + '/org');
  await page.waitForFunction(() => document.getElementById('orgName').textContent === 'Mataria');
  assert.equal(await page.locator('#teamEntries a').count(), 1);
  assert.match(await page.textContent('#teamSummary'), /1 个讨论室/);
  assert.equal(await page.locator('#teamEntries a').first().getAttribute('href'), '/team#room=' + roomId);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));

  await page.goto(base + '/team');
  await page.waitForFunction(() => document.getElementById('orgTitle').textContent === 'Mataria Team');
  await page.waitForSelector('#entries .entry');
  assert.match(await page.textContent('#entries'), /发布讨论/);
  await page.click('#entries .entry');
  await page.waitForSelector('#room:not([hidden])');
  assert.equal(await page.textContent('#roomTitle'), '发布讨论');
  assert.match(await page.textContent('#messages'), /先看接口/);
  await page.fill('#message', '我来补测试');
  await page.click('#composer button[type=submit]');
  await page.waitForFunction(() => document.getElementById('messages').textContent.includes('我来补测试'));
  assert.deepEqual(posts.at(-1), {path: `/api/team/work/rooms/${roomId}/message`, body: {text: '我来补测试'}});
  await page.click('#roomBack');
  await page.waitForSelector('#sidebar');
  await page.click('#roomsTab');
  await page.click('#createButton');
  await page.waitForSelector('#createDialog[open]');
  await page.fill('#roomName', '新讨论');
  await page.check('#members input[value=bob]');
  await page.click('#submitCreate');
  await page.waitForFunction(() => !document.getElementById('createDialog').open);
  assert.deepEqual(posts.at(-1), {path: '/api/team/work/rooms', body: {title: '新讨论', members: ['bob']}});
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME_PATH, headless: true});
  try {
    for (const width of [1280, 390]) await check(browser, width);
    console.log('PASS organization Team section, room chat, and room creation at 1280/390');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exit(1); });
