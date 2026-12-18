#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BETTERDISPLAY_BIN="/Applications/BetterDisplay.app/Contents/MacOS/BetterDisplay"
REMOTE_NAME="Fly Remote"
BROWSER_NAME="Fly Browser"
DEFAULT_RESOLUTION="1280x720"
RESOLUTION="${FLY_NATIVE_BROWSER_RESOLUTION:-${DEFAULT_RESOLUTION}}"

if ! [[ "${RESOLUTION}" =~ '^(1280x720|1600x900|1920x1080|2560x1440)$' ]]; then
  echo "Invalid native browser resolution: ${RESOLUTION}" >&2
  exit 1
fi

if [ ! -x "${BETTERDISPLAY_BIN}" ]; then
  echo "BetterDisplay is not installed; native browser display is unavailable." >&2
  exit 1
fi

"${SCRIPT_DIR}/ensure-betterdisplay-remote.sh"
identifiers="$(${BETTERDISPLAY_BIN} get -identifiers)"
if ! printf '%s' "${identifiers}" | /usr/bin/grep -q '"name" : "Fly Browser"'; then
  "${BETTERDISPLAY_BIN}" create \
    -type=VirtualScreen \
    -virtualScreenName="${BROWSER_NAME}" \
    -aspectWidth=16 \
    -aspectHeight=9 \
    -useResolutionList=on \
    -resolutionList='1280x720,1600x900,1920x1080,2560x1440' \
    -virtualScreenHiDPI=on \
    -connected=on >/dev/null
fi
connected="$(${BETTERDISPLAY_BIN} get -name="${BROWSER_NAME}" -connected)"
if [ "${connected}" != "on" ]; then
  "${BETTERDISPLAY_BIN}" set -name="${BROWSER_NAME}" -connected=on >/dev/null
fi

remote_placement="$(${BETTERDISPLAY_BIN} get -name="${REMOTE_NAME}" -placement)"
remote_resolution="$(${BETTERDISPLAY_BIN} get -name="${REMOTE_NAME}" -resolution)"
remote_x="${remote_placement%x*}"
remote_y="${remote_placement#*x}"
remote_width="${remote_resolution%x*}"

if ! [[ "${remote_x}" =~ '^-?[0-9]+$' && "${remote_y}" =~ '^-?[0-9]+$' && "${remote_width}" =~ '^[0-9]+$' ]]; then
  echo "Could not determine Fly Remote geometry: ${remote_placement},${remote_resolution}" >&2
  exit 1
fi

browser_x=$((remote_x + remote_width))
browser_placement="$(${BETTERDISPLAY_BIN} get -name="${BROWSER_NAME}" -placement)"
browser_resolution="$(${BETTERDISPLAY_BIN} get -name="${BROWSER_NAME}" -resolution)"
browser_hidpi="$(${BETTERDISPLAY_BIN} get -name="${BROWSER_NAME}" -hiDPI)"
if [ "${browser_placement}" != "${browser_x}x${remote_y}" ] ||
   [ "${browser_resolution}" != "${RESOLUTION}" ] ||
   [ "${browser_hidpi}" != "on" ]; then
  "${BETTERDISPLAY_BIN}" set \
    -name="${BROWSER_NAME}" \
    -connected=on \
    -resolution="${RESOLUTION}" \
    -hiDPI=on \
    -placement="${browser_x}x${remote_y}" >/dev/null
fi

printf '%s\n' "${browser_x}x${remote_y},${RESOLUTION}"
