"""EcoInfer full-request experiment (revision study).

The main study timed prefill and decode separately with llama-bench. This script runs COMPLETE requests
(read a prompt, then generate an answer) with llama-completion and compares CPU configurations:

  oob      llama.cpp out of the box: no thread or core options (what a new user gets)
  os_all   OS scheduler, all logical CPUs for both phases (the paper's "OS default, 12 threads")
  pcores   both phases on the P-cores only (4 threads on an i5-1235U)
  phase1t  prompt on all logical CPUs, answer on one thread per P-core
  phase    EcoInfer phase-aware: prompt processing on all cores, generation on the P-cores.
           llama.cpp keeps two thread pools (-tb/-Cb for the prompt, -t/-C for generation), so the
           switch happens inside one request with no restart.

For every run it records whole-request package energy, the energy of the prompt and generation parts,
time, temperature, P-core and E-core clock speed, and peak memory (working set) of the process.

Usage:
  python request_experiment.py --config configs/requests_windows.json --out results/requests/requests.csv
  python request_experiment.py --config configs/requests_windows.json --dry-run
"""
import argparse, csv, json, os, random, re, shlex, subprocess, sys, time
from datetime import datetime

import powerlock
import quiet
import topology
import run_experiment as rx            # reuses the measurement helpers of the main study

energy = rx.energy
ROOT = rx.ROOT

FIELDS = ["run_id", "timestamp", "model", "params_b", "quant", "request", "prompt_tokens", "gen_tokens", "mode",
          "prefill_set", "prefill_threads", "decode_set", "decode_threads", "repeat", "n_prompt", "n_gen",
          "prefill_s", "decode_s", "request_s", "prefill_tps", "decode_tps", "energy_pkg_J", "energy_core_J",
          "energy_prefill_pkg_J", "energy_decode_pkg_J", "idle_power_W", "energy_dyn_J", "energy_prefill_dyn_J",
          "energy_decode_dyn_J", "J_per_request", "avg_power_W", "avg_power_prefill_W", "avg_power_decode_W",
          "temp_start_C", "temp_max_C", "freq_P_prefill_MHz", "freq_E_prefill_MHz", "freq_P_decode_MHz",
          "freq_E_decode_MHz", "peak_mem_MB", "sys_mem_used_pct", "process_energy_J", "process_time_s", "load_ms",
          "threads_log", "window_end", "bg_cores_before", "quiet", "on_ac", "power_locked", "backend", "status"]

# Neutral filler text for prompts (technical prose; the content does not matter for speed or energy).
CORPUS = ("Energy efficiency is an important property of modern computing systems. Laptops run on batteries, "
          "and every joule used by the processor shortens the time a user can work without a charger. "
          "Local language models read a prompt and then write an answer one token at a time. "
          "Reading the prompt uses large matrix multiplications that keep every core busy, while writing the "
          "answer reads all model weights from memory for each new token. The operating system decides on which "
          "cores the threads of a program run, and modern processors combine fast cores with small efficient "
          "cores. Measuring the energy of these choices requires a stable power setting, a quiet machine and "
          "repeated runs. ").split()


def rel(p):
    return rx.rel(p)


def cpu_mask(cpus):
    return hex(sum(1 << c for c in cpus))


def set_cpus(name, topo):
    return topology.core_set_cpus(name, topo)


def threads_for(spec, topo):
    return rx.resolve_threads(spec, topo) if spec != "P1T" else len(topo["P1T"])


def completion_binary(cfg):
    for cand in [cfg.get("llama_completion", "llama/llama-completion.exe"), "llama/llama-completion.exe",
                 "llama/llama-completion", "llama/llama-cli.exe", "llama/llama-cli"]:
        if os.path.exists(rel(cand)):
            return rel(cand)
    sys.exit("llama-completion (or llama-cli) not found in the llama folder. Run SETUP_FIRST.bat again.")


def tokenizer_binary():
    for cand in ["llama/llama-tokenize.exe", "llama/llama-tokenize"]:
        if os.path.exists(rel(cand)):
            return rel(cand)
    return None


def count_tokens(tok_bin, model_path, text_path):
    try:
        r = subprocess.run([tok_bin, "-m", model_path, "-f", text_path, "--ids", "--log-disable"],
                           capture_output=True, text=True, timeout=120)
        m = re.search(r"\[([\d,\s]*)\]", r.stdout)
        return len([x for x in m.group(1).split(",") if x.strip()]) if m else None
    except Exception:
        return None


