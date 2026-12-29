"""Revision runs: complete requests (laptop 1), new families (laptop 1), second processor (laptop 2)."""
import json, numpy as np, pandas as pd
from scipy.stats import friedmanchisquare, wilcoxon
from common import *
OUT = {}
def idle_floor(d, tcol):
    o = d.sort_values("timestamp", kind="stable")
    d.loc[o.index, "idle_ref_W"] = o["idle_power_W"].rolling(9, center=True, min_periods=1).min().values
    return d

# ---------------- A. complete requests ----------------
def requests(f, ram_mb, label):
    d = pd.read_csv(DATA + f); d = d[d.status == "ok"].copy()
    d = idle_floor(d, "request_s")
    d["E_tot"] = d.energy_pkg_J
    d["E_dyn"] = d.energy_pkg_J - d.idle_ref_W * d.request_s
    d["Ep_dyn"] = d.energy_prefill_pkg_J - d.idle_ref_W * d.prefill_s
    d["Ed_dyn"] = d.energy_decode_pkg_J - d.idle_ref_W * d.decode_s
    c = d.groupby(["model", "request", "mode"], as_index=False)[["E_tot", "E_dyn", "request_s", "prefill_s", "decode_s",
        "energy_prefill_pkg_J", "energy_decode_pkg_J", "Ep_dyn", "Ed_dyn", "n_gen", "n_prompt", "decode_tps", "prefill_tps"]].mean()
    cv = d.groupby(["model", "request", "mode"]).E_tot.agg(lambda x: x.std() / x.mean() * 100).median()
    base = c[c["mode"] == "os_all"].set_index(["model", "request"])
    res = {}
    for m in ["oob", "pcores", "phase"]:
        x = c[c["mode"] == m].set_index(["model", "request"])
        rel = pd.DataFrame({k: (x[k] / base[k] - 1) * 100 for k in ["E_tot", "E_dyn", "request_s"]})
        res[m] = {"by_request": rel.groupby(level="request").mean().round(1).to_dict("index"),
                  "by_model": rel.groupby(level="model").mean().round(1).to_dict("index"),
                  "range_Etot": [round(rel.E_tot.min(), 1), round(rel.E_tot.max(), 1)],
                  "mean": rel.mean().round(1).to_dict()}
    # switching: phase vs pcores (paired over model x request cells)
    p = c[c["mode"] == "phase"].set_index(["model", "request"]); q = c[c["mode"] == "pcores"].set_index(["model", "request"])
    sw = pd.DataFrame({k: (p[k] / q[k] - 1) * 100 for k in ["E_tot", "E_dyn", "request_s"]})
    sw["dec_J_per_tok_diff"] = ((p.energy_decode_pkg_J / p.n_gen) / (q.energy_decode_pkg_J / q.n_gen) - 1) * 100
    sw["pre_J_diff"] = (p.energy_prefill_pkg_J / q.energy_prefill_pkg_J - 1) * 100
    raw_p = d[d["mode"] == "phase"].sort_values(["model", "request", "repeat"]); raw_q = d[d["mode"] == "pcores"].sort_values(["model", "request", "repeat"])
    res["switch_vs_pcores"] = {"by_request": sw.groupby(level="request").mean().round(1).to_dict("index"),
                               "mean": sw.mean().round(1).to_dict(),
                               "wilcoxon_Etot_p": float(wilcoxon(raw_p.E_tot.values, raw_q.E_tot.values).pvalue),
                               "wilcoxon_time_p": float(wilcoxon(raw_p.request_s.values, raw_q.request_s.values).pvalue),
                               "n_pairs": len(raw_p)}
    # memory
    mem = d.groupby("model").peak_mem_MB.max()
    res["peak_mem"] = {m: [round(v), round(v / ram_mb * 100, 1)] for m, v in mem.items()}
    res["sys_mem_max_pct"] = float(d.sys_mem_used_pct.max())
    res["cv_Etot_median"] = round(float(cv), 1)
    res["temp_max"] = [float(d.temp_max_C.min()), float(d.temp_max_C.max())]
    res["abs"] = c.groupby(["request", "mode"])[["E_tot", "request_s"]].mean().round(1).reset_index().to_dict("records")
    OUT[label] = res
    print(f"\n==== {label}  (median CV of total energy {cv:.1f}%)")
    for m in ["oob", "pcores", "phase"]:
        print(m, pd.DataFrame(res[m]["by_request"]).T.to_string(), "\n  mean", res[m]["mean"], "range", res[m]["range_Etot"])
    print("switch phase vs pcores:", pd.DataFrame(res["switch_vs_pcores"]["by_request"]).T.round(1).to_string())
    print("  mean", res["switch_vs_pcores"]["mean"], "p(E)=%.3g p(t)=%.3g" % (res["switch_vs_pcores"]["wilcoxon_Etot_p"], res["switch_vs_pcores"]["wilcoxon_time_p"]))
    print("peak mem", res["peak_mem"], "sys max %", res["sys_mem_max_pct"], "temp", res["temp_max"])

requests("requests.csv", 8300, "requests_L1")
requests("second_requests.csv", 8400, "requests_L2")
requests("light_requests.csv", 4200, "requests_L3")

