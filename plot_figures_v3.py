#!/usr/bin/env python3
"""
plot_figures_v3.py -- attribution and cross-calibration figures.

Complements plot_figures_v2.py. Reads
artefacts/reviewer_experiments/cross_calibration_metrics.csv, which is
produced by scripts/analyze_cross_calibration.py, and writes nothing
back to any results directory.

    python plot_figures_v3.py all --metrics artefacts/reviewer_experiments \
                                  --out figures-v3

Figures:
  attribution  -- top-1 and top-3 attribution by scenario. This is the
                  paper's strongest number and appears in no existing
                  figure.
  crosscal     -- per-scenario F1 under scenario-specific vs common-B0
                  calibration, showing the deltas are negligible.
  tradeoff     -- attribution accuracy against alert-level false alarm
                  rate, which is the honest summary of what the detector
                  does well and badly in one panel.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

COL_W, FULL_W = 3.5, 7.16
plt.rcParams.update({
    "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 9,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
    "figure.dpi": 150, "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
    "axes.grid": True, "grid.alpha": 0.3, "grid.linewidth": 0.5,
})

NAVY, RED, GREY = "#1f4e79", "#c0392b", "#7f8c8d"



# Manual label offsets in points, to separate the cluster at high
# attribution and low false-alarm rate. Presentation only.
_LABEL_OFFSETS = {
    "A1": (5, -10), "A2": (-18, -10), "A3": (-8, 6), "A5": (4, 5),
    "A6": (-22, -9), "A7": (5, 4), "A8": (-20, 4), "A9": (6, 3),
}

def _key(name: str) -> tuple:
    """Benign first, then attacks in numerical order."""
    p = name[0]
    try:
        n = int(name[1:].split("_")[0])
    except ValueError:
        n = 999
    return (0 if p == "B" else 1, n, name)



SCENARIO_LABELS = {
    "A1": "A1 Delayed proposal",
    "A2": "A2 Selective propagation",
    "A3": "A3 Spurious timeout",
    "A4": "A4 Coordinated timeout",
    "A5": "A5 VDF speedup",
    "A6": "A6 Equivocation",
    "A7": "A7 Leader starvation",
    "A8": "A8 Composition",
    "A9": "A9 On-off",
    "A10": "A10 Chronic delay",
    "A11": "A11 Measurement-path manipulation",
    "A12": "A12 Partition confound (diagnostic)",
    "B0": "B0 Normal",
    "B1": "B1 Geographic latency",
    "B2": "B2 Jitter",
    "B3": "B3 Crash faults",
}


def _short(name):
    """Current scenario label from a result-directory name."""
    return SCENARIO_LABELS.get(name.split("_")[0], name.replace("_", " "))
def load(metrics_dir: Path) -> list[dict]:
    path = metrics_dir / "cross_calibration_metrics.csv"
    if not path.exists():
        raise SystemExit(
            f"missing {path}\nRun scripts/analyze_cross_calibration.py first.")
    rows = list(csv.DictReader(open(path)))
    return sorted(rows, key=lambda r: _key(r["scenario"]))


def _f(row: dict, field: str) -> float | None:
    v = row.get(field, "")
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------

def fig_attribution(rows: list[dict], out: Path) -> None:
    """Top-1 and top-3 attribution, attack scenarios only.

    Benign scenarios are excluded: with no adversary there is nothing to
    attribute, and a zero bar there would read as a failure rather than
    as the correct absence of a target.
    """
    att = [r for r in rows if r["scenario"].startswith("A")]
    names = [r["scenario"].split("_")[0] for r in att]
    t1 = [_f(r, "crosscal_mean_top1_attribution") or 0.0 for r in att]
    t3 = [_f(r, "crosscal_mean_top3_attribution") or 0.0 for r in att]

    x = range(len(att))
    fig, ax = plt.subplots(figsize=(FULL_W, 2.5))
    ax.bar([i - 0.2 for i in x], t1, 0.4, label="top-1", color=NAVY)
    ax.bar([i + 0.2 for i in x], t3, 0.4, label="top-3", color=GREY)
    ax.set_xticks(list(x))
    ax.set_xticklabels(names, rotation=0, ha="center")
    ax.set_ylabel("Attribution accuracy")
    ax.set_ylim(0, 1.05)
    ax.axhline(0.95, ls=":", lw=0.7, color=RED)
    ax.legend(loc="lower left", ncol=2)
    fig.savefig(out / "fig_attribution.pdf")
    plt.close(fig)
    lo = min(zip(t1, names))
    print(f"  top-1 range {min(t1):.3f}-{max(t1):.3f}; weakest: {lo[1]}")


def fig_crosscal(rows: list[dict], out: Path) -> None:
    """Scenario-specific vs common-B0 calibration."""
    att = [r for r in rows
           if r["scenario"].startswith("A")
           and _f(r, "crosscal_mean_f1") is not None]
    names = [r["scenario"].split("_")[0] for r in att]
    a = [_f(r, "original_mean_f1") for r in att]
    b = [_f(r, "crosscal_mean_f1") for r in att]

    x = range(len(att))
    fig, ax = plt.subplots(figsize=(FULL_W, 2.5))
    ax.bar([i - 0.2 for i in x], a, 0.4, label="scenario-specific calibration",
           color=NAVY)
    ax.bar([i + 0.2 for i in x], b, 0.4, label="common B0 calibration",
           color=RED)
    ax.set_xticks(list(x))
    ax.set_xticklabels(names, rotation=0, ha="center")
    ax.set_ylabel("F1")
    ax.set_ylim(0, 1.05)
    ax.legend(loc="lower left")
    fig.savefig(out / "fig_crosscal.pdf")
    plt.close(fig)
    worst = max(zip((abs(p - q) for p, q in zip(a, b)), names))
    print(f"  max |delta F1| = {worst[0]:.4f} ({worst[1]})")


def fig_tradeoff(rows: list[dict], out: Path) -> None:
    """Attribution against alert-level false alarms.

    The honest one-panel summary: the detector names the right validator
    almost always, but a third of alerts in some scenarios fall outside
    adversary-active rounds.
    """
    att = [r for r in rows
           if r["scenario"].startswith("A")
           and _f(r, "crosscal_mean_far_alert") is not None]
    fig, ax = plt.subplots(figsize=(COL_W, 2.6))
    from collections import defaultdict
    groups = defaultdict(list)
    for r in att:
        far = _f(r, "crosscal_mean_far_alert")
        t1 = _f(r, "crosscal_mean_top1_attribution")
        groups[(round(far, 3), round(t1, 3))].append(
            r["scenario"].split("_")[0])
    for (far, t1), ids in groups.items():
        ids.sort(key=lambda s: int(s[1:]))
        ax.scatter(far, t1, s=26, color=NAVY, zorder=3)
        if len(ids) == 1:
            ax.annotate(ids[0], (far, t1), textcoords="offset points",
                        xytext=_LABEL_OFFSETS.get(ids[0], (5, 5)), fontsize=6)
        else:
            # Coincident points: fan the labels out and draw leader lines
            # so each identifier is individually readable.
            fan = [(-13, 9), (11, 9), (-13, -13), (11, -13)]
            for k, sid in enumerate(ids):
                ax.annotate(sid, (far, t1), textcoords="offset points",
                            xytext=fan[k % len(fan)], fontsize=6,
                            arrowprops=dict(arrowstyle="-", lw=0.35,
                                            color="0.45", shrinkA=0,
                                            shrinkB=2))
    for r in []:
        far = t1 = 0
    ax.set_xlabel("Alert-level false alarm rate")
    ax.set_ylabel("Top-1 attribution accuracy")
    ax.set_xlim(-0.03, 0.45)
    ax.set_ylim(0.6, 1.03)
    fig.savefig(out / "fig_attribution_vs_far.pdf")
    plt.close(fig)
    print(f"  far range {min(_f(r,'crosscal_mean_far_alert') for r in att):.3f}"
          f"-{max(_f(r,'crosscal_mean_far_alert') for r in att):.3f}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("figure", choices=["attribution", "crosscal",
                                      "tradeoff", "all"])
    p.add_argument("--metrics", type=Path,
                   default=Path("artefacts/reviewer_experiments"))
    p.add_argument("--out", type=Path, default=Path("figures-v3"))
    a = p.parse_args()

    a.out.mkdir(parents=True, exist_ok=True)
    rows = load(a.metrics)
    want = ["attribution", "crosscal", "tradeoff"] if a.figure == "all" else [a.figure]
    for f in want:
        print(f"[{f}]")
        {"attribution": fig_attribution,
         "crosscal": fig_crosscal,
         "tradeoff": fig_tradeoff}[f](rows, a.out)
    print(f"\nwrote to {a.out}/")


if __name__ == "__main__":
    main()
