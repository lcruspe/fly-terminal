const { chromium, webkit } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.join(__dirname, '..', 'macos', 'gateway');
const engine = process.env.GATEWAY_TEST_WEBKIT ? webkit : chromium;

(async () => {
  const browser = await engine.launch(engine === chromium ? { headless: true, channel: 'chrome' } : { headless: true });
  try {
    for (const installed of [false, true]) {
      const page = await browser.newPage({ viewport: { width: 428, height: 926 }, isMobile: true, hasTouch: true });
      const errors = [];
      let polls = 0;
      page.on('pageerror', e => errors.push(e.message));
      await page.addInitScript(installed => Object.defineProperty(navigator, 'standalone', { value: installed }), installed);
      await page.route('https://gateway.test/**', route => {
        const url = new URL(route.request().url());
        if (url.pathname === '/gateway-control/preferences') return route.fulfill({ json: { ok: true, hidden: [], cpu_interval: 10, csrf: 'test' } });
        if (url.pathname === '/gateway-control/status') {
          polls++;
          return route.fulfill({ json: { ok: true, csrf: 'test', actions: {}, services: { terminal: 'up', native: 'up', fallback: 'up', roomaudio: 'up', roomaudio_source: 'up', yt: 'up', spruthub: 'up' }, openwrt: { reachable: true, connected: true, location: 'Нидерланды' } } });
        }
        if (url.pathname === '/gateway-control/cpu') return route.fulfill({ json: { ok: true, cpu: 20, logical_cpus: 10, sampled_at: Date.now()/1000, processes: [] } });
        if (url.pathname === '/auth/session') return route.fulfill({ json: { ok: true, is_admin: true, expires_at: 1893456000 } });
        if (url.pathname === '/network-map/healthz') return route.fulfill({ json: { ok: true } });
        const file = path.join(root, url.pathname === '/' ? 'admin.html' : url.pathname.replace('/auth/', '/'));
        return fs.existsSync(file) && fs.statSync(file).isFile() ? route.fulfill({ path: file }) : route.fulfill({ status: 404, body: '' });
      });
      await page.goto('https://gateway.test/');
      await page.locator('.session-menu-trigger').waitFor();
      await page.waitForFunction(() => document.querySelector('.router-status').textContent.includes('Нидерланды'));
      const flags = await page.evaluate(() => {
        const root = document.documentElement;
        const link = document.querySelector('.service-main');
        const touch = count => {
          const e = new Event('touchmove', { bubbles: true, cancelable: true });
          Object.defineProperty(e, 'touches', {value: Array(count).fill({})});
          return !link.dispatchEvent(e);
        };
        const canceled = (target, type) => !target.dispatchEvent(new Event(type, { bubbles: true, cancelable: true }));
        return {
          mode: root.dataset.gatewayApp || null,
          locked: document.querySelector('meta[name=viewport]').content.includes('user-scalable=no'),
          overscroll: getComputedStyle(root).overscrollBehaviorY,
          selection: getComputedStyle(link).userSelect,
          one: touch(1), two: touch(2), gesture: canceled(link, 'gesturestart'),
          context: canceled(link, 'contextmenu'),
          textContext: canceled(document.querySelector('.gateway-heading'), 'contextmenu')
        };
      });
      assert.equal(flags.mode, installed ? 'standalone' : null);
      for (const key of ['locked', 'two', 'gesture', 'context']) assert.equal(flags[key], installed, key);
      assert.equal(flags.one, false);
      assert.equal(flags.textContext, false);
      assert.equal(flags.overscroll, installed ? 'none' : 'auto');
      if (installed) {
        assert.equal(flags.selection, 'none');
        // Simulate landscape safe-area geometry without a physical notch.
        await page.setViewportSize({ width: 926, height: 428 });
        await page.evaluate(() => {
          const style = document.documentElement.style;
          for (const [side, value] of Object.entries({top: 24, right: 52, bottom: 21, left: 52}))
            style.setProperty('--gateway-inset-' + side, value + 'px');
        });
        const bounds = await page.evaluate(() => {
          const style = getComputedStyle(document.body);
          return [style.paddingLeft, style.paddingRight, style.paddingTop, style.paddingBottom].map(parseFloat);
        });
        assert.ok(bounds[0] >= 52 && bounds[1] >= 52 && bounds[2] >= 24 && bounds[3] >= 21);
        const assertSafe = async selector => {
          const rect = await page.locator(selector).boundingBox();
          assert.ok(rect && rect.x >= 51 && rect.y >= 23 && rect.x + rect.width <= 875 && rect.y + rect.height <= 408, JSON.stringify(rect));
        };
        await page.locator('.action-menu-trigger').first().click();
        await page.waitForFunction(() => document.querySelector('.service-actions:popover-open')?.dataset.positioned === 'true');
        await page.waitForTimeout(150);
        await assertSafe('.service-actions:popover-open');
        await page.locator('.session-menu-trigger').click();
        await page.waitForTimeout(150);
        await assertSafe('.session-menu:popover-open');
        await page.locator('#gatewayLcdToggle').click();
        await page.waitForTimeout(150);
        await assertSafe('#gatewayLcdDialog');
        await page.locator('[data-lcd=white]').click();
        assert.equal(await page.locator('meta[name=theme-color]').getAttribute('content'), '#ffffff');
        await page.locator('#gatewayLcdClose').click();
        await page.locator('[data-view-mode=table]').click();
        const previous = polls;
        await page.evaluate(() => {
          Object.defineProperty(document, 'hidden', { value: true, configurable: true });
          document.dispatchEvent(new Event('visibilitychange'));
          Object.defineProperty(document, 'hidden', { value: false, configurable: true });
          document.dispatchEvent(new Event('visibilitychange'));
        });
        for (let i = 0; i < 50 && polls === previous; i++) await page.waitForTimeout(50);
        assert.equal(polls, previous + 1);
        assert.equal(await page.locator('[data-dashboard]').getAttribute('data-view'), 'table');
        assert.equal(await page.locator('html').getAttribute('data-gateway-lcd'), 'white');
        await page.setViewportSize({ width: 428, height: 926 });
        await page.evaluate(() => {
          for (const side of ['top','right','bottom','left']) document.documentElement.style.removeProperty('--gateway-inset-' + side);
        });
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      }
      assert.deepEqual(errors, []);
      await page.close();
      console.log('PASS', installed ? 'standalone gestures / landscape / menus / resume' : 'normal Safari-like browser unchanged');
    }
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
