import os
"""Redraw every data figure with large, plain-language labels (mentor feedback: readability)."""
import json, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm
from common import *
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10.5, "axes.labelsize": 11, "axes.titlesize": 11,
                     "xtick.labelsize": 10, "ytick.labelsize": 10, "legend.fontsize": 9.5, "axes.spines.top": False,
                     "axes.spines.right": False, "pdf.fonttype": 42, "axes.titleweight": "bold"})
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "figures", "")
ORDER = ["default-12", "default-4", "P-4", "P1T-2", "E-4", "E-8", "PE-12"]
LAB = {"default-12": "OS-12", "default-4": "OS-4", "P-4": "P-4", "P1T-2": "P1T-2", "E-4": "E-4", "E-8": "E-8", "PE-12": "All-12"}
LAB1 = {"default-12": "OS-12: OS default, 12 threads", "default-4": "OS-4: OS default, 4 threads", "P-4": "P-4: P-cores only, 4 threads",
        "P1T-2": "P1T-2: 1 thread per P-core", "E-4": "E-4: E-cores only, 4 threads", "E-8": "E-8: E-cores only, 8 threads", "PE-12": "All-12: all cores pinned"}
COL = {"default-12": "#7f7f7f", "default-4": "#b5a3d6", "P-4": "#1f6fb4", "P1T-2": "#6cb4e0", "E-4": "#2e9e44",
       "E-8": "#9bd48f", "PE-12": "#f08c1a"}
NAME = {"qwen3-0.6b": "Qwen3-0.6B", "qwen3-1.7b": "Qwen3-1.7B", "qwen3-4b": "Qwen3-4B", "llama3.2-1b": "Llama-3.2-1B",
        "llama3.2-3b": "Llama-3.2-3B", "gemma3-1b": "Gemma-3-1B", "gemma3-4b": "Gemma-3-4B"}
QN = {"Q4_K_M": "4-bit", "Q5_K_M": "5-bit", "Q8_0": "8-bit"}
d = load("min"); c = cells(d)
def save(fig, name):
    fig.savefig(OUT + name, bbox_inches="tight"); plt.close(fig)

# ---------- regimes: default power management vs power lock (pilot, decode) ----------
un = pd.read_csv(DATA + "pilot_unlocked.csv")
lk = pd.read_csv(DATA + "pilot.csv")
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.6), sharey=True)
for j, (df, title) in enumerate([(un, "(a) Default power management"), (lk, "(b) With the EcoInfer power lock")]):
    df = df[(df.status == "ok") & (df.phase == "decode")].copy(); df["cfg"] = df.core_set + "-" + df.threads.astype(str)
    for i, k in enumerate(ORDER):
        v = df[df.cfg == k].avg_power_W.values
        ax[j].scatter(np.full(len(v), i) + np.linspace(-0.15, 0.15, len(v)), v, s=26, color=COL[k], edgecolor="black", lw=0.4, zorder=3)
    ax[j].set_xticks(range(7)); ax[j].set_xticklabels([LAB[k] for k in ORDER], rotation=45, ha="right", fontsize=9.5)
    ax[j].set_title(title); ax[j].grid(axis="y", alpha=0.3)
ax[0].set_ylabel("Average package power (W)")
ax[0].text(3.0, 27.0, "high-power state", fontsize=9.5, color="#b22222", ha="center")
ax[0].text(3.0, 7.0, "low-power state", fontsize=9.5, color="#b22222", ha="center")
ax[0].set_ylim(4, 29)
save(fig, "regimes.pdf")

