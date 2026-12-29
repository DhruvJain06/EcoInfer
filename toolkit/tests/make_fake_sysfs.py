"""Build a fake /sys tree mimicking an i5-1235U (2 P-cores with HT = CPUs 0-3, 8 E-cores = CPUs 4-11)."""
import os, sys
root = sys.argv[1]
def w(rel, val):
    p = os.path.join(root, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(str(val))
w("devices/cpu_core/cpus", "0-3"); w("devices/cpu_atom/cpus", "4-11"); w("devices/system/cpu/online", "0-11")
for c in range(12):
    w(f"devices/system/cpu/cpu{c}/topology/thread_siblings_list", f"{c - c % 2}-{c - c % 2 + 1}" if c < 4 else c)
    w(f"devices/system/cpu/cpu{c}/cpufreq/cpuinfo_max_freq", 4400000 if c < 4 else 3300000)
    w(f"devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq", 1800000)
w("class/powercap/intel-rapl:0/name", "package-0"); w("class/powercap/intel-rapl:0/energy_uj", 0)
w("class/powercap/intel-rapl:0/max_energy_range_uj", 30_000_000)          # wraps every 30 J: tests wrap handling
w("class/powercap/intel-rapl:0:0/name", "core"); w("class/powercap/intel-rapl:0:0/energy_uj", 0)
w("class/powercap/intel-rapl:0:0/max_energy_range_uj", 30_000_000)
w("class/thermal/thermal_zone0/type", "x86_pkg_temp"); w("class/thermal/thermal_zone0/temp", 45000)
print("fake sysfs ready at", root)
