"""Run this first on Windows: checks cores, LibreHardwareMonitor, charger, psutil, llama-bench and models.
Usage:  python check_system_windows.py configs\\pilot_windows.json"""
import json, os, platform, sys

ok = True
def show(label, good, detail):
    global ok
    ok &= bool(good)
    print(f"[{'OK ' if good else 'FIX'}] {label}: {detail}")

show("Operating system", os.name == "nt", f"{platform.system()} {platform.release()}")
try:
    import topology
    t = topology.detect()
    show("Hybrid cores (information only)", True, f"P={topology.to_cpu_list(t['P'])} E={topology.to_cpu_list(t['E']) or '-'} ({t['method']})")
except Exception as e:
    show("Hybrid cores", False, f"detection failed: {e}")
try:
    import power_lhm
    d = power_lhm.domains(); s = power_lhm.read_sensors()
    show("LibreHardwareMonitor", True, f"{s.get('vendor') or 'CPU'} package = {s['package_W']} W, cores = {s['cores_W']} W, temperature = {s['temp_C']} C")
except Exception as e:
    show("LibreHardwareMonitor", False, str(e))
try:
    import psutil
    b = psutil.sensors_battery()
    show("Charger connected", b is None or b.power_plugged, "plugged in" if (b is None or b.power_plugged) else "plug in the charger (battery mode changes power behaviour)")
    show("psutil (core pinning)", True, psutil.__version__)
except ImportError:
    show("psutil (core pinning)", False, "run: python -m pip install psutil")
for mod in ("pandas", "matplotlib", "scipy"):
    try:
        __import__(mod); show(f"Python package {mod}", True, "installed")
    except ImportError:
        show(f"Python package {mod}", False, f"run: python -m pip install {mod}")
try:
    import quiet
    heavy = quiet.heavy_apps_running()
    show("No disturbing apps open", not heavy, ", ".join(heavy) if heavy else "none found")
    bg, top = quiet.background(5)
    show("System quiet (other programs < 0.5 CPU cores)", bg <= 0.5, f"{bg:.2f} cores busy; top: " +
         ", ".join(f"{n} {c:.2f}" for c, n, _ in top[:4]))
    import powerlock
    show("Laptop plugged in (charger)", powerlock.on_ac_power(), "")
    can = powerlock.read("PERFBOOSTMODE") is not None
    show("Power plan readable (turbo is switched off only while measuring)", can, powerlock.describe() if can else
         "powercfg failed; run RUN_AUTOPILOT.bat as administrator")
except Exception as e:
    show("Quiet-system check", False, str(e))
if len(sys.argv) > 1:
    cfg = json.load(open(sys.argv[1]))
    show("llama-bench.exe", os.path.exists(cfg["llama_bench"]), cfg["llama_bench"])
    for m in cfg["models"]:
        show(f"Model {m['name']}", os.path.exists(m["path"]), m["path"])
print("\nAll checks passed - ready for the pilot." if ok else "\nFix the items marked FIX, then run this again.")
