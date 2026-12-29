"""Start, repair and check LibreHardwareMonitor (LHM), the power sensor EcoInfer reads on Windows.

    python lhm_ctl.py start    restart LHM cleanly as administrator and wait until it answers
    python lhm_ctl.py check    only report whether it answers and what it measures

What 'start' does:
 1. If an LHM is running but not answering (typical after sleep, or a frozen window), it is closed.
 2. LHM's settings file is set so that its web server (http://localhost:8085) starts by itself, with the
    shortest update interval, minimised to the tray. Your other LHM settings are kept.
 3. LHM is started as administrator (Windows asks once: click Yes).
 4. It waits up to 2 minutes until http://localhost:8085/data.json answers with CPU package power.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(ROOT, "LHM", "LibreHardwareMonitor.exe")
CONFIG = os.path.join(ROOT, "LHM", "LibreHardwareMonitor.config")
URL = os.environ.get("ECOINFER_LHM_URL", "http://localhost:8085/data.json")
WANT = {   # LHM user options (key names from LHM's MainForm); only these are touched
    "runWebServerMenuItem": "true",
    "listenerPort": "8085",
    "updateIntervalMenuItem": "0",   # first entry of Options > Update Interval = the shortest
    "startMinMenuItem": "true",
    "minTrayMenuItem": "true",
    "minCloseMenuItem": "true",      # closing the window keeps LHM running in the tray
}


def answer(timeout=5):
    """(ok, message): ok when data.json answers and contains CPU package power."""
    try:
        import power_lhm
        with urllib.request.urlopen(URL, timeout=timeout) as r:
            tree = json.loads(r.read().decode("utf-8", "replace"))
        s = power_lhm.read_sensors(tree)
    except Exception as e:
        return False, f"no answer from {URL} ({type(e).__name__}: {e})"
    if s["package_W"] is None:
        return False, ("LHM answers but shows no CPU package power ('CPU Package' on Intel, 'Package' on AMD): accept the PawnIO driver prompt "
                       "(or reinstall PawnIO from SETUP_FIRST.bat) and restart LHM")
    return True, f"OK: CPU package {s['package_W']:.1f} W, temperature {s['temp_C']} C"


def lhm_pids():
    try:
        import psutil
        return [p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower().startswith("librehardwaremonitor")]
    except Exception:
        return []


def _admin(exe, args):
    """Run a program as administrator (Windows shows one Yes/No prompt) and wait for it."""
    arg = ",".join("'" + a.replace("'", "''") + "'" for a in args) if args else "' '"
    cmd = f"Start-Process -FilePath '{exe}' -ArgumentList {arg} -Verb RunAs -WindowStyle Hidden -Wait"
    return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True).returncode == 0


def stop_stuck():
    pids = lhm_pids()
    if not pids:
        return
    print("   closing the LibreHardwareMonitor that does not answer...", flush=True)
    subprocess.run(["taskkill", "/F", "/IM", "LibreHardwareMonitor.exe"], capture_output=True)
    time.sleep(2)
    if lhm_pids():   # it runs as administrator, so closing it may need administrator too
        _admin("taskkill", ["/F", "/IM", "LibreHardwareMonitor.exe"])
        time.sleep(2)


def write_config():
    """Set the web-server options in LHM's settings file, keeping everything else."""
    try:
        if os.path.exists(CONFIG):
            tree = ET.parse(CONFIG)
            root = tree.getroot()
        else:
            root = ET.Element("configuration")
            tree = ET.ElementTree(root)
        app = root.find("appSettings")
        if app is None:
            app = ET.SubElement(root, "appSettings")
        have = {e.get("key"): e for e in app.findall("add")}
        for k, v in WANT.items():
            if k in have:
                have[k].set("value", v)
            else:
                ET.SubElement(app, "add", key=k, value=v)
        tree.write(CONFIG, encoding="utf-8", xml_declaration=True)
        return True
    except Exception as e:
        print(f"   could not write LHM settings ({e}); set Options > Remote Web Server > Run by hand", flush=True)
        return False


def start_lhm():
    if not os.path.exists(EXE):
        return False, "LibreHardwareMonitor is not downloaded yet: run SETUP_FIRST.bat first"
    print("   starting LibreHardwareMonitor as administrator - click YES in the Windows prompt...", flush=True)
    cmd = f"Start-Process -FilePath '{EXE}' -WorkingDirectory '{os.path.dirname(EXE)}' -Verb RunAs"
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True)
    if r.returncode != 0:
        return False, "Windows did not start LibreHardwareMonitor (the administrator prompt was refused or closed)"
    return True, ""


def wait(seconds=120):
    t0, said = time.time(), False
    while time.time() - t0 < seconds:
        ok, msg = answer(timeout=5)
        if ok:
            return True, msg
        if not said and time.time() - t0 > 20:
            print("   still waiting for LHM to answer (the first start can take up to a minute)...", flush=True)
            said = True
        time.sleep(3)
    return answer(timeout=10)


def ensure(interactive=True):
    """Make sure LHM answers. Returns (ok, message)."""
    ok, msg = answer(timeout=8)
    if ok:
        return ok, msg
    if lhm_pids():                      # running: give a slow/starting LHM a moment before restarting it
        ok, msg = wait(25)
        if ok:
            return ok, msg
    if not interactive:
        return False, msg
    stop_stuck()
    write_config()
    ok, msg = start_lhm()
    if not ok:
        return ok, msg
    ok, msg = wait(120)
    if not ok:
        msg += (". Open LibreHardwareMonitor from the tray (arrow near the clock) and check Options > Remote Web "
                "Server > Run is ticked, then run START_POWER_SENSOR.bat again")
    return ok, msg


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "start"
    if cmd == "check":
        ok, msg = answer(timeout=10)
    else:
        ok, msg = ensure()
    print(("   " if ok else "   PROBLEM: ") + msg)
    sys.exit(0 if ok else 1)
