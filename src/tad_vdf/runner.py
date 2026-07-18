"""Experiment orchestration.

`run_single(config)` runs a single experiment and returns metrics for
TAD-VDF and each baseline detector. Results are written to CSV under
the configured output directory.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .baselines import BASELINE_REGISTRY, BaseDetector, BaselineAlert
from .config import ExperimentConfig
from .detector import Alert, TADVDFDetector
from .events import Event, EventType
from .features import FeatureVector
from .metrics import GroundTruth, Metrics, evaluate, extract_ground_truth
from .simulator import Simulator


@dataclass
class RunResult:
    experiment_id: str
    seed: int
    tad_vdf_metrics: Metrics
    baseline_metrics: dict[str, Metrics] = field(default_factory=dict)
    wallclock_s: float = 0.0
    n_events: int = 0
    detector_ms_per_event: float = 0.0


def _run_baseline(detector: BaseDetector, benign_fvs: list[FeatureVector],
                   test_fvs: list[FeatureVector]) -> list[BaselineAlert]:
    detector.fit(benign_fvs)
    alerts: list[BaselineAlert] = []
    for fv in test_fvs:
        alerts.extend(detector.predict(fv))
    return alerts


def _baseline_alerts_to_alerts(bas: list[BaselineAlert]) -> list[Alert]:
    return [Alert(round=a.round, level="high", validator=a.validator,
                   score=a.score, dominant_features=[],
                   probable_attack=a.detector_name)
             for a in bas]


def run_single(cfg: ExperimentConfig) -> RunResult:
    result = RunResult(experiment_id=cfg.experiment_id, seed=cfg.seed,
                       tad_vdf_metrics=Metrics())

    t_start = time.perf_counter()

    # 1. Simulate
    sim = Simulator(cfg)
    events = sim.run()
    result.n_events = len(events)

    # 2. Ground truth (built from config; see review point on labelling)
    gt = extract_ground_truth(
        attack_id=cfg.attack.attack_id,
        onset=cfg.attack.onset_round,
        duration=cfg.attack.duration_rounds,
        target_validators=cfg.attack.target_validators,
    )

    # 3. TAD-VDF detector
    stakes = {v.id: v.stake for v in sim.validators.values()}
    regions = {v.id: v.region for v in sim.validators.values()}
    detector = TADVDFDetector(cfg.detector, list(sim.validators.keys()),
                               regions=regions, stakes=stakes)

    # Split rounds into calibration (before attack onset) and test
    calib_end = min(cfg.attack.onset_round, cfg.warmup_rounds + 100)
    # Feed events to detector, streaming
    detector.enter_calibration()
    events_by_round: dict[int, list[Event]] = {}
    for e in events:
        events_by_round.setdefault(e.round, []).append(e)

    all_fvs: list[FeatureVector] = []
    calib_fvs: list[FeatureVector] = []
    test_fvs: list[FeatureVector] = []
    all_alerts: list[Alert] = []
    all_scores: list[tuple[int, str, float]] = []
    detector_start = time.perf_counter()
    for r in range(cfg.n_rounds):
        for e in events_by_round.get(r, []):
            detector.ingest(e.strip_label())
        if r == calib_end:
            detector.finish_calibration()
        fv, res, alerts = detector.close_round(r)
        all_fvs.append(fv)
        if r < calib_end:
            calib_fvs.append(fv)
        else:
            test_fvs.append(fv)
        all_alerts.extend(alerts)
        for vid, score in res.per_validator.items():
            all_scores.append((r, vid, score))
    detector_elapsed = time.perf_counter() - detector_start

    # 4. Evaluate TAD-VDF
    result.tad_vdf_metrics = evaluate(
        alerts=all_alerts, gt=gt,
        all_validators=list(sim.validators.keys()),
        n_rounds=cfg.n_rounds,
        all_scores=all_scores,
    )
    if events:
        result.detector_ms_per_event = (detector_elapsed * 1000.0) / len(events)

    # 5. Baselines
    for name, cls in BASELINE_REGISTRY.items():
        det = cls()
        bas_alerts = _run_baseline(det, calib_fvs, test_fvs)
        as_alerts = _baseline_alerts_to_alerts(bas_alerts)
        m = evaluate(alerts=as_alerts, gt=gt,
                      all_validators=list(sim.validators.keys()),
                      n_rounds=cfg.n_rounds,
                      all_scores=None)
        result.baseline_metrics[name] = m

    result.wallclock_s = time.perf_counter() - t_start
    _write_results(cfg, result, all_alerts, all_scores, all_fvs)
    return result


def _write_results(cfg: ExperimentConfig, result: RunResult,
                    alerts: list[Alert], scores: list[tuple[int, str, float]],
                    fvs: list[FeatureVector]) -> None:
    out = Path(cfg.output_dir) / cfg.experiment_id / f"seed_{cfg.seed}"
    out.mkdir(parents=True, exist_ok=True)

    # Summary metrics
    summary = {
        "experiment_id": cfg.experiment_id,
        "seed": cfg.seed,
        "attack_id": cfg.attack.attack_id,
        "n_events": result.n_events,
        "wallclock_s": result.wallclock_s,
        "detector_ms_per_event": result.detector_ms_per_event,
        "tad_vdf": result.tad_vdf_metrics.as_dict(),
        "baselines": {k: v.as_dict() for k, v in result.baseline_metrics.items()},
    }
    with open(out / "summary.json", "w") as f:
        json.dump(summary, f, indent=2, default=str)

    # Alerts CSV
    pd.DataFrame([
        {"round": a.round, "level": a.level, "validator": a.validator,
         "score": a.score, "attack_type": a.probable_attack,
         "dominant": ",".join(a.dominant_features)}
        for a in alerts
    ]).to_csv(out / "alerts.csv", index=False)

    # Scores CSV
    pd.DataFrame(scores, columns=["round", "validator", "score"]).to_csv(
        out / "scores.csv", index=False
    )

    # Feature vectors (per-round summary)
    rows = []
    for fv in fvs:
        for vid, feats in fv.per_validator.items():
            rows.append({"round": fv.round, "validator": vid, **feats,
                          **fv.round_level})
    pd.DataFrame(rows).to_csv(out / "features.csv", index=False)


def run_sweep(cfg: ExperimentConfig, seeds: list[int]) -> list[RunResult]:
    results = []
    for s in seeds:
        cfg_s = ExperimentConfig(**{**cfg.__dict__, "seed": s})
        cfg_s.network = cfg.network
        cfg_s.protocol = cfg.protocol
        cfg_s.validators = cfg.validators
        cfg_s.attack = cfg.attack
        cfg_s.detector = cfg.detector
        results.append(run_single(cfg_s))
    return results
