const assert=require('node:assert/strict');
const {controller,settings,levels,start,canAdapt}=require('../tools/selkies_auto.js');
const run=(c, s, from, n)=>Array.from({length:n},(_,i)=>c.sample(s,from+i*2000));
const good={active:true, rtt:44,queue:0,cpu:15,fps:40,targetFps:45,demand:true};
const bad={...good,fps:12,queue:3};
let a=controller();
// RTT, CPU, timeout and decoder pressure alone cannot reduce quality.
assert.deepEqual(run(a,{...good,rtt:800,timeout:true,cpu:95,queue:10},0,20),Array(20).fill(0));
// Static/low-motion screens and missing numbers are not valid evidence of low FPS.
a.reset(); assert.deepEqual(run(a,{...bad,fps:0,queue:0,demand:false},0,20),Array(20).fill(0));
a.reset(); assert.deepEqual(run(a,{...bad,fps:6,queue:0,demand:false},0,20),Array(20).fill(0));
a.reset(); assert.deepEqual(run(a,{...bad,fps:null},0,20),Array(20).fill(0));
a.reset(); assert.deepEqual(run(a,{...good,fps:12,demand:false},0,20),Array(20).fill(0));
// Four consecutive fresh low-FPS samples yield the first quality-only trial.
a.reset(); assert.deepEqual(run(a,bad,0,4),[0,0,0,1]);
assert.deepEqual(run(a,{...bad,fps:28},8000,5),[1,1,1,1,1]); // settle then gain
assert.equal(a.level(),1);
// Restore one quality level after stable good FPS.
assert.equal(run(a,good,18000,14).at(-1),0);
// Failed or harmful trial rolls back and does not immediately try again.
for(const fps of [12,8,13]){
  a=controller(); run(a,bad,0,4);
  assert.equal(run(a,{...bad,fps},8000,5).at(-1),0);
  assert.equal(run(a,bad,18000,20).at(-1),0);
}
a=controller();run(a,bad,0,4);
assert.equal(run(a,{...bad,fps:0,queue:0,demand:false},8000,12).at(-1),0);
// Real zero with decoder backlog counts; merely stale/lost sampling does not.
a=controller(); assert.deepEqual(run(a,{...bad,fps:0},0,4),[0,0,0,1]);
a=controller(); a.sample(bad,0);a.sample(bad,2000);a.sample(bad,20000);assert.equal(a.sample(bad,22000),0);
a=controller(); run(a,bad,0,4);a.reset();assert.equal(a.level(),0);
// Lower capped server rates use proportional thresholds instead of chasing 24 FPS.
a=controller();assert.deepEqual(run(a,{...good,targetFps:15,fps:12},0,8),Array(8).fill(0));
const schema={enable_rate_control:{value:true},framerate:{min:15,max:60},h264_crf:{min:15,max:40},video_bitrate:{min:1,max:8}, rate_control_mode:{value:'crf',allowed:['crf','cbr']}};
for(const fps of [45,60]){
  for(const crf of levels) assert.deepEqual(settings({fps,crf},schema),{framerate:fps,h264_crf:crf,rate_control_mode:'crf'});
}
assert.deepEqual(settings({fps:60,crf:22},{...schema,enable_rate_control:{value:false}}),{framerate:60,h264_crf:22});
assert.deepEqual(settings({fps:60,crf:22},{framerate:{min:30,max:30},h264_crf:{min:5,max:50,locked:true}}),{});
assert.equal(canAdapt(schema),true);
assert.equal(canAdapt({...schema,h264_crf:{min:25,max:25}}),false);
assert.equal(canAdapt({...schema,rate_control_mode:{locked:true,value:'cbr',allowed:['crf','cbr']}}),false);
console.log('FPS-first controller scenarios passed');

// Actual same-origin messages, fresh polling, and baseline parity on reload.
function mock(embedded, foreign=false, fixed=false, local=false) {
  const handlers={}, docHandlers={}, sent=[], store=new Map(), elements=[];
  let now=0,tick;
  const hostname=local?'localhost':'example.test',origin='https://'+hostname,
    href=origin+'/browser/',prefix=href.replace(/[^a-zA-Z0-9.-_]/g,'_');
  // Reproduce old Auto's persisted bad profile.
  store.set(prefix+'_framerate','12');store.set(prefix+'_h264_crf','35');store.set(prefix+'_rate_control_mode','cbr');
  if(fixed)store.set('fly-terminal-fallback-stream-mode-v1','quality');
  const w={location:{href,origin,hostname,search:'',hash:''},
    innerWidth:800,innerHeight:600,performance:{now:()=>now},localStorage:{getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,String(v))},
    addEventListener:(k,f)=>{handlers[k]=f},setInterval:f=>{tick=f},postMessage:m=>sent.push(m),
    document:{readyState:'complete',hidden:false,body:{appendChild:e=>elements.push(e)},addEventListener:(k,f)=>{docHandlers[k]=f},createElement:()=>({style:{},offsetWidth:30,offsetHeight:29,addEventListener:()=>{},setAttribute:()=>{},getBoundingClientRect:()=>({left:0,top:0})})}};
  w.parent=embedded?{location:{origin:foreign?'https://other.test':w.location.origin}}:w;
  start(w);
  const receive=data=>handlers.message({origin:w.location.origin,source:w,data});
  function poll(fps,queue=0,demand=false){now+=2000;if(demand)docHandlers.wheel({});tick();receive({type:'stats',data:{isVideoPipelineActive:true,clientFps:fps,videoBuffer:queue}});}
  return {w,sent,elements,receive,poll,store,prefix};
}
const config=m=>m.sent.filter(x=>x.type==='settings').map(x=>x.settings);
for(const embedded of [false,true])for(const local of [false,true]){
  const m=mock(embedded,false,false,local),f=mock(embedded,false,true,local),fps=local?60:45;
  for(const c of [m,f]){
    c.receive({type:'serverSettings',payload:schema});
    assert.deepEqual(c.sent[0],{type:'getStats'});
    c.receive({type:'stats',data:{isVideoPipelineActive:true}});
    assert.deepEqual(config(c)[0],{framerate:fps,h264_crf:22,rate_control_mode:'crf'});
    assert.equal(c.store.get(c.prefix+'_framerate'),String(fps));
    assert.equal(c.store.get(c.prefix+'_h264_crf'),'22');
    assert.equal(c.store.get(c.prefix+'_rate_control_mode'),'crf');
  }
  assert.equal(m.elements[0].textContent,'А '+fps);
  const count=config(m).length;
  for(let i=0;i<8;i++)m.receive({type:'stats',data:{isVideoPipelineActive:true,clientFps:12,videoBuffer:3}});
  assert.equal(config(m).length,count,'unsolicited/stale frames cannot trigger adaptation');
  for(let i=0;i<4;i++){m.poll(12,3,true);f.poll(12,3,true);}
  assert.deepEqual(config(m).at(-1),{framerate:fps,h264_crf:26,rate_control_mode:'crf'});
  assert.equal(config(f).length,1);
  assert.equal(m.elements[0].textContent,'А '+fps+' ·↓1');
  for(let i=0;i<5;i++)m.poll(9,3,true);
  assert.deepEqual(config(m).at(-1),{framerate:fps,h264_crf:22,rate_control_mode:'crf'});
}
assert.equal(mock(true,true).elements.length,0);
console.log('top-level and embedded protocol scenarios passed');
