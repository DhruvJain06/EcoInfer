"""EcoInfer revision autopilot (v2.0): the extra measurements asked for by the conference reviewers.

  python revision.py laptop1     on the ORIGINAL laptop (i5-1235U): new model families + complete requests
  python revision.py laptop2     on a SECOND laptop: setup, core-placement sweep + complete requests
  python revision.py laptop3     on a THIRD, older laptop with 4 GB RAM: the same with 3 small models
  python revision.py laptop4     on a FOURTH laptop with an AMD Ryzen processor: the same with 3 small models
  python revision.py laptop5     on a FIFTH laptop with a hybrid Intel Core i5-12450HX (4 P-cores + 4 E-cores)
  python revision.py status      show progress of all flows

Each flow continues where it stopped. On Windows it also registers a scheduled task that starts the flow again
by itself at the next sign-in (after a crash, restart or power cut), and removes that task when the flow is done.
"""
import csv, json, os, socket, subprocess, sys, time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
import ecoinfer as eco          # state file, logging, LHM check, keep-awake, bundle

PY = sys.executable
BENCH = {  # stage -> (runner, config, output)
    "newfam": ("run_experiment.py", "configs/newfam_windows.json", "results/newfam/newfam.csv"),
    "requests": ("request_experiment.py", "configs/requests_windows.json", "results/requests/requests.csv"),
    "second_bench": ("run_experiment.py", "configs/second_bench_windows.json", "results/second_bench/second_bench.csv"),
    "second_requests": ("request_experiment.py", "configs/second_requests_windows.json", "results/second_requests/second_requests.csv"),
    "light_bench": ("run_experiment.py", "configs/light_bench_windows.json", "results/light_bench/light_bench.csv"),
    "light_requests": ("request_experiment.py", "configs/light_requests_windows.json", "results/light_requests/light_requests.csv"),
    "amd_bench": ("run_experiment.py", "configs/amd_bench_windows.json", "results/amd_bench/amd_bench.csv"),
    "amd_requests": ("request_experiment.py", "configs/amd_requests_windows.json", "results/amd_requests/amd_requests.csv"),
    "hx_bench": ("run_experiment.py", "configs/hx_bench_windows.json", "results/hx_bench/hx_bench.csv"),
    "hx_requests": ("request_experiment.py", "configs/hx_requests_windows.json", "results/hx_requests/hx_requests.csv"),
}
FLOWS = {
    "laptop1": [("rev_setup", "Download the two new model families (~3.5 GB)", "10-30 min (internet)"),
                ("newfam", "Placement sweep for SmolLM2-1.7B and Phi-3-mini (84 runs)", "~2.5-3 h"),
                ("requests", "Complete requests: 3 models x 3 requests x 4 CPU setups x 3 repeats (108 runs)", "~4.5-5.5 h")],
    "laptop2": [("second_setup", "Install packages, llama.cpp, power sensor and 4 models (~5 GB)", "20-60 min (internet)"),
                ("second_check", "Check this laptop (cores, power sensor, charger)", "1 min"),
                ("second_bench", "Placement sweep, 4 models (96 runs on a 2-core laptop)", "~3-3.5 h"),
                ("second_requests", "Complete requests, 2 models (72 runs)", "~3-4 h")],
    "laptop3": [("light_setup", "Install packages, llama.cpp, power sensor and 3 small models (~2.2 GB)", "15-45 min (internet)"),
                ("light_check", "Check this laptop (cores, power sensor, charger)", "1 min"),
                ("light_bench", "Placement sweep, 3 small models (72 runs)", "~3-4 h"),
                ("light_requests", "Complete requests, 2 small models (72 runs)", "~4-5 h")],
    "laptop4": [("amd_setup", "Install packages, llama.cpp, power sensor and 3 small models (~2.2 GB)", "15-45 min (internet)"),
                ("amd_check", "Check this AMD laptop (cores, power sensor, charger)", "1 min"),
                ("amd_bench", "Placement sweep, 3 small models (72 runs)", "~2-2.5 h"),
                ("amd_requests", "Complete requests, 2 small models (72 runs)", "~2-3 h")],
    "laptop5": [("hx_setup", "Install packages, llama.cpp, power sensor and 5 models (~6.5 GB)", "20-60 min (internet)"),
                ("hx_check", "Check this hybrid laptop (P-cores, E-cores, power sensor, charger)", "1 min"),
                ("hx_bench", "Placement sweep, 5 models x 7 placements (210 runs)", "~4.5-5 h"),
                ("hx_requests", "Complete requests, 2 models x 5 CPU setups (90 runs)", "~3 h")],
}


