from pathlib import Path
import hashlib
import re
import shutil
root = Path("/opt/fly-terminal-downloads")
web = Path("/usr/share/selkies/web")
shutil.copyfile(root / "client.js", web / "fly-downloads.js")
index = web / "index.html"
html = index.read_text()
digest = hashlib.sha256((root / "client.js").read_bytes()).hexdigest()[:12]
marker = f'<script defer src="./fly-downloads.js?v={digest}"></script>'
tag = r'<script defer src="\./fly-downloads\.js(?:\?v=[^"]*)?"></script>'
if re.search(tag, html):
    updated = re.sub(tag, lambda _: marker, html, count=1)
else:
    updated = html.replace("</head>", marker + "</head>", 1)
if updated != html:
    index.write_text(updated)
nginx = Path("/etc/nginx/sites-available/default")
text = nginx.read_text()
if "location /fly-downloads/" not in text:
    text = text.replace("  location / {", """  location /fly-downloads/ {
    proxy_pass http://127.0.0.1:8789;
    proxy_http_version 1.1;
    proxy_buffering off;
    proxy_read_timeout 3600s;
  }
  location / {""")
    nginx.write_text(text)
