"""Integration test: run a small A1 experiment and verify sane metrics.

Run with:  pytest tests/
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tad_vdf.config import (
    AttackConfig, DetectorConfig, ExperimentConfig,
    NetworkConfig, ProtocolConfig, ValidatorConfig,
)
from tad_vdf.runner import run_single


def _mini_cfg(attack_id: str = "A1", target: str = "v003"):
    return ExperimentConfig(
        experiment_id=f"test_{attack_id}",
        n_rounds=600, warmup_rounds=100, seed=42, output_dir="/tmp/tadvdf_test",
        network=NetworkConfig(profile="geo_aws", jitter_ms=3.0),
        protocol=ProtocolConfig(vdf_target_ms=200.0, round_timeout_ms=1500.0),
        validators=ValidatorConfig(n_validators=10),
        attack=AttackConfig(attack_id=attack_id, target_validators=[target],
                            onset_round=300, duration_rounds=200,
                            params={"slack_fraction": 0.5}),
        detector=DetectorConfig(window_short=25, window_long=200,
                                 persistence_k=2),
    )


def test_pipeline_runs_end_to_end():
    result = run_single(_mini_cfg())
    assert result.n_events > 1000, "should emit meaningful events"
    m = result.tad_vdf_metrics
    assert m.n_positives > 0, "ground truth should have positives"
    assert 0 <= m.precision <= 1
    assert 0 <= m.recall <= 1
    assert 0 <= m.pr_auc <= 1


def test_no_attack_gives_low_fpr():
    cfg = _mini_cfg(attack_id="none", target="")
    cfg.attack.target_validators = []
    cfg.n_rounds = 400
    cfg.attack.duration_rounds = 0
    result = run_single(cfg)
    # With no attack, false-positive rate should be small
    assert result.tad_vdf_metrics.fpr < 0.1


def test_baseline_comparators_run():
    result = run_single(_mini_cfg())
    assert set(result.baseline_metrics.keys()) == {
        "view_change_threshold", "three_sigma", "ewma",
        "isolation_forest", "ocsvm",
    }


def test_a1_beats_view_change_threshold():
    """A1 (delayed proposal) shouldn't trigger the view-change baseline."""
    result = run_single(_mini_cfg())
    vc = result.baseline_metrics["view_change_threshold"]
    tv = result.tad_vdf_metrics
    # TAD-VDF should be at least as good as view-change-threshold on A1
    assert tv.f1 >= vc.f1
