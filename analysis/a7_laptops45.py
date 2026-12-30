"""Laptop 4 (AMD Ryzen 5 3450U, single core type) and laptop 5 (Intel Core i5-12450HX, hybrid 4P+4E)."""
import json, numpy as np, pandas as pd
from scipy.stats import friedmanchisquare, wilcoxon
import os
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "")
src = open(os.path.join(HERE, "a6_revision.py")).read()
head = src.split("# ---------------- A. complete requests ----------------")[0]
exec(head)
exec("def requests" + src.split("def requests")[1].split("requests(\"requests.csv\"")[0])
exec("def sweep" + src.split("def sweep")[1].split("c_new = sweep")[0])
requests("amd_requests.csv", 6000, "requests_L4")
requests("hx_requests.csv", 16900, "requests_L5")
c4 = sweep("amd_bench.csv", "bench_L4", "default-8")
c5 = sweep("hx_bench.csv", "bench_L5", "default-12")

# extra for laptop 5: phase1t mode, ranges, Friedman/Wilcoxon on decode P-8 vs default-12
d = pd.read_csv(DATA + "hx_requests.csv"); d = d[d.status == "ok"].copy(); d = idle_floor(d, "request_s")
c = d.groupby(["model", "request", "mode"], as_index=False)[["energy_pkg_J", "request_s"]].mean()
base = c[c["mode"] == "os_all"].set_index(["model", "request"])
x = c[c["mode"] == "phase1t"].set_index(["model", "request"])
rel = pd.DataFrame({"E_tot": (x.energy_pkg_J / base.energy_pkg_J - 1) * 100, "request_s": (x.request_s / base.request_s - 1) * 100})
OUT["requests_L5"]["phase1t"] = {"by_request": rel.groupby(level="request").mean().round(1).to_dict("index"), "mean": rel.mean().round(1).to_dict()}
print("phase1t L5", rel.groupby(level="request").mean().round(1).to_dict("index"))
for lab, cc, b in [("bench_L5", c5, "default-12"), ("bench_L4", c4, "default-8")]:
    for ph in ["decode", "prefill"]:
        q = cc[cc.phase == ph]
        for col, nm in [("J", "dyn"), ("Jt", "tot"), ("tps", "spd")]:
            p = q.pivot(index="model", columns="cfg", values=col)
            r = (p.div(p[b], axis=0) - 1) * 100
            OUT[lab]["phase"][ph]["range_" + nm] = {k: [round(r[k].min(), 1), round(r[k].max(), 1)] for k in r}
raw = pd.read_csv(DATA + "hx_bench.csv"); raw = idle_floor(raw[raw.status == "ok"].copy(), "test_time_s")
raw["Jt"] = raw.energy_pkg_J / raw.tokens_total; raw["cfg"] = raw.core_set + "-" + raw.threads.astype(str)
for ph in ["decode", "prefill"]:
    a = raw[(raw.phase == ph) & (raw.cfg == "P-8")].sort_values(["model", "repeat"]).Jt.values
    bb = raw[(raw.phase == ph) & (raw.cfg == "default-12")].sort_values(["model", "repeat"]).Jt.values
    OUT["bench_L5"]["phase"][ph]["wilcoxon_P8_vs_default12_tot_p"] = float(wilcoxon(a, bb).pvalue)
    print(ph, "P-8 vs default-12 total, Wilcoxon p =", wilcoxon(a, bb).pvalue, "n =", len(a))
OUT["bench_L5"]["idle_floor_median_W"] = float(raw.idle_ref_W.median())
json.dump(OUT, open("laptops45_results.json", "w"), indent=1, default=float)