# ---------- heatmap: decode dynamic-energy saving per combination ----------
dec = c[c.phase == "decode"].copy()
piv = dec.pivot_table(index=["model", "quant"], columns="cfg", values="J")
sav = (1 - piv.div(piv["default-12"], axis=0)) * 100
sav = sav[ORDER[1:]]
order_idx = sorted(sav.index, key=lambda t: (["qwen3-0.6b", "llama3.2-1b", "gemma3-1b", "qwen3-1.7b", "llama3.2-3b", "qwen3-4b", "gemma3-4b"].index(t[0]), ["Q4_K_M", "Q5_K_M", "Q8_0"].index(t[1])))
sav = sav.loc[order_idx]
fig, ax = plt.subplots(figsize=(7.2, 4.3))
from matplotlib.colors import LinearSegmentedColormap
HM = LinearSegmentedColormap.from_list("cost_saving", ["#b35806", "#f1a340", "#fee0b6", "#f7f7f7", "#c6dbef", "#4292c6", "#08306b"])
norm = TwoSlopeNorm(vmin=-20, vcenter=0, vmax=40)
im = ax.imshow(sav.values, cmap=HM, norm=norm, aspect="auto")
ax.set_xticks(np.arange(-0.5, sav.shape[1]), minor=True); ax.set_yticks(np.arange(-0.5, sav.shape[0]), minor=True)
ax.grid(which="minor", color="white", lw=1.5); ax.tick_params(which="minor", length=0)
for sp in ax.spines.values(): sp.set_visible(False)
for i in range(sav.shape[0]):
    best = np.nanargmax(sav.values[i])
    for j in range(sav.shape[1]):
        v = sav.values[i, j]
        r, g, b, _ = HM(norm(v))
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        ax.text(j, i, "0" if round(v) == 0 else f"{v:+.0f}", ha="center", va="center", fontsize=10.5, color="white" if lum < 0.58 else "#1a1a1a",
                fontweight="bold" if j == best else "normal")
    ax.add_patch(plt.Rectangle((best - 0.46, i - 0.46), 0.92, 0.92, fill=False, edgecolor="#d62728", lw=2.2))
ax.set_xticks(range(sav.shape[1])); ax.set_xticklabels([LAB[k] for k in sav.columns], fontsize=10)
ax.set_yticks(range(sav.shape[0])); ax.set_yticklabels([f"{NAME[m]} ({QN[q]})" for m, q in sav.index])
cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02); cb.set_label("Energy saving vs OS-12 (%)\nblue = saves energy, orange = costs more"); cb.outline.set_visible(False)
ax.set_xlabel("Core placement (red box = lowest energy for that model)")
save(fig, "heatmap_decode.pdf")

# ---------- scaling: model size and quantisation ----------
bw = json.load(open("bandwidth.json")); SIZE = {tuple(k.split("|")): v for k, v in bw["size_GB"].items()}
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.8), gridspec_kw={"width_ratios": [1.15, 1]})
q4 = dec[dec.quant == "Q4_K_M"].copy(); q4["GB"] = [SIZE[(m, q)] for m, q in zip(q4.model, q4.quant)]
for k in ["default-12", "P-4", "E-4"]:
    s = q4[q4.cfg == k].sort_values("GB")
    ax[0].plot(s.GB, s.J, "o-", color=COL[k], label=LAB[k], lw=1.8, ms=5)
ax[0].set_xlabel("Model file size (GB)"); ax[0].set_ylabel("Decode energy (J per token)")
ax[0].set_title("(a) Energy grows with model size"); ax[0].legend(frameon=False, loc="upper left", fontsize=9); ax[0].grid(alpha=0.3)
x = np.arange(3); w = 0.36
for n, (m, off) in enumerate([("llama3.2-1b", 0), ("qwen3-1.7b", 1)]):
    for k, sh, hatch in [("default-12", -w / 2, ""), ("P-4", w / 2, "")]:
        vals = [dec[(dec.model == m) & (dec.quant == q) & (dec.cfg == k)].J.values[0] for q in ["Q4_K_M", "Q5_K_M", "Q8_0"]]
        ax[1].bar(x + sh + n * 3.4, vals, w, color=COL[k], label=LAB[k] if n == 0 else None)
ax[1].set_xticks(list(x) + list(x + 3.4)); ax[1].set_xticklabels(["4-bit", "5-bit", "8-bit"] * 2)
ax[1].text(1, -0.16, "Llama-3.2-1B", ha="center", transform=ax[1].get_xaxis_transform(), fontsize=10)
ax[1].text(4.4, -0.16, "Qwen3-1.7B", ha="center", transform=ax[1].get_xaxis_transform(), fontsize=10)
ax[1].set_ylabel("Decode energy (J per token)"); ax[1].set_title("(b) Higher precision costs more")
ax[1].legend(frameon=False, loc="upper left", fontsize=9); ax[1].set_ylim(0, 1.25 * ax[1].get_ylim()[1])
save(fig, "scaling.pdf")

