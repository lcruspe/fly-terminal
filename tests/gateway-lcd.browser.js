const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const root = path.join(__dirname,'..','macos','gateway');
const presets = [
  ['olive','light','rgb(198, 213, 154)'],
  ['silver','light','rgb(211, 220, 226)'],
  ['sand','light','rgb(238, 215, 163)'],
  ['phosphor','dark','rgb(17, 39, 24)'],
  ['amber','dark','rgb(37, 23, 13)'],
  ['blue','dark','rgb(16, 29, 53)'],
  ['white','light','rgb(255, 255, 255)'],
  ['black','dark','rgb(0, 0, 0)']
];
(async () => {
  const browser = await chromium.launch({headless:true,channel:'chrome'});
  const assertToolbar = async page => {
    const metrics = await page.evaluate(() => {
      const toolbar = document.querySelector('.catalog-toolbar').getBoundingClientRect();
      const rects = [...document.querySelectorAll('.catalog-toolbar .view-switch button,.catalog-toolbar > .theme-toggle,.catalog-toolbar > .session-actions > .session-menu-trigger')].map(e=>e.getBoundingClientRect());
      return {count:rects.length, row:Math.max(...rects.map(r=>r.top+r.height/2))-Math.min(...rects.map(r=>r.top+r.height/2)),
        contained:rects.every(r=>r.left>=toolbar.left-1 && r.right<=toolbar.right+1 && r.width>0),
        overlaps:rects.some((r,i)=>i>0 && rects[i-1].right>r.left+1)};
    });
    assert.equal(metrics.count,7);
    assert.ok(metrics.row<=2,'Toolbar controls wrap or are misaligned: '+JSON.stringify(metrics));
    assert.equal(metrics.contained,true);
    assert.equal(metrics.overlaps,false);
  };
  try {
    for (const viewport of [{width:1280,height:850},{width:428,height:926},{width:320,height:568}]) {
      const page = await browser.newPage({viewport});
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      await page.route('https://gateway.test/**', route => {
        const url = new URL(route.request().url());
        if (url.pathname === '/gateway-control/preferences') return route.fulfill({json:{ok:true,hidden:[],csrf:'test'}});
        if (url.pathname === '/gateway-control/status') return route.fulfill({json:{ok:true,csrf:'test',actions:{},services:{terminal:'up',native:'up',fallback:'down',roomaudio:'up',yt:'up',spruthub:'up'},openwrt:{reachable:true,connected:false}}});
        if (url.pathname === '/auth/session') return route.fulfill({json:{ok:true,is_admin:true,expires_at:1893456000}});
        if (url.pathname === '/network-map/healthz') return route.fulfill({json:{ok:true}});
        const file = path.join(root, url.pathname === '/' ? 'admin.html' : url.pathname.replace('/auth/','/'));
        if (fs.existsSync(file) && fs.statSync(file).isFile()) return route.fulfill({path:file});
        return route.fulfill({status:404,body:''});
      });
      await page.goto('https://gateway.test/');
      await page.waitForFunction(() => !document.querySelector('#gatewayTileSettings').disabled);
      await page.locator('.session-menu-trigger').waitFor();
      await assertToolbar(page);
      await page.locator('#gatewayThemeToggle').click();
      await assertToolbar(page);
      await page.locator('#gatewayStyleToggle').click();
      await assertToolbar(page);
      await page.locator('#gatewayThemeToggle').click();
      await assertToolbar(page);
      await page.locator('#gatewayThemeToggle').click();
      if (process.env.LCD_SCREENSHOTS && viewport.width === 428) { await page.locator('#gatewayThemeToggle').click(); await page.getByRole('button',{name:'Таблица',exact:true}).click(); await page.screenshot({path:'/tmp/gateway-retro-toolbar.png'}); await page.getByRole('button',{name:'Плитки',exact:true}).click(); await page.locator('#gatewayThemeToggle').click(); }
      assert.equal(await page.locator('html').getAttribute('data-gateway-theme'),'light');
      assert.equal(await page.locator('html').getAttribute('data-gateway-style'),'retro');
      for (const [id,mode,color] of presets) {
        await page.locator('#gatewayLcdToggle').click();
        await page.locator('[data-lcd="'+id+'"]').click();
        assert.equal(await page.locator('[data-lcd="'+id+'"]').getAttribute('aria-pressed'),'true');
        await page.locator('#gatewayLcdClose').click();
        assert.equal(await page.locator('html').getAttribute('data-gateway-lcd'),id);
        assert.equal(await page.locator('html').getAttribute('data-gateway-theme'),mode);
        assert.equal(await page.locator('html').getAttribute('data-gateway-style'),'lcd');
        const actual = await page.evaluate(async () => {
          await document.fonts.ready;
          const body = getComputedStyle(document.body);
          return {background:body.backgroundColor,texture:body.backgroundImage,size:body.backgroundSize,scheme:getComputedStyle(document.documentElement).colorScheme,
            menuColor:getComputedStyle(document.querySelector('.action-menu-trigger .menu-icon')).color,
            ink:getComputedStyle(document.querySelector('.action-menu-trigger')).color,
            font:[...document.fonts].some(f=>f.family.includes('Gateway Pixelify') && f.status==='loaded'),
            overflow:document.documentElement.scrollWidth > innerWidth,
            cards:[...document.querySelectorAll('article.service')].filter(e=>e.offsetWidth>0).length};
        });
        assert.equal(actual.background,color);
        if (['white','black'].includes(id)) {
          const mono = await page.evaluate(() => ({
            ink:getComputedStyle(document.body).color,
            panel:getComputedStyle(document.body).getPropertyValue('--surface').trim(),
            meta:document.querySelector('meta[name="theme-color"]').content,
            grain:getComputedStyle(document.body).getPropertyValue('--lcd-grid-rgb').trim()
          }));
          assert.equal(mono.ink,id==='white'?'rgb(0, 0, 0)':'rgb(255, 255, 255)');
          assert.equal(mono.panel,id==='white'?'#fff':'#000');
          assert.equal(mono.meta,id==='white'?'#ffffff':'#000000');
          assert.equal(mono.grain,id==='white'?'0 0 0':'255 255 255');
        }
        assert.match(actual.texture,/linear-gradient/);
        assert.doesNotMatch(actual.texture,/(radial|repeating-linear)-gradient/);
        assert.match(actual.size,/3px 3px/);
        await assertToolbar(page);
        assert.equal(actual.scheme,mode);
        assert.equal(actual.font,true);
        assert.equal(actual.menuColor,actual.ink);
        assert.equal(actual.overflow,false,viewport.width+' '+id);
        assert.equal(actual.cards,7);
        if (process.env.LCD_SCREENSHOTS && viewport.width === 428 && ['olive','phosphor','white','black'].includes(id)) {
          await page.waitForTimeout(250);
          await page.screenshot({path:'/tmp/gateway-lcd-'+id+'.png'});
        }
        await page.getByRole('button',{name:'Таблица',exact:true}).click();
        assert.equal(await page.locator('tr[data-service]:visible').count(),7);
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth > innerWidth),false);
        await page.locator('tr[data-service="terminal"] .action-menu-trigger').click();
        assert.equal(await page.locator('#actions-terminal').evaluate(e=>e.matches(':popover-open')),true);
        await page.keyboard.press('Escape');
        await page.getByRole('button',{name:'Плитки',exact:true}).click();
      }
      await page.locator('#gatewayLcdToggle').click();
      await page.locator('#gatewayLcdGrain').fill('0');
      assert.equal(await page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--lcd-grain').trim()),'0');
      await page.locator('#gatewayLcdGrain').fill('40');
      assert.equal(await page.locator('#gatewayLcdGrainValue').textContent(),'40%');
      await page.locator('#gatewayLcdClose').click();
      await page.reload();
      assert.equal(await page.locator('html').getAttribute('data-gateway-lcd'),'black');
      assert.equal(await page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--lcd-grain').trim()),'0.4');
      await page.locator('#gatewayThemeToggle').click();
      assert.equal(await page.locator('html').getAttribute('data-gateway-lcd'),'white');
      assert.equal(await page.locator('meta[name=theme-color]').getAttribute('content'),'#ffffff');
      await page.reload();
      assert.equal(await page.locator('html').getAttribute('data-gateway-lcd'),'white');
      await page.locator('#gatewayThemeToggle').click();
      assert.equal(await page.locator('html').getAttribute('data-gateway-lcd'),'black');
      assert.equal(await page.locator('meta[name=theme-color]').getAttribute('content'),'#000000');
      await page.locator('#gatewayThemeToggle').click();
      await page.locator('.session-menu-trigger').click();
      assert.equal(await page.locator('#gatewaySessionMenu').evaluate(e=>e.matches(':popover-open')),true);
      await page.keyboard.press('Escape');
      await page.locator('#gatewayTileSettings').click();
      assert.equal(await page.locator('#tileSettingsDialog').evaluate(e=>e.open),true);
      await page.locator('#tileSettingsClose').click();
      await page.locator('#gatewayLcdToggle').click();
      assert.equal(await page.locator('#gatewayLcdDialog [data-lcd]').count(),8);
      assert.equal(await page.locator('#gatewayLcdDialog').evaluate(e=>e.scrollWidth<=e.clientWidth+1),true);
      if (process.env.LCD_SCREENSHOTS && viewport.width === 428) await page.screenshot({path:'/tmp/gateway-lcd-dialog.png'});
      await page.locator('#gatewayLcdOff').click();
      assert.equal(await page.locator('html').getAttribute('data-gateway-style'),'retro');
      assert.equal(await page.locator('html').getAttribute('data-gateway-theme'),'light');
      assert.equal(await page.locator('html').getAttribute('data-gateway-lcd'),'off');
      await page.reload();
      assert.equal(await page.locator('html').getAttribute('data-gateway-style'),'retro');
      assert.deepEqual(errors,[]);
      console.log('PASS: LCD palettes, font, grain, reload, pair switching, restore, table/popover and no overflow @ '+viewport.width);
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});

