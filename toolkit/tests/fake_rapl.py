"""Fake RAPL: advance the energy counters at idle power (2 W) plus whatever power the mock benchmark
writes into /tmp/ecoinfer_busy. Counters wrap at 30 J on purpose. Temperature follows the load."""
import os, sys, time
root = sys.argv[1]; pkg = f"{root}/class/powercap/intel-rapl:0/energy_uj"; core = f"{root}/class/powercap/intel-rapl:0:0/energy_uj"
temp = f"{root}/class/thermal/thermal_zone0/temp"; MAX = 30_000_000; e_pkg = e_core = 0.0; T = 45.0; dt = 0.01; last = time.perf_counter()
while True:
    now = time.perf_counter(); el = now - last; last = now
    try: busy = float(open("/tmp/ecoinfer_busy").read())
    except (OSError, ValueError): busy = 0.0
    e_pkg = (e_pkg + (2.0 + busy) * el * 1e6) % MAX; e_core = (e_core + (0.6 + 0.85 * busy) * el * 1e6) % MAX
    T += ((45 + 3.0 * busy) - T) * 0.01
    for p, v in ((pkg, int(e_pkg)), (core, int(e_core)), (temp, int(T * 1000))):
        tmp = p + ".tmp"; open(tmp, "w").write(str(v)); os.replace(tmp, p)
    time.sleep(dt)
