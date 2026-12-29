"""Stage 8: evaluate the EcoInfer phase-split policy from measured data.

For each model (and quant), per phase, the policy picks the configuration (core set + threads) with the lowest
J/token whose speed is within a slowdown limit of the fastest configuration for that phase.
Baseline = the OS default scheduler with the thread count that is fastest for that phase.
Energy and time per request are computed for three request types and compared with the baseline.

Assumption (state it in the paper): per-token energy and speed measured in isolated prefill/decode tests carry over
to a full request, and switching core sets between phases costs negligible energy. A live phase-switching run
should confirm the best case (follow-up).

Usage:  python policy_eval.py results/main_A/main_A.csv results/main_B/main_B.csv --out results/policy
"""
import argparse, os

import pandas as pd
import robust_energy

REQUESTS = {"chat (256 in / 256 out)": (256, 256), "summarise (2048 in / 256 out)": (2048, 256),
            "code (1024 in / 512 out)": (1024, 512)}
LIMITS = [0.10, 0.25, 0.50]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="+")
    ap.add_argument("--out", default="results/policy")
    a = ap.parse_args()
    df = robust_energy.read(a.csv)
    df = df[df["status"] == "ok"].copy()
    if "bg_cores_before" in df.columns:   # drop only runs where other programs were clearly busy (this laptop idles at about 1.8 cores)
        df = df[pd.to_numeric(df["bg_cores_before"], errors="coerce").fillna(0) <= 4.0].copy()
    for c in ["J_per_token", "tokens_per_s"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    g = df.groupby(["model", "quant", "phase", "core_set", "threads"], as_index=False)[["J_per_token", "tokens_per_s"]].mean()
    rows, choices = [], []
    for (model, quant), m in g.groupby(["model", "quant"]):
        per_phase = {}
        for ph in ("prefill", "decode"):
            c = m[m["phase"] == ph]
            if c.empty:
                break
            fastest = c["tokens_per_s"].max()
            base = c[c["core_set"] == "default"].sort_values("tokens_per_s").iloc[-1] if (c["core_set"] == "default").any() else c.loc[c["tokens_per_s"].idxmax()]
            per_phase[ph] = {"base": base, "options": c, "fastest": fastest}
        if len(per_phase) < 2:
            continue
        for lim in LIMITS:
            pick = {}
            for ph, d in per_phase.items():
                ok = d["options"][d["options"]["tokens_per_s"] >= (1 - lim) * d["fastest"]]
                pick[ph] = ok.loc[ok["J_per_token"].idxmin()]
                choices.append(dict(model=model, quant=quant, slowdown_limit=lim, phase=ph,
                                    policy=f"{pick[ph]['core_set']} t{int(pick[ph]['threads'])}",
                                    baseline=f"default t{int(d['base']['threads'])}",
                                    policy_J_per_token=pick[ph]["J_per_token"], baseline_J_per_token=d["base"]["J_per_token"]))
            for rname, (n_in, n_out) in REQUESTS.items():
                b_pf, b_dec = per_phase["prefill"]["base"], per_phase["decode"]["base"]
                e_base = n_in * b_pf["J_per_token"] + n_out * b_dec["J_per_token"]
                t_base = n_in / b_pf["tokens_per_s"] + n_out / b_dec["tokens_per_s"]
                e_pol = n_in * pick["prefill"]["J_per_token"] + n_out * pick["decode"]["J_per_token"]
                t_pol = n_in / pick["prefill"]["tokens_per_s"] + n_out / pick["decode"]["tokens_per_s"]
                rows.append(dict(model=model, quant=quant, slowdown_limit=lim, request=rname,
                                 baseline_J=round(e_base, 3), policy_J=round(e_pol, 3),
                                 energy_saving_pct=round((1 - e_pol / e_base) * 100, 2),
                                 baseline_s=round(t_base, 2), policy_s=round(t_pol, 2),
                                 time_change_pct=round((t_pol / t_base - 1) * 100, 2)))
    os.makedirs(a.out, exist_ok=True)
    res, ch = pd.DataFrame(rows), pd.DataFrame(choices)
    res.to_csv(os.path.join(a.out, "policy_vs_default.csv"), index=False)
    ch.to_csv(os.path.join(a.out, "policy_choices.csv"), index=False)
    if res.empty:
        print("Not enough data (need both phases with an OS-default baseline).")
        return
    summ = res.groupby(["slowdown_limit", "request"])[["energy_saving_pct", "time_change_pct"]].agg(["mean", "min", "max"]).round(1)
    summ.to_csv(os.path.join(a.out, "policy_summary.csv"))
    print("EcoInfer phase-split policy vs OS default (energy saving %, time change %; mean/min/max over models):")
    print(summ.to_string())
    with open(os.path.join(a.out, "README.txt"), "w") as f:
        f.write("Estimated from isolated prefill/decode measurements. Assumes switching core sets between phases costs\n"
                "negligible energy. Confirm the best case with a live phase-switching run before claiming it in the paper.\n")


if __name__ == "__main__":
    main()
