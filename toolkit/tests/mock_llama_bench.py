#!/usr/bin/env python3
"""Mock llama-bench: same CLI subset and JSON shape. Speed/power depend on the core set (MOCK_CPUS) and threads.
Made-up numbers only for testing the pipeline - they are NOT results."""
import argparse, json, os, sys, time
ap = argparse.ArgumentParser(); ap.add_argument("-m"); ap.add_argument("-p", type=int); ap.add_argument("-n", type=int)
ap.add_argument("-t", type=int); ap.add_argument("-r", type=int, default=3); ap.add_argument("-ngl"); ap.add_argument("-o")
a = ap.parse_args()
cpus = os.environ.get("MOCK_CPUS", "os"); small = "0.6" in a.m
p_threads = {"0-3": 4, "0,2": 2}.get(cpus, 0); e_only = cpus == "4-11"
time.sleep(0.4)                                           # "model loading" (excluded by the runner's window)
open("/tmp/ecoinfer_busy", "w").write("1.5")
time.sleep(0.2)                                           # loading draws a little power
prefill = a.p > 0; toks = a.p if prefill else a.n
speed = (900 if prefill else 60) * (1.6 if small else 1.0)        # tokens/s, P-cores baseline
power = 11.0                                                       # W above idle
if e_only: speed *= (0.75 if prefill else 0.95) * (a.t / 8) ** 0.5; power = 4.5 * (a.t / 8) ** 0.7
elif cpus == "0,2": speed *= 0.7; power = 7.0
elif cpus == "os": speed *= 1.05 if a.t > 4 else 0.95; power = 12.5 if a.t > 4 else 10.0
elif cpus == "0-11": speed *= 1.1; power = 14.0
if not prefill: power *= 0.8
samples = []
open("/tmp/ecoinfer_busy", "w").write(str(power))
for _ in range(a.r):
    dur = toks / speed * float(os.environ.get('MOCK_SCALE', '0.25'))   # scaled for a fast test suite
    time.sleep(dur); samples.append(int(dur * 1e9))
open("/tmp/ecoinfer_busy", "w").write("0.3")
time.sleep(0.4)                                           # cleanup after the test (low power)
open("/tmp/ecoinfer_busy", "w").write("0")
ts = [toks / (s / 1e9) for s in samples]
print(json.dumps([{"model_filename": a.m, "n_prompt": a.p, "n_gen": a.n, "n_threads": a.t, "samples_ns": samples,
                   "avg_ns": int(sum(samples) / len(samples)), "avg_ts": sum(ts) / len(ts), "samples_ts": ts}], indent=1))
