"""Windows energy backend using LibreHardwareMonitor (LHM, free, uses the signed PawnIO driver).

Setup in LHM: Options -> Remote Web Server -> Run (default http://localhost:8085), and
Options -> Update Interval -> the shortest value offered. LHM must keep running during experiments.

LHM reports power (W), not raw energy counters, so we integrate power over time:
    energy = sum(power x time between readings)
The API matches rapl.py (domains, Sampler, energy_between, measure_idle_power, cpu_temp_c),
so run_experiment.py uses either backend unchanged.
"""
import json
import os
import re
import threading
import time
import urllib.request

from rapl import energy_between  # same windowed integration works on our cumulative samples

URL = os.environ.get("ECOINFER_LHM_URL", "http://localhost:8085/data.json")


def _fetch(timeout=3):
    with urllib.request.urlopen(URL, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _value(text):
    """'12,5 W' or '12.5 W' -> 12.5 ; returns (number, unit)."""
    m = re.match(r"\s*(-?[\d.,]+)\s*(\S+)?", text or "")
    if not m:
        return None, None
    return float(m.group(1).replace(",", ".")), (m.group(2) or "")


N_P_CORES = 0   # number of physical P-cores; set by the runners from topology (0 = unknown)


AMD_TEMP_NAMES = ("Core (Tctl/Tdie)", "Core (Tdie)", "Core (Tctl)", "Tctl/Tdie", "Tdie", "Tctl", "CPU (Tctl/Tdie)")


def _is_cpu_node(n):
    img = (n.get("ImageURL") or "").lower()
    text = n.get("Text") or ""
    return "cpu" in img or bool(re.match(r"^(AMD|Intel).*(Ryzen|Athlon|Core|EPYC|Xeon|Pentium|Celeron|Threadripper)", text))


def read_sensors(tree=None):
    """Return {'package_W', 'cores_W', 'temp_C', clocks} from the LHM tree (None where missing).

    Intel CPUs report 'CPU Package' / 'CPU Cores'. AMD Ryzen CPUs report 'Package' power, per-core
    'Core #n (SMU)' power and 'Core (Tctl/Tdie)' temperature; those names are only read inside the CPU node,
    so GPU or other 'Package' sensors are never mixed in."""
    tree = tree if tree is not None else _fetch()
    out = {"package_W": None, "cores_W": None, "temp_C": None, "freq_MHz": None,
           "freq_P_MHz": None, "freq_E_MHz": None, "vendor": None}
    clocks = []          # (name, MHz) in LHM order
    amd_core_w = []      # per-core powers on AMD
    amd = {"package_W": None, "temp_C": None, "cores_W": None}

    def walk(n, in_cpu=False):
        text, (val, unit) = n.get("Text", ""), _value(n.get("Value", ""))
        if not in_cpu and _is_cpu_node(n):
            in_cpu = True
            out["vendor"] = "AMD" if "AMD" in text else ("Intel" if "Intel" in text else out["vendor"])
        if val is not None:
            if unit == "MHz" and re.match(r"^(CPU |P-|E-)?Core #\d+$", text) and (in_cpu or text.startswith(("CPU", "P-", "E-"))):
                clocks.append((text, val))
            if text == "CPU Package" and unit == "W":
                out["package_W"] = val
            elif text in ("CPU Cores", "CPU Core") and unit == "W":
                out["cores_W"] = val
            elif text == "CPU Package" and unit.endswith("C"):
                out["temp_C"] = val
            elif in_cpu:                                   # AMD naming
                if text == "Package" and unit == "W":
                    amd["package_W"] = val
                elif text in ("Cores", "Core") and unit == "W":
                    amd["cores_W"] = val
                elif re.match(r"^Core #\d+ \(SMU\)$", text) and unit == "W":
                    amd_core_w.append(val)
                elif unit.endswith("C") and (text in AMD_TEMP_NAMES or (text == "Package" and amd["temp_C"] is None)):
                    if amd["temp_C"] is None or text in AMD_TEMP_NAMES[:3]:
                        amd["temp_C"] = val
        for c in n.get("Children", []):
            walk(c, in_cpu)

    walk(tree)
    if out["package_W"] is None and amd["package_W"] is not None:
        out["package_W"] = amd["package_W"]
    if out["cores_W"] is None:
        out["cores_W"] = amd["cores_W"] if amd["cores_W"] is not None else (sum(amd_core_w) if amd_core_w else None)
    if out["temp_C"] is None:
        out["temp_C"] = amd["temp_C"]
    if clocks:
        vals = [v for _, v in clocks]
        out["freq_MHz"] = sum(vals) / len(vals)
        p = [v for n, v in clocks if n.startswith("P-")]
        e = [v for n, v in clocks if n.startswith("E-")]
        if not p and not e and N_P_CORES and len(vals) > N_P_CORES:
            p, e = vals[:N_P_CORES], vals[N_P_CORES:]   # LHM lists P-cores first on Intel hybrid CPUs
        out["freq_P_MHz"] = sum(p) / len(p) if p else None
        out["freq_E_MHz"] = sum(e) / len(e) if e else None
    return out


class CumDomain:
    """Mimics rapl.Domain for cumulative microjoule values that never wrap."""
    def __init__(self, name):
        self.name, self.max_uj = name, float("inf")

    def delta_uj(self, start, end):
        return end - start


def domains():
    s, err = None, None
    for attempt in range(6):            # LHM can be slow to answer right after start or wake-up
        try:
            s = read_sensors(_fetch(timeout=10))
            break
        except OSError as e:
            err = e
            time.sleep(5)
    if s is None:
        try:                            # last resort: restart LHM (asks for administrator once)
            import lhm_ctl
            ok, msg = lhm_ctl.ensure(interactive=os.environ.get("ECOINFER_NO_LHM_RESTART") != "1")
            if ok:
                print("   power sensor: " + msg, flush=True)
                s = read_sensors(_fetch(timeout=10))
        except Exception as e:
            err = e
    if s is None:
        raise RuntimeError(f"Cannot reach LibreHardwareMonitor at {URL}. Double-click START_POWER_SENSOR.bat, click Yes, "
                           f"wait for 'Power sensor is ready', then RUN_AUTOPILOT.bat again. ({err})")
    if s["package_W"] is None:
        raise RuntimeError("LHM is running but shows no CPU package power ('CPU Package' on Intel, 'Package' on AMD). "
                           "Install/update the PawnIO driver when LHM asks, run LHM as administrator, and check the CPU "
                           "section shows Powers -> (CPU) Package.")
    return {"package": CumDomain("CPU Package (LHM)"), "core": CumDomain("CPU Cores (LHM)") if s["cores_W"] is not None else None}


def cpu_temp_c():
    try:
        t = read_sensors()["temp_C"]
        return t if t is not None else float("nan")
    except OSError:
        return float("nan")


class Sampler(threading.Thread):
    """Poll LHM every `period` s; keep cumulative energy (uJ) by holding each power reading until the next one."""

    def __init__(self, doms, period=0.25, cpus=None):
        super().__init__(daemon=True)
        self.doms, self.period = doms, period
        self.samples, self._halt = [], threading.Event()
        self._pkg_uj = self._core_uj = 0.0
        self._last = None   # (t, package_W, cores_W)

    def _one(self):
        t = time.perf_counter()
        try:
            s = read_sensors()
        except OSError:
            s = {"package_W": None, "cores_W": None, "temp_C": None}
        if self._last is not None:
            t0, p0, c0 = self._last
            self._pkg_uj += (p0 or 0.0) * (t - t0) * 1e6
            self._core_uj += (c0 or 0.0) * (t - t0) * 1e6
        pw = s["package_W"] if s["package_W"] is not None else (self._last[1] if self._last else 0.0)
        cw = s["cores_W"] if s["cores_W"] is not None else (self._last[2] if self._last else None)
        self._last = (t, pw, cw)
        temp = s["temp_C"] if s["temp_C"] is not None else float("nan")
        nan = float("nan")
        freq = s.get("freq_MHz") if s.get("freq_MHz") is not None else nan
        fp = s.get("freq_P_MHz") if s.get("freq_P_MHz") is not None else nan
        fe = s.get("freq_E_MHz") if s.get("freq_E_MHz") is not None else nan
        return (t, self._pkg_uj, self._core_uj if cw is not None else None, temp, freq, fp, fe)

    def run(self):
        while not self._halt.is_set():
            self.samples.append(self._one())
            time.sleep(self.period)

    def stop(self):
        self._halt.set()
        self.join()
        self.samples.append(self._one())
        return self.samples


def measure_idle_power(doms, seconds=10.0):
    s = Sampler(doms, period=0.25)
    s.start()
    time.sleep(seconds)
    samples = s.stop()
    t0, t1 = samples[0][0], samples[-1][0]
    return energy_between(samples, doms, t0, t1) / (t1 - t0)


if __name__ == "__main__":
    d = domains()
    s = read_sensors()
    print(f"CPU package power now : {s['package_W']} W")
    print(f"CPU cores power now   : {s['cores_W']} W")
    print(f"CPU package temp now  : {s['temp_C']} C")
    print("Measuring idle power for 10 s, keep the laptop untouched...")
    print(f"Idle package power: {measure_idle_power(d):.2f} W")