# ---------- Wi-Fi gate: downloads need the internet, measurements need it OFF ----------
def _wifi_connected():
    """True if Windows reports a connected Wi-Fi interface."""
    if os.name != "nt":
        return False
    try:
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True,
                             timeout=10, creationflags=0x08000000).stdout
    except Exception:
        return False
    for line in out.splitlines():
        k, _, v = line.partition(":")
        if k.strip().lower() == "state" and v.strip().lower() == "connected":
            return True
    return False


def _internet():
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53), ("www.msftconnecttest.com", 80)):
        try:
            socket.create_connection((host, port), timeout=3).close()
            return True
        except OSError:
            pass
    return False


def online():
    return _wifi_connected() or _internet()


def _skip_pressed():
    if os.name != "nt":
        return False
    import msvcrt
    while msvcrt.kbhit():
        if msvcrt.getwch().lower() == "s":
            return True
    return False


def _banner(lines):
    w = max(len(x) for x in lines) + 4
    print("\n" + "#" * w)
    for x in lines:
        print("# " + x.ljust(w - 4) + " #")
    print("#" * w + "\n", flush=True)


def wait_online():
    """Before a download step: wait until the internet works."""
    if os.environ.get("ECOINFER_SKIP_WIFI") == "1" or _internet():
        return
    wifi_restore()
    if _internet():
        return
    _banner(["TURN WI-FI ON TO CONTINUE",
             "The next step downloads files. It starts by itself once the internet works."])
    while not _internet():
        print(".", end="", flush=True)
        time.sleep(3)
    print("\nInternet is on - continuing.\n", flush=True)


def wait_offline():
    """Before a measurement: wait until Wi-Fi is off, then continue by itself."""
    if os.environ.get("ECOINFER_SKIP_WIFI") == "1" or not online():
        print("   Wi-Fi is off - good.", flush=True)
        return
    try:
        import winsound
        winsound.MessageBeep()
    except Exception:
        pass
    _banner(["DOWNLOADS ARE DONE.  TURN WI-FI OFF TO CONTINUE",
             "Click the Wi-Fi icon near the clock and switch Wi-Fi off",
             "(and unplug any network cable). The measurement starts by itself.",
             "If nobody does it within 3 minutes, the toolkit switches Wi-Fi off itself.",
             "No way to go offline? Press S to continue anyway (less accurate)."])
    off_count, t0, auto_done = 0, time.time(), False
    while True:
        if not auto_done and time.time() - t0 > 180:
            wifi_off_by_toolkit()
            auto_done = True
        if _skip_pressed():
            print("\nContinuing with the network on (you pressed S).\n", flush=True)
            return
        off_count = off_count + 1 if not online() else 0
        if off_count >= 2:          # two checks in a row, so a short drop does not count
            break
        print(".", end="", flush=True)
        time.sleep(3)
    print("\nWi-Fi is off. Starting in 10 seconds - leave the laptop alone from now on.", flush=True)
    time.sleep(10)



# ---------- crash / power-cut safety ----------
def repair_csv(path):
    """A power cut can leave half a line at the end of the results file: cut it off so new rows start cleanly."""
    if not os.path.exists(path):
        return
    data = open(path, "rb").read()
    if data and not data.endswith(b"\n"):
        cut = data.rfind(b"\n") + 1
        open(path, "wb").write(data[:cut])
        print(f"   Repaired the end of {os.path.basename(path)} (a run was cut off by a restart or power cut).")


TASK = "EcoInfer_Revision_Resume"


def _ps(cmd):
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd],
                          capture_output=True, text=True, creationflags=0x08000000)


def register_resume(flow_name):
    """Start this flow again automatically 45 s after the next sign-in, until it is finished."""
    if os.name != "nt":
        return
    bat = os.path.join(ROOT, f"RUN_REVISION_{flow_name.upper()}.bat")
    ps1 = os.path.join(eco.RES, "register_resume.ps1")
    os.makedirs(eco.RES, exist_ok=True)
    open(ps1, "w", encoding="utf-8").write(f"""$ErrorActionPreference = 'Stop'
$me = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument '/c ""{bat}" auto"' -WorkingDirectory '{ROOT}'
$t = New-ScheduledTaskTrigger -AtLogOn -User $me
$t.Delay = 'PT45S'
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Days 3)
$p = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Highest
Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Settings $s -Principal $p -Force | Out-Null
""")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1],
                       capture_output=True, text=True, creationflags=0x08000000)
    if r.returncode == 0:
        print("   Auto-resume is ON: if the laptop restarts or loses power, turn it on and sign in -\n"
              "   the measurement continues by itself after about a minute.")
    else:
        print("   Auto-resume could not be switched on (not running as administrator?). After a restart, just\n"
              "   double-click the RUN file again - it still continues where it stopped.")


