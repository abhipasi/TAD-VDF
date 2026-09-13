"""Statistical reproducibility export.

Reviewer concern: 48 comparisons show W = 120 and rank-biserial = 1.00.
The paper needs to make explicit exactly which Wilcoxon variant was
used, the SciPy version, and the correction family membership.

This script:

  1. Extracts per-seed TAD-VDF F1 and per-baseline per-seed F1 from
     summary.json files under --input-dir.
  2. Recomputes paired Wilcoxon signed-rank tests using the exact set of
     scipy.stats.wilcoxon arguments the paper claims, and writes them
     into paired_significance_verified.csv.
  3. Applies Holm-Bonferroni correction across the 5-baseline
     feature-matched family within each scenario.
  4. Writes a Markdown statistical_method.md that names the SciPy version
     used at analysis time.
  5. Optionally produces F1 box plots per scenario.

Feature-matched attribution family (statistical family = 5):
  ewma, three_sigma, isolation_forest, ocsvm, view_change_threshold

Raw-observation baselines are kept in a separate family and analysed
only on round-level F1.

Usage:
  python scripts/export_seed_level_statistics.py \\
      --input-dir results-merged-final \\
      --output-dir artefacts/reviewer_experiments \\
      --plot
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
import scipy


FEATURE_MATCHED = [
    "ewma", "three_sigma", "isolation_forest", "ocsvm", "view_change_threshold",
]
RAW_OBSERVATION = [
    "ewma_raw", "three_sigma_raw", "isolation_forest_raw",
    "ocsvm_raw", "view_change_raw",
]

PERPETRATOR_SCENARIOS = [
    "A1_delayed_proposal", "A2_selective_propagation", "A3_timeout_triggering",
    "A4_viewchange_coord", "A5_early_proof", "A6_fork_warning",
    "A8_mixed", "A9_onoff", "A10_threshold_hugging", "A11_log_tampering",
]  # A7 excluded (victim scenario), A12 excluded (exploratory)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path,
                   default=Path("artefacts/reviewer_experiments"))
    p.add_argument("--alternative", choices=["greater", "two-sided"],
                   default="two-sided",
                   help="Wilcoxon alternative (default two-sided).")
    p.add_argument("--zero-method", choices=["wilcox", "pratt", "zsplit"],
                   default="wilcox",
                   help="Zero-difference handling (default wilcox).")
    p.add_argument("--method", choices=["auto", "exact", "approx"],
                   default="auto",
                   help="Wilcoxon method (default auto).")
    p.add_argument("--plot", action="store_true",
                   help="Also produce F1 boxplots per scenario.")
    return p.parse_args()


def _load_seed_f1(input_dir: Path,
                  scenarios: list[str]) -> pd.DataFrame:
    """Extract per-seed F1 per scenario per detector.

    Returns rows: scenario, seed, detector, f1
    """
    rows: list[dict] = []
    for scen in scenarios:
        scen_dir = input_dir / scen
        if not scen_dir.exists():
            continue
        for seed_dir in sorted(scen_dir.glob("seed_*")):
            summary_path = seed_dir / "summary.json"
            if not summary_path.exists():
                continue
            try:
                data = json.loads(summary_path.read_text())
            except (json.JSONDecodeError, OSError):
                continue

            seed = int(seed_dir.name.replace("seed_", ""))
            tv = data.get("tad_vdf", {})
            rows.append({
                "scenario": scen, "seed": seed,
                "detector": "tad_vdf",
                "f1": float(tv.get("f1", 0.0)),
                "round_level_f1": float(tv.get("round_level_f1", 0.0)),
            })
            for bname, bmet in data.get("baselines", {}).items():
                rows.append({
                    "scenario": scen, "seed": seed, "detector": bname,
                    "f1": float(bmet.get("f1", 0.0)),
                    "round_level_f1": float(bmet.get("round_level_f1", 0.0)),
                })
    return pd.DataFrame(rows)


def _matched_pairs_rank_biserial(x: np.ndarray, y: np.ndarray) -> float:
    """Matched-pairs rank-biserial correlation.

    r_rb = (W_pos - W_neg) / (W_pos + W_neg)

    Where W_pos = sum of ranks of positive |d_i|, W_neg = sum of ranks
    of negative |d_i|. Ranks are over |d_i| for non-zero differences.
    Zero differences are dropped (matches zero_method="wilcox").
    """
    d = x - y
    d = d[d != 0]
    if len(d) == 0:
        return 0.0
    abs_d = np.abs(d)
    ranks = stats.rankdata(abs_d)
    w_pos = float(ranks[d > 0].sum())
    w_neg = float(ranks[d < 0].sum())
    total = w_pos + w_neg
    if total == 0:
        return 0.0
    return (w_pos - w_neg) / total


def _wilcoxon_paired(x: np.ndarray, y: np.ndarray,
                     alternative: str, zero_method: str,
                     method: str) -> tuple[float, float]:
    """Paired Wilcoxon signed-rank test wrapper.

    Returns (W_pos, p) where:
      - W_pos is the sum of ranks of positive differences (what the
        manuscript reports as "W = 120" under complete rank separation
        for n = 15 paired seeds).
      - p is the p-value under the requested alternative.

    Note: scipy.stats.wilcoxon(x, y, alternative='two-sided').statistic
    returns min(W_pos, W_neg), NOT W_pos. We compute W_pos separately
    from the ranks so that the reported statistic matches the paper.

    Handles the identical-x-and-y edge case (all differences zero) where
    scipy.wilcoxon raises. In that case we report W = 0, p = 1.0.
    """
    d = x - y
    d_nz = d[d != 0]
    if len(d_nz) == 0:
        return (0.0, 1.0)
    ranks = stats.rankdata(np.abs(d_nz))
    w_pos = float(ranks[d_nz > 0].sum())
    try:
        res = stats.wilcoxon(x, y, alternative=alternative,
                             zero_method=zero_method, method=method)
        return (w_pos, float(res.pvalue))
    except ValueError:
        return (w_pos, 1.0)


def _holm(pvals: list[float]) -> list[float]:
    """Holm-Bonferroni step-down correction.

    Standard method: sort ascending, apply factors (n, n-1, ..., 1),
    enforce monotonicity, unsort back to original order.
    """
    if not pvals:
        return []
    n = len(pvals)
    idx = sorted(range(n), key=lambda i: pvals[i])
    adjusted = [0.0] * n
    prev = 0.0
    for k, i in enumerate(idx):
        cand = pvals[i] * (n - k)
        prev = max(prev, cand)
        adjusted[i] = min(1.0, prev)
    return adjusted


def analyse(args: argparse.Namespace) -> None:
    args.output_dir.mkdir(parents=True, exist_ok=True)

    seed_f1 = _load_seed_f1(args.input_dir, PERPETRATOR_SCENARIOS)
    seed_f1.to_csv(args.output_dir / "seed_level_f1.csv", index=False)
    print(f"wrote {args.output_dir / 'seed_level_f1.csv'}")

    if len(seed_f1) == 0:
        print("No seed data; skipping paired significance")
        _write_method_doc(args, args.output_dir, has_data=False)
        return

    # For each scenario, run one Wilcoxon per feature-matched baseline
    # against TAD-VDF, then apply Holm across the 5-baseline family.
    rows = []
    for scenario in PERPETRATOR_SCENARIOS:
        sub = seed_f1[seed_f1["scenario"] == scenario]
        if not len(sub):
            continue
        # Build wide table: seed × detector
        wide = sub.pivot_table(index="seed", columns="detector",
                                values="f1", aggfunc="first")
        if "tad_vdf" not in wide.columns:
            continue

        tv = wide["tad_vdf"].to_numpy(dtype=float)
        raws = []
        for base in FEATURE_MATCHED:
            if base not in wide.columns:
                continue
            b = wide[base].to_numpy(dtype=float)
            w, p = _wilcoxon_paired(
                tv, b, alternative=args.alternative,
                zero_method=args.zero_method, method=args.method
            )
            rrb = _matched_pairs_rank_biserial(tv, b)
            raws.append({
                "scenario": scenario, "family": "feature_matched",
                "baseline": base, "n_seeds": int(len(tv)),
                "tad_mean_f1": float(np.mean(tv)),
                "baseline_mean_f1": float(np.mean(b)),
                "mean_diff": float(np.mean(tv - b)),
                "wilcoxon_stat": w, "p_raw": p,
                "rank_biserial": rrb,
                "wilcoxon_alternative": args.alternative,
                "wilcoxon_zero_method": args.zero_method,
                "wilcoxon_method": args.method,
            })
        # Holm across the 5-baseline family within scenario
        pvals = [r["p_raw"] for r in raws]
        adjusted = _holm(pvals)
        for r, adj in zip(raws, adjusted):
            r["p_holm"] = adj
            r["significant_at_0.05"] = bool(adj < 0.05)
        rows.extend(raws)

    if rows:
        df = pd.DataFrame(rows)
        df.to_csv(
            args.output_dir / "paired_significance_verified.csv", index=False
        )
        print(f"wrote {args.output_dir / 'paired_significance_verified.csv'}")

        # Range of adjusted p-values in significant wins
        sig = df[df["significant_at_0.05"] & (df["mean_diff"] > 0)]
        print(f"significant wins: {len(sig)}/{len(df)}")
        if len(sig):
            print(f"p_holm range for wins: "
                  f"[{sig['p_holm'].min():.2e}, {sig['p_holm'].max():.2e}]")

    if args.plot:
        _make_boxplots(seed_f1, args.output_dir)

    _write_method_doc(args, args.output_dir, has_data=True)


def _make_boxplots(seed_f1: pd.DataFrame, output_dir: Path) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib unavailable; skipping boxplots")
        return

    scenarios = [s for s in PERPETRATOR_SCENARIOS
                 if s in seed_f1["scenario"].unique()]
    if not scenarios:
        return

    n = len(scenarios)
    ncols = 2
    nrows = (n + ncols - 1) // ncols
    fig, axes = plt.subplots(nrows, ncols, figsize=(11, 3 * nrows),
                              squeeze=False)
    axes = axes.flatten()

    detectors_order = ["tad_vdf"] + FEATURE_MATCHED

    for i, scen in enumerate(scenarios):
        ax = axes[i]
        sub = seed_f1[seed_f1["scenario"] == scen]
        data = []
        labels = []
        for det in detectors_order:
            vals = sub[sub["detector"] == det]["f1"].dropna().to_numpy()
            if len(vals):
                data.append(vals)
                labels.append(det.replace("_", "-"))
        if data:
            ax.boxplot(data, tick_labels=labels, widths=0.6)
        ax.set_title(scen.replace("_", " "))
        ax.set_ylabel("F1")
        ax.set_ylim(0, 1.0)
        ax.tick_params(axis="x", rotation=30, labelsize=8)
        ax.grid(axis="y", alpha=0.3, linestyle="--")

    for j in range(len(scenarios), len(axes)):
        axes[j].set_visible(False)

    fig.tight_layout()
    fig.savefig(output_dir / "f1_boxplots.png", dpi=140)
    plt.close(fig)
    print(f"wrote {output_dir / 'f1_boxplots.png'}")


def _write_method_doc(args: argparse.Namespace, out: Path,
                      has_data: bool) -> None:
    lines = [
        "# Statistical method — reproducibility notes",
        "",
        "## Software versions used to produce this analysis",
        "",
        f"- Python: `{sys.version.split()[0]}`",
        f"- SciPy: `{scipy.__version__}`",
        f"- NumPy: `{np.__version__}`",
        f"- pandas: `{pd.__version__}`",
        f"- Platform: `{platform.platform()}`",
        "",
        "## Wilcoxon signed-rank test",
        "",
        f"- Test: `scipy.stats.wilcoxon(x, y, "
        f"alternative='{args.alternative}', "
        f"zero_method='{args.zero_method}', "
        f"method='{args.method}')`",
        f"- Alternative: `{args.alternative}` — "
        f"{'paired difference is nonzero' if args.alternative == 'two-sided' else 'x is stochastically larger than y'}.",
        f"- Zero-difference handling: `{args.zero_method}` — "
        + {"wilcox": "drops zero-difference pairs before ranking (the "
                     "classical Wilcoxon procedure).",
           "pratt": "keeps zero differences and includes them in the ranking.",
           "zsplit": "splits zero differences between positive and negative "
                     "signed-rank sums."}[args.zero_method],
        f"- Method: `{args.method}` — `auto` picks exact for small n, "
        "asymptotic normal otherwise. For 15 paired seeds SciPy uses the "
        "exact method (n × (n+1) / 2 = 120 possible orderings; the exact "
        "distribution is enumerable).",
        "- Test statistic reported: sum of positive ranks. Under complete "
        "rank separation with n = 15 paired seeds, this attains its "
        "maximum value W = 120.",
        "",
        "## Effect size",
        "",
        "- Matched-pairs rank-biserial correlation: "
        "`r_rb = (W_pos − W_neg) / (W_pos + W_neg)` with ranks over "
        "|d_i| for non-zero differences. Under complete rank separation "
        "(all differences positive, all differences negative), "
        "|r_rb| = 1.00. This bound is the same one that produces the "
        "W = 120 value above; the two are equivalent under complete "
        "rank separation for n = 15.",
        "",
        "## Correction family",
        "",
        "- Feature-matched attribution family: 5 baselines "
        f"({', '.join(FEATURE_MATCHED)}).",
        "- Raw-observation family (separate, evaluated only on round-level "
        f"F1): 5 baselines ({', '.join(RAW_OBSERVATION)}).",
        "- Holm-Bonferroni correction applied **within each scenario** "
        "across the 5-baseline feature-matched family. This gives 10 "
        "scenarios × 5 baselines = 50 comparisons total, but the "
        "correction unit is 5-per-scenario, not 50 or 100.",
        "",
        "## Confidence-interval interpretation",
        "",
        "The bootstrap intervals reported in Table 3 of the manuscript are "
        "narrow because:",
        "",
        "- The simulator is fully deterministic given the seed.",
        "- Scenario parameters are fixed across seeds.",
        "- Between-seed variation arises only from the pseudo-random draws "
        "  used inside the attack hooks (e.g. A6 equivocation timing) and "
        "  the network jitter model.",
        "- Under complete rank separation, the paired-difference "
        "  distribution has no negative mass, so its bootstrap dispersion "
        "  is small.",
        "",
        "These narrow intervals **describe the controlled simulation** "
        "and should not be interpreted as evidence of universal robustness. "
        "External-validity limitations are enumerated in the manuscript's "
        "threats-to-validity section.",
        "",
        "## Reproducibility",
        "",
        "The exact CSV file used for the paper's Table 5 significance "
        f"values is `results-merged-final/paired_significance.csv` in the "
        f"artefact repository. Running this script writes "
        f"`paired_significance_verified.csv` in the output directory. "
        f"The two files should agree bit-for-bit modulo floating-point "
        f"precision at the 12th decimal digit. Any material disagreement "
        f"is a bug and should be reported.",
    ]
    (out / "statistical_method.md").write_text("\n".join(lines))
    print(f"wrote {out / 'statistical_method.md'}")


if __name__ == "__main__":
    analyse(parse_args())
