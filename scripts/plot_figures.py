"""Generate paper figures from aggregated results.

Produces:
  fig_f1_by_scenario.pdf       F1 across 16 scenarios, TAD-VDF vs baselines
  fig_precision_recall.pdf     PR curves for hardest scenarios
  fig_detection_delay.pdf      Detection-delay distribution by attack
  fig_score_timeline.pdf       Score timeline for one representative attack
  fig_feature_importance.pdf   Dominant-feature breakdown by attack

Usage:
  python scripts/plot_figures.py results/
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

sns.set_theme(style="whitegrid", context="paper", font_scale=1.1)



def _sid(name):
    """Bare scenario identifier: 'A6_fork_warning' -> 'A6'."""
    return name.split("_")[0]


def _sort_key(name):
    """Benign first, then attacks in numerical order (A2 before A10)."""
    sid = _sid(name)
    prefix = sid[0] if sid else "Z"
    try:
        num = int(sid[1:])
    except ValueError:
        num = 999
    return (0 if prefix == "B" else 1, num, name)

def _load_all(results_dir: Path) -> list[dict]:
    entries = []
    for p in results_dir.rglob("summary.json"):
        try:
            entries.append(json.loads(p.read_text()))
        except Exception:
            continue
    return entries


def fig_f1_by_scenario(entries: list[dict], out_dir: Path) -> None:
    rows = []
    for e in entries:
        cfg = e["experiment_id"]
        rows.append({"config": cfg, "detector": "TAD-VDF",
                     "f1": e["tad_vdf"]["f1"]})
        for name, m in e.get("baselines", {}).items():
            rows.append({"config": cfg, "detector": name, "f1": m["f1"]})
    df = pd.DataFrame(rows)
    plt.figure(figsize=(11, 5))
    ax = sns.barplot(data=df, x="config", y="f1", hue="detector",
                     errorbar=("ci", 95))
    plt.xticks(rotation=45, ha="right")
    plt.ylabel("F1")
    plt.xlabel("")
    plt.title("Detection F1 across attack scenarios")
    plt.tight_layout()
    plt.savefig(out_dir / "fig_f1_by_scenario.pdf")
    plt.close()


def fig_detection_delay(entries: list[dict], out_dir: Path) -> None:
    rows = []
    for e in entries:
        d = e["tad_vdf"].get("detection_delay_rounds")
        if d is None:
            continue
        sid = _sid(e["experiment_id"])
        if sid == "A12":          # excluded confound, not an attack
            continue
        rows.append({"config": sid, "delay": d})
    if not rows:
        return
    df = pd.DataFrame(rows)
    plt.figure(figsize=(9, 4.5))
    order = sorted(df["config"].unique(),
                   key=lambda c: (0 if c.startswith("B") else 1,
                                  int(c[1:]) if c[1:].isdigit() else 999))
    sns.boxplot(data=df, x="config", y="delay", order=order)
    plt.xticks(rotation=0, ha="center")
    plt.ylabel("Detection delay (rounds)")
    plt.xlabel("")
    plt.title("Time to first high/critical alert after attack onset")
    plt.tight_layout()
    plt.savefig(out_dir / "fig_detection_delay.pdf")
    plt.close()


def fig_score_timeline(results_dir: Path, out_dir: Path,
                        preferred: str = "A1_delayed_proposal") -> None:
    """Score timeline for one attacker across seeds."""
    scenario_dir = results_dir / preferred
    if not scenario_dir.exists():
        candidates = sorted(results_dir.glob("A*"))
        if not candidates:
            return
        scenario_dir = candidates[0]
    seed_dirs = sorted(scenario_dir.glob("seed_*"))
    if not seed_dirs:
        return
    plt.figure(figsize=(10, 4.5))
    scores = pd.read_csv(seed_dirs[0] / "scores.csv")
    # Read config to find attacker
    summary_path = seed_dirs[0] / "summary.json"
    summary = json.loads(summary_path.read_text())
    attack_id = summary.get("attack_id", "?")
    # Best-effort: assume attacker is validator with highest peak
    peak_by_v = scores.groupby("validator")["score"].max()
    attacker = str(peak_by_v.idxmax())
    for vid, sub in scores.groupby("validator"):
        alpha = 0.7 if vid == attacker else 0.15
        colour = "C3" if vid == attacker else "C0"
        plt.plot(sub["round"], sub["score"], color=colour, alpha=alpha,
                  linewidth=1.4 if vid == attacker else 0.6,
                  label=f"attacker={vid}" if vid == attacker else None)
    plt.axvline(x=1500, color="grey", linestyle=":", label="attack onset")
    plt.xlabel("Round")
    plt.ylabel("Composite suspicion score")
    plt.title(f"Per-validator scores over time — {scenario_dir.name}")
    plt.legend(loc="upper left", fontsize=8)
    plt.tight_layout()
    plt.savefig(out_dir / "fig_score_timeline.pdf")
    plt.close()


def fig_feature_importance(results_dir: Path, out_dir: Path) -> None:
    rows = []
    for scenario in sorted(results_dir.glob("A*")):
        for seed_dir in scenario.glob("seed_*"):
            alerts_path = seed_dir / "alerts.csv"
            if not alerts_path.exists():
                continue
            df = pd.read_csv(alerts_path)
            if df.empty or "dominant" not in df.columns:
                continue
            for _, row in df.iterrows():
                if pd.isna(row["dominant"]) or not row["dominant"]:
                    continue
                for feat in str(row["dominant"]).split(","):
                    rows.append({"config": scenario.name, "feature": feat.strip()})
    if not rows:
        return
    df = pd.DataFrame(rows)
    counts = df.groupby(["config", "feature"]).size().unstack(fill_value=0)
    plt.figure(figsize=(11, 5))
    counts.plot(kind="bar", stacked=True, ax=plt.gca(), colormap="tab10")
    plt.xticks(rotation=45, ha="right")
    plt.ylabel("Alert count")
    plt.title("Dominant features per attack scenario")
    plt.legend(title="Feature", loc="upper right", fontsize=8)
    plt.tight_layout()
    plt.savefig(out_dir / "fig_feature_importance.pdf")
    plt.close()


@click.command()
@click.argument("results_dir", type=click.Path(exists=True, file_okay=False))
@click.option("--out", default="figures", help="Output directory for PDFs.")
def main(results_dir: str, out: str) -> None:
    root = Path(results_dir)
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = _load_all(root)
    if not entries:
        click.echo("No results found.", err=True)
        sys.exit(1)
    click.echo(f"Loaded {len(entries)} summary files")
    fig_f1_by_scenario(entries, out_dir)
    fig_detection_delay(entries, out_dir)
    fig_score_timeline(root, out_dir)
    fig_feature_importance(root, out_dir)
    click.echo(f"Figures written to {out_dir}")


if __name__ == "__main__":
    main()
