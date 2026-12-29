import json, numpy as np, pandas as pd
from scipy.stats import spearmanr, pearsonr
from common import *
d = load("min")
d["P_pkg_dyn"] = d.energy_dyn_J / d.test_time_s
d["P_core"] = d.energy_core_J / d.test_time_s
d["P_rest"] = (d.energy_pkg_J - d.energy_core_J) / d.test_time_s     # uncore: ring/LLC, memory controller, iGPU, SoC
d["Jcore_tok"] = d.energy_core_J / d.tokens_total
d["Jrest_tok"] = (d.energy_pkg_J - d.energy_core_J) / d.tokens_total
d["Jpkg_tok"] = d.energy_pkg_J / d.tokens_total
d["s_tok"] = d.test_time_s / d.tokens_total
order = ["default-12", "default-4", "P-4", "P1T-2", "E-4", "E-8", "PE-12"]
out = {}
for ph in ["decode", "prefill"]:
    x = d[d.phase == ph]
    c = x.groupby(["model", "quant", "cfg"]).agg(J=("J_per_token", "mean"), tps=("tokens_per_s", "mean"), Ppkg=("avg_power_W", "mean"),
          Pcore=("P_core", "mean"), Prest=("P_rest", "mean"), Jcore=("Jcore_tok", "mean"), Jrest=("Jrest_tok", "mean"),
          Jpkg=("Jpkg_tok", "mean"), Tmax=("temp_max_C", "mean"), f=("avg_freq_MHz", "mean")).reset_index()
    base = c[c.cfg == "default-12"].set_index(["model", "quant"])
    rows = []
    for cfg in order:
        cc = c[c.cfg == cfg].set_index(["model", "quant"])
        rel = lambda k: float(((cc[k] / base[k]) - 1).median() * 100)
        rows.append(dict(cfg=cfg, tps_med=float(cc.tps.median()), Ppkg_W=float(cc.Ppkg.median()), Pcore_W=float(cc.Pcore.median()),
                         Prest_W=float(cc.Prest.median()), core_share=float((cc.Pcore / cc.Ppkg).median() * 100),
                         dJcore=rel("Jcore"), dJrest=rel("Jrest"), dJpkg=rel("Jpkg"), dJdyn=rel("J"), dSpeed=rel("tps"),
                         Tmax=float(cc.Tmax.median()), f=float(cc.f.median())))
    t = pd.DataFrame(rows).round(2); print(f"\n== {ph}\n", t.to_string()); out[ph] = t.to_dict("records")
# temperature and frequency overall
print("\ntemp_max range", d.temp_max_C.min(), d.temp_max_C.max(), "median", d.temp_max_C.median())
print("temp_start range", d.temp_start_C.min(), d.temp_start_C.max())
print("freq mean/std/min/max", d.avg_freq_MHz.mean().round(1), d.avg_freq_MHz.std().round(1), d.avg_freq_MHz.min(), d.avg_freq_MHz.max())
print("freq by phase/cfg spread", d.groupby("cfg").avg_freq_MHz.median().round(1).to_dict())
print("throttled", d.throttled.sum())
# within-cell association of start temperature with J/token (does temperature bias energy?)
d["Jz"] = d.groupby(["model", "quant", "phase", "cfg"]).J_per_token.transform(lambda v: (v - v.mean()) / v.std())
d["Tz"] = d.groupby(["model", "quant", "phase", "cfg"]).temp_start_C.transform(lambda v: v - v.mean())
d["Iz"] = d.groupby(["model", "quant", "phase", "cfg"]).idle_power_W.transform(lambda v: v - v.mean())
ok = d.dropna(subset=["Jz", "Tz"])
r_t = spearmanr(ok.Tz, ok.Jz); print("within-cell rho(temp_start, J)", round(r_t.correlation, 3), r_t.pvalue)
# run-idle vs J computed with run idle
d2 = load("run"); d2["Jz"] = d2.groupby(["model", "quant", "phase", "cfg"]).J_per_token.transform(lambda v: (v - v.mean()) / v.std())
d2["Iz"] = d2.groupby(["model", "quant", "phase", "cfg"]).idle_power_W.transform(lambda v: v - v.mean())
ok2 = d2.dropna(subset=["Jz", "Iz"]); r_i = pearsonr(ok2.Iz, ok2.Jz); print("within-cell r(run idle, J_runidle)", round(r_i[0], 3), r_i[1])
dm = load("min"); exc = (dm.idle_power_W - dm.idle_ref_W); print("idle above floor: median", exc.median().round(2), "share >0.5W", round((exc > 0.5).mean() * 100, 1), "max", exc.max())
print("idle floor range", dm.idle_ref_W.min(), dm.idle_ref_W.max(), "run idle range", dm.idle_power_W.min(), dm.idle_power_W.max())
out["temp"] = dict(tmax_min=float(d.temp_max_C.min()), tmax_max=float(d.temp_max_C.max()), tmax_med=float(d.temp_max_C.median()),
                  f_mean=float(d.avg_freq_MHz.mean()), f_sd=float(d.avg_freq_MHz.std()), f_min=float(d.avg_freq_MHz.min()), f_max=float(d.avg_freq_MHz.max()),
                  rho_temp=float(r_t.correlation), p_temp=float(r_t.pvalue), r_idle=float(r_i[0]), p_idle=float(r_i[1]),
                  idle_exc_med=float(exc.median()), idle_exc_share05=float((exc > 0.5).mean() * 100))
json.dump(out, open("telemetry.json", "w"), indent=1)
