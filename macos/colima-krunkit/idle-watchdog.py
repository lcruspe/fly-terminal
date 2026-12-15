#!/usr/bin/env python3
"""Conservative, idle-only recovery for the production Colima/Krunkit profile."""
import argparse
import fcntl
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import subprocess
import time

HOME = Path.home()
BASE = HOME / "Library/Application Support/FlyTerminal/colima-watchdog"
WRAPPER = HOME / "Library/Application Support/FlyTerminal/colima-krunkit/colima-wrapper.sh"
DOCKER = ["/opt/homebrew/bin/docker", "--context", "colima"]
DOMAIN = f"gui/{os.getuid()}"
LABEL = "com.fly-terminal.colima"
BROWSER_LABEL = "ai.kruspe.fly-terminal.browser"
BROWSER = "fly-terminal-browser"
QUASAR = "quasar-bridge-alice"
GIB = 1024**3
IDLE_SECONDS = 30 * 60
HIGH_SECONDS = 20 * 60
HEALTHY_SECONDS = 10 * 60
COOLDOWN = 60 * 60
MAX_GAP = 150
CPU_LIMIT = 80.0
BROWSER_LIMIT = 4 * GIB
GUEST_AVAILABLE_LIMIT = GIB

# Inspect the actual persistent streaming sockets, not the gateway login cookie.
# All published browser transport is TCP; check nginx, Selkies and download bridge.
BROWSER_PROBE = r'''set -eu
connections=$(ss -Htn state established '( sport = :3000 or sport = :3001 or sport = :8082 or sport = :8789 or sport = :6901 )')
if [ -n "$connections" ]; then printf '1\n'; else printf '0\n'; fi
test -d /config/Downloads
downloads=$(find /config/Downloads -name '*.crdownload' -print -quit)
if [ -n "$downloads" ]; then printf '1\n'; else printf '0\n'; fi
awk '$1=="anon" || $1=="shmem" {n+=$2; found++} END {if(found!=2) exit 1; printf "%.0f\n", n}' /sys/fs/cgroup/memory.stat
awk '$1=="MemAvailable:" {printf "%.0f\n", $2*1024; found++} END {if(found!=1) exit 1}' /proc/meminfo
'''

def run(args, timeout=15, check=True):
    p = subprocess.run([str(x) for x in args], capture_output=True, text=True,
                       timeout=timeout, stdin=subprocess.DEVNULL)
    if check and p.returncode:
        raise RuntimeError(f"{Path(str(args[0])).name} exited {p.returncode}")
    return p

def output(args, timeout=15):
    return run(args, timeout).stdout.strip()

def loaded(label):
    return run(["/bin/launchctl", "print", f"{DOMAIN}/{label}"], check=False).returncode == 0

def profile_status():
    profiles = [json.loads(line) for line in output([WRAPPER, "list", "--json"]).splitlines()]
    return next(x["status"] for x in profiles if x["name"] == "default")

def running_names():
    return set(output(DOCKER + ["ps", "--format", "{{.Names}}"]).splitlines())

def container_pid(name):
    pid = int(output(DOCKER + ["inspect", "-f", "{{.State.Pid}}", name]))
    if pid <= 0:
        raise RuntimeError("container not running")
    return pid

def krunkit_cpu():
    rows = {}
    for line in output(["/bin/ps", "-ax", "-o", "pid=,ppid=,%cpu=,command="]).splitlines():
        p = line.split(None, 3)
        if len(p) == 4:
            rows[int(p[0])] = (int(p[1]), float(p[2]), p[3])
    matches = [(pid, cpu) for pid, (parent, cpu, cmd) in rows.items()
               if cmd.startswith("krunkit ") and
               "lima-driver-krunkit" in rows.get(parent, (0, 0, ""))[2] and
               "/_lima/colima/" in cmd]
    if len(matches) != 1:
        raise RuntimeError("production krunkit identity not unique")
    return matches[0]

def host_tcp_idle(port):
    p = run(["/usr/sbin/lsof", "-nP", "-a", f"-iTCP:{port}", "-sTCP:ESTABLISHED", "-Fn"],
            check=False)
    if p.returncode not in (0, 1) or p.stderr.strip():
        raise RuntimeError("host socket inspection unavailable")
    return not p.stdout.strip()

