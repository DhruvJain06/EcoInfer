"""EcoInfer orchestrator: one command for every stage, from setup to a shareable results bundle.

  python ecoinfer.py status          show every stage and whether it is done
  python ecoinfer.py next            say what to do next (and how long it takes)
  python ecoinfer.py run <stage>     run one stage (output is also saved in results/logs/)
  python ecoinfer.py autopilot       run all remaining stages in order, stopping only when you are needed
  python ecoinfer.py bundle          zip all results into results_bundle/ to share

Measurement stages never run in parallel with anything heavy. After the measurements, autopilot runs
analysis, predictor and policy evaluation at the same time (parallel worker processes).
"""
import concurrent.futures as cf
import csv, glob, shutil, json, os, platform, subprocess, sys, time, zipfile
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(ROOT, "results")
STATE = os.path.join(RES, "state.json")
LOCK = os.path.join(RES, ".measurement_lock")
PY = sys.executable

MEASURE = {  # stage -> (config, output csv)
    "pilot": ("configs/pilot_windows.json", "results/pilot/pilot.csv"),
    "main_A": ("configs/main_A_windows.json", "results/main_A/main_A.csv"),
    "main_B": ("configs/main_B_windows.json", "results/main_B/main_B.csv"),
    "quant": ("configs/quant_windows.json", "results/quant/quant.csv"),
}
STAGES = [
    ("setup", "Install Python packages, download llama.cpp, LibreHardwareMonitor and ALL models (~15 GB)", "30-90 min (internet)"),
    ("check", "Check the laptop is ready (cores, power sensor, charger, files)", "1 min"),
    ("pilot", "Pilot measurement: 2 models, 84 runs", "~3-4 h - do not use the laptop"),
    ("pilot_gate", "Analyse the pilot and decide if the data is trustworthy", "1 min"),
    ("main_A", "Main study, small models: 280 runs", "~8-12 h - run overnight"),
    ("main_B", "Main study, larger models: 210 runs", "~8-12 h - run overnight"),
    ("quant", "Quantization study: 168 runs", "~6-8 h"),
    ("postprocess", "Analysis + energy predictor + EcoInfer policy evaluation (in parallel)", "5-15 min"),
    ("bundle", "Zip all results to share", "1 min"),
]
NAMES = [s[0] for s in STAGES]


# ---------------------------------------------------------------- state helpers
def load_state():
    return json.load(open(STATE)) if os.path.exists(STATE) else {}


def mark(stage, status, note=""):
    s = load_state()
    s[stage] = {"status": status, "time": datetime.now().isoformat(timespec="seconds"), "note": note}
    os.makedirs(RES, exist_ok=True)
    json.dump(s, open(STATE, "w"), indent=1)


def measuring():
    if not os.path.exists(LOCK):
        return False
    try:
        import psutil
        info = json.load(open(LOCK))
        if abs(int(info.get("boot", 0)) - int(psutil.boot_time())) >= 5:
            return False                  # lock left over from before a restart or power cut
        return psutil.pid_exists(int(info["pid"]))
    except Exception:
        return True


def run_logged(args, stage):
    """Run a command, show its output live and save it to results/logs/<stage>_<time>.log."""
    os.makedirs(os.path.join(RES, "logs"), exist_ok=True)
    log = os.path.join(RES, "logs", f"{stage}_{datetime.now():%Y%m%d_%H%M%S}.log")
    with open(log, "w", encoding="utf-8") as f:
        f.write("$ " + " ".join(args) + "\n")
        p = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace")
        for line in p.stdout:
            print(line, end="")
            f.write(line)
        rc = p.wait()
    return rc


def measurement_progress(stage):
    cfg_path, out = MEASURE[stage]
    sys.path.insert(0, ROOT)
    import run_experiment, topology
    plan = run_experiment.build_plan(json.load(open(os.path.join(ROOT, cfg_path))), topology.detect())
    ok = 0
    if os.path.exists(os.path.join(ROOT, out)):
        ok = sum(1 for r in csv.DictReader(open(os.path.join(ROOT, out))) if r["status"] == "ok")
    return ok, len(plan)


def stage_done(stage):
    s = load_state().get(stage, {})
    if stage in MEASURE:
        ok, total = measurement_progress(stage)
        return total > 0 and ok >= total
    if stage == "pilot_gate":
        return s.get("status") in ("PASS", "WARN")
    return s.get("status") == "done"


# ---------------------------------------------------------------- stages
def st_setup():
    rc = run_logged([PY, "-m", "pip", "install", "-r", "requirements.txt"], "setup")
    if rc == 0:
        rc = run_logged([PY, "download_assets.py", "--tools", "--models", "pilot", "main", "quant"], "setup")
    if rc != 0:
        mark("setup", "failed", "see results/logs; download any missing model manually (README_WINDOWS.md)")
        return False
    mark("setup", "done")
    return True


