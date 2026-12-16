/* Gateway Fallback stream controller; Selkies same-origin dashboard protocol. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else factory().start(root);
})(typeof window === 'object' ? window : null, function () {
  'use strict';
  const levels = [{fps:12, crf:35, mbps:1}, {fps:20, crf:31, mbps:2}, {fps:30, crf:28, mbps:4}, {fps:45, crf:24, mbps:7}];
  const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
  function controller() {
    let level = 2, bad = 0, good = 0, baseline = Infinity, changed = -Infinity;
    return {
      reset() { bad = good = 0; baseline = Infinity; },
      sample(s, now) {
        if (!s.active) { bad = good = 0; return level; }
        const r = s.rtt;
        const net = Number.isFinite(r) && r > 0;
        if (net) baseline = Math.min(baseline, r);
        const severe = s.timeout || (net && r >= 420) || s.queue >= 7;
        const pressure = severe || s.queue >= 3 || (net && (r >= 200 || r - baseline >= 90))
          || (s.cpu >= 88 && s.fps > 1 && s.fps < levels[level].fps * .68);
        if (pressure) {
          good = 0; bad++;
          if (bad >= (severe ? 1 : 2) && now - changed >= 5000 && level > 0) {
            level--; bad = 0; changed = now;
          }
        } else if (net && s.queue < 2 && s.cpu < 82 && r < 170 && r - baseline < 55) {
          bad = 0; good++;
          if (good >= 6 && now - changed >= 25000 && level < levels.length - 1) {
            level++; good = 0; changed = now;
          }
        } else { bad = good = 0; }
        return level;
      },
      level() { return level; }
    };
  }
  function settings(profile, schema) {
    const out = {};
    for (const [key, value] of [['framerate', profile.fps], ['h264_crf', profile.crf]]) {
      const v = schema && schema[key];
      if (v && v.locked !== true && v.min != null && v.max != null &&
          Number.isFinite(+v.min) && Number.isFinite(+v.max) && +v.max > +v.min) {
        out[key] = clamp(value, +v.min, +v.max);
      }
    }
    const allowed = schema?.rate_control_mode?.allowed;
    const rate = profile.mbps ? 'cbr' : 'crf';
    const b = schema?.video_bitrate;
    if (schema?.enable_rate_control?.value === true && Array.isArray(allowed) && allowed.includes(rate) && (!profile.mbps ||
        (b?.min != null && b?.max != null && Number.isFinite(+b.min) &&
         Number.isFinite(+b.max) && +b.max > +b.min))) {
      out.rate_control_mode = rate;
      if (profile.mbps) out.video_bitrate = clamp(profile.mbps,+b.min,+b.max);
    }
    return out;
  }
  const controlCSS = 'position:fixed;z-index:1100;min-width:30px;height:29px;padding:0 6px;border:1px solid #687380;border-radius:7px;background:#171a20;color:#f5f6f7;font:600 11px system-ui;line-height:1;white-space:nowrap;touch-action:none;user-select:none;-webkit-user-select:none;cursor:grab;opacity:.9';
  function movable(w, el, name, onClick, onMove) {
    const key = 'fly-fallback-control-pos-v1-' + name;
    const viewport = () => ({
      x:w.visualViewport?.offsetLeft || 0, y:w.visualViewport?.offsetTop || 0,
      width:w.visualViewport?.width || w.innerWidth, height:w.visualViewport?.height || w.innerHeight
    });
    const bounds = () => {
      const v=viewport(), gutter=8;
      return {x:v.x+gutter,y:v.y+gutter,dx:Math.max(0,v.width-el.offsetWidth-2*gutter),
        dy:Math.max(0,v.height-el.offsetHeight-2*gutter)};
    };
    let pos, drag, blockUntil=0;
    try {
      const p=JSON.parse(w.localStorage.getItem(key));
      if (p && Number.isFinite(p.x) && Number.isFinite(p.y)) pos={x:clamp(p.x,0,1),y:clamp(p.y,0,1)};
    } catch (_) {}
    const save=()=>{try{w.localStorage.setItem(key,JSON.stringify(pos));}catch(_){}};
    function place() {
      if (pos) {
        const b=bounds();
        el.style.left=Math.round(b.x+b.dx*pos.x)+'px';
        el.style.top=Math.round(b.y+b.dy*pos.y)+'px';
        el.style.right='auto'; el.style.bottom='auto';
      }
      if(onMove)onMove(el.getBoundingClientRect());
    }
    function move(x,y) {
      const b=bounds();
      pos={x:clamp((x-b.x)/(b.dx||1),0,1),y:clamp((y-b.y)/(b.dy||1),0,1)};
      place();
    }
    el.addEventListener('pointerdown',e=>{
      if(!e.isPrimary || e.button!==0 || drag)return;
      blockUntil=0;
      const r=el.getBoundingClientRect();
      drag={id:e.pointerId,x:e.clientX,y:e.clientY,l:r.left,t:r.top,moved:false};
      try{el.setPointerCapture(e.pointerId);}catch(_){}
    });
    el.addEventListener('pointermove',e=>{
      if(!drag || drag.id!==e.pointerId)return;
      const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
      if(!drag.moved && Math.hypot(dx,dy)<6)return;
      drag.moved=true;
      if(e.cancelable)e.preventDefault();
      move(drag.l+dx,drag.t+dy);
    });
    const finish=e=>{
      if(!drag||drag.id!==e.pointerId)return;
      if(drag.moved){
        blockUntil=w.performance.now()+500; save();
        if(e.cancelable)e.preventDefault();
      }
      drag=null;
    };
    for(const type of ['pointerup','pointercancel','lostpointercapture'])el.addEventListener(type,finish);
    el.addEventListener('click',e=>{
      e.stopPropagation();
      if(e.detail && w.performance.now()<blockUntil){e.preventDefault(); return;}
      onClick(e);
    });
    el.addEventListener('keydown',e=>{
      const dirs={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
      if(!e.altKey||!dirs[e.key])return;
      e.preventDefault();e.stopPropagation();
      const r=el.getBoundingClientRect(), [x,y]=dirs[e.key];
      move(r.left+16*x,r.top+16*y);save();
    });
    w.addEventListener('resize',place);
    w.visualViewport?.addEventListener('resize',place);
    w.visualViewport?.addEventListener('scroll',place);
    place();
    return place;
  }
  function start(w) {
    const d = w.document;
    if (!d || w.location.hash || new URLSearchParams(w.location.search).has('token')) return;
    try { if (w.parent !== w && w.parent.location.origin !== w.location.origin) return; } catch (_) { return; }
    w.flyFallbackControls = {movable:(...args)=>movable(w,...args),css:controlCSS};
    const origin = w.location.origin;
    const local = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(w.location.hostname);
    const prefix = w.location.href.split('#')[0].replace(/[^a-zA-Z0-9.-_]/g, '_');
    const modeKey = 'fly-terminal-fallback-stream-mode-v1';
    let mode = 'auto', schema, stats, btn, applied, placeButton, pending = false, epoch = 0;
    let netObject, netSeen = -Infinity;
    const logic = controller();
    const read = k => { try { return w.localStorage.getItem(k); } catch (_) { return null; } };
    const write = (k, v) => { try { w.localStorage.setItem(k, String(v)); } catch (_) {} };
    const profile = () => mode === 'quality' ? {fps:local ? 60 : 45, crf:22} : levels[logic.level()];
    if (read(modeKey) === 'quality') mode = 'quality';
    const base = profile();
    for (const [k,v] of Object.entries({encoder:'x264enc', rate_control_mode:'crf',
      h264_fullcolor:false, h264_streaming_mode:false, use_browser_cursors:!local,
      useCssScaling:!local, use_css_scaling:!local, scaleLocallyManual:true})) {
      if (read(prefix+'_'+k) === null) write(prefix+'_'+k,v);
    }
    write(prefix+'_framerate',base.fps); write(prefix+'_h264_crf',base.crf);
    const send = data => w.postMessage(data, origin);
    const bound = () => settings(profile(), schema);
    function label() {
      if (!btn) return;
      const fps = bound().framerate;
      btn.textContent = (mode === 'quality' ? 'К' : 'А') + (fps ? ' '+fps : '');
      if(placeButton)placeButton();
      btn.setAttribute('aria-pressed', String(mode === 'auto'));
      btn.title = mode === 'auto' ? 'Режим потока: авто. Нажмите для фиксированного качества.' :
        'Режим потока: фиксированное качество. Нажмите для автоподстройки.';
      btn.title += ' Перетащите, чтобы переместить.';
      btn.setAttribute('aria-label', btn.title + (fps ? ' Лимит '+fps+' FPS.' : ''));
    }
    function apply(force) {
      label();
      if (d.hidden || !stats?.isVideoPipelineActive || !schema) return;
      const wanted = bound(), key = JSON.stringify(wanted);
      if (key === '{}' || (!force && key === applied)) return;
      applied = key;
      send({type:'settings', settings:wanted});
    }
    w.addEventListener('message', e => {
      if (e.origin !== origin || e.source !== w || !e.data) return;
      if (e.data.type === 'serverSettings') { schema = e.data.payload; applied = null; label(); send({type:'getStats'}); }
      if (e.data.type === 'stats' && e.data.data && typeof e.data.data.isVideoPipelineActive === 'boolean') {
        if (!stats?.isVideoPipelineActive && e.data.data.isVideoPipelineActive) { logic.reset(); applied = null; }
        stats = e.data.data;
        if (!stats.isVideoPipelineActive) applied = null;
        apply(false);
      }
    });
    async function tick() {
      if (d.hidden || pending || !schema) return;
      send({type:'getStats'});
      if (mode !== 'auto' || !stats?.isVideoPipelineActive) return;
      const measured = w.network_stats;
      const now = w.performance.now();
      if (measured !== netObject) { netObject = measured; netSeen = now; }
      const nativeRtt = Number(measured?.latency_ms);
      if (nativeRtt > 0 && now - netSeen <= 7000) {
        sample(nativeRtt, false);
        return;
      }
      pending = true;
      const token = epoch, begin = w.performance.now(), ac = new AbortController();
      const timeout = w.setTimeout(() => ac.abort(), 2100);
      let rtt = null, timedOut = false;
      try {
        const r = await w.fetch(new URL('manifest.json', w.location.href).href,
          {cache:'no-store', credentials:'same-origin', signal:ac.signal});
        if (r.ok && !r.redirected) rtt = w.performance.now() - begin;
      } catch (_) { timedOut = ac.signal.aborted; }
      finally { w.clearTimeout(timeout); pending = false; }
      if (token !== epoch || d.hidden || mode !== 'auto' || !stats?.isVideoPipelineActive) return;
      sample(rtt, timedOut);
    }
    function sample(rtt, timedOut) {
      const cpu = w.system_stats?.cpu_percent ?? w.system_stats?.cpu_usage ?? stats.cpu?.serverCPUUsage ?? 0;
      logic.sample({active:true, rtt, timeout:timedOut, queue:Number(stats.videoBuffer)||0,
        cpu:Number(cpu)||0, fps:Number(stats.clientFps)||0}, w.performance.now());
      apply(false);
    }
    function mount() {
      btn = d.createElement('button');
      btn.type = 'button'; btn.id = 'fly-fallback-stream-mode';
      btn.style.cssText = controlCSS+';right:max(8px,env(safe-area-inset-right));top:max(8px,env(safe-area-inset-top))';
      d.body.appendChild(btn);
      placeButton=movable(w,btn,'stream',() => {
        epoch++; logic.reset(); mode = mode === 'auto' ? 'quality' : 'auto';
        write(modeKey,mode); apply(true);
      });
      label();
      w.setInterval(tick,5000);
      d.addEventListener('visibilitychange', () => { epoch++; logic.reset(); if (!d.hidden) { applied=null; tick(); } });
    }
    if (d.readyState === 'loading') d.addEventListener('DOMContentLoaded', mount, {once:true}); else mount();
  }
  return {controller, settings, start, levels};
});