# ---------------- B. sweeps ----------------
def sweep(f, label, base_cfg):
    d = pd.read_csv(DATA + f); d = d[d.status == "ok"].copy(); d = idle_floor(d, "test_time_s")
    d["J"] = (d.energy_pkg_J - d.idle_ref_W * d.test_time_s) / d.tokens_total
    d["Jt"] = d.energy_pkg_J / d.tokens_total
    d["cfg"] = d.core_set + "-" + d.threads.astype(str)
    c = d.groupby(["model", "phase", "cfg"], as_index=False).agg(J=("J", "mean"), Jt=("Jt", "mean"), tps=("tokens_per_s", "mean"),
                                                                  W=("avg_power_W", "mean"), mem=("peak_mem_MB", "max"), T=("temp_max_C", "max"))
    cvs = d.groupby(["model", "phase", "cfg"]).J.agg(lambda x: x.std() / x.mean() * 100)
    res = {"cv_median": round(float(cvs.median()), 1), "phase": {}}
    for ph in ["decode", "prefill"]:
        x = c[c.phase == ph].pivot(index="model", columns="cfg", values="J")
        xt = c[c.phase == ph].pivot(index="model", columns="cfg", values="Jt")
        sp = c[c.phase == ph].pivot(index="model", columns="cfg", values="tps")
        sav = (1 - x.div(x[base_cfg], axis=0)) * 100; savt = (1 - xt.div(xt[base_cfg], axis=0)) * 100
        spd = (sp.div(sp[base_cfg], axis=0) - 1) * 100
        rk = x.rank(axis=1).mean()
        fr = friedmanchisquare(*[x[k] for k in x.columns]).pvalue if x.shape[0] >= 2 else np.nan
        best = x.idxmin(axis=1).to_dict()
        res["phase"][ph] = {"saving_dyn": sav.mean().round(1).to_dict(), "saving_dyn_range": {k: [round(sav[k].min(), 1), round(sav[k].max(), 1)] for k in sav},
                            "saving_tot": savt.mean().round(1).to_dict(), "speed": spd.mean().round(1).to_dict(),
                            "rank": rk.round(2).to_dict(), "friedman_p": float(fr), "best": best,
                            "spread_pct": float(((x.max(axis=1) / x.min(axis=1) - 1) * 100).mean().round(1))}
        print(f"\n==== {label} {ph}  (median CV {res['cv_median']}%)\n", pd.DataFrame({"dyn_saving": sav.mean(), "tot_saving": savt.mean(), "speed": spd.mean(), "rank": rk}).round(2).to_string(),
              "\n best:", best, " Friedman p=%.3g" % fr, " mean spread %.1f%%" % res["phase"][ph]["spread_pct"])
    res["mem"] = c.groupby("model").mem.max().round().to_dict(); res["temp_max"] = float(c["T"].max())
    OUT[label] = res
    return c
c_new = sweep("newfam.csv", "newfam_L1", "default-12")
c_l2 = sweep("second_bench.csv", "bench_L2", "default-4")
c_l3 = sweep("light_bench.csv", "bench_L3", "default-4")

# ---------------- C. new families: predictor trained on all 11 original combinations ----------------
import warnings; warnings.filterwarnings("ignore")
exec(open("a2_pred.py").read().split("out = {}")[0])        # reuses g, X, M, RULES, score from the original analysis
nf = pd.read_csv(DATA + "newfam.csv"); nf = nf[nf.status == "ok"].copy(); nf = idle_floor(nf, "test_time_s")
nf["J"] = (nf.energy_pkg_J - nf.idle_ref_W * nf.test_time_s) / nf.tokens_total
nf["cfg"] = nf.core_set + "-" + nf.threads.astype(str)
gn = nf.groupby(["model", "params_b", "quant", "phase", "tokens_per_test", "core_set", "threads", "cfg"], as_index=False).agg(J=("J", "mean"))
rows = []
for name, make in M.items():
    mdl = make(); mdl.fit(X(g), np.log(g.J))
    te = gn.assign(pred=np.exp(mdl.predict(X(gn))))
    for (m, ph), cc in te.groupby(["model", "phase"]):
        rows.append(dict(method=name, model=m, phase=ph, mape=float((abs(cc.pred - cc.J) / cc.J).mean() * 100),
                         spearman=float(pd.Series(cc.pred.values).corr(pd.Series(cc.J.values), method="spearman")), **score(cc, cc.pred.idxmin())))
for name, rule in RULES.items():
    for (m, ph), cc in gn.groupby(["model", "phase"]):
        rows.append(dict(method=name, model=m, phase=ph, mape=np.nan, spearman=np.nan, **score(cc, rule(cc).index[0])))
r = pd.DataFrame(rows)
print("\n==== new families (trained on the 11 original combinations)\n", r.round(2).to_string())
summ = {ph: (r if ph == "all" else r[r.phase == ph]).groupby("method", sort=False)[["mape", "spearman", "top1", "regret"]].mean().round(2).reset_index().to_dict("records") for ph in ["all", "decode", "prefill"]}
OUT["newfam_pred"] = {"cases": r.round(3).to_dict("records"), "summary": summ}
for ph in ["all", "decode", "prefill"]:
    print(ph, pd.DataFrame(summ[ph]).to_string())
json.dump(OUT, open("revision_results.json", "w"), indent=1, default=float)
