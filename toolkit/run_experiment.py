"""EcoInfer experiment runner (Windows: LibreHardwareMonitor power; Linux: RAPL counters).

For every configuration (model x phase x core set x threads x repeat) it:
  1. pins llama-bench to a core set (psutil on Windows, taskset on Linux; 'default' = OS decides),
  2. runs prefill (-p N -n 0) and decode (-p 0 -n M) as separate tests,
  3. samples energy during the run and keeps only the timed test window (loading and clean-up excluded),
  4. subtracts idle power and writes one CSV row immediately (re-running resumes).
With "bench_reps": "auto", a short calibration picks repetitions so every test lasts >= min_test_time_s.
While running it holds results/.measurement_lock so other agents know not to run heavy work.

Usage:
  python run_experiment.py --config configs/pilot_windows.json --out results/pilot/pilot.csv
  python run_experiment.py --config configs/pilot_windows.json --dry-run
"""
import argparse, csv, itertools, json, math, os, random, shlex, subprocess, sys, time
from datetime import datetime

import powerlock
import quiet
import topology

ROOT = os.path.dirname(os.path.abspath(__file__))
MOCK = os.environ.get("ECOINFER_MOCK") == "1"   # test mode: no real pinning, fake llama-bench and fake energy source
BACKEND = os.environ.get("ECOINFER_BACKEND", "lhm" if os.name == "nt" else "rapl")
if BACKEND == "lhm":
    import power_lhm as energy
else:
    import rapl as energy

FIELDS = ["run_id", "timestamp", "model", "params_b", "quant", "phase", "tokens_per_test", "core_set", "cpus",
          "threads", "repeat", "bench_reps", "test_time_s", "tokens_total", "tokens_per_s", "energy_pkg_J",
          "energy_core_J", "idle_power_W", "energy_dyn_J", "J_per_token", "avg_power_W", "temp_start_C",
          "temp_max_C", "temp_end_C", "avg_freq_MHz", "process_energy_J", "process_time_s", "tail_s",
          "window_end", "short_window", "bg_cores_before", "quiet", "waited_s", "outside_util", "throttled",
          "on_ac", "power_locked", "reruns", "backend", "freq_P_MHz", "freq_E_MHz", "peak_mem_MB",
          "sys_mem_used_pct", "status"]
LOCK = os.path.join(ROOT, "results", ".measurement_lock")


def rel(path):
    """Config paths may be relative to the EcoInfer folder."""
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


def resolve_threads(t, topo):
    """Thread counts in configs may be numbers or 'all' (all logical CPUs) / 'P' (P-core logical CPUs),
    so the same config works on laptops with a different number of cores."""
    if t == "all":
        return len(topo["all"])
    if t == "P":
        return len(topo["P"])
    if t == "E":
        return len(topo["E"])
    if t == "P1T":
        return len(topo["P1T"])
    return int(t)


def build_plan(cfg, topo):
    runs = []
    phases = [("prefill", t) for t in cfg["prefill_tokens"]] + [("decode", t) for t in cfg["decode_tokens"]]
    for m, (phase, toks), cs in itertools.product(cfg["models"], phases, cfg["core_sets"]):
        cpus = topology.core_set_cpus(cs, topo)
        if cs == "PE" and not topo["E"]:
            continue                      # not hybrid: "all cores pinned" is the same as core set P
        if cpus is not None and not cpus:
            print(f"  skipping core set {cs}: no such cores on this CPU")
            continue
        if cs == "default":
            if topo["E"]:
                thread_opts = [resolve_threads(t, topo) for t in cfg.get("default_threads", ["all"])]
            else:                         # not hybrid: one thread per physical core, and all logical CPUs
                thread_opts = sorted({len(topo["P1T"]), len(topo["all"])})
        else:
            thread_opts = [resolve_threads(t, topo) for t in cfg.get("threads", {}).get(cs, [len(cpus)])]
            bad = [t for t in thread_opts if t > len(cpus)]
            if bad:
                raise ValueError(f"Core set {cs} has {len(cpus)} CPUs but threads {bad} were requested")
        for t, rep in itertools.product(thread_opts, range(1, cfg["repeats"] + 1)):
            rid = f"{m['name']}|{m.get('quant', '')}|{phase}{toks}|{cs}|t{t}|r{rep}"
            runs.append(dict(run_id=rid, model=m, phase=phase, toks=toks, core_set=cs, cpus=cpus, threads=t, repeat=rep))
    random.Random(cfg.get("seed", 2026)).shuffle(runs)
    return runs


