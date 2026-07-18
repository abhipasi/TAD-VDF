"""Run a single YAML-driven experiment (with optional multi-seed sweep).

Usage:
  python scripts/run_experiment.py configs/A1_delayed_proposal.yaml
  python scripts/run_experiment.py configs/A1_delayed_proposal.yaml --n-seeds 10
  python scripts/run_experiment.py configs/A1_delayed_proposal.yaml --seed 123
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import click

from tad_vdf.config import ExperimentConfig
from tad_vdf.runner import run_single


@click.command()
@click.argument("config_path", type=click.Path(exists=True, dir_okay=False))
@click.option("--seed", type=int, default=None, help="Override seed (single-run mode)")
@click.option("--n-seeds", type=int, default=None,
              help="Override number of seeds. Overrides config.n_seeds.")
@click.option("--output-dir", type=str, default=None,
              help="Override output directory.")
def main(config_path: str, seed: int | None, n_seeds: int | None,
         output_dir: str | None) -> None:
    cfg = ExperimentConfig.from_yaml(config_path)
    if output_dir is not None:
        cfg.output_dir = output_dir

    if seed is not None:
        cfg.seed = seed
        _ = run_single(cfg)
        click.echo(f"[done] {cfg.experiment_id} seed={seed} "
                    f"→ {cfg.output_dir}/{cfg.experiment_id}/seed_{seed}/")
        return

    total = n_seeds if n_seeds is not None else cfg.n_seeds
    for i in range(total):
        cfg.seed = cfg.seed + i if i > 0 else cfg.seed
        r = run_single(cfg)
        m = r.tad_vdf_metrics
        click.echo(
            f"[seed {cfg.seed}] {cfg.experiment_id}  F1={m.f1:.3f}  "
            f"P={m.precision:.3f}  R={m.recall:.3f}  "
            f"PR-AUC={m.pr_auc:.3f}  delay={m.detection_delay_rounds}  "
            f"({r.wallclock_s:.1f}s, {r.n_events} events)"
        )


if __name__ == "__main__":
    main()
