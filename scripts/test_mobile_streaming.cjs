const fs = require('fs'), http = require('http'), assert = require('assert');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

(async () => {
  const threadId = '11111111-1111-1111-1111-111111111111';
  const snapThreadId = '22222222-2222-2222-2222-222222222222';
  const html = fs.readFileSync('apps/mobile/index.html', 'utf8');
  const md = fs.readFileSync('apps/mobile/vendor/markdown-it.min.js', 'utf8');
  const sseClients = new Map();
  let historyMessages = [{ id: 'u1', role: 'user', text: 'hello' }];

  const server = http.createServer((req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    if (url.pathname === '/') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      return res.end(html);
    }
    if (url.pathname === '/assets/markdown-it.min.js') {
      res.writeHead(200, { 'Content-Type': 'application/javascript; charset=utf-8' });
      return res.end(md);
    }
    if (url.pathname === '/api/codex/projects') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({
        provider: 'multi',
        device: '217',
        online: true,
        providers: [
          { id: 'claude', name: 'Claude Code', ready: true },
          { id: 'codex', name: 'Codex', ready: true },
          { id: 'gemini', name: 'Gemini', ready: true },
        ],
        projects: [{
          id: 'p1', provider: 'gemini', name: 'work-anywhere',
          threads: [
            { id: threadId, provider: 'gemini', title: 'Stream test', updated_at: 200, model: 'default', status: { type: 'active' } },
            { id: snapThreadId, provider: 'gemini', title: 'Snapshot test', updated_at: 100, model: 'default', status: { type: 'active' } },
          ],
        }],
      }));
    }
    if (url.pathname === '/api/codex/models') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ models: [{ id: 'default', name: 'Gemini 默认', provider: 'gemini' }] }));
    }
    if (url.pathname === '/api/codex/usage') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ usageByProvider: {} }));
    }
    if (url.pathname === '/api/codex/threads/' + threadId) {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ messages: historyMessages, next_cursor: null }));
    }
    if (url.pathname === '/api/codex/threads/' + snapThreadId) {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify({ messages: [{ id: 'u2', role: 'user', text: 'in progress' }], next_cursor: null }));
    }
    if (url.pathname === '/api/codex/events') {
      const tid = url.searchParams.get('thread') || '';
      res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', 'Connection': 'keep-alive' });
      res.write('event: ready\ndata: {}\n\n');
      if (tid === snapThreadId) {
        res.write('event: stream\ndata: ' + JSON.stringify({
          op: 'snapshot', thread_id: snapThreadId,
          messages: [{ id: 'snap-1', role: 'assistant', phase: '', text: 'Already streaming...', streaming: true }],
        }) + '\n\n');
      }
      sseClients.set(tid, res);
      req.on('close', () => { if (sseClients.get(tid) === res) sseClients.delete(tid); });
      return;
    }
    res.writeHead(404);
    res.end('{}');
  });

  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const port = server.address().port;
  const browser = await chromium.launch({ ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}), headless: true });

  function pushSSE(tid, event, payload) {
    const res = sseClients.get(tid);
    assert(res, 'missing SSE client for ' + tid);
    res.write(`event: ${event}\ndata: ${JSON.stringify(payload)}\n\n`);
  }

  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true });
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.addInitScript(() => localStorage.setItem('workanywhere-provider', 'gemini'));

    await page.goto(`http://127.0.0.1:${port}/`);
    await page.locator('.project summary').click();
    await page.locator('.project .thread').filter({ hasText: 'Stream test' }).click();
    await page.waitForFunction(() => document.querySelectorAll('#messages .bubble').length === 1);
    // Wait for SSE client connection for threadId.
    const start = Date.now();
    while (!sseClients.has(threadId) && Date.now() - start < 3000) await new Promise(r => setTimeout(r, 20));
    assert(sseClients.has(threadId), 'SSE did not connect for thread');

    // Add a live status placeholder to verify it clears on first delta.
    await page.evaluate(() => {
      const n = bubble('system', '正在送达 Gemini…', $('live'));
      n.dataset.liveStatus = '1';
    });

    // Stream token deltas progressively and verify in-place DOM updates.
    pushSSE(threadId, 'stream', { op: 'delta', thread_id: threadId, id: 'job1:step:2', role: 'assistant', phase: '', delta: '第一段' });
    await page.waitForFunction(() => {
      const n = document.querySelector('[data-message-id="job1:step:2"]');
      return n && n.classList.contains('streaming') && n.querySelector('.message-body').textContent.includes('第一段');
    });
    assert.equal(await page.locator('#live [data-live-status="1"]').count(), 0, 'live status should clear on stream');

    // Tag the DOM element to ensure subsequent deltas mutate it in-place rather than replacing it.
    await page.evaluate(() => { document.querySelector('[data-message-id="job1:step:2"]')._sameNodeMarker = 'kept'; });
    pushSSE(threadId, 'stream', { op: 'delta', thread_id: threadId, id: 'job1:step:2', role: 'assistant', phase: '', delta: '，继续**流式输出**' });
    await page.waitForFunction(() => {
      const n = document.querySelector('[data-message-id="job1:step:2"]');
      return n && n.querySelector('strong')?.textContent === '流式输出';
    });
    assert.equal(await page.evaluate(() => document.querySelector('[data-message-id="job1:step:2"]')._sameNodeMarker), 'kept', 'streaming bubble should update in-place');

    // Finish stream: removes .streaming, attaches copy button.
    pushSSE(threadId, 'stream', { op: 'done', thread_id: threadId, id: 'job1:step:2', final_id: 'job1:step:2', phase: 'final_answer', text: '第一段，继续**流式输出**' });
    await page.waitForFunction(() => {
      const n = document.querySelector('[data-message-id="job1:step:2"]');
      return n && !n.classList.contains('streaming') && !!n.querySelector('.copy-message');
    });

    // Reconcile when native history arrives with a different native ID (e.g., Codex rollout line ID): zero duplicates!
    historyMessages = [
      { id: 'u1', role: 'user', text: 'hello' },
      { id: 'native-rollout:line:42', role: 'assistant', phase: 'final_answer', text: '第一段，继续**流式输出**' },
      { id: 'job1:end', role: 'system', phase: 'turn_completed', text: '本轮已完成' },
    ];
    pushSSE(threadId, 'changes', { history: true });
    await page.waitForFunction(() => !!document.querySelector('[data-message-id="native-rollout:line:42"]'));
    assert.equal(await page.locator('#messages .bubble.assistant').count(), 1, 'reconciled history must not duplicate streamed bubble');
    assert.equal(await page.evaluate(() => document.querySelector('[data-message-id="native-rollout:line:42"]')._sameNodeMarker), 'kept', 'reconciliation should rebind existing bubble in-place');

    // Open second thread mid-stream and verify snapshot catchup works immediately.
    await page.locator('#back').click();
    await page.locator('.project .thread').filter({ hasText: 'Snapshot test' }).click();
    await page.waitForFunction(() => {
      const n = document.querySelector('[data-message-id="snap-1"]');
      return n && n.classList.contains('streaming') && n._rawText === 'Already streaming...';
    });

    assert.deepEqual(errors, []);
    console.log('PASS: live SSE delta streaming, in-place markdown updates, status clearing, done copy button, zero-duplicate native reconciliation, reconnect snapshot');
  } finally {
    await browser.close();
    for (const res of sseClients.values()) res.end();
    server.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
