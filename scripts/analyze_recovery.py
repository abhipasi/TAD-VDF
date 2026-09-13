"""Recovery analysis — post-attack alert persistence.

Reviewer concern: some scenarios continue producing high/critical alerts
more than 499 rounds after the attack ends.

Reads alerts.csv and scores.csv from each seed folder under
--input-dir and reports recovery metrics per scenario.

No simulator invocation, no new events. Operates entirely on frozen
publication artefacts.

Usage:
  python scripts/analyze_recovery.py \\
      --input-dir results-merged-final \\
      --output-dir artefacts/reviewer_experiments \\
      --attack-end 2500 \\
      --n-rounds 3000
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd


# The scenarios required by the workstream. Special emphasis on A2, A6, A7, A8
# (which the reviewer flagged); A1, A3-A5, A9-A11 are also analysed for
# completeness.
REPORTED_SCENARIOS = [
    "A1_delayed_proposal",
    "A2_selective_propagation",
    "A3_timeout_triggering",
    "A4_viewchange_coord",
    "A5_early_proof",
    "A6_fork_warning",
    "A7_leader_starvation",
    "A8_mixed",
    "A9_onoff",
    "A10_threshold_hugging",
    "A11_log_tampering",
]
EMPHASIS_SCENARIOS = ["A2_selective_propagation", "A6_fork_warning",
                      "A7_leader_starvation", "A8_mixed"]

# Thresholds match the frozen bundle. If your bundle differs, override with
# --thresholds suspicious:high:critical.
DEFAULT_THRESHOLDS = {"suspicious": 0.10, "high": 0.20, "critical": 0.35}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input-dir", type=Path, required=True,
                   help="Path to results-merged-final (or a copy).")
    p.add_argument("--output-dir", type=Path,
                   default=Path("artefacts/reviewer_experiments"),
                   help="Where to write per-seed and per-scenario CSVs.")
    p.add_argument("--attack-end", type=int, default=2500,
                   help="Round at which the attack window ends "
                        "(onset + duration).")
    p.add_argument("--n-rounds", type=int, default=3000,
                   help="Total rounds per experiment.")
    p.add_argument("--thresholds", type=str, default=None,
                   help="Override thresholds as susp:high:crit "
                        "(e.g. 0.10:0.20:0.35).")
    p.add_argument("--plot", action="store_true",
                   help="Also produce recovery timeline PNGs for emphasis "
                        "scenarios (A2, A6, A7, A8). Requires matplotlib.")
    return p.parse_args()


def load_thresholds(spec: str | None) -> dict[str, float]:
    if not spec:
        return DEFAULT_THRESHOLDS.copy()
    parts = spec.split(":")
    if len(parts) != 3:
        raise ValueError("--thresholds must be susp:high:crit")
    return {"suspicious": float(parts[0]),
            "high": float(parts[1]),
            "critical": float(parts[2])}


def _read_alerts(seed_dir: Path) -> pd.DataFrame:
    p = seed_dir / "alerts.csv"
    if not p.exists():
        return pd.DataFrame(columns=["round", "level", "validator",
                                     "score", "attack_type", "dominant"])
    try:
        df = pd.read_csv(p)
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=["round", "level", "validator",
                                     "score", "attack_type", "dominant"])
    return df


def _read_scores(seed_dir: Path) -> pd.DataFrame | None:
    p = seed_dir / "scores.csv"
    if not p.exists():
        return None
    try:
        df = pd.read_csv(p)
    except pd.errors.EmptyDataError:
        return None
    return df


def _recovery_for_seed(
    alerts: pd.DataFrame,
    scores: pd.DataFrame | None,
    attack_end: int,
    n_rounds: int,
    thresholds: dict[str, float],
) -> dict:
    """Compute recovery metrics for one seed.

    Recovery time is defined as: number of rounds after attack_end until
    every honest validator's score stays below the suspicious threshold
    for the remainder of the experiment (or until n_rounds if this never
    happens — in which case we mark it censored).
    """
    hc = alerts[alerts["level"].isin(["high", "critical"])] if len(alerts) else alerts

    # Post-window alert counts
    post_alerts = hc[hc["round"] >= attack_end] if len(hc) else hc
    post_alert_records = len(post_alerts)
    post_unique_pairs = 0
    if len(post_alerts):
        post_unique_pairs = post_alerts.groupby(
            ["round", "validator"]).ngroups

    latest_hc_round = (int(hc["round"].max()) if len(hc) else None)

    # Number of validators still alerting at the final round
    validators_alerting_final = 0
    if len(hc):
        final_rounds = hc[hc["round"] >= n_rounds - 10]
        if len(final_rounds):
            validators_alerting_final = final_rounds["validator"].nunique()

    # Score at attack termination and max post-window score
    score_at_end = None
    max_post_score = None
    first_below_critical = None
    first_below_high = None
    first_below_suspicious = None
    recovery_time = None
    censored = False
    every_validator_recovered = None

    if scores is not None and len(scores):
        # Score at attack termination round
        at_end = scores[scores["round"] == attack_end]
        if len(at_end):
            score_at_end = float(at_end["score"].max())

        # Max score post-window
        post_scores = scores[scores["round"] >= attack_end]
        if len(post_scores):
            max_post_score = float(post_scores["score"].max())

        # For per-threshold first-round-below: examine the max score per round
        # across all validators. The system as a whole "recovers" when the max
        # per-round score falls and stays below a threshold.
        max_by_round = scores.groupby("round")["score"].max().sort_index()

        for r in sorted(max_by_round.index):
            if r < attack_end:
                continue
            s = max_by_round.loc[r]
            if first_below_critical is None and s < thresholds["critical"]:
                first_below_critical = int(r)
            if first_below_high is None and s < thresholds["high"]:
                first_below_high = int(r)
            if first_below_suspicious is None and s < thresholds["suspicious"]:
                first_below_suspicious = int(r)
                # Check whether it stays below for the remainder
                post = max_by_round.loc[r:]
                if (post < thresholds["suspicious"]).all():
                    recovery_time = int(r) - attack_end
                    every_validator_recovered = True
                    break

        if recovery_time is None:
            # Did not observe recovery within observation horizon
            censored = True
            every_validator_recovered = False

    return {
        "attack_end": attack_end,
        "score_at_attack_end": score_at_end,
        "max_post_window_score": max_post_score,
        "first_round_below_critical": first_below_critical,
        "first_round_below_high": first_below_high,
        "first_round_below_suspicious": first_below_suspicious,
        "latest_high_critical_alert_round": latest_hc_round,
        "post_window_alert_records": post_alert_records,
        "post_window_unique_validator_round_alerts": post_unique_pairs,
        "validators_alerting_at_final_round": validators_alerting_final,
        "every_validator_recovered": every_validator_recovered,
        "recovery_time_rounds": recovery_time,
        "censored": censored,
    }


def analyse(args: argparse.Namespace) -> None:
    thresholds = load_thresholds(args.thresholds)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    per_seed_rows: list[dict] = []

    for scenario in REPORTED_SCENARIOS:
        scen_dir = args.input_dir / scenario
        if not scen_dir.exists():
            print(f"  skip {scenario}: directory not found")
            continue
        for seed_dir in sorted(scen_dir.glob("seed_*")):
            seed = seed_dir.name.replace("seed_", "")
            alerts = _read_alerts(seed_dir)
            scores = _read_scores(seed_dir)
            metrics = _recovery_for_seed(
                alerts, scores, args.attack_end, args.n_rounds, thresholds
            )
            metrics.update({"scenario": scenario, "seed": seed})
            per_seed_rows.append(metrics)

    per_seed = pd.DataFrame(per_seed_rows)
    per_seed_path = args.output_dir / "recovery_by_seed.csv"
    per_seed.to_csv(per_seed_path, index=False)
    print(f"wrote {per_seed_path}")

    # Per-scenario aggregate. Do NOT invent a recovery time for censored rows;
    # count them separately.
    if len(per_seed):
        agg_rows = []
        for scenario, sub in per_seed.groupby("scenario"):
            n_seeds = len(sub)
            n_censored = int(sub["censored"].sum())
            observed = sub[sub["censored"] == False]
            mean_recovery = (float(observed["recovery_time_rounds"].mean())
                             if len(observed) else None)
            max_recovery = (int(observed["recovery_time_rounds"].max())
                            if len(observed) else None)
            mean_max_post = float(sub["max_post_window_score"].mean()) \
                if sub["max_post_window_score"].notna().any() else None
            mean_post_alerts = float(sub["post_window_alert_records"].mean())
            mean_latest_alert = float(
                sub["latest_high_critical_alert_round"].mean()
            ) if sub["latest_high_critical_alert_round"].notna().any() else None
            agg_rows.append({
                "scenario": scenario,
                "n_seeds": n_seeds,
                "n_seeds_censored": n_censored,
                "mean_recovery_time_rounds_uncensored": mean_recovery,
                "max_recovery_time_rounds_uncensored": max_recovery,
                "mean_max_post_window_score": mean_max_post,
                "mean_post_window_alert_records": mean_post_alerts,
                "mean_latest_high_critical_alert_round": mean_latest_alert,
                "note": (">499 rounds; not recovered within observation horizon"
                         if n_censored == n_seeds else None),
            })
        agg = pd.DataFrame(agg_rows)
        agg_path = args.output_dir / "recovery_by_scenario.csv"
        agg.to_csv(agg_path, index=False)
        print(f"wrote {agg_path}")

    # Write the summary markdown
    _write_summary(args.output_dir, per_seed, thresholds, args.attack_end)

    # Optional plots
    if args.plot:
        try:
            _make_timeline_plots(args.input_dir, args.output_dir,
                                 EMPHASIS_SCENARIOS,
                                 args.attack_end, args.n_rounds, thresholds)
        except ImportError:
            print("matplotlib not available; skipping plots")


def _write_summary(out: Path, per_seed: pd.DataFrame,
                   thresholds: dict[str, float], attack_end: int) -> None:
    lines: list[str] = []
    lines.append("# Recovery analysis summary")
    lines.append("")
    lines.append(f"Attack window ends at round {attack_end}.")
    lines.append("Recovery time is defined as the number of rounds "
                 "after the attack window ends until the maximum per-round "
                 "score across all validators first falls below the "
                 f"suspicious threshold ({thresholds['suspicious']}) and "
                 "stays below it for the remainder of the experiment.")
    lines.append("")
    lines.append("Where recovery is not observed before the end of the "
                 "experiment (round 3000), the scenario is marked "
                 "**censored** and the recovery time is reported as "
                 "`>499 rounds; not recovered within the observation horizon`.")
    lines.append("")

    if len(per_seed) == 0:
        lines.append("_No seed data found._")
    else:
        for scenario, sub in per_seed.groupby("scenario"):
            n = len(sub)
            n_cens = int(sub["censored"].sum())
            lines.append(f"## {scenario}")
            lines.append("")
            lines.append(f"- Seeds analysed: {n}")
            lines.append(f"- Seeds censored: {n_cens}")
            if sub["max_post_window_score"].notna().any():
                mps = float(sub["max_post_window_score"].mean())
                lines.append(f"- Mean maximum post-window score: {mps:.4f}")
            if sub["post_window_alert_records"].notna().any():
                lines.append(f"- Mean post-window high/critical alert count: "
                             f"{float(sub['post_window_alert_records'].mean()):.1f}")
            observed = sub[sub["censored"] == False]
            if len(observed):
                lines.append(f"- Mean recovery time (uncensored seeds): "
                             f"{float(observed['recovery_time_rounds'].mean()):.1f} rounds")
            else:
                lines.append("- All seeds censored; no recovery time reported.")
            lines.append("")

    (out / "recovery_summary.md").write_text("\n".join(lines))
    print(f"wrote {out / 'recovery_summary.md'}")


def _make_timeline_plots(input_dir: Path, output_dir: Path,
                         scenarios: list[str], attack_end: int, n_rounds: int,
                         thresholds: dict[str, float]) -> None:
    """Recovery timeline PNG per emphasis scenario.

    Shows attacker score (max over attack-target validators) and highest
    honest-validator score across the whole run, with attack window
    boundaries and the three thresholds. Uses seed_5000 by default; if
    that's missing, uses the first available seed.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ATTACKERS_BY_SCEN = {
        "A2_selective_propagation": {"v007"},
        "A6_fork_warning": {"v007"},
        "A7_leader_starvation": set(),  # A7 has no perpetrator
        "A8_mixed": {"v007"},
    }

    for scenario in scenarios:
        scen_dir = input_dir / scenario
        if not scen_dir.exists():
            continue
        seed_dirs = sorted(scen_dir.glob("seed_*"))
        if not seed_dirs:
            continue
        picked = None
        for sd in seed_dirs:
            if sd.name == "seed_5000":
                picked = sd
                break
        picked = picked or seed_dirs[0]

        scores = _read_scores(picked)
        if scores is None or len(scores) == 0:
            continue

        attackers = ATTACKERS_BY_SCEN.get(scenario, set())
        if attackers:
            att_scores = scores[scores["validator"].isin(attackers)]
            att_max = att_scores.groupby("round")["score"].max()
        else:
            att_max = None

        honest_scores = scores[~scores["validator"].isin(attackers)] \
            if attackers else scores
        hon_max = honest_scores.groupby("round")["score"].max()

        fig, ax = plt.subplots(figsize=(9, 4.5))
        if att_max is not None:
            ax.plot(att_max.index, att_max.values, color="tab:red",
                    linewidth=1.2, label="Attacker (max)")
        ax.plot(hon_max.index, hon_max.values, color="tab:blue",
                linewidth=1.0, alpha=0.7, label="Highest honest")

        ax.axhline(thresholds["suspicious"], color="grey", linestyle=":",
                   linewidth=0.8, label=f"Suspicious {thresholds['suspicious']}")
        ax.axhline(thresholds["high"], color="orange", linestyle=":",
                   linewidth=0.8, label=f"High {thresholds['high']}")
        ax.axhline(thresholds["critical"], color="firebrick", linestyle=":",
                   linewidth=0.8, label=f"Critical {thresholds['critical']}")

        ax.axvline(1500, color="green", linestyle="--", linewidth=0.6,
                   alpha=0.6)
        ax.axvline(attack_end, color="green", linestyle="--", linewidth=0.6,
                   alpha=0.6)
        ax.text(1500, 1.02, "attack start", color="green", fontsize=8,
                ha="center", transform=ax.get_xaxis_transform())
        ax.text(attack_end, 1.02, "attack end", color="green", fontsize=8,
                ha="center", transform=ax.get_xaxis_transform())

        ax.set_xlim(0, n_rounds)
        ax.set_ylim(0, 1.0)
        ax.set_xlabel("Round")
        ax.set_ylabel("Composite score")
        ax.set_title(f"Recovery timeline — {scenario} ({picked.name})")
        ax.legend(loc="upper right", fontsize=8)
        ax.grid(alpha=0.3, linestyle="--")

        out_png = output_dir / f"recovery_timeline_{scenario.split('_')[0]}.png"
        fig.tight_layout()
        fig.savefig(out_png, dpi=140)
        plt.close(fig)
        print(f"wrote {out_png}")


if __name__ == "__main__":
    analyse(parse_args())
