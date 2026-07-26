#!/usr/bin/env python3
"""
Final TAD-VDF manuscript audit
==============================

Run from the repository root:

    source .venv/bin/activate
    python final_tadvdf_audit.py --root results-merged-final

Outputs are written to:

    results-merged-final/final_manuscript_audit/

This script:
1. Recomputes Holm correction using only the five feature-matched
   attribution baselines.
2. Reports the exact 48/50 significance and complete-separation counts.
3. Creates a compact Table 3 file with F1 confidence intervals.
4. Audits A12 alerts before, during, and after the configured partition.
5. Compares A1 and A10 alert/score/feature files for matching test seeds.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd


FEATURE_BASELINES = [
    "ewma",
    "three_sigma",
    "isolation_forest",
    "ocsvm",
    "view_change_threshold",
]

ATTRIBUTION_SCENARIOS = [
    "A1_delayed_proposal",
    "A2_selective_propagation",
    "A3_timeout_triggering",
    "A4_viewchange_coord",
    "A5_early_proof",
    "A6_fork_warning",
    "A8_mixed",
    "A9_onoff",
    "A10_threshold_hugging",
    "A11_log_tampering",
]

A12_ONSET = 1500
A12_DURATION = 1000


def holm_adjust(p_values: Iterable[float]) -> np.ndarray:
    """Holm-Bonferroni adjusted p-values, preserving input order."""
    p = np.asarray(list(p_values), dtype=float)
    m = len(p)
    order = np.argsort(p)
    ordered = p[order]

    adjusted_ordered = np.empty(m, dtype=float)
    running_max = 0.0

    for rank, value in enumerate(ordered):
        adjusted = (m - rank) * value
        running_max = max(running_max, adjusted)
        adjusted_ordered[rank] = min(running_max, 1.0)

    adjusted = np.empty(m, dtype=float)
    adjusted[order] = adjusted_ordered
    return adjusted


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def find_seed_dirs(root: Path, experiment: str) -> list[Path]:
    base = root / experiment
    if not base.exists():
        return []
    return sorted(
        p for p in base.glob("seed_5*")
        if p.is_dir()
    )


def find_candidate_file(seed_dir: Path, names: list[str]) -> Path | None:
    for name in names:
        candidate = seed_dir / name
        if candidate.exists():
            return candidate

    # Conservative fallback: only exact-ish CSV names.
    lowered = {name.lower() for name in names}
    for path in seed_dir.glob("*.csv"):
        if path.name.lower() in lowered:
            return path
    return None


def compact_numeric_difference(left: Path, right: Path) -> dict:
    result = {
        "left_file": str(left),
        "right_file": str(right),
        "sha256_equal": sha256(left) == sha256(right),
        "rows_equal": None,
        "columns_equal": None,
        "max_abs_numeric_difference": None,
        "n_differing_rows": None,
        "error": "",
    }

    try:
        a = pd.read_csv(left)
        b = pd.read_csv(right)

        result["rows_equal"] = len(a) == len(b)
        result["columns_equal"] = list(a.columns) == list(b.columns)

        if result["rows_equal"] and result["columns_equal"]:
            numeric = [
                c for c in a.columns
                if pd.api.types.is_numeric_dtype(a[c])
                and pd.api.types.is_numeric_dtype(b[c])
            ]

            if numeric:
                av = a[numeric].to_numpy(dtype=float)
                bv = b[numeric].to_numpy(dtype=float)
                difference = np.abs(av - bv)
                finite = difference[np.isfinite(difference)]
                result["max_abs_numeric_difference"] = (
                    float(finite.max()) if finite.size else 0.0
                )

            unequal = ~(
                a.fillna("<NA>").astype(str)
                == b.fillna("<NA>").astype(str)
            ).all(axis=1)
            result["n_differing_rows"] = int(unequal.sum())

    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"

    return result


def audit_significance(root: Path, out: Path) -> dict:
    source = root / "paired_significance.csv"
    if not source.exists():
        raise FileNotFoundError(f"Missing {source}")

    df = pd.read_csv(source)
    required = {
        "experiment_id",
        "detector",
        "p_value_raw",
        "wilcoxon_stat",
        "tad_vdf_mean_f1",
        "baseline_mean_f1",
        "mean_diff",
    }
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"paired_significance.csv missing columns: {sorted(missing)}")

    filtered = df[
        df["experiment_id"].isin(ATTRIBUTION_SCENARIOS)
        & df["detector"].isin(FEATURE_BASELINES)
    ].copy()

    if len(filtered) != 50:
        raise ValueError(
            f"Expected 50 attribution comparisons; found {len(filtered)}"
        )

    filtered["p_value_holm_5"] = np.nan

    for experiment, group in filtered.groupby("experiment_id", sort=False):
        filtered.loc[group.index, "p_value_holm_5"] = holm_adjust(
            group["p_value_raw"]
        )

    filtered["significant_holm_5"] = filtered["p_value_holm_5"] < 0.05

    # The current artefact labels this column cliffs_delta. Preserve the
    # source column, but also copy it under the manuscript's intended name.
    if "cliffs_delta" in filtered.columns:
        filtered["matched_pairs_rank_biserial"] = filtered["cliffs_delta"]

    filtered = filtered.sort_values(["experiment_id", "detector"])
    filtered.to_csv(
        out / "paired_significance_feature_holm5.csv",
        index=False,
    )

    significant = filtered[filtered["significant_holm_5"]]
    complete = filtered[
        np.isclose(filtered["wilcoxon_stat"].astype(float), 120.0)
    ]

    best_rows = []
    for experiment, group in filtered.groupby("experiment_id"):
        # Highest baseline mean F1 is the strongest comparator.
        best = group.sort_values(
            ["baseline_mean_f1", "detector"],
            ascending=[False, True],
        ).iloc[0]

        best_rows.append({
            "experiment_id": experiment,
            "tad_vdf_mean_f1": best["tad_vdf_mean_f1"],
            "best_feature_baseline": best["detector"],
            "baseline_mean_f1": best["baseline_mean_f1"],
            "mean_diff": best["mean_diff"],
            "wilcoxon_stat": best["wilcoxon_stat"],
            "p_value_raw": best["p_value_raw"],
            "p_value_holm_5": best["p_value_holm_5"],
            "significant_holm_5": best["significant_holm_5"],
            "matched_pairs_rank_biserial": best.get(
                "matched_pairs_rank_biserial",
                np.nan,
            ),
        })

    best_df = pd.DataFrame(best_rows).sort_values("experiment_id")
    best_df.to_csv(
        out / "table5_best_feature_baseline_holm5.csv",
        index=False,
    )

    summary = {
        "comparisons": int(len(filtered)),
        "significant": int(filtered["significant_holm_5"].sum()),
        "non_significant": int((~filtered["significant_holm_5"]).sum()),
        "w_equals_120": int(len(complete)),
        "significant_and_w_equals_120": int(
            (
                filtered["significant_holm_5"]
                & np.isclose(filtered["wilcoxon_stat"], 120.0)
            ).sum()
        ),
        "minimum_significant_holm_p": float(
            significant["p_value_holm_5"].min()
        ),
        "maximum_significant_holm_p": float(
            significant["p_value_holm_5"].max()
        ),
    }

    return summary


def make_table3(root: Path, out: Path) -> None:
    source = root / "aggregate_with_ci.csv"
    if not source.exists():
        raise FileNotFoundError(f"Missing {source}")

    df = pd.read_csv(source)

    wanted = [
        "experiment_id",
        "f1_mean",
        "f1_ci_lo",
        "f1_ci_hi",
        "precision_mean",
        "recall_mean",
        "pr_auc_mean",
        "far_alert_mean",
        "round_level_f1_mean",
    ]
    missing = [c for c in wanted if c not in df.columns]
    if missing:
        raise ValueError(f"aggregate_with_ci.csv missing: {missing}")

    order = ATTRIBUTION_SCENARIOS.copy()
    order.insert(6, "A7_leader_starvation")
    order += [
        "A12_partition_confound",
        "B0_normal",
        "B1_geo_latency",
        "B2_jitter",
        "B3_crash",
    ]

    table = df[df["experiment_id"].isin(order)][wanted].copy()
    table["order"] = table["experiment_id"].map(
        {name: i for i, name in enumerate(order)}
    )
    table = table.sort_values("order").drop(columns="order")
    table["f1_95_ci"] = table.apply(
        lambda row: (
            f"[{row['f1_ci_lo']:.3f}, {row['f1_ci_hi']:.3f}]"
        ),
        axis=1,
    )

    columns = [
        "experiment_id",
        "f1_mean",
        "f1_95_ci",
        "precision_mean",
        "recall_mean",
        "pr_auc_mean",
        "far_alert_mean",
        "round_level_f1_mean",
    ]
    table[columns].to_csv(out / "table3_with_f1_ci.csv", index=False)


def audit_a12(root: Path, out: Path) -> dict:
    seed_dirs = find_seed_dirs(root, "A12_partition_confound")
    if not seed_dirs:
        raise FileNotFoundError(
            "No A12 test-seed directories found under "
            f"{root / 'A12_partition_confound'}"
        )

    onset = A12_ONSET
    end = onset + A12_DURATION

    interval_rows = []
    validator_rows = []

    for seed_dir in seed_dirs:
        alerts_file = seed_dir / "alerts.csv"
        if not alerts_file.exists():
            interval_rows.append({
                "seed": seed_dir.name,
                "interval": "error",
                "round_start": "",
                "round_end": "",
                "high_critical_alerts": "",
                "unique_validators": "",
                "unique_rounds": "",
                "first_alert_round": "",
                "last_alert_round": "",
                "error": "alerts.csv missing",
            })
            continue

        alerts = pd.read_csv(alerts_file)
        if "round" not in alerts.columns:
            raise ValueError(f"{alerts_file} has no 'round' column")

        if "level" in alerts.columns:
            alerts = alerts[
                alerts["level"].astype(str).str.lower().isin(
                    ["high", "critical"]
                )
            ].copy()

        intervals = [
            ("pre_partition", 0, onset - 1),
            ("during_partition", onset, end - 1),
            ("post_partition", end, math.inf),
        ]

        for label, low, high in intervals:
            if math.isinf(high):
                subset = alerts[alerts["round"] >= low]
            else:
                subset = alerts[
                    (alerts["round"] >= low)
                    & (alerts["round"] <= high)
                ]

            validators = (
                subset["validator"].dropna().astype(str)
                if "validator" in subset.columns
                else pd.Series(dtype=str)
            )

            interval_rows.append({
                "seed": seed_dir.name,
                "interval": label,
                "round_start": int(low),
                "round_end": "end" if math.isinf(high) else int(high),
                "high_critical_alerts": int(len(subset)),
                "unique_validators": int(validators.nunique()),
                "unique_rounds": int(subset["round"].nunique()),
                "first_alert_round": (
                    int(subset["round"].min()) if len(subset) else ""
                ),
                "last_alert_round": (
                    int(subset["round"].max()) if len(subset) else ""
                ),
                "error": "",
            })

        if "validator" in alerts.columns:
            counts = (
                alerts.dropna(subset=["validator"])
                .groupby("validator")
                .size()
                .sort_values(ascending=False)
            )
            for validator, count in counts.items():
                validator_rows.append({
                    "seed": seed_dir.name,
                    "validator": validator,
                    "alerts": int(count),
                })

    interval_df = pd.DataFrame(interval_rows)
    interval_df.to_csv(out / "a12_interval_audit.csv", index=False)

    if validator_rows:
        pd.DataFrame(validator_rows).to_csv(
            out / "a12_validator_alert_counts.csv",
            index=False,
        )

    valid = interval_df[interval_df["error"] == ""].copy()
    for column in ["high_critical_alerts", "unique_validators", "unique_rounds"]:
        valid[column] = pd.to_numeric(valid[column], errors="coerce")

    grouped = (
        valid.groupby("interval")[
            ["high_critical_alerts", "unique_validators", "unique_rounds"]
        ]
        .mean()
        .reset_index()
    )
    grouped.to_csv(out / "a12_interval_means.csv", index=False)

    pre = valid[valid["interval"] == "pre_partition"]
    pre_total = int(pre["high_critical_alerts"].sum())

    return {
        "test_seeds_audited": int(len(seed_dirs)),
        "pre_partition_alerts_across_all_seeds": pre_total,
        "pre_partition_is_clean": pre_total == 0,
    }


def audit_a1_a10(root: Path, out: Path) -> dict:
    a1_dirs = {
        p.name: p
        for p in find_seed_dirs(root, "A1_delayed_proposal")
    }
    a10_dirs = {
        p.name: p
        for p in find_seed_dirs(root, "A10_threshold_hugging")
    }

    seeds = sorted(set(a1_dirs) & set(a10_dirs))
    if not seeds:
        raise FileNotFoundError("No matching A1/A10 test-seed directories")

    candidate_groups = {
        "alerts": ["alerts.csv"],
        "features": [
            "features.csv",
            "features_per_round.csv",
            "validator_features.csv",
        ],
        "scores": [
            "scores.csv",
            "scores_per_round.csv",
            "validator_scores.csv",
        ],
        "events": [
            "events.csv",
            "event_log.csv",
        ],
        "summary": [
            "summary.json",
            "summary.csv",
        ],
    }

    rows = []

    for seed in seeds:
        left_dir = a1_dirs[seed]
        right_dir = a10_dirs[seed]

        for kind, names in candidate_groups.items():
            left = find_candidate_file(left_dir, names)
            right = find_candidate_file(right_dir, names)

            if left is None or right is None:
                rows.append({
                    "seed": seed,
                    "file_type": kind,
                    "left_file": str(left) if left else "",
                    "right_file": str(right) if right else "",
                    "sha256_equal": "",
                    "rows_equal": "",
                    "columns_equal": "",
                    "max_abs_numeric_difference": "",
                    "n_differing_rows": "",
                    "error": "candidate file missing",
                })
                continue

            if left.suffix.lower() == ".csv":
                result = compact_numeric_difference(left, right)
            else:
                result = {
                    "left_file": str(left),
                    "right_file": str(right),
                    "sha256_equal": sha256(left) == sha256(right),
                    "rows_equal": "",
                    "columns_equal": "",
                    "max_abs_numeric_difference": "",
                    "n_differing_rows": "",
                    "error": "",
                }

            result.update({
                "seed": seed,
                "file_type": kind,
            })
            rows.append(result)

    comparison = pd.DataFrame(rows)
    comparison.to_csv(out / "a1_vs_a10_file_audit.csv", index=False)

    available = comparison[comparison["error"] == ""]
    exact_files = (
        available["sha256_equal"].astype(str).str.lower() == "true"
    )

    return {
        "matching_test_seeds": int(len(seeds)),
        "files_compared": int(len(available)),
        "byte_identical_files": int(exact_files.sum()),
        "all_available_files_byte_identical": bool(
            len(available) > 0 and exact_files.all()
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        default="results-merged-final",
        help="Merged results directory",
    )
    args = parser.parse_args()

    root = Path(args.root).resolve()
    out = root / "final_manuscript_audit"
    out.mkdir(parents=True, exist_ok=True)

    report = {
        "root": str(root),
        "significance": {},
        "a12": {},
        "a1_vs_a10": {},
        "errors": [],
    }

    try:
        report["significance"] = audit_significance(root, out)
    except Exception as exc:
        report["errors"].append(
            f"significance: {type(exc).__name__}: {exc}"
        )

    try:
        make_table3(root, out)
    except Exception as exc:
        report["errors"].append(
            f"table3: {type(exc).__name__}: {exc}"
        )

    try:
        report["a12"] = audit_a12(root, out)
    except Exception as exc:
        report["errors"].append(
            f"a12: {type(exc).__name__}: {exc}"
        )

    try:
        report["a1_vs_a10"] = audit_a1_a10(root, out)
    except Exception as exc:
        report["errors"].append(
            f"a1_vs_a10: {type(exc).__name__}: {exc}"
        )

    (out / "audit_summary.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print(json.dumps(report, indent=2))
    print(f"\nOutputs written to:\n{out}")


if __name__ == "__main__":
    main()
