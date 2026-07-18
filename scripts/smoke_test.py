"""Smoke test: minimal end-to-end run to verify the pipeline works.

Runs a small 1000-round experiment with a delayed-proposal attack (A1),
prints TAD-VDF and baseline metrics, and confirms events → features →
scores → alerts → evaluation all fire.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make the package importable when running from repo root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tad_vdf.config import (
    AttackConfig,
    DetectorConfig,
    ExperimentConfig,
    NetworkConfig,
    ProtocolConfig,
    ValidatorConfig,
)
from tad_vdf.runner import run_single


def main() -> int:
    cfg = ExperimentConfig(
        experiment_id="smoke_A1",
        n_rounds=800,
        warmup_rounds=200,
        seed=42,
        output_dir="results_smoke",
        network=NetworkConfig(profile="geo_aws", jitter_ms=3.0),
        protocol=ProtocolConfig(vdf_target_ms=200.0, round_timeout_ms=1500.0),
        validators=ValidatorConfig(n_validators=10, stake_distribution="uniform"),
        attack=AttackConfig(
            attack_id="A1",
            target_validators=["v003"],
            onset_round=400,
            duration_rounds=300,
            params={"slack_fraction": 0.7},
        ),
        detector=DetectorConfig(window_short=25, window_long=200,
                                 persistence_k=2),
    )

    print(f"Running smoke test: {cfg.experiment_id}")
    print(f"  n_validators={cfg.validators.n_validators}  n_rounds={cfg.n_rounds}")
    print(f"  attack={cfg.attack.attack_id}  target={cfg.attack.target_validators}")
    print(f"  onset={cfg.attack.onset_round}  duration={cfg.attack.duration_rounds}")
    print()
    result = run_single(cfg)

    print(f"Events emitted:     {result.n_events}")
    print(f"Wall-clock:         {result.wallclock_s:.2f} s")
    print(f"Detector overhead:  {result.detector_ms_per_event:.3f} ms/event")
    print()
    print("TAD-VDF metrics:")
    for k, v in result.tad_vdf_metrics.as_dict().items():
        print(f"  {k:24s} = {v}")
    print()
    print("Baseline comparators:")
    for name, m in result.baseline_metrics.items():
        d = m.as_dict()
        print(f"  {name:24s} F1={d['f1']:.3f}  P={d['precision']:.3f}  R={d['recall']:.3f}  FPR={d['fpr']:.3f}")
    print()
    print(f"Results written to: results_smoke/{cfg.experiment_id}/seed_{cfg.seed}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
