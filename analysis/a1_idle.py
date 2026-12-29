import json, numpy as np, pandas as pd
from scipy.stats import friedmanchisquare
from common import *
res = {}
for idle in ["min", "median", "mean", "run"]:
    d = load(idle)
    c = cells(d)
    cv = (c.sd / c.J).median()
    neg = int((d.energy_dyn_J <= 0).sum())
    dec = c[c.phase == "decode"].pivot_table(index=["model", "quant"], columns="cfg", values="J")
    tps = c[c.phase == "decode"].pivot_table(index=["model", "quant"], columns="cfg", values="tps")
    sav = (1 - dec["P-4"] / dec["default-12"]) * 100
    best = dec.idxmin(axis=1).value_counts().to_dict()
    # Friedman over (model, quant) blocks, decode, 5 core-set configs as in the paper (best thread count per set?)
    cols = ["P-4", "P1T-2", "default-12", "E-4", "PE-12"]
    fr = friedmanchisquare(*[dec[k] for k in cols])
    pre = c[c.phase == "prefill"].pivot_table(index=["model", "quant"], columns="cfg", values="J")
    frp = friedmanchisquare(*[pre[k] for k in cols])
    res[idle] = dict(median_cv=round(cv * 100, 1), negative=neg, idle_ref_median=round(d.idle_ref_W.median(), 2),
                     sav_min=round(sav.min(), 1), sav_max=round(sav.max(), 1), sav_mean=round(sav.mean(), 1),
                     P4_best=best.get("P-4", 0), best=best, fr_dec_p=float(fr.pvalue), fr_pre_p=float(frp.pvalue),
                     fr_dec_chi=round(fr.statistic, 1))
    print(idle, res[idle])
d = load("min"); c = cells(d, "J_per_token_total")
print("total-energy CV", round((c.sd / c.J).median() * 100, 1))
json.dump(res, open("idle_variants.json", "w"), indent=1, default=str)
