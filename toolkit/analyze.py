"""Summarise EcoInfer results: mean +/- 95% CI per configuration, Friedman test across core sets, charts.

Usage:  python analyze.py results/main_A/main_A.csv results/main_B/main_B.csv --out results/analysis/all
Writes: <out>_summary.csv, <out>_stats.txt, <out>_jpt.png, <out>_tradeoff.png
"""
import argparse
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import robust_energy
from scipy import stats

ORDER = ["P", "P1T", "E", "PE", "default"]
LABEL = {"P": "P-cores", "P1T": "P-cores (1 thr/core)", "E": "E-cores", "PE": "P+E", "default": "OS default"}


def ci95(x):
    x = np.asarray(x, dtype=float)
    if len(x) < 2:
        return np.nan
    return stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))


def main(paths, base):
    df = robust_energy.read(paths)
    df = df[df["status"] == "ok"].copy()
    if "bg_cores_before" in df.columns:   # drop only runs where other programs were clearly busy (this laptop idles at about 1.8 cores)
        df = df[pd.to_numeric(df["bg_cores_before"], errors="coerce").fillna(0) <= 4.0].copy()
    for c in ["J_per_token", "tokens_per_s", "temp_max_C", "avg_power_W"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    keys = ["model", "quant", "phase", "core_set", "threads"]
    summ = (df.groupby(keys)
              .agg(n=("J_per_token", "size"), J_per_token=("J_per_token", "mean"), J_ci95=("J_per_token", ci95),
                   tok_s=("tokens_per_s", "mean"), tok_s_ci95=("tokens_per_s", ci95),
                   power_W=("avg_power_W", "mean"), temp_max_C=("temp_max_C", "max"))
              .reset_index())
    os.makedirs(os.path.dirname(base) or '.', exist_ok=True)
    stats_lines = []
    summ.to_csv(base + "_summary.csv", index=False)
    print(summ.to_string(index=False, float_format=lambda v: f"{v:.4g}"))

    # Friedman test: does core set change J/token? Blocks = (model, phase, repeat), best thread count per core set.
    best = df.loc[df.groupby(["model", "phase", "core_set", "repeat"])["J_per_token"].idxmin()]
    print("\nFriedman test across core sets (lower J/token = better):")
    for phase, g in best.groupby("phase"):
        wide = g.pivot_table(index=["model", "repeat"], columns="core_set", values="J_per_token").dropna()
        cols = [c for c in ORDER if c in wide.columns]
        if len(cols) >= 3 and len(wide) >= 2:
            stat, p = stats.friedmanchisquare(*[wide[c] for c in cols])
            ranks = wide[cols].rank(axis=1).mean().sort_values()
            line = (f"  {phase:8s} chi2={stat:.2f}  p={p:.4g}  n_blocks={len(wide)}  mean ranks: "
                    + ", ".join(f"{LABEL[c]}={r:.2f}" for c, r in ranks.items()))
            print(line); stats_lines.append(line)
        else:
            print(f"  {phase:8s} not enough complete blocks yet")

    # Chart 1: J/token by core set, per phase and model (best thread count per core set).
    bsum = best.groupby(["model", "phase", "core_set"])["J_per_token"].agg(["mean", ci95]).reset_index()
    phases = sorted(bsum["phase"].unique())
    fig, axes = plt.subplots(1, len(phases), figsize=(6 * len(phases), 4), squeeze=False)
    for ax, ph in zip(axes[0], phases):
        sub = bsum[bsum["phase"] == ph]
        models = sorted(sub["model"].unique())
        sets = [c for c in ORDER if c in sub["core_set"].unique()]
        w = 0.8 / max(len(models), 1)
        for i, m in enumerate(models):
            s = sub[sub["model"] == m].set_index("core_set").reindex(sets)
            ax.bar(np.arange(len(sets)) + i * w, s["mean"], w, yerr=s["ci95"], capsize=3, label=m)
        ax.set_xticks(np.arange(len(sets)) + w * (len(models) - 1) / 2)
        ax.set_xticklabels([LABEL[c] for c in sets], rotation=15)
        ax.set_title(f"{ph}: energy per token (best threads)")
        ax.set_ylabel("Dynamic energy (J/token)")
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(base + "_jpt.png", dpi=150)

    # Chart 2: energy vs speed trade-off for every configuration.
    fig, axes = plt.subplots(1, len(phases), figsize=(6 * len(phases), 4), squeeze=False)
    for ax, ph in zip(axes[0], phases):
        sub = summ[summ["phase"] == ph]
        for cs in [c for c in ORDER if c in sub["core_set"].unique()]:
            s = sub[sub["core_set"] == cs]
            ax.scatter(s["tok_s"], s["J_per_token"], label=LABEL[cs], s=30)
        ax.set_xlabel("Speed (tokens/s)")
        ax.set_ylabel("Dynamic energy (J/token)")
        ax.set_title(f"{ph}: energy vs speed (lower-right is better)")
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(base + "_tradeoff.png", dpi=150)
    open(base + "_stats.txt", "w").write("Friedman test across core sets\n" + "\n".join(stats_lines) + "\n")
    print(f"\nSaved: {base}_summary.csv, {base}_stats.txt, {base}_jpt.png, {base}_tradeoff.png")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="+")
    ap.add_argument("--out", default=None, help="output prefix (default: first CSV without .csv)")
    a = ap.parse_args()
    main(a.csv, a.out or os.path.splitext(a.csv[0])[0])
