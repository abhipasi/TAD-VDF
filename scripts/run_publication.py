"""Publication-quality experiment runner: calibration → freeze → test.

Splits seeds three ways:
  - calibration seeds  → fit thresholds, weights, baseline, comparators
  - validation seeds   → (optional) hyperparameter selection
  - test seeds         → final evaluation using frozen bundle

The default split is 10 calibration / 5 validation / 15 test = 30 seeds
total. Only test-seed metrics are reported in the paper.

Usage:
  python scripts/run_publication.py configs/A1_delayed_proposal.yaml
  python scripts/run_publication.py configs/ --all
  python scripts/run_publication.py configs/A1_delayed_proposal.yaml \
      --calib-seeds 10 --test-seeds 15
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import click

from tad_vdf.calibration import CalibrationBundle
from tad_vdf.config import ExperimentConfig
from tad_vdf.two_phase_runner import run_calibration, run_test


def _run_one(cfg_path: Path, output_dir: str, n_calib: int, n_test: int,
             calib_seed_base: int, test_seed_base: int) -> None:
    cfg = ExperimentConfig.from_yaml(str(cfg_path))
    cfg.output_dir = output_dir

    calib_seeds = list(range(calib_seed_base, calib_seed_base + n_calib))
    test_seeds = list(range(test_seed_base, test_seed_base + n_test))

    click.echo(f"=== {cfg.experiment_id} ===")
    click.echo(f"  Calibration seeds: {calib_seeds}")
    click.echo(f"  Test seeds:        {test_seeds}")

    click.echo("  [1/2] Calibrating on benign runs …")
    bundle = run_calibration(cfg, calib_seeds, force_benign=True)
    bundle_path = Path(output_dir) / cfg.experiment_id / "_calibration_bundle"
    bundle.save(bundle_path)
    click.echo(f"    Bundle saved to {bundle_path}")
    click.echo(f"    Thresholds: susp={bundle.tad_vdf_thresholds.suspicious:.4f}  "
                f"high={bundle.tad_vdf_thresholds.high:.4f}  "
                f"crit={bundle.tad_vdf_thresholds.critical:.4f}")

    click.echo("  [2/2] Evaluating on test seeds (frozen bundle)…")
    results = run_test(cfg, test_seeds, bundle, write_results=True)
    for r in results:
        m = r.tad_vdf_metrics
        click.echo(
            f"    seed={r.seed}  F1={m.f1:.3f}  P={m.precision:.3f}  "
            f"R={m.recall:.3f}  PR-AUC={m.pr_auc:.3f}  "
            f"far_alert={m.far_alert:.3f}  ({r.wallclock_s:.1f}s)"
        )


@click.command()
@click.argument("path", type=click.Path(exists=True))
@click.option("--all", "run_all_configs", is_flag=True, default=False,
              help="If PATH is a directory, run every *.yaml in it.")
@click.option("--calib-seeds", type=int, default=10,
              help="Number of calibration seeds (default 10).")
@click.option("--test-seeds", type=int, default=15,
              help="Number of test seeds (default 15).")
@click.option("--calib-seed-base", type=int, default=1000,
              help="Starting seed for calibration.")
@click.option("--test-seed-base", type=int, default=5000,
              help="Starting seed for test.")
@click.option("--output-dir", default="results_publication",
              help="Output directory (default: results_publication).")
def main(path: str, run_all_configs: bool, calib_seeds: int, test_seeds: int,
         calib_seed_base: int, test_seed_base: int, output_dir: str) -> None:
    p = Path(path)
    if p.is_dir() and run_all_configs:
        yamls = sorted(y for y in p.glob("*.yaml") if not y.name.startswith("_"))
    elif p.is_dir():
        click.echo("PATH is a directory; pass --all to run all configs.", err=True)
        sys.exit(1)
    else:
        yamls = [p]

    for y in yamls:
        _run_one(y, output_dir, calib_seeds, test_seeds,
                  calib_seed_base, test_seed_base)


if __name__ == "__main__":
    main()
