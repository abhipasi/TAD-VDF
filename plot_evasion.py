#!/usr/bin/env python3
"""Evasion curve figure. Data from the 2026-09-12 A10 delay sweep."""
import argparse, statistics as st
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

COL_W = 3.5
plt.rcParams.update({
    "font.size": 8, "axes.labelsize": 8, "xtick.labelsize": 7,
    "ytick.labelsize": 7, "legend.fontsize": 7, "figure.dpi": 150,
    "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
    "axes.grid": True, "grid.alpha": 0.3, "grid.linewidth": 0.5,
})
NAVY, RED = "#1f4e79", "#c0392b"
ROUND_TIMEOUT_MS = 3000.0

EVASION = {
    0.001: ([0.000, 0.000, 0.000], [0.834, 0.723, 0.720]),
    0.002: ([0.000, 0.000, 0.000], [0.928, 0.954, 0.843]),
    0.003: ([0.000, 0.000, 0.000], [0.920, 0.948, 0.881]),
    0.005: ([0.000, 0.000, 0.000], [0.917, 0.956, 0.924]),
    0.008: ([0.000, 0.000, 0.000], [0.900, 0.955, 0.901]),
    0.010: ([0.165, 0.101, 0.273, 0.045, 0.472,
             0.122, 0.270, 0.236, 0.002, 0.095],
            [0.962, 0.965, 0.961, 0.961, 0.961,
             0.963, 0.976, 0.963, 0.961, 0.970]),
    0.015: ([0.927, 0.927, 0.927], [0.959, 0.954, 0.935]),
    0.020: ([0.927, 0.927, 0.927], [0.945, 0.952, 0.914]),
}

ap = argparse.ArgumentParser()
ap.add_argument("--out", type=Path, default=Path("figures-v3"))
a = ap.parse_args()
a.out.mkdir(parents=True, exist_ok=True)

fracs = sorted(EVASION)
ms   = [f * ROUND_TIMEOUT_MS for f in fracs]
f1   = [st.mean(EVASION[f][0]) for f in fracs]
apv  = [st.mean(EVASION[f][1]) for f in fracs]
lo   = [min(EVASION[f][0]) for f in fracs]
hi   = [max(EVASION[f][0]) for f in fracs]

fig, ax = plt.subplots(figsize=(COL_W, 2.4))
ax.fill_between(ms, lo, hi, color=NAVY, alpha=0.18, lw=0, label="$F_1$ seed range")
ax.plot(ms, f1, marker="o", ms=4, lw=1.2, color=NAVY, label="$F_1$")
ax.plot(ms, apv, marker="s", ms=3.5, lw=1.0, ls="--", color=RED,
        label="average precision")
ax.set_xscale("log")
ax.set_xticks(ms)
ax.set_xticklabels([f"{m:g}" for m in ms])
ax.minorticks_off()
ax.set_xlabel("Added proposal delay (ms, log scale)")
ax.set_ylabel("Score")
ax.set_ylim(-0.05, 1.05)
ax.legend(loc="center left", framealpha=0.9)
fig.savefig(a.out / "fig_evasion_curve.pdf")
knee = EVASION[0.010][0]
print(f"wrote {a.out}/fig_evasion_curve.pdf")
print(f"30 ms, n={len(knee)}: F1 mean={st.mean(knee):.4f} "
      f"sd={st.stdev(knee):.4f} range={min(knee):.3f}-{max(knee):.3f}")
