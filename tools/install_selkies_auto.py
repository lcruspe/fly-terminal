"""Install the independent Gateway stream controller without restarting Selkies."""
import argparse
import hashlib
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

MARKER = "fly-terminal-fallback-auto-v1"
OLD = "fly-terminal-performance-profile-v1"
PREFIX = "fly-terminal-browser-prefix-websocket-v1"
STATS = "fly-terminal-fallback-stats-v1"

def patch_bundle(code):
    patches = [
        (PREFIX, 'f=window.location.pathname.endsWith("/")&&window.location.pathname.split("/")[1]||"webrtc",',
         'f=function(){var p=window.location.pathname;var v=p.endsWith("/")&&p.split("/")[1]||"webrtc";return v==="browser"?"websocket":v}(),'),
        (STATS, 'window.parent.postMessage({type:"stats",data:S},window.location.origin)',
         'window.parent.postMessage({type:"stats",data:S},window.location.origin),window.parent!==window&&window.postMessage({type:"stats",data:S},window.location.origin)'),
    ]
    for marker, old, new in patches:
        if marker not in code:
            if code.count(old) != 1:
                raise RuntimeError("Incompatible Selkies dashboard: " + marker)
            code = code.replace(old, new + f"/*{marker}*/", 1)
    return code


def install(directory, source):
    htmlfile = directory / "index.html"
    html = htmlfile.read_text()
    rx = r'<script\b(?=[^>]*\btype="module")[^>]*\bsrc="([^"]+)"[^>]*>'
    tag = re.search(rx, html)
    if not tag:
        raise RuntimeError("Selkies dashboard module not found")
    rel = urlsplit(tag[1]).path
    if not re.fullmatch(r'\./assets/[a-zA-Z0-9_-]+\.js', rel):
        raise RuntimeError("Unexpected Selkies dashboard module")
    code = (directory / rel).read_text()
    for signature in ('case"getStats"', 'type:"serverSettings"', 'type:"settings",settings:', 'isVideoPipelineActive', 'h264_crf', 'framerate'):
        if signature not in code:
            raise RuntimeError("Incompatible Selkies dashboard: " + signature)
    code = patch_bundle(code)
    for id_ in (MARKER, OLD):
        html = re.sub(r'<script id="' + re.escape(id_) + r'"[^>]*>.*?</script>\s*', '', html, flags=re.S)
    # Retain an inert v1 marker so older launch scripts won't reintroduce the static profile.
    tag = re.search(rx, html)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()[:12]
    asset = directory / "fly-fallback-auto.js"
    touch_replace(asset, source.read_bytes())
    insertion = (f'<script id="{OLD}" type="application/json">{{}}</script>'
                 f'<script id="{MARKER}" src="./{asset.name}?v={digest}"></script>')
    # Version the modified module as well as the controller; a cached stock bundle
    # would omit iframe stats and the /browser/ WebSocket route.
    bundle_digest = hashlib.sha256(code.encode()).hexdigest()[:12]
    module = tag.group(0).replace(tag[1], rel + "?fly_auto=" + bundle_digest)
    result = html[:tag.start()] + insertion + module + html[tag.end():]
    touch_replace(directory / rel, code.encode())
    touch_replace(htmlfile, result.encode())
    return digest

def touch_replace(dest, data):
    if dest.exists() and dest.read_bytes() == data:
        return
    temp = dest.with_name(f".{dest.name}.{os.getpid()}.tmp")
    try:
        temp.write_bytes(data)
        temp.chmod(0o644)
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("source", type=Path)
    args = p.parse_args()
    print("Fallback Auto asset:", install(args.directory, args.source))