def bench_cmd(cfg, run, reps):
    m = run["model"]
    p, n = (run["toks"], 0) if run["phase"] == "prefill" else (0, run["toks"])
    cmd = [rel(cfg["llama_bench"]), "-m", rel(m["path"]), "-p", str(p), "-n", str(n), "-t", str(run["threads"]),
           "-r", str(reps), "-ngl", "0", "-o", "json"]
    if run["cpus"] is not None and not MOCK and os.name != "nt":
        cmd = ["taskset", "-c", topology.to_cpu_list(run["cpus"])] + cmd
    return cmd


class MemWatch:
    """Samples the resident memory (working set) of a process every 0.25 s and keeps the peak,
    plus the peak share of system memory in use."""
    def __init__(self, pid):
        import threading
        self.pid, self.peak_mb, self.sys_pct = pid, 0.0, 0.0
        self._halt = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self):
        try:
            import psutil
            p = psutil.Process(self.pid)
        except Exception:
            return
        while not self._halt.is_set():
            try:
                mi = p.memory_info()
                peak = getattr(mi, "peak_wset", 0) or mi.rss      # peak_wset exists on Windows
                self.peak_mb = max(self.peak_mb, peak / 1e6, mi.rss / 1e6)
                self.sys_pct = max(self.sys_pct, psutil.virtual_memory().percent)
            except Exception:
                break
            time.sleep(0.25)

    def stop(self):
        self._halt.set()
        self._t.join(timeout=2)
        return round(self.peak_mb, 1), round(self.sys_pct, 1)


LAST_MEM = (None, None)


def launch(cmd, cpus):
    global LAST_MEM
    env = dict(os.environ)
    if MOCK and cpus is not None:
        env["MOCK_CPUS"] = topology.to_cpu_list(cpus)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    if os.name == "nt" and cpus is not None and not MOCK:
        import psutil   # applies to every thread of the process; set while the model is still loading
        psutil.Process(proc.pid).cpu_affinity(cpus)
    if os.name == "nt" and not MOCK:
        no_power_throttling(proc.pid)
    mw = MemWatch(proc.pid)
    out, err = proc.communicate()
    LAST_MEM = mw.stop()
    return proc.returncode, out, err


def no_power_throttling(pid):
    """Windows 11 may run background console programs in 'efficiency mode' (EcoQoS: lower clocks, E-cores).
    Opt the benchmark out so every run gets the same treatment."""
    try:
        import ctypes
        from ctypes import wintypes

        class PPTS(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        h = k32.OpenProcess(0x0200 | 0x1000, False, pid)   # PROCESS_SET_INFORMATION | QUERY_LIMITED_INFORMATION
        if h:
            st = PPTS(1, 0x1, 0x0)                          # EXECUTION_SPEED controlled, not throttled
            k32.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st))   # 4 = ProcessPowerThrottling
            k32.CloseHandle(h)
    except Exception:
        pass


def parse_bench(stdout):
    data = json.loads(stdout[stdout.find("["):])
    test = data[-1]
    ns = test.get("samples_ns") or []
    return test, (sum(ns) / 1e9 if ns else float(test.get("avg_ns", 0)) / 1e9)


def calibrate(cfg, topo, out_dir):
    """bench_reps='auto': time 1 repetition on all cores per (model, phase, tokens); choose reps so the
    fastest configuration still lasts >= min_test_time_s x 1.25. Cached in calibration.json."""
    path = os.path.join(out_dir, "calibration.json")
    cal = json.load(open(path)) if os.path.exists(path) else {}
    target = cfg.get("min_test_time_s", 10) * 1.6
    for m in cfg["models"]:
        for phase, toks in [("prefill", t) for t in cfg["prefill_tokens"]] + [("decode", t) for t in cfg["decode_tokens"]]:
            key = f"{m['name']}|{m.get('quant', '')}|{phase}{toks}"
            if key in cal:
                continue
            run = dict(model=m, phase=phase, toks=toks, cpus=topo["all"], threads=len(topo["all"]))
            rc, out, err = launch(bench_cmd(cfg, run, 1), topo["all"])
            if rc != 0:
                sys.exit(f"Calibration failed for {key}: {err.strip()[-300:]}")
            _, t1 = parse_bench(out)
            cal[key] = {"one_rep_s": round(t1, 3), "reps": int(min(30, max(2, math.ceil(target / max(t1, 1e-3)))))}
            print(f"  calibrated {key:40s} 1 rep = {t1:.2f} s -> {cal[key]['reps']} reps")
            json.dump(cal, open(path, "w"), indent=1)
    return cal


