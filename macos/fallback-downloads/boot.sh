#!/bin/bash
# LSIO regenerates the dashboard in init-nginx at every start. Restore all
# project web assets in one ordered worker after nginx starts, not in /tmp.
# Custom init runs before svc-selkies; enable its supported rate-control mode.
if [ -f /opt/fly-terminal-selkies/install_selkies_auto.py ]; then
  printf 'true' > /run/s6/container_environment/SELKIES_ENABLE_RATE_CONTROL
fi
(
  for _ in $(seq 1 120); do
    if ss -ltn | grep -q ":${CUSTOM_PORT:-3000} "; then
      base=/opt/fly-terminal-selkies
      if [ -f "$base/install_selkies_auto.py" ]; then
        python3 "$base/install_selkies_auto.py" /usr/share/selkies/web "$base/selkies_auto.js" || echo 'ERROR: Fallback Auto restore failed' >&2
        python3 "$base/patch_selkies_clipboard.py" || echo 'ERROR: Fallback clipboard restore failed' >&2
      fi
      /bin/bash /opt/fly-terminal-downloads/start.sh
      nginx -t && nginx -s reload
      exit
    fi
    sleep 1
  done
  echo 'ERROR: Fallback web restore: nginx readiness timeout' >&2
) >>/tmp/fly-downloads-boot.log 2>&1 &
