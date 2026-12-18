#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CONFIG_DIR="${HOME}/.config/fly-terminal-mac"
ENV_FILE="${CONFIG_DIR}/fly-terminal.env"

if [ ! -f "${ENV_FILE}" ]; then
  echo "Missing env file: ${ENV_FILE}" >&2
  exit 1
fi

set -a
. "${ENV_FILE}"
set +a

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

FLY_BROWSER_ENABLED="${FLY_BROWSER_ENABLED:-0}"
[ "${FLY_BROWSER_ENABLED}" = "1" ] || exit 0

FLY_BROWSER_IMAGE="${FLY_BROWSER_IMAGE:-lscr.io/linuxserver/chromium:latest}"
FLY_BROWSER_HOST_PORT="${FLY_BROWSER_HOST_PORT:-7690}"
FLY_BROWSER_CONTAINER_PORT="${FLY_BROWSER_CONTAINER_PORT:-3000}"
FLY_BROWSER_PROFILE_DIR="${FLY_BROWSER_PROFILE_DIR:-${HOME}/.local/share/fly-terminal/browser-profile}"
FLY_BROWSER_CONTAINER_NAME="${FLY_BROWSER_CONTAINER_NAME:-fly-terminal-browser}"
FLY_BROWSER_PROFILE_VOLUME="${FLY_BROWSER_PROFILE_VOLUME:-fly-terminal-browser-profile}"
FLY_TERMINAL_DOCUMENTS_DIR="${FLY_TERMINAL_DOCUMENTS_DIR:-${HOME}/Documents}"
FLY_BROWSER_PASSWORD="${FLY_BROWSER_PASSWORD:-${TERMINAL_PASSWORD:-password}}"
FLY_BROWSER_CHROME_PROFILE_DIR="${FLY_BROWSER_CHROME_PROFILE_DIR:-/config/.config/chromium}"
FLY_BROWSER_CHROME_CLI="${FLY_BROWSER_CHROME_CLI:-${FLY_BROWSER_CHROME_PROFILE_DIR} --no-default-browser-check --disable-dev-shm-usage --disable-field-trial-config --password-store=basic}"
# CDP is accessible only inside the container; sequential downloads can be relayed safely.
FLY_BROWSER_CHROME_CLI="${FLY_BROWSER_CHROME_CLI} --remote-debugging-address=127.0.0.1 --remote-debugging-port=9222 --disable-features=ParallelDownloading"

wait_for_docker() {
  local timeout="${FLY_BROWSER_DOCKER_WAIT_SECONDS:-180}"
  local start now
  start="$(date +%s)"

  while ! docker info >/dev/null 2>&1; do
    now="$(date +%s)"
    if [ $((now - start)) -ge "$timeout" ]; then
      echo "Docker daemon is not ready after ${timeout}s." >&2
      docker info >/dev/null
      return 1
    fi
    sleep 2
  done
}

install_selkies_auto() {
  local tool_path="${SCRIPT_DIR}/../tools"
  local dest=/opt/fly-terminal-selkies
  local attempt file
  for attempt in {1..30}; do
    docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -f /usr/share/selkies/web/index.html 2>/dev/null && break
    sleep 1
  done
  docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -f /usr/share/selkies/web/index.html || return 0
  docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" mkdir -p "$dest"
  for file in selkies_auto.js install_selkies_auto.py patch_selkies_clipboard.py selkies_clipboard.js selkies_clipboard_protocol.py; do
    docker cp "${tool_path}/${file}" "${FLY_BROWSER_CONTAINER_NAME}:${dest}/${file}"
  done
  docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" python3 "$dest/install_selkies_auto.py" /usr/share/selkies/web "$dest/selkies_auto.js" || {
    echo "ERROR: Fallback Auto installation failed; continuing browser startup" >&2
    return 0
  }
}

