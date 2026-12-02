const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync(__dirname+'/web.html','utf8').split('<script>')[1].split('</script>')[0]
  .replace(/health\(\);refresh\(\);setInterval\(\(\)=>\{if\(!document.hidden\)\{health\(\);refresh\(\)\}\},3000\);/,'');
function fixture(){
  const nodes=new Map(),buttons=[],timers=new Map();let timerId=0;
  const node=()=>({dataset:{},style:{},hidden:true,setAttribute(){},focus(){}});
  const get=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id)};
  const button=id=>{const b=node();b.dataset.copy=id;buttons.push(b);return b};
  const context=vm.createContext({
    location:{pathname:'/yt-transcriber/'},window:{isSecureContext:true},
    navigator:{clipboard:{}},Blob,ClipboardItem:class{constructor(items){this.items=items}},
    document:{getElementById:get,querySelectorAll:()=>buttons,addEventListener(){},
      createElement:()=>({...node(),select(){},setSelectionRange(){},remove(){}}),
      body:{appendChild(){}},execCommand:()=>false},
    setTimeout:fn=>{timers.set(++timerId,fn);return timerId},
    clearTimeout:id=>timers.delete(id),
    fetch:async()=>({ok:true,json:async()=>[{id:'video1',status:'done',created:1,updated:2,title:'Video'}]}),
  });
  vm.runInContext(source,context);
  return {context,get,button,buttons,timers,run:code=>vm.runInContext(code,context)};
}
test('copy state survives history refresh and confirms only after success',async()=>{
  const f=fixture(),first=f.button('video1');
  let finish;
  f.context.action=()=>new Promise(resolve=>finish=resolve);
  const copying=f.run("copyWithFeedback('video1',action)");
  assert.equal(first.dataset.copyState,'pending');
  assert.equal(first.disabled,true);
  f.buttons.length=0;const replacement=f.button('video1');
  await f.run('refresh()');
  assert.equal(replacement.textContent,'Копирование…');
  finish();await copying;
  assert.equal(replacement.dataset.copyState,'success');
  assert.match(f.get('copyToast').textContent,/скопирован в буфер/);
  assert.equal(replacement.disabled,false);
  for(const fn of f.timers.values())fn();
  assert.equal(replacement.textContent,'Копировать');
  assert.equal(f.get('copyToast').hidden,true);
});
test('failed copy visibly reports the error and enables retry',async()=>{
  const f=fixture(),b=f.button('video1');
  f.context.action=async()=>{throw Error('clipboard denied')};
  await f.run("copyWithFeedback('video1',action)");
  assert.equal(b.dataset.copyState,'error');
  assert.equal(b.textContent,'Повторить');
  assert.equal(b.disabled,false);
  assert.match(f.get('copyToast').textContent,/clipboard denied/);
});
test('history clipboard write begins before the result arrives',async()=>{
  const f=fixture();let finish,started=false;
  f.context.fetch=()=>new Promise(resolve=>finish=resolve);
  f.context.navigator.clipboard.write=async items=>{
    started=true;
    const blob=await items[0].items['text/plain'];
    assert.equal(await blob.text(),'Test transcript');
  };
  const copying=f.run("copyHistoryText('video1')");
  assert.equal(started,true);
  finish({ok:true,json:async()=>({result:{text:'Test transcript'}})});
  await copying;
});
test('clipboard refusal does not report success',async()=>{
  const f=fixture();
  f.context.navigator.clipboard.writeText=async()=>{throw Error('denied')};
  await assert.rejects(f.run("copyText('text')"),/Браузер не разрешил/);
  await assert.rejects(f.run("copyText('   ')"),/пуст/);
});
test('repeated copy cancels previous reset timer',async()=>{
  const f=fixture(),b=f.button('video1');
  f.context.action=async()=>{};
  await f.run("copyWithFeedback('video1',action)");
  const oldTimers=[...f.timers.keys()];
  await f.run("copyWithFeedback('video1',action)");
  assert.equal(b.dataset.copyState,'success');
  assert.ok(oldTimers.every(id=>!f.timers.has(id)));
});
