"""Cross-calibration analysis.

Compares metrics from the common-B0 cross-calibration sweep (produced by
run_cross_calibration.py) against the frozen publication results in
results-merged-final.

Outputs three files:
  - cross_calibration_metrics.csv     (per scenario, both runs side-by-side)
  - cross_calibration_deltas.csv      (absolute and relative differences)
  - cross_calibration_summary.md      (human-readable summary)

Usage:
  python scripts/analyze_cross_calibration.py \\
      --original-dir results-merged-final \\
      --crosscal-dir results-cross-calibration \\
      --output-dir artefacts/reviewer_experiments
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd


REPORTED_SCENARIOS = [
    "A1_delayed_proposal", "A2_selective_propagation", "A3_timeout_triggering",
    "A4_viewchange_coord", "A5_early_proof", "A6_fork_warning",
    "A7_leader_starvation", "A8_mixed", "A9_onoff",
    "A10_threshold_hugging", "A11_log_tampering",
    "B0_normal", "B1_geo_latency", "B2_jitter", "B3_crash",
]

METRIC_KEYS = [
    "f1", "precision", "recall", "pr_auc", "far_alert",
    "detection_delay_rounds", "top1_attribution", "top3_attribution",
]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original-dir", type=Path, required=True,
                   help="Path to results-merged-final.")
    p.add_argument("--crosscal-dir", type=Path, required=True,
                   help="Path to results-cross-calibration.")
    p.add_argument("--output-dir", type=Path,
                   default=Path("artefacts/reviewer_experiments"))
    return p.parse_args()


def _load_scenario_metrics(scen_dir: Path) -> dict:
    """Aggregate TAD-VDF metrics across all test seeds for one scenario.

    Returns mean of each metric across seeds; NaN if no data.
    """
    if not scen_dir.exists():
        return {}
    seed_dirs = sorted(scen_dir.glob("seed_*"))
    if not seed_dirs:
        return {}

    all_metrics: dict[str, list[float]] = {k: [] for k in METRIC_KEYS}
    n_alerts_total = 0

    for sd in seed_dirs:
        sp = sd / "summary.json"
        if not sp.exists():
            continue
        try:
            data = json.loads(sp.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        tv = data.get("tad_vdf", {})
        for k in METRIC_KEYS:
            v = tv.get(k)
            if v is not None:
                all_metrics[k].append(float(v))

        # Benign alert count for B configs
        ap = sd / "alerts.csv"
        if ap.exists():
            try:
                df = pd.read_csv(ap)
                if len(df) and "level" in df.columns:
                    hc = df[df["level"].isin(["high", "critical"])]
                    hc = hc[hc["validator"].notna()]
                    n_alerts_total += len(hc)
            except pd.errors.EmptyDataError:
                pass

    result = {"n_seeds": len(seed_dirs),
              "total_attribution_alerts_across_seeds": n_alerts_total}
    for k, vals in all_metrics.items():
        result[f"mean_{k}"] = (
            float(sum(vals) / len(vals)) if vals else float("nan")
        )
    # Compute a coarse FPR proxy for B configs (higher = worse)
    if scen_dir.name.startswith("B"):
        # FPR estimated from total false attribution alerts / (n_validators × n_rounds × n_seeds)
        # This is a rough estimate — exact FPR requires per-seed detail
        est_fpr = n_alerts_total / max(1, 20 * 3000 * len(seed_dirs))
        result["estimated_benign_alert_rate"] = float(est_fpr)
    return result


def analyse(args: argparse.Namespace) -> None:
    args.output_dir.mkdir(parents=True, exist_ok=True)

    rows_metrics = []
    rows_deltas = []

    for scen in REPORTED_SCENARIOS:
        orig = _load_scenario_metrics(args.original_dir / scen)
        cross = _load_scenario_metrics(args.crosscal_dir / scen)
        if not orig and not cross:
            continue

        row = {"scenario": scen}
        for source, met in [("original", orig), ("crosscal", cross)]:
            for k, v in met.items():
                row[f"{source}_{k}"] = v
        rows_metrics.append(row)

        delta = {"scenario": scen}
        for k in METRIC_KEYS:
            o = orig.get(f"mean_{k}")
            c = cross.get(f"mean_{k}")
            if o is None or c is None:
                continue
            if isinstance(o, float) and isinstance(c, float):
                if o != o or c != c:  # NaN
                    continue
                delta[f"delta_{k}"] = c - o
                if abs(o) > 1e-9:
                    delta[f"rel_delta_{k}"] = (c - o) / o
        rows_deltas.append(delta)

    df_m = pd.DataFrame(rows_metrics)
    df_d = pd.DataFrame(rows_deltas)
    df_m.to_csv(args.output_dir / "cross_calibration_metrics.csv", index=False)
    df_d.to_csv(args.output_dir / "cross_calibration_deltas.csv", index=False)
    print(f"wrote CSVs to {args.output_dir}")

    _write_summary(args.output_dir, df_m, df_d)


def _write_summary(out: Path, metrics: pd.DataFrame,
                   deltas: pd.DataFrame) -> None:
    lines = ["# Common-B0 cross-calibration summary", "",
             "This experiment tests whether TAD-VDF's advantage survives "
             "under a single deployment-realistic calibration profile "
             "(B0_normal), rather than the per-scenario calibration used "
             "in the paper's primary results.",
             "",
             "## Interpretation guide",
             "",
             "- Positive `delta_f1` means the common B0 calibration "
             "OUTperforms the scenario-specific bundle in that scenario.",
             "- Negative `delta_f1` means the scenario-specific bundle "
             "captured that scenario better than a universal one would.",
             "- For B0-B3 benign configurations, the primary metric is "
             "`total_attribution_alerts` — it should remain near zero.",
             "",
             "## Per-scenario deltas",
             ""]

    if len(deltas) == 0:
        lines.append("_No matched scenario data found._")
    else:
        header = "| Scenario | Δ F1 | Δ precision | Δ recall | Δ FAR-alert |"
        sep = "| --- | ---:| ---:| ---:| ---:|"
        lines.append(header)
        lines.append(sep)
        for _, r in deltas.iterrows():
            def fmt(k: str) -> str:
                v = r.get(f"delta_{k}")
                return f"{v:+.3f}" if v is not None and v == v else "—"
            lines.append(
                f"| {r['scenario']} | {fmt('f1')} | {fmt('precision')} | "
                f"{fmt('recall')} | {fmt('far_alert')} |"
            )
        lines.append("")

    lines.append("## Benign alert integrity")
    lines.append("")
    lines.append("Under the common B0 bundle, B1-B3 should continue to "
                 "produce zero (or near-zero) attribution alerts. Elevated "
                 "counts here would indicate the bundle is over-fit to the "
                 "specific B0 profile.")
    lines.append("")

    if len(metrics):
        b_configs = [r for _, r in metrics.iterrows()
                     if str(r["scenario"]).startswith("B")]
        if b_configs:
            lines.append(
                "| B config | Original alerts | Cross-cal alerts |"
            )
            lines.append("| --- | ---:| ---:|")
            for r in b_configs:
                orig_al = r.get("original_total_attribution_alerts_across_seeds")
                cross_al = r.get("crosscal_total_attribution_alerts_across_seeds")
                lines.append(
                    f"| {r['scenario']} | "
                    f"{int(orig_al) if orig_al == orig_al else '—'} | "
                    f"{int(cross_al) if cross_al == cross_al else '—'} |"
                )
            lines.append("")

    (out / "cross_calibration_summary.md").write_text("\n".join(lines))
    print(f"wrote {out / 'cross_calibration_summary.md'}")


if __name__ == "__main__":
    analyse(parse_args())