def browser_probe():
    vals = output(DOCKER + ["exec", "-u", "root", BROWSER, "sh", "-ec", BROWSER_PROBE]).splitlines()
    if len(vals) != 4:
        raise RuntimeError("incomplete browser sample")
    sockets, downloads, used, available = (int(float(v)) for v in vals)
    return dict(browser_idle=(sockets == 0 and downloads == 0 and host_tcp_idle(7690)),
                browser_sockets=sockets, pending_download=bool(downloads),
                browser_bytes=used, guest_available=available)

def quasar_idle(names):
    if names != {BROWSER, QUASAR}:
        return False
    try:
        pid = container_pid(QUASAR)
        sockets = output([WRAPPER, "ssh", "--", "sudo", "nsenter", "-t", str(pid),
                          "-n", "ss", "-Htn", "state", "established", "( sport = :8443 )"])
        return not sockets and host_tcp_idle(8443)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return False

def probe():
    if not WRAPPER.is_file() or not loaded(LABEL) or not loaded(BROWSER_LABEL):
        raise RuntimeError("production services not enabled")
    names = running_names()
    if BROWSER not in names:
        raise RuntimeError("browser not running")
    pid, cpu = krunkit_cpu()
    started = output(DOCKER + ["inspect", "-f", "{{.State.StartedAt}}", BROWSER])
    data = browser_probe()
    data.update(krunkit_pid=pid, krunkit_cpu=cpu, browser_started=started, vm_idle=quasar_idle(names),
                running=sorted(names))
    return data

def is_high(s):
    return (s["krunkit_cpu"] >= CPU_LIMIT or
            (s["browser_bytes"] >= BROWSER_LIMIT and s["guest_available"] < GUEST_AVAILABLE_LIMIT))

def decision(state, sample, now):
    """Pure state machine. Unknown samples break streaks; a failed action is still latched."""
    state = dict(state)
    last = state.get("last")
    continuous = last is not None and 0 <= now - last <= MAX_GAP
    if not continuous:
        for key in ("idle_since", "vm_idle_since", "high_since", "cpu_since", "healthy_since"):
            state.pop(key, None)
        if last is not None and now < last:  # reboot
            state = {}
    state["last"] = now
    if sample:
        identity = [sample.get("krunkit_pid"), sample.get("browser_started")]
        if state.get("identity") != identity:
            for key in ("idle_since", "vm_idle_since", "high_since", "cpu_since", "healthy_since"):
                state.pop(key, None)
        state["identity"] = identity

    def streak(key, good):
        if good:
            state.setdefault(key, now)
            return now - state[key]
        state.pop(key, None)
        return 0

    idle = bool(sample and sample["browser_idle"])
    high = bool(sample and is_high(sample))
    idle_age = streak("idle_since", idle)
    vm_idle_age = streak("vm_idle_since", idle and sample["vm_idle"])
    high_age = streak("high_since", idle and high)
    cpu_age = streak("cpu_since", idle and sample["krunkit_cpu"] >= CPU_LIMIT)
    healthy_age = streak("healthy_since", bool(sample and not high))
    if healthy_age >= HEALTHY_SECONDS:
        state["phase"] = 0
    phase = state.get("phase", 0)
    if idle_age < IDLE_SECONDS or high_age < HIGH_SECONDS:
        return state, None
    if now - state.get("last_action", -COOLDOWN) < COOLDOWN:
        return state, None
    if phase == 0:
        return state, "browser"
    if phase == 1 and cpu_age >= HIGH_SECONDS and vm_idle_age >= IDLE_SECONDS:
        return state, "vm"
    return state, None

def record_action(state, action, now):
    state.update(phase=1 if action == "browser" else 2, last_action=now)
    for k in ("idle_since", "vm_idle_since", "high_since", "cpu_since", "healthy_since"):
        state.pop(k, None)
    return state

def save(state):
    tmp = BASE / "state.tmp"
    tmp.write_text(json.dumps(state), encoding="utf-8")
    tmp.replace(BASE / "state.json")

def load():
    try:
        return json.loads((BASE / "state.json").read_text())
    except (OSError, ValueError):
        return {}

