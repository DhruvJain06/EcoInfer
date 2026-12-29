import json, pandas as pd, numpy as np
from common import *
d = load("min")
c = d.groupby(["model", "quant", "phase", "cfg"]).agg(Jdyn=("J_per_token", "mean"), Jtot=("J_per_token_total", "mean"), tps=("tokens_per_s", "mean")).reset_index()
c = c[c.quant == "Q4_K_M"]
REQ = {"Chat (256/256)": (256, 256), "Code (512/512)": (512, 512), "Summarise (1536/128)": (1536, 128)}
MODES = {"OS default 12 thr (both)": ("default-12", "default-12"), "P-cores 4 thr (both)": ("P-4", "P-4"),
         "Phase-aware: prefill P+E 12, decode P-4": ("PE-12", "P-4")}
rows = []
for m in c.model.unique():
    x = c[c.model == m].set_index(["phase", "cfg"])
    for rq, (ni, no) in REQ.items():
        for mode, (cp, cd) in MODES.items():
            pre, dec = x.loc[("prefill", cp)], x.loc[("decode", cd)]
            rows.append(dict(model=m, request=rq, mode=mode, E_dyn=ni * pre.Jdyn + no * dec.Jdyn, E_tot=ni * pre.Jtot + no * dec.Jtot,
                             Tm=ni / pre.tps + no / dec.tps))
r = pd.DataFrame(rows)
base = r[r["mode"] == "OS default 12 thr (both)"].set_index(["model", "request"])
out = []
for mode in MODES:
    x = r[r["mode"] == mode].set_index(["model", "request"])
    s = pd.DataFrame({"dE_dyn": (1 - x.E_dyn / base.E_dyn) * 100, "dE_tot": (1 - x.E_tot / base.E_tot) * 100, "dT": (x.Tm / base.Tm - 1) * 100})
    g = s.groupby(level="request").mean().round(1)
    for rq, v in g.iterrows(): out.append(dict(mode=mode, request=rq, **v.to_dict()))
o = pd.DataFrame(out); print(o.to_string())
# switching vs P-cores-only
pc = r[r["mode"] == "P-cores 4 thr (both)"].set_index(["model", "request"]); ph = r[r["mode"].str.startswith("Phase")].set_index(["model", "request"])
sw = pd.DataFrame({"dE_dyn": (1 - ph.E_dyn / pc.E_dyn) * 100, "dE_tot": (1 - ph.E_tot / pc.E_tot) * 100, "dT": (ph.Tm / pc.Tm - 1) * 100}).groupby(level="request").mean().round(1)
print("\nphase-aware vs P-cores-only\n", sw)
json.dump({"vs_default": out, "switch_vs_pcores": sw.reset_index().to_dict("records")}, open("switch_estimate.json", "w"), indent=1)
