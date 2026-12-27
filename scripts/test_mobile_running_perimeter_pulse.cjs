const fs = require('fs'), assert = require('assert');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

// Verifies that while a coding agent is running, the reply composer pulses
// independently of its text, the output pane perimeter stays still, and the
// pulse stops when waiting/idle/approval-blocked, respecting reduced motion.
(async () => {
  const browser = await chromium.launch({
    ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}),
    headless: true,
  });
  try {
    const errors = [];
    const runningId = '11111111-1111-1111-1111-111111111111';
    const idleId = '22222222-2222-2222-2222-222222222222';
    let phase = 'running';
    let pending = 0;

    const providers = [
      { id: 'codex', name: 'Codex', ready: true },
      { id: 'claude', name: 'Claude Code', ready: true },
      { id: 'gemini', name: 'Gemini', ready: true },
    ];
    const listing = () => ({
      provider: 'multi',
      device: '217',
      providers,
      projects: [{
        id: 'codex-wa',
        name: 'work-anywhere',
        provider: 'codex',
        root: '/home/u/wa',
        threads: [
          {
            id: runningId,
            title: '正在运行的开发任务',
            provider: 'codex',
            model: 'gpt-5.4',
            status: { type: phase === 'idle' ? 'idle' : 'active' },
            runtime_phase: phase,
            queued_count: 0,
            updated_at: 300,
            ...(pending ? { approvals_pending: pending, approval_at: 1000 } : {}),
          },
          {
            id: idleId,
            title: '已完成的任务',
            provider: 'codex',
            model: 'gpt-5.4',
            status: { type: 'idle' },
            runtime_phase: 'idle',
            queued_count: 0,
            updated_at: 200,
          },
        ],
      }],
    });

    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    page.setDefaultTimeout(5000);
    page.on('pageerror', e => errors.push(e.message));
    await page.addInitScript(() => {
      window.EventSource = class extends EventTarget { close() {} };
      localStorage.setItem('workanywhere-provider', 'codex');
      localStorage.setItem('workanywhere-theme', 'gemini-light');
    });
    await page.route('**/*', async route => {
      const path = new URL(route.request().url()).pathname;
      if (path === '/') return route.fulfill({ contentType: 'text/html', body: fs.readFileSync('apps/mobile/index.html', 'utf8') });
      if (path === '/assets/markdown-it.min.js') return route.fulfill({ contentType: 'application/javascript', body: fs.readFileSync('apps/mobile/vendor/markdown-it.min.js', 'utf8') });
      if (path === '/api/codex/projects') return route.fulfill({ json: listing() });
      if (path.startsWith('/api/codex/threads/')) {
        return route.fulfill({
          json: {
            messages: [
              { id: 'u1', role: 'user', text: '帮我检查一下代码并跑测试', timestamp: 1700000000 },
              { id: 'a1', role: 'assistant', text: '正在执行测试套件并核对结果…', timestamp: 1700000005 },
            ],
            next_cursor: null,
          },
        });
      }
      return route.fulfill({ json: {} });
    });

    await page.goto('http://workanywhere.test/');
    await page.waitForFunction(() => projects.length > 0);
    const frames = () => page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
    const refresh = async () => { await page.evaluate(() => loadProjects(true)); await frames(); };

    const runningRow = page.locator(`#runningTasks .thread[data-thread-id="${runningId}"]`);
    if (!await runningRow.isVisible()) await page.locator('.project > summary').click();
    await runningRow.click();
    await page.waitForFunction(() => document.getElementById('primaryPane').classList.contains('executing'));
    await frames();

    const readPulse = () => page.evaluate(() => {
      const pane = document.getElementById('primaryPane');
      const composer = document.querySelector('#composerWrap > .composer');
      const reply = document.getElementById('reply');
      const send = document.getElementById('send');
      const paneAfter = getComputedStyle(pane, '::after');
      const compAfter = getComputedStyle(composer, '::after');
      return {
        executing: pane.classList.contains('executing'),
        paneAnim: paneAfter.animationName,
        paneShadow: paneAfter.boxShadow,
        paneContent: paneAfter.content,
        panePointer: paneAfter.pointerEvents,
        compPosition: getComputedStyle(composer).position,
        compOpacity: getComputedStyle(composer).opacity,
        compAnim: compAfter.animationName,
        compShadow: compAfter.boxShadow,
        compPointer: compAfter.pointerEvents,
        compContent: compAfter.content,
        replyAnims: reply.getAnimations().length,
        sendAnims: send.getAnimations().length,
      };
    });

    // Running state: the reply composer pulses, the output panes have no running overlay.
    const active = await readPulse();
    assert.equal(active.executing, true);
    assert.equal(active.paneAnim, 'none');
    assert.equal(active.paneShadow, 'none');
    assert.equal(active.paneContent, 'none');
    assert.equal(active.compOpacity, '1');
    assert.equal(active.compAnim, 'running-perimeter-pulse');
    assert.notEqual(active.compShadow, 'none');
    assert.equal(active.compPointer, 'none');
    assert.notEqual(active.compContent, 'none');
    assert.equal(active.replyAnims, 0, 'reply textarea stays still');
    assert.equal(active.sendAnims, 0, 'send button stays still');

    // Theme check: every supported theme yields a visible composer pulse and no pane animation.
    for (const theme of ['gemini-light', 'gemini-dark', 'classic', 'orange']) {
      await page.evaluate(t => document.documentElement.setAttribute('data-theme', t), theme);
      await frames();
      const themed = await readPulse();
      assert.equal(themed.compAnim, 'running-perimeter-pulse', `theme ${theme} composer pulses`);
      assert.notEqual(themed.compShadow, 'none', `theme ${theme} composer has shadow`);
      assert.equal(themed.paneAnim, 'none', `theme ${theme} pane stays still`);
      assert.equal(themed.paneShadow, 'none', `theme ${theme} pane has no border`);
    }

    // Reduced motion: composer animation stops, static composer glow stays visible, panes stay clean.
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await frames();
    const reduced = await readPulse();
    assert.equal(reduced.paneAnim, 'none');
    assert.equal(reduced.paneShadow, 'none');
    assert.equal(reduced.compAnim, 'none');
    assert.notEqual(reduced.compShadow, 'none');
    await page.emulateMedia({ reducedMotion: 'no-preference' });

    // Waiting for approval pauses composer pulse.
    pending = 1;
    await refresh();
    const blocked = await readPulse();
    assert.equal(blocked.executing, false);
    assert.equal(blocked.compAnim, 'none');
    assert.equal(blocked.compContent, 'none');

    // Resuming turns pulse back on.
    pending = 0;
    await refresh();
    const resumed = await readPulse();
    assert.equal(resumed.executing, true);
    assert.equal(resumed.compAnim, 'running-perimeter-pulse');

    // Waiting runtime_phase stops pulse.
    phase = 'waiting';
    await refresh();
    assert.equal((await readPulse()).executing, false);

    // Idle stops pulse cleanly.
    phase = 'idle';
    await refresh();
    const stopped = await readPulse();
    assert.equal(stopped.executing, false);
    assert.equal(stopped.compAnim, 'none');

    // Mobile viewport check when running again.
    phase = 'running';
    await page.setViewportSize({ width: 390, height: 844 });
    await refresh();
    const mobile = await readPulse();
    assert.equal(mobile.executing, true);
    assert.equal(mobile.paneAnim, 'none');
    assert.equal(mobile.compAnim, 'running-perimeter-pulse');

    assert.deepEqual(errors, []);
    console.log('PASS: running coding agent pulses the reply composer only across themes, mobile, reduced-motion, and state transitions');
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
