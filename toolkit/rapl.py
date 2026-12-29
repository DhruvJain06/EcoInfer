"""Read Intel RAPL energy counters (Linux powercap) and sample power, temperature and frequency.

Counters (microjoules, they wrap around at max_energy_range_uj):
    /sys/class/powercap/intel-rapl:0/energy_uj      -> whole CPU package
    /sys/class/powercap/intel-rapl:0:0/energy_uj    -> CPU cores only (if present)
Reading them usually needs root:  sudo chmod a+r /sys/class/powercap/intel-rapl*/energy_uj  (resets on reboot)
"""
import glob
import os
import re
import threading
import time

SYSFS = os.environ.get("ECOINFER_SYSFS", "/sys")
P = lambda rel: os.path.join(SYSFS, rel.lstrip("/"))


class Domain:
    def __init__(self, rel_dir):
        self.dir = P(rel_dir)
        self.name = self._read("name", rel_dir)
        self.max_uj = int(self._read("max_energy_range_uj", "0") or 0) or 2**32

    def _read(self, f, default=None):
        try:
            with open(os.path.join(self.dir, f)) as fh:
                return fh.read().strip()
        except OSError:
            return default

    def read_uj(self):
        with open(os.path.join(self.dir, "energy_uj")) as fh:
            return int(fh.read().strip())

    def delta_uj(self, start, end):
        """Energy between two readings, correcting one counter wrap-around."""
        return end - start if end >= start else (self.max_uj - start) + end


def domains():
    """Return {'package': Domain, 'core': Domain or None}. Raises if RAPL is missing or unreadable."""
    pkg_dir = "/class/powercap/intel-rapl:0"
    if not os.path.isdir(P(pkg_dir)):
        raise RuntimeError("RAPL not found (/sys/class/powercap/intel-rapl:0). Use Linux on bare metal, not WSL or a VM.")
    pkg = Domain(pkg_dir)
    try:
        pkg.read_uj()
    except PermissionError:
        raise RuntimeError("RAPL exists but is not readable. Run: sudo chmod a+r /sys/class/powercap/intel-rapl*/energy_uj")
    core = None
    for sub in sorted(glob.glob(P("/class/powercap/intel-rapl:0:*"))):
        d = Domain(os.path.relpath(sub, SYSFS))
        if d.name == "core":
            core = d
    return {"package": pkg, "core": core}


def cpu_temp_c():
    """Package temperature in deg C from the x86_pkg_temp thermal zone (falls back to the first zone)."""
    zones = sorted(glob.glob(P("/class/thermal/thermal_zone*")))
    chosen = None
    for z in zones:
        try:
            if open(os.path.join(z, "type")).read().strip() == "x86_pkg_temp":
                chosen = z
                break
        except OSError:
            pass
    chosen = chosen or (zones[0] if zones else None)
    try:
        return int(open(os.path.join(chosen, "temp")).read()) / 1000.0
    except (OSError, TypeError, ValueError):
        return float("nan")


def avg_freq_mhz(cpus=None):
    vals = []
    for f in glob.glob(P("/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")):
        c = int(re.search(r"/cpu(\d+)/cpufreq/", f).group(1))
        if cpus is None or c in cpus:
            try:
                vals.append(int(open(f).read()) / 1000.0)
            except (OSError, ValueError):
                pass
    return sum(vals) / len(vals) if vals else float("nan")


class Sampler(threading.Thread):
    """Background thread: every `period` seconds record (time, package uJ, core uJ, temp C, freq MHz)."""

    def __init__(self, doms, period=0.05, cpus=None):
        super().__init__(daemon=True)
        self.doms, self.period, self.cpus = doms, period, cpus
        self.samples = []
        self._halt = threading.Event()

    def _one(self):
        core = self.doms["core"].read_uj() if self.doms["core"] else None
        f = avg_freq_mhz(self.cpus)
        return (time.perf_counter(), self.doms["package"].read_uj(), core, cpu_temp_c(), f, float("nan"), float("nan"))

    def run(self):
        while not self._halt.is_set():
            self.samples.append(self._one())
            time.sleep(self.period)

    def stop(self):
        self._halt.set()
        self.join()
        self.samples.append(self._one())
        return self.samples


def energy_between(samples, doms, t_from, t_to, key=1):
    """Energy (J) in [t_from, t_to] from sampled counters, summing per-interval deltas (handles wrap-around).
    key=1 package, key=2 core. Partial intervals at the edges are prorated linearly."""
    dom = doms["package"] if key == 1 else doms["core"]
    if dom is None:
        return float("nan")
    total = 0.0
    for (t0, *a), (t1, *b) in zip(samples, samples[1:]):
        lo, hi = max(t0, t_from), min(t1, t_to)
        if hi <= lo or t1 <= t0:
            continue
        e = dom.delta_uj(a[key - 1], b[key - 1]) / 1e6
        total += e * (hi - lo) / (t1 - t0)
    return total


def measure_idle_power(doms, seconds=5.0):
    """Average package power (W) while the machine sits idle."""
    s = Sampler(doms, period=0.1)
    s.start()
    time.sleep(seconds)
    samples = s.stop()
    t0, t1 = samples[0][0], samples[-1][0]
    return energy_between(samples, doms, t0, t1) / (t1 - t0)


if __name__ == "__main__":
    d = domains()
    print(f"Package domain : {d['package'].name}  (wraps at {d['package'].max_uj / 1e6:.0f} J)")
    print(f"Core domain    : {d['core'].name if d['core'] else 'not available'}")
    print(f"Temperature    : {cpu_temp_c():.1f} C")
    print("Measuring idle power for 5 s, keep the laptop untouched...")
    print(f"Idle package power: {measure_idle_power(d):.2f} W")
