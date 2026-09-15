#!/usr/bin/env python3
"""
plot_figures_v2.py — publication figures for the TAD-VDF manuscript.

Standalone by design: reads the frozen result directories directly and
writes nothing back to them. It does not import or modify
scripts/plot_figures.py, so the existing figures stay reproducible.

Usage (from the repo root, with .venv active):

    python plot_figures_v2.py timeline    --results results-merged-final
    python plot_figures_v2.py ablation    --sensitivity results-sensitivity
    python plot_figures_v2.py floors      --sensitivity results-sensitivity
    python plot_figures_v2.py benign      --results results-merged-final
    python plot_figures_v2.py f1          --results results-merged-final
    python plot_figures_v2.py all         --results results-merged-final \
                                          --sensitivity results-sensitivity

Output goes to --out (default figures-v2/). Every figure is sized for a
two-column Elsevier layout: 3.5 in wide for single-column, 7.16 in for
full width, 8 pt ticks, vector PDF.

NOTE: the threshold values are read from the calibration bundle where
one is available, and fall back to the documented floors otherwise. They
are never hard-coded silently -- the figure caption should state which
source was used, and the script prints it.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# --- Elsevier two-column geometry -------------------------------------
COL_W, FULL_W = 3.5, 7.16
plt.rcParams.update({
    "font.size": 8,
    "axes.labelsize": 8,
    "axes.titlesize": 9,
    "xtick.labelsize": 7,
    "ytick.labelsize": 7,
    "legend.fontsize": 7,
    "figure.dpi": 150,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.02,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "grid.linewidth": 0.5,
})

FALLBACK_THRESHOLDS = {"suspicious": 0.10, "high": 0.20, "critical": 0.35}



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




_SCEN_LEGEND = {
    "A1_delayed_proposal": "A1 Delayed proposal",
    "A9_onoff": "A9 On-off",
}

def _sid(name):
    """Bare scenario identifier, e.g. 'A6_fork_warning' -> 'A6'."""
    return name.split("_")[0]

def _short(name):
    """Current scenario label from a result-directory name."""
    return SCENARIO_LABELS.get(name.split("_")[0], name.replace("_", " "))

def load_thresholds(results: Path, scenario: str) -> tuple[dict, str]:
    """Prefer the saved calibration bundle; fall back to documented floors."""
    meta = results / scenario / "_calibration_bundle" / "meta.json"
    if meta.exists():
        d = json.load(open(meta))
        t = d.get("tad_vdf_thresholds")
        if t:
            return t, f"calibration bundle ({scenario})"
    return dict(FALLBACK_THRESHOLDS), "documented floors (no bundle found)"


def read_scores(path: Path) -> dict[str, list[tuple[int, float]]]:
    series: dict[str, list[tuple[int, float]]] = defaultdict(list)
    with open(path) as fh:
        for r in csv.DictReader(fh):
            series[r["validator"]].append((int(r["round"]), float(r["score"])))
    for v in series:
        series[v].sort()
    return series


# ---------------------------------------------------------------------
# 1. Score timeline with thresholds drawn  (replaces fig_score_timeline)
# ---------------------------------------------------------------------

def fig_timeline(results: Path, out: Path, scenario: str, seed: str,
                 attacker: str, onset: int, duration: int) -> None:
    scores = read_scores(results / scenario / seed / "scores.csv")
    if not scores:
        sys.exit(f"no scores found for {scenario}/{seed}")
    thr, src = load_thresholds(results, scenario)
    print(f"  thresholds from {src}: {thr}")

    fig, ax = plt.subplots(figsize=(COL_W, 2.4))

    # attack window first, so it sits behind everything
    ax.axvspan(onset, onset + duration, color="0.85", zorder=0,
               label="attack window")

    for vid, pts in sorted(scores.items()):
        if vid == attacker:
            continue
        ax.plot([r for r, _ in pts], [s for _, s in pts],
                color="0.6", lw=0.4, alpha=0.5, zorder=1)
    if attacker in scores:
        pts = scores[attacker]
        ax.plot([r for r, _ in pts], [s for _, s in pts],
                color="#1f4e79", lw=0.9, zorder=3,
                label=f"representative attacker ({attacker})")

    styles = {"suspicious": (":", "#888888"),
              "high": ("--", "#c0392b"),
              "critical": ("-.", "#7d3c98")}
    for name, value in thr.items():
        ls, c = styles.get(name, ("--", "k"))
        ax.axhline(value, ls=ls, lw=0.7, color=c, zorder=2,
                   label=f"{name} = {value:g}")

    # The headline of this figure is the margin, so make it legible.
    peak = max(s for pts in scores.values() for _, s in pts)
    ax.set_ylim(0, max(peak * 1.15, thr.get("high", 0.2) * 1.25))
    ax.set_xlabel("Round")
    ax.set_ylabel("Composite suspicion score")
    ax.legend(loc="upper left", framealpha=0.9, ncol=1)
    fig.savefig(out / "fig_score_timeline_v2.pdf")
    plt.close(fig)
    print(f"  peak score = {peak:.4f};  high threshold = {thr.get('high')};  "
          f"margin = {peak - thr.get('high', 0):.4f}")


# ---------------------------------------------------------------------
# 2. Ablation  (replaces the alert-count "feature importance" figure)
# ---------------------------------------------------------------------

def fig_ablation(sens: Path, out: Path, baseline: dict[str, float]) -> None:
    rows = list(csv.DictReader(open(sens / "sensitivity_results.csv")))
    abl = [r for r in rows if r["variant_class"].startswith("ablate_")]
    if not abl:
        sys.exit("no ablate_* rows in sensitivity_results.csv")

    feats, full, removed = [], [], []
    for r in abl:
        f = r["variant_class"].split("_", 1)[1]
        scen = r["scenario"]
        if scen not in baseline:
            print(f"  WARNING: no baseline F1 for {scen}, skipping {f}")
            continue
        feats.append(f)
        full.append(baseline[scen])
        removed.append(float(r["f1"]))

    x = range(len(feats))
    fig, ax = plt.subplots(figsize=(COL_W, 2.1))
    ax.bar([i - 0.21 for i in x], full, 0.38, label="all features",
           color="#1f4e79")
    ax.bar([i + 0.21 for i in x], removed, 0.38, label="feature removed",
           color="#c0392b", edgecolor="black", linewidth=0.4)
    for i, val in enumerate(removed):
        ax.annotate(f"{val:.3f}", (i + 0.21, val), ha="center", va="bottom",
                    fontsize=6, xytext=(0, 2), textcoords="offset points")
    ax.set_xticks(list(x))
    ax.set_xticklabels([f"−{f}" for f in feats])
    ax.set_ylabel("F1")
    ax.set_ylim(0, 1.05)
    ax.set_ylim(0, 1.0)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01),
              ncol=2, frameon=False)
    fig.savefig(out / "fig_ablation.pdf")
    plt.close(fig)
    for f, a, b in zip(feats, full, removed):
        print(f"  {f}: {a:.4f} -> {b:.4f}  (Delta {b - a:+.4f})")


# ---------------------------------------------------------------------
# 3. Floor sensitivity — the honest disclosure figure
# ---------------------------------------------------------------------

def fig_floors(sens: Path, out: Path) -> None:
    rows = [r for r in csv.DictReader(open(sens / "sensitivity_results.csv"))
            if r["variant_class"] == "floors"]
    if not rows:
        sys.exit("no floors rows in sensitivity_results.csv")

    order = ["floors -20%", "floors default", "floors +20%"]
    by_scen: dict[str, dict[str, float]] = defaultdict(dict)
    for r in rows:
        by_scen[r["scenario"]][r["variant_label"]] = float(r["f1"])

    fig, ax = plt.subplots(figsize=(COL_W, 2.1))
    for scen, d in sorted(by_scen.items()):
        ys = [d.get(lbl) for lbl in order]
        ax.plot(range(len(order)), ys, marker="o", ms=4, lw=1,
                label=_SCEN_LEGEND.get(scen, scen.replace("_", " ")))
    ax.set_xticks(range(len(order)))
    ax.set_xticklabels(["−20%", "default", "+20%"])
    ax.set_xlabel("Threshold floor scaling")
    ax.set_ylabel("F1")
    ax.set_ylim(-0.03, 1.05)
    ax.legend(loc="best")
    fig.savefig(out / "fig_floor_sensitivity.pdf")
    plt.close(fig)
    for scen, d in sorted(by_scen.items()):
        print(f"  {scen}: " + ", ".join(f"{k}={d.get(k)}" for k in order))


# ---------------------------------------------------------------------
# 4. Benign score distribution against the thresholds
# ---------------------------------------------------------------------

def fig_benign(results: Path, out: Path, seed: str) -> None:
    path = results / "B0_normal" / seed / "scores.csv"
    if not path.exists():
        sys.exit(f"missing {path}")
    vals = [float(r["score"]) for r in csv.DictReader(open(path))]
    vals_nz = [v for v in vals if v > 0]
    thr, src = load_thresholds(results, "B0_normal")
    print(f"  thresholds from {src}")

    fig, ax = plt.subplots(figsize=(COL_W, 2.1))
    ax.hist(vals_nz, bins=80, color="#1f4e79", log=True)
    styles = {"suspicious": (":", "#888888"),
              "high": ("--", "#c0392b"),
              "critical": ("-.", "#7d3c98")}
    for name, value in thr.items():
        ls, c = styles.get(name, ("--", "k"))
        ax.axvline(value, ls=ls, lw=0.8, color=c, label=f"{name} = {value:g}")
    ax.set_xlabel("Composite suspicion score (benign run)")
    ax.set_ylabel("Count (log scale)")
    ax.legend(loc="upper right")
    fig.savefig(out / "fig_benign_vs_threshold.pdf")
    plt.close(fig)

    s = sorted(vals)
    n = len(s)
    q = {p: s[min(int(p * n), n - 1)] for p in (0.95, 0.99, 0.999)}
    print(f"  benign n={n} max={s[-1]:.6f} "
          + " ".join(f"q{p}={v:.6f}" for p, v in q.items()))
    print(f"  ratio high_threshold / q0.999 = "
          f"{thr.get('high', 0) / max(q[0.999], 1e-9):.1f}x")


# ---------------------------------------------------------------------
# 5. F1 by scenario — grouped, ordered, error-barred, main detectors only
# ---------------------------------------------------------------------

MAIN_DETECTORS = ["tad_vdf", "ewma", "three_sigma", "isolation_forest", "ocsvm"]
LABELS = {"tad_vdf": "TAD-VDF", "ewma": "EWMA", "three_sigma": "3-sigma",
          "isolation_forest": "Isolation Forest", "ocsvm": "OC-SVM"}


def _scenario_sort_key(name: str) -> tuple:
    """Benign baselines first, then attacks in numerical order."""
    prefix = name[0]
    try:
        num = int(name[1:].split("_")[0])
    except ValueError:
        num = 999
    return (0 if prefix == "B" else 1, num, name)


def fig_f1(results: Path, out: Path, drop: set[str]) -> None:
    path = results / "aggregate_by_detector.csv"
    if not path.exists():
        sys.exit(f"missing {path}")
    rows = list(csv.DictReader(open(path)))

    scen = sorted({r["experiment_id"] for r in rows} - drop,
                  key=_scenario_sort_key)
    data = {(r["experiment_id"], r["detector"]): r for r in rows}

    fig, ax = plt.subplots(figsize=(FULL_W, 2.8))
    n = len(MAIN_DETECTORS)
    width = 0.8 / n
    for i, det in enumerate(MAIN_DETECTORS):
        xs = [j + (i - (n - 1) / 2) * width for j in range(len(scen))]
        ys = [float(data[(s, det)]["f1_mean"]) if (s, det) in data else 0.0
              for s in scen]
        es = [float(data[(s, det)]["f1_std"]) if (s, det) in data else 0.0
              for s in scen]
        ax.bar(xs, ys, width, yerr=es, capsize=1.2,
               error_kw={"lw": 0.5}, label=LABELS.get(det, det))
    n_benign = sum(1 for s in scen if s.startswith("B"))
    if 0 < n_benign < len(scen):
        ax.axvline(n_benign - 0.5, color="0.55", lw=0.7, ls="--", zorder=0)
    ax.set_xticks(range(len(scen)))
    ax.set_xticklabels([_sid(s) for s in scen], rotation=0, ha="center")
    ax.set_ylabel("F1")
    ax.set_ylim(0, 1.0)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01),
              ncol=5, frameon=False)
    fig.savefig(out / "fig_f1_by_scenario_v2.pdf")
    plt.close(fig)
    print(f"  plotted {len(scen)} scenarios x {n} detectors; dropped {sorted(drop)}")


# ---------------------------------------------------------------------

def baseline_f1_map(results: Path) -> dict[str, float]:
    path = results / "aggregate_by_detector.csv"
    if not path.exists():
        return {}
    return {r["experiment_id"]: float(r["f1_mean"])
            for r in csv.DictReader(open(path)) if r["detector"] == "tad_vdf"}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("figure", choices=["timeline", "ablation", "floors",
                                      "benign", "f1", "all"])
    p.add_argument("--results", type=Path, default=Path("results-merged-final"))
    p.add_argument("--sensitivity", type=Path, default=Path("results-sensitivity"))
    p.add_argument("--out", type=Path, default=Path("figures-v2"))
    p.add_argument("--scenario", default="A1_delayed_proposal")
    p.add_argument("--seed", default="seed_5000")
    p.add_argument("--attacker", default="v007")
    p.add_argument("--onset", type=int, default=1500)
    p.add_argument("--duration", type=int, default=1000)
    p.add_argument("--drop", default="A12_partition_confound",
                   help="comma-separated scenarios to exclude from fig_f1")
    a = p.parse_args()

    a.out.mkdir(parents=True, exist_ok=True)
    drop = {s for s in a.drop.split(",") if s}
    want = ["timeline", "ablation", "floors", "benign", "f1"] \
        if a.figure == "all" else [a.figure]

    for fig in want:
        print(f"[{fig}]")
        if fig == "timeline":
            fig_timeline(a.results, a.out, a.scenario, a.seed,
                         a.attacker, a.onset, a.duration)
        elif fig == "ablation":
            fig_ablation(a.sensitivity, a.out, baseline_f1_map(a.results))
        elif fig == "floors":
            fig_floors(a.sensitivity, a.out)
        elif fig == "benign":
            fig_benign(a.results, a.out, a.seed)
        elif fig == "f1":
            fig_f1(a.results, a.out, drop)

    print(f"\nwrote to {a.out}/")


if __name__ == "__main__":
    main()
