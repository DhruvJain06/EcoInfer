"""Run this first on the laptop: checks Linux, hybrid cores, RAPL access, llama-bench and model files.
Usage: python3 check_system.py configs/pilot.json"""
import json, os, platform, shutil, sys
import rapl, topology

ok = True
def show(label, good, detail):
    global ok
    ok &= good
    print(f"[{'OK ' if good else 'FIX'}] {label}: {detail}")

show("Operating system", platform.system() == "Linux" and "microsoft" not in platform.release().lower(),
     f"{platform.system()} {platform.release()} (needs native Linux, not WSL)")
t = topology.detect()
show("Hybrid cores", bool(t["P"]) and bool(t["E"]),
     f"P={topology.to_cpu_list(t['P'])} E={topology.to_cpu_list(t['E']) or '-'} ({t['method']})")
try:
    d = rapl.domains(); show("RAPL energy counters", True, f"package={d['package'].name}, core={'yes' if d['core'] else 'no'}")
except RuntimeError as e:
    show("RAPL energy counters", False, str(e))
show("taskset (core pinning)", shutil.which("taskset") is not None, shutil.which("taskset") or "install util-linux")
gov = open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor").read().strip() if os.path.exists("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor") else "unknown"
print(f"[i  ] CPU governor: {gov} (keep it the same for every run and report it)")
if len(sys.argv) > 1:
    cfg = json.load(open(sys.argv[1]))
    show("llama-bench", os.path.exists(cfg["llama_bench"]), cfg["llama_bench"])
    for m in cfg["models"]:
        show(f"Model {m['name']}", os.path.exists(m["path"]), m["path"])
print("\nAll checks passed - ready for the pilot." if ok else "\nFix the items marked FIX, then run this again.")
