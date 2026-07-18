"""Aggregate summary.json files across seeds with confidence intervals
and paired significance testing.

Produces (in results_dir):

  aggregate_by_config.csv        Per-config means + std across test seeds
  aggregate_with_ci.csv          Per-config means + 95% bootstrap CIs
  aggregate_by_detector.csv      TAD-VDF vs each baseline, per config
  paired_significance.csv        Per-seed paired Wilcoxon signed-rank vs
                                 each baseline, with Holm correction and
                                 Cliff's delta effect size

Usage:
  python scripts/analyze.py results_publication/
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import click
import numpy as np
import pandas as pd
from scipy import stats


def _load_all(results_dir: Path) -> list[dict]:
    entries = []
    for p in results_dir.rglob("summary.json"):
        try:
            entries.append(json.loads(p.read_text()))
        except Exception as e:
            click.echo(f"Skipping {p}: {e}", err=True)
    return entries


def _bootstrap_ci(values: list[float], n_boot: int = 2000,
                   ci: float = 0.95, seed: int = 42) -> tuple[float, float, float]:
    arr = np.asarray([v for v in values if v is not None and not np.isnan(v)],
                      dtype=float)
    if len(arr) == 0:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    boots = np.empty(n_boot)
    for i in range(n_boot):
        s = rng.choice(arr, size=len(arr), replace=True)
        boots[i] = s.mean()
    alpha = (1 - ci) / 2
    return float(arr.mean()), float(np.quantile(boots, alpha)), \
           float(np.quantile(boots, 1 - alpha))


def _cliffs_delta(x: list[float], y: list[float]) -> float:
    xa, ya = np.asarray(x), np.asarray(y)
    if len(xa) == 0 or len(ya) == 0:
        return 0.0
    greater = sum((xi > yj) for xi in xa for yj in ya)
    less = sum((xi < yj) for xi in xa for yj in ya)
    return (greater - less) / (len(xa) * len(ya))


def _holm_correct(pvals: list[float]) -> list[float]:
    n = len(pvals)
    if n == 0:
        return []
    indexed = sorted(enumerate(pvals), key=lambda x: x[1])
    adjusted = [0.0] * n
    max_so_far = 0.0
    for rank, (orig_idx, p) in enumerate(indexed):
        adj = min(1.0, p * (n - rank))
        max_so_far = max(max_so_far, adj)
        adjusted[orig_idx] = max_so_far
    return adjusted


@click.command()
@click.argument("results_dir", type=click.Path(exists=True, file_okay=False))
@click.option("--output", type=str, default=None,
              help="Directory to write CSVs (defaults to results_dir).")
@click.option("--n-boot", type=int, default=2000,
              help="Bootstrap samples for CI.")
def main(results_dir: str, output: str | None, n_boot: int) -> None:
    root = Path(results_dir)
    out = Path(output) if output else root
    out.mkdir(parents=True, exist_ok=True)

    entries = _load_all(root)
    if not entries:
        click.echo("No summary.json files found.", err=True); sys.exit(1)
    click.echo(f"Loaded {len(entries)} summary files from {root}")

    by_cfg: dict[str, list[dict]] = {}
    for e in entries:
        by_cfg.setdefault(e["experiment_id"], []).append(e)

    # Table 1: aggregate_by_config
    metric_keys = ("f1", "precision", "recall", "pr_auc", "roc_auc", "fpr",
                    "detection_delay_rounds", "top1_attribution",
                    "top3_attribution", "round_level_f1",
                    "far_alert", "far_validator")
    rows = []
    for cfg_id, es in by_cfg.items():
        row: dict = {"experiment_id": cfg_id, "n_seeds": len(es)}
        for k in metric_keys:
            vals = [e["tad_vdf"].get(k) for e in es]
            arr = np.asarray([v for v in vals if v is not None and not np.isnan(v)])
            row[f"{k}_mean"] = float(arr.mean()) if len(arr) else float("nan")
            row[f"{k}_std"] = float(arr.std(ddof=0)) if len(arr) else float("nan")
        rows.append(row)
    pd.DataFrame(rows).sort_values("experiment_id").to_csv(
        out / "aggregate_by_config.csv", index=False)
    click.echo(f"Wrote {out / 'aggregate_by_config.csv'}")

    # Table 2: aggregate_with_ci
    rows_ci = []
    for cfg_id, es in by_cfg.items():
        row: dict = {"experiment_id": cfg_id, "n_seeds": len(es)}
        for k in ("f1", "precision", "recall", "pr_auc", "far_alert",
                   "round_level_f1"):
            vals = [e["tad_vdf"].get(k) for e in es]
            mean, lo, hi = _bootstrap_ci(vals, n_boot=n_boot)
            row[f"{k}_mean"] = mean
            row[f"{k}_ci_lo"] = lo
            row[f"{k}_ci_hi"] = hi
        rows_ci.append(row)
    pd.DataFrame(rows_ci).sort_values("experiment_id").to_csv(
        out / "aggregate_with_ci.csv", index=False)
    click.echo(f"Wrote {out / 'aggregate_with_ci.csv'}")

    # Table 3: aggregate_by_detector (long format)
    long_rows = []
    for e in entries:
        cfg_id = e["experiment_id"]
        long_rows.append({"experiment_id": cfg_id, "detector": "tad_vdf",
                          "seed": e["seed"], **e["tad_vdf"]})
        for name, m in e.get("baselines", {}).items():
            long_rows.append({"experiment_id": cfg_id, "detector": name,
                              "seed": e["seed"], **m})
    df_long = pd.DataFrame(long_rows)
    grouped = df_long.groupby(["experiment_id", "detector"]).agg(
        f1_mean=("f1", "mean"), f1_std=("f1", "std"),
        precision_mean=("precision", "mean"),
        recall_mean=("recall", "mean"),
        pr_auc_mean=("pr_auc", "mean"),
        fpr_mean=("fpr", "mean"),
        round_level_f1_mean=("round_level_f1", "mean"),
        n_seeds=("seed", "count"),
    ).reset_index()
    grouped.to_csv(out / "aggregate_by_detector.csv", index=False)
    click.echo(f"Wrote {out / 'aggregate_by_detector.csv'}")

    # Table 4: paired significance testing (Wilcoxon + Cliff's delta + Holm)
    sig_rows = []
    for cfg_id, es in by_cfg.items():
        if len(es) < 5:
            continue
        es_sorted = sorted(es, key=lambda e: e["seed"])
        tv_scores = [e["tad_vdf"]["f1"] for e in es_sorted]
        baseline_names = set()
        for e in es_sorted:
            baseline_names.update(e.get("baselines", {}).keys())

        pvals = []
        rows_this = []
        for bname in sorted(baseline_names):
            bl = [e["baselines"].get(bname, {}).get("f1", 0.0)
                    for e in es_sorted]
            diffs = np.array(tv_scores) - np.array(bl)
            if np.allclose(diffs, 0.0):
                stat, pvalue = 0.0, 1.0
            else:
                try:
                    stat, pvalue = stats.wilcoxon(tv_scores, bl,
                                                    zero_method="wilcox",
                                                    alternative="greater")
                except Exception:
                    stat, pvalue = float("nan"), 1.0
            cliff = _cliffs_delta(tv_scores, bl)
            pvals.append(float(pvalue))
            rows_this.append({
                "experiment_id": cfg_id, "detector": bname,
                "n_seeds": len(es_sorted),
                "tad_vdf_mean_f1": float(np.mean(tv_scores)),
                "baseline_mean_f1": float(np.mean(bl)),
                "mean_diff": float(np.mean(diffs)),
                "wilcoxon_stat": float(stat),
                "p_value_raw": float(pvalue),
                "cliffs_delta": float(cliff),
            })
        adj = _holm_correct(pvals)
        for row, p_adj in zip(rows_this, adj):
            row["p_value_holm"] = float(p_adj)
            row["significant_at_0.05"] = bool(p_adj < 0.05)
        sig_rows.extend(rows_this)
    if sig_rows:
        pd.DataFrame(sig_rows).to_csv(out / "paired_significance.csv", index=False)
        click.echo(f"Wrote {out / 'paired_significance.csv'}")
    else:
        click.echo("Not enough seeds for paired significance (need ≥5 per config)")
    click.echo("Done.")


if __name__ == "__main__":
    main()
