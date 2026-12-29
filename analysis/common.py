import os
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', '')
import numpy as np, pandas as pd
FILES = ["main_A.csv", "main_B.csv", "quant.csv"]
QBITS = {"Q4_K_M": 4.8, "Q5_K_M": 5.7, "Q8_0": 8.5}
FAMILY = {"qwen3-0.6b": "Qwen3", "qwen3-1.7b": "Qwen3", "qwen3-4b": "Qwen3", "llama3.2-1b": "Llama 3.2",
          "llama3.2-3b": "Llama 3.2", "gemma3-1b": "Gemma 3", "gemma3-4b": "Gemma 3"}
SETS = ["P", "P1T", "E", "PE", "default"]

def load(idle="min", window=9):
    out = []
    for f in FILES:
        d = pd.read_csv(DATA + f)
        d = d[d.status == "ok"].copy()
        d["session"] = f[:-4]
        o = d.sort_values("timestamp", kind="stable")
        roll = o["idle_power_W"].rolling(window, center=True, min_periods=1)
        ref = {"min": roll.min(), "mean": roll.mean(), "median": roll.median(), "run": o["idle_power_W"]}[idle]
        d.loc[o.index, "idle_ref_W"] = ref.values
        d["energy_dyn_J"] = d["energy_pkg_J"] - d["idle_ref_W"] * d["test_time_s"]
        d["J_per_token"] = d["energy_dyn_J"] / d["tokens_total"]
        d["J_per_token_total"] = d["energy_pkg_J"] / d["tokens_total"]
        out.append(d)
    d = pd.concat(out, ignore_index=True)
    d["cfg"] = d["core_set"] + "-" + d["threads"].astype(str)
    d["family"] = d["model"].map(FAMILY)
    return d

def cells(d, col="J_per_token"):
    keys = ["model", "params_b", "quant", "family", "phase", "tokens_per_test", "core_set", "threads", "cfg"]
    return d.groupby(keys, as_index=False).agg(J=(col, "mean"), sd=(col, "std"), n=(col, "size"),
                                               tps=("tokens_per_s", "mean"))
