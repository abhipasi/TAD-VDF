"""Common-B0 cross-calibration runner.

Builds ONE calibration bundle from B0_normal.yaml with seeds 1000..1009
and applies that frozen bundle to every A1..A11 and B1..B3 test-seed
run. A12 is excluded. This tests whether the paper's advantage survives
under a single deployment-realistic calibration.

The script never touches results-merged-final. All outputs go to
--output-dir. The frozen bundle is written once, its SHA-256 hash is
computed and recorded in the run manifest, and every subsequent test
scenario loads the same bundle read-only.

Resumable: skips (config, seed) pairs whose summary.json already exists
in the output directory.

Usage:
  python scripts/run_cross_calibration.py \\
      --calibration-config configs/B0_normal.yaml \\
      --config-dir configs \\
      --calib-seed-base 1000 --calib-seeds 10 \\
      --test-seed-base 5000 --test-seeds 15 \\
      --output-dir results-cross-calibration
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

from tad_vdf.calibration import CalibrationBundle
from tad_vdf.config import ExperimentConfig
from tad_vdf.two_phase_runner import run_calibration, run_test


EXCLUDED_CONFIGS = {"A12_partition_confound.yaml"}
CALIBRATION_BUNDLE_NAME = "_common_b0_calibration_bundle"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--calibration-config", type=Path, required=True,
                   help="Path to B0_normal.yaml.")
    p.add_argument("--config-dir", type=Path, required=True,
                   help="Directory containing scenario YAMLs.")
    p.add_argument("--calib-seed-base", type=int, default=1000)
    p.add_argument("--calib-seeds", type=int, default=10)
    p.add_argument("--test-seed-base", type=int, default=5000)
    p.add_argument("--test-seeds", type=int, default=15)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--smoke", action="store_true",
                   help="Smoke mode: 2 calib seeds, 1 test seed, one A scenario.")
    return p.parse_args()


def sha256_of_dir(path: Path) -> str:
    """Hash the frozen bundle deterministically.

    Concatenates meta.json + baseline_profile.pkl + fitted_baseline_models.pkl
    in fixed order.
    """
    h = hashlib.sha256()
    for name in ("meta.json", "baseline_profile.pkl",
                 "fitted_baseline_models.pkl"):
        p = path / name
        if not p.exists():
            continue
        h.update(name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def load_experiment_config(yaml_path: Path,
                           output_dir: Path) -> ExperimentConfig:
    """Load a YAML config and set output_dir to our target directory."""
    from tad_vdf.config import (
        AttackConfig, DetectorConfig, NetworkConfig,
        ProtocolConfig, ValidatorConfig
    )

    with open(yaml_path) as f:
        raw = yaml.safe_load(f)

    # Build sub-configs from YAML fragments
    net = NetworkConfig(**raw.get("network", {}))
    proto = ProtocolConfig(**raw.get("protocol", {}))
    val = ValidatorConfig(**raw.get("validators", {}))
    det = DetectorConfig(**raw.get("detector", {}))
    atk = AttackConfig(**raw.get("attack", {}))
    return ExperimentConfig(
        experiment_id=raw["experiment_id"],
        n_rounds=raw["n_rounds"],
        warmup_rounds=raw.get("warmup_rounds", 500),
        seed=raw.get("seed", 42),
        output_dir=str(output_dir),
        network=net, protocol=proto, validators=val,
        detector=det, attack=atk,
    )


def _pip_freeze() -> list[str]:
    try:
        out = subprocess.check_output(
            [sys.executable, "-m", "pip", "freeze"],
            timeout=30
        )
        return sorted(out.decode().splitlines())
    except (subprocess.SubprocessError, OSError):
        return []


def _git_commit() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], timeout=5,
            stderr=subprocess.DEVNULL
        )
        return out.decode().strip()
    except (subprocess.SubprocessError, OSError, FileNotFoundError):
        return None


def _resumable(output_dir: Path, experiment_id: str, seed: int) -> bool:
    """Return True if this (config, seed) already produced a summary.json."""
    p = output_dir / experiment_id / f"seed_{seed}" / "summary.json"
    return p.exists()


def main() -> int:
    args = parse_args()

    if args.smoke:
        args.calib_seeds = 2
        args.test_seeds = 1
        print("SMOKE MODE: 2 calib seeds, 1 test seed, one adversarial config.")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    bundle_dir = args.output_dir / CALIBRATION_BUNDLE_NAME

    # Load the calibration config
    calib_cfg = load_experiment_config(args.calibration_config,
                                        args.output_dir)
    calib_seeds = list(range(args.calib_seed_base,
                              args.calib_seed_base + args.calib_seeds))

    # Build or reload the calibration bundle
    if bundle_dir.exists() and (bundle_dir / "meta.json").exists():
        print(f"Reusing existing calibration bundle at {bundle_dir}")
        bundle = CalibrationBundle.load(bundle_dir)
    else:
        print(f"Building common B0 calibration bundle "
              f"(seeds {calib_seeds}) ...")
        t0 = time.perf_counter()
        bundle = run_calibration(
            calib_cfg, calibration_seeds=calib_seeds, force_benign=True
        )
        bundle.save(bundle_dir)
        print(f"  calibration bundle built in "
              f"{time.perf_counter() - t0:.1f}s")

    bundle_hash = sha256_of_dir(bundle_dir)
    print(f"Bundle hash: {bundle_hash}")

    # Enumerate configs to evaluate
    all_yamls = sorted(args.config_dir.glob("*.yaml"))
    scenarios: list[Path] = []
    for y in all_yamls:
        if y.name.startswith("_"):
            continue
        if y.name in EXCLUDED_CONFIGS:
            continue
        # Skip the calibration config itself (already used as the bundle source)
        if y.resolve() == args.calibration_config.resolve():
            continue
        # Include A1-A11 and B1-B3
        stem = y.stem
        if stem.startswith("A") or stem.startswith("B"):
            scenarios.append(y)

    if args.smoke:
        # Pick one A and one B scenario
        a_pick = next((s for s in scenarios if s.stem.startswith("A")), None)
        b_pick = next((s for s in scenarios if s.stem.startswith("B")), None)
        scenarios = [s for s in (a_pick, b_pick) if s is not None]
        print(f"SMOKE MODE scenarios: {[s.name for s in scenarios]}")

    test_seeds = list(range(args.test_seed_base,
                             args.test_seed_base + args.test_seeds))

    manifest = {
        "run_type": "common_b0_cross_calibration",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "git_commit": _git_commit(),
        "python_version": sys.version.split()[0],
        "calibration_config": str(args.calibration_config),
        "calibration_seeds": calib_seeds,
        "test_seeds": test_seeds,
        "bundle_dir": str(bundle_dir),
        "bundle_sha256": bundle_hash,
        "scenarios_evaluated": [s.name for s in scenarios],
        "excluded_configs": sorted(EXCLUDED_CONFIGS),
        "dependencies": _pip_freeze(),
    }
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))

    # Evaluate each scenario against the frozen bundle
    for yaml_path in scenarios:
        cfg = load_experiment_config(yaml_path, args.output_dir)
        remaining = [s for s in test_seeds
                     if not _resumable(args.output_dir, cfg.experiment_id, s)]
        if not remaining:
            print(f"  {cfg.experiment_id}: all test seeds already complete "
                  f"(resumed).")
            continue
        print(f"  {cfg.experiment_id}: running {len(remaining)} test seeds "
              f"against frozen B0 bundle ...")
        t0 = time.perf_counter()
        _ = run_test(
            cfg, test_seeds=remaining, bundle=bundle, write_results=True
        )
        print(f"    {cfg.experiment_id} done in "
              f"{time.perf_counter() - t0:.1f}s")

    print(f"Cross-calibration complete. Manifest: "
          f"{args.output_dir / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
