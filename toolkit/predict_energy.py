"""Stage 7: predict energy per token for an unseen model, and test whether the prediction picks the best settings.

Evaluation = leave-one-model-out: train on all other models, predict the held-out one.
Metrics per method:
  MAPE           mean absolute percentage error of J/token
  Spearman rho   how well the predicted ranking of configurations matches the measured ranking
  top-1 hit      share of (model, phase) cases where the predicted best configuration is the measured best
  regret         extra energy (%) of the predicted-best configuration versus the true best
Methods: linear ridge baseline, gradient-boosted trees (scikit-learn), TabPFN v2 if installed (optional).

Usage:  python predict_energy.py results/main_A/main_A.csv results/main_B/main_B.csv --out results/predictor
"""
import argparse, json, os, warnings

import numpy as np
import pandas as pd
import robust_energy
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
QBITS = {"Q4_K_M": 4.8, "Q5_K_M": 5.7, "Q8_0": 8.5, "F16": 16.0}
SETS = ["P", "P1T", "E", "PE", "default"]


def features(df):
    X = pd.DataFrame({
        "params_b": df["params_b"].astype(float),
        "quant_bits": df["quant"].map(QBITS).fillna(4.8),
        "is_decode": (df["phase"] == "decode").astype(int),
        "tokens": df["tokens_per_test"].astype(float),
        "threads": df["threads"].astype(float),
    })
    for s in SETS:
        X[f"set_{s}"] = (df["core_set"] == s).astype(int)
    return X


def methods():
    out = {"ridge": lambda: make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-3, 3, 13))),
           "gbdt": lambda: HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, random_state=0)}
    try:
        from tabpfn import TabPFNRegressor  # optional: pip install tabpfn (downloads model weights on first use)
        out["tabpfn_v2"] = lambda: TabPFNRegressor(device="cpu")
    except Exception:
        pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="+")
    ap.add_argument("--out", default="results/predictor")
    a = ap.parse_args()
    df = robust_energy.read(a.csv)
    df = df[(df["status"] == "ok") & (pd.to_numeric(df["J_per_token"], errors="coerce") > 0)].copy()
    if "bg_cores_before" in df.columns:   # drop only runs where other programs were clearly busy (this laptop idles at about 1.8 cores)
        df = df[pd.to_numeric(df["bg_cores_before"], errors="coerce").fillna(0) <= 4.0].copy()
    df["J_per_token"] = df["J_per_token"].astype(float)
    # average repeats: one row per configuration
    keys = ["model", "params_b", "quant", "phase", "tokens_per_test", "core_set", "threads"]
    g = df.groupby(keys, as_index=False)["J_per_token"].mean()
    models = sorted(g["model"].unique())
    os.makedirs(a.out, exist_ok=True)
    if len(models) < 3:
        print(f"Need at least 3 models for leave-one-model-out (have {len(models)}). Run main_A first.")
        return
    rows, preds_all = [], []
    for name, make in methods().items():
        for held in models:
            tr, te = g[g["model"] != held], g[g["model"] == held]
            mdl = make()
            mdl.fit(features(tr), np.log(tr["J_per_token"]))
            te = te.assign(pred=np.exp(mdl.predict(features(te))), method=name)
            preds_all.append(te)
            for (ph, q), c in te.groupby(["phase", "quant"]):
                true_best = c.loc[c["J_per_token"].idxmin()]
                pick = c.loc[c["pred"].idxmin()]
                rho = spearmanr(c["J_per_token"], c["pred"]).correlation if len(c) > 2 else np.nan
                rows.append(dict(method=name, model=held, quant=q, phase=ph,
                                 mape=float((abs(c["pred"] - c["J_per_token"]) / c["J_per_token"]).mean() * 100),
                                 spearman=rho, top1_hit=int(pick.name == true_best.name),
                                 regret_pct=float((pick["J_per_token"] / true_best["J_per_token"] - 1) * 100)))
    res = pd.DataFrame(rows)
    pd.concat(preds_all).to_csv(os.path.join(a.out, "predictions.csv"), index=False)
    res.to_csv(os.path.join(a.out, "lomo_by_model.csv"), index=False)
    summ = res.groupby("method").agg(MAPE_pct=("mape", "mean"), spearman=("spearman", "mean"),
                                     top1_hit_rate=("top1_hit", "mean"), regret_pct=("regret_pct", "mean")).round(3)
    summ.to_csv(os.path.join(a.out, "predictor_summary.csv"))
    print("Leave-one-model-out results (lower MAPE/regret and higher spearman/top-1 = better):")
    print(summ.to_string())
    json.dump({"models": models, "n_configs": int(len(g)), "methods": list(summ.index)},
              open(os.path.join(a.out, "predictor_info.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
