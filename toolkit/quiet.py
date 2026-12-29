"""Quiet-system guard: measurements are only valid when nothing else uses the CPU.

Before every run we measure, for `idle_s` seconds, (a) the idle package power (median of samples) and
(b) how many CPU cores other programs keep busy (system-wide busy time minus this toolkit and the power
sensor). If other programs are busy, we wait and log which ones, instead of measuring their energy too.
During pinned runs we also record how busy the cores *outside* the pinned set were.
"""
import time

import psutil

OWN_NAMES = ("librehardwaremonitor",)
HEAVY_APPS = ("antigravity", "code", "cursor", "windsurf", "chrome", "msedge", "firefox", "brave", "teams", "ms-teams",
              "onedrive", "dropbox", "steam", "discord", "zoom", "slack", "ollama", "ollama app", "lm studio", "whatsapp", "spotify")


def _busy_seconds(times):
    # Windows: psutil's "system" already contains interrupt and DPC time, so they are not added again.
    keys = ("user", "system") if hasattr(times, "dpc") else ("user", "system", "nice", "irq", "softirq")
    return sum(getattr(times, k, 0.0) for k in keys)


IDLE_NAMES = ("system idle process", "idle")


def _own_pids():
    """This toolkit (self, children, the autopilot that started it) and the power sensor."""
    me = psutil.Process()
    pids = {me.pid} | {c.pid for c in me.children(recursive=True)}
    try:
        for p in me.parents():
            if "python" in (p.name() or "").lower() or (p.name() or "").lower().startswith(("cmd", "py")):
                pids.add(p.pid)
    except psutil.Error:
        pass
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower().startswith(OWN_NAMES):
            pids.add(p.pid)
    return pids


def _cpu_table():
    tab = {}
    for p in psutil.process_iter(["name"]):
        try:
            t = p.cpu_times()
            tab[p.pid] = (p.info["name"] or "?", t.user + t.system)
        except psutil.Error:
            pass
    return tab


def background(seconds):
    """CPU cores used by OTHER programs during the next `seconds`, summed process by process (the idle
    process, this toolkit and the power sensor excluded). Returns (cores, [(cores, name, pid), ...] top 6)."""
    own = _own_pids()
    a, t0 = _cpu_table(), time.perf_counter()
    time.sleep(seconds)
    b, t1 = _cpu_table(), time.perf_counter()
    own |= _own_pids()
    per = []
    for pid, (name, cpu1) in b.items():
        if pid in own or pid == 0 or name.lower().removesuffix(".exe") in IDLE_NAMES or pid not in a:
            continue
        d = (cpu1 - a[pid][1]) / (t1 - t0)
        if d > 0:
            per.append((d, name, pid))
    per.sort(reverse=True)
    return sum(d for d, _, _ in per), per[:6]


def background_cores(seconds):
    return background(seconds)[0]


def top_processes(n=6, window=1.0):
    procs = []
    for p in psutil.process_iter(["name", "pid"]):
        try:
            p.cpu_percent(None)
            procs.append(p)
        except psutil.Error:
            pass
    time.sleep(window)
    out = []
    for p in procs:
        try:
            if p.info["pid"] != 0 and (p.info["name"] or "").lower().removesuffix(".exe") not in IDLE_NAMES:
                out.append((p.cpu_percent(None) / 100.0, p.info["name"], p.info["pid"]))
        except psutil.Error:
            pass
    return sorted(out, reverse=True)[:n]


def heavy_apps_running():
    found = set()
    for p in psutil.process_iter(["name"]):
        nm = (p.info["name"] or "").lower()
        stem = nm[:-4] if nm.endswith(".exe") else nm
        if stem in HEAVY_APPS or stem.startswith("antigravity"):
            found.add(p.info["name"])
    return sorted(found)


def percpu_busy_snapshot():
    return [_busy_seconds(t) for t in psutil.cpu_times(percpu=True)], time.perf_counter()


def outside_utilisation(snap0, cpus):
    """Mean busy fraction of the cores NOT in `cpus` since snap0 (None if the run used all cores)."""
    if cpus is None:
        return None
    b1, t1 = percpu_busy_snapshot()
    b0, t0 = snap0
    other = [i for i in range(len(b1)) if i not in set(cpus)]
    if not other or t1 <= t0:
        return None
    return sum((b1[i] - b0[i]) / (t1 - t0) for i in other) / len(other)
