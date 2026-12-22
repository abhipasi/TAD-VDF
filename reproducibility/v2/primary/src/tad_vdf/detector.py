"""TAD-VDF detector — top-level runtime component.

Ingests events, extracts features, computes scores, applies persistence,
raises alerts, and produces attribution. Implements the hysteresis rule
for baseline updates (no updates during high-suspicion windows).
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Iterable

from .config import DetectorConfig
from .events import Event, EventType
from .features import FeatureExtractor, FeatureVector
from .scoring import (
    Scorer,
    ScoreResult,
    Thresholds,
    Weights,
    attribute_attack_type,
    calibrate_thresholds,
)


@dataclass
class Alert:
    round: int
    level: str  # 'suspicious' | 'high' | 'critical'
    validator: str | None
    score: float
    dominant_features: list[str]
    probable_attack: str
    is_round_level: bool = False
    victim_score: float = 0.0


@dataclass
class DetectorState:
    thresholds: Thresholds = field(default_factory=Thresholds)
    calibrated: bool = False


class TADVDFDetector:
    def __init__(self, cfg: DetectorConfig, validators: list[str],
                 regions: dict[str, str], stakes: dict[str, float]):
        self.cfg = cfg
        self.validators = validators
        self.extractor = FeatureExtractor(
            validators=validators,
            regions=regions,
            stakes=stakes,
            window_short=cfg.window_short,
            window_long=cfg.window_long,
        )
        # Weight design after v0.4 rebalance:
        # F: equivocation smoking gun (any observation strongly implicates).
        # E: VDF speedup / log tampering (per-validator baseline mismatch).
        # D+V+T: propagation/delay/timeout attacks.
        self.weights = Weights(
            D=cfg.weights.get("D", 0.22),
            V=cfg.weights.get("V", 0.15),
            E=cfg.weights.get("E", 0.22),
            F=cfg.weights.get("F", 0.25),
            T=cfg.weights.get("T", 0.22),
        )
        self.scorer = Scorer(self.weights, lambda_round=cfg.lambda_round)
        self.state = DetectorState()

        # Persistence tracking
        self._recent_scores: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=cfg.persistence_k)
        )
        self._recent_round_scores: deque[float] = deque(maxlen=cfg.persistence_k)

        # For baseline hysteresis
        self._high_suspicion_rounds_remaining: int = 0

        # For calibration mode
        self._calibrate_scores: list[float] = []
        self._current_round: int = -1

    # ------------------------------------------------------------------

    def ingest(self, event: Event) -> None:
        self.extractor.update(event)

    def close_round(self, round_: int) -> tuple[FeatureVector, ScoreResult, list[Alert]]:
        fv = self.extractor.snapshot(round_)
        result = self.scorer.score(fv.per_validator, fv.round_level)
        alerts: list[Alert] = []

        # Calibration mode: accumulate benign scores, no alerts.
        if not self.state.calibrated:
            for _vid, s in result.per_validator.items():
                self._calibrate_scores.append(s)
            self._calibrate_scores.append(result.round_score)
            return fv, result, alerts

        t = self.state.thresholds

        # Per-validator alerts with persistence-K
        for vid, s in result.per_validator.items():
            buf = self._recent_scores[vid]
            buf.append(s)
            if len(buf) < self.cfg.persistence_k:
                continue
            persistent_min = min(buf)
            level = None
            if persistent_min >= t.critical:
                level = "critical"
            elif persistent_min >= t.high:
                level = "high"
            elif persistent_min >= t.suspicious:
                level = "suspicious"
            if level is not None:
                dom = result.dominant_features.get(vid, [])
                alerts.append(Alert(
                    round=round_,
                    level=level,
                    validator=vid,
                    score=s,
                    dominant_features=dom,
                    probable_attack=attribute_attack_type(dom),
                    victim_score=result.per_validator_victim.get(vid, 0.0),
                ))

        # Round-level alert (aggregate)
        self._recent_round_scores.append(result.round_score)
        if len(self._recent_round_scores) == self.cfg.persistence_k:
            pmin = min(self._recent_round_scores)
            level = None
            if pmin >= t.critical:
                level = "critical"
            elif pmin >= t.high:
                level = "high"
            elif pmin >= t.suspicious:
                level = "suspicious"
            if level is not None:
                alerts.append(Alert(
                    round=round_,
                    level=level,
                    validator=None,
                    score=result.round_score,
                    dominant_features=[],
                    probable_attack="round_level_instability",
                    is_round_level=True,
                ))

        # Hysteresis for baseline update: if any high/critical alert this
        # round, freeze baseline for the next N rounds.
        if any(a.level in ("high", "critical") for a in alerts):
            self._high_suspicion_rounds_remaining = self.cfg.baseline_update_hysteresis

        # Freeze the feature extractor's baseline profile when suspicious
        if self._high_suspicion_rounds_remaining > 0:
            # Prevent baseline drift by not letting the extractor refresh
            self.extractor._last_profile_refresh = round_
            self._high_suspicion_rounds_remaining -= 1

        return fv, result, alerts

    # ------------------------------------------------------------------

    def enter_calibration(self) -> None:
        self._calibrate_scores = []
        self.state.calibrated = False

    def finish_calibration(self) -> None:
        if not self._calibrate_scores:
            self.state.thresholds = Thresholds(0.5, 0.7, 0.9)
        else:
            self.state.thresholds = calibrate_thresholds(
                self._calibrate_scores, self.cfg.threshold_quantiles
            )
        self.state.calibrated = True

    def load_thresholds(self, thresholds: Thresholds) -> None:
        self.state.thresholds = thresholds
        self.state.calibrated = True

    # ------------------------------------------------------------------

    def process_stream(self, events: Iterable[Event],
                        n_rounds: int) -> tuple[list[Alert], list[FeatureVector]]:
        alerts_all: list[Alert] = []
        fvs: list[FeatureVector] = []
        # Group events by round
        by_round: dict[int, list[Event]] = defaultdict(list)
        for ev in events:
            by_round[ev.round].append(ev)
        for r in range(n_rounds):
            for ev in by_round.get(r, []):
                self.ingest(ev)
            fv, _res, alerts = self.close_round(r)
            fvs.append(fv)
            alerts_all.extend(alerts)
        return alerts_all, fvs