def make_prompt(model, target, out_dir, tok_bin):
    """Write a prompt file of about `target` tokens for this model (calibrated with llama-tokenize if present)."""
    path = os.path.join(out_dir, "prompts", f"{model['name']}-{model.get('quant', '')}-{target}.txt")
    if os.path.exists(path):
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    words = max(8, int(target / 1.3))
    for _ in range(4):
        text = " ".join(CORPUS[i % len(CORPUS)] for i in range(words)) + "\n\nSummarise the text above."
        open(path, "w", encoding="utf-8").write(text)
        if not tok_bin:
            break
        n = count_tokens(tok_bin, rel(model["path"]), path)
        if not n or abs(n - target) <= max(4, 0.02 * target):
            break
        words = max(8, int(words * target / n))
    return path


def mode_spec(mode, cfg, topo):
    """Return (prefill_set, prefill_threads, decode_set, decode_threads) for a mode name."""
    modes = cfg.get("mode_defs", {})
    if mode in modes:
        d = modes[mode]
    else:
        d = {"oob": {"prefill": ["default", None], "decode": ["default", None]},
             "os_all": {"prefill": ["default", "all"], "decode": ["default", "all"]},
             "pcores": {"prefill": ["P", "P"], "decode": ["P", "P"]},
             "phase": {"prefill": ["PE", "all"], "decode": ["P", "P"]},
             "phase1t": {"prefill": ["PE", "all"], "decode": ["P1T", "P1T"]}}[mode]
        if not topo["E"] and mode in ("pcores", "phase", "phase1t"):
            # not hybrid: the analogue of "P-cores only" is one thread per physical core (no hyper-threading)
            d = {"pcores": {"prefill": ["P1T", "P1T"], "decode": ["P1T", "P1T"]},
                 "phase": {"prefill": ["PE", "all"], "decode": ["P1T", "P1T"]},
                 "phase1t": {"prefill": ["PE", "all"], "decode": ["P1T", "P1T"]}}[mode]
    ps, pt = d["prefill"]
    ds, dt = d["decode"]
    return ps, (threads_for(pt, topo) if pt is not None else None), ds, (threads_for(dt, topo) if dt is not None else None)


def build_cmd(cfg, binary, run, prompt_path, topo):
    m, ps, pt, ds, dt = run["model"], run["prefill_set"], run["prefill_threads"], run["decode_set"], run["decode_threads"]
    ctx = run["prompt_tokens"] + run["gen_tokens"] + 128
    cmd = [binary, "-m", rel(m["path"]), "-f", prompt_path, "-n", str(run["gen_tokens"]), "--ignore-eos",
           "-c", str(ctx), "--temp", "0", "--seed", "2027", "-ngl", "0", "--no-display-prompt"]
    if "llama-completion" in os.path.basename(binary) or "llama-cli" in os.path.basename(binary):
        cmd += ["-no-cnv"]
    if dt is not None:
        cmd += ["-t", str(dt)]
    if pt is not None:
        cmd += ["-tb", str(pt)]
    dcpus, pcpus = set_cpus(ds, topo), set_cpus(ps, topo)
    if dcpus is not None:
        cmd += ["-C", cpu_mask(dcpus)]
    if pcpus is not None:
        cmd += ["-Cb", cpu_mask(pcpus)]
    elif dcpus is not None:
        cmd += ["-Cb", cpu_mask(topo["all"])]   # otherwise the prompt pool would inherit the generation mask
    # Process affinity = union of both sets, so helper threads (tokeniser, sampling) stay on the same cores.
    proc_cpus = None
    if dcpus is not None or pcpus is not None:
        proc_cpus = sorted(set(dcpus or topo["all"]) | set(pcpus or topo["all"]))
    return cmd, proc_cpus


PERF = {
    "load_ms": r"load time\s*=\s*([\d.]+)\s*ms",
    "prompt": r"prompt eval time\s*=\s*([\d.]+)\s*ms\s*/\s*(\d+)\s*tokens",
    "eval": r"\beval time\s*=\s*([\d.]+)\s*ms\s*/\s*(\d+)\s*runs",
    "threads": r"n_threads\s*=\s*(\d+)\s*\(n_threads_batch\s*=\s*(\d+)\)",
}


def parse_perf(text):
    out = {}
    m = list(re.finditer(PERF["prompt"], text))
    if m:
        out["prompt_ms"], out["n_prompt"] = float(m[-1].group(1)), int(m[-1].group(2))
    m = [x for x in re.finditer(PERF["eval"], text) if "prompt" not in text[max(0, x.start() - 8):x.start()]]
    if m:
        out["eval_ms"], out["n_gen"] = float(m[-1].group(1)), int(m[-1].group(2))
    m = list(re.finditer(PERF["load_ms"], text))
    if m:
        out["load_ms"] = float(m[0].group(1))
    m = re.search(PERF["threads"], text)
    if m:
        out["threads_log"] = f"{m.group(1)}/{m.group(2)}"
    return out


def mean(xs):
    xs = [x for x in xs if x == x]
    return round(sum(xs) / len(xs), 1) if xs else ""


