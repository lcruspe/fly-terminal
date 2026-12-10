#!/usr/bin/env python3
"""Repair clipboard ordering and user-gesture handling in the Selkies WS backend."""
from pathlib import Path
import ast
import hashlib
import os
import shutil
import tempfile

MARK = "fly-terminal-clipboard-v1"

def once(src, old, new):
    if src.count(old) != 1:
        raise RuntimeError(f"Expected one clipboard anchor: {old[:90]!r}")
    return src.replace(old, new, 1)

def patch_input(src):
    if MARK in src:
        return src
    # Serialize clipboard writes with the existing keyboard worker, including multipart writes.
    anchor = '                try:\n                    if not self.is_wayland:'
    src = once(src, anchor, f'''                try:
                    # {MARK}
                    if msg_type == "fly_clipboard_write":
                        await flush_buffer()
                        await data()
                        continue
                    if not self.is_wayland:''')
    for name in ("_write_cw", "_write_cb", "_write_multipart"):
        src = once(src, f"asyncio.create_task({name}())", f'self.keyboard_queue.put_nowait(("fly_clipboard_write", {name}))')
    # Bind multipart closure locals before the next incoming message can replace them.
    src = once(src, "async def _write_multipart():", "async def _write_multipart(data=data, mime_type=mime_type):")
    ast.parse(src)
    return src

def patch_server(src):
    if MARK in src:
        return src
    anchor = '                        if self.input_handler and hasattr(\n'
    src = once(src, anchor, f'''                        # {MARK}: existing cr permission checks above also cover this request.
                        if message.startswith("cr,"):
                            import base64
                            request_id = message[3:]
                            if (len(request_id) <= 64 and request_id.isalnum()
                                    and self.input_handler.enable_clipboard in ("true", "out")):
                                await asyncio.wait_for(self.input_handler.keyboard_queue.join(), 2)
                                await asyncio.sleep(0.15)
                                value, mime = await self.input_handler.read_clipboard(use_binary=False)
                                if isinstance(value, str):
                                    payload = base64.b64encode(value.encode("utf-8")).decode("ascii")
                                    await websocket.send(f"fly_clipboard,{{request_id}},{{payload}}")
                            continue

''' + anchor)
    ast.parse(src)
    return src

def patch_bundle(src):
    if MARK in src:
        return src
    src = once(src, 'if(this.isComposing||s.isComposing||s.keyCode===229){un(s);return}',
        'if(this.isComposing||s.isComposing||s.keyCode===229){un(s);return}if(window.flyFallbackClipboard?.keydown(s,this)){un(s);return}/*'+MARK+'*/')
    # Adapter closes over the current WS and role/settings; rechecks socket on every action.
    anchor = 'm=new WebSocket(At.href),m.binaryType="arraybuffer";'
    src = once(src, anchor, anchor + '''window.flyFallbackClipboard.bind({
socket:()=>m,ready:()=>!o&&m?.readyState===WebSocket.OPEN,
inbound:()=>!!window.clipboard_enabled&&Jt,outbound:()=>Nt,
request:id=>m.send("cr,"+id),
paste:text=>{if(o||!Jt||!window.clipboard_enabled||m?.readyState!==WebSocket.OPEN||!text)return false;
const socket=m;tn(text).then(()=>{if(m!==socket||socket.readyState!==WebSocket.OPEN)return;
socket.send("kd,65507");socket.send("kd,118");socket.send("ku,118");socket.send("ku,65507")});return true}
});''')
    # No stale text pushed merely because the client regained focus. Binary flow unchanged.
    anchor = 'if(!Ma)navigator.clipboard.readText().then(Y=>{Y&&(tn(Y),console.log("Sent clipboard text on focus via sendClipboardData"))}).catch(Y=>{Y.name!=="NotFoundError"&&!Y.message.includes("not focused")&&console.warn(\x60Could not read text clipboard on focus: \x24{Y.name} - \x24{Y.message}\x60)});else try'
    src = once(src, anchor, 'if(!Ma)return;else try')
    # On reconnect, do not broadcast a stale remote snapshot into the local clipboard.
    src = once(src, 'm.send("cr"),console.log("[websockets] Sent initial clipboard request (cr) to server."),', '')
    # Use controller for text (including multipart); preserve upstream binary handling.
    src = once(src, 'navigator.clipboard.writeText(He).catch(Ue=>console.error("Could not copy server clipboard to local: "+Ue))', 'window.flyFallbackClipboard.receive(He)')
    src = once(src, 'navigator.clipboard.writeText(Q).catch(Ee=>console.error("Could not copy server clipboard text to local: "+Ee))', 'window.flyFallbackClipboard.receive(Q)')
    anchor = 'else if(Y.data.startsWith("clipboard,"))'
    src = once(src, anchor, 'else if(Y.data.startsWith("fly_clipboard,")){const [,id,b64]=Y.data.split(",");window.flyFallbackClipboard.response(id,new TextDecoder().decode(Uint8Array.from(atob(b64),c=>c.charCodeAt(0))))}' + anchor)
    return src

