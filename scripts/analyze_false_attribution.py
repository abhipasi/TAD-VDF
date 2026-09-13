"""False-attribution diagnostics — per-validator confusion matrices.

Reviewer concern: A2, A6 and A8 have FAP around 0.35-0.38. Reviewer
wants to know whether false alerts repeatedly target the same honest
validators, whether roles matter (proposal receiver vs bystander), and
what the top-1 investigation precision looks like.

No simulator invocation. Reads alerts.csv from each seed folder.

Usage:
  python scripts/analyze_false_attribution.py \\
      --input-dir results-merged-final \\
      --output-dir artefacts/reviewer_experiments \\
      --scenarios A2_selective_propagation A6_fork_warning A8_mixed \\
      --attack-onset 1500 --attack-end 2500
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


# Perpetrator identities from the frozen YAMLs. Kept explicit so the analysis
# doesn't have to re-parse configs at runtime, and so a reviewer can verify
# the assumptions by grep.
PERPETRATORS = {
    "A1_delayed_proposal": {"v007"},
    "A2_selective_propagation": {"v007"},
    "A3_timeout_triggering": {"v007"},
    "A4_viewchange_coord": {"v005", "v009", "v014"},
    "A5_early_proof": {"v007"},
    "A6_fork_warning": {"v007"},
    "A7_leader_starvation": set(),          # A7 has no perpetrator
    "A8_mixed": {"v007"},
    "A9_onoff": {"v007"},
    "A10_threshold_hugging": {"v007"},
    "A11_log_tampering": {"v007"},
}

DEFAULT_SCENARIOS = ["A2_selective_propagation",
                     "A6_fork_warning",
                     "A8_mixed"]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path,
                   default=Path("artefacts/reviewer_experiments"))
    p.add_argument("--scenarios", nargs="+", default=DEFAULT_SCENARIOS,
                   help="Scenarios to analyse (default: A2, A6, A8).")
    p.add_argument("--attack-onset", type=int, default=1500)
    p.add_argument("--attack-end", type=int, default=2500)
    p.add_argument("--n-rounds", type=int, default=3000)
    p.add_argument("--bootstrap", type=int, default=10000,
                   help="Bootstrap resamples for FAP CI (default 10000).")
    p.add_argument("--seed", type=int, default=42,
                   help="RNG seed for bootstrap reproducibility.")
    return p.parse_args()


def _read_alerts(seed_dir: Path) -> pd.DataFrame:
    p = seed_dir / "alerts.csv"
    if not p.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(p)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def _read_scores(seed_dir: Path) -> pd.DataFrame:
    p = seed_dir / "scores.csv"
    if not p.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(p)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def _consecutive_run_lengths(rounds: list[int]) -> list[int]:
    """Longest runs of consecutive integers in a sorted list."""
    if not rounds:
        return []
    runs = []
    cur = 1
    for i in range(1, len(rounds)):
        if rounds[i] == rounds[i-1] + 1:
            cur += 1
        else:
            runs.append(cur)
            cur = 1
    runs.append(cur)
    return runs


def _bootstrap_ci(vals: list[float], n_resamples: int, rng: np.random.Generator,
                  alpha: float = 0.05) -> tuple[float, float, float]:
    if not vals:
        return (float("nan"), float("nan"), float("nan"))
    arr = np.array(vals, dtype=float)
    if len(arr) == 1:
        v = float(arr[0])
        return (v, v, v)
    means = np.empty(n_resamples)
    for i in range(n_resamples):
        s = rng.choice(arr, size=len(arr), replace=True)
        means[i] = s.mean()
    return (float(arr.mean()),
            float(np.quantile(means, alpha / 2)),
            float(np.quantile(means, 1 - alpha / 2)))


def _per_seed_diagnostics(alerts: pd.DataFrame, perpetrators: set[str],
                          attack_onset: int, attack_end: int,
                          all_validators: list[str] | None) -> dict:
    """Compute a rich set of per-seed diagnostics for one seed."""
    if not len(alerts) or "level" not in alerts.columns:
        return {}
    hc = alerts[alerts["level"].isin(["high", "critical"])]
    if not len(hc):
        return {"n_total_alerts": 0, "n_false_alerts": 0}

    # Restrict to attribution alerts (validator not null); round-level alerts
    # don't attribute a specific validator, so they can't be false-accusations.
    hc = hc[hc["validator"].notna()]
    if not len(hc):
        return {"n_total_alerts": 0, "n_false_alerts": 0}

    # Attack-window alerts only for FAP (the numerator and denominator agree
    # with how the paper defines it).
    in_window = hc[(hc["round"] >= attack_onset) & (hc["round"] < attack_end)]

    n_total = len(in_window)
    false_mask = ~in_window["validator"].isin(perpetrators)
    false_alerts = in_window[false_mask]
    n_false = len(false_alerts)

    # Per-honest-validator statistics
    per_validator = false_alerts.groupby("validator").size()
    max_false = int(per_validator.max()) if len(per_validator) else 0
    mean_false = float(per_validator.mean()) if len(per_validator) else 0.0
    n_honest_alerted = int(len(per_validator))

    # Longest consecutive false-alert run
    longest_run = 0
    for _, sub in false_alerts.groupby("validator"):
        rs = sorted(sub["round"].astype(int).tolist())
        runs = _consecutive_run_lengths(rs)
        if runs:
            longest_run = max(longest_run, max(runs))

    # Top-repeatedly-alerted honest validators
    top_repeat = per_validator.sort_values(ascending=False).head(5).to_dict()

    # Per-seed FAP (fraction of in-window attribution alerts on honest ids)
    fap = n_false / n_total if n_total else 0.0

    return {
        "n_total_alerts_in_window": int(n_total),
        "n_false_alerts": int(n_false),
        "n_false_unique_validator_round_pairs": int(
            false_alerts.groupby(["round", "validator"]).ngroups
        ),
        "n_honest_validators_alerted": n_honest_alerted,
        "max_false_alerts_on_one_honest": max_false,
        "mean_false_alerts_per_alerted_honest": mean_false,
        "longest_consecutive_false_alert_run_rounds": longest_run,
        "top_repeated_honest_validators": top_repeat,
        "per_seed_FAP": fap,
    }


def _top1_investigation_precision(alerts_df: pd.DataFrame,
                                  scores_df: pd.DataFrame,
                                  perpetrators: set[str],
                                  attack_onset: int, attack_end: int) -> float:
    """Precision when only top-1 investigation alerts are considered.

    In each round with at least one high/critical alert, look up the highest
    -scoring validator in scores.csv. Count a hit if that top-1 validator is
    a true perpetrator. Precision = hits / rounds-with-any-alert.
    """
    if not len(alerts_df) or not len(scores_df):
        return 0.0
    alerts_hc = alerts_df[alerts_df["level"].isin(["high", "critical"])]
    alerts_hc = alerts_hc[alerts_hc["validator"].notna()]
    alerts_hc = alerts_hc[(alerts_hc["round"] >= attack_onset) &
                          (alerts_hc["round"] < attack_end)]
    if not len(alerts_hc):
        return 0.0

    alert_rounds = alerts_hc["round"].unique()
    scores_in_window = scores_df[scores_df["round"].isin(alert_rounds)]
    if not len(scores_in_window):
        return 0.0
    # Top-1 per round
    top1 = scores_in_window.sort_values("score", ascending=False) \
                           .groupby("round").head(1)
    hits = top1["validator"].isin(perpetrators).sum()
    return float(hits) / len(alert_rounds)


def _top3_investigation_recall(alerts_df: pd.DataFrame,
                               scores_df: pd.DataFrame,
                               perpetrators: set[str],
                               attack_onset: int, attack_end: int) -> float:
    """Recall of the top-3 investigation set.

    Rounds where at least one perpetrator appears in the top-3 by score,
    over all rounds inside the attack window that had a perpetrator.
    """
    if not len(scores_df) or not perpetrators:
        return 0.0
    scores_in = scores_df[(scores_df["round"] >= attack_onset) &
                          (scores_df["round"] < attack_end)]
    if not len(scores_in):
        return 0.0
    top3_hits = 0
    total = 0
    for r, sub in scores_in.groupby("round"):
        top3 = set(sub.sort_values("score", ascending=False)
                     .head(3)["validator"].tolist())
        total += 1
        if top3 & perpetrators:
            top3_hits += 1
    return top3_hits / max(1, total)


def analyse(args: argparse.Namespace) -> None:
    args.output_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    per_seed_rows: list[dict] = []
    per_validator_rows: list[dict] = []
    summary_rows: list[dict] = []

    for scenario in args.scenarios:
        if scenario not in PERPETRATORS:
            print(f"  skip unknown scenario {scenario}")
            continue
        perpetrators = PERPETRATORS[scenario]
        scen_dir = args.input_dir / scenario
        if not scen_dir.exists():
            print(f"  skip {scenario}: directory not found")
            continue

        seed_faps: list[float] = []
        seed_top1_prec: list[float] = []
        seed_top3_rec: list[float] = []
        agg_max_false = 0
        agg_honest_alert_counts: dict[str, int] = {}

        for seed_dir in sorted(scen_dir.glob("seed_*")):
            seed = seed_dir.name.replace("seed_", "")
            alerts_df = _read_alerts(seed_dir)
            scores_df = _read_scores(seed_dir)

            metrics = _per_seed_diagnostics(
                alerts_df, perpetrators, args.attack_onset, args.attack_end,
                all_validators=None,
            )
            metrics.update({"scenario": scenario, "seed": seed})
            per_seed_rows.append(metrics)

            if metrics:
                seed_faps.append(metrics.get("per_seed_FAP", 0.0))
                agg_max_false = max(agg_max_false,
                                    metrics.get("max_false_alerts_on_one_honest", 0))
                for vid, cnt in metrics.get("top_repeated_honest_validators", {}).items():
                    agg_honest_alert_counts[vid] = \
                        agg_honest_alert_counts.get(vid, 0) + int(cnt)

            if len(alerts_df) and len(scores_df):
                t1 = _top1_investigation_precision(
                    alerts_df, scores_df, perpetrators,
                    args.attack_onset, args.attack_end
                )
                t3 = _top3_investigation_recall(
                    alerts_df, scores_df, perpetrators,
                    args.attack_onset, args.attack_end
                )
                seed_top1_prec.append(t1)
                seed_top3_rec.append(t3)

        # Per-validator confusion summary for this scenario
        for vid, count in sorted(agg_honest_alert_counts.items(),
                                 key=lambda kv: -kv[1]):
            per_validator_rows.append({
                "scenario": scenario,
                "validator": vid,
                "total_false_alerts_across_seeds": count,
                "flagged_as": "honest_falsely_accused",
            })

        # FAP bootstrap CI
        fap_mean, fap_lo, fap_hi = _bootstrap_ci(
            seed_faps, args.bootstrap, rng
        )
        summary_rows.append({
            "scenario": scenario,
            "n_seeds": len(seed_faps),
            "mean_seed_FAP": fap_mean,
            "FAP_95pct_CI_low": fap_lo,
            "FAP_95pct_CI_high": fap_hi,
            "max_false_alerts_on_one_honest_across_seeds": agg_max_false,
            "mean_top1_investigation_precision":
                (float(np.mean(seed_top1_prec)) if seed_top1_prec else float("nan")),
            "mean_top3_investigation_recall":
                (float(np.mean(seed_top3_rec)) if seed_top3_rec else float("nan")),
        })

    if per_seed_rows:
        # top_repeated is a dict — flatten for CSV
        for r in per_seed_rows:
            if "top_repeated_honest_validators" in r:
                r["top_repeated_honest_validators"] = json.dumps(
                    r["top_repeated_honest_validators"]
                )

    per_seed_df = pd.DataFrame(per_seed_rows)
    per_val_df = pd.DataFrame(per_validator_rows)
    summary_df = pd.DataFrame(summary_rows)

    (args.output_dir / "false_attribution_by_seed.csv").parent.mkdir(
        parents=True, exist_ok=True
    )
    per_seed_df.to_csv(
        args.output_dir / "false_attribution_by_seed.csv", index=False
    )
    per_val_df.to_csv(
        args.output_dir / "false_attribution_by_validator.csv", index=False
    )
    summary_df.to_csv(
        args.output_dir / "false_attribution_summary.csv", index=False
    )
    print(f"wrote CSVs to {args.output_dir}")

    _write_summary(args.output_dir, summary_df, per_val_df)


def _write_summary(out: Path, summary: pd.DataFrame,
                   per_val: pd.DataFrame) -> None:
    lines = ["# False-attribution diagnostics", "",
             "Alerts are investigation signals and MUST NOT be used "
             "directly for slashing or automatic punishment. The metrics "
             "below quantify the additional review effort a security "
             "operator would need for each scenario's alert stream.",
             ""]
    if len(summary) == 0:
        lines.append("_No scenario data found._")
    else:
        for _, row in summary.iterrows():
            lines.append(f"## {row['scenario']}")
            lines.append("")
            lines.append(f"- Seeds analysed: {int(row['n_seeds'])}")
            lines.append(f"- Mean per-seed FAP: {row['mean_seed_FAP']:.3f} "
                         f"(95% CI [{row['FAP_95pct_CI_low']:.3f}, "
                         f"{row['FAP_95pct_CI_high']:.3f}])")
            lines.append(f"- Max false alerts on any one honest validator "
                         f"across seeds: "
                         f"{int(row['max_false_alerts_on_one_honest_across_seeds'])}")
            if not pd.isna(row['mean_top1_investigation_precision']):
                lines.append(f"- Top-1 investigation precision (mean over "
                             f"seeds): "
                             f"{row['mean_top1_investigation_precision']:.3f}")
            if not pd.isna(row['mean_top3_investigation_recall']):
                lines.append(f"- Top-3 investigation recall (mean over "
                             f"seeds): "
                             f"{row['mean_top3_investigation_recall']:.3f}")
            # Which honest validators are hit most often? Guard against
            # empty per_val (no false alerts recorded across any seed).
            if len(per_val) and "scenario" in per_val.columns:
                sub = per_val[per_val["scenario"] == row["scenario"]].head(5)
                if len(sub):
                    lines.append(f"- Most-repeatedly-alerted honest validators:")
                    for _, r in sub.iterrows():
                        lines.append(
                            f"  - `{r['validator']}`: "
                            f"{int(r['total_false_alerts_across_seeds'])} "
                            f"false alerts total across seeds"
                        )
            lines.append("")

    (out / "false_attribution_summary.md").write_text("\n".join(lines))
    print(f"wrote {out / 'false_attribution_summary.md'}")


if __name__ == "__main__":
    analyse(parse_args())