patch_selkies_nginx_websocket_port() {
  docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -f /etc/nginx/sites-enabled/default || return 0
  docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" sh -lc '
if ss -ltn | grep -q ":8082 " && ! ss -ltn | grep -q ":8081 "; then
  python3 - <<'"'"'PY'"'"'
from pathlib import Path

path = Path("/etc/nginx/sites-enabled/default")
text = path.read_text()
updated = text.replace("127.0.0.1:8081", "127.0.0.1:8082")
if updated != text:
    path.write_text(updated)
PY
  nginx -t >/dev/null 2>&1 && s6-svc -r /run/service/svc-nginx 2>/dev/null || nginx -s reload
fi
'
}

container_has_required_settings() {
  local env_dump documents_label documents_mode
  env_dump="$(docker inspect "${FLY_BROWSER_CONTAINER_NAME}" --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null)" || return 1
  documents_label="$(docker inspect "${FLY_BROWSER_CONTAINER_NAME}" --format '{{index .Config.Labels "fly-terminal.documents-dir"}}' 2>/dev/null)" || return 1
  documents_mode="$(docker inspect "${FLY_BROWSER_CONTAINER_NAME}" --format '{{index .Config.Labels "fly-terminal.documents-mode"}}' 2>/dev/null)" || return 1
  grep -qx 'SELKIES_AUDIO_ENABLED=false|locked' <<<"${env_dump}" &&
    grep -qx 'SELKIES_MICROPHONE_ENABLED=false|locked' <<<"${env_dump}" &&
    grep -qx 'SELKIES_USE_BROWSER_CURSORS=true' <<<"${env_dump}" &&
    grep -qx "CHROME_CLI=${FLY_BROWSER_CHROME_CLI}" <<<"${env_dump}" &&
    [ "${documents_label}" = "${FLY_TERMINAL_DOCUMENTS_DIR}" ] &&
    [ "${documents_mode}" = "copy" ]
}

ensure_container_restart_policy() {
  docker update --restart unless-stopped "${FLY_BROWSER_CONTAINER_NAME}" >/dev/null
}

patch_kasmvnc_html() {
  docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -f /usr/share/kasmvnc/www/index.html || return 0
  docker exec -i -u root "${FLY_BROWSER_CONTAINER_NAME}" python3 - <<'PY'
from pathlib import Path

path = Path("/usr/share/kasmvnc/www/index.html")
html = path.read_text()
marker = "fly-terminal-kasmvnc-error-suppressor"
if marker in html:
    raise SystemExit(0)

target = '<script type="module" crossorigin src="./main.bundle.js"></script>'
if target not in html:
    raise SystemExit("KasmVNC main bundle tag not found")

patch = '''<script id="fly-terminal-kasmvnc-error-suppressor">
(function () {
  function isKasmTransientError(value) {
    var text = String(value && (value.message || value.reason || value.error || value) || "");
    return text.indexOf("lastActiveAt") !== -1 ||
      text.indexOf("Cannot read properties of undefined") !== -1;
  }

  function hideKasmErrorDialog() {
    try {
      var dialog = document.getElementById("noVNC_fallback_error");
      var message = document.getElementById("noVNC_fallback_errormsg");
      if (!dialog) return;
      if (!message || isKasmTransientError(message.textContent)) {
        dialog.style.setProperty("display", "none", "important");
        dialog.setAttribute("aria-hidden", "true");
      }
    } catch (_) {}
  }

  window.addEventListener("error", function (event) {
    if (!isKasmTransientError(event && (event.error || event.message))) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    hideKasmErrorDialog();
    return true;
  }, true);

  window.addEventListener("unhandledrejection", function (event) {
    if (!isKasmTransientError(event && event.reason)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    hideKasmErrorDialog();
    return true;
  }, true);

  if (document.documentElement) {
    new MutationObserver(hideKasmErrorDialog).observe(document.documentElement, {
      childList: true,
      subtree: true
    });
  }
})();
</script>'''

path.write_text(html.replace(target, patch + target, 1))
PY
}

