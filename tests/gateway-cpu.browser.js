const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const root = path.join(__dirname,'..','macos','gateway');
const fake = {ok:true,cpu:76,logical_cpus:10,processes:[{name:'WindowServer',cpu:28},{name:'qemu',cpu:18},{name:'Chrome',cpu:12},{name:'python3',cpu:8},{name:'caddy',cpu:3}]};
(async () => {
  const browser = await chromium.launch({headless:true,channel:'chrome'});
  try {
    for (const width of [320,428,1280]) {
      const page = await browser.newPage({viewport:{width,height:926}});
      const errors=[]; let interval=10, calls=0, fail=false, failSave=false;
      page.on('pageerror', e=>errors.push(e.message));
      await page.route('https://gateway.test/**', async route => {
        const url = new URL(route.request().url());
        if(url.pathname==='/gateway-control/cpu') {
          calls++;
          return fail ? route.fulfill({status:503,json:{ok:false,error:'unavailable'}}) : route.fulfill({json:{...fake,sampled_at:Date.now()/1000}});
        }
        if(url.pathname==='/gateway-control/preferences') {
          if(route.request().method()==='POST') {
            assert.equal(route.request().headers()['x-gateway-csrf'],'test');
            const data=route.request().postDataJSON();
            if (failSave) return route.fulfill({status:503,json:{ok:false}});
            interval=data.cpu_interval;
            return route.fulfill({json:{ok:true,cpu_interval:interval}});
          }
          return route.fulfill({json:{ok:true,hidden:[],cpu_interval:interval,csrf:'test'}});
        }
        if(url.pathname==='/gateway-control/status') return route.fulfill({json:{ok:true,csrf:'test',actions:{},services:{terminal:'up'},openwrt:{reachable:true,connected:false}}});
        if(url.pathname==='/auth/session') return route.fulfill({json:{ok:true,is_admin:true,expires_at:1893456000}});
        if(url.pathname==='/network-map/healthz') return route.fulfill({json:{ok:true}});
        const file=path.join(root,url.pathname==='/'?'admin.html':url.pathname.replace('/auth/','/'));
        return fs.existsSync(file)&&fs.statSync(file).isFile()?route.fulfill({path:file}):route.fulfill({status:404,body:''});
      });
      await page.goto('https://gateway.test/');
      const widget=page.locator('#gatewayCpuWidget');
      const live=()=>page.waitForFunction(()=>document.querySelector('#gatewayCpuWidget').dataset.cpuState==='live');
      await live();
      assert.equal(await page.locator('#gatewayCpuTotal').textContent(),'76%');
      assert.equal(await page.locator('.cpu-process-row').count(),5);
      assert.equal(await page.locator('.cpu-process-name').first().textContent(),'WindowServer');
      assert.equal(await page.locator('.cpu-meter-vertical .cpu-segment').count(),10);
      assert.equal(await page.locator('.cpu-meter-horizontal').first().getAttribute('aria-valuenow'),'28');
      assert.equal(await page.locator('.cpu-meter-horizontal').first().locator('.cpu-segment').nth(2).evaluate(el=>el.style.getPropertyValue('--segment-fill')),'80%');
      const layout=async()=>{
        const metrics=await page.evaluate(()=>{
          const w=document.querySelector('#gatewayCpuWidget').getBoundingClientRect();
          const body=document.querySelector('.cpu-widget-body').getBoundingClientRect();
          const header=[...document.querySelector('.cpu-widget-header').children].map(e=>e.getBoundingClientRect());
          const vertical=document.querySelector('.cpu-meter-vertical').getBoundingClientRect();
          const rows=[...document.querySelectorAll('.cpu-process-row')];
          return {outer:w.right<=innerWidth&&w.left>=0,body:body.right<=w.right,header:header.every(r=>r.right<=w.right&&r.width>=0),overlap:header.some((r,i)=>i>0&&header[i-1].right>r.left+1),vertical:vertical.height>60,
            noOverflow:document.documentElement.scrollWidth<=innerWidth,
            bars:rows.every(r=>{const m=r.querySelector('.cpu-meter').getBoundingClientRect();return m.width>=40&&m.right<=r.getBoundingClientRect().right;})};
        });
        assert.deepEqual(metrics,{outer:true,body:true,header:true,overlap:false,vertical:true,noOverflow:true,bars:true},'layout width '+width);
      };
      await layout();
      await page.locator('#gatewayThemeToggle').click(); await layout();
      await page.locator('#gatewayStyleToggle').click(); await layout();
      await page.locator('#gatewayThemeToggle').click(); await layout();
      if(width===428 && process.env.CPU_SCREENSHOTS) await widget.screenshot({path:'/tmp/gateway-cpu-retro.png'});
      for(const id of ['olive','silver','sand','white','phosphor','amber','blue','black']){
        await page.locator('#gatewayLcdToggle').click();
        await page.locator('[data-lcd="'+id+'"]').click();
        await page.locator('#gatewayLcdClose').click();
        await layout();
        if(width===428 && id==='olive' && process.env.CPU_SCREENSHOTS) await widget.screenshot({path:'/tmp/gateway-cpu-lcd.png'});
      }
      await page.locator('#gatewayCpuSettings').click();
      await page.locator('#gatewayCpuInterval').selectOption('5');
      await page.waitForFunction(()=>document.querySelector('#gatewayCpuSettingsMessage').textContent==='Сохранено');
      assert.equal(interval,5);
      failSave=true;
      await page.locator('#gatewayCpuInterval').selectOption('30');
      await page.waitForFunction(()=>document.querySelector('#gatewayCpuSettingsMessage').dataset.error==='true');
      assert.equal(await page.locator('#gatewayCpuInterval').inputValue(),'5');
      failSave=false;
      await page.locator('#gatewayCpuSettingsClose').click();
      await page.reload(); await live();
      await page.locator('#gatewayCpuSettings').click();
      assert.equal(await page.locator('#gatewayCpuInterval').inputValue(),'5');
      await page.locator('#gatewayCpuSettingsClose').click();
      await page.getByRole('button',{name:'Таблица',exact:true}).click();
      await layout();
      // Make the visibility transition deterministic in headless Chromium.
      await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));});
      assert.equal(await widget.getAttribute('data-cpu-state'),'paused');
      const before=calls;
      await page.waitForTimeout(5400);
      assert.equal(calls,before);
      fail=true;
      await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:false});document.dispatchEvent(new Event('visibilitychange'));});
      await page.waitForFunction(()=>document.querySelector('#gatewayCpuWidget').dataset.cpuState==='stale');
      assert.match(await page.locator('#gatewayCpuNotice').textContent(),/последний замер/);
      assert.equal(await page.locator('#gatewayCpuTotal').textContent(),'76%');
      fail=false;
      await live();
      assert.deepEqual(errors,[]);
      console.log('PASS: all twelve themes, real-data rendering, admin interval, persistence, pause, stale/recovery, table and responsive layout @ '+width);
      await page.close();
    }
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
