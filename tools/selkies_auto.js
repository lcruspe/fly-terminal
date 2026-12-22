/* Gateway Fallback stream controller; Selkies same-origin dashboard protocol. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else factory().start(root);
})(typeof window === 'object' ? window : null, function () {
  'use strict';
  // The fixed-quality profile is also the best Auto profile. Auto changes CRF
  // only: deliberately lowering the frame-rate cap can never solve low FPS.
  const levels = [22, 26, 30, 34];
  const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
  const mean = a => a.reduce((sum,n)=>sum+n,0)/a.length;
  const SAMPLE_MS = 2000, REQUIRED = 4, SETTLE_MS = 4000, COOLDOWN_MS = 45000;
  function controller() {
    let level = 0, low = [], good = [], trial = null, nextChange = 0, idleSince = null, previousSample = null;
    const clear = () => { low = []; good = []; idleSince = null; };
    return {
      reset() { level = 0; trial = null; nextChange = 0; previousSample = null; clear(); },
      sample(s, now) {
        if (!s.active) { previousSample = null; clear(); return level; }
        if (previousSample !== null && now-previousSample > SAMPLE_MS*1.6) {
          clear(); if(trial)trial.samples=[];
        }
        previousSample = now;
        const floor = Math.min(24, (s.targetFps || 45) * .6);
        const recover = Math.min(30, (s.targetFps || 45) * .78);
        const fps = s.fps;
        const valid = Number.isFinite(fps) && fps >= 0;
        const needsFrames = s.demand === true || s.queue >= 2;
        // Selkies reports 0 FPS on an unchanged desktop. Do not treat that as
        // congestion; zero counts only when queued frames prove a real backlog.
        const observable = valid && (fps >= floor || (needsFrames && (fps > 0 || s.queue >= 3)));
        if (trial) {
          if (now - trial.started >= SETTLE_MS && observable) trial.samples.push(fps);
          if (trial.samples.length >= REQUIRED) {
            const improvement = mean(trial.samples) - trial.before;
            if (improvement < Math.max(2, trial.before * .15)) {
              level = trial.previous;
              nextChange = now + COOLDOWN_MS;
            } else nextChange = now + 10000;
            trial = null; clear();
          } else if (now - trial.started >= 22000) {
            // No sustained evidence of benefit (e.g. screen became static).
            level = trial.previous; trial = null; nextChange = now + COOLDOWN_MS; clear();
          }
          return level;
        }
        if (now < nextChange) { clear(); return level; }
        if (observable && fps < floor) {
          good = []; idleSince = null; low.push(fps);
          if (low.length >= REQUIRED && level < levels.length-1) {
            trial = {previous:level, before:mean(low), started:now, samples:[]};
            level++; clear();
          }
          if (low.length > REQUIRED) low.shift();
        } else if (valid && fps >= recover) {
          low = []; idleSince = null; good.push(fps);
          if (good.length >= 8 && level > 0) {
            level--; nextChange = now + 12000; clear();
          }
          if (good.length > 8) good.shift();
        } else if (valid && !needsFrames && fps < floor) {
          low = []; good = [];
          if (idleSince === null) idleSince = now;
          if (level > 0 && now - idleSince >= 30000) {
            level = 0; nextChange = now + 12000; clear();
          }
        } else clear();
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
    const mode = schema?.rate_control_mode;
    if (schema?.enable_rate_control?.value === true && mode?.locked !== true &&
        Array.isArray(mode?.allowed) && mode.allowed.includes('crf')) out.rate_control_mode = 'crf';
    return out;
  }
  function canAdapt(schema) {
    const current = schema?.rate_control_mode;
    return settings({fps:45,crf:levels[0]},schema).h264_crf !==
      settings({fps:45,crf:levels[levels.length-1]},schema).h264_crf &&
      !(schema?.enable_rate_control?.value === true && current?.value === 'cbr' &&
        (current.locked === true || !current.allowed?.includes('crf')));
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
    let mode = 'auto', schema, stats, btn, applied, placeButton;
    let requestedAt = -Infinity, lastDemand = -Infinity;
    const logic = controller();
    const read = k => { try { return w.localStorage.getItem(k); } catch (_) { return null; } };
    const write = (k, v) => { try { w.localStorage.setItem(k, String(v)); } catch (_) {} };
    const fixedFps = local ? 60 : 45;
    const profile = () => ({fps:fixedFps, crf:levels[mode === 'quality' ? 0 : logic.level()]});
    if (read(modeKey) === 'quality') mode = 'quality';
    const base = profile();
    for (const [k,v] of Object.entries({encoder:'x264enc', rate_control_mode:'crf',
      h264_fullcolor:false, h264_streaming_mode:false, use_browser_cursors:!local,
      useCssScaling:!local, use_css_scaling:!local, scaleLocallyManual:true})) {
      if (read(prefix+'_'+k) === null) write(prefix+'_'+k,v);
    }
    // Migrate the previously persisted CBR/low-FPS Auto profile on every load.
    write(prefix+'_framerate',base.fps); write(prefix+'_h264_crf',base.crf);
    write(prefix+'_rate_control_mode','crf');
    const send = data => w.postMessage(data, origin);
    const bound = () => settings(profile(), schema);
    function label() {
      if (!btn) return;
      const fps = bound().framerate;
      btn.textContent = (mode === 'quality' ? 'К' : 'А') + (fps ? ' '+fps : '') +
        (mode === 'auto' && logic.level() ? ' ·↓'+logic.level() : '');
      if(placeButton)placeButton();
      btn.setAttribute('aria-pressed', String(mode === 'auto'));
      btn.title = mode === 'auto' ? 'Режим потока: авто. Нажмите для фиксированного качества.' :
        'Режим потока: фиксированное качество. Нажмите для автоподстройки.';
      btn.title += ' Лимит FPS не снижается; Auto меняет только CRF при низком FPS.';
      if (Number.isFinite(stats?.clientFps)) btn.title += ' Фактически: '+stats.clientFps+' FPS.';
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
      if (e.data.type === 'serverSettings') {
        schema = e.data.payload; applied = null; label(); send({type:'getStats'});
      }
      if (e.data.type === 'stats' && e.data.data && typeof e.data.data.isVideoPipelineActive === 'boolean') {
        const wasActive = stats?.isVideoPipelineActive === true;
        stats = e.data.data;
        if (!wasActive && stats.isVideoPipelineActive) { logic.reset(); applied = null; }
        const now = w.performance.now(), fresh = now - requestedAt <= SAMPLE_MS;
        if (fresh) requestedAt = -Infinity;
        if (!stats.isVideoPipelineActive) { logic.reset(); applied = null; }
        else if (fresh && !d.hidden && mode === 'auto' && canAdapt(schema)) {
          const target = bound().framerate || +schema?.framerate?.value || fixedFps;
          logic.sample({active:true, fps:typeof stats.clientFps === 'number' ? stats.clientFps : null,
            queue:Number(stats.videoBuffer)||0, targetFps:target, demand:now-lastDemand<=6000},now);
        }
        apply(false);
      }
    });
    // A low rate on an unchanged canvas isn't a performance issue. Recent
    // meaningful remote interaction or decoder backlog establishes demand.
    const demand = e => {
      if(e.target?.closest?.('#fly-fallback-stream-mode'))return;
      lastDemand = w.performance.now();
    };
    for (const name of ['wheel','keydown','pointerdown','touchmove'])
      d.addEventListener(name,demand,{capture:true,passive:true});
    d.addEventListener('pointermove',e=>{if(e.buttons)demand(e);},{capture:true,passive:true});
    function tick() {
      if (d.hidden || !schema) return;
      requestedAt = w.performance.now(); send({type:'getStats'});
    }
    function mount() {
      btn = d.createElement('button');
      btn.type = 'button'; btn.id = 'fly-fallback-stream-mode';
      btn.style.cssText = controlCSS+';right:max(8px,env(safe-area-inset-right));top:max(8px,env(safe-area-inset-top))';
      d.body.appendChild(btn);
      placeButton=movable(w,btn,'stream',() => {
        requestedAt = -Infinity; logic.reset(); mode = mode === 'auto' ? 'quality' : 'auto';
        write(modeKey,mode); apply(true);
      });
      label();
      w.setInterval(tick,SAMPLE_MS);
      d.addEventListener('visibilitychange', () => {
        requestedAt = -Infinity; lastDemand = -Infinity; logic.reset();
        if (!d.hidden) { applied=null; tick(); }
      });
    }
    if (d.readyState === 'loading') d.addEventListener('DOMContentLoaded', mount, {once:true}); else mount();
  }
  return {controller, settings, start, levels, canAdapt};
});
