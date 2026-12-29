"""Fixed CPU power setting for the duration of a measurement (Windows).

Why: in the Dec 2026 pilots this laptop switched by itself, for hours at a time, between two power regimes
(about 10 W and about 22 W package power for the same test at almost the same speed). Turbo boost and the
adaptive power mode cause this. While measuring, EcoInfer therefore sets the active Windows power plan to:
  processor performance boost mode = Disabled (no turbo),
  minimum and maximum processor state = 100 % (fixed nominal frequency, P- and E-cores),
and restores the original values afterwards (also after a crash: run RESTORE_POWER.bat).
Every value is written with powercfg, the Windows tool behind the power options; nothing else is changed.

Usage: python powerlock.py status | lock | restore
"""
import json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
BACKUP = os.path.join(ROOT, "results", "power_backup.json")
SETTINGS = {   # powercfg alias: value while measuring
    "PERFBOOSTMODE": 0,      # Disabled
    "PROCTHROTTLEMIN": 100,  # efficiency class 0 (P-cores)
    "PROCTHROTTLEMAX": 100,
    "PROCTHROTTLEMIN1": 100,  # efficiency class 1 (E-cores) on hybrid CPUs
    "PROCTHROTTLEMAX1": 100,
}
MOCK = os.environ.get("ECOINFER_MOCK") == "1"
_FAKE = {}   # test mode: in-memory power plan


def _pc(*args):
    r = subprocess.run(["powercfg", *args], capture_output=True, text=True)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


LOG = os.path.join(ROOT, "results", "logs", "powercfg_debug.txt")


def parse(out):
    """Current AC and DC values are the last two 8-digit hex numbers in powercfg's answer (any language)."""
    vals = re.findall(r"0x([0-9a-fA-F]{8})", out)
    return (int(vals[-2], 16), int(vals[-1], 16)) if len(vals) >= 2 else None


def read(alias):
    """(AC, DC) current values, or None if this setting does not exist on this laptop.
    /qh also lists HIDDEN settings; the boost mode is hidden on most laptops, so plain /q does not show it."""
    if MOCK:
        if os.environ.get("ECOINFER_FAKE_NO_BOOST") == "1" and alias == "PERFBOOSTMODE":
            return None
        return _FAKE.get(alias, (2 if alias == "PERFBOOSTMODE" else 5 if "MIN" in alias else 100,) * 2)
    for flag in ("/qh", "/q"):
        rc, out = _pc(flag, "SCHEME_CURRENT", "SUB_PROCESSOR", alias)
        _debug(f"powercfg {flag} SCHEME_CURRENT SUB_PROCESSOR {alias} -> rc={rc}\n{out}\n")
        v = parse(out) if rc == 0 else None
        if v is not None:
            return v
    return None


def _debug(text):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(text)
    except OSError:
        pass


def write(alias, ac, dc):
    if MOCK:
        _FAKE[alias] = (ac, dc)
        return True
    ok1 = _pc("/setacvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", alias, str(ac))[0] == 0
    ok2 = _pc("/setdcvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", alias, str(dc))[0] == 0
    return ok1 and ok2


def _activate():
    if not MOCK:
        _pc("/setactive", "SCHEME_CURRENT")


def on_ac_power():
    try:
        import psutil
        b = psutil.sensors_battery()
        return True if b is None else bool(b.power_plugged)
    except Exception:
        return True


def is_locked():
    for alias, want in SETTINGS.items():
        cur = read(alias)
        if cur is not None and cur[0] != want:
            return False
    return True


def lock():
    """Apply the fixed setting. Returns (ok, message)."""
    global SETTINGS
    if os.name != "nt" and not MOCK:
        return True, "not Windows: power lock skipped (set the governor/turbo on Linux yourself)"
    want = dict(SETTINGS)
    if read("PERFBOOSTMODE") is None:
        write("PERFBOOSTMODE", 0, 0)            # a hidden setting can often be written even if it is not listed
        _activate()
        if read("PERFBOOSTMODE") is None:
            # no boost setting on this laptop: a maximum processor state of 99 % also keeps turbo off
            want.pop("PERFBOOSTMODE")
            want.update(PROCTHROTTLEMIN=99, PROCTHROTTLEMAX=99, PROCTHROTTLEMIN1=99, PROCTHROTTLEMAX1=99)
    current = {a: read(a) for a in want}
    current = {a: v for a, v in current.items() if v is not None}
    if "PROCTHROTTLEMAX" not in current:
        return False, ("powercfg could not read the processor power settings. Details are in "
                       "results\\logs\\powercfg_debug.txt (send it with the next bundle)")
    SETTINGS = want
    if not os.path.exists(BACKUP):   # keep the ORIGINAL values if a previous run crashed while locked
        os.makedirs(os.path.dirname(BACKUP), exist_ok=True)
        json.dump(current, open(BACKUP, "w"), indent=1)
    if os.path.exists(BACKUP):
        current = {a: v for a, v in current.items() if a in json.load(open(BACKUP))} or current
    bad = [a for a in current if not write(a, want[a], want[a])]
    _activate()
    if bad or not is_locked():
        return False, "powercfg refused: " + ", ".join(bad or ["verification"]) + \
            " (run RUN_AUTOPILOT.bat once with right-click > Run as administrator)"
    how = "boost mode disabled" if "PERFBOOSTMODE" in want else "processor state capped at 99 %"
    return True, f"power locked: turbo off ({how}), fixed processor state (restored after the measurement)"


def restore():
    if not os.path.exists(BACKUP):
        return True, "nothing to restore"
    saved = json.load(open(BACKUP))
    bad = [a for a, (ac, dc) in saved.items() if not write(a, ac, dc)]
    _activate()
    if bad:
        return False, "could not restore " + ", ".join(bad)
    os.remove(BACKUP)
    return True, "original power settings restored"


def describe():
    parts = []
    for a in SETTINGS:
        v = read(a)
        parts.append(f"{a}={'n/a' if v is None else v[0]}")
    return ", ".join(parts) + f", on AC power: {on_ac_power()}"


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "lock":
        ok, msg = lock()
    elif cmd == "restore":
        ok, msg = restore()
    else:
        ok, msg = True, describe() + f"; locked now: {is_locked()}; backup waiting: {os.path.exists(BACKUP)}"
    print(msg)
    sys.exit(0 if ok else 1)
