const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const root = path.join(__dirname, '..', 'macos', 'gateway');
const wait = async (page, selector, visible) => page.locator(selector).waitFor({state: visible ? 'visible' : 'hidden'});
(async () => {
  const browser = await chromium.launch({headless: true, channel: 'chrome'});
  const hidden = new Set();
  let failWrite = false;
  const setup = async (viewport) => {
    const page = await browser.newPage({viewport});
    await page.route('https://gateway.test/**', async route => {
      const url = new URL(route.request().url());
      const json = data => route.fulfill({json:data});
      if (url.pathname === '/gateway-control/preferences') {
        if (route.request().method() === 'POST') {
          if (failWrite) return route.fulfill({status:503,json:{ok:false}});
          const {service,hidden:hide} = route.request().postDataJSON();
          hide ? hidden.add(service) : hidden.delete(service);
        }
        return json({ok:true, hidden:[...hidden],csrf:'test'});
      }
      if (url.pathname === '/gateway-control/status') return json({ok:true,csrf:'test',actions:{},services:{terminal:'up'},openwrt:{reachable:true,connected:false}});
      if (url.pathname === '/network-map/healthz') return json({ok:true});
      const file = path.join(root, url.pathname === '/' ? 'admin.html' : url.pathname.replace('/auth/','/'));
      if (fs.existsSync(file) && fs.statSync(file).isFile()) return route.fulfill({path:file});
      return route.fulfill({status:404,body:''});
    });
    await page.goto('https://gateway.test/');
    await page.waitForFunction(() => !document.querySelector('#gatewayTileSettings').disabled);
    return page;
  };
  try {
    const desktop = await setup({width:1280,height:850});
    const hide = async (page, id) => {
      const card = page.locator('[data-service="'+id+'"]:visible');
      await card.locator('.action-menu-trigger').click();
      await page.locator('#actions-'+id+' .hide-tile-action').click();
      await wait(page, '[data-service="'+id+'"]:visible', false);
    };
    await hide(desktop,'yt');
    await desktop.getByRole('button',{name:'Таблица',exact:true}).click();
    await wait(desktop,'tr[data-service="yt"]',false);
    await wait(desktop,'tr[data-service="browser"]',true);
    const mobile = await setup({width:428,height:926});
    await wait(mobile,'article[data-service="yt"]',false);
    await mobile.locator('#gatewayTileSettings').click();
    await mobile.getByRole('button',{name:'Показать: YT Transcript'}).click();
    await wait(mobile,'article[data-service="yt"]',true);
    await mobile.locator('#tileSettingsClose').click();
    await desktop.reload();
    await wait(desktop,'tr[data-service="yt"]',true);
    // Settings remain available even when every tile is hidden.
    for (const id of ['terminal','browser','roomaudio','yt','networkmap','spruthub','openwrt']) await hide(mobile,id);
    await wait(mobile,'#tileEmpty',true);
    await mobile.getByRole('button',{name:'Таблица',exact:true}).click();
    await wait(mobile,'.service-table-scroll',false);
    await mobile.locator('#gatewayTileSettings').click();
    failWrite = true;
    await mobile.getByRole('button',{name:'Показать: Fly Terminal'}).click();
    await mobile.waitForFunction(() => document.querySelector('#tileSettingsMessage').dataset.error === 'true');
    await wait(mobile,'tr[data-service="terminal"]',false);
    failWrite = false;
    await mobile.getByRole('button',{name:'Показать: Fly Terminal'}).click();
    await wait(mobile,'tr[data-service="terminal"]',true);
    await mobile.locator('#tileSettingsClose').click();
    await wait(mobile,'#tileEmpty',false);
    await mobile.getByRole('button',{name:'Плитки',exact:true}).click();
    await wait(mobile,'article[data-service="terminal"]',true);
    console.log('PASS: browser visibility, mobile, table, cross-device reload, all hidden, failed write and recovery');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode=1; });