# ---------- mechanism ----------
dd = d[d.phase == "decode"].copy()
dd["Jcore"] = dd.energy_core_J / dd.tokens_total; dd["Jrest"] = (dd.energy_pkg_J - dd.energy_core_J) / dd.tokens_total
m = dd.groupby(["model", "quant", "cfg"]).agg(Jcore=("Jcore", "mean"), Jrest=("Jrest", "mean")).reset_index()
base = m[m.cfg == "default-12"].set_index(["model", "quant"])
rc = {k: (m[m.cfg == k].set_index(["model", "quant"]).Jcore / (base.Jcore + base.Jrest)).median() * 100 for k in ORDER}
rr = {k: (m[m.cfg == k].set_index(["model", "quant"]).Jrest / (base.Jcore + base.Jrest)).median() * 100 for k in ORDER}
cc = dec.copy(); cc["GBs"] = [SIZE[(a, b)] * t for a, b, t in zip(cc.model, cc.quant, cc.tps)]
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.9))
xx = np.arange(7)
ax[0].bar(xx, [rc[k] for k in ORDER], color="#1f6fb4", label="Cores")
ax[0].bar(xx, [rr[k] for k in ORDER], bottom=[rc[k] for k in ORDER], color="#f5b041", label="Uncore")
for i, k in enumerate(ORDER): ax[0].text(i, rc[k] + rr[k] + 2, f"{rc[k] + rr[k]:.0f}", ha="center", fontsize=8.5)
ax[0].axhline(100, color="gray", lw=0.8, ls="--")
ax[0].set_xticks(xx); ax[0].set_xticklabels([LAB[k] for k in ORDER], rotation=45, ha="right", fontsize=9.5)
ax[0].set_ylabel("Total energy per token\n(% of OS-12)"); ax[0].set_ylim(0, 175)
ax[0].legend(frameon=False, loc="upper left", fontsize=8.5, ncol=2); ax[0].set_title("(a) Where decode energy goes")
for i, k in enumerate(ORDER):
    v = cc[cc.cfg == k].GBs.values
    ax[1].scatter(np.full(len(v), i) + np.linspace(-0.18, 0.18, len(v)), v, s=22, color=COL[k], edgecolor="black", lw=0.3, zorder=3)
    ax[1].hlines(np.median(v), i - 0.32, i + 0.32, color="black", lw=1.8, zorder=4)
ax[1].set_xticks(xx); ax[1].set_xticklabels([LAB[k] for k in ORDER], rotation=45, ha="right", fontsize=9.5)
ax[1].set_ylabel("Weights read per second (GB/s)"); ax[1].set_ylim(4, 13.5)
ax[1].set_title("(b) Memory reading speed"); ax[1].grid(axis="y", alpha=0.3)
save(fig, "mechanism.pdf")

# ---------- telemetry ----------
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.7))
for j, (col, lab, t) in enumerate([("temp_max_C", "Peak package temperature (°C)", "(a) Temperature stayed safe"),
                                   ("avg_freq_MHz", "Average core clock (MHz)", "(b) Clock speed stayed steady")]):
    data = [d[d.cfg == k][col].values for k in ORDER]
    bp = ax[j].boxplot(data, widths=0.55, patch_artist=True, showfliers=False)
    for p, k in zip(bp["boxes"], ORDER): p.set_facecolor(COL[k]); p.set_alpha(0.85)
    for med in bp["medians"]: med.set_color("black")
    ax[j].set_xticks(range(1, 8)); ax[j].set_xticklabels([LAB[k] for k in ORDER], rotation=45, ha="right", fontsize=9.5)
    ax[j].set_ylabel(lab); ax[j].set_title(t); ax[j].grid(axis="y", alpha=0.3)
ax[1].set_ylim(840, 1000)
save(fig, "telemetry.pdf")

# ---------- trade-off: energy vs speed relative to OS default ----------
fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.4))
MK = {"default-12": "s", "default-4": "D", "P-4": "o", "P1T-2": "o", "E-4": "^", "E-8": "^", "PE-12": "P"}
for j, ph in enumerate(["decode", "prefill"]):
    s = c[c.phase == ph]
    pj = s.pivot_table(index=["model", "quant"], columns="cfg", values="J"); pv = s.pivot_table(index=["model", "quant"], columns="cfg", values="tps")
    Jr = pj.div(pj["default-12"], axis=0) * 100; Vr = pv.div(pv["default-12"], axis=0) * 100
    for k in ORDER:
        ax[j].scatter(Vr[k].median(), Jr[k].median(), s=110, color=COL[k], marker=MK[k], edgecolor="black", zorder=3, label=LAB1[k])
    ax[j].axhline(100, color="gray", ls="--", lw=0.8); ax[j].axvline(100, color="gray", ls="--", lw=0.8)
    ax[j].set_xlabel("Speed (% of OS-12)"); ax[j].set_ylabel("Dynamic energy per token (%)")
    ax[j].grid(alpha=0.3)
