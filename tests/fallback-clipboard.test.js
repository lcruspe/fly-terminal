const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require('node:path').join(__dirname, '../tools/selkies_clipboard.js'), 'utf8');
function setup(read = async () => 'Привет 🌍\n123') {
  const pasted = [], copied = [], requests = [], nodes = [];
  function el() { return {style:{},append(...x){this.children=x},focus(){},select(){}}; }
  const ctx = {window:{},document:{hasFocus:()=>true,visibilityState:'visible',createElement:el,body:{append:n=>nodes.push(n)}},
    navigator:{clipboard:{readText:read,writeText:async text=>copied.push(text)}},Blob,Promise,Math,Date,queueMicrotask,setTimeout,clearTimeout};
  vm.runInNewContext(source,ctx);
  const api=ctx.window.flyFallbackClipboard, socket={}, input={resetKeyboard(){}};
  const transport={socket:()=>socket,ready:()=>true,inbound:()=>true,outbound:()=>true,
    paste:(text,id)=>(pasted.push(text),requests.push(id),true),request:id=>requests.push(id)};
  api.bind(transport);
  return {api,input,transport,pasted,copied,requests,nodes,ctx};
}
const key=code=>({code,ctrlKey:true});
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test('paste reads fresh UTF-8 text for every gesture and ignores own echo', async()=>{
  let count=0; const h=setup(async()=> 'Привет '+ ++count);
  assert.equal(h.api.keydown(key('KeyV'),h.input),true);
  await tick(); h.api.receive('Привет 1'); h.api.pasteResult(h.requests[0],true);
  assert.equal(h.api.keydown(key('KeyV'),h.input),true);
  await tick(); h.api.receive('Привет 2'); h.api.pasteResult(h.requests[1],true);
  assert.deepEqual(h.pasted,['Привет 1','Привет 2']); assert.deepEqual(h.copied,[]);
});
test('copy uses correlated response, including same text on repeated copy',async()=>{
  const h=setup();
  for(let i=0;i<2;i++) {
    assert.equal(h.api.keydown(key('KeyC'),h.input),false); await tick();
    h.api.receive('stale'); h.api.response('wrong-id','incorrect');
    h.api.response(h.requests[i],'копия'); await tick();
  }
  assert.deepEqual(h.copied,['копия','копия']);
});
test('paste denial does not insert old clipboard data',async()=>{
  const h=setup(async()=>{throw Error('denied')});
  h.api.keydown(key('KeyV'),h.input); await tick();
  assert.deepEqual(h.pasted,[]); assert.equal(h.nodes.length,1);
  assert.equal(h.nodes[0].className,'allow-native-input');
});
test('reconnect during clipboard read prevents sending to a different socket',async()=>{
  let resolve; const h=setup(()=>new Promise(r=>resolve=r));
  h.api.keydown(key('KeyV'),h.input); h.api.bind({...h.transport,socket:()=>({})});
  resolve('old'); await tick();
  assert.deepEqual(h.pasted,[]);
});
test('Safari-style promised ClipboardItem is reserved during copy gesture',async()=>{
  const h=setup(); let reserved, data;
  h.ctx.ClipboardItem=class {constructor(items){this.items=items}};
  h.ctx.navigator.clipboard.write=items=>{reserved=true;data=items[0].items['text/plain'];return data.then(()=>{})};
  h.api.keydown(key('KeyC'),h.input); assert.equal(reserved,true);
  await tick(); h.api.response(h.requests[0],'кириллица'); assert.equal(await (await data).text(),'кириллица');
});

test('failed paste shows text for explicit retry instead of silent success', async()=>{
  const h=setup();
  h.api.keydown(key('KeyV'),h.input); await tick();
  h.api.pasteResult(h.requests[0],false);
  assert.equal(h.nodes.length,1);
  assert.equal(h.nodes[0].children[1].value,'Привет 🌍\n123');
});
