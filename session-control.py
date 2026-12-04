#!/usr/bin/env python3
import json
import ctypes
import ctypes.util
import http.client
from concurrent.futures import ThreadPoolExecutor
import os
import posixpath
import re
import base64
import hashlib
import mimetypes
import plistlib
import sqlite3
import shlex
import stat
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit
from urllib.request import Request, urlopen
import happ_desktop
import happ_ping
import amnezia_ax


SESSION_RE = re.compile(r"^[A-Za-z0-9._-]+$")
SESSION_IDLE_TTL_MINUTES = int(os.environ.get("FLY_TERMINAL_SESSION_IDLE_TTL_MINUTES", "120"))
SESSION_CLEANUP_INTERVAL_SECONDS = max(60, int(os.environ.get("FLY_TERMINAL_SESSION_CLEANUP_INTERVAL_SECONDS", "300")))
SESSION_PREFIX = "fly-terminal-"
CODEX_ANSWER_END_RE = re.compile(r"^\s*─+\s+Worked for\b")
CODEX_ANSWER_START_RE = re.compile(r"^\s*─{8,}\s*$")
MAX_UPLOAD_BYTES = int(os.environ.get("FLY_TERMINAL_MAX_UPLOAD_BYTES", str(100 * 1024 * 1024)))
MAX_LAST_ANSWER_CHARS = int(os.environ.get("FLY_TERMINAL_LAST_ANSWER_MAX_CHARS", str(1024 * 1024)))
UPLOAD_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
DOCUMENTS_DIR = Path(os.environ.get("FLY_TERMINAL_DOCUMENTS_DIR", str(Path.home() / "Documents"))).expanduser()
BROWSER_DOCUMENTS_DIR = "/config/Documents"
CONTAINER_FILE_BROWSER_BLOCKED_ROOTS = ("/proc", "/sys", "/dev", "/run")
CONTAINER_FILE_BROWSER_MAX_ENTRIES = int(os.environ.get("FLY_TERMINAL_CONTAINER_FILE_MAX_ENTRIES", "2000"))
CONTAINER_FILE_BROWSER_TIMEOUT_SECONDS = int(os.environ.get("FLY_TERMINAL_CONTAINER_FILE_TIMEOUT_SECONDS", "15"))
DESKTOP_FIELD_CODE_RE = re.compile(r"%[A-Za-z]")
DISPLAY_RESOLUTION_RE = re.compile(r"^(\d{3,4})x(\d{3,4})$")
BETTERDISPLAY_BIN = Path("/Applications/BetterDisplay.app/Contents/MacOS/BetterDisplay")
DEFAULT_VIRTUAL_RESOLUTIONS = ("1280x720", "1600x900", "1920x1080", "2560x1440")
APP_DESKTOP_DIRS = (
    "/config/Desktop",
    "/config/.local/share/applications",
    "/usr/local/share/applications",
    "/usr/share/applications",
)
REPO_ROOT = Path(__file__).resolve().parent
RECOVERY_STATUS_FILE = Path(os.environ.get(
    "FLY_TERMINAL_RECOVERY_STATUS_FILE",
    str(Path.home() / ".local/share/fly-terminal/recovery-status.json"),
)).expanduser()
RECOVERY_SCRIPT = REPO_ROOT / "tools" / "recover_stack.py"
UPDATE_STATUS_FILE = Path(os.environ.get(
    "FLY_TERMINAL_UPDATE_STATUS_FILE",
    str(Path.home() / ".local/share/fly-terminal/update-status.json"),
)).expanduser()
UPDATE_SCRIPT = REPO_ROOT / "tools" / "update_stack.py"
UI_PREFERENCES_FILE = Path(os.environ.get(
    "FLY_TERMINAL_UI_PREFERENCES_FILE",
    str(Path.home() / ".local/share/fly-terminal/ui-preferences.json"),
)).expanduser()
UI_PREFERENCES_LOCK = threading.Lock()
UPLOAD_LIMIT_FILE = Path(os.environ.get("FLY_TERMINAL_UPLOAD_LIMIT_FILE", str(Path.home() / ".local/share/fly-terminal/upload-limit.json"))).expanduser()
UPLOAD_LIMIT_LOCK = threading.Lock()
DISPLAY_WAKE_LOCK = threading.Lock()
DISPLAY_WAKE_LAST = 0.0
DISPLAY_RESOLUTION_LOCK = threading.Lock()
VALID_UI_THEMES = frozenset({
    "paper", "linen", "ledger", "harbor", "sage",
    "graphite", "ink", "midnight", "nord", "forest",
})
VALID_UI_DENSITIES = frozenset({"comfortable", "compact"})
VALID_TOOLBAR_ORIENTATIONS = frozenset({"horizontal", "vertical-left", "vertical-right"})
VALID_SPLIT_LAYOUTS = frozenset({"grid", "columns", "rows", "master-left", "master-top"})
VALID_FONT_SIZES = frozenset(range(8, 17))
VALID_DESKTOP_MODES = frozenset({"webrtc", "vnc"})
VALID_DESKTOP_SCALE_MODES = frozenset({"contain", "fill", "sync"})
VALID_DESKTOP_RESOLUTIONS = frozenset({"1280x720", "1600x900", "1920x1080", "2560x1440"})
VALID_DESKTOP_FPS = frozenset({15, 30, 45, 60})
VALID_UI_FONT_FAMILIES = frozenset({
    "Menlo, monospace",
    "Monaco, monospace",
    "Courier New, monospace",
    "Andale Mono, monospace",
    "Consolas, monospace",
    "SFMono-Regular, SF Mono, Menlo, monospace",
    "monospace",
})
HAPP_VPN_SERVICE = os.environ.get("FLY_TERMINAL_HAPP_SERVICE", "Happ Plus")
HAPP_RECONNECT_LOCK = threading.Lock()
AMNEZIA_ACTION_LOCK = threading.Lock()
HAPP_PREFERENCES = Path.home() / "Library/Group Containers/group.su.ffg.happ.plus/Library/Preferences/group.su.ffg.happ.plus.plist"
HAPP_CACHE_DIR = Path.home() / "Library/Containers/su.ffg.happ.plus/Data/Library/Caches/su.ffg.happ.plus/fsCachedData"
HAPP_CACHE_DB = HAPP_CACHE_DIR.parent / "Cache.db"
HAPP_NATIVE_SUBSCRIPTIONS_DIR = Path.home() / "Library/Group Containers/group.su.ffg.happ.plus/Library/Application Support/Xray/subscriptionConfigs"
HAPP_SUBSCRIPTION_REFRESH_TIMEOUT_SECONDS = 8
HAPP_SUBSCRIPTION_MAX_BYTES = 5 * 1024 * 1024
HAPP_SUBSCRIPTION_REFRESH_CACHE_TTL_SECONDS = 60
HAPP_SUBSCRIPTION_REFRESH_CACHE = {}
HAPP_SUBSCRIPTION_REFRESH_CACHE_LOCK = threading.Lock()

HAPP_AX_SOURCE = REPO_ROOT / "macos" / "happ-ax.swift"
HAPP_AX_BINARY = Path.home() / "Library/Caches/FlyTerminal/happ-ax"
HAPP_AX_BUILD_LOCK = threading.Lock()
HAPP_PING_MEASUREMENTS = happ_ping.Measurements()


def happ_ui_catalog():
    if happ_desktop.available():
        return happ_desktop.catalog(include_probe_targets=True)
    return happ_accessibility_catalog()


class HappAXError(Exception):
    pass


def _happ_ax_executable():
    """Build the native Accessibility bridge only when the checked-in source changes."""
    if sys.platform != "darwin" or not HAPP_AX_SOURCE.is_file():
        raise HappAXError("happ_accessibility_unavailable")
    with HAPP_AX_BUILD_LOCK:
        if not HAPP_AX_BINARY.is_file() or HAPP_AX_BINARY.stat().st_mtime < HAPP_AX_SOURCE.stat().st_mtime:
            HAPP_AX_BINARY.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # A unique artifact prevents concurrent API workers from clobbering
            # the same compiler output while still publishing atomically.
            fd, temporary_name = tempfile.mkstemp(prefix="happ-ax-", dir=str(HAPP_AX_BINARY.parent))
            os.close(fd)
            temporary = Path(temporary_name)
            try:
                result = subprocess.run(
                    ["/usr/bin/swiftc", str(HAPP_AX_SOURCE), "-o", str(temporary)],
                    capture_output=True, text=True, timeout=90, check=False,
                )
                if result.returncode != 0:
                    raise HappAXError("happ_accessibility_build_failed")
                os.replace(temporary, HAPP_AX_BINARY)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise HappAXError("happ_accessibility_build_failed") from exc
            finally:
                temporary.unlink(missing_ok=True)
    return str(HAPP_AX_BINARY)


