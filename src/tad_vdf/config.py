"""Typed configuration for TAD-VDF experiments.

Loaded from YAML per Section 5 of the paper. Every field has a default
so that partial YAMLs work in tests.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yaml


@dataclass
class NetworkConfig:
    profile: str = "geo_aws"  # 'lan', 'geo_aws', 'adverse'
    base_latency_ms: dict[str, dict[str, float]] = field(default_factory=dict)
    jitter_ms: float = 5.0
    packet_loss: float = 0.0
    regions: list[str] = field(default_factory=lambda: [
        "us-east-1", "eu-west-1", "ap-northeast-1", "ap-south-1", "ap-southeast-2"
    ])


@dataclass
class ProtocolConfig:
    vdf_target_ms: float = 1000.0
    round_timeout_ms: float = 3000.0
    view_change_timeout_ms: float = 5000.0
    clock_skew_ms: float = 5.0  # rho — assumed max honest-clock skew
    quorum_fraction: float = 2 / 3  # BFT quorum


@dataclass
class ValidatorConfig:
    n_validators: int = 20
    stake_distribution: str = "uniform"  # 'uniform', 'zipf', 'whale'
    hw_speed_mean: float = 1.0
    hw_speed_std: float = 0.05
    region_assignment: str = "round_robin"


@dataclass
class AttackConfig:
    attack_id: str = "none"           # 'A1', 'A2', ..., 'A12'
    target_validators: list[str] = field(default_factory=list)
    onset_round: int = 1000
    duration_rounds: int = 1000
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class DetectorConfig:
    window_short: int = 50
    window_long: int = 500
    persistence_k: int = 3
    lambda_round: float = 0.5
    weights: dict[str, float] = field(default_factory=lambda: {
        # v0.4b: adjust so each single perpetrator feature at saturation
        # (value = 1.0) crosses the "high" threshold floor of 0.20 after
        # weight normalisation. D, E, F, T all need normalised weight >
        # 0.20. Sum is intentionally > 1.0; normaliser brings it to 1.0.
        "D": 0.22, "V": 0.15, "E": 0.22, "F": 0.25, "T": 0.22, "L": 0.00
    })
    threshold_quantiles: dict[str, float] = field(default_factory=lambda: {
        "suspicious": 0.95, "high": 0.99, "critical": 0.999
    })
    baseline_update_hysteresis: int = 100
    # Weight-learning knobs (see review point on unspecified learning procedure)
    learn_weights: bool = False
    weight_objective: str = "pr_auc"  # 'pr_auc' or 'f1'


@dataclass
class ExperimentConfig:
    experiment_id: str = "B0_smoke"
    n_rounds: int = 2000
    warmup_rounds: int = 200
    seed: int = 42
    n_seeds: int = 1
    output_dir: str = "results"

    network: NetworkConfig = field(default_factory=NetworkConfig)
    protocol: ProtocolConfig = field(default_factory=ProtocolConfig)
    validators: ValidatorConfig = field(default_factory=ValidatorConfig)
    attack: AttackConfig = field(default_factory=AttackConfig)
    detector: DetectorConfig = field(default_factory=DetectorConfig)

    @classmethod
    def from_yaml(cls, path: str) -> "ExperimentConfig":
        with open(path) as f:
            data = yaml.safe_load(f) or {}
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ExperimentConfig":
        def _sub(field_cls, key):
            return field_cls(**data.get(key, {})) if data.get(key) else field_cls()
        base = {k: v for k, v in data.items()
                if k not in ("network", "protocol", "validators", "attack", "detector")}
        return cls(
            **base,
            network=_sub(NetworkConfig, "network"),
            protocol=_sub(ProtocolConfig, "protocol"),
            validators=_sub(ValidatorConfig, "validators"),
            attack=_sub(AttackConfig, "attack"),
            detector=_sub(DetectorConfig, "detector"),
        )