def sysinfo():
    info = {"time": datetime.now().isoformat(timespec="seconds"), "platform": platform.platform(),
            "python": sys.version.split()[0], "machine": platform.machine()}
    try:
        import psutil
        info.update(logical_cpus=psutil.cpu_count(), physical_cpus=psutil.cpu_count(logical=False),
                    ram_gb=round(psutil.virtual_memory().total / 1e9, 1))
        b = psutil.sensors_battery()
        info["on_charger"] = None if b is None else b.power_plugged
    except Exception as e:
        info["psutil_error"] = str(e)
    if os.name == "nt":
        for key, cmd in (("cpu_name", ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"]),
                         ("power_scheme", ["powercfg", "/getactivescheme"])):
            try:
                info[key] = subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
            except Exception as e:
                info[key] = f"unavailable ({e})"
    try:
        import topology
        t = topology.detect()
        info["cores"] = {k: topology.to_cpu_list(v) if isinstance(v, list) else v for k, v in t.items()}
    except Exception as e:
        info["cores"] = f"error: {e}"
    vf = os.path.join(ROOT, "versions.json")
    info["versions"] = json.load(open(vf)) if os.path.exists(vf) else "versions.json missing"
    return info


def st_check():
    os.makedirs(RES, exist_ok=True)
    info = sysinfo()
    json.dump(info, open(os.path.join(RES, "sysinfo.json"), "w"), indent=1)
    rc = run_logged([PY, "check_system_windows.py" if os.name == "nt" else "check_system.py", "configs/pilot_windows.json"], "check")
    if rc != 0 or "Fix the items" in open(sorted(glob.glob(os.path.join(RES, "logs", "check_*.log")))[-1], encoding="utf-8").read():
        mark("check", "failed", "fix the items marked FIX (usually: start LibreHardwareMonitor as admin + Remote Web Server)")
        return False
    mark("check", "done")
    return True


def keep_awake(on=True):
    """Ask Windows not to sleep while measuring (same mechanism video players use). No settings are changed."""
    if os.name == "nt":
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


def st_measure(stage):
    if measuring():
        print("A measurement is already running. Only one measurement may run at a time.")
        return False
    cfg, out = MEASURE[stage]
    if os.name == "nt" and os.environ.get("ECOINFER_BACKEND", "lhm") == "lhm":
        import lhm_ctl
        print("Power sensor: checking LibreHardwareMonitor...")
        ok, msg = lhm_ctl.ensure()
        print(("   " if ok else "   PROBLEM: ") + msg)
        if not ok:
            return False
    print(f"\n=== {stage}: do not use the laptop until this finishes. Plugged in, apps closed, Wi-Fi off. ===\n")
    keep_awake(True)
    try:
        rc = run_logged([PY, "run_experiment.py", "--config", cfg, "--out", out], stage)
    finally:
        keep_awake(False)
    ok, total = measurement_progress(stage)
    mark(stage, "done" if ok >= total else "incomplete", f"{ok}/{total} runs ok (rc={rc})")
    if ok < total:
        print(f"{stage}: {ok}/{total} runs done. Run the same stage again to continue where it stopped.")
    return ok >= total


def st_pilot_gate():
    import pandas as pd
    path = os.path.join(ROOT, MEASURE["pilot"][1])
    run_logged([PY, "analyze.py", path, "--out", "results/pilot/pilot"], "pilot_gate")
    import robust_energy
    df = robust_energy.read(path)
    ok = df[df["status"] == "ok"].copy()
    for c in ["J_per_token", "idle_power_W", "temp_max_C", "energy_dyn_J"]:
        ok[c] = pd.to_numeric(ok[c], errors="coerce")
    cv = ok.groupby(["model", "phase", "core_set", "threads"])["J_per_token"].agg(lambda x: x.std(ddof=1) / x.mean()).median()
    for c in ["outside_util", "bg_cores_before", "tokens_per_s"]:
        ok[c] = pd.to_numeric(ok.get(c), errors="coerce") if c in ok else float("nan")
    flag = lambda col: ok[col].astype(str).str.lower().eq("true") if col in ok else pd.Series(False, index=ok.index)
    try:
        lim = json.load(open(os.path.join(ROOT, MEASURE["pilot"][0]))).get("max_bg_cores", 2.5)
    except Exception:
        lim = 2.5
    if ok["bg_cores_before"].notna().any():   # judged with the CURRENT threshold, also for older pilots
        quiet_share = float((ok["bg_cores_before"] <= lim).mean())
    else:
        quiet_share = 1.0 - ok["quiet"].astype(str).str.lower().eq("false").mean() if "quiet" in ok else 0.0
    throttled = flag("throttled").mean() if "throttled" in ok else (ok["temp_max_C"] >= 95).mean()
    idle_spread = ok["idle_power_W"].max() - ok["idle_power_W"].min()
    cv_p = ok[ok.core_set == "P"].groupby(["model", "phase", "threads"])["J_per_token"].agg(lambda x: x.std(ddof=1) / x.mean()).median()
    pw = pd.to_numeric(ok["avg_power_W"], errors="coerce")
    ratio = ok.assign(pw=pw).groupby(["model", "phase", "core_set", "threads"])["pw"].agg(lambda x: x.max() / x.min()).max()
    locked = flag("power_locked").mean() if "power_locked" in ok else 0.0
    checks = {   # name: (value, passed, hard)
        "runs ok >= 95%": (len(ok) / max(len(df), 1), len(ok) / max(len(df), 1) >= 0.95, True),
        "fixed power setting (turbo off) in all runs": (round(float(locked), 3), locked >= 0.999, True),
        "same power regime in repeats (max/min power <= 1.4)": (round(float(ratio), 3), ratio <= 1.4, True),
        "repeatability, P-cores: median CV <= 10%": (round(float(cv_p), 4), cv_p <= 0.10, True),
        "repeatability, all: median CV <= 15%": (round(float(cv), 4), cv <= 0.15, True),
        "short tests <= 10%": (flag("short_window").mean(), flag("short_window").mean() <= 0.10, True),
        "no negative dynamic energy": (int((ok["energy_dyn_J"] < 0).sum()), (ok["energy_dyn_J"] >= 0).all(), True),
        "window found from power trace >= 90%": ((ok["window_end"] == "power-trace").mean(), (ok["window_end"] == "power-trace").mean() >= 0.9, True),
        "system quiet before >= 80% of runs": (round(quiet_share, 3), quiet_share >= 0.80, False),
        "idle power 0.3-8 W (quiet laptop)": (round(ok["idle_power_W"].median(), 2), 0.3 <= ok["idle_power_W"].median() <= 8, False),
        "idle power stable (max-min <= 3 W)": (round(float(idle_spread), 2), idle_spread <= 3, False),
        "throttled runs (>= 95 C) <= 20%": (round(float(throttled), 3), throttled <= 0.2, False),
    }
    hard_fail = [k for k, (_, good, hard) in checks.items() if not good and hard]
    soft_fail = [k for k, (_, good, hard) in checks.items() if not good and not hard]
    verdict = "FAIL" if hard_fail else ("WARN" if soft_fail else "PASS")
    rep = {k: {"value": (float(v) if isinstance(v, (int, float)) else str(v)), "passed": bool(g)} for k, (v, g, _) in checks.items()}
    json.dump({"verdict": verdict, "checks": rep}, open(os.path.join(RES, "pilot", "pilot_gate.json"), "w"), indent=1)
    print(f"\nPILOT GATE: {verdict}")
    for k, r in rep.items():
        print(f"  [{'ok' if r['passed'] else '!!'}] {k}: {r['value']}")
    advice = {"FAIL": "Do NOT start the main study. Make a results bundle (MAKE_RESULTS_BUNDLE.bat) and share it.",
              "WARN": "Data is usable but noisy. Check the laptop is plugged in, apps closed and cooling is free, then continue.",
              "PASS": "Data is trustworthy. Continue with main_A."}[verdict]
    print("\n" + advice)
    mark("pilot_gate", verdict, advice)
    return verdict != "FAIL"


def _job(args):
    stage, cmd = args
    rc = run_logged(cmd, stage)
    return stage, rc


def st_postprocess():
    if measuring():
        print("A measurement is running; post-processing would disturb it. Try again when it finishes.")
        return False
    csvs = [os.path.join(ROOT, MEASURE[s][1]) for s in ("main_A", "main_B", "quant") if os.path.exists(os.path.join(ROOT, MEASURE[s][1]))]
    main_csvs = [c for c in csvs if "quant" not in c]
    if not main_csvs:
        print("No main-study results yet.")
        return False
    jobs = [("analysis", [PY, "analyze.py", *csvs, "--out", "results/analysis/all"]),
            ("predictor", [PY, "predict_energy.py", *csvs, "--out", "results/predictor"]),
            ("policy", [PY, "policy_eval.py", *csvs, "--out", "results/policy"])]
    print(f"Running {len(jobs)} post-processing jobs in parallel: " + ", ".join(j[0] for j in jobs))
    with cf.ProcessPoolExecutor(max_workers=len(jobs)) as ex:
        results = list(ex.map(_job, jobs))
    bad = [s for s, rc in results if rc != 0]
    mark("postprocess", "done" if not bad else "failed", "failed: " + ", ".join(bad) if bad else "")
    return not bad


def st_bundle():
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_dir = os.path.join(ROOT, "results_bundle")
    os.makedirs(out_dir, exist_ok=True)
    json.dump(sysinfo(), open(os.path.join(RES, "sysinfo.json"), "w"), indent=1)
    zpath = os.path.join(out_dir, f"EcoInfer_results_{stamp}.zip")
    lines = [f"EcoInfer results bundle {stamp}", ""] + [f"{n:12s} {'done' if stage_done(n) else 'not done'}" for n in NAMES[:-1]]
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in glob.glob(os.path.join(RES, "**", "*"), recursive=True):
            if os.path.isfile(f) and not f.endswith(".measurement_lock"):
                z.write(f, os.path.relpath(f, ROOT))
        for f in glob.glob(os.path.join(ROOT, "configs", "*.json")) + [os.path.join(ROOT, "versions.json")]:
            if os.path.exists(f):
                z.write(f, os.path.relpath(f, ROOT))
        z.writestr("MANIFEST.txt", "\n".join(lines) + "\n")
    mark("bundle", "done", zpath)
    print(f"\nResults bundle ready:\n  {zpath}\n({os.path.getsize(zpath) / 1e6:.1f} MB) - share this file.")
    return True


RUNNERS = {"setup": st_setup, "check": st_check, "pilot_gate": st_pilot_gate, "postprocess": st_postprocess, "bundle": st_bundle,
           **{s: (lambda s=s: st_measure(s)) for s in MEASURE}}


# ---------------------------------------------------------------- commands
def next_stage():
    for n in NAMES[:-1]:
        if not stage_done(n):
            return n
    return "bundle"


def cmd_status():
    print(f"{'stage':12s} {'status':12s} detail")
    for n, desc, dur in STAGES:
        if n in MEASURE:
            ok, total = measurement_progress(n)
            st = "done" if total and ok >= total else (f"{ok}/{total}" if ok else "not started")
        else:
            st = load_state().get(n, {}).get("status", "not started")
        print(f"{n:12s} {st:12s} {desc}")
    if measuring():
        print("\n** A measurement is running right now - do not use the laptop. **")


def cmd_next():
    n = next_stage()
    desc, dur = {s[0]: (s[1], s[2]) for s in STAGES}[n]
    print(f"NEXT STAGE: {n}\n  what: {desc}\n  time: {dur}\n  run : python ecoinfer.py run {n}")
    if n == "check":
        print("  before: start LibreHardwareMonitor (LHM folder) as administrator, accept PawnIO,\n"
              "          Options -> Remote Web Server -> Run, Options -> Update Interval -> smallest value.")
    if n in MEASURE:
        print("  before: charger in, all apps closed, Wi-Fi off, sleep = Never, LibreHardwareMonitor running.")
    if load_state().get("pilot_gate", {}).get("status") == "FAIL":
        print("\n  The pilot gate FAILED. Run: python ecoinfer.py bundle  and share the bundle before continuing.")


def cmd_autopilot():
    print("EcoInfer autopilot: runs every remaining stage in order and stops when it needs you.\n")
    while True:
        n = next_stage()
        print(f"\n######## STAGE: {n} ########")
        ok = RUNNERS[n]()
        if n == "bundle":
            print("\nAll stages complete. Share the bundle in results_bundle/.")
            return
        if not ok:
            print(f"\nAutopilot stopped at '{n}'. Fix the issue above, then run 'python ecoinfer.py autopilot' again.")
            return
        if n == "main_A":
            print("\nmain_A finished. Autopilot continues with main_B (the laptop must stay plugged in and untouched).")
        time.sleep(2)


def main():
    os.chdir(ROOT)
    sys.path.insert(0, ROOT)
    a = sys.argv[1:] or ["next"]
    if a[0] == "status":
        cmd_status()
    elif a[0] == "next":
        cmd_next()
    elif a[0] == "run" and len(a) > 1 and a[1] in RUNNERS:
        sys.exit(0 if RUNNERS[a[1]]() else 1)
    elif a[0] == "reset" and len(a) > 1 and a[1] in MEASURE:
        src = os.path.join(RES, a[1])
        if os.path.isdir(src):
            dst = os.path.join(RES, "archive", f"{a[1]}_{datetime.now():%Y%m%d_%H%M%S}")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(src, dst)
            print(f"Old {a[1]} results kept in {os.path.relpath(dst, ROOT)}")
        st = load_state()
        for k in [a[1]] + (["pilot_gate"] if a[1] == "pilot" else []):
            st.pop(k, None)
        json.dump(st, open(STATE, "w"), indent=1)
        print(f"{a[1]} reset: it will be measured again.")
    elif a[0] == "autopilot":
        cmd_autopilot()
    elif a[0] == "bundle":
        st_bundle()
    else:
        print(__doc__)
        print("stages:", ", ".join(NAMES))


if __name__ == "__main__":
    main()