def reps_for(cfg, run, cal):
    if cfg.get("bench_reps", 3) != "auto":
        return int(cfg.get("bench_reps", 3))
    return cal[f"{run['model']['name']}|{run['model'].get('quant', '')}|{run['phase']}{run['toks']}"]["reps"]


def find_test_end(samples, doms, idle_w, t_exit):
    """The timed test ends when power last drops back towards idle; after that llama-bench only prints and frees
    memory. Threshold = idle + max(0.5 W, 25% of the run's high (95th-percentile) power above idle)."""
    pw = [(t1, doms["package"].delta_uj(e0, e1) / 1e6 / (t1 - t0))
          for (t0, e0, *_), (t1, e1, *_) in zip(samples, samples[1:]) if t1 > t0]
    if len(pw) < 5:
        return t_exit, "process-exit (too few samples)"
    high = sorted(p for _, p in pw)[int(0.95 * (len(pw) - 1))]
    thr = idle_w + max(0.5, 0.25 * (high - idle_w))
    busy = [t for t, p in pw if p > thr]
    return (min(busy[-1], t_exit), "power-trace") if busy else (t_exit, "process-exit (no busy period found)")


def median_power(samples, doms):
    pw = sorted(doms["package"].delta_uj(e0, e1) / 1e6 / (t1 - t0)
                for (t0, e0, *_), (t1, e1, *_) in zip(samples, samples[1:]) if t1 > t0)
    return pw[len(pw) // 2] if pw else float("nan")


def quiet_idle(cfg, doms, log_path):
    """Measure idle power while checking that other programs are not using the CPU. Waits (and logs the
    busy programs) until the system is quiet or `quiet_max_wait_s` has passed."""
    limit, waited, t_start = cfg.get("max_bg_cores", 0.5), 0.0, time.time()
    while True:
        sampler = energy.Sampler(doms, period=cfg.get("sample_period_s", 0.25))
        sampler.start()
        bg, top = quiet.background(cfg.get("idle_s", 10))
        idle_w = median_power(sampler.stop(), doms)
        if bg <= limit:
            return idle_w, bg, True, round(time.time() - t_start - cfg.get("idle_s", 10), 1)
        with open(log_path, "a") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')} background {bg:.2f} cores: " +
                    ", ".join(f"{n} ({c:.2f})" for c, n, _ in top) + "\n")
        print(f"   waiting: other programs use {bg:.2f} CPU cores (" + ", ".join(n for c, n, _ in top[:3] if c > 0.02) + ")",
              flush=True)
        if time.time() - t_start > cfg.get("quiet_max_wait_s", 180):
            return idle_w, bg, False, round(time.time() - t_start, 1)
        time.sleep(cfg.get("quiet_retry_s", 15))


def wait_for_ac(max_wait_s=1800):
    t0, told = time.time(), False
    while not powerlock.on_ac_power() and time.time() - t0 < max_wait_s:
        if not told:
            print("   waiting: the laptop is on battery. Plug in the charger.", flush=True)
            told = True
        time.sleep(10)


def longer_reps(cfg, run, cal, reps, test_time, out_dir):
    key = f"{run['model']['name']}|{run['model'].get('quant', '')}|{run['phase']}{run['toks']}"
    need = int(min(60, math.ceil(reps * cfg.get("min_test_time_s", 10) * 1.6 / max(test_time, 1e-3))))
    if key in cal and need > cal[key]["reps"]:
        cal[key]["reps"] = need
        json.dump(cal, open(os.path.join(out_dir, "calibration.json"), "w"), indent=1)
    return max(need, reps + 1)


def cooldown(cfg):
    t_end = time.time() + cfg.get("cooldown_max_s", 120)
    time.sleep(cfg.get("cooldown_s", 30))
    target = cfg.get("cooldown_temp_C")
    while target and energy.cpu_temp_c() > target and time.time() < t_end:
        time.sleep(2)