def run_one(cfg, binary, run, prompt_path, topo, doms, idle_w, trace_path=None):
    cmd, proc_cpus = build_cmd(cfg, binary, run, prompt_path, topo)
    sampler = energy.Sampler(doms, period=cfg.get("sample_period_s", 0.25))
    sampler.start()
    temp_start = energy.cpu_temp_c()
    t_launch = time.perf_counter()
    rc, out, err = rx.launch(cmd, proc_cpus)
    t_exit = time.perf_counter()
    samples = sampler.stop()
    if rc != 0:
        return {"status": f"error rc={rc}: {err.strip()[-200:]}"}
    perf = parse_perf(err + "\n" + out)
    if "prompt_ms" not in perf or "eval_ms" not in perf:
        return {"status": "error: no timing lines in llama output"}
    pre_s, dec_s = perf["prompt_ms"] / 1000, perf["eval_ms"] / 1000
    t_end, end_method = rx.find_test_end(samples, doms, idle_w, t_exit)
    t0, t_mid = t_end - pre_s - dec_s, t_end - dec_s
    e = lambda a, b, k=1: energy.energy_between(samples, doms, a, b, key=k)
    e_pkg, e_pre, e_dec, e_core = e(t0, t_end), e(t0, t_mid), e(t_mid, t_end), e(t0, t_end, 2)
    T = pre_s + dec_s
    win = lambda a, b: [s for s in samples if a <= s[0] <= b]
    wp, wd, wa = win(t0, t_mid), win(t_mid, t_end), win(t0, t_end)
    temps = [s[3] for s in wa if s[3] == s[3]]
    col = lambda w, i: [s[i] for s in w if len(s) > i]
    if trace_path:
        json.dump({"t0": t0, "t_mid": t_mid, "t_end": t_end, "idle_W": idle_w,
                   "samples": [[round(s[0] - t0, 3), s[1], s[3]] for s in samples]}, open(trace_path, "w"))
    mem_mb, sys_pct = rx.LAST_MEM
    return {
        "n_prompt": perf["n_prompt"], "n_gen": perf["n_gen"], "prefill_s": round(pre_s, 3), "decode_s": round(dec_s, 3),
        "request_s": round(T, 3), "prefill_tps": round(perf["n_prompt"] / pre_s, 3) if pre_s else "",
        "decode_tps": round(perf["n_gen"] / dec_s, 3) if dec_s else "",
        "energy_pkg_J": round(e_pkg, 3), "energy_core_J": round(e_core, 3) if e_core == e_core else "",
        "energy_prefill_pkg_J": round(e_pre, 3), "energy_decode_pkg_J": round(e_dec, 3), "idle_power_W": round(idle_w, 3),
        "energy_dyn_J": round(e_pkg - idle_w * T, 3), "energy_prefill_dyn_J": round(e_pre - idle_w * pre_s, 3),
        "energy_decode_dyn_J": round(e_dec - idle_w * dec_s, 3), "J_per_request": round(e_pkg - idle_w * T, 3),
        "avg_power_W": round(e_pkg / T, 3) if T else "", "avg_power_prefill_W": round(e_pre / pre_s, 3) if pre_s else "",
        "avg_power_decode_W": round(e_dec / dec_s, 3) if dec_s else "",
        "temp_start_C": temp_start, "temp_max_C": max(temps) if temps else "",
        "freq_P_prefill_MHz": mean(col(wp, 5)), "freq_E_prefill_MHz": mean(col(wp, 6)),
        "freq_P_decode_MHz": mean(col(wd, 5)), "freq_E_decode_MHz": mean(col(wd, 6)),
        "peak_mem_MB": mem_mb if mem_mb is not None else "", "sys_mem_used_pct": sys_pct if sys_pct is not None else "",
        "process_energy_J": round(e(t_launch, t_exit), 3), "process_time_s": round(t_exit - t_launch, 3),
        "load_ms": perf.get("load_ms", ""), "threads_log": perf.get("threads_log", ""), "window_end": end_method,
        "backend": rx.BACKEND, "status": "ok",
    }


