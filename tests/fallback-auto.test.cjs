const assert=require('node:assert/strict');
const {controller,settings,levels}=require('../tools/selkies_auto.js');
const a=controller();
const good={active:true, rtt:44,queue:0,cpu:15,fps:28};
const slow={...good,rtt:320};
assert.equal(a.sample(slow,0),2);
assert.equal(a.sample(slow,5000),1);
assert.equal(a.sample({...slow,queue:9},10000),0);
for(let i=0;i<5;i++)assert.equal(a.sample(good,15000+i*5000),0);
assert.equal(a.sample(good,40000),1);
assert.equal(a.sample({...good,active:false,queue:10},45000),1);
a.reset();
for(let i=0;i<12;i++)assert.equal(a.sample({...good,rtt:null,fps:0},50000+i*5000),1);
const cpu=controller();cpu.sample({...good,cpu:95,fps:16},0);assert.equal(cpu.sample({...good,cpu:95,fps:16},5000),1);
const schema={enable_rate_control:{value:true},framerate:{min:15,max:60},h264_crf:{min:25,max:32},video_bitrate:{min:1,max:8}, rate_control_mode:{allowed:['crf','cbr']}};
assert.deepEqual(settings(levels[0],schema),{framerate:15,h264_crf:32,rate_control_mode:'cbr',video_bitrate:1});
assert.deepEqual(settings({fps:60,crf:22},schema),{framerate:60,h264_crf:25,rate_control_mode:'crf'});
assert.deepEqual(settings(levels[0],{framerate:{min:30,max:30},h264_crf:{min:5,max:50,locked:true}}),{});
assert.deepEqual(settings(levels[0],{...schema,enable_rate_control:{value:false}}),{framerate:15,h264_crf:32});
console.log('controller scenarios passed');

// Exercise the actual same-origin controller message path, including embedded Fallback.
const {start}=require('../tools/selkies_auto.js');
function mock(embedded, foreign=false) {
  const handlers={}, sent=[], store=new Map(), elements=[];
  const w={location:{href:'https://example.test/browser/',origin:'https://example.test',hostname:'example.test',search:'',hash:''},
    innerWidth:800,innerHeight:600,performance:{now:()=>100},localStorage:{getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v)},
    addEventListener:(k,f)=>{handlers[k]=f},setInterval:()=>{},postMessage:m=>sent.push(m),
    document:{readyState:'complete',hidden:false,body:{appendChild:e=>elements.push(e)},addEventListener:()=>{},createElement:()=>({style:{},offsetWidth:30,offsetHeight:29,addEventListener:()=>{},setAttribute:()=>{},getBoundingClientRect:()=>({left:0,top:0})})}};
  w.parent=embedded?{location:{origin:foreign?'https://other.test':w.location.origin}}:w;
  start(w);
  const receive=data=>handlers.message({origin:w.location.origin,source:w,data});
  return {w,sent,elements,receive};
}
for(const embedded of [false,true]){
  const m=mock(embedded);
  assert.equal(m.elements.length,1);
  m.receive({type:'serverSettings',payload:schema});
  assert.deepEqual(m.sent[0],{type:'getStats'});
  m.receive({type:'stats',data:{isVideoPipelineActive:true}});
  assert.deepEqual(m.sent.at(-1),{type:'settings',settings:settings(levels[2],schema)});
  assert.equal(m.elements[0].textContent,'А 30');
  const count=m.sent.length;
  m.receive({type:'stats',data:{isVideoPipelineActive:true}});
  assert.equal(m.sent.length,count);
}
assert.equal(mock(true,true).elements.length,0);
console.log('top-level and embedded protocol scenarios passed');