def unregister_resume():
    if os.name == "nt":
        _ps(f"Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false -ErrorAction SilentlyContinue")


def _wifi_names():
    try:
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True,
                             timeout=10, creationflags=0x08000000).stdout
    except Exception:
        return []
    names = []
    for line in out.splitlines():
        k, _, v = line.partition(":")
        if k.strip().lower() == "name" and v.strip():
            names.append(v.strip())
    return names or ["Wi-Fi"]


def wifi_off_by_toolkit():
    """Used only when nobody switched Wi-Fi off in time (for example after an automatic restart at night)."""
    if os.name != "nt":
        return
    names = _wifi_names()
    for n in names:
        subprocess.run(["netsh", "interface", "set", "interface", f"name={n}", "admin=disabled"],
                       capture_output=True, creationflags=0x08000000)
    subprocess.run(["netsh", "wlan", "disconnect"], capture_output=True, creationflags=0x08000000)
    st = eco.load_state()
    st.setdefault("_wifi", {})["disabled"] = names
    json.dump(st, open(eco.STATE, "w"), indent=1)
    print(f"   Wi-Fi switched off by the toolkit ({', '.join(names)}); it is switched on again at the end.")


def wifi_restore():
    st = eco.load_state()
    names = st.get("_wifi", {}).get("disabled") or []
    for n in names:
        subprocess.run(["netsh", "interface", "set", "interface", f"name={n}", "admin=enabled"],
                       capture_output=True, creationflags=0x08000000)
    if names:
        st["_wifi"]["disabled"] = []
        json.dump(st, open(eco.STATE, "w"), indent=1)
        print("   Wi-Fi switched back on.")
        time.sleep(15)


def progress(stage):
    runner, cfg, out = BENCH[stage]
    import topology
    c = json.load(open(os.path.join(ROOT, cfg)))
    mod = __import__(runner[:-3])
    try:
        total = len(mod.build_plan(c, topology.detect()))
    except Exception:            # config made for the other laptop's CPU
        return 0, 0
    ok = 0
    if os.path.exists(os.path.join(ROOT, out)):
        ok = len({r.get("run_id") for r in csv.DictReader(open(os.path.join(ROOT, out), errors="replace")) if r.get("status") == "ok"})
    return ok, total


def done(stage):
    if stage in BENCH:
        ok, total = progress(stage)
        return total > 0 and ok >= total
    return eco.load_state().get(stage, {}).get("status") == "done"


def setup(stage, model_sets, tools):
    wait_online()
    rc = eco.run_logged([PY, "-m", "pip", "install", "-r", "requirements.txt"], stage)
    if rc == 0:
        rc = eco.run_logged([PY, "download_assets.py"] + (["--tools"] if tools else []) + ["--models", *model_sets], stage)
    eco.mark(stage, "done" if rc == 0 else "failed")
    if rc != 0:
        print("Setup failed: see results/logs. A model that cannot be downloaded can be saved by hand (README_WINDOWS.md).")
    return rc == 0


def _sensor():
    if os.name == "nt" and os.environ.get("ECOINFER_BACKEND", "lhm") == "lhm":
        import lhm_ctl
        print("   Power sensor: starting LibreHardwareMonitor (click YES if Windows asks, accept PawnIO)...")
        ok, msg = lhm_ctl.ensure()
        print(("   " if ok else "   PROBLEM: ") + msg)
        return ok
    return True


def check(stage="second_check", cfg="configs/second_bench_windows.json"):
    if not _sensor():
        eco.mark(stage, "failed", "power sensor not ready")
        return False
    os.makedirs(eco.RES, exist_ok=True)
    json.dump(eco.sysinfo(), open(os.path.join(eco.RES, "sysinfo.json"), "w"), indent=1)
    rc = eco.run_logged([PY, "check_system_windows.py" if os.name == "nt" else "check_system.py",
                         cfg], stage)
    eco.mark(stage, "done" if rc == 0 else "failed")
    return rc == 0


def measure(stage):
    if eco.measuring():
        print("A measurement is already running. Only one measurement may run at a time.")
        return False
    runner, cfg, out = BENCH[stage]
    if not _sensor():           # start the sensor while still online (first start may install PawnIO)
        return False
    repair_csv(os.path.join(ROOT, out))
    wait_offline()
    print(f"\n=== {stage}: do not use the laptop until this finishes. Plugged in, apps closed, Wi-Fi off. ===\n")
    eco.keep_awake(True)
    try:
        rc = eco.run_logged([PY, runner, "--config", cfg, "--out", out], stage)
    finally:
        eco.keep_awake(False)
    ok, total = progress(stage)
    eco.mark(stage, "done" if ok >= total else "incomplete", f"{ok}/{total} runs ok (rc={rc})")
    if ok < total:
        print(f"{stage}: {ok}/{total} runs done. Start the same file again to continue where it stopped.")
    return ok >= total