start_kasm_chrome() {
  docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -f /usr/share/kasmvnc/www/index.html || return 0
  docker exec -d "${FLY_BROWSER_CONTAINER_NAME}" sh -lc '
export DISPLAY="${DISPLAY:-:1}"
export HOME="${HOME:-/home/kasm-user}"

for _ in $(seq 1 30); do
  xset q >/dev/null 2>&1 && break
  sleep 1
done

ps -eo pid=,args= |
  awk "/systemctl --user list-jobs/ && !/awk/ { print \$1 }" |
  xargs -r kill 2>/dev/null || true

(
  for _ in $(seq 1 30); do
    ps -eo pid=,args= |
      awk "/systemctl --user list-jobs/ && !/awk/ { print \$1 }" |
      xargs -r kill 2>/dev/null || true
    sleep 1
  done
) >/tmp/fly-terminal-systemctl-watchdog.log 2>&1 &

if ps -eo args= |
  awk "/\\/opt\\/google\\/chrome\\/chrome / && !/sh -lc/ && !/awk/ { found = 1 } END { exit found ? 0 : 1 }"; then
  exit 0
fi

exec /usr/bin/google-chrome \
  --no-first-run \
  --disable-dev-shm-usage \
  --start-maximized \
  --single-process \
  --no-zygote \
  --disable-gpu \
  --disable-software-rasterizer \
  --disable-crash-reporter \
  --disable-crashpad \
  --disable-breakpad \
  --noerrdialogs \
  >/tmp/fly-terminal-chrome.log 2>&1
'
}

install_linuxserver_chromium_singleton() {
  docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -x /usr/bin/wrapped-chromium || return 0
  docker exec -i -u root "${FLY_BROWSER_CONTAINER_NAME}" python3 - <<'PYINSTALL'
from pathlib import Path
import os
import pwd
import tempfile

base = Path("/config/.config")
owner = pwd.getpwnam("abc")
launcher = base / "fly-terminal-chromium"
script = r'''#!/bin/bash
set -euo pipefail
export HOME=/config
export DISPLAY="${DISPLAY:-:1}"

if [[ "${1:-}" != --locked ]]; then
  # Only the supervisor holds the lock; Chromium helpers cannot inherit it.
  exec flock -n -E 0 --close "$HOME/.config/fly-terminal-chromium.lock" "$0" --locked
fi

# Adopt a Chromium started before this launcher was installed.
if ps -eo stat=,comm=,args= | awk '
  $1 !~ /^Z/ && $2 == "chromium" && $3 == "/usr/lib/chromium/chromium" &&
  $0 !~ /[[:space:]]--type=/ { found=1 }
  END { exit !found }
'; then
  exit 0
fi

for _ in {1..30}; do
  xset q >/dev/null 2>&1 && break
  sleep 1
done
read -r -a chrome_args <<< "${CHROME_CLI:?Missing Chromium configuration}"
exec /usr/bin/wrapped-chromium "${chrome_args[@]}"
'''

def write(path, content, mode):
    if path.is_file() and path.read_text() == content:
        return
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)
            os.fchmod(f.fileno(), mode)
            os.fchown(f.fileno(), owner.pw_uid, owner.pw_gid)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

openbox = base / "openbox"
openbox.mkdir(parents=True, exist_ok=True)
os.chown(openbox, owner.pw_uid, owner.pw_gid)
write(launcher, script, 0o755)
autostart = openbox / "autostart"
autostart_text = autostart.read_text() if autostart.exists() else Path("/defaults/autostart").read_text()
autostart_new = autostart_text.replace("wrapped-chromium ${CHROME_CLI}", str(launcher))
menu = openbox / "menu.xml"
menu_text = menu.read_text() if menu.exists() else Path("/defaults/menu.xml").read_text()
menu_new = menu_text.replace("<command>/usr/bin/wrapped-chromium</command>", f"<command>{launcher}</command>")
if str(launcher) not in autostart_new or str(launcher) not in menu_new:
    raise SystemExit("Openbox Chromium startup does not match expected configuration")
write(autostart, autostart_new, 0o644)
write(menu, menu_new, 0o644)
PYINSTALL
}

