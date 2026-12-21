"""Bounded, on-demand macOS CPU snapshots for the admin Gateway."""
import math
import os
import re
import subprocess
import threading
import time

TOP = ("/usr/bin/top", "-l", "2", "-s", "1", "-n", "24", "-o", "cpu", "-stats", "pid,command,cpu")
CACHE_SECONDS = 2.0
_lock = threading.Lock()
_cached = None
_cached_at = 0.0


def parse_top(output, logical_cpus, collector_pid):
    """The first top pass has zero process deltas; parse the second pass only."""
    samples = list(re.finditer(r"^CPU usage:.*?([0-9.]+)% idle\s*$", output, re.M))
    if len(samples) < 2 or logical_cpus < 1:
        raise ValueError("Incomplete CPU sample")
    sample = samples[-1]
    idle = float(sample.group(1))
    if not math.isfinite(idle) or not 0 <= idle <= 100:
        raise ValueError("Invalid CPU sample")
    rows = []
    for line in output[sample.end():].splitlines():
        match = re.fullmatch(r"\s*(\d+)\s+(.+?)\s+([0-9.]+)%?\s*", line)
        if not match:
            continue
        pid, name, cpu = int(match[1]), match[2], float(match[3])
        # macOS reports kernel_task with PID 0. It cannot be signalled and
        # should not make the browser reject an otherwise valid snapshot.
        if pid <= 1 or pid == collector_pid or not math.isfinite(cpu) or cpu < 0:
            continue
        rows.append({"pid": pid, "name": name, "cpu": min(100.0, cpu / logical_cpus)})
    if not rows:
        raise ValueError("No process metrics")
    rows.sort(key=lambda row: (-row["cpu"], row["pid"]))
    return round(100.0 - idle, 1), rows[:5]


def process_names(pids):
    """Request executable names only, never command lines, arguments or paths in JSON."""
    if not pids:
        return {}
    result = subprocess.run(["/bin/ps", "-p", ",".join(map(str, pids)), "-o", "pid=,comm="],
                            capture_output=True, text=True, errors="replace", timeout=2, check=False)
    names = {}
    for line in result.stdout.splitlines():
        match = re.fullmatch(r"\s*(\d+)\s+(.+?)\s*", line)
        if match:
            name = os.path.basename(match[2])
            names[int(match[1])] = "".join(ch for ch in name if ch.isprintable())[:100]
    return names


def collect_cpu():
    # Sample over one second to obtain actual current CPU deltas. Exclude this
    # collector, which would otherwise appear among the highest CPU processes.
    with subprocess.Popen(TOP, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, errors="replace", env={**os.environ, "LC_ALL": "C"}) as proc:
        try:
            stdout, _ = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
        if proc.returncode:
            raise RuntimeError("CPU sampling failed")
        cpu, rows = parse_top(stdout, os.cpu_count() or 1, proc.pid)
    logical = os.cpu_count() or 1
    try:
        names = process_names([row["pid"] for row in rows if row["pid"] > 0])
    except (OSError, subprocess.SubprocessError):
        names = {}
    for row in rows:
        row["name"] = names.get(row["pid"]) or "".join(ch for ch in row["name"] if ch.isprintable())[:100]
        row["cpu"] = round(row["cpu"], 1)
    return {"ok": True, "cpu": cpu, "logical_cpus": logical,
            "sampled_at": time.time(), "processes": rows}


def cpu_snapshot():
    """One sample shared across concurrent clients; no background collector."""
    global _cached, _cached_at
    with _lock:
        if _cached is not None and time.monotonic() - _cached_at < CACHE_SECONDS:
            return _cached
        _cached = collect_cpu()
        _cached_at = time.monotonic()
        return _cached


def terminate_sampled_process(pid):
    """Terminate a current top process, using Parallels ACPI shutdown for VMs."""
    global _cached, _cached_at
    if type(pid) is not int or pid <= 1 or pid == os.getpid():
        raise ValueError("Недопустимый PID")
    with _lock:
        names = process_names([pid])
        name = names.get(pid)
        if not name:
            raise ValueError("Процесс уже завершился")
        if name == "prl_vm_app":
            result = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "command="],
                                    capture_output=True, text=True, errors="replace", timeout=2, check=False)
            match = re.search(r"--uuid\s+\{([0-9a-fA-F-]{36})\}", result.stdout)
            if result.returncode or not match:
                raise ValueError("Не удалось определить виртуальную машину Parallels")
            subprocess.run(["/usr/local/bin/prlctl", "stop", "{" + match[1] + "}", "--acpi"],
                           capture_output=True, text=True, errors="replace", timeout=90, check=True)
            _cached = None
            _cached_at = 0.0
            return
        os.kill(pid, 15)
        _cached = None
        _cached_at = 0.0