def run_one(cfg, run, reps, doms, idle_w):
    snap = quiet.percpu_busy_snapshot()
    sampler = energy.Sampler(doms, period=cfg.get("sample_period_s", 0.25), cpus=run["cpus"])
    sampler.start()
    temp_start = energy.cpu_temp_c()
    t_launch = time.perf_counter()
    rc, out, err = launch(bench_cmd(cfg, run, reps), run["cpus"])
    t_exit = time.perf_counter()
    outside = quiet.outside_utilisation(snap, run["cpus"])
    samples = sampler.stop()
    if rc != 0:
        return {"status": f"error rc={rc}: {err.strip()[-200:]}"}
    _, test_time = parse_bench(out)
    t_end, end_method = find_test_end(samples, doms, idle_w, t_exit)
    t_from = t_end - test_time
    e_pkg = energy.energy_between(samples, doms, t_from, t_end, key=1)
    e_core = energy.energy_between(samples, doms, t_from, t_end, key=2)
    e_dyn = e_pkg - idle_w * test_time
    tokens_total = run["toks"] * reps
    window = [s for s in samples if t_from <= s[0] <= t_end]
    temps = [s[3] for s in window if s[3] == s[3]]
    freqs = [s[4] for s in window if s[4] == s[4]]
    fps = [s[5] for s in window if len(s) > 5 and s[5] == s[5]]
    fes = [s[6] for s in window if len(s) > 6 and s[6] == s[6]]
    return {
        "test_time_s": round(test_time, 4), "tokens_total": tokens_total,
        "tokens_per_s": round(tokens_total / test_time, 3) if test_time else "",
        "energy_pkg_J": round(e_pkg, 4), "energy_core_J": round(e_core, 4) if e_core == e_core else "",
        "idle_power_W": round(idle_w, 3), "energy_dyn_J": round(e_dyn, 4),
        "J_per_token": round(e_dyn / tokens_total, 6) if tokens_total else "",
        "avg_power_W": round(e_pkg / test_time, 3) if test_time else "",
        "temp_start_C": temp_start, "temp_max_C": max(temps) if temps else "", "temp_end_C": energy.cpu_temp_c(),
        "avg_freq_MHz": round(sum(freqs) / len(freqs), 1) if freqs else "",
        "process_energy_J": round(energy.energy_between(samples, doms, t_launch, t_exit), 4),
        "process_time_s": round(t_exit - t_launch, 4), "tail_s": round(t_exit - t_end, 3), "window_end": end_method,
        "short_window": test_time < cfg.get("min_test_time_s", 10),
        "outside_util": round(outside, 3) if outside is not None else "",
        "throttled": bool(temps) and max(temps) >= cfg.get("throttle_temp_C", 95), "backend": BACKEND,
        "freq_P_MHz": round(sum(fps) / len(fps), 1) if fps else "", "freq_E_MHz": round(sum(fes) / len(fes), 1) if fes else "",
        "peak_mem_MB": LAST_MEM[0] if LAST_MEM[0] is not None else "", "sys_mem_used_pct": LAST_MEM[1] if LAST_MEM[1] is not None else "",
        "status": "ok",
    }


def _boot_time():
    try:
        import psutil
        return int(psutil.boot_time())
    except Exception:
        return 0