def transaction_server(src):
    marker = "fly-terminal-clipboard-transaction-v2"
    if marker in src:
        return src
    start = src.index("                        # fly-terminal-clipboard-v1: existing cr permission")
    end = src.index("                        if self.input_handler and hasattr(", start)
    src = src[:start] + """                        # fly-terminal-clipboard-transaction-v2: use existing cw/cr permission gates.
                        if message.startswith("cw,flypaste,"):
                            result = await fly_paste_session.handle(message, self.input_handler)
                            if result is not None:
                                await websocket.send(result)
                            continue
                        if message.startswith("cr,"):
                            request_id = message[3:]
                            if (0 < len(request_id) <= 64 and request_id.isalnum()
                                    and self.input_handler.enable_clipboard in ("true", "out")):
                                payload = await fly_copy_snapshot(self.input_handler)
                                if payload is not None:
                                    await websocket.send(f"fly_clipboard,{request_id},{payload}")
                            continue

""" + src[end:]
    src = once(src, "        client_display_id = None",
        "        from .fly_clipboard_protocol import PasteSession, copy_snapshot as fly_copy_snapshot\n"
        "        fly_paste_session = PasteSession()\n        client_display_id = None")
    ast.parse(src)
    return src

def transaction_bundle(src):
    marker = "fly-terminal-clipboard-transaction-v2"
    if marker in src:
        return src
    start = src.index("paste:text=>{if(o||!Jt")
    end = src.index("\n});", start)
    src = src[:start] + """paste:(text,id)=>{if(o||!Jt||!window.clipboard_enabled||m?.readyState!==WebSocket.OPEN||!text)return false;
const socket=m,bytes=new TextEncoder().encode(text),chunk=256*1024;
if(bytes.length>8*1024*1024)return false;
const count=Math.ceil(bytes.length/chunk);
try{for(let part=0;part<count;part++){let raw="";for(const b of bytes.subarray(part*chunk,(part+1)*chunk))raw+=String.fromCharCode(b);
socket.send("cw,flypaste,"+id+","+part+","+count+","+btoa(raw))}return true}catch(_){return false}}/*fly-terminal-clipboard-transaction-v2*/""" + src[end:]
    anchor = 'else if(Y.data.startsWith("fly_clipboard,"))'
    src = once(src, anchor, 'else if(Y.data.startsWith("fly_paste_result,")){const [,id,status]=Y.data.split(",");window.flyFallbackClipboard.pasteResult(id,status==="ok")}' + anchor)
    return src

def replace(path, text):
    if path.exists() and path.read_text() == text:
        return
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        if path.exists():
            shutil.copymode(path, tmp)
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def main():
    base = next(Path("/lsiopy/lib").glob("python*/site-packages/selkies/input_handler.py")).parent
    web = Path("/usr/share/selkies/web")
    index = web / "index.html"
    bundle = next(p for p in (web / "assets").glob("*.js") if "_handleKeyDown(s){" in p.read_text())
    paths = {base / "input_handler.py": patch_input((base / "input_handler.py").read_text()),
             base / "selkies.py": transaction_server(patch_server((base / "selkies.py").read_text())),
             bundle: transaction_bundle(patch_bundle(bundle.read_text()))}
    js = Path(__file__).with_name("selkies_clipboard.js").read_text()
    digest = hashlib.sha256((paths[bundle] + js).encode()).hexdigest()[:12]
    html = index.read_text()
    import re
    html = re.sub(r'<script src="\./fly-clipboard\.js(?:\?v=[^"]*)?"></script>', '', html)
    html = re.sub(r'(\./assets/' + re.escape(bundle.name) + r')(?:\?fly_clipboard=[^"]*)?', r'\1?fly_clipboard=' + digest, html)
    html = once(html, '<script type="module" crossorigin', f'<script src="./fly-clipboard.js?v={digest}"></script><script type="module" crossorigin')
    paths[base / "fly_clipboard_protocol.py"] = Path(__file__).with_name("selkies_clipboard_protocol.py").read_text()
    paths[web / "fly-clipboard.js"] = js
    paths[index] = html
    for path, content in paths.items():
        replace(path, content)
    print("Selkies text clipboard ready:", digest)

if __name__ == "__main__":
    main()
