#!/bin/bash
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd -P)"
python=/opt/homebrew/bin/python3
label=com.fly-terminal.colima-idle-watchdog
domain="gui/$(id -u)"
plist="$HOME/Library/LaunchAgents/$label.plist"
base="$HOME/Library/Application Support/FlyTerminal/colima-watchdog"
mkdir -p "$base" "$(dirname "$plist")"
chmod 700 "$base"
"$python" "$root/idle-watchdog.py" --probe
"$python" - "$plist" "$root/idle-watchdog.py" "$base" "$label" "$python" <<'PY'
import os, plistlib, sys
from pathlib import Path
plist, script, base, label, python = sys.argv[1:]
data = dict(Label=label, ProgramArguments=[python, script], RunAtLoad=True,
            StartInterval=60, StandardOutPath=base+"/launchd.log",
            StandardErrorPath=base+"/launchd.log",
            EnvironmentVariables={"PATH":"/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"})
p=Path(plist)
tmp=p.with_suffix(".tmp")
tmp.write_bytes(plistlib.dumps(data))
os.chmod(tmp, 0o600)
tmp.replace(p)
PY
plutil -lint "$plist"
if launchctl print "$domain/$label" >/dev/null 2>&1; then
  launchctl bootout "$domain/$label"
fi
launchctl bootstrap "$domain" "$plist"
echo "Installed $label"
