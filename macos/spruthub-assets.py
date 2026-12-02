"""Serve the upstream Sprut.Hub app bundle with an isolated curtain-tile override."""
import http.client
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TARGET_HOST = os.environ.get("FLY_SPRUTHUB_TARGET_HOST", "192.168.1.100")
TARGET_PORT = int(os.environ.get("FLY_SPRUTHUB_TARGET_PORT", "80"))
ASSET_HOST = "127.0.0.1"
ASSET_PORT = int(os.environ.get("FLY_SPRUTHUB_ASSET_PORT", "7694"))
ASSET_PATH = re.compile(r"/js/app\.[a-fA-F0-9]+\.js")
COMPONENT = '__name:"ServiceCardPosition"'
START = 'setup(e,{emit:n}){'
END = 'function g(){a("detail",{aId:t.service.aId,sId:t.service.sId})}'
LOGIC = Path(__file__).with_name("spruthub-cover-click.js").read_text()
# Keep the stock behaviour for Door/Window, missing STOP capabilities, and unknown values.
OVERRIDE = r"""
const t=e,a=n,{t:o}=(0,I.s9)(),i=Js((0,p.EW)(()=>t.service),(0,p.EW)(()=>qo.A.CurrentPosition)),r=Js((0,p.EW)(()=>t.service),(0,p.EW)(()=>qo.A.TargetPosition)),s=(0,p.EW)(()=> (0,Zo._Z)(i.value?.control.value)),l=(0,p.EW)(()=> (0,Zo._Z)(r.value?.control.value)),c=(0,p.EW)(()=>0!==s.value),u=(0,p.EW)(()=> (c.value?t.iconOn:t.iconOff)||ma.icon(t.service.type));
const motor=Js((0,p.EW)(()=>t.service),(0,p.EW)(()=>qo.A.PositionState)),command=Js((0,p.EW)(()=>t.service),(0,p.EW)(()=>qo.A.C_TargetPositionState));
const state=(0,p.EW)(()=>motor.value?.control.value?.intValue);
const enabled=(0,p.EW)(()=>t.service.type===ca.WindowCovering&&command.value?.control.write&&[0,1,2].every(x=>command.value.control.validValues?.some(v=>v.checked!==false&&v.value?.intValue===x)));
const inverted=(0,p.EW)(()=>t.service.aId===56&&t.service.sId===13);
const key="sprut.cover.last."+t.service.aId+"."+t.service.sId;
let previous=null;try{let v=sessionStorage.getItem(key);if(v==="0"||v==="1")previous=Number(v)}catch{}
const memory=createCoverClickState(previous);
function remember(){try{if(memory.lastDirection===0||memory.lastDirection===1)sessionStorage.setItem(key,String(memory.lastDirection))}catch{}}
(0,p.wB)(state,x=>{if(enabled.value){observeCoverState(memory,x);remember()}},{immediate:true});
const d=(0,p.EW)(()=>enabled.value&&[0,1,2].includes(state.value)?state.value===(inverted.value?0:1):l.value>s.value),m=(0,p.EW)(()=>enabled.value&&[0,1,2].includes(state.value)?state.value===(inverted.value?1:0):l.value<s.value);
const v=(0,p.EW)(()=>d.value?o(`service.${Xr()(t.service.type)}.opening`):m.value?o(`service.${Xr()(t.service.type)}.closing`):0===s.value?o(`service.${Xr()(t.service.type)}.closed`):100===s.value?o(`service.${Xr()(t.service.type)}.opened`):o(`service.${Xr()(t.service.type)}.percent`,{value:s.value})),f=(0,p.EW)(()=>enabled.value&&[0,1,2].includes(state.value)?state.value!==2:l.value!==s.value);
function h(){
 if(enabled.value){
   const cmd=coverClick(memory,state.value,s.value,inverted.value,Date.now());
   if(cmd===null)return;
   remember();
   a("change",{aId:t.service.aId,sId:t.service.sId,cId:command.value.cId,control:{value:{intValue:cmd}}});
   return;
 }
 if(r.value){let e=0;e=m.value?100:d.value||c.value?0:100,a("change",{aId:t.service.aId,sId:t.service.sId,cId:r.value.cId,control:{value:{[(0,Zo.qA)(r.value.control.value)]:e}}})}
}
"""

def patch_bundle(source):
    """Fail closed to unmodified source when the upstream component changes."""
    if source.count(COMPONENT) != 1:
        return source, False
    begin = source.index(COMPONENT)
    marker = source.find(START, begin)
    if marker < 0 or marker - begin > 250:
        return source, False
    start = marker + len(START)
    end = source.find(END, start)
    old = source[start:end]
    if end < 0 or len(old) > 6000 or 'qo.A.CurrentPosition' not in old or 'qo.A.TargetPosition' not in old or 'function h()' not in old or 'a("change"' not in old:
        return source, False
    return source[:start] + LOGIC + OVERRIDE + source[end:], True

class AssetHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.serve_asset(False)
    def do_HEAD(self):
        self.serve_asset(True)
    def serve_asset(self, head):
        path = self.path.partition("?")[0]
        if not ASSET_PATH.fullmatch(path):
            self.send_error(404)
            return
        conn = http.client.HTTPConnection(TARGET_HOST, TARGET_PORT, timeout=15)
        try:
            conn.request("GET", path, headers={"Accept-Encoding": "identity"})
            response = conn.getresponse()
            body = response.read(10 * 1024 * 1024 + 1)
            if len(body) > 10 * 1024 * 1024:
                raise ValueError("bundle too large")
            patched = False
            if response.status == 200:
                source = body.decode("utf-8")
                source, patched = patch_bundle(source)
                body = source.encode("utf-8")
            self.send_response(response.status)
            self.send_header("Content-Type", response.getheader("Content-Type", "application/javascript"))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Sprut-Cover-Click", "enabled" if patched else "upstream")
            self.end_headers()
            if not head:
                self.wfile.write(body)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            self.log_error("asset fetch: %s", exc)
            self.send_error(502)
        finally:
            conn.close()

def serve_assets():
    with ThreadingHTTPServer((ASSET_HOST, ASSET_PORT), AssetHandler) as server:
        server.serve_forever()

if __name__ == "__main__":
    serve_assets()