start_linuxserver_chromium() {
  docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -x /usr/bin/wrapped-chromium || return 0
  install_linuxserver_chromium_singleton
  docker exec -d -u abc "${FLY_BROWSER_CONTAINER_NAME}" /config/.config/fly-terminal-chromium
}

ensure_linuxserver_download_directory() {
  docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -x /usr/bin/chromium || return 0
  docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" sh -lc '
set -eu
mkdir -p /config/Downloads
chown abc:dialout /config/Downloads
chmod u+rwx,go+rx /config/Downloads
'
}

install_fallback_download_bridge() {
  docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -f /usr/share/selkies/web/index.html || return 0
  local source="${SCRIPT_DIR}/fallback-downloads"
  docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" mkdir -p /opt/fly-terminal-downloads /custom-cont-init.d
  for file in bridge.py client.js install.py start.sh boot.sh; do
    docker cp "${source}/${file}" "${FLY_BROWSER_CONTAINER_NAME}:/opt/fly-terminal-downloads/${file}"
  done
  docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" sh -lc '
    install -m 755 /opt/fly-terminal-downloads/boot.sh /custom-cont-init.d/90-fly-downloads
    /bin/bash /opt/fly-terminal-downloads/start.sh
    nginx -t || exit 1
    for _ in $(seq 1 20); do
      nginx -s reload 2>/dev/null && exit 0
      sleep .5
    done
    exit 1
  '
}

sync_linuxserver_document_files() {
  docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -x /usr/bin/chromium || return 0
  docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" mkdir -p /config/Documents
  find "${FLY_TERMINAL_DOCUMENTS_DIR}" -maxdepth 1 -type f -print0 |
    while IFS= read -r -d '' document_path; do
      local document_name="${document_path:t}"
      if ! docker cp "${document_path}" "${FLY_BROWSER_CONTAINER_NAME}:/config/Documents/"; then
        docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" \
          rm -f -- "/config/Documents/${document_name}" 2>/dev/null || true
        echo "WARNING: document is unavailable and was not copied: ${document_name}" >&2
      fi
    done
  docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" sh -lc '
chown -R abc:dialout /config/Documents
find /config/Documents -type d -exec chmod u+rwx,go+rx {} +
find /config/Documents -type f -exec chmod u+rw,go+r {} +
'
}

unblock_linuxserver_selkies() {
  docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -d /run/service/svc-selkies || return 0
  docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" sh -lc '
touch /dev/shm/audio.lock
s6-svc -r /run/service/svc-selkies 2>/dev/null || true
'
}

patch_selkies_input() {
  # Patch Selkies input_handler.py so Cyrillic text is batched and not dropped.
  # Uses tools/patch_selkies_xtest.py copied into the container.
  local script_src="${SCRIPT_DIR}/../tools/patch_selkies_xtest.py"
  if [ ! -f "$script_src" ]; then
    echo "WARNING: patch_selkies_xtest.py not found, skipping." >&2
    return 0
  fi
  docker cp "$script_src" "${FLY_BROWSER_CONTAINER_NAME}:/tmp/patch_selkies_xtest.py" 2>/dev/null || true
  if docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" python3 /tmp/patch_selkies_xtest.py 2>&1; then
    echo "selkies input: optimized handler ready"
    # Clipboard shares the ordered input worker and must be installed after it.
    docker cp "${SCRIPT_DIR}/../tools/patch_selkies_clipboard.py" "${FLY_BROWSER_CONTAINER_NAME}:/tmp/patch_selkies_clipboard.py"
    docker cp "${SCRIPT_DIR}/../tools/selkies_clipboard.js" "${FLY_BROWSER_CONTAINER_NAME}:/tmp/selkies_clipboard.js"
    docker cp "${SCRIPT_DIR}/../tools/selkies_clipboard_protocol.py" "${FLY_BROWSER_CONTAINER_NAME}:/tmp/selkies_clipboard_protocol.py"
    docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" python3 /tmp/patch_selkies_clipboard.py
    # Restart svc-selkies to reload the patched module
    if docker exec "${FLY_BROWSER_CONTAINER_NAME}" test -d /run/service/svc-selkies 2>/dev/null; then
      docker exec -u root "${FLY_BROWSER_CONTAINER_NAME}" s6-svc -r /run/service/svc-selkies 2>/dev/null || true
    fi
  else
    echo "WARNING: selkies input patch skipped (already patched or file not found)" >&2
  fi
}