ax[0].set_title("(a) Decode: lower right is better"); ax[1].set_title("(b) Prefill: all 12 cores fastest")
h, l = ax[0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(0.5, -0.13), fontsize=8.8)
fig.tight_layout(rect=(0, 0.08, 1, 1))
save(fig, "tradeoff.pdf")

# ---------- predictor ----------
pr = json.load(open("pred_results.json"))
meth = ["Linear regression", "Ridge regression", "Random forest", "GBDT", "Always 4 P-core threads", "Always OS default (12 thr)"]
short = ["Linear", "Ridge", "Random forest", "GBDT", "Rule: P-4", "Rule: OS-12"]
fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.0))
for j, ph in enumerate(["decode", "prefill"]):
    for s_, (split, colr, lab) in enumerate([("LOMO", "#1f6fb4", "New model (leave-one-model-out)"), ("LOFO", "#f08c1a", "New family (leave-one-family-out)")]):
        rec = {r["method"]: r for r in pr[f"{split}_{ph}"]}
        vals = [rec[k]["regret"] for k in meth]
        b = ax[j].bar(np.arange(6) + (s_ - 0.5) * 0.4, vals, width=0.4, color=colr, label=lab)
        for bb, v in zip(b, vals):
            ax[j].text(bb.get_x() + bb.get_width() / 2, v + (0.8 if j == 0 else 0.25), f"{v:.1f}", ha="center", fontsize=8, rotation=90)
    ax[j].set_xticks(range(6)); ax[j].set_xticklabels(short, rotation=45, ha="right", fontsize=9.5)
    ax[j].set_ylabel("Extra energy over the best choice (%)"); ax[j].grid(axis="y", alpha=0.3)
ax[0].set_title("(a) Decode: the simple rule is enough"); ax[1].set_title("(b) Prefill: GBDT helps")
ax[0].set_ylim(0, 45); ax[1].set_ylim(0, 15)
h, l = ax[0].get_legend_handles_labels(); fig.legend(h, l, loc="lower center", ncol=2, frameon=False, bbox_to_anchor=(0.5, -0.06), fontsize=9)
fig.tight_layout(rect=(0, 0.06, 1, 1))
save(fig, "predictor.pdf")

# ---------- energy calculation schematic ----------
t = np.arange(0, 60, 0.25); rng = np.random.default_rng(3)
p = np.where(t < 10, 3.6, np.where(t < 14, 6.5, np.where(t < 52, 7.8, np.where(t < 55, 4.2, 3.6)))) + rng.normal(0, 0.18, len(t))
p[(t > 3) & (t < 4)] += 1.2
fig, ax = plt.subplots(figsize=(7.2, 2.7))
ax.step(t, p, where="post", color="#1f6fb4", lw=1.2)
ts, te, floor = 14.5, 51.5, 3.4
ax.fill_between(t, floor, p, where=(t >= ts) & (t <= te), step="post", color="#1f6fb4", alpha=0.25, label="Energy used by the AI model (dynamic energy)")
ax.fill_between(t, 0, floor, where=(t >= ts) & (t <= te), step="post", color="#c7c7c7", alpha=0.7, label="Energy the laptop uses anyway (idle floor × time)")
ax.axhline(floor, color="gray", ls="--", lw=0.9); ax.axvline(ts, color="black", lw=0.7); ax.axvline(te, color="black", lw=0.7)
ax.annotate("", xy=(te, 9.3), xytext=(ts, 9.3), arrowprops=dict(arrowstyle="<->", lw=0.9))
ax.text((ts + te) / 2, 9.55, "test window T (timed by llama.cpp)", ha="center", fontsize=10)
ax.text(5, 5.7, "10 s idle\nmeasurement", ha="center", fontsize=9.5); ax.text(12, 8.4, "model\nloading", ha="center", fontsize=9.5)
ax.text(3.6, 1.5, "background\nburst", fontsize=9, color="#b22222")
ax.set_xlim(0, 60); ax.set_ylim(0, 10.9); ax.set_xlabel("Time (s)"); ax.set_ylabel("Package power (W)")
ax.legend(loc="upper center", frameon=False, bbox_to_anchor=(0.5, -0.22), ncol=1)
save(fig, "energy_calc.pdf")
print("figures ok")