def _happ_ax_command(*args):
    try:
        result = subprocess.run(
            [_happ_ax_executable(), *args],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            timeout=12, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HappAXError("happ_accessibility_unavailable") from exc
    if result.returncode != 0:
        for error in ("happ_screen_locked", "happ_accessibility_denied", "happ_not_running", "happ_window_unavailable",
                      "happ_servers_unavailable", "happ_location_not_found", "happ_ax_press_failed"):
            if error in result.stderr:
                raise HappAXError(error)
        raise HappAXError("happ_accessibility_unavailable")
    try:
        return json.loads(result.stdout)
    except (ValueError, TypeError) as exc:
        raise HappAXError("happ_accessibility_unavailable") from exc


def _happ_normalize_location_label(label):
    """Happ's AX rows omit the flag icon included in connectedConfigJson remarks."""
    return re.sub(r"^(?:[\U0001F1E6-\U0001F1FF]{2}\s*)+", "", str(label or "").strip()).strip()


def happ_accessibility_catalog():
    """Read subscription/server rows from Happ's UI instead of its private CFNetwork cache."""
    catalog = _happ_ax_command("list")
    if not catalog.get("currentLocationId"):
        # AX does not always expose selected state. The connected config carries
        # a leading flag emoji while AX rows often omit it. Only accept a unique
        # match to avoid confusing duplicate server names across subscriptions.
        current_name = happ_current_location()
        entries = [(subscription, location)
                   for subscription in catalog["subscriptions"]
                   for location in subscription["locations"]]
        matches = [(sub, loc) for sub, loc in entries if loc["label"] == current_name]
        if not matches and current_name:
            normalized = _happ_normalize_location_label(current_name)
            matches = [(sub, loc) for sub, loc in entries
                       if _happ_normalize_location_label(loc["label"]) == normalized]
        if len(matches) == 1:
            subscription, location = matches[0]
            catalog.update(current=current_name, currentSubscription=subscription["label"],
                           currentSubscriptionId=subscription["id"], currentLocationId=location["id"])
    return catalog


def select_happ_accessibility_location(subscription, location):
    """Invoke Happ's native AXPress and verify the app's persisted selection."""
    # Already selected: do not disrupt the existing VPN tunnel.
    if _happ_normalize_location_label(happ_current_location()) == _happ_normalize_location_label(location["label"]):
        current = happ_accessibility_catalog()
        if current.get("currentSubscriptionId") == subscription["id"] and current.get("currentLocationId") == location["id"]:
            return True, ""
    _happ_ax_command("select", subscription["id"], location["id"])
    for _ in range(12):
        catalog = happ_accessibility_catalog()
        if (catalog.get("currentSubscriptionId") == subscription["id"]
                and catalog.get("currentLocationId") == location["id"]):
            return True, ""
        time.sleep(0.4)
    return False, "happ_selection_unconfirmed"


TOOL_ERROR_MESSAGES = {
    "file_delete_failed": "Не удалось удалить файлы. Проверьте доступ к папке.",
    "invalid_json": "Сервер получил некорректный запрос. Обновите страницу и повторите действие.",
    "not_found": "Запрошенная функция недоступна в текущей версии Fly Terminal.",
    "recovery_already_running": "Восстановление Chromium уже выполняется.",
    "recovery_script_missing": "Не найден штатный скрипт восстановления Chromium. Обновите Fly Terminal и повторите действие.",
    "recovery_start_failed": "Не удалось запустить восстановление Chromium.",
    "update_already_running": "Обновление Fly Terminal уже выполняется.",
    "update_script_missing": "Не найден штатный скрипт обновления. Обновите установку Fly Terminal вручную и повторите действие.",
    "update_start_failed": "Не удалось запустить обновление Fly Terminal.",
    "invalid_theme": "Выбрана неизвестная тема оформления.",
    "invalid_ui_preferences": "Переданы некорректные настройки интерфейса.",
    "ui_preferences_write_failed": "Не удалось сохранить настройки интерфейса.",
    "reconnect_already_running": "Переподключение Happ уже выполняется.",
    "happ_service_unavailable": "Системная служба Happ недоступна. Убедитесь, что Happ Plus установлен и запущен.",
    "happ_desktop_unsupported_version": "Эта версия Happ Desktop пока не поддерживается для чтения подписок.",
    "happ_desktop_reader_build_failed": "Не удалось собрать модуль чтения Happ Desktop. Проверьте установку Command Line Tools.",
    "happ_desktop_read_failed": "Не удалось прочитать базу подписок Happ Desktop. Повторите обновление списка.",
    "happ_desktop_database_invalid": "Формат базы подписок Happ Desktop не поддерживается.",
    "happ_desktop_decryption_failed": "Не удалось проверить и расшифровать базу Happ Desktop.",
    "happ_desktop_control_unavailable": "Для подключения или переподключения выберите сервер в Happ Desktop.",
    "happ_ping_unavailable": "Проверка пинга доступна для подписок Happ Desktop.",
    "happ_ping_already_running": "Проверка пинга уже выполняется. Дождитесь её завершения.",
    "happ_disconnect_failed": "Не удалось отключить текущее VPN-соединение Happ.",
    "happ_disconnect_timeout": "Happ не успел отключить VPN-соединение за отведённое время.",
    "happ_connect_failed": "Не удалось запустить VPN-соединение Happ.",
    "happ_connect_timeout": "Happ не подключился к VPN за отведённое время.",
    "happ_location_not_found": "Выбранная локация Happ больше недоступна. Обновите список и выберите локацию заново.",
    "happ_subscription_not_found": "Выбранная подписка Happ больше недоступна. Обновите список подписок и повторите действие.",
    "happ_action_already_running": "Другая операция Happ уже выполняется. Дождитесь её завершения.",
    "happ_location_switch_failed": "Не удалось переключить локацию Happ.",
    "happ_screen_locked": "Экран Mac mini заблокирован. Для переключения локации через Happ необходимо разблокировать macOS.",
    "happ_accessibility_denied": "Нет разрешения macOS на управление интерфейсом Happ через Accessibility.",
    "happ_not_running": "Happ Plus не запущен.",
    "happ_window_unavailable": "Откройте главное окно Happ Plus на Mac mini.",
    "happ_servers_unavailable": "Не удалось прочитать серверы из окна Happ Plus.",
    "happ_ax_press_failed": "Happ не принял команду выбора сервера.",
    "happ_selection_unconfirmed": "Happ не подтвердил выбор сервера. Проверьте состояние клиента.",
    "happ_accessibility_build_failed": "Не удалось собрать компонент управления Happ.",
    "happ_accessibility_unavailable": "Интерфейс Happ Plus недоступен для удалённого управления.",
    "amnezia_not_running": "AmneziaVPN не запущена на Mac mini.",
    "amnezia_screen_locked": "Для управления AmneziaVPN разблокируйте экран Mac mini.",
    "amnezia_accessibility_denied": "Разрешите Accessibility для процесса Fly Terminal в настройках macOS.",
    "amnezia_window_unavailable": "Откройте окно AmneziaVPN на Mac mini.",
    "amnezia_profiles_unavailable": "Не удалось прочитать профили AmneziaVPN из интерфейса приложения.",
    "amnezia_profile_not_found": "Профиль AmneziaVPN изменился или удалён. Обновите список.",
    "amnezia_action_busy": "Переключение AmneziaVPN уже выполняется.",
    "amnezia_invalid_profile": "Выберите профиль AmneziaVPN из списка.",
    "amnezia_disconnect_failed": "AmneziaVPN не приняла команду отключения.",
    "amnezia_disconnect_timeout": "AmneziaVPN не подтвердила отключение.",
    "amnezia_select_failed": "Не удалось выбрать профиль в AmneziaVPN.",
    "amnezia_selection_unconfirmed": "AmneziaVPN не подтвердила смену профиля. Проверьте подключение в приложении.",
    "amnezia_connect_failed": "AmneziaVPN не приняла команду подключения.",
    "amnezia_connect_timeout": "AmneziaVPN не подтвердила новое VPN-подключение. Проверьте приложение.",
    "amnezia_state_unavailable": "Невозможно подтвердить текущее состояние AmneziaVPN. Переключение отменено.",
    "amnezia_ax_build_failed": "Не удалось собрать компонент управления AmneziaVPN.",
    "amnezia_ax_unavailable": "Управление AmneziaVPN через macOS Accessibility недоступно.",
    "amnezia_invalid_action": "Неизвестная команда управления AmneziaVPN.",
    "happ_routing_apply_failed": "Не удалось применить профиль маршрутизации Happ для выбранной подписки.",
    "happ_routing_fallback_failed": "Happ не смог подключиться даже после отключения проблемного профиля маршрутизации.",
    "payload_too_large": "Размер запроса превышает допустимый лимит.",
    "documents_unavailable": "Не удалось открыть папку Documents виртуальной машины.",
    "documents_list_failed": "Не удалось получить список файлов из папки Documents.",
    "file_name_invalid": "Некорректное имя файла.",
    "file_data_invalid": "Не удалось прочитать содержимое выбранного файла.",
    "file_too_large": "Файл превышает допустимый размер загрузки.",
    "file_write_failed": "Не удалось сохранить файл в папку Documents.",
    "file_not_found": "Файл не найден в папке Documents.",
    "file_access_denied": "Доступ к выбранному файлу запрещён.",
    "file_read_failed": "Не удалось скачать выбранный файл.",
    "container_unavailable": "Контейнер Chromium недоступен. Убедитесь, что браузерный контейнер запущен.",
    "container_path_invalid": "Некорректный путь в файловой системе контейнера.",
    "container_path_blocked": "Этот системный каталог недоступен для просмотра.",
    "container_directory_not_found": "Каталог в контейнере больше не существует.",
    "container_directory_access_denied": "Нет доступа к выбранному каталогу контейнера.",
    "container_list_failed": "Не удалось получить содержимое каталога контейнера.",
    "container_file_not_found": "Выбранный файл в контейнере больше не существует.",
    "container_file_access_denied": "Нет доступа к выбранному файлу контейнера.",
    "container_file_read_failed": "Не удалось скачать выбранный файл из контейнера.",
}


def prune_stale_tmux_sessions(now_epoch=None):
    """Terminate detached Fly Terminal tmux sessions idle beyond the configured TTL."""
    if SESSION_IDLE_TTL_MINUTES <= 0:
        return 0
    now_epoch = int(time.time() if now_epoch is None else now_epoch)
    result = subprocess.run(
        ["tmux", "list-sessions", "-F", "#{session_name}|#{session_attached}|#{session_activity}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return 0
    cutoff = SESSION_IDLE_TTL_MINUTES * 60
    killed = 0
    for line in result.stdout.splitlines():
        parts = line.split("|", 2)
        if len(parts) != 3:
            continue
        session_name, attached, activity = parts
        if not session_name.startswith(SESSION_PREFIX) or attached != "0":
            continue
        try:
            idle_seconds = now_epoch - int(activity)
        except ValueError:
            continue
        if idle_seconds <= cutoff:
            continue
        kill = subprocess.run(
            ["tmux", "kill-session", "-t", session_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        killed += int(kill.returncode == 0)
    return killed


def session_cleanup_loop():
    while True:
        try:
            prune_stale_tmux_sessions()
        except OSError:
            pass
        time.sleep(SESSION_CLEANUP_INTERVAL_SECONDS)


def _happ_config_id(config):
    encoded = json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:24]


def happ_current_config():
    try:
        result = subprocess.run(
            ["plutil", "-extract", "connectedConfigJson", "raw", "-o", "-", str(HAPP_PREFERENCES)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
            timeout=5,
        )
        config = json.loads(result.stdout) if result.returncode == 0 else {}
        return config if isinstance(config, dict) else {}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return {}


def happ_current_location():
    return str(happ_current_config().get("remarks") or "").strip()


def _cached_value_bytes(value):
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, bytes):
        return value
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, str):
        return value.encode("utf-8")
    return b""


def _happ_cached_response_body(receiver_data, is_data_on_fs):
    raw = _cached_value_bytes(receiver_data)
    if not raw:
        return b""

    file_name = ""
    try:
        file_name = raw.decode("utf-8").strip("\x00\r\n ")
    except UnicodeDecodeError:
        pass

    should_read_file = bool(is_data_on_fs)
    if not should_read_file and file_name and len(file_name) < 256:
        candidate = HAPP_CACHE_DIR / file_name
        should_read_file = candidate.is_file()

    if should_read_file and file_name and Path(file_name).name == file_name:
        try:
            return (HAPP_CACHE_DIR / file_name).read_bytes()
        except OSError:
            return b""
    return raw


def _happ_saved_request_headers(request_object):
    archive = _resolve_plist_archive(request_object)
    header_names = {
        "User-Agent": "user-agent",
        "X-HWID": "x-hwid",
        "Accept": "accept",
        "Accept-Language": "accept-language",
    }
    headers = {}
    for output_name, normalized_name in header_names.items():
        value = _find_named_value(archive, {normalized_name})
        if isinstance(value, (bytes, bytearray)):
            try:
                value = bytes(value).decode("utf-8")
            except UnicodeDecodeError:
                continue
        value = str(value or "").strip()
        if value and "\r" not in value and "\n" not in value:
            headers[output_name] = value
    return headers


def _happ_refresh_subscription_body(request_key, request_object, force_refresh=False, cached_only=False):
    try:
        parsed = urlsplit(str(request_key or ""))
    except ValueError:
        return b""
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return b""

    headers = _happ_saved_request_headers(request_object)
    if not headers.get("User-Agent"):
        return b""

    cache_material = str(request_key) + "\n" + json.dumps(headers, sort_keys=True, separators=(",", ":"))
    cache_key = hashlib.sha256(cache_material.encode("utf-8")).hexdigest()
    now = time.monotonic()
    with HAPP_SUBSCRIPTION_REFRESH_CACHE_LOCK:
        cached = HAPP_SUBSCRIPTION_REFRESH_CACHE.get(cache_key)
        if not force_refresh and cached and (cached_only or now - cached[0] < HAPP_SUBSCRIPTION_REFRESH_CACHE_TTL_SECONDS):
            return cached[1]
    if cached_only:
        return b""

    try:
        request = Request(str(request_key), headers=headers, method="GET")
        with urlopen(request, timeout=HAPP_SUBSCRIPTION_REFRESH_TIMEOUT_SECONDS) as response:
            body = response.read(HAPP_SUBSCRIPTION_MAX_BYTES + 1)
    except (OSError, TimeoutError, ValueError):
        return b""
    if len(body) > HAPP_SUBSCRIPTION_MAX_BYTES:
        return b""

    with HAPP_SUBSCRIPTION_REFRESH_CACHE_LOCK:
        HAPP_SUBSCRIPTION_REFRESH_CACHE[cache_key] = (now, body)
    return body


def _parse_happ_subscription_configs(raw_body):
    if not raw_body:
        return []
    try:
        payload = json.loads(raw_body.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return []

    if isinstance(payload, dict):
        for key in ("configs", "servers", "items"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
    if not isinstance(payload, list):
        return []

    configs = []
    for config in payload:
        if not isinstance(config, dict) or not isinstance(config.get("outbounds"), list):
            continue
        label = str(config.get("remarks") or "").strip()
        if not label:
            continue
        configs.append(config)
    return configs


def _resolve_plist_archive(blob):
    raw = _cached_value_bytes(blob)
    if not raw:
        return None
    try:
        archive = plistlib.loads(raw)
    except (plistlib.InvalidFileException, ValueError, TypeError):
        return None
    if not isinstance(archive, dict) or not isinstance(archive.get("$objects"), list):
        return archive

    objects = archive["$objects"]

    def resolve(value, stack=frozenset()):
        if isinstance(value, plistlib.UID):
            index = value.data
            if index < 0 or index >= len(objects) or index in stack:
                return None
            return resolve(objects[index], stack | {index})
        if isinstance(value, list):
            return [resolve(item, stack) for item in value]
        if isinstance(value, dict):
            if "NS.keys" in value and "NS.objects" in value:
                keys = resolve(value["NS.keys"], stack)
                values = resolve(value["NS.objects"], stack)
                if isinstance(keys, list) and isinstance(values, list):
                    return {
                        str(key): item
                        for key, item in zip(keys, values)
                        if key is not None
                    }
            if "NS.objects" in value and set(value).issubset({"NS.objects", "$class"}):
                return resolve(value["NS.objects"], stack)
            return {
                str(key): resolve(item, stack)
                for key, item in value.items()
                if key != "$class"
            }
        return value

    return resolve(archive.get("$top", archive))


def _find_named_value(value, names):
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = str(key).casefold().replace("_", "-")
            if normalized in names and isinstance(item, (str, bytes, bytearray)):
                return item
        for item in value.values():
            found = _find_named_value(item, names)
            if found not in (None, ""):
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_named_value(item, names)
            if found not in (None, ""):
                return found
    return None


def _normalize_happ_subscription_title(value):
    if isinstance(value, (bytes, bytearray)):
        try:
            value = bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            return ""
    title = str(value or "").strip()
    if not title:
        return ""

    encoded_title = title
    explicit_base64 = False
    if title.casefold().startswith("base64:"):
        encoded_title = title.split(":", 1)[1].strip()
        explicit_base64 = True

    if encoded_title and " " not in encoded_title and len(encoded_title) >= 4 and re.fullmatch(r"[A-Za-z0-9+/=_-]+", encoded_title):
        padded = encoded_title + "=" * (-len(encoded_title) % 4)
        try:
            decoded_bytes = base64.b64decode(padded, altchars=b"-_", validate=True)
            decoded = decoded_bytes.decode("utf-8").strip()
            standard = base64.b64encode(decoded_bytes).decode("ascii").rstrip("=")
            urlsafe = base64.urlsafe_b64encode(decoded_bytes).decode("ascii").rstrip("=")
            canonical_match = encoded_title.rstrip("=") in {standard, urlsafe}
            if decoded and canonical_match and all(char.isprintable() for char in decoded):
                title = decoded
            elif explicit_base64:
                return ""
        except (ValueError, UnicodeDecodeError):
            if explicit_base64:
                return ""
    elif explicit_base64:
        return ""
    return title[:80]


def _happ_is_subscription_response(response_object):
    archive = _resolve_plist_archive(response_object)
    return _find_named_value(
        archive,
        {"profile-title", "profiletitle", "subscription-userinfo", "subscriptionuserinfo"},
    ) not in (None, "")


def _happ_subscription_title(response_object, request_key):
    archive = _resolve_plist_archive(response_object)
    title = _normalize_happ_subscription_title(
        _find_named_value(archive, {"profile-title", "profiletitle"})
    )
    if title:
        return title

    try:
        parsed = urlsplit(str(request_key or ""))
        host = parsed.hostname or ""
    except ValueError:
        host = ""
    return host or "Подписка Happ"


def _normalize_happ_routing_deeplink(value):
    """Return only supported Happ routing deeplinks; never expose arbitrary cached URLs."""
    if isinstance(value, (bytes, bytearray)):
        try:
            value = bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            return ""
    deeplink = str(value or "").strip()
    if not deeplink or len(deeplink) > 32768:
        return ""
    if any(ord(char) < 32 or ord(char) == 127 for char in deeplink):
        return ""
    lowered = deeplink.casefold()
    if lowered == "happ://routing/off":
        return "happ://routing/off"
    if lowered.startswith("happ://routing/onadd/") or lowered.startswith("happ://routing/add/"):
        return deeplink
    return ""


def _happ_subscription_routing_deeplink(response_object):
    """Extract the routing command that Happ itself received with a cached subscription."""
    archive = _resolve_plist_archive(response_object)
    routing = _normalize_happ_routing_deeplink(_find_named_value(archive, {"routing"}))
    if routing:
        return routing

    enabled = _find_named_value(archive, {"routing-enable", "routingenable"})
    if isinstance(enabled, (bytes, bytearray)):
        try:
            enabled = bytes(enabled).decode("utf-8")
        except UnicodeDecodeError:
            enabled = ""
    if str(enabled or "").strip().casefold() in {"0", "false", "off", "no"}:
        return "happ://routing/off"
    return ""


def _happ_locations_from_configs(configs):
    locations = []
    seen = set()
    for config in configs:
        location_id = _happ_config_id(config)
        if location_id in seen:
            continue
        seen.add(location_id)
        locations.append({
            "id": location_id,
            "label": str(config.get("remarks") or "").strip(),
            "config": config,
        })
    return locations


def _legacy_happ_subscriptions(excluded_files=()):
    """Compatibility fallback for installations where Cache.db cannot be read."""
    try:
        cache_files = sorted(HAPP_CACHE_DIR.iterdir(), key=lambda item: item.stat().st_mtime, reverse=True)
    except OSError:
        return []

    subscriptions = []
    fingerprints = set()
    for cache_file in cache_files:
        if cache_file.name in excluded_files:
            continue
        try:
            configs = _parse_happ_subscription_configs(cache_file.read_bytes())
        except OSError:
            continue
        locations = _happ_locations_from_configs(configs)
        if not locations:
            continue
        fingerprint = hashlib.sha256("|".join(item["id"] for item in locations).encode("utf-8")).hexdigest()
        if fingerprint in fingerprints:
            continue
        fingerprints.add(fingerprint)
        subscriptions.append({
            "id": f"legacy-{fingerprint[:16]}",
            "label": "Подписка Happ",
            "locations": locations,
        })
    return subscriptions


def happ_subscriptions(force_refresh=False):
    """Return every cached Happ subscription and its locations without exposing subscription URLs."""
    if not HAPP_CACHE_DB.is_file():
        subscriptions = _legacy_happ_subscriptions()
    else:
        subscriptions = []
        seen_subscriptions = set()
        referenced_files = set()
        connection = None
        try:
            database_uri = f"file:{quote(str(HAPP_CACHE_DB), safe='/')}?mode=ro"
            connection = sqlite3.connect(database_uri, uri=True, timeout=1)
            receiver_columns = {
                str(row[1]).casefold(): str(row[1])
                for row in connection.execute("PRAGMA table_info(cfurl_cache_receiver_data)")
            }
            response_columns = {
                str(row[1]).casefold(): str(row[1])
                for row in connection.execute("PRAGMA table_info(cfurl_cache_response)")
            }
            if "isdataonfs" in receiver_columns:
                fs_expr = f'd."{receiver_columns["isdataonfs"]}"'
            elif "isdataonfs" in response_columns:
                fs_expr = f'r."{response_columns["isdataonfs"]}"'
            else:
                fs_expr = "0"

            rows = connection.execute(
                f"""
                SELECT r.entry_ID, r.request_key, r.time_stamp,
                       {fs_expr} AS is_data_on_fs,
                       d.receiver_data, b.response_object, b.request_object
                FROM cfurl_cache_response AS r
                LEFT JOIN cfurl_cache_receiver_data AS d USING (entry_ID)
                LEFT JOIN cfurl_cache_blob_data AS b USING (entry_ID)
                ORDER BY r.time_stamp DESC
                """
            )
            for entry_id, request_key, _timestamp, is_data_on_fs, receiver_data, response_object, request_object in rows:
                file_name = _cached_value_bytes(receiver_data).decode("utf-8", errors="ignore").strip("\x00\r\n ")
                if file_name and len(file_name) < 256 and Path(file_name).name == file_name:
                    referenced_files.add(file_name)
                body = _happ_cached_response_body(receiver_data, is_data_on_fs)
                is_subscription = _happ_is_subscription_response(response_object)
                if is_subscription:
                    fresh_body = _happ_refresh_subscription_body(
                        request_key, request_object, force_refresh=force_refresh,
                        cached_only=bool(_parse_happ_subscription_configs(body)) and not force_refresh,
                    )
                    if _parse_happ_subscription_configs(fresh_body):
                        body = fresh_body
                configs = _parse_happ_subscription_configs(body)
                locations = _happ_locations_from_configs(configs)
                if not locations and not is_subscription:
                    continue

                stable_key = str(request_key or f"cache-entry:{entry_id}")
                subscription_id = hashlib.sha256(stable_key.encode("utf-8")).hexdigest()[:24]
                if subscription_id in seen_subscriptions:
                    continue
                seen_subscriptions.add(subscription_id)
                subscriptions.append({
                    "id": subscription_id,
                    "label": _happ_subscription_title(response_object, request_key),
                    "routingDeeplink": _happ_subscription_routing_deeplink(response_object),
                    "locations": locations,
                })
        except (OSError, sqlite3.Error):
            subscriptions = []
        finally:
            if connection is not None:
                connection.close()

        # CFNetwork can evict the database entry while retaining a response file.
        known_locations = {tuple(item["id"] for item in sub["locations"]) for sub in subscriptions}
        for subscription in _legacy_happ_subscriptions(excluded_files=referenced_files):
            fingerprint = tuple(item["id"] for item in subscription["locations"])
            if fingerprint not in known_locations:
                subscriptions.append(subscription)
                known_locations.add(fingerprint)

    label_counts = {}
    for subscription in subscriptions:
        base_label = subscription.get("label") or "Подписка Happ"
        count = label_counts.get(base_label, 0) + 1
        label_counts[base_label] = count
        if count > 1:
            subscription["label"] = f"{base_label} ({count})"
    return subscriptions


def happ_subscription_catalog(force_refresh=False):
    subscriptions = happ_subscriptions(force_refresh=True) if force_refresh else happ_subscriptions()
    current_config = happ_current_config()
    current_label = str(current_config.get("remarks") or "").strip()
    current_config_id = _happ_config_id(current_config) if current_config else ""
    current_subscription_id = ""
    current_location_id = ""

    if current_config_id:
        for subscription in subscriptions:
            location = next((item for item in subscription["locations"] if item["id"] == current_config_id), None)
            if location:
                current_subscription_id = subscription["id"]
                current_location_id = location["id"]
                break

    if not current_subscription_id and current_label:
        matches = [
            (subscription, location)
            for subscription in subscriptions
            for location in subscription["locations"]
            if location["label"] == current_label
        ]
        if len(matches) == 1:
            current_subscription_id = matches[0][0]["id"]
            current_location_id = matches[0][1]["id"]

    if current_subscription_id:
        current_subscription = next(
            (item for item in subscriptions if item["id"] == current_subscription_id),
            None,
        )
        if current_subscription is not None:
            _attach_happ_native_ids(
                current_subscription,
                HAPP_NATIVE_SUBSCRIPTIONS_DIR,
                _read_happ_preference("XRAY_CURRENT_SUBSCRIPTION"),
                _read_happ_preference("XRAY_CURRENT"),
                current_config,
            )

    current_subscription_label = next(
        (item["label"] for item in subscriptions if item["id"] == current_subscription_id),
        "",
    )
    return {
        "subscriptions": subscriptions,
        "current": current_label,
        "currentSubscriptionId": current_subscription_id,
        "currentSubscription": current_subscription_label,
        "currentLocationId": current_location_id,
    }


def _attach_happ_native_ids(subscription, native_root, native_subscription_id, native_server_id, current_config):
    locations = subscription.get("locations") if isinstance(subscription, dict) else None
    if not isinstance(locations, list) or not locations or not native_subscription_id or not native_server_id:
        return False

    native_subscription_dir = Path(native_root) / native_subscription_id
    try:
        native_servers = sorted(
            (item for item in native_subscription_dir.iterdir() if item.is_dir()),
            key=lambda item: (
                getattr(item.stat(), "st_birthtime", item.stat().st_ctime),
                item.stat().st_ctime,
                item.name,
            ),
        )
    except OSError:
        return False
    if len(native_servers) != len(locations):
        return False

    current_config_id = _happ_config_id(current_config) if current_config else ""
    current_index = next(
        (index for index, location in enumerate(locations) if location.get("id") == current_config_id),
        None,
    )
    if current_index is None:
        current_label = str((current_config or {}).get("remarks") or "").strip()
        label_matches = [
            index for index, location in enumerate(locations)
            if str(location.get("label") or "").strip() == current_label
        ]
        if len(label_matches) == 1:
            current_index = label_matches[0]
    if current_index is None or native_servers[current_index].name != native_server_id:
        return False

    subscription["nativeSubscriptionId"] = native_subscription_id
    for location, native_server in zip(locations, native_servers):
        location["nativeServerId"] = native_server.name
    return True


def _read_happ_preference(key):
    domain = str(HAPP_PREFERENCES.with_suffix(""))
    try:
        result = subprocess.run(
            ["defaults", "read", domain, key],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def _write_happ_current_config(subscription, location):
    native_subscription_id = str(subscription.get("nativeSubscriptionId") or "")
    native_server_id = str(location.get("nativeServerId") or "")
    if not native_subscription_id or not native_server_id:
        return False, "happ_native_selection_unavailable"

    config_json = json.dumps(location["config"], ensure_ascii=False, separators=(",", ":"))
    domain = str(HAPP_PREFERENCES.with_suffix(""))
    values = (
        ("XRAY_CURRENT_SUBSCRIPTION", native_subscription_id),
        ("XRAY_CURRENT", native_server_id),
        ("connectedConfigJson", config_json),
    )
    for key, value in values:
        try:
            result = subprocess.run(
                ["defaults", "write", domain, key, "-string", value],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False, timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        if result.returncode != 0:
            return False, (result.stderr or result.stdout).strip()
    return True, ""


def run_happ_routing_deeplink(deeplink):
    deeplink = _normalize_happ_routing_deeplink(deeplink)
    if not deeplink:
        return False, "unsupported_happ_routing_deeplink"
    try:
        result = subprocess.run(
            ["/usr/bin/open", "-g", deeplink],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if result.returncode != 0:
        return False, (result.stderr or result.stdout).strip()
    # Happ processes routing deeplinks asynchronously. Give it a short window to
    # persist/activate the profile before the network extension is restarted.
    time.sleep(1.0)
    return True, ""


def restart_happ_vpn():
    state, state_error = happ_vpn_status()
    if state == "Unavailable":
        return False, state_error or "happ_service_unavailable"

    if state != "Disconnected":
        stopped, stop_error = run_happ_vpn_command("stop")
        if not stopped:
            return False, stop_error or "happ_disconnect_failed"
        stopped_state, stopped_error = wait_for_happ_vpn({"Disconnected"}, 10)
        if stopped_state != "Disconnected":
            return False, stopped_error or f"Happ stayed in {stopped_state} while stopping"

    started, start_error = run_happ_vpn_command("start")
    if not started:
        return False, start_error or "happ_connect_failed"
    connected_state, connected_error = wait_for_happ_vpn({"Connected"}, 20)
    if connected_state != "Connected":
        return False, connected_error or f"Happ stayed in {connected_state} while starting"
    return True, ""


def apply_happ_location(subscription, location):
    """Apply server + subscription routing, with a one-shot no-routing recovery.

    Happ can reject a routing profile when its GeoIP/GeoSite data is stale or
    incompatible (for example, a profile references geoip:RU but the active
    geoip.dat has no RU section). We first ask Happ to apply its own routing
    deeplink, so its normal geofile manager gets a chance to repair/update the
    profile. If the tunnel still cannot start, we retry once with the official
    happ://routing/off command — the same semantic fallback as Happ's manual
    "Запуск" action, but without GUI automation.
    """
    written, write_error = _write_happ_current_config(subscription, location)
    if not written:
        return False, write_error, False

    routing_deeplink = ""
    if isinstance(subscription, dict):
        routing_deeplink = _normalize_happ_routing_deeplink(subscription.get("routingDeeplink"))

    routing_profile_active = bool(routing_deeplink and routing_deeplink != "happ://routing/off")
    if routing_deeplink:
        routing_ok, routing_error = run_happ_routing_deeplink(routing_deeplink)
        if not routing_ok:
            return False, routing_error or "happ_routing_apply_failed", False

    connected, connect_error = restart_happ_vpn()
    if connected and happ_current_location() == location["label"]:
        return True, "", False

    # A failed Xray routing profile surfaces in Happ as a blocking dialog. Do
    # not automate that dialog. Disable routing through Happ's documented
    # deeplink and restart the tunnel once instead.
    if routing_profile_active:
        fallback_ok, fallback_error = run_happ_routing_deeplink("happ://routing/off")
        if fallback_ok:
            connected, retry_error = restart_happ_vpn()
            if connected and happ_current_location() == location["label"]:
                return True, "", True
            connect_error = retry_error or connect_error
        else:
            connect_error = fallback_error or connect_error

    return False, connect_error or "happ_location_switch_failed", False


def happ_vpn_status():
    try:
        result = subprocess.run(
            ["scutil", "--nc", "status", HAPP_VPN_SERVICE],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "Unavailable", str(exc)

    output = (result.stdout or result.stderr).strip()
    state = output.splitlines()[0].strip() if output else "Unknown"
    if result.returncode != 0:
        return "Unavailable", output or f"scutil exited with code {result.returncode}"
    return state, ""


def wait_for_happ_vpn(states, timeout):
    deadline = time.monotonic() + timeout
    last_state = "Unknown"
    last_error = ""
    while time.monotonic() < deadline:
        last_state, last_error = happ_vpn_status()
        if last_state in states:
            return last_state, last_error
        time.sleep(0.4)
    return last_state, last_error


def run_happ_vpn_command(command):
    try:
        result = subprocess.run(
            ["scutil", "--nc", command, HAPP_VPN_SERVICE],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    details = (result.stderr or result.stdout).strip()
    return result.returncode == 0, details


def browser_container_name():
    return os.environ.get("FLY_BROWSER_CONTAINER_NAME", "fly-terminal-browser")


def docker_exec(args, **kwargs):
    return subprocess.run(
        ["docker", "exec", browser_container_name(), *args],
        stdout=kwargs.pop("stdout", subprocess.PIPE),
        stderr=kwargs.pop("stderr", subprocess.PIPE),
        text=kwargs.pop("text", True),
        check=False,
        **kwargs,
    )


def normalize_container_browser_path(value):
    """Normalize one absolute POSIX path used only inside the Chromium container."""
    raw = str(value or "/").strip()
    if (
        not raw
        or not raw.startswith("/")
        or any(ord(char) < 32 or ord(char) == 127 for char in raw)
        or len(raw.encode("utf-8")) > 4096
    ):
        return ""
    normalized = posixpath.normpath(raw)
    return "/" + normalized.lstrip("/")


def container_browser_path_blocked(path):
    path = normalize_container_browser_path(path)
    if not path:
        return False
    return any(path == root or path.startswith(root + "/") for root in CONTAINER_FILE_BROWSER_BLOCKED_ROOTS)


CONTAINER_DIRECTORY_LIST_SCRIPT = r"""
import datetime
import json
import os
import stat
import sys

BLOCKED = ("/proc", "/sys", "/dev", "/run")
MAX_ENTRIES = int(sys.argv[2])
requested = os.path.normpath(sys.argv[1])


def blocked(path):
    return any(path == root or path.startswith(root + "/") for root in BLOCKED)


def fail(code, details=""):
    print(json.dumps({"ok": False, "error": code, "details": details}, ensure_ascii=False))
    raise SystemExit(0)


real = os.path.realpath(requested)
if requested != real:
    fail("container_directory_access_denied", "symlink_path")
if blocked(real):
    fail("container_path_blocked")

try:
    root_stat = os.lstat(requested)
except FileNotFoundError:
    fail("container_directory_not_found")
except PermissionError as exc:
    fail("container_directory_access_denied", str(exc))
except OSError as exc:
    fail("container_list_failed", str(exc))

if stat.S_ISLNK(root_stat.st_mode) or not stat.S_ISDIR(root_stat.st_mode):
    fail("container_directory_access_denied", "not_directory")

try:
    names = os.listdir(requested)
except PermissionError as exc:
    fail("container_directory_access_denied", str(exc))
except OSError as exc:
    fail("container_list_failed", str(exc))

entries = []
for name in names:
    full = os.path.join(requested, name)
    try:
        item_stat = os.lstat(full)
    except OSError:
        continue
    if stat.S_ISLNK(item_stat.st_mode):
        continue
    if stat.S_ISDIR(item_stat.st_mode):
        real_child = os.path.realpath(full)
        if blocked(real_child) or real_child != os.path.normpath(full):
            continue
        kind = "directory"
    elif stat.S_ISREG(item_stat.st_mode):
        kind = "file"
    else:
        continue
    entries.append({
        "name": name,
        "path": full if requested != "/" else "/" + name,
        "kind": kind,
        "size": item_stat.st_size if kind == "file" else None,
        "modifiedAt": datetime.datetime.fromtimestamp(
            item_stat.st_mtime, datetime.timezone.utc
        ).isoformat(),
    })

entries.sort(key=lambda item: (item["kind"] != "directory", item["name"].casefold()))
truncated = len(entries) > MAX_ENTRIES
entries = entries[:MAX_ENTRIES]
parent = None if requested == "/" else (os.path.dirname(requested.rstrip("/")) or "/")
print(json.dumps({
    "ok": True,
    "path": requested,
    "parent": parent,
    "entries": entries,
    "truncated": truncated,
}, ensure_ascii=False))
"""


CONTAINER_FILE_STREAM_SCRIPT = r"""
import json
import os
import stat
import sys

BLOCKED = ("/proc", "/sys", "/dev", "/run")
requested = os.path.normpath(sys.argv[1])
out = sys.stdout.buffer


def blocked(path):
    return any(path == root or path.startswith(root + "/") for root in BLOCKED)


def fail(code, details=""):
    out.write((json.dumps({"ok": False, "error": code, "details": details}, ensure_ascii=False) + "\n").encode("utf-8"))
    out.flush()
    raise SystemExit(0)


real = os.path.realpath(requested)
if requested != real:
    fail("container_file_access_denied", "symlink_path")
if blocked(real):
    fail("container_path_blocked")

flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
try:
    fd = os.open(requested, flags)
except FileNotFoundError:
    fail("container_file_not_found")
except PermissionError as exc:
    fail("container_file_access_denied", str(exc))
except OSError as exc:
    fail("container_file_read_failed", str(exc))

try:
    file_stat = os.fstat(fd)
    if not stat.S_ISREG(file_stat.st_mode):
        fail("container_file_access_denied", "not_regular_file")
    name = os.path.basename(requested) or "download"
    out.write((json.dumps({"ok": True, "name": name, "size": file_stat.st_size}, ensure_ascii=False) + "\n").encode("utf-8"))
    out.flush()
    while True:
        chunk = os.read(fd, 64 * 1024)
        if not chunk:
            break
        out.write(chunk)
finally:
    os.close(fd)
"""


def list_browser_container_directory(path):
    safe_path = normalize_container_browser_path(path)
    if not safe_path:
        return None, "container_path_invalid", ""
    if container_browser_path_blocked(safe_path):
        return None, "container_path_blocked", ""

    try:
        result = docker_exec(
            ["python3", "-c", CONTAINER_DIRECTORY_LIST_SCRIPT, safe_path, str(CONTAINER_FILE_BROWSER_MAX_ENTRIES)],
            timeout=CONTAINER_FILE_BROWSER_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "container_unavailable", str(exc)

    try:
        payload = json.loads((result.stdout or "").strip())
    except json.JSONDecodeError:
        details = (result.stderr or result.stdout or "").strip()
        return None, "container_unavailable" if result.returncode != 0 else "container_list_failed", details

    if not isinstance(payload, dict):
        return None, "container_list_failed", "invalid_payload"
    if payload.get("ok") is not True:
        return None, str(payload.get("error") or "container_list_failed"), str(payload.get("details") or "")
    return payload, "", ""


def open_browser_container_download(path):
    safe_path = normalize_container_browser_path(path)
    if not safe_path:
        return None, None, "container_path_invalid", ""
    if container_browser_path_blocked(safe_path):
        return None, None, "container_path_blocked", ""

    try:
        process = subprocess.Popen(
            ["docker", "exec", browser_container_name(), "python3", "-c", CONTAINER_FILE_STREAM_SCRIPT, safe_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        return None, None, "container_unavailable", str(exc)

    try:
        header_line = process.stdout.readline(64 * 1024) if process.stdout else b""
        if not header_line:
            stderr = process.stderr.read().decode("utf-8", "replace").strip() if process.stderr else ""
            process.wait(timeout=2)
            return None, None, "container_unavailable", stderr
        metadata = json.loads(header_line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        process.terminate()
        return None, None, "container_file_read_failed", str(exc)

    if metadata.get("ok") is not True:
        error_code = str(metadata.get("error") or "container_file_read_failed")
        details = str(metadata.get("details") or "")
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.terminate()
        return None, None, error_code, details
    return process, metadata, "", ""


def parse_desktop_entry(content):
    in_entry = False
    data = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_entry = line == "[Desktop Entry]"
            continue
        if not in_entry or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if "[" in key:
            continue
        data.setdefault(key, value.strip())
    return data


def clean_desktop_exec(exec_value):
    return DESKTOP_FIELD_CODE_RE.sub("", exec_value.replace("%%", "%")).strip()


def discover_browser_apps():
    quoted_dirs = " ".join(shlex.quote(path) for path in APP_DESKTOP_DIRS)
    find_result = docker_exec(
        ["sh", "-lc", f"find {quoted_dirs} -maxdepth 1 -type f -name '*.desktop' -print 2>/dev/null | sort"]
    )
    if find_result.returncode != 0:
        return [], find_result.stderr.strip() or "docker_exec_failed"

    apps = []
    seen = set()
    for path in find_result.stdout.splitlines():
        path = path.strip()
        if not path:
            continue
        cat_result = docker_exec(["sh", "-lc", f"cat {shlex.quote(path)} 2>/dev/null"])
        if cat_result.returncode != 0:
            continue
        entry = parse_desktop_entry(cat_result.stdout)
        if entry.get("Type", "Application") != "Application" or entry.get("Hidden", "").lower() == "true":
            continue
        name = entry.get("Name", "").strip()
        exec_value = entry.get("Exec", "").strip()
        if not name or not exec_value:
            continue
        cleaned_exec = clean_desktop_exec(exec_value)
        if not cleaned_exec:
            continue
        dedupe_key = (name.lower(), cleaned_exec)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        app_id = hashlib.sha1(path.encode("utf-8")).hexdigest()[:16]
        apps.append(
            {
                "id": app_id,
                "name": name,
                "exec": cleaned_exec,
                "icon": entry.get("Icon", "").strip(),
                "categories": [part for part in entry.get("Categories", "").split(";") if part],
                "noDisplay": entry.get("NoDisplay", "").lower() == "true",
                "path": path,
            }
        )

    apps.sort(key=lambda app: (app["noDisplay"], app["name"].lower()))
    return apps, None


def launch_browser_app(app):
    try:
        command = shlex.split(app["exec"])
    except ValueError as exc:
        return False, f"invalid_exec: {exc}"
    if not command:
        return False, "empty_exec"

    existing_windows = visible_browser_windows()
    result = subprocess.run(
        [
            "docker",
            "exec",
            "-u",
            "abc",
            "-d",
            "-e",
            "DISPLAY=:1",
            "-e",
            "HOME=/config",
            browser_container_name(),
            *command,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return False, result.stderr.strip() or "docker_exec_failed"
    focus_browser_app_window(app, existing_windows)
    return True, ""


def xdotool(args):
    return subprocess.run(
        [
            "docker",
            "exec",
            "-u",
            "abc",
            "-e",
            "DISPLAY=:1",
            "-e",
            "HOME=/config",
            browser_container_name(),
            "xdotool",
            *args,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )


def visible_browser_windows():
    result = xdotool(["search", "--onlyvisible", "--name", ".*"])
    if result.returncode != 0:
        return set()
    return {line.strip() for line in result.stdout.splitlines() if line.strip().isdigit()}


def activate_browser_window(window_id):
    if not window_id:
        return False
    result = xdotool(["windowactivate", "--sync", window_id])
    return result.returncode == 0


def focus_browser_app_window(app, existing_windows):
    for _ in range(12):
        current_windows = visible_browser_windows()
        new_windows = [window_id for window_id in current_windows if window_id not in existing_windows]
        if new_windows and activate_browser_window(new_windows[-1]):
            return True
        time.sleep(0.25)

    patterns = [app["name"]]
    try:
        command_name = Path(shlex.split(app["exec"])[0]).name
        if command_name:
            patterns.append(command_name)
    except ValueError:
        pass

    for pattern in patterns:
        result = xdotool(["search", "--onlyvisible", "--name", pattern])
        for window_id in reversed([line.strip() for line in result.stdout.splitlines() if line.strip().isdigit()]):
            if activate_browser_window(window_id):
                return True
    return False


def get_running_mac_apps():
    script = """
    tell application "System Events"
        set appList to every process whose visible is true
        set res to {}
        repeat with p in appList
            set pName to name of p
            set pBundle to ""
            try
                set pBundle to bundle identifier of p
            end try
            set end of res to (pName & "|" & pBundle)
        end repeat
        return res
    end tell
    """
    try:
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=3)
        if res.returncode != 0:
            return []
        items = []
        raw = res.stdout.strip()
        if not raw:
            return []
        parts = [p.strip() for p in raw.split(", ")]
        for part in parts:
            if "|" in part:
                name, bundle = part.split("|", 1)
            else:
                name, bundle = part, ""
            name = name.strip()
            if name and name not in ("Dock", "System Events"):
                items.append({"name": name, "bundleId": bundle.strip()})
        return items
    except Exception:
        return []


def betterdisplay_remote_geometry():
    if not BETTERDISPLAY_BIN.exists():
        return None
    try:
        result = subprocess.run(
            [str(BETTERDISPLAY_BIN), "get", "-identifiers"],
            capture_output=True,
            text=True,
            timeout=4,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return None
        devices = json.loads(f"[{result.stdout.strip()}]")
        remote = next((item for item in devices if item.get("deviceType") == "VirtualScreen" and item.get("name") == "Fly Remote"), None)
        if not remote:
            return None
        display_id = int(remote["displayID"])

        class CGPoint(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

        class CGSize(ctypes.Structure):
            _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]

        class CGRect(ctypes.Structure):
            _fields_ = [("origin", CGPoint), ("size", CGSize)]

        core_graphics = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))
        core_graphics.CGDisplayBounds.argtypes = [ctypes.c_uint32]
        core_graphics.CGDisplayBounds.restype = CGRect
        bounds = core_graphics.CGDisplayBounds(display_id)
        return {
            "displayId": display_id,
            "x": int(bounds.origin.x),
            "y": int(bounds.origin.y),
            "width": int(bounds.size.width),
            "height": int(bounds.size.height),
        }
    except (OSError, ValueError, KeyError, json.JSONDecodeError, subprocess.TimeoutExpired):
        return None


def normalize_display_resolution(value):
    resolution = str(value or "").strip().lower().replace("×", "x")
    match = DISPLAY_RESOLUTION_RE.fullmatch(resolution)
    if not match:
        return ""
    width, height = (int(part) for part in match.groups())
    if not (640 <= width <= 7680 and 360 <= height <= 4320):
        return ""
    return f"{width}x{height}"


def betterdisplay_command(*arguments):
    if not BETTERDISPLAY_BIN.exists():
        return None, "betterdisplay_unavailable"
    try:
        result = subprocess.run(
            [str(BETTERDISPLAY_BIN), *arguments],
            capture_output=True,
            text=True,
            timeout=12,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, str(exc)
    output = (result.stdout or result.stderr).strip()
    if result.returncode != 0:
        return None, output or f"exit_{result.returncode}"
    return output, ""


def display_identifier_args(target):
    return ["-displayWithMainStatus"] if target == "main" else ["-name=Fly Remote"]


def get_display_resolution(target):
    output, error = betterdisplay_command("get", *display_identifier_args(target), "-resolution")
    return (normalize_display_resolution(output), error) if output is not None else ("", error)


def get_display_modes(target):
    output, error = betterdisplay_command("get", *display_identifier_args(target), "-displayModeList")
    if output is None:
        return [], error
    modes = sorted({mode for line in output.splitlines() if "Unsafe" not in line
                    for mode in re.findall(r"\b\d{3,4}x\d{3,4}\b", line)},
                   key=lambda item: tuple(map(int, item.split("x"))))
    return modes, ""


def closest_display_mode(resolution, modes):
    width, height = (int(part) for part in resolution.split("x"))
    valid_modes = [mode for mode in modes if normalize_display_resolution(mode)]
    if not valid_modes:
        return ""
    return min(valid_modes, key=lambda mode: (
        ((int(mode.split("x")[0]) - width) / width) ** 2
        + ((int(mode.split("x")[1]) - height) / height) ** 2,
        abs(int(mode.split("x")[0]) / int(mode.split("x")[1]) - width / height),
    ))


def get_display_mode_number(target, resolution, hidpi_override=None):
    output, error = betterdisplay_command("get", *display_identifier_args(target), "-displayModeList")
    if error:
        return "", error
    hidpi, error = betterdisplay_command("get", *display_identifier_args(target), "-hiDPI")
    if error:
        return "", error
    if hidpi_override is not None:
        hidpi = hidpi_override
    refresh, error = betterdisplay_command("get", *display_identifier_args(target), "-refreshRate")
    if error:
        return "", error
    candidates = []
    for line in output.splitlines():
        match = re.match(r"^\s*(\d+)\s+-\s+(\d{3,4}x\d{3,4})\s+(.+)$", line)
        if match and match.group(2) == resolution and "Unsafe" not in line:
            details = match.group(3)
            candidates.append((
                ("HiDPI" in details) != (hidpi == "on"),
                not bool(re.search(rf"(?<![-\d]){re.escape(refresh)}\b", details)),
                int(match.group(1)),
            ))
    if not candidates:
        return "", "resolution_not_supported"
    return str(min(candidates)[2]), ""


def set_display_resolution(target, resolution, virtual_presets=()):
    resolution = normalize_display_resolution(resolution)
    if target not in {"main", "virtual"} or not resolution:
        return False, "invalid_display_resolution"

    with DISPLAY_RESOLUTION_LOCK:
        return _set_display_resolution(target, resolution, virtual_presets)


def _set_display_resolution(target, resolution, virtual_presets):

    current, error = get_display_resolution(target)
    if error:
        return False, error
    if current == resolution:
        if target == "main":
            return True, ""
        hidpi, error = betterdisplay_command("get", "-name=Fly Remote", "-hiDPI")
        if error:
            return False, error
        if hidpi == "off":
            return True, ""
    if target == "virtual":
        modes, error = get_display_modes(target)
        if error:
            return False, error
        if resolution not in modes:
            resolution_list = []
            for value in (*DEFAULT_VIRTUAL_RESOLUTIONS, current, *virtual_presets, resolution):
                normalized = normalize_display_resolution(value)
                if normalized and normalized not in resolution_list:
                    resolution_list.append(normalized)
            _, error = betterdisplay_command(
                "set", "-name=Fly Remote", "-useResolutionList=on",
                f"-resolutionList={','.join(resolution_list)}",
            )
            if error:
                return False, error
            # A saved definition does not update a connected virtual display.
            # Reconnect it before selecting a newly advertised macOS mode.
            _, error = betterdisplay_command("set", "-name=Fly Remote", "-connected=off")
            if error:
                return False, error
            time.sleep(1)
            _, error = betterdisplay_command("set", "-name=Fly Remote", "-connected=on")
            if error:
                return False, error
            deadline = time.monotonic() + 10
            while True:
                modes, error = get_display_modes(target)
                if resolution in modes:
                    break
                if time.monotonic() >= deadline:
                    return False, error or "resolution_not_supported"
                time.sleep(0.25)
    mode_number, error = get_display_mode_number(
        target, resolution, hidpi_override="off" if target == "virtual" else None,
    )
    if error:
        return False, error
    _, error = betterdisplay_command("set", *display_identifier_args(target), f"-displayModeNumber={mode_number}")
    if error:
        return False, error
    time.sleep(1)
    applied, error = get_display_resolution(target)
    return (applied == resolution, error or ("" if applied == resolution else "resolution_apply_failed"))


def focus_mac_app(app_name):
    clean_name = str(app_name or "").strip()
    if not clean_name:
        return False, "invalid_app_name"
    try:
        subprocess.Popen(["open", "-a", clean_name])
    except Exception as exc:
        return False, str(exc)

    def _isolate():
        geometry = betterdisplay_remote_geometry()
        if not geometry:
            return
        escaped = clean_name.replace('"', '\\"')
        script = f"""
        tell application "{escaped}"
            reopen
            activate
        end tell
        delay 0.2
        tell application "System Events"
            tell process "{escaped}"
                set frontmost to true
                try
                    set value of attribute "AXFullScreen" of window 1 to false
                end try
                set position of window 1 to {{{geometry['x']}, {geometry['y']}}}
                set size of window 1 to {{{geometry['width']}, {geometry['height']}}}
            end tell
        end tell
        """
        try:
            subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=6)
        except Exception:
            pass

    threading.Thread(target=_isolate, daemon=True).start()
    return True, ""


def humanize_tool_error_payload(payload):
    if not isinstance(payload, dict) or payload.get("ok") is not False:
        return payload

    error_code = payload.get("error")
    message = TOOL_ERROR_MESSAGES.get(error_code)
    if not message:
        return payload

    result = dict(payload)
    technical_details = str(result.get("details") or "").strip()
    if technical_details and technical_details != message:
        result["technicalDetails"] = technical_details
    result["details"] = message
    result["message"] = message
    result.setdefault("summary", message)
    return result



def documents_root():
    """Return the resolved VM Documents directory, creating it when needed."""
    try:
        DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
        return DOCUMENTS_DIR.resolve(strict=True), ""
    except OSError as exc:
        return None, str(exc)


def mirror_document_to_browser(source_path):
    """Copy one uploaded document into the persistent Chromium profile volume."""
    container = browser_container_name()
    destination = f"{BROWSER_DOCUMENTS_DIR}/{source_path.name}"
    commands = (
        ["docker", "exec", "-u", "root", container, "mkdir", "-p", BROWSER_DOCUMENTS_DIR],
        ["docker", "cp", str(source_path), f"{container}:{destination}"],
        [
            "docker", "exec", "-u", "root", container,
            "sh", "-c", 'chown abc:dialout "$1" && chmod u+rw,go+r "$1"',
            "sh", destination,
        ],
    )
    try:
        for command in commands:
            result = subprocess.run(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
                timeout=15,
            )
            if result.returncode != 0:
                return False, result.stderr.strip() or f"exit_{result.returncode}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    return True, ""


def normalize_document_file_name(value):
    """Accept one plain UTF-8 filename; never accept a path."""
    name = str(value or "").strip()
    if (
        not name
        or name in {".", ".."}
        or "/" in name
        or "\\" in name
        or any(ord(char) < 32 or ord(char) == 127 for char in name)
        or len(name.encode("utf-8")) > 240
    ):
        return ""
    return name


def list_document_files():
    root, root_error = documents_root()
    if root_error:
        return None, "documents_unavailable", root_error

    files = []
    try:
        for entry in root.iterdir():
            try:
                if entry.is_symlink() or not entry.is_file():
                    continue
                resolved = entry.resolve(strict=True)
                if resolved.parent != root:
                    continue
                stat = entry.stat()
            except (OSError, RuntimeError):
                continue
            files.append({
                "name": entry.name,
                "size": stat.st_size,
                "modifiedAt": datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(),
            })
    except OSError as exc:
        return None, "documents_list_failed", str(exc)

    files.sort(key=lambda item: (item["modifiedAt"], item["name"].casefold()), reverse=True)
    return files, "", ""


FILE_DELETE_SCRIPT = r"""
import json, os, stat, sys
root, name = sys.argv[1:3]
result = {"ok": True, "deleted": [], "failed": []}
try:
    if os.path.realpath(root) != root:
        raise OSError("symlink_directory")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        names = [name] if name else os.listdir(fd)
        for entry in names:
            try:
                info = os.stat(entry, dir_fd=fd, follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode):
                    if name: result["failed"].append(entry)
                    continue
                os.unlink(entry, dir_fd=fd)
                result["deleted"].append(entry)
            except OSError:
                result["failed"].append(entry)
    finally:
        os.close(fd)
except OSError:
    result = {"ok": False, "error": "file_delete_failed"}
print(json.dumps(result))
"""


def reserve_document_file(root, file_name):
    """Atomically reserve a non-existing filename; collisions get ' (N)' suffixes."""
    original = Path(file_name)
    suffix = original.suffix
    stem = original.name[:-len(suffix)] if suffix else original.name
    for index in range(10000):
        candidate_name = original.name if index == 0 else f"{stem} ({index + 1}){suffix}"
        candidate = root / candidate_name
        try:
            fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            return candidate, fd
        except FileExistsError:
            continue
    raise OSError("too_many_name_collisions")


def open_document_download(file_name):
    """Open one regular Documents file without following a final symlink."""
    name = normalize_document_file_name(file_name)
    if not name:
        return None, "", "file_name_invalid", ""

    root, root_error = documents_root()
    if root_error:
        return None, "", "documents_unavailable", root_error

    root_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        root_fd = os.open(root, root_flags)
    except OSError as exc:
        return None, "", "documents_unavailable", str(exc)

    try:
        file_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            file_fd = os.open(name, file_flags, dir_fd=root_fd)
        except FileNotFoundError:
            return None, "", "file_not_found", ""
        except OSError as exc:
            return None, "", "file_access_denied", str(exc)
    finally:
        os.close(root_fd)

    try:
        file_stat = os.fstat(file_fd)
        if not stat.S_ISREG(file_stat.st_mode):
            os.close(file_fd)
            return None, "", "file_access_denied", "not_regular_file"
        source = os.fdopen(file_fd, "rb")
    except OSError as exc:
        try:
            os.close(file_fd)
        except OSError:
            pass
        return None, "", "file_read_failed", str(exc)

    return source, name, "", ""


def operation_failure_message(operation, step):
    step = str(step or "")
    if operation == "recovery":
        if step in {"docker-info", "docker-system-df"}:
            return "Docker недоступен. Проверьте, что Colima и Docker запущены."
        if step.startswith("colima-"):
            return "Не удалось перезапустить Colima. Проверьте состояние виртуальной машины Docker."
        if step == "launch-browser":
            return "Не удалось запустить Chromium. Проверьте Docker и контейнер браузера."
        if step.startswith("launchctl-bootstrap-"):
            return "Не удалось загрузить одну из системных служб Fly Terminal."
        if step == "wait-for-ports":
            return "Не все компоненты Fly Terminal запустились за отведённое время."
        if step == "http-browser":
            return "Chromium запущен, но его веб-интерфейс недоступен."
        if step == "ws-browser":
            return "Chromium запущен, но WebSocket-соединение браузера недоступно."
        if step == "ws-terminal":
            return "Терминальный WebSocket не восстановился."
        if step.startswith("launchctl-"):
            return "Не удалось проверить состояние одной из системных служб Fly Terminal."
        if step == "docker-ps-browser":
            return "Не удалось проверить состояние контейнера Chromium."
        if step == "disk-space":
            return "Не удалось проверить свободное место на диске."
        return "Восстановление Chromium завершилось с ошибкой. Подробности сохранены в журнале."

    if operation == "update":
        if step in {"git-status", "preflight"}:
            return "Обновление остановлено: есть локальные изменения или не удалось проверить состояние репозитория."
        if step == "git-fetch":
            return "Не удалось получить обновления из origin/main. Проверьте доступ к GitHub."
        if step == "git-pull":
            return "Не удалось применить обновление из origin/main. Проверьте состояние локальной ветки."
        if step.startswith("restart-"):
            return "Не удалось перезапустить одну из системных служб Fly Terminal."
        if step.startswith("check-port-"):
            return "После обновления один из компонентов Fly Terminal не запустился за отведённое время."
        return "Обновление Fly Terminal остановлено из-за ошибки. Подробности сохранены в журнале."

    return "Операция завершилась с ошибкой."


def humanize_operation_status(status, operation):
    if not isinstance(status, dict):
        return status

    result = dict(status)
    entries = []
    for entry in status.get("entries") or []:
        if not isinstance(entry, dict):
            entries.append(entry)
            continue
        normalized = dict(entry)
        if normalized.get("ok") is False:
            technical_message = str(normalized.get("message") or "").strip()
            if technical_message:
                normalized["technicalMessage"] = technical_message
            if operation != "update" or normalized.get("step") != "preflight":
                normalized["message"] = operation_failure_message(operation, normalized.get("step"))
        entries.append(normalized)
    result["entries"] = entries

    if result.get("state") == "failed":
        latest_failure = next(
            (entry for entry in reversed(entries) if isinstance(entry, dict) and entry.get("ok") is False
             and (operation != "update" or entry.get("step") != "fatal")),
            None,
        )
        if latest_failure:
            result["summary"] = latest_failure.get("message") or result.get("summary")
    return result


def send_json(handler, status_code, payload):
    payload = humanize_tool_error_payload(payload)
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status_code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    handler.end_headers()
    if body:
        handler.wfile.write(body)


def extract_last_codex_answer(captured_text):
    lines = captured_text.splitlines()
    end_index = next(
        (index for index in range(len(lines) - 1, -1, -1) if CODEX_ANSWER_END_RE.match(lines[index])),
        None,
    )
    if end_index is None:
        return ""

    start_index = next(
        (index for index in range(end_index - 1, -1, -1) if CODEX_ANSWER_START_RE.match(lines[index])),
        None,
    )
    if start_index is None:
        return ""

    answer_lines = lines[start_index + 1:end_index]
    while answer_lines and not answer_lines[0].strip():
        answer_lines.pop(0)
    while answer_lines and not answer_lines[-1].strip():
        answer_lines.pop()
    if not answer_lines:
        return ""

    answer_lines[0] = re.sub(r"^\s*•\s?", "", answer_lines[0], count=1)
    answer_lines = [line[2:] if line.startswith("  ") else line for line in answer_lines]
    return "\n".join(answer_lines).strip()


def pid_is_running(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def read_recovery_status():
    if not RECOVERY_STATUS_FILE.exists():
        return {
            "ok": True,
            "state": "idle",
            "summary": "Восстановление еще не запускалось",
            "entries": [],
        }
    try:
        status = json.loads(RECOVERY_STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "ok": False,
            "state": "unknown",
            "summary": "Не удалось прочитать статус восстановления",
            "entries": [],
        }

    if status.get("state") == "running" and not pid_is_running(status.get("pid")):
        status["state"] = "failed"
        status["ok"] = False
        status["summary"] = "Процесс восстановления не найден"
    return humanize_operation_status(status, "recovery")


def read_update_status():
    if not UPDATE_STATUS_FILE.exists():
        return {"ok": True, "state": "idle", "summary": "Обновление еще не запускалось", "entries": []}
    try:
        status = json.loads(UPDATE_STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"ok": False, "state": "unknown", "summary": "Не удалось прочитать статус обновления", "entries": []}
    if status.get("state") == "running" and not pid_is_running(status.get("pid")):
        status["state"] = "failed"
        status["ok"] = False
        status["summary"] = "Процесс обновления не найден"
    return humanize_operation_status(status, "update")


def normalize_ui_preferences(payload):
    if not isinstance(payload, dict):
        return {}

    preferences = {}
    theme = str(payload.get("theme") or "").strip()
    if theme in VALID_UI_THEMES:
        preferences["theme"] = theme

    density = str(payload.get("density") or "").strip()
    if density in VALID_UI_DENSITIES:
        preferences["density"] = density

    orientation = str(payload.get("toolbarOrientation") or "").strip()
    if orientation in VALID_TOOLBAR_ORIENTATIONS:
        preferences["toolbarOrientation"] = orientation

    split_layout = str(payload.get("splitLayout") or "").strip()
    if split_layout in VALID_SPLIT_LAYOUTS:
        preferences["splitLayout"] = split_layout

    browser_backend = str(payload.get("browserBackend") or "").strip().lower()
    if browser_backend in {"native", "chromium"}:
        preferences["browserBackend"] = browser_backend

    desktop_mode = str(payload.get("desktopMode") or "").strip().lower()
    if desktop_mode in VALID_DESKTOP_MODES:
        preferences["desktopMode"] = desktop_mode

    desktop_display = payload.get("desktopDefaultDisplay")
    if isinstance(desktop_display, str) and desktop_display in {"main", "virtual"}:
        preferences["desktopDefaultDisplay"] = desktop_display

    desktop_scale_mode = str(payload.get("desktopScaleMode") or "").strip().lower()
    if desktop_scale_mode in VALID_DESKTOP_SCALE_MODES:
        preferences["desktopScaleMode"] = desktop_scale_mode

    desktop_resolution = str(payload.get("desktopResolution") or "").strip().lower()
    if desktop_resolution in VALID_DESKTOP_RESOLUTIONS:
        preferences["desktopResolution"] = desktop_resolution

    if isinstance(payload.get("desktopAutoResize"), bool):
        preferences["desktopAutoResize"] = payload["desktopAutoResize"]

    try:
        desktop_fps = int(payload.get("desktopFps"))
    except (TypeError, ValueError):
        desktop_fps = 0
    if desktop_fps in VALID_DESKTOP_FPS:
        preferences["desktopFps"] = desktop_fps

    # Native WebRTC uses the same durable, authenticated preference store as
    # the terminal UI. Browser and desktop streams have independent profiles.
    for prefix in ("nativeDesktop", "nativeBrowser"):
        priority = payload.get(f"{prefix}MediaPriority")
        if isinstance(priority, str) and priority in {"audio", "balanced", "video"}:
            preferences[f"{prefix}MediaPriority"] = priority
        audio = payload.get(f"{prefix}AudioMode")
        if isinstance(audio, str) and audio in {"off", "client", "both"}:
            preferences[f"{prefix}AudioMode"] = audio

        quality = payload.get(f"{prefix}QualityMode")
        if isinstance(quality, str) and quality in {"auto", "text", "smooth", "data"}:
            preferences[f"{prefix}QualityMode"] = quality

        pinned = payload.get(f"{prefix}HudPinned")
        if isinstance(pinned, bool):
            preferences[f"{prefix}HudPinned"] = pinned

        position = payload.get(f"{prefix}HudPosition")
        if isinstance(position, dict):
            try:
                x, y = float(position["x"]), float(position["y"])
            except (ValueError, TypeError, KeyError, OverflowError):
                pass
            else:
                if 0 <= x <= 10000 and 0 <= y <= 10000:
                    preferences[f"{prefix}HudPosition"] = {"x": x, "y": y}

        try:
            timeout = int(payload.get(f"{prefix}IdleTimeoutSeconds"))
        except (TypeError, ValueError, OverflowError):
            timeout = 0
        if timeout in {60, 180, 300, 600, 900, 1800, 3600}:
            preferences[f"{prefix}IdleTimeoutSeconds"] = timeout

    browser_display = payload.get("nativeBrowserDisplay")
    if isinstance(browser_display, str) and browser_display in {"main", "Fly Browser"}:
        preferences["nativeBrowserDisplay"] = browser_display

    browser_resolution = payload.get("nativeBrowserResolution")
    if isinstance(browser_resolution, str) and browser_resolution in VALID_DESKTOP_RESOLUTIONS:
        preferences["nativeBrowserResolution"] = browser_resolution
    browser_scale = payload.get("nativeBrowserScaleMode")
    if isinstance(browser_scale, str) and browser_scale in VALID_DESKTOP_SCALE_MODES:
        preferences["nativeBrowserScaleMode"] = browser_scale
    try:
        browser_fps = int(payload.get("nativeBrowserFps"))
    except (TypeError, ValueError, OverflowError):
        browser_fps = 0
    if browser_fps in VALID_DESKTOP_FPS:
        preferences["nativeBrowserFps"] = browser_fps

    for key in ("mainResolutionPresets", "virtualResolutionPresets"):
        values = payload.get(key)
        if isinstance(values, list):
            normalized_values = []
            for value in values[:20]:
                normalized = normalize_display_resolution(value)
                if normalized and normalized not in normalized_values:
                    normalized_values.append(normalized)
            preferences[key] = normalized_values

    try:
        font_size = int(payload.get("fontSize"))
    except (TypeError, ValueError):
        font_size = 0
    if font_size in VALID_FONT_SIZES:
        preferences["fontSize"] = font_size

    font_family = str(payload.get("fontFamily") or "").strip()
    if font_family in VALID_UI_FONT_FAMILIES:
        preferences["fontFamily"] = font_family

    window_title = str(payload.get("windowTitle") or "").strip()
    if window_title:
        preferences["windowTitle"] = window_title[:80]

    if isinstance(payload.get("panelCollapsed"), bool):
        preferences["panelCollapsed"] = payload["panelCollapsed"]

    snippets = payload.get("snippets")
    if isinstance(snippets, list):
        normalized_snippets = []
        seen_ids = set()
        for raw_snippet in snippets[:50]:
            if not isinstance(raw_snippet, dict):
                continue
            snippet_id = str(raw_snippet.get("id") or "").strip()[:80]
            name = str(raw_snippet.get("name") or "").strip()[:80]
            content = str(raw_snippet.get("content") or "")[:4000]
            if not snippet_id or snippet_id in seen_ids or not name or not content:
                continue
            seen_ids.add(snippet_id)
            normalized_snippets.append({"id": snippet_id, "name": name, "content": content})
        preferences["snippets"] = normalized_snippets
    return preferences


def read_ui_preferences():
    with UI_PREFERENCES_LOCK:
        if not UI_PREFERENCES_FILE.exists():
            return {"ok": True, "theme": None}
        try:
            payload = json.loads(UI_PREFERENCES_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"ok": True, "theme": None}

    preferences = normalize_ui_preferences(payload)
    return {"ok": True, **preferences}


def write_ui_preferences(preferences):
    UI_PREFERENCES_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_path = UI_PREFERENCES_FILE.with_name(f"{UI_PREFERENCES_FILE.name}.tmp")
    with UI_PREFERENCES_LOCK:
        current = {}
        if UI_PREFERENCES_FILE.exists():
            try:
                current = normalize_ui_preferences(json.loads(UI_PREFERENCES_FILE.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                pass
        payload = {**current, **preferences, "updatedAt": datetime.now().isoformat()}
        serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        temp_path.write_text(serialized, encoding="utf-8")
        os.replace(temp_path, UI_PREFERENCES_FILE)



def current_upload_limit():
    with UPLOAD_LIMIT_LOCK:
        try:
            value = json.loads(UPLOAD_LIMIT_FILE.read_text(encoding="utf-8"))["maxUploadMiB"]
            if type(value) is int and 1 <= value <= 1024:
                return value * 1024 * 1024
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return MAX_UPLOAD_BYTES


def write_upload_limit(value):
    with UPLOAD_LIMIT_LOCK:
        UPLOAD_LIMIT_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary = UPLOAD_LIMIT_FILE.with_name(UPLOAD_LIMIT_FILE.name + ".tmp")
        temporary.write_text(json.dumps({"maxUploadMiB": value}) + "\n", encoding="utf-8")
        os.replace(temporary, UPLOAD_LIMIT_FILE)


# The gateway runs on a separate HTTPS origin. Probe services on loopback here,
# rather than trying to read cross-origin 8443/10000 responses in the browser.
GATEWAY_PROBE_TIMEOUT_SECONDS = 1.5


def _gateway_http_probe(port, path="/", *, headers=None, websocket=False, gateway_page=False):
    connection = http.client.HTTPConnection("127.0.0.1", int(port), timeout=GATEWAY_PROBE_TIMEOUT_SECONDS)
    try:
        connection.request("GET", path, headers=headers or {})
        response = connection.getresponse()
        if websocket:
            # A websocket-only server rejects a normal HTTP GET with 400/426.
            return response.status in (400, 426)
        if not (200 <= response.status < 400 or response.status == 401):
            return False
        if gateway_page:
            # The gateway's own Basic Auth was supplied in the request. A 401
            # from the upstream RoomAudio server means it is running but needs
            # its separate credentials, so it must count as reachable.
            if response.status == 401:
                return True
            # Reject Caddy's catch-all Gateway HTML when /roomaudio/ is absent.
            snippet = response.read(32768).decode("utf-8", errors="replace").lower()
            if "<title>gateway</title>" in snippet or "<strong>fly terminal</strong>" in snippet:
                return False
        return True
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def gateway_service_statuses():
    user = os.environ.get("TERMINAL_USER", "")
    password = os.environ.get("TERMINAL_PASSWORD", "")
    gateway_headers = {}
    if user and password:
        encoded = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
        gateway_headers["Authorization"] = f"Basic {encoded}"

    checks = {
        "terminal": lambda: _gateway_http_probe(
            os.environ.get("TTYD_PORT", "7682"),
            os.environ.get("TERMINAL_BASE_PATH", "/terminal").rstrip("/") + "/",
        ),
        "native": lambda: (
            os.environ.get("FLY_NATIVE_BROWSER_ENABLED", "1") == "1"
            and _gateway_http_probe(os.environ.get("FLY_NATIVE_BROWSER_STREAMER_PORT", "5906"), websocket=True)
        ),
        "fallback": lambda: (
            os.environ.get("FLY_BROWSER_ENABLED", "0") == "1"
            and _gateway_http_probe(os.environ.get("FLY_BROWSER_HOST_PORT", "7690"))
        ),
        "roomaudio": lambda: (
            bool(gateway_headers)
            and _gateway_http_probe(os.environ.get("CADDY_PORT", "8080"), "/roomaudio/",
                                    headers=gateway_headers, gateway_page=True)
        ),
        "yt": lambda: _gateway_http_probe(os.environ.get("FLY_YT_TRANSCRIBER_PORT", "8787")),
        "spruthub": lambda: (
            os.environ.get("FLY_SPRUTHUB_ENABLED", "0") == "1"
            and _gateway_http_probe(os.environ.get("FLY_SPRUTHUB_FORWARD_PORT", "7693"))
        ),
    }
    # A stalled upstream must not delay unrelated status checks.
    with ThreadPoolExecutor(max_workers=len(checks)) as pool:
        futures = {key: pool.submit(check) for key, check in checks.items()}
        return {key: ("up" if future.result() else "down") for key, future in futures.items()}


class SessionControlHandler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        send_json(self, 200, {})

    def do_GET(self):
        if self.path == "/api/gateway/status":
            send_json(self, 200, {"ok": True, "services": gateway_service_statuses()})
            return

        if self.path == "/api/sessions/list":
            result = subprocess.run(
                ["tmux", "list-sessions", "-F", "#{session_name}"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            sessions = []
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    if line.startswith("fly-terminal-"):
                        sessions.append(line.replace("fly-terminal-", "", 1))
            send_json(self, 200, {"ok": True, "sessions": sessions})
            return

        if self.path == "/api/ui/preferences":
            send_json(self, 200, read_ui_preferences())
            return

        if self.path == "/api/files/list":
            self._handle_documents_list()
            return

        if urlsplit(self.path).path == "/api/files/download":
            self._handle_document_download()
            return

        if urlsplit(self.path).path == "/api/container/files/list":
            self._handle_container_files_list()
            return

        if urlsplit(self.path).path == "/api/container/files/download":
            self._handle_container_file_download()
            return

        if self.path == "/api/browser/config":
            native_enabled = os.environ.get("FLY_NATIVE_BROWSER_ENABLED", "1") == "1"
            fallback_enabled = os.environ.get("FLY_BROWSER_ENABLED", "0") == "1"
            fallback_url = os.environ.get("FLY_BROWSER_URL", "/browser/")
            native_stream_path = os.environ.get("FLY_NATIVE_BROWSER_STREAM_URL", "/native-browser-stream-ws")
            native_url = (
                "/desktop/webrtc.html?"
                f"path={quote(native_stream_path.lstrip('/'))}"
                "&autoconnect=true&client=browser&resolution=1920x1080&fps=60&scale=contain"
                "&display=Fly%20Browser"
            ) if native_enabled else ""
            primary_url = native_url or (fallback_url if fallback_enabled else "")
            send_json(
                self,
                200,
                {
                    "ok": True,
                    "enabled": bool(primary_url),
                    "url": primary_url,
                    "nativeUrl": native_url,
                    "fallbackUrl": fallback_url if fallback_enabled else "",
                    "backend": "native" if native_url else ("chromium" if fallback_enabled else ""),
                },
            )
            return

        if self.path == "/api/desktop/config":
            enabled = os.environ.get("FLY_DESKTOP_ENABLED", "1") == "1"
            desktop_url = os.environ.get("FLY_DESKTOP_URL", "/desktop/")
            password = os.environ.get("FLY_DESKTOP_PASSWORD", "")
            params = "path=desktop-ws&autoconnect=true&resize=scale&quality=6&compression=0&show_dot=true"
            if password:
                params += f"&password={quote(password)}"
            vnc_url = f"{desktop_url.rstrip('/')}/vnc.html?{params}"
            webrtc_url = os.environ.get("FLY_DESKTOP_STREAM_URL", "/desktop-stream-ws")
            streamer_port = int(os.environ.get("FLY_STREAMER_PORT", 5905))
            send_json(
                self,
                200,
                {
                    "ok": True,
                    "enabled": enabled,
                    "url": vnc_url if enabled else "",
                    "vncUrl": vnc_url if enabled else "",
                    "webrtcUrl": webrtc_url if enabled else "",
                    "streamerPort": streamer_port,
                    "rawUrl": desktop_url if enabled else "",
                },
            )
            return

        if self.path == "/api/desktop/displays":
            main_resolution, main_error = get_display_resolution("main")
            virtual_resolution, virtual_error = get_display_resolution("virtual")
            main_modes, _ = get_display_modes("main")
            virtual_modes, _ = get_display_modes("virtual")
            send_json(self, 200, {
                "ok": not (main_error or virtual_error),
                "main": {"resolution": main_resolution, "modes": main_modes, "error": main_error},
                "virtual": {"resolution": virtual_resolution, "modes": virtual_modes, "error": virtual_error},
            })
            return

        if self.path == "/api/mac/apps/list":
            apps = get_running_mac_apps()
            send_json(self, 200, {"ok": True, "apps": apps})
            return

        if self.path == "/api/mac/open-permissions":
            try:
                subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"])
                send_json(self, 200, {"ok": True})
            except Exception as exc:
                send_json(self, 500, {"ok": False, "error": str(exc)})
            return

        if self.path == "/api/apps/list":
            apps, error = discover_browser_apps()
            if error:
                send_json(self, 503, {"ok": False, "error": error, "apps": []})
            else:
                send_json(self, 200, {"ok": True, "apps": apps})
            return

        if self.path == "/api/system/recover/status":
            send_json(self, 200, read_recovery_status())
            return

        if self.path == "/api/system/update/status":
            send_json(self, 200, read_update_status())
            return

        if self.path in {"/api/vpn/amnezia/profiles", "/api/vpn/amnezia/status"}:
            needs_catalog = self.path.endswith("/profiles")
            if needs_catalog and not AMNEZIA_ACTION_LOCK.acquire(blocking=False):
                send_json(self, 409, {"ok": False, "error": "amnezia_action_busy", "profiles": []})
                return
            try:
                data = amnezia_ax.command("list" if needs_catalog else "status")
                send_json(self, 200, {"ok": True, **data})
            except amnezia_ax.AmneziaAXError as exc:
                send_json(self, 503, {"ok": False, "error": str(exc), "profiles": []})
            finally:
                if needs_catalog:
                    AMNEZIA_ACTION_LOCK.release()
            return

        if self.path == "/api/vpn/happ/status":
            if happ_desktop.available():
                send_json(self, 200, {"ok": True, "service": "Happ Desktop", "state": "Управляется в Happ Desktop",
                                      "canReconnect": False})
                return
            state, error = happ_vpn_status()
            payload = {
                "ok": not error,
                "service": HAPP_VPN_SERVICE,
                "state": state,
                "location": happ_current_location(),
            }
            try:
                native = happ_accessibility_catalog()
                payload["location"] = native.get("current") or payload["location"]
                payload["subscription"] = native.get("currentSubscription", "")
            except HappAXError:
                pass
            if error:
                payload.update({"error": "happ_service_unavailable", "details": error})
            send_json(self, 200 if not error else 503, payload)
            return

        if urlsplit(self.path).path in {"/api/vpn/happ/locations", "/api/vpn/happ/subscriptions"}:
            try:
                catalog = happ_ui_catalog()
            except (HappAXError, happ_desktop.HappDesktopError) as exc:
                send_json(self, 503, {"ok": False, "error": str(exc)})
                return
            public_subscriptions = [
                {
                    "id": subscription["id"],
                    "label": subscription["label"],
                    "locations": [
                        {"id": location["id"], "label": location["label"],
                         "ping": HAPP_PING_MEASUREMENTS.latest(subscription["id"], location)}
                        for location in subscription["locations"]
                    ],
                }
                for subscription in catalog["subscriptions"]
            ]
            send_json(self, 200, {
                "ok": True,
                "current": catalog["current"],
                "currentSubscriptionId": catalog["currentSubscriptionId"],
                "currentSubscription": catalog["currentSubscription"],
                "currentLocationId": catalog["currentLocationId"],
                "subscriptions": public_subscriptions,
                "configured": bool(public_subscriptions),
                "source": catalog.get("source", "happ-plus"),
                "canSwitch": catalog.get("canSwitch", True),
                "canReconnect": catalog.get("canReconnect", True),
                "canPing": catalog.get("canPing", False),
                "selectionLabel": catalog.get("selectionLabel", "Сейчас"),
                "notice": catalog.get("notice", ""),
            })
            return

        send_json(self, 404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        if self.path == "/api/ui/preferences":
            self._handle_ui_preferences()
        elif self.path == "/api/files/limit":
            self._handle_upload_limit()
        elif self.path == "/api/session/terminate":
            self._handle_terminate()
        elif self.path == "/api/session/info":
            self._handle_info()
        elif self.path == "/api/session/last-answer":
            self._handle_last_answer()
        elif self.path == "/api/session/run-snippet":
            self._handle_run_snippet()
        elif self.path in {"/api/files/delete", "/api/container/files/delete"}:
            self._handle_file_delete()
        elif self.path == "/api/files/upload":
            self._handle_document_upload()
        elif self.path == "/api/session/upload-image":
            self._handle_upload_image()
        elif self.path == "/api/apps/launch":
            self._handle_launch_app()
        elif self.path == "/api/mac/apps/focus":
            self._handle_mac_app_focus()
        elif self.path == "/api/desktop/display-resolution":
            self._handle_display_resolution()
        elif self.path == "/api/desktop/wake-display":
            self._handle_wake_display()
        elif self.path == "/api/system/recover":
            self._handle_recover()
        elif self.path == "/api/system/update":
            self._handle_update()
        elif self.path == "/api/vpn/amnezia/select":
            self._handle_amnezia_select()
        elif self.path == "/api/vpn/happ/reconnect":
            self._handle_happ_reconnect()
        elif self.path == "/api/vpn/happ/location":
            self._handle_happ_location()
        elif self.path == "/api/vpn/happ/ping":
            self._handle_happ_ping()
        else:
            send_json(self, 404, {"ok": False, "error": "not_found"})

    def _handle_wake_display(self):
        global DISPLAY_WAKE_LAST
        if sys.platform != "darwin":
            send_json(self, 501, {"ok": False, "error": "macos_only"})
            return
        with DISPLAY_WAKE_LOCK:
            now = time.monotonic()
            if now - DISPLAY_WAKE_LAST >= 25:
                try:
                    subprocess.Popen(
                        ["/usr/bin/caffeinate", "-d", "-u", "-t", "65"],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                except OSError as exc:
                    send_json(self, 500, {"ok": False, "error": str(exc)})
                    return
                DISPLAY_WAKE_LAST = now
        send_json(self, 200, {"ok": True})

    def _handle_mac_app_focus(self):
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return
        app_name = str(payload.get("name") or "").strip()
        ok, details = focus_mac_app(app_name)
        if not ok:
            send_json(self, 500, {"ok": False, "error": "focus_failed", "details": details})
            return
        send_json(self, 200, {"ok": True, "app": app_name})

    def _handle_display_resolution(self):
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return
        target = str(payload.get("target") or "").strip().lower()
        resolution = normalize_display_resolution(payload.get("resolution"))
        presets = payload.get("presets") if isinstance(payload.get("presets"), list) else []
        automatic = payload.get("automatic") is True
        if target not in {"main", "virtual"} or not resolution:
            send_json(self, 400, {"ok": False, "error": "invalid_display_resolution"})
            return
        if automatic and target == "main":
            modes, details = get_display_modes(target)
            if details:
                send_json(self, 500, {"ok": False, "error": details})
                return
            resolution = closest_display_mode(resolution, modes)
            if not resolution:
                send_json(self, 409, {"ok": False, "error": "resolution_not_supported"})
                return
        ok, details = set_display_resolution(target, resolution, presets)
        if not ok:
            status = 409 if details == "resolution_not_supported" else 500
            send_json(self, status, {"ok": False, "error": details})
            return
        send_json(self, 200, {"ok": True, "target": target, "resolution": resolution})

    def _read_json_body(self, max_bytes=262144):
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            content_length = 0

        if content_length > max_bytes:
            return None, "payload_too_large"

        raw_body = self.rfile.read(content_length)
        try:
            return json.loads(raw_body or b"{}"), None
        except json.JSONDecodeError:
            return None, "invalid_json"

    def _handle_ui_preferences(self):
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return

        preferences = normalize_ui_preferences(payload)
        if not preferences:
            send_json(self, 400, {"ok": False, "error": "invalid_ui_preferences"})
            return

        try:
            write_ui_preferences(preferences)
        except OSError as exc:
            send_json(self, 500, {"ok": False, "error": "ui_preferences_write_failed", "details": str(exc)})
            return

        send_json(self, 200, {"ok": True, **preferences})

    def _handle_upload_limit(self):
        payload, error = self._read_json_body(4096)
        value = payload.get("maxUploadMiB") if isinstance(payload, dict) else None
        if error or type(value) is not int or not 1 <= value <= 1024:
            send_json(self, 400, {"ok": False, "message": "Укажите целое число от 1 до 1024 МиБ."})
            return
        try:
            write_upload_limit(value)
        except OSError:
            send_json(self, 500, {"ok": False, "message": "Не удалось сохранить лимит."})
            return
        send_json(self, 200, {"ok": True, "maxUploadBytes": value * 1024 * 1024})

    def _handle_info(self):
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return

        session_id = str(payload.get("sessionId", ""))
        if not SESSION_RE.fullmatch(session_id):
            send_json(self, 400, {"ok": False, "error": "invalid_session_id"})
            return

        tmux_target = f"fly-terminal-{session_id}"
        # Get CWD of the active pane
        result = subprocess.run(
            ["tmux", "list-panes", "-t", tmux_target, "-F", "#{pane_current_path}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            send_json(self, 404, {"ok": False, "error": "session_not_found"})
            return

        cwd = result.stdout.strip().splitlines()[0]
        send_json(self, 200, {"ok": True, "sessionId": session_id, "cwd": cwd})

    def _handle_run_snippet(self):
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return

        session_id = payload.get("sessionId", "")
        content = payload.get("content", "")
        if not isinstance(session_id, str) or not isinstance(content, str):
            send_json(self, 400, {"ok": False, "error": "invalid_snippet"})
            return
        if not SESSION_RE.fullmatch(session_id):
            send_json(self, 400, {"ok": False, "error": "invalid_session_id"})
            return
        if not content.strip() or len(content) > 4000:
            send_json(self, 400, {"ok": False, "error": "invalid_snippet"})
            return

        tmux_target = f"fly-terminal-{session_id}"
        exists = subprocess.run(
            ["tmux", "has-session", "-t", tmux_target],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        ).returncode == 0
        if exists:
            send_json(self, 409, {"ok": False, "error": "session_exists"})
            return

        script_path = None
        session_created = False
        try:
            script_fd, raw_script_path = tempfile.mkstemp(prefix="fly-terminal-snippet-", suffix=".zsh")
            script_path = Path(raw_script_path)
            with os.fdopen(script_fd, "w", encoding="utf-8") as script_file:
                script_file.write(content)
                if not content.endswith("\n"):
                    script_file.write("\n")
            script_path.chmod(0o700)

            create_result = subprocess.run(
                ["tmux", "new-session", "-d", "-s", tmux_target, "-c", "/", "/bin/zsh", "-l"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if create_result.returncode != 0:
                send_json(self, 500, {"ok": False, "error": "session_start_failed", "details": create_result.stderr.strip()})
                return
            session_created = True

            quoted_path = shlex.quote(str(script_path))
            launch_command = (
                f"/bin/zsh {quoted_path}; "
                f"__fly_snippet_status=$?; rm -f {quoted_path}; "
                "printf '\\n[Сниппет завершён, код %s]\\n' \"$__fly_snippet_status\""
            )
            send_result = subprocess.run(
                ["tmux", "send-keys", "-t", tmux_target, "-l", launch_command],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if send_result.returncode == 0:
                send_result = subprocess.run(
                    ["tmux", "send-keys", "-t", tmux_target, "Enter"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )
            if send_result.returncode != 0:
                subprocess.run(
                    ["tmux", "kill-session", "-t", tmux_target],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                send_json(self, 500, {"ok": False, "error": "snippet_start_failed", "details": send_result.stderr.strip()})
                return

            send_json(self, 200, {"ok": True, "sessionId": session_id, "cwd": "/"})
            script_path = None
        except OSError as exc:
            if session_created:
                subprocess.run(
                    ["tmux", "kill-session", "-t", tmux_target],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            send_json(self, 500, {"ok": False, "error": "snippet_start_failed", "details": str(exc)})
        finally:
            if script_path is not None:
                script_path.unlink(missing_ok=True)

    def _handle_last_answer(self):
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return

        session_id = str(payload.get("sessionId", ""))
        if not SESSION_RE.fullmatch(session_id):
            send_json(self, 400, {"ok": False, "error": "invalid_session_id"})
            return

        tmux_target = f"fly-terminal-{session_id}"
        try:
            result = subprocess.run(
                ["tmux", "capture-pane", "-p", "-J", "-S", "-", "-t", tmux_target],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            send_json(self, 500, {"ok": False, "error": "capture_failed", "details": str(exc)})
            return

        if result.returncode != 0:
            send_json(self, 404, {"ok": False, "error": "session_not_found"})
            return

        answer = extract_last_codex_answer(result.stdout)
        if not answer:
            send_json(self, 404, {"ok": False, "error": "answer_not_found"})
            return
        if len(answer) > MAX_LAST_ANSWER_CHARS:
            send_json(self, 413, {"ok": False, "error": "answer_too_large"})
            return

        send_json(
            self,
            200,
            {"ok": True, "sessionId": session_id, "answer": answer, "characters": len(answer)},
        )

    def _handle_documents_list(self):
        files, error_code, technical_details = list_document_files()
        if error_code:
            send_json(
                self,
                500,
                {"ok": False, "error": error_code, "details": technical_details},
            )
            return
        send_json(
            self,
            200,
            {
                "ok": True,
                "directory": "Documents",
                "maxUploadBytes": current_upload_limit(),
                "files": files,
            },
        )

    def _handle_file_delete(self):
        payload, error = self._read_json_body(65536)
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return
        all_files = payload.get("all") is True
        name = normalize_document_file_name(payload.get("name"))
        if not all_files and not name:
            send_json(self, 400, {"ok": False, "error": "file_name_invalid"})
            return
        container = self.path == "/api/container/files/delete"
        if container:
            root = normalize_container_browser_path(payload.get("directory"))
            if root not in {"/config/Documents", "/config/Downloads"}:
                send_json(self, 400, {"ok": False, "error": "file_delete_failed"})
                return
        else:
            root, root_error = documents_root()
            if root_error:
                send_json(self, 500, {"ok": False, "error": "documents_unavailable"})
                return
        try:
            args = ["python3", "-c", FILE_DELETE_SCRIPT, str(root), "" if all_files else name]
            result = docker_exec(args, timeout=30) if container else subprocess.run(args, capture_output=True, text=True, timeout=30)
            response = json.loads(result.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            response = {"ok": False, "error": "file_delete_failed"}
        send_json(self, 200 if response.get("ok") else 500, response)

    def _handle_document_upload(self):
        upload_limit = current_upload_limit()
        binary = self.headers.get("Content-Type", "").split(";", 1)[0].strip() == "application/octet-stream"
        if binary:
            file_name = normalize_document_file_name(unquote(self.headers.get("X-File-Name", "")))
            try:
                content_length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                content_length = -1
            if not file_name or content_length < 0 or self.headers.get("Transfer-Encoding"):
                self.close_connection = True
                send_json(self, 400, {"ok": False, "error": "file_request_invalid"})
                return
            if content_length > upload_limit:
                self.close_connection = True
                send_json(self, 413, {"ok": False, "error": "file_too_large"})
                return
        else:
            max_body = int(upload_limit * 1.4) + 65536
            payload, error = self._read_json_body(max_body)
            if error:
                status = 413 if error == "payload_too_large" else 400
                send_json(self, status, {"ok": False, "error": error})
                return

            file_name = normalize_document_file_name(payload.get("fileName"))
            if not file_name:
                send_json(self, 400, {"ok": False, "error": "file_name_invalid"})
                return

            data_b64 = payload.get("data")
            if not isinstance(data_b64, str):
                send_json(self, 400, {"ok": False, "error": "file_data_invalid"})
                return
            try:
                content = base64.b64decode(data_b64, validate=True)
            except (ValueError, TypeError):
                send_json(self, 400, {"ok": False, "error": "file_data_invalid"})
                return
            if len(content) > upload_limit:
                send_json(self, 413, {"ok": False, "error": "file_too_large"})
                return

        root, root_error = documents_root()
        if root_error:
            send_json(self, 500, {"ok": False, "error": "documents_unavailable", "details": root_error})
            return

        target_path = None
        fd = None
        try:
            target_path, fd = reserve_document_file(root, file_name)
            with os.fdopen(fd, "wb") as target_file:
                fd = None
                if binary:
                    remaining = content_length
                    self.connection.settimeout(60)
                    while remaining:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise OSError("Upload interrupted")
                        target_file.write(chunk)
                        remaining -= len(chunk)
                else:
                    target_file.write(content)
                target_file.flush()
                os.fsync(target_file.fileno())
        except OSError as exc:
            if fd is not None:
                os.close(fd)
            if target_path is not None:
                try:
                    target_path.unlink(missing_ok=True)
                except OSError:
                    pass
            send_json(self, 500, {"ok": False, "error": "file_write_failed", "details": str(exc)})
            return

        saved_name = target_path.name
        browser_mirrored, browser_mirror_error = mirror_document_to_browser(target_path)
        send_json(
            self,
            201,
            {
                "ok": True,
                "name": saved_name,
                "originalName": file_name,
                "renamed": saved_name != file_name,
                "bytes": content_length if binary else len(content),
                "directory": "Documents",
                "browserMirrored": browser_mirrored,
                "browserMirrorError": browser_mirror_error,
            },
        )

    def _handle_document_download(self):
        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        file_name = (query.get("name") or [""])[0]
        source, safe_name, error_code, technical_details = open_document_download(file_name)
        if error_code:
            if error_code == "file_not_found":
                status = 404
            elif error_code == "file_name_invalid":
                status = 400
            elif error_code == "file_access_denied":
                status = 403
            else:
                status = 500
            send_json(
                self,
                status,
                {"ok": False, "error": error_code, "details": technical_details},
            )
            return

        with source:
            try:
                file_stat = os.fstat(source.fileno())
            except OSError as exc:
                send_json(self, 500, {"ok": False, "error": "file_read_failed", "details": str(exc)})
                return

            mime_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
            suffix = Path(safe_name).suffix
            safe_suffix = suffix if re.fullmatch(r"\.[A-Za-z0-9]{1,12}", suffix or "") else ""
            fallback_name = f"download{safe_suffix}"
            encoded_name = quote(safe_name, safe="")
            self.send_response(200)
            self.send_header("Content-Type", mime_type)
            self.send_header("Content-Disposition", f"attachment; filename=\"{fallback_name}\"; filename*=UTF-8''{encoded_name}")
            self.send_header("Content-Length", str(file_stat.st_size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            try:
                while True:
                    chunk = source.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _handle_container_files_list(self):
        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        path = (query.get("path") or ["/"])[0]
        payload, error_code, technical_details = list_browser_container_directory(path)
        if error_code:
            if error_code == "container_directory_not_found":
                status = 404
            elif error_code in {"container_path_invalid"}:
                status = 400
            elif error_code in {"container_path_blocked", "container_directory_access_denied"}:
                status = 403
            elif error_code == "container_unavailable":
                status = 503
            else:
                status = 500
            send_json(self, status, {"ok": False, "error": error_code, "details": technical_details})
            return
        send_json(self, 200, payload)

    def _handle_container_file_download(self):
        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        path = (query.get("path") or [""])[0]
        process, metadata, error_code, technical_details = open_browser_container_download(path)
        if error_code:
            if error_code == "container_file_not_found":
                status = 404
            elif error_code == "container_path_invalid":
                status = 400
            elif error_code in {"container_path_blocked", "container_file_access_denied"}:
                status = 403
            elif error_code == "container_unavailable":
                status = 503
            else:
                status = 500
            send_json(self, status, {"ok": False, "error": error_code, "details": technical_details})
            return

        safe_name = str(metadata.get("name") or "download")
        file_size = int(metadata.get("size") or 0)
        mime_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
        suffix = Path(safe_name).suffix
        safe_suffix = suffix if re.fullmatch(r"\.[A-Za-z0-9]{1,12}", suffix or "") else ""
        fallback_name = f"download{safe_suffix}"
        encoded_name = quote(safe_name, safe="")

        self.send_response(200)
        self.send_header("Content-Type", mime_type)
        self.send_header("Content-Disposition", f"attachment; filename=\"{fallback_name}\"; filename*=UTF-8''{encoded_name}")
        self.send_header("Content-Length", str(file_size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        try:
            while True:
                chunk = process.stdout.read(64 * 1024) if process.stdout else b""
                if not chunk:
                    break
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            if process.stdout:
                process.stdout.close()
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
            if process.stderr:
                process.stderr.close()

    def _handle_upload_image(self):
        upload_limit = current_upload_limit()
        max_body = int(upload_limit * 1.4) + 4096
        payload, error = self._read_json_body(max_body)
        if error:
            status = 413 if error == "payload_too_large" else 400
            send_json(self, status, {"ok": False, "error": error})
            return

        session_id = str(payload.get("sessionId", ""))
        if not SESSION_RE.fullmatch(session_id):
            send_json(self, 400, {"ok": False, "error": "invalid_session_id"})
            return

        mime_type = str(payload.get("mimeType", "application/octet-stream")).split(";", 1)[0]
        if not mime_type.startswith("image/"):
            send_json(self, 400, {"ok": False, "error": "not_an_image"})
            return

        data_b64 = str(payload.get("data", ""))
        try:
            content = base64.b64decode(data_b64, validate=True)
        except (ValueError, TypeError):
            send_json(self, 400, {"ok": False, "error": "invalid_image_data"})
            return

        if not content:
            send_json(self, 400, {"ok": False, "error": "empty_image"})
            return
        if len(content) > upload_limit:
            send_json(self, 413, {"ok": False, "error": "image_too_large"})
            return

        tmux_target = f"fly-terminal-{session_id}"
        cwd_result = subprocess.run(
            ["tmux", "list-panes", "-t", tmux_target, "-F", "#{pane_current_path}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if cwd_result.returncode != 0:
            send_json(self, 404, {"ok": False, "error": "session_not_found"})
            return

        suggested_name = str(payload.get("fileName", "clipboard-image")).strip()
        safe_stem = UPLOAD_NAME_RE.sub("_", Path(suggested_name).stem).strip(" ._") or "clipboard-image"
        suffix = Path(suggested_name).suffix.lower()
        if not suffix:
            suffix = mimetypes.guess_extension(mime_type) or ".png"
        if suffix == ".jpe":
            suffix = ".jpg"

        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        file_name = f"{safe_stem}-{timestamp}{suffix}"
        cwd = Path(cwd_result.stdout.strip().splitlines()[0]).expanduser()
        fallback_root = Path(os.environ.get(
            "FLY_TERMINAL_UPLOAD_DIR",
            str(Path.home() / "Downloads" / "Fly Terminal Uploads"),
        )).expanduser()
        fallback_dir = fallback_root / session_id

        target_dir = cwd if cwd.is_dir() and os.access(cwd, os.W_OK) else fallback_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / file_name
        target_path.write_bytes(content)

        paste_text = shlex.quote(str(target_path))
        send_result = subprocess.run(
            ["tmux", "send-keys", "-t", tmux_target, "-l", paste_text],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if send_result.returncode != 0:
            send_json(
                self,
                500,
                {"ok": False, "error": "send_failed", "details": send_result.stderr.strip()},
            )
            return

        send_json(
            self,
            200,
            {
                "ok": True,
                "sessionId": session_id,
                "path": str(target_path),
                "inserted": paste_text,
                "bytes": len(content),
            },
        )

    def _handle_launch_app(self):
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return

        app_id = str(payload.get("appId", ""))
        apps, discover_error = discover_browser_apps()
        if discover_error:
            send_json(self, 503, {"ok": False, "error": discover_error})
            return

        app = next((candidate for candidate in apps if candidate["id"] == app_id), None)
        if not app:
            send_json(self, 404, {"ok": False, "error": "app_not_found"})
            return

        ok, launch_error = launch_browser_app(app)
        if not ok:
            send_json(self, 500, {"ok": False, "error": "launch_failed", "details": launch_error})
            return

        send_json(self, 200, {"ok": True, "app": {"id": app["id"], "name": app["name"]}})

    def _handle_recover(self):
        current_status = read_recovery_status()
        if current_status.get("state") == "running":
            send_json(self, 409, {"ok": False, "error": "recovery_already_running", "status": current_status})
            return

        if not RECOVERY_SCRIPT.exists():
            send_json(self, 500, {"ok": False, "error": "recovery_script_missing"})
            return

        RECOVERY_STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        started_status = {
            "ok": True,
            "state": "starting",
            "summary": "Восстановление запускается",
            "step": "starting",
            "pid": None,
            "updatedAt": datetime.now().isoformat(),
            "entries": [],
        }
        RECOVERY_STATUS_FILE.write_text(json.dumps(started_status, ensure_ascii=False, indent=2), encoding="utf-8")

        log_path = RECOVERY_STATUS_FILE.with_suffix(".log")
        log_file = log_path.open("a", encoding="utf-8")
        env = os.environ.copy()
        env["FLY_TERMINAL_RECOVERY_STATUS_FILE"] = str(RECOVERY_STATUS_FILE)
        try:
            process = subprocess.Popen(
                [sys.executable, str(RECOVERY_SCRIPT), "--status-file", str(RECOVERY_STATUS_FILE)],
                cwd=str(REPO_ROOT),
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as exc:
            send_json(self, 500, {"ok": False, "error": "recovery_start_failed", "details": str(exc)})
            return
        finally:
            log_file.close()

        send_json(
            self,
            202,
            {
                "ok": True,
                "state": "running",
                "pid": process.pid,
                "summary": "Восстановление запущено",
            },
        )

    def _handle_update(self):
        current_status = read_update_status()
        if current_status.get("state") in {"running", "starting"}:
            send_json(self, 409, {"ok": False, "error": "update_already_running", "status": current_status})
            return
        if not UPDATE_SCRIPT.exists():
            send_json(self, 500, {"ok": False, "error": "update_script_missing"})
            return

        UPDATE_STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        started_status = {
            "ok": True,
            "state": "starting",
            "summary": "Обновление запускается",
            "step": "starting",
            "pid": None,
            "updatedAt": datetime.now().isoformat(),
            "entries": [],
        }
        UPDATE_STATUS_FILE.write_text(json.dumps(started_status, ensure_ascii=False, indent=2), encoding="utf-8")
        log_path = UPDATE_STATUS_FILE.with_suffix(".log")
        log_file = log_path.open("a", encoding="utf-8")
        env = os.environ.copy()
        env["FLY_TERMINAL_UPDATE_STATUS_FILE"] = str(UPDATE_STATUS_FILE)
        try:
            process = subprocess.Popen(
                [sys.executable, str(UPDATE_SCRIPT), "--status-file", str(UPDATE_STATUS_FILE)],
                cwd=str(REPO_ROOT), env=env, stdout=log_file, stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as exc:
            send_json(self, 500, {"ok": False, "error": "update_start_failed", "details": str(exc)})
            return
        finally:
            log_file.close()
        send_json(self, 202, {"ok": True, "state": "running", "pid": process.pid, "summary": "Обновление запущено"})

    def _handle_amnezia_select(self):
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return
        profile_id = payload.get("profileId") if isinstance(payload, dict) else None
        if not isinstance(profile_id, str) or not re.fullmatch(r"[0-9a-f]{64}", profile_id):
            send_json(self, 400, {"ok": False, "error": "amnezia_invalid_profile"})
            return
        if not AMNEZIA_ACTION_LOCK.acquire(blocking=False):
            send_json(self, 409, {"ok": False, "error": "amnezia_action_busy"})
            return
        try:
            catalog = amnezia_ax.command("list")
            if not any(item.get("id") == profile_id for item in catalog["profiles"]):
                send_json(self, 404, {"ok": False, "error": "amnezia_profile_not_found"})
                return
            result = amnezia_ax.command("select", profile_id)
            if result.get("currentProfileId") != profile_id or result.get("state") != "Connected":
                send_json(self, 504, {"ok": False, "error": "amnezia_selection_unconfirmed"})
                return
            send_json(self, 200, {"ok": True, **result})
        except amnezia_ax.AmneziaAXError as exc:
            send_json(self, 503, {"ok": False, "error": str(exc)})
        finally:
            AMNEZIA_ACTION_LOCK.release()

    def _handle_happ_ping(self):
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return
        try:
            catalog = happ_ui_catalog()
            if not catalog.get("canPing"):
                send_json(self, 409, {"ok": False, "error": "happ_ping_unavailable"})
                return
            subscription = next((sub for sub in catalog["subscriptions"]
                                 if sub["id"] == payload.get("subscriptionId")), None)
            if subscription is None:
                send_json(self, 404, {"ok": False, "error": "happ_subscription_not_found"})
                return
            results = HAPP_PING_MEASUREMENTS.measure(subscription)
            send_json(self, 200, {"ok": True, "method": "tcp", "results": results})
        except happ_ping.PingBusyError:
            send_json(self, 409, {"ok": False, "error": "happ_ping_already_running"})
        except (HappAXError, happ_desktop.HappDesktopError) as exc:
            send_json(self, 503, {"ok": False, "error": str(exc)})

    def _handle_happ_reconnect(self):
        if happ_desktop.available():
            send_json(self, 409, {"ok": False, "error": "happ_desktop_control_unavailable"})
            return
        if not HAPP_RECONNECT_LOCK.acquire(blocking=False):
            send_json(self, 409, {"ok": False, "error": "reconnect_already_running"})
            return

        try:
            initial_state, status_error = happ_vpn_status()
            if status_error:
                send_json(
                    self,
                    503,
                    {"ok": False, "error": "happ_service_unavailable", "details": status_error},
                )
                return

            if initial_state not in {"Disconnected", "Invalid"}:
                stopped, stop_error = run_happ_vpn_command("stop")
                if not stopped:
                    send_json(
                        self,
                        500,
                        {"ok": False, "error": "happ_disconnect_failed", "details": stop_error},
                    )
                    return
                stopped_state, _ = wait_for_happ_vpn({"Disconnected"}, 10)
                if stopped_state != "Disconnected":
                    send_json(
                        self,
                        504,
                        {"ok": False, "error": "happ_disconnect_timeout", "state": stopped_state},
                    )
                    return

            started, start_error = run_happ_vpn_command("start")
            if not started:
                send_json(
                    self,
                    500,
                    {"ok": False, "error": "happ_connect_failed", "details": start_error},
                )
                return

            final_state, final_error = wait_for_happ_vpn({"Connected"}, 20)
            if final_state != "Connected":
                send_json(
                    self,
                    504,
                    {
                        "ok": False,
                        "error": "happ_connect_timeout",
                        "state": final_state,
                        "details": final_error,
                    },
                )
                return

            send_json(
                self,
                200,
                {
                    "ok": True,
                    "service": HAPP_VPN_SERVICE,
                    "state": final_state,
                    "previousState": initial_state,
                },
            )
        finally:
            HAPP_RECONNECT_LOCK.release()

    def _handle_happ_location(self):
        if happ_desktop.available():
            send_json(self, 409, {"ok": False, "error": "happ_desktop_control_unavailable"})
            return
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return

        subscription_id = str(payload.get("subscriptionId") or "")
        location_id = str(payload.get("locationId") or "")
        try:
            catalog = happ_accessibility_catalog()
        except HappAXError as exc:
            send_json(self, 503, {"ok": False, "error": str(exc)})
            return
        subscriptions = catalog["subscriptions"]

        subscription = None
        if subscription_id:
            subscription = next((item for item in subscriptions if item["id"] == subscription_id), None)
            if not subscription:
                send_json(self, 404, {"ok": False, "error": "happ_subscription_not_found"})
                return
            candidates = subscription["locations"]
        else:
            candidates = [location for item in subscriptions for location in item["locations"]]

        location = next((item for item in candidates if item["id"] == location_id), None)
        if not location:
            send_json(self, 404, {"ok": False, "error": "happ_location_not_found"})
            return
        if subscription is None:
            # Preserve the legacy API accepting locationId without an explicit
            # subscriptionId, while always passing a real group ID to AXPress.
            subscription = next((item for item in subscriptions
                                 if any(entry["id"] == location_id for entry in item["locations"])), None)
        if not HAPP_RECONNECT_LOCK.acquire(blocking=False):
            send_json(self, 409, {"ok": False, "error": "happ_action_already_running"})
            return
        try:
            switched, switch_error = select_happ_accessibility_location(subscription, location)
            final_state, final_error = happ_vpn_status()
            if not switched:
                send_json(self, 504, {"ok": False, "error": "happ_location_switch_failed", "state": final_state, "details": switch_error or final_error})
                return
            send_json(self, 200, {
                "ok": True,
                "service": HAPP_VPN_SERVICE,
                "state": final_state,
                "subscriptionId": subscription["id"] if subscription else "",
                "subscription": subscription["label"] if subscription else "",
                "location": happ_current_location() or location["label"],
                "routingFallback": False,
            })
        except (OSError, subprocess.TimeoutExpired, HappAXError) as exc:
            send_json(self, 503, {"ok": False, "error": "happ_location_switch_failed", "details": str(exc)})
        finally:
            HAPP_RECONNECT_LOCK.release()

    def _handle_terminate(self):
        payload, error = self._read_json_body()
        if error:
            send_json(self, 400, {"ok": False, "error": error})
            return

        session_id = str(payload.get("sessionId", ""))
        if not SESSION_RE.fullmatch(session_id):
            send_json(self, 400, {"ok": False, "error": "invalid_session_id"})
            return

        tmux_target = f"fly-terminal-{session_id}"
        exists = subprocess.run(
            ["tmux", "has-session", "-t", tmux_target],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        ).returncode == 0

        if exists:
            result = subprocess.run(
                ["tmux", "kill-session", "-t", tmux_target],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                send_json(
                    self,
                    500,
                    {"ok": False, "error": "kill_failed", "details": result.stderr.strip()},
                )
                return

        send_json(self, 200, {"ok": True, "terminated": exists, "sessionId": session_id})

    def log_message(self, format, *args):
        return


def main():
    prune_stale_tmux_sessions()
    cleanup_thread = threading.Thread(target=session_cleanup_loop, name="tmux-session-cleanup", daemon=True)
    cleanup_thread.start()
    port = int(os.environ.get("FLY_TERMINAL_CONTROL_PORT", "7683"))
    server = ThreadingHTTPServer(("127.0.0.1", port), SessionControlHandler)
    server.serve_forever()


if __name__ == "__main__":
    main()