mkdir -p "${FLY_BROWSER_PROFILE_DIR}" "${FLY_TERMINAL_DOCUMENTS_DIR}"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is required for fly-terminal browser module." >&2
  exit 1
fi

wait_for_docker

if docker ps --format '{{.Names}}' | grep -qx "${FLY_BROWSER_CONTAINER_NAME}"; then
  if container_has_required_settings; then
    ensure_container_restart_policy
    patch_kasmvnc_html
    install_selkies_auto
    patch_selkies_nginx_websocket_port
    patch_selkies_input
    ensure_linuxserver_download_directory
    install_fallback_download_bridge
    sync_linuxserver_document_files
    start_kasm_chrome
    start_linuxserver_chromium
    unblock_linuxserver_selkies
    exit 0
  fi
  docker rm -f "${FLY_BROWSER_CONTAINER_NAME}" >/dev/null
fi

if docker ps -a --format '{{.Names}}' | grep -qx "${FLY_BROWSER_CONTAINER_NAME}"; then
  docker rm -f "${FLY_BROWSER_CONTAINER_NAME}" >/dev/null
fi

docker volume create "${FLY_BROWSER_PROFILE_VOLUME}" >/dev/null

case "${FLY_BROWSER_IMAGE}" in
  lscr.io/linuxserver/chromium*|linuxserver/chromium*)
    docker run -d \
      --name "${FLY_BROWSER_CONTAINER_NAME}" \
      --restart unless-stopped \
      --label "fly-terminal.documents-dir=${FLY_TERMINAL_DOCUMENTS_DIR}" \
      --label "fly-terminal.documents-mode=copy" \
      --shm-size=1g \
      -p "127.0.0.1:${FLY_BROWSER_HOST_PORT}:${FLY_BROWSER_CONTAINER_PORT}" \
      -e "PUID=$(id -u)" \
      -e "PGID=$(id -g)" \
      -e "TZ=${TZ:-Europe/Moscow}" \
      -e "TITLE=Chromium" \
      -e "PIXELFLUX_WAYLAND=false" \
      -e "SELKIES_AUDIO_ENABLED=false|locked" \
      -e "SELKIES_MICROPHONE_ENABLED=false|locked" \
      -e "SELKIES_USE_BROWSER_CURSORS=true" \
      -e "SELKIES_ENABLE_RATE_CONTROL=true" \
      -e "CHROME_CLI=${FLY_BROWSER_CHROME_CLI}" \
      -v "${FLY_BROWSER_PROFILE_VOLUME}:/config" \
      "${FLY_BROWSER_IMAGE}" >/dev/null
    ;;
  *)
    docker run -d \
      --name "${FLY_BROWSER_CONTAINER_NAME}" \
      --restart unless-stopped \
      --label "fly-terminal.documents-dir=${FLY_TERMINAL_DOCUMENTS_DIR}" \
      --label "fly-terminal.documents-mode=copy" \
      --shm-size=1g \
      -p "127.0.0.1:${FLY_BROWSER_HOST_PORT}:6901" \
      -e "VNC_PW=${FLY_BROWSER_PASSWORD}" \
      -e "DISABLE_CUSTOM_STARTUP=1" \
      -v "${FLY_BROWSER_PROFILE_VOLUME}:/home/kasm-user" \
      "${FLY_BROWSER_IMAGE}" >/dev/null
    ;;
esac

patch_kasmvnc_html
install_selkies_auto
patch_selkies_nginx_websocket_port
patch_selkies_input
ensure_linuxserver_download_directory
install_fallback_download_bridge
sync_linuxserver_document_files
start_kasm_chrome
start_linuxserver_chromium
unblock_linuxserver_selkies
