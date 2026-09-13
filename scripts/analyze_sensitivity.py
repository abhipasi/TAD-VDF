"""Sensitivity analysis — aggregates per-variant per-seed results into
per-variant summary metrics and produces a heatmap.

Usage:
  python scripts/analyze_sensitivity.py \\
      --input results-sensitivity/sensitivity_results.csv \\
      --output-dir artefacts/reviewer_experiments
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True,
                   help="Path to sensitivity_results.csv.")
    p.add_argument("--output-dir", type=Path,
                   default=Path("artefacts/reviewer_experiments"))
    return p.parse_args()


def analyse(args: argparse.Namespace) -> None:
    args.output_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(args.input)

    if not len(df):
        print("Empty input; nothing to do.")
        return

    # Per-variant × scenario summary
    grp = df.groupby(["variant_class", "variant_label", "scenario"])
    summary = grp.agg(
        n_seeds=("seed", "count"),
        mean_f1=("f1", "mean"),
        mean_precision=("precision", "mean"),
        mean_recall=("recall", "mean"),
        mean_far_alert=("far_alert", "mean"),
        mean_detection_delay=("detection_delay_rounds", "mean"),
        mean_top1=("top1_attribution", "mean"),
    ).reset_index()

    summary.to_csv(args.output_dir / "sensitivity_summary.csv", index=False)
    print(f"wrote {args.output_dir / 'sensitivity_summary.csv'}")

    _write_summary(args.output_dir, summary)
    _make_heatmap(args.output_dir, summary)


def _write_summary(out: Path, summary: pd.DataFrame) -> None:
    lines = ["# Compact parameter sensitivity summary", "",
             "Each row is one (variant × scenario) combination averaged "
             "over test seeds. Full seed-level detail is in "
             "`results-sensitivity/sensitivity_results.csv`.",
             ""]

    if not len(summary):
        lines.append("_No variant data found._")
    else:
        for cls, grp in summary.groupby("variant_class"):
            lines.append(f"## {cls}")
            lines.append("")
            lines.append("| Variant | Scenario | Mean F1 | Mean recall | "
                         "Mean FAR | Mean delay | Mean top-1 |")
            lines.append("| --- | --- | ---:| ---:| ---:| ---:| ---:|")
            for _, r in grp.sort_values(["variant_label",
                                          "scenario"]).iterrows():
                delay = r['mean_detection_delay']
                delay_str = (f"{delay:.1f}"
                             if delay is not None and delay == delay else "—")
                lines.append(
                    f"| {r['variant_label']} | {r['scenario']} | "
                    f"{r['mean_f1']:.3f} | {r['mean_recall']:.3f} | "
                    f"{r['mean_far_alert']:.3f} | {delay_str} | "
                    f"{r['mean_top1']:.3f} |"
                )
            lines.append("")

    (out / "sensitivity_summary.md").write_text("\n".join(lines))
    print(f"wrote {out / 'sensitivity_summary.md'}")


def _make_heatmap(out: Path, summary: pd.DataFrame) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
    except ImportError:
        print("matplotlib unavailable; skipping heatmap")
        return

    if not len(summary):
        return

    # Pivot into a variant × scenario grid of mean F1
    pivot = summary.pivot_table(
        index=["variant_class", "variant_label"],
        columns="scenario", values="mean_f1", aggfunc="mean"
    )

    fig, ax = plt.subplots(figsize=(1 + 1.5 * len(pivot.columns),
                                     0.4 * len(pivot) + 1.5))
    im = ax.imshow(pivot.values, cmap="RdYlGn", vmin=0, vmax=1.0,
                    aspect="auto")

    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels(pivot.columns, rotation=30, ha="right", fontsize=8)
    ax.set_yticks(range(len(pivot)))
    ax.set_yticklabels([f"{v[0]} — {v[1]}" for v in pivot.index], fontsize=8)

    for i in range(len(pivot)):
        for j in range(len(pivot.columns)):
            v = pivot.values[i, j]
            if v == v:
                ax.text(j, i, f"{v:.2f}", ha="center", va="center",
                        fontsize=7, color="black" if 0.3 < v < 0.7 else "white")

    ax.set_title("Sensitivity heatmap: mean F1 per (variant × scenario)")
    fig.colorbar(im, ax=ax, shrink=0.7, label="Mean F1")
    fig.tight_layout()
    fig.savefig(out / "sensitivity_heatmap.png", dpi=140)
    plt.close(fig)
    print(f"wrote {out / 'sensitivity_heatmap.png'}")


if __name__ == "__main__":
    analyse(parse_args())
