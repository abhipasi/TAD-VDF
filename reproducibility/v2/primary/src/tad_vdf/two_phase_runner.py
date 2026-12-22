"""Two-phase experiment runner.

Enforces held-out test evaluation as required by the review:

  Phase 1 — run_calibration(cfg, calib_seeds) → CalibrationBundle
            Runs simulator on benign portions (or benign-only runs) and
            fits: TAD-VDF thresholds, TAD-VDF weights, baseline profile,
            IF/OCSVM/3σ/EWMA/view-change comparator parameters.
            Writes bundle to disk.

  Phase 2 — run_test(cfg, test_seeds, bundle) → list[RunResult]
            Runs simulator on test seeds (which may include the attack
            window) and evaluates using the frozen bundle. Never mutates
            bundle. Never uses test seeds to inform calibration.

For backward compatibility, `run_single()` still exists but is a
convenience wrapper that runs calibration and test on the same seed
inside a single call (marked as such in output). Publication-quality
metrics MUST use the two-phase pipeline.
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .baselines import BASELINE_REGISTRY, BaseDetector, BaselineAlert
from .calibration import CalibrationBundle
from .config import ExperimentConfig
from .detector import Alert, TADVDFDetector
from .events import Event
from .features import FeatureVector
from .metrics import GroundTruth, Metrics, evaluate, ground_truth_from_manifest
from .pipeline import LabelledManifest, PublicEventStream, SimulationOutput
from .scoring import Thresholds, Weights, calibrate_thresholds
from .simulator import Simulator


# ---------------------------------------------------------------------------
# Simulator → public+manifest wrapper

def simulate(cfg: ExperimentConfig) -> SimulationOutput:
    """Run the simulator and return (public events, labelled manifest)."""
    sim = Simulator(cfg)
    events = sim.run()
    all_validators = list(sim.validators.keys())
    manifest = LabelledManifest(
        attack_id=cfg.attack.attack_id,
        onset_round=cfg.attack.onset_round,
        duration_rounds=cfg.attack.duration_rounds,
        target_validators=list(cfg.attack.target_validators),
        all_validators=all_validators,
        n_rounds=cfg.n_rounds,
    )
    public = PublicEventStream(events)
    return SimulationOutput(public=public, manifest=manifest)


# ---------------------------------------------------------------------------
# Phase 1: calibration

def _build_detector_for_calibration(
    cfg: ExperimentConfig, validators: list[str],
    regions: dict[str, str], stakes: dict[str, float],
) -> TADVDFDetector:
    det = TADVDFDetector(cfg.detector, validators, regions=regions, stakes=stakes)
    det.enter_calibration()
    return det


def run_calibration(
    cfg: ExperimentConfig, calibration_seeds: list[int],
    force_benign: bool = True,
) -> CalibrationBundle:
    """Fit thresholds, weights, baseline profile, and comparator models
    from calibration seeds.

    Memory-optimised single-pass version. One simulator run per seed.
    Extracts TAD-VDF features + raw observations from the same event
    stream. Explicitly drops the simulator and event log after each seed
    so peak memory stays bounded by one run's worth of events (~2 GB
    for a 3000-round × 20-validator config on 8 GB workers).
    """
    import gc
    from .baselines import RAW_BASELINE_REGISTRY, extract_raw_observations
    from .config import AttackConfig

    n_events_total = 0
    n_rounds_total = 0

    calib_scores_pool: list[float] = []
    calib_feature_vectors: list[FeatureVector] = []
    calib_raw_obs: list[dict[str, float]] = []
    detector_for_state: TADVDFDetector | None = None

    for seed_idx, seed in enumerate(calibration_seeds, 1):
        cfg_seed = ExperimentConfig(**{**cfg.__dict__})
        cfg_seed.network = cfg.network
        cfg_seed.protocol = cfg.protocol
        cfg_seed.validators = cfg.validators
        cfg_seed.detector = cfg.detector
        cfg_seed.seed = seed
        if force_benign:
            cfg_seed.attack = AttackConfig(attack_id="none")
        else:
            cfg_seed.attack = cfg.attack

        import time as _time
        _t0 = _time.perf_counter()
        print(f"    calib seed {seed_idx}/{len(calibration_seeds)}: simulating "
              f"({cfg_seed.n_rounds} rounds × {cfg_seed.validators.n_validators} "
              f"validators)…", flush=True)

        # Single simulation
        sim = Simulator(cfg_seed)
        events = sim.run()
        validators = list(sim.validators.keys())
        regions = {v.id: v.region for v in sim.validators.values()}
        stakes = {v.id: v.stake for v in sim.validators.values()}
        all_validators = list(sim.validators.keys())
        print(f"      sim done: {len(events):,} events in "
              f"{_time.perf_counter() - _t0:.1f}s", flush=True)

        n_events_total += len(events)
        n_rounds_total += cfg_seed.n_rounds

        # 1) Extract raw observations from the event log directly
        raw_obs = extract_raw_observations(events, cfg_seed.n_rounds,
                                           all_validators)
        calib_raw_obs.extend(raw_obs)
        # We don't need raw_obs after this — drop reference
        del raw_obs

        # 2) Feed events to the TAD-VDF detector in time order
        detector = _build_detector_for_calibration(cfg_seed, validators,
                                                    regions, stakes)
        # Stream events by round without building a large by-round dict.
        # Events are already in time order because heapq pops them that way.
        current_round = -1
        for e in events:
            if e.round != current_round:
                # Flush any rounds we've skipped (rare but possible in
                # timeout/view-change scenarios)
                while current_round < e.round:
                    if current_round >= 0:
                        fv, res, _ = detector.close_round(current_round)
                        calib_feature_vectors.append(fv)
                        for _vid, s in res.per_validator.items():
                            calib_scores_pool.append(s)
                        calib_scores_pool.append(res.round_score)
                    current_round += 1
            detector.ingest(e.strip_label())
        # Close the final round
        if current_round >= 0:
            fv, res, _ = detector.close_round(current_round)
            calib_feature_vectors.append(fv)
            for _vid, s in res.per_validator.items():
                calib_scores_pool.append(s)
            calib_scores_pool.append(res.round_score)

        if seed == 1008 and force_benign:
            import pickle
            target = Path(cfg.output_dir) / cfg.experiment_id / "alternate_1008.pkl"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(pickle.dumps(detector.extractor.profiler.snapshot()))
        detector_for_state = detector

        # Explicit cleanup — drop everything we no longer need before the
        # next seed. Without this, the 8 GB workers OOM.
        del events, sim
        gc.collect()
        print(f"      calib seed {seed_idx} complete "
              f"({_time.perf_counter() - _t0:.1f}s total)", flush=True)

    if detector_for_state is None:
        raise ValueError("No calibration seeds provided")

    # Freeze thresholds from pooled benign scores
    frozen_thresholds = calibrate_thresholds(
        calib_scores_pool, cfg.detector.threshold_quantiles
    )
    frozen_weights = detector_for_state.weights
    frozen_profile = detector_for_state.extractor.profiler.snapshot()

    # Fit feature-matched comparator baselines
    fitted_models: dict[str, BaseDetector] = {}
    for name, cls in BASELINE_REGISTRY.items():
        model = cls()
        model.fit(calib_feature_vectors)
        fitted_models[name] = model

    # Fit raw-observation comparator baselines
    for name, cls in RAW_BASELINE_REGISTRY.items():
        model = cls()
        model.fit_raw(calib_raw_obs)
        fitted_models[name] = model

    # Drop the big calibration buffers before returning
    del calib_feature_vectors, calib_raw_obs, calib_scores_pool
    gc.collect()

    return CalibrationBundle(
        experiment_id=cfg.experiment_id,
        calibration_seeds=list(calibration_seeds),
        tad_vdf_thresholds=frozen_thresholds,
        tad_vdf_weights=frozen_weights,
        tad_vdf_baseline_profile=frozen_profile,
        fitted_baseline_models=fitted_models,
        n_calib_rounds_total=n_rounds_total,
        n_calib_events_total=n_events_total,
    )


# ---------------------------------------------------------------------------
# Phase 2: test evaluation with frozen bundle

@dataclass
class RunResult:
    experiment_id: str
    seed: int
    phase: str  # 'calibration', 'test', or 'legacy_single'
    tad_vdf_metrics: Metrics
    baseline_metrics: dict[str, Metrics] = field(default_factory=dict)
    wallclock_s: float = 0.0
    n_events: int = 0
    detector_ms_per_event: float = 0.0


def _baseline_alerts_to_alerts(bas: list[BaselineAlert]) -> list[Alert]:
    return [Alert(round=a.round, level="high", validator=a.validator,
                   score=a.score, dominant_features=[],
                   probable_attack=a.detector_name)
             for a in bas]


def run_test(
    cfg: ExperimentConfig, test_seeds: list[int],
    bundle: CalibrationBundle,
    write_results: bool = True,
) -> list[RunResult]:
    """Evaluate on test seeds using the frozen calibration bundle.

    Never mutates the bundle. Never uses test-seed information to inform
    thresholds, weights, or baseline profiles.
    """
    import gc
    from .baselines import extract_raw_observations
    from .scoring import Scorer

    results: list[RunResult] = []
    from copy import deepcopy
    if cfg.experiment_id != bundle.experiment_id or set(test_seeds).intersection(bundle.calibration_seeds):
        raise ValueError("Wrong calibration bundle or overlapping seeds")
    if len(set(test_seeds)) != len(test_seeds):
        raise ValueError("Duplicate test seeds")
    for seed in test_seeds:
        models = deepcopy(bundle.fitted_baseline_models)
        cfg_seed = ExperimentConfig(**{**cfg.__dict__})
        cfg_seed.network = cfg.network
        cfg_seed.protocol = cfg.protocol
        cfg_seed.validators = cfg.validators
        cfg_seed.attack = cfg.attack
        cfg_seed.detector = cfg.detector
        cfg_seed.seed = seed

        t_start = time.perf_counter()

        # Run simulator
        sim = Simulator(cfg_seed)
        events = sim.run()
        validators = list(sim.validators.keys())
        regions = {v.id: v.region for v in sim.validators.values()}
        stakes = {v.id: v.stake for v in sim.validators.values()}
        all_validators = list(sim.validators.keys())

        # Manifest
        manifest = LabelledManifest(
            attack_id=cfg_seed.attack.attack_id,
            onset_round=cfg_seed.attack.onset_round,
            duration_rounds=cfg_seed.attack.duration_rounds,
            target_validators=list(cfg_seed.attack.target_validators),
            all_validators=all_validators,
            n_rounds=cfg_seed.n_rounds,
        )

        # Build detector with frozen state
        detector = TADVDFDetector(cfg_seed.detector, validators,
                                   regions=regions, stakes=stakes)
        detector.load_thresholds(bundle.tad_vdf_thresholds)
        detector.weights = bundle.tad_vdf_weights
        detector.scorer = Scorer(bundle.tad_vdf_weights,
                                  lambda_round=cfg_seed.detector.lambda_round)
        detector.extractor._current_profile = bundle.tad_vdf_baseline_profile
        detector.extractor.profile_frozen = True

        # Stream events through detector (no buffering)
        all_alerts: list[Alert] = []
        all_scores: list[tuple[int, str, float]] = []
        all_fvs: list[FeatureVector] = []
        current_round = -1
        n_events = len(events)
        detector_start = time.perf_counter()
        for e in events:
            if e.round != current_round:
                while current_round < e.round:
                    if current_round >= 0:
                        fv, res, alerts = detector.close_round(current_round)
                        all_fvs.append(fv)
                        all_alerts.extend(alerts)
                        for vid, score in res.per_validator.items():
                            all_scores.append((current_round, vid, score))
                    current_round += 1
            detector.ingest(e.strip_label())
        if current_round >= 0:
            fv, res, alerts = detector.close_round(current_round)
            all_fvs.append(fv)
            all_alerts.extend(alerts)
            for vid, score in res.per_validator.items():
                all_scores.append((current_round, vid, score))
        detector_elapsed = time.perf_counter() - detector_start

        # Extract raw observations before dropping events
        raw_obs = extract_raw_observations(events, cfg_seed.n_rounds,
                                           all_validators)

        # Now we can drop the event log
        elapsed_ms = sim.time_ms
        del events, sim
        gc.collect()

        gt = ground_truth_from_manifest(manifest)
        tv_metrics = evaluate(
            alerts=all_alerts, gt=gt, all_validators=validators,
            n_rounds=cfg_seed.n_rounds, all_scores=all_scores,
        )

        # Baselines using frozen fitted models
        baseline_metrics: dict[str, Metrics] = {}
        for name, model in models.items():
            if name.endswith("_raw"):
                continue
            bas_alerts: list[BaselineAlert] = []
            for fv in all_fvs:
                bas_alerts.extend(model.predict(fv))
            as_alerts = _baseline_alerts_to_alerts(bas_alerts)
            baseline_metrics[name] = evaluate(
                alerts=as_alerts, gt=gt, all_validators=validators,
                n_rounds=cfg_seed.n_rounds, all_scores=None,
            )
        for name, model in models.items():
            if not name.endswith("_raw"):
                continue
            bas_alerts_raw: list[BaselineAlert] = []
            for r_idx, raw in enumerate(raw_obs):
                bas_alerts_raw.extend(model.predict_raw(r_idx, raw))
            as_alerts_raw = _baseline_alerts_to_alerts(bas_alerts_raw)
            baseline_metrics[name] = evaluate(
                alerts=as_alerts_raw, gt=gt, all_validators=validators,
                n_rounds=cfg_seed.n_rounds, all_scores=None,
            )

        result = RunResult(
            experiment_id=cfg_seed.experiment_id,
            seed=seed,
            phase="test",
            tad_vdf_metrics=tv_metrics,
            baseline_metrics=baseline_metrics,
            wallclock_s=time.perf_counter() - t_start,
            n_events=n_events,
            detector_ms_per_event=(detector_elapsed * 1000.0) / max(1, n_events),
        )
        results.append(result)
        if write_results:
            _write_result(cfg_seed, result, all_alerts, all_scores, all_fvs)
            out = Path(cfg_seed.output_dir) / cfg_seed.experiment_id / f"seed_{seed}"
            (out / "exposure.json").write_text(json.dumps({"simulated_ms": elapsed_ms}))

        # Drop test-phase buffers before next seed
        del all_alerts, all_scores, all_fvs, raw_obs
        gc.collect()

    return results


def _write_result(cfg: ExperimentConfig, result: RunResult,
                   alerts: list[Alert], scores: list[tuple[int, str, float]],
                   fvs: list[FeatureVector]) -> None:
    out = Path(cfg.output_dir) / cfg.experiment_id / f"seed_{cfg.seed}"
    out.mkdir(parents=True, exist_ok=True)
    summary = {
        "experiment_id": cfg.experiment_id,
        "seed": cfg.seed,
        "phase": result.phase,
        "attack_id": cfg.attack.attack_id,
        "n_events": result.n_events,
        "wallclock_s": result.wallclock_s,
        "detector_ms_per_event": result.detector_ms_per_event,
        "tad_vdf": result.tad_vdf_metrics.as_dict(),
        "baselines": {k: v.as_dict() for k, v in result.baseline_metrics.items()},
    }
    with open(out / "summary.json", "w") as f:
        json.dump(summary, f, indent=2, default=str)
    pd.DataFrame([
        {"round": a.round, "level": a.level, "validator": a.validator,
         "score": a.score, "attack_type": a.probable_attack,
         "dominant": ",".join(a.dominant_features)}
        for a in alerts
    ]).to_csv(out / "alerts.csv", index=False)
    pd.DataFrame(scores, columns=["round", "validator", "score"]).to_csv(
        out / "scores.csv", index=False
    )
    rows = []
    for fv in fvs:
        for vid, feats in fv.per_validator.items():
            rows.append({"round": fv.round, "validator": vid, **feats,
                          **fv.round_level})
    pd.DataFrame(rows).to_csv(out / "features.csv", index=False)


# ---------------------------------------------------------------------------
# Backwards-compat single-shot runner (development only)

def run_single_legacy(cfg: ExperimentConfig) -> RunResult:
    """Legacy single-run mode. Calibrates + evaluates on the same seed.

    Not for publication metrics. Use for development iteration only.
    Retained so old scripts and tests continue to work.
    """
    from .runner import run_single as _run_single
    r_old = _run_single(cfg)
    return RunResult(
        experiment_id=r_old.experiment_id, seed=r_old.seed,
        phase="legacy_single",
        tad_vdf_metrics=r_old.tad_vdf_metrics,
        baseline_metrics=r_old.baseline_metrics,
        wallclock_s=r_old.wallclock_s,
        n_events=r_old.n_events,
        detector_ms_per_event=r_old.detector_ms_per_event,
    )
