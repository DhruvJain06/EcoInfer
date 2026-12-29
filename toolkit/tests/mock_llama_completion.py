#!/usr/bin/env python3
"""Mock llama-completion: prints llama.cpp-style timing lines. Speed/power depend on -t/-tb/-C/-Cb.
Made-up numbers only for testing the pipeline - they are NOT results."""
import argparse, os, sys, time
ap = argparse.ArgumentParser(); ap.add_argument("-m"); ap.add_argument("-f"); ap.add_argument("-n", type=int)
ap.add_argument("-c"); ap.add_argument("--temp"); ap.add_argument("--seed"); ap.add_argument("-ngl")
ap.add_argument("-t", type=int); ap.add_argument("-tb", type=int); ap.add_argument("-C"); ap.add_argument("-Cb")
ap.add_argument("--ignore-eos", action="store_true"); ap.add_argument("--no-display-prompt", action="store_true")
ap.add_argument("-no-cnv", action="store_true")
a = ap.parse_args()
words = len(open(a.f).read().split()); n_prompt = int(words * 1.3)
B = "/tmp/ecoinfer_busy"; sc = float(os.environ.get("MOCK_SCALE", "0.02"))
open(B, "w").write("1.5"); time.sleep(0.4)                       # load + warmup
tb = a.tb or 12; t = a.t or 12
pre_speed = 60 * (1.3 if a.Cb == hex(4095) else 1.0) * (tb / 12) ** 0.5
dec_speed = 10 * (1.25 if a.C == hex(15) else 1.0) * (0.85 if t > 4 else 1.0)
open(B, "w").write("13"); pre = n_prompt / pre_speed * sc; time.sleep(pre)
open(B, "w").write("6" if a.C == hex(15) else "9"); dec = a.n / dec_speed * sc; time.sleep(dec)
open(B, "w").write("0.3"); time.sleep(0.3); open(B, "w").write("0")
print("Some generated text " * 3)
sys.stderr.write(f"system_info: n_threads = {t} (n_threads_batch = {tb}) / 12 | CPU : SSE3 = 1 |\n")
sys.stderr.write(f"llama_perf_context_print:        load time = {400.0:10.2f} ms\n")
sys.stderr.write(f"llama_perf_context_print: prompt eval time = {pre*1000:10.2f} ms / {n_prompt:5d} tokens (   1.00 ms per token,   10.00 tokens per second)\n")
sys.stderr.write(f"llama_perf_context_print:        eval time = {dec*1000:10.2f} ms / {a.n - 1:5d} runs   (   1.00 ms per token,   10.00 tokens per second)\n")