RUN = {"rev_setup": lambda: setup("rev_setup", ["newfam", "main"], tools=False),
       "second_setup": lambda: setup("second_setup", ["second"], tools=True),
       "second_check": check,
       "light_setup": lambda: setup("light_setup", ["light"], tools=True),
       "light_check": lambda: check("light_check", "configs/light_bench_windows.json"),
       "amd_setup": lambda: setup("amd_setup", ["light"], tools=True),
       "amd_check": lambda: check("amd_check", "configs/amd_bench_windows.json"),
       "hx_setup": lambda: setup("hx_setup", ["hx"], tools=True),
       "hx_check": lambda: check("hx_check", "configs/hx_bench_windows.json"),
       **{s: (lambda s=s: measure(s)) for s in BENCH}}


def status():
    for flow, stages in FLOWS.items():
        print(f"\n{flow}:")
        for n, desc, dur in stages:
            if n in BENCH:
                ok, total = progress(n)
                st = ("n/a here" if not total else "done" if ok >= total else f"{ok}/{total}" if ok else "not started")
            else:
                st = eco.load_state().get(n, {}).get("status", "not started")
            print(f"  {n:16s} {st:12s} {desc} ({dur})")


FLOW_LOCK = os.path.join(ROOT, "results", ".revision_flow_lock")


def _flow_running():
    try:
        import psutil
        info = json.load(open(FLOW_LOCK))
        return abs(int(info["boot"]) - int(psutil.boot_time())) < 5 and psutil.pid_exists(int(info["pid"])) \
            and int(info["pid"]) != os.getpid()
    except Exception:
        return False


def flow(name, auto=False):
    if _flow_running():
        print("EcoInfer is already running in another window. This window can be closed.")
        return
    try:
        import psutil
        os.makedirs(os.path.dirname(FLOW_LOCK), exist_ok=True)
        json.dump({"pid": os.getpid(), "boot": int(psutil.boot_time())}, open(FLOW_LOCK, "w"))
    except Exception:
        pass
    print(f"EcoInfer revision autopilot ({name}). It stops only when it needs you.\n")
    if auto:
        print("Started automatically after a restart - continuing where it stopped.\n")
    register_resume(name)
    for n, desc, dur in FLOWS[name]:
        if done(n):
            print(f"[done] {n}")
            continue
        ok = False
        for attempt in range(1, 4):            # a crash or a hiccup is retried twice by itself
            print(f"\n######## {n}: {desc} ({dur}){'' if attempt == 1 else f' - retry {attempt - 1} of 2'} ########")
            try:
                ok = RUN[n]()
            except Exception as e:
                print(f"   ERROR: {e}")
                ok = False
            if ok or done(n):
                ok = True
                break
            if attempt < 3:
                print("   Trying again by itself in 60 seconds...")
                time.sleep(60)
        if not ok:
            print(f"\nStopped at '{n}' after 3 tries. Fix the issue above, then start the same file again\n"
                  "(it also starts by itself at the next sign-in).")
            return
        time.sleep(2)
    eco.st_bundle()
    src = eco.load_state().get("bundle", {}).get("note", "")
    if src and os.path.exists(src):
        dst = os.path.join(os.path.dirname(src), os.path.basename(src).replace("EcoInfer_results_", f"EcoInfer_{name}_results_"))
        os.replace(src, dst)
        print(f"   Bundle: {dst}")
        import zipfile
        names = set(zipfile.ZipFile(dst).namelist())
        for n, _d, _t in FLOWS[name]:
            if n in BENCH:
                rel = BENCH[n][2].replace("\\", "/")
                ok_in = rel in names
                print(f"   {'included' if ok_in else 'MISSING '}  {rel}")
                if not ok_in and os.path.exists(os.path.join(ROOT, rel)):
                    with zipfile.ZipFile(dst, "a", zipfile.ZIP_DEFLATED) as z:
                        z.write(os.path.join(ROOT, rel), rel)
                    print(f"   added     {rel}")
    unregister_resume()
    wifi_restore()
    _banner(["ALL REVISION MEASUREMENTS ARE DONE",
             "You can turn Wi-Fi back on and use the laptop again.",
             "Send the newest zip from the results_bundle folder."])


if __name__ == "__main__":
    a = sys.argv[1:] or ["status"]
    if a[0] in FLOWS:
        flow(a[0], auto="auto" in a[1:])
    else:
        status()
