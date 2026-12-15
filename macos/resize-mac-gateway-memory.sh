#!/bin/bash
# Host-specific maintenance: preserve the independent MacGateway VM and its network identity.
set -euo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
export LIMA_HOME='/Volumes/MacSSD — данные/Infrastructure/lima'
domain="gui/$(id -u)"
label=ai.kruspe.mac-gateway
plist="$HOME/Library/LaunchAgents/$label.plist"
yaml="$LIMA_HOME/ts/lima.yaml"
backup="$yaml.before-memory-$(date +%Y%m%d-%H%M%S)"
limactl=/opt/homebrew/bin/limactl
state(){ "$limactl" list --json | /opt/homebrew/bin/python3 -c 'import json,sys; print(next(d["status"] for d in map(json.loads,sys.stdin) if d["name"]=="ts"))'; }
check(){
  "$limactl" shell ts sh -ec 'for unit in tailscaled tailscaled-commander macgateway-proxy macgateway-auth commander-hub-proxy.socket mac-services-funnel.socket; do systemctl is-active "$unit" || exit 1; done; free -m; cat /proc/pressure/memory; tailscale status --peers=false' </dev/null || return 1
  for url in https://commander-hub.tail1c55c5.ts.net/ https://mac-gateway.tail1c55c5.ts.net/ https://mac-gateway.tail1c55c5.ts.net:8443/; do
    code="$(curl -ksS --max-time 10 -o /dev/null -w '%{http_code}' "$url")" || return 1
    case "$code" in 200|302|401) ;; *) return 1;; esac
    echo "$url $code"
  done
}
if [[ "${1:-}" = --check ]]; then
  test "$(state)" = Running
  check
  exit
fi
test "$#" = 0
test -f "$plist"
test "$(state)" = Running
grep -qx 'memory: 2GiB' "$yaml"
check
cp -p "$yaml" "$backup"
echo "Backup: $backup"
success=0
rollback(){
  rc=$?
  trap - EXIT
  if [[ "$success" != 1 ]]; then
    echo "Resize failed; restoring original configuration (exit $rc)"
    if [[ "$(state 2>/dev/null || true)" = Running ]]; then "$limactl" stop ts || true; fi
    if [[ "$(state 2>/dev/null || true)" = Stopped ]]; then
      cp -p "$backup" "$yaml"
      "$limactl" start --tty=false --timeout 120s ts || true
    fi
  fi
  if ! launchctl print "$domain/$label" >/dev/null 2>&1; then
    if ! launchctl bootstrap "$domain" "$plist"; then
      echo "ERROR: failed to restore Gateway LaunchAgent" >&2
      rc=1
    fi
  fi
  if [[ "$success" = 1 && "$rc" = 0 ]]; then echo "RESIZE PASSED"; else echo "RESIZE FAILED; inspect rollback status"; fi
  exit "$rc"
}
trap rollback EXIT
launchctl bootout "$domain/$label"
if [[ "$(state)" != Stopped ]]; then "$limactl" stop ts; fi
test "$(state)" = Stopped
"$limactl" edit --tty=false --memory 1 ts
"$limactl" start --tty=false --timeout 120s ts
test "$(state)" = Running
grep -qx 'memory: 1GiB' "$yaml"
for i in {1..12}; do if check; then success=1; break; fi; sleep 5; done
test "$success" = 1