def take_lock():
    os.makedirs(os.path.dirname(LOCK), exist_ok=True)
    if os.path.exists(LOCK):
        try:
            info = json.load(open(LOCK))
            pid = int(info["pid"])
            import psutil
            same_boot = abs(int(info.get("boot", 0)) - _boot_time()) < 5
            if same_boot and psutil.pid_exists(pid) and pid != os.getpid():
                sys.exit(f"Another measurement is running (pid {pid}). Only one measurement may run at a time.")
        except Exception:
            pass
    json.dump({"pid": os.getpid(), "boot": _boot_time(), "since": datetime.now().isoformat(timespec="seconds")}, open(LOCK, "w"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default="results/run.csv")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = json.load(open(a.config))
    topo = topology.detect()
    if BACKEND == "lhm":
        energy.N_P_CORES = len(topo["P1T"]) if topo["E"] else 0
    print(f"Cores ({topo['method']}): P={topology.to_cpu_list(topo['P'])}  E={topology.to_cpu_list(topo['E']) or '-'}")
    plan = build_plan(cfg, topo)
    est = len(plan) * (cfg.get("cooldown_s", 30) + 40 + cfg.get("idle_s", 10) + 1.6 * cfg.get("min_test_time_s", 10)) / 3600
    print(f"Planned runs: {len(plan)}  (rough time: {est:.1f} h including cool-downs)")
    if a.dry_run:
        for r in plan[:8]:
            print("  ", r["run_id"], "->", " ".join(shlex.quote(c) for c in bench_cmd(cfg, r, "R")))
        return
    for path in [cfg["llama_bench"]] + [m["path"] for m in cfg["models"]]:
        if not os.path.exists(rel(path)):
            sys.exit(f"File not found: {rel(path)}")
    out = rel(a.out)
    out_dir = os.path.dirname(out) or "."
    os.makedirs(out_dir, exist_ok=True)
    doms = energy.domains()
    take_lock()
    locked = False
    try:
        if cfg.get("power_lock", True):
            ok, msg = powerlock.lock()
            print("   " + msg, flush=True)
            if not ok:
                sys.exit("Stopped: the fixed power setting is required for trustworthy energy numbers. " + msg)
            locked = powerlock.is_locked()
        cal = calibrate(cfg, topo, out_dir) if cfg.get("bench_reps") == "auto" else {}
        done = set()
        if os.path.exists(out):
            done = {r["run_id"] for r in csv.DictReader(open(out)) if r["status"] == "ok"}
            print(f"Resuming: {len(done)} runs already done")
        new_file = not os.path.exists(out)
        with open(out, "a", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            if new_file:
                w.writeheader()
            heavy = quiet.heavy_apps_running()
            if heavy:
                print("   WARNING: these programs are open and may disturb the measurements: " + ", ".join(heavy) +
                      "\n   Close them (and do not run this from an AI coding agent or IDE on this laptop).", flush=True)
            bg_log = os.path.join(out_dir, "background_activity.log")
            todo = [r for r in plan if r["run_id"] not in done]
            for i, run in enumerate(todo, 1):
                wait_for_ac()
                cooldown(cfg)
                idle_w, bg, is_quiet, waited = quiet_idle(cfg, doms, bg_log)
                reps = reps_for(cfg, run, cal)
                res = run_one(cfg, run, reps, doms, idle_w)
                reruns = 0
                if res.get("status") == "ok" and res.get("short_window"):
                    # too short for accurate energy: repeat at once with more repetitions and remember them
                    reps = longer_reps(cfg, run, cal, reps, res["test_time_s"], out_dir)
                    print(f"   test lasted {res['test_time_s']} s; repeating with {reps} repetitions", flush=True)
                    res = run_one(cfg, run, reps, doms, idle_w)
                    reruns = 1
                res.update(bg_cores_before=round(bg, 3), quiet=is_quiet, waited_s=waited, on_ac=powerlock.on_ac_power(),
                           power_locked=locked, reruns=reruns)
                m = run["model"]
                w.writerow({"run_id": run["run_id"], "timestamp": datetime.now().isoformat(timespec="seconds"),
                            "model": m["name"], "params_b": m.get("params_b", ""), "quant": m.get("quant", ""),
                            "phase": run["phase"], "tokens_per_test": run["toks"], "core_set": run["core_set"],
                            "cpus": topology.to_cpu_list(run["cpus"]) if run["cpus"] is not None else "os",
                            "threads": run["threads"], "repeat": run["repeat"], "bench_reps": reps, **res})
                fh.flush()
                if res.get("short_window"):
                    print(f"   WARNING: test lasted {res['test_time_s']} s (< {cfg.get('min_test_time_s', 10)} s); energy less accurate.")
                print(f"[{i}/{len(todo)}] {run['run_id']:50s} {res.get('status')}  J/token={res.get('J_per_token', '-')}"
                      f"  tok/s={res.get('tokens_per_s', '-')}  idle={idle_w:.1f} W  start={res.get('temp_start_C', '-')} C"
                      f"{'  THROTTLED' if res.get('throttled') else ''}{'' if is_quiet else '  NOT QUIET'}", flush=True)
    finally:
        if cfg.get("power_lock", True):
            ok, msg = powerlock.restore()
            print("   " + msg, flush=True)
        if os.path.exists(LOCK):
            os.remove(LOCK)


if __name__ == "__main__":
    main()
