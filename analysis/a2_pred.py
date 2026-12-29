import json, warnings, numpy as np, pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import RidgeCV, LinearRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from common import *
warnings.filterwarnings("ignore")
d = load("min")
d = d[d.bg_cores_before.fillna(0) <= 4.0]
keys = ["model", "params_b", "quant", "family", "phase", "tokens_per_test", "core_set", "threads", "cfg"]
g = d.groupby(keys, as_index=False).agg(J=("J_per_token", "mean"), tps=("tokens_per_s", "mean"))

def X(df):
    x = pd.DataFrame({"params_b": df.params_b.astype(float), "quant_bits": df.quant.map(QBITS),
                      "is_decode": (df.phase == "decode").astype(int), "tokens": df.tokens_per_test.astype(float),
                      "threads": df.threads.astype(float)})
    for s in SETS: x[f"set_{s}"] = (df.core_set == s).astype(int)
    return x
M = {"Linear regression": lambda: make_pipeline(StandardScaler(), LinearRegression()),
     "Ridge regression": lambda: make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-3, 3, 13))),
     "Random forest": lambda: RandomForestRegressor(n_estimators=500, min_samples_leaf=2, random_state=0, n_jobs=2),
     "GBDT": lambda: HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=0)}
# rule-based baselines: always choose this configuration (no model needed)
RULES = {"Always OS default (12 thr)": lambda c: c[c.cfg == "default-12"],
         "Always 4 P-core threads": lambda c: c[c.cfg == "P-4"],
         "Phase rule: prefill 12 thr pinned, decode 4 P-core": lambda c: c[c.cfg == ("P-4" if c.phase.iloc[0] == "decode" else "PE-12")]}

def score(c, pick_idx):
    tb = c.J.min(); pk = c.loc[pick_idx]
    return dict(top1=int(c.J.idxmin() == pick_idx), regret=float((pk.J / tb - 1) * 100))

def evaluate(group_col):
    rows, preds = [], []
    for name, make in M.items():
        for held in sorted(g[group_col].unique()):
            tr, te = g[g[group_col] != held], g[g[group_col] == held]
            mdl = make(); mdl.fit(X(tr), np.log(tr.J))
            te = te.assign(pred=np.exp(mdl.predict(X(te))), method=name)
            preds.append(te)
            for (m, q, ph), c in te.groupby(["model", "quant", "phase"]):
                rows.append(dict(method=name, model=m, quant=q, phase=ph,
                                 mape=float((abs(c.pred - c.J) / c.J).mean() * 100),
                                 spearman=spearmanr(c.J, c.pred).correlation, **score(c, c.pred.idxmin())))
    for name, rule in RULES.items():
        for (m, q, ph), c in g.groupby(["model", "quant", "phase"]):
            rows.append(dict(method=name, model=m, quant=q, phase=ph, mape=np.nan, spearman=np.nan, **score(c, rule(c).index[0])))
    r = pd.DataFrame(rows)
    return r, pd.concat(preds)

out = {}
for split, col in [("LOMO", "model"), ("LOFO", "family")]:
    r, p = evaluate(col)
    r.to_csv(f"pred_{split}_cases.csv", index=False)
    for ph in ["all", "decode", "prefill"]:
        rr = r if ph == "all" else r[r.phase == ph]
        s = rr.groupby("method", sort=False).agg(MAPE=("mape", "mean"), rho=("spearman", "mean"), top1=("top1", "mean"),
                                                 regret=("regret", "mean"), regret_max=("regret", "max")).round(3)
        s["top1"] = (s.top1 * 100).round(1)
        out[f"{split}_{ph}"] = s.reset_index().to_dict("records")
        print(f"\n== {split} / {ph} (n={len(rr)//(len(M)+len(RULES))} cases)\n", s.to_string())
json.dump(out, open("pred_results.json", "w"), indent=1, default=float)