def wait_for(predicate, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if predicate():
                return
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            pass
        time.sleep(2)
    raise RuntimeError("service readiness timeout")

def http_status(url, insecure=False):
    args = ["/usr/bin/curl", "-sS", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "3"]
    if insecure:
        args.append("-k")
    return output(args + [url], 5)

def browser_ready():
    return BROWSER in running_names() and http_status("http://127.0.0.1:7690/") == "200"

def disk_uuid():
    return output([WRAPPER, "ssh", "--", "findmnt", "-n", "-M", "/mnt/lima-colima", "-o", "UUID"])

def inventory():
    return (set(output(DOCKER + ["ps", "-aq", "--no-trunc"]).splitlines()),
            set(output(DOCKER + ["volume", "ls", "-q"]).splitlines()))

def restart_browser():
    # Keep the existing container and profile volume; do not recreate or prune it.
    if not browser_probe()["browser_idle"]:
        raise RuntimeError("browser restart safety gate refused")
    run(DOCKER + ["restart", "--time", "30", BROWSER], timeout=100)
    wait_for(browser_ready, 120)

def restart_vm():
    before, uuid = inventory(), disk_uuid()
    fresh = probe()
    if not uuid or not fresh["vm_idle"] or not fresh["browser_idle"] or fresh["krunkit_cpu"] < CPU_LIMIT:
        raise RuntimeError("VM restart safety gate refused")
    plist = HOME / "Library/LaunchAgents" / f"{LABEL}.plist"
    if not plist.is_file():
        raise RuntimeError("production launch agent missing")
    # Same scoped patched stop/start sequence as the documented production cutover.
    try:
        run(["/bin/launchctl", "bootout", f"{DOMAIN}/{LABEL}"], timeout=100)
        if profile_status() != "Stopped":
            run([WRAPPER, "stop"], timeout=150)
        wait_for(lambda: profile_status() == "Stopped" and not loaded(LABEL), 60)
    finally:
        # Never spawn a second instance. Restore autostart only if confirmed stopped.
        if not loaded(LABEL) and profile_status() == "Stopped":
            run(["/bin/launchctl", "bootstrap", DOMAIN, plist], timeout=30)
    wait_for(lambda: profile_status() == "Running" and running_names() == {BROWSER, QUASAR}, 240)
    if disk_uuid() != uuid or inventory() != before:
        raise RuntimeError("persistent disk or Docker inventory mismatch")
    run([WRAPPER, "ssh", "--", "sh", "-ec",
         "systemctl is-active docker containerd cloud-final; /usr/local/sbin/colima-check-runtime-disk docker; /usr/local/sbin/colima-check-runtime-disk containerd"])
    wait_for(lambda: browser_ready() and http_status("https://127.0.0.1:8443/", True) == "404", 120)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", action="store_true", help="read-only diagnostic, no state changes")
    args = parser.parse_args()
    if args.probe:
        print(json.dumps(probe(), indent=2))
        return
    os.umask(0o077)
    BASE.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(BASE / "watchdog.log", maxBytes=1_000_000, backupCount=3)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    with (BASE / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        state = load()
        try:
            sample = probe()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
            logging.warning("sample unavailable: %s", e)
            sample = None
        now = time.monotonic()
        state, action = decision(state, sample, now)
        save(state)
        logging.info("sample=%s phase=%s action=%s", sample, state.get("phase", 0), action)
        if not action:
            return
        try:
            # Fresh independent sample immediately before action; fail closed on uncertainty.
            time.sleep(2)
            fresh = probe()
            if (not fresh["browser_idle"] or not is_high(fresh) or
                    fresh["krunkit_pid"] != sample["krunkit_pid"] or
                    fresh["browser_started"] != sample["browser_started"] or
                    (action == "vm" and (not fresh["vm_idle"] or fresh["krunkit_cpu"] < CPU_LIMIT))):
                state, _ = decision(state, None, time.monotonic())
                save(state)
                logging.info("recovery cancelled: fresh sample no longer eligible")
                return
            save(record_action(state, action, time.monotonic()))
            logging.warning("recovery starting: %s", action)
            (restart_browser if action == "browser" else restart_vm)()
            logging.info("recovery successful: %s", action)
        except Exception:
            logging.exception("recovery failed; no immediate retry")

if __name__ == "__main__":
    main()
