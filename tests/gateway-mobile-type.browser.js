const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.join(__dirname,'..','macos','gateway');
const themes = [['classic','dark'],['classic','light'],['retro','dark'],['retro','light'],
  ...['olive','silver','sand','white','phosphor','amber','blue','black'].map((id,i)=>['lcd',i<4?'light':'dark',id])];
const widths = [320, 351, 360, 375, 390, 400, 401, 414, 420, 421, 428, 500, 650];
const css = fs.readFileSync(path.join(root,'gateway.css'),'utf8');
const reference = process.env.GATEWAY_BASELINE_CSS && fs.readFileSync(process.env.GATEWAY_BASELINE_CSS,'utf8');
let activeCss = reference || css;
(async()=>{
  const browser=await chromium.launch({headless:true,channel:'chrome'});
  const page=await browser.newPage({viewport:{width:428,height:926}});
  const errors=[]; const findings=[];
  page.on('pageerror', e=>errors.push(e.message));
  await page.route('https://gateway.test/**', route=>{
    const url=new URL(route.request().url());
    if(url.pathname==='/gateway-control/preferences') return route.fulfill({json:{ok:true,hidden:[],cpu_interval:10,csrf:'test'}});
    if(url.pathname==='/gateway-control/status') return route.fulfill({json:{ok:true,csrf:'test',actions:{},services:{terminal:'up',native:'up',fallback:'up',roomaudio:'up',roomaudio_source:'up',yt:'up',spruthub:'up'},openwrt:{reachable:true,connected:true,location:'Нидерланды'}}});
    if(url.pathname==='/gateway-control/cpu') return route.fulfill({json:{ok:true,cpu:100,logical_cpus:10,sampled_at:Date.now()/1000,processes:[{name:'kernel_task',cpu:100},{name:'com.macpaw.CleanMyMacSomething',cpu:1.2},{name:'krunkit',cpu:.7},{name:'agy',cpu:.5},{name:'coreservicesd',cpu:.4}]}});
    if(url.pathname==='/auth/session') return route.fulfill({json:{ok:true,is_admin:true,expires_at:1893456000}});
    if(url.pathname==='/network-map/healthz') return route.fulfill({json:{ok:true}});
    if(url.pathname==='/gateway.css') return route.fulfill({body:activeCss,contentType:'text/css'});
    const file=path.join(root,url.pathname==='/'?'admin.html':url.pathname.replace('/auth/','/'));
    return fs.existsSync(file)&&fs.statSync(file).isFile()?route.fulfill({path:file}):route.fulfill({status:404,body:''});
  });
  try {
    await page.goto('https://gateway.test/');
    await page.locator('.session-menu-trigger').waitFor();
    await page.waitForFunction(()=>document.querySelector('#gatewayCpuWidget').dataset.cpuState==='live'&&document.querySelector('.router-status').textContent.includes('Нидерланды'));
    const measure=()=>page.evaluate(async()=>{
      await document.fonts.ready;
      const r = el=>el.getBoundingClientRect();
      const q = sel=>document.querySelector(sel);
      const all = sel=>[...document.querySelectorAll(sel)].filter(el=>el.getBoundingClientRect().width>0);
      const font = sel=>parseFloat(getComputedStyle(q(sel)).fontSize);
      const issues=[];
      const contained=(el,parent)=>r(el).left>=r(parent).left-1&&r(el).right<=r(parent).right+1;
      const toolbar=q('.catalog-toolbar');
      const controls=all('.catalog-toolbar .view-switch button,.catalog-toolbar > .theme-toggle,.catalog-toolbar > .session-actions > .session-menu-trigger');
      if(controls.length!==7||controls.some((el,i)=>!contained(el,toolbar)||Math.abs(r(el).top+r(el).height/2-r(controls[0]).top-r(controls[0]).height/2)>2||(i&&r(controls[i-1]).right>r(el).left+1))) issues.push('toolbar');
      if(document.documentElement.scrollWidth>innerWidth) issues.push('page overflow');
      if(r(q('.gateway-header h1')).right>r(q('.gateway-overview')).left+1) issues.push('header overlap');
      for(const card of all('article.service')){
        const name=card.querySelector('.service-main strong');
        if(name.scrollWidth>name.clientWidth+1) issues.push('name '+name.textContent+' ('+name.scrollWidth+'/'+name.clientWidth+' px @ '+getComputedStyle(name).fontSize+')');
        const badges=[...card.querySelectorAll('.service-status > [data-health]')];
        if(badges.some(b=>!contained(b,card)||b.scrollWidth>b.clientWidth+1)) issues.push('badge '+card.dataset.service);
        if(badges.length>1&&Math.abs(r(badges[0]).top-r(badges[1]).top)>1) issues.push('badge wrap '+card.dataset.service);
      }
      const widget=q('#gatewayCpuWidget');
      const head=all('.cpu-widget-header > *');
      if(head.some((el,i)=>!contained(el,widget)||(i&&r(head[i-1]).right>r(el).left+1))) issues.push('CPU header');
      if(q('.cpu-total-value').scrollWidth>q('.cpu-total-value').clientWidth+1||!contained(q('.cpu-total-value'),q('.cpu-total'))) issues.push('CPU total');
      for(const row of all('.cpu-process-row')){
        const pct=row.querySelector('.cpu-process-percent'), meter=row.querySelector('.cpu-meter');
        if(pct.scrollWidth>pct.clientWidth+1||r(pct).right>r(meter).left+1||!contained(meter,row)||r(meter).width<40) issues.push('CPU row');
      }
      return {issues,title:font('.service-main strong'),status:font('.service-status'),cpu:font('.cpu-process-row'),header:font('.gateway-header h1'),total:font('.cpu-total-value'),rowHeight:r(q('.cpu-process-row')).height,cardHeight:r(q('article.service')).height};
    });
    if(reference){
      await page.evaluate(()=>{document.documentElement.dataset.gatewayStyle='lcd';document.documentElement.dataset.gatewayTheme='light';document.documentElement.dataset.gatewayLcd='olive'});
      console.log('BASELINE 428 LCD',JSON.stringify(await measure()));
      await page.waitForTimeout(250);
      await page.screenshot({path:'/tmp/gateway-type-before.png'});
      activeCss = css;
      await page.reload();
      await page.locator('.session-menu-trigger').waitFor();
      await page.waitForFunction(()=>document.querySelector('#gatewayCpuWidget').dataset.cpuState==='live');
    }
    for(const width of widths){
      await page.setViewportSize({width,height:926});
      for(const [style,mode,lcd] of themes){
        await page.evaluate(({style,mode,lcd})=>{const d=document.documentElement.dataset;d.gatewayStyle=style;d.gatewayTheme=mode;d.gatewayLcd=lcd||'off';},{style,mode,lcd});
        const result=await measure();
        const label=width+' '+style+' '+(lcd||mode);
        if(result.issues.length) findings.push(label+': '+result.issues.join(', '));
        if(width===428&&(result.header<20||result.status<12||result.cpu<13||result.total<22||result.title<(style==='retro'?13:14)||result.cardHeight<100))
          findings.push(label+': mobile typography regressed '+JSON.stringify(result));
        if(width===428 && (style!=='lcd'||lcd==='olive')) console.log(label, JSON.stringify(result));
        if(width===428&&lcd==='olive'&&process.env.GATEWAY_TYPE_SCREENSHOTS) {await page.waitForTimeout(250);await page.screenshot({path:'/tmp/gateway-type-after.png'});}
        if(width===428&&style==='retro'&&mode==='dark'&&process.env.GATEWAY_TYPE_SCREENSHOTS) {await page.waitForTimeout(250);await page.screenshot({path:'/tmp/gateway-type-retro.png'});}
      }
    }
    for(const width of [320,375,390,428,500,650]){
      await page.setViewportSize({width,height:926});
      await page.getByRole('button',{name:'Таблица',exact:true}).click();
      for(const [style,mode,lcd] of themes){
        await page.evaluate(({style,mode,lcd})=>{const d=document.documentElement.dataset;d.gatewayStyle=style;d.gatewayTheme=mode;d.gatewayLcd=lcd||'off';},{style,mode,lcd});
        const table=await page.evaluate(async()=>{
          await document.fonts.ready;
          const rows=[...document.querySelectorAll('.service-table tbody tr')];
          const bad=rows.filter(row=>{
            const cells=[...row.children].map(e=>e.getBoundingClientRect());
            const bounds=row.getBoundingClientRect();
            return cells.some((r,i)=>r.left<bounds.left-1||r.right>bounds.right+1||(i&&cells[i-1].right>r.left+1));
          });
          const badges=[...document.querySelectorAll('.service-table tr[data-service="browser"] .service-status > [data-health]')].map(e=>e.getBoundingClientRect());
          return {count:rows.length,bad:bad.map(r=>r.dataset.service),overflow:document.documentElement.scrollWidth>innerWidth,browserBadgeWrap:badges.length===2&&Math.abs(badges[0].top-badges[1].top)>2};
        });
        if(table.count!==7||table.bad.length||table.overflow) findings.push(width+' '+style+' '+(lcd||mode)+' table: '+JSON.stringify(table));
        if(width===428&&table.browserBadgeWrap) findings.push(width+' '+style+' '+(lcd||mode)+' table browser badge wraps');
        if(width===428&&lcd==='olive'&&process.env.GATEWAY_TYPE_SCREENSHOTS){await page.waitForTimeout(250);await page.screenshot({path:'/tmp/gateway-type-table.png'});}
      }
      await page.getByRole('button',{name:'Плитки',exact:true}).click();
    }
    console.log('Layout findings:',findings.length?findings.join('\n'):'none');
    assert.deepEqual(errors,[]);
    assert.deepEqual(findings,[]);
  } finally {await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