def build_plan(cfg, topo):
    runs = []
    for m in cfg["models"]:
        for rq in cfg["requests"]:
            for mode in cfg["modes"]:
                ps, pt, ds, dt = mode_spec(mode, cfg, topo)
                if (ps not in ("default",) and not set_cpus(ps, topo)) or (ds not in ("default",) and not set_cpus(ds, topo)):
                    print(f"  skipping mode {mode}: core set not present on this CPU")
                    continue
                for rep in range(1, cfg["repeats"] + 1):
                    rid = f"{m['name']}|{m.get('quant', '')}|{rq['name']}|{mode}|r{rep}"
                    runs.append(dict(run_id=rid, model=m, request=rq["name"], prompt_tokens=rq["prompt_tokens"],
                                     gen_tokens=rq["gen_tokens"], mode=mode, prefill_set=ps, prefill_threads=pt,
                                     decode_set=ds, decode_threads=dt, repeat=rep))
    random.Random(cfg.get("seed", 2028)).shuffle(runs)
    return runs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default="results/requests/requests.csv")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = json.load(open(a.config))
    topo = topology.detect()
    if rx.BACKEND == "lhm":
        energy.N_P_CORES = len(topo["P1T"]) if topo["E"] else 0
    print(f"Cores ({topo['method']}): P={topology.to_cpu_list(topo['P'])}  E={topology.to_cpu_list(topo['E']) or '-'}")
    plan = build_plan(cfg, topo)
    est = sum((r["prompt_tokens"] / 25 + r["gen_tokens"] / 6) + 45 for r in plan) / 3600
    print(f"Planned runs: {len(plan)}  (rough time: {est:.1f} h including cool-downs)")
    binary = completion_binary(cfg) if not a.dry_run else cfg.get("llama_completion", "llama/llama-completion.exe")
    if a.dry_run:
        for r in plan[:8]:
            cmd, pc = build_cmd(cfg, binary, r, "PROMPT.txt", topo)
            print("  ", r["run_id"], "->", " ".join(shlex.quote(c) for c in cmd), "| process CPUs:",
                  topology.to_cpu_list(pc) if pc else "os")
        return
    for m in cfg["models"]:
        if not os.path.exists(rel(m["path"])):
            sys.exit(f"File not found: {rel(m['path'])}")
    out = rel(a.out)
    out_dir = os.path.dirname(out) or "."
    os.makedirs(os.path.join(out_dir, "traces"), exist_ok=True)
    tok_bin = tokenizer_binary()
    prompts = {(m["name"], m.get("quant", ""), rq["prompt_tokens"]): make_prompt(m, rq["prompt_tokens"], out_dir, tok_bin)
               for m in cfg["models"] for rq in cfg["requests"]}
    doms = energy.domains()
    rx.take_lock()
    locked = False
    try:
        if cfg.get("power_lock", True):
            ok, msg = powerlock.lock()
            print("   " + msg, flush=True)
            if not ok:
                sys.exit("Stopped: the fixed power setting is required for trustworthy energy numbers. " + msg)
            locked = powerlock.is_locked()
        done = set()
        if os.path.exists(out):
            done = {r["run_id"] for r in csv.DictReader(open(out)) if r["status"] == "ok"}
            print(f"Resuming: {len(done)} runs already done")
        new_file = not os.path.exists(out)
        with open(out, "a", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            if new_file:
                w.writeheader()
            bg_log = os.path.join(out_dir, "background_activity.log")
            todo = [r for r in plan if r["run_id"] not in done]
            for i, run in enumerate(todo, 1):
                rx.wait_for_ac()
                rx.cooldown(cfg)
                idle_w, bg, is_quiet, _ = rx.quiet_idle(cfg, doms, bg_log)
                m = run["model"]
                pp = prompts[(m["name"], m.get("quant", ""), run["prompt_tokens"])]
                trace = os.path.join(out_dir, "traces", run["run_id"].replace("|", "_") + ".json") if run["repeat"] == 1 else None
                res = run_one(cfg, binary, run, pp, topo, doms, idle_w, trace)
                res.update(bg_cores_before=round(bg, 3), quiet=is_quiet, on_ac=powerlock.on_ac_power(), power_locked=locked)
                w.writerow({"run_id": run["run_id"], "timestamp": datetime.now().isoformat(timespec="seconds"),
                            "model": m["name"], "params_b": m.get("params_b", ""), "quant": m.get("quant", ""),
                            "request": run["request"], "prompt_tokens": run["prompt_tokens"], "gen_tokens": run["gen_tokens"],
                            "mode": run["mode"], "prefill_set": run["prefill_set"], "prefill_threads": run["prefill_threads"],
                            "decode_set": run["decode_set"], "decode_threads": run["decode_threads"], "repeat": run["repeat"],
                            **res})
                fh.flush()
                print(f"[{i}/{len(todo)}] {run['run_id']:46s} {res.get('status')}  J={res.get('J_per_request', '-')}"
                      f"  time={res.get('request_s', '-')} s  idle={idle_w:.1f} W  maxT={res.get('temp_max_C', '-')} C"
                      f"{'' if is_quiet else '  NOT QUIET'}", flush=True)
    finally:
        if cfg.get("power_lock", True):
            ok, msg = powerlock.restore()
            print("   " + msg, flush=True)
        if os.path.exists(rx.LOCK):
            os.remove(rx.LOCK)


if __name__ == "__main__":
    main()
