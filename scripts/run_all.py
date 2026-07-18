"""Run all experiments in a configs directory, possibly sharded across
workers for parallel execution on AWS.

Usage (local, all 16 configs × 5 seeds):
  python scripts/run_all.py configs/

Usage (AWS worker 2 of 8):
  python scripts/run_all.py configs/ --shard 2 --n-shards 8

Sharding is done deterministically over the flat (config, seed) list, so
worker N always runs the same subset. If a worker crashes, re-running it
resumes correctly (skipping already-written seed dirs unless --overwrite
is set).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import click

from tad_vdf.config import ExperimentConfig
from tad_vdf.runner import run_single


@click.command()
@click.argument("configs_dir", type=click.Path(exists=True, file_okay=False))
@click.option("--n-seeds", type=int, default=None,
              help="Number of seeds per config (overrides YAML).")
@click.option("--shard", type=int, default=0, help="Zero-indexed shard id.")
@click.option("--n-shards", type=int, default=1, help="Total number of shards.")
@click.option("--output-dir", type=str, default="results",
              help="Output root (shared across configs).")
@click.option("--overwrite", is_flag=True, default=False,
              help="Re-run and overwrite already-completed seed dirs.")
def main(configs_dir: str, n_seeds: int | None, shard: int, n_shards: int,
         output_dir: str, overwrite: bool) -> None:
    root = Path(configs_dir)
    yamls = sorted(p for p in root.glob("*.yaml") if not p.name.startswith("_"))
    if not yamls:
        click.echo(f"No configs found in {root}", err=True)
        sys.exit(1)

    tasks: list[tuple[Path, int]] = []
    for y in yamls:
        cfg = ExperimentConfig.from_yaml(str(y))
        cfg.output_dir = output_dir
        n = n_seeds if n_seeds is not None else cfg.n_seeds
        for i in range(n):
            seed = cfg.seed + i
            tasks.append((y, seed))

    # Deterministic sharding
    my_tasks = [t for i, t in enumerate(tasks) if i % n_shards == shard]
    total = len(my_tasks)
    click.echo(f"Shard {shard}/{n_shards}: {total} tasks "
                f"(of {len(tasks)} total across {len(yamls)} configs)")

    t_start = time.perf_counter()
    manifest = []
    for i, (yaml_path, seed) in enumerate(my_tasks, 1):
        cfg = ExperimentConfig.from_yaml(str(yaml_path))
        cfg.output_dir = output_dir
        cfg.seed = seed
        out_dir = Path(output_dir) / cfg.experiment_id / f"seed_{seed}"
        if (out_dir / "summary.json").exists() and not overwrite:
            click.echo(f"[{i}/{total}] SKIP {cfg.experiment_id} seed={seed} (exists)")
            continue
        result = run_single(cfg)
        m = result.tad_vdf_metrics
        click.echo(
            f"[{i}/{total}] {cfg.experiment_id} seed={seed}  "
            f"F1={m.f1:.3f} P={m.precision:.3f} R={m.recall:.3f}  "
            f"delay={m.detection_delay_rounds}  ({result.wallclock_s:.1f}s)"
        )
        manifest.append({
            "config": cfg.experiment_id,
            "seed": seed,
            "wallclock_s": result.wallclock_s,
        })

    total_elapsed = time.perf_counter() - t_start
    (Path(output_dir) / f"_shard_{shard}_manifest.json").write_text(
        json.dumps({"tasks": manifest, "total_s": total_elapsed}, indent=2)
    )
    click.echo(f"Shard {shard} finished in {total_elapsed:.1f}s")


if __name__ == "__main__":
    main()
