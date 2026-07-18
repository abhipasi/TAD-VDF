"""Baseline comparator detectors.

All comparators consume the same FeatureVector stream that TAD-VDF sees,
so the comparison isolates 'protocol-aware scoring' from 'raw feature
availability'. If a reviewer objects that IsolationForest/OCSVM should
see raw event logs, that's an easy follow-up experiment.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np

from .detector import Alert
from .features import FeatureVector


@dataclass
class BaselineAlert:
    round: int
    validator: str | None
    score: float
    detector_name: str


class BaseDetector:
    name = "base"

    def fit(self, benign_fvs: list[FeatureVector]) -> None: ...

    def predict(self, fv: FeatureVector) -> list[BaselineAlert]:
        return []


# --------------------------------------------------------------------------
# 1. View-change threshold

class ViewChangeThresholdDetector(BaseDetector):
    name = "view_change_threshold"

    def __init__(self, threshold: float | None = None, sigma_mult: float = 3.0):
        self.threshold = threshold
        self.sigma_mult = sigma_mult

    def fit(self, benign_fvs: list[FeatureVector]) -> None:
        rates = [fv.round_level.get("V_round", 0.0) for fv in benign_fvs]
        if not rates:
            self.threshold = 0.5
            return
        arr = np.asarray(rates)
        self.threshold = float(np.mean(arr) + self.sigma_mult * np.std(arr))

    def predict(self, fv: FeatureVector) -> list[BaselineAlert]:
        v = fv.round_level.get("V_round", 0.0)
        if self.threshold is None or v <= self.threshold:
            return []
        return [BaselineAlert(round=fv.round, validator=None, score=v,
                              detector_name=self.name)]


# --------------------------------------------------------------------------
# 2. Three-sigma delay rule

class ThreeSigmaDetector(BaseDetector):
    name = "three_sigma"

    def __init__(self):
        self.mu: dict[str, float] = {}
        self.sigma: dict[str, float] = {}

    def fit(self, benign_fvs: list[FeatureVector]) -> None:
        d_series: dict[str, list[float]] = {}
        for fv in benign_fvs:
            for vid, feats in fv.per_validator.items():
                d_series.setdefault(vid, []).append(feats.get("D", 0.0))
        for vid, series in d_series.items():
            arr = np.asarray(series)
            self.mu[vid] = float(np.mean(arr))
            self.sigma[vid] = float(np.std(arr) + 1e-6)

    def predict(self, fv: FeatureVector) -> list[BaselineAlert]:
        alerts = []
        for vid, feats in fv.per_validator.items():
            mu = self.mu.get(vid, 0.0)
            sig = self.sigma.get(vid, 1.0)
            d = feats.get("D", 0.0)
            if d > mu + 3.0 * sig:
                alerts.append(BaselineAlert(round=fv.round, validator=vid,
                                             score=d, detector_name=self.name))
        return alerts


# --------------------------------------------------------------------------
# 3. EWMA change-point on per-validator D

class EWMADetector(BaseDetector):
    name = "ewma"

    def __init__(self, alpha: float = 0.2, threshold_k: float = 3.0):
        self.alpha = alpha
        self.k = threshold_k
        self.state: dict[str, float] = {}
        self.mu: dict[str, float] = {}
        self.sigma: dict[str, float] = {}

    def fit(self, benign_fvs: list[FeatureVector]) -> None:
        d_series: dict[str, list[float]] = {}
        for fv in benign_fvs:
            for vid, feats in fv.per_validator.items():
                d_series.setdefault(vid, []).append(feats.get("D", 0.0))
        for vid, series in d_series.items():
            arr = np.asarray(series)
            self.mu[vid] = float(np.mean(arr))
            self.sigma[vid] = float(np.std(arr) + 1e-6)
            self.state[vid] = self.mu[vid]

    def predict(self, fv: FeatureVector) -> list[BaselineAlert]:
        alerts = []
        for vid, feats in fv.per_validator.items():
            d = feats.get("D", 0.0)
            prev = self.state.get(vid, self.mu.get(vid, 0.0))
            new = self.alpha * d + (1 - self.alpha) * prev
            self.state[vid] = new
            if new > self.mu.get(vid, 0.0) + self.k * self.sigma.get(vid, 1.0):
                alerts.append(BaselineAlert(round=fv.round, validator=vid,
                                             score=new, detector_name=self.name))
        return alerts


# --------------------------------------------------------------------------
# 4. Isolation Forest on flattened per-validator features

class IsolationForestDetector(BaseDetector):
    name = "isolation_forest"

    def __init__(self, contamination: float = 0.05, random_state: int = 42):
        from sklearn.ensemble import IsolationForest
        self.contamination = contamination
        self.model = IsolationForest(contamination=contamination,
                                      random_state=random_state)
        self._fitted = False

    def _fv_to_matrix(self, fvs: list[FeatureVector]) -> tuple[np.ndarray, list[tuple[int, str]]]:
        rows = []
        keys = []
        for fv in fvs:
            for vid, feats in fv.per_validator.items():
                rows.append([feats.get(k, 0.0) for k in ("D", "V", "E", "F", "T", "L")])
                keys.append((fv.round, vid))
        return np.asarray(rows), keys

    def fit(self, benign_fvs: list[FeatureVector]) -> None:
        X, _ = self._fv_to_matrix(benign_fvs)
        if len(X) == 0:
            return
        self.model.fit(X)
        self._fitted = True

    def predict(self, fv: FeatureVector) -> list[BaselineAlert]:
        if not self._fitted:
            return []
        X, keys = self._fv_to_matrix([fv])
        if len(X) == 0:
            return []
        pred = self.model.predict(X)
        scores = -self.model.score_samples(X)
        return [BaselineAlert(round=r, validator=v, score=float(s),
                               detector_name=self.name)
                for (r, v), p, s in zip(keys, pred, scores) if p == -1]


# --------------------------------------------------------------------------
# 5. One-Class SVM

class OCSVMDetector(BaseDetector):
    name = "ocsvm"

    def __init__(self, nu: float = 0.05):
        from sklearn.svm import OneClassSVM
        self.model = OneClassSVM(nu=nu, kernel="rbf", gamma="scale")
        self._fitted = False

    def _fv_to_matrix(self, fvs: list[FeatureVector]) -> tuple[np.ndarray, list[tuple[int, str]]]:
        rows = []
        keys = []
        for fv in fvs:
            for vid, feats in fv.per_validator.items():
                rows.append([feats.get(k, 0.0) for k in ("D", "V", "E", "F", "T", "L")])
                keys.append((fv.round, vid))
        return np.asarray(rows), keys

    def fit(self, benign_fvs: list[FeatureVector]) -> None:
        X, _ = self._fv_to_matrix(benign_fvs)
        if len(X) == 0:
            return
        self.model.fit(X)
        self._fitted = True

    def predict(self, fv: FeatureVector) -> list[BaselineAlert]:
        if not self._fitted:
            return []
        X, keys = self._fv_to_matrix([fv])
        if len(X) == 0:
            return []
        pred = self.model.predict(X)
        scores = -self.model.score_samples(X)
        return [BaselineAlert(round=r, validator=v, score=float(s),
                               detector_name=self.name)
                for (r, v), p, s in zip(keys, pred, scores) if p == -1]


# --------------------------------------------------------------------------

BASELINE_REGISTRY = {
    "view_change_threshold": ViewChangeThresholdDetector,
    "three_sigma": ThreeSigmaDetector,
    "ewma": EWMADetector,
    "isolation_forest": IsolationForestDetector,
    "ocsvm": OCSVMDetector,
}


# --------------------------------------------------------------------------
# Raw-observation comparator group
#
# The comparators above receive the same D/V/E/F/T/L feature vectors that
# TAD-VDF sees. That comparison tests scoring-model differences but not the
# value of TAD-VDF's protocol-aware feature engineering.
#
# The raw-observation comparators below receive simpler per-round
# operational measurements — proposal latency, VDF duration, timeout count,
# view-change rate, commit latency — that a naive operational monitoring
# system would collect. This isolates the contribution of TAD-VDF's
# feature-engineering step separately from its scoring model.
#
# The paper should report both comparator groups.

from collections import defaultdict as _dd

from .events import Event, EventType


def extract_raw_observations(events: list[Event], n_rounds: int,
                              validators: list[str]) -> list[dict[str, float]]:
    """Return a per-round dict of raw operational measurements.

    Fields per round:
      proposal_latency_ms   — max PROPOSAL_RECEIVED minus PROPOSAL_CREATED,
                              zero if no proposal delivered
      vdf_duration_ms       — mean of VDF_COMPLETED elapsed_ms this round
      n_timeouts            — count of TIMEOUT_GENERATED events
      n_view_changes        — count of VIEW_CHANGE events
      commit_latency_ms     — COMMIT time minus round start, or round_timeout
      n_forks               — count of CONFLICTING_PROPOSAL events
    """
    per_round: list[dict[str, float]] = [
        {"proposal_latency_ms": 0.0, "vdf_duration_ms": 0.0,
         "n_timeouts": 0.0, "n_view_changes": 0.0,
         "commit_latency_ms": 0.0, "n_forks": 0.0}
        for _ in range(n_rounds)
    ]
    round_start_ms: dict[int, float] = {}
    proposal_created: dict[tuple[int, str], float] = {}
    vdf_times: dict[int, list[float]] = _dd(list)
    max_prop_latency: dict[int, float] = _dd(float)
    commit_time: dict[int, float] = {}

    for e in events:
        r = e.round
        if r >= n_rounds:
            continue
        if e.event_type == EventType.VDF_SEED_RELEASED:
            round_start_ms.setdefault(r, e.timestamp_mono_ms)
        elif e.event_type == EventType.VDF_COMPLETED:
            elapsed = e.payload.get("elapsed_ms")
            if elapsed is not None:
                vdf_times[r].append(float(elapsed))
        elif e.event_type == EventType.PROPOSAL_CREATED:
            leader = e.payload.get("leader") or e.origin_node
            proposal_created[(r, leader)] = e.timestamp_mono_ms
        elif e.event_type == EventType.PROPOSAL_RECEIVED:
            leader = e.payload.get("leader") or e.payload.get("src")
            created = proposal_created.get((r, leader))
            if created is not None:
                lat = e.timestamp_mono_ms - created
                if lat > max_prop_latency[r]:
                    max_prop_latency[r] = lat
        elif e.event_type == EventType.TIMEOUT_GENERATED:
            per_round[r]["n_timeouts"] += 1
        elif e.event_type == EventType.VIEW_CHANGE:
            per_round[r]["n_view_changes"] += 1
        elif e.event_type == EventType.COMMIT:
            commit_time[r] = e.timestamp_mono_ms
        elif e.event_type == EventType.CONFLICTING_PROPOSAL:
            per_round[r]["n_forks"] += 1

    for r in range(n_rounds):
        if vdf_times[r]:
            per_round[r]["vdf_duration_ms"] = sum(vdf_times[r]) / len(vdf_times[r])
        per_round[r]["proposal_latency_ms"] = max_prop_latency[r]
        if r in commit_time and r in round_start_ms:
            per_round[r]["commit_latency_ms"] = commit_time[r] - round_start_ms[r]
        elif r in round_start_ms:
            per_round[r]["commit_latency_ms"] = 3000.0  # timeout
    return per_round


RAW_FEATURES = ("proposal_latency_ms", "vdf_duration_ms", "n_timeouts",
                "n_view_changes", "commit_latency_ms", "n_forks")


class RawObservationDetector(BaseDetector):
    """Base class for raw-observation comparators.

    Subclasses call `fit_raw(raw_features)` and `predict_raw(round, raw)`.
    They cannot use FeatureVector.
    """
    name = "raw_base"

    def fit(self, benign_fvs: list[FeatureVector]) -> None:
        raise NotImplementedError("Raw detectors use fit_raw()")

    def predict(self, fv: FeatureVector) -> list[BaselineAlert]:
        raise NotImplementedError("Raw detectors use predict_raw()")

    def fit_raw(self, raw: list[dict[str, float]]) -> None: ...
    def predict_raw(self, round_: int, raw: dict[str, float]) -> list[BaselineAlert]:
        return []


class ThreeSigmaRawDetector(RawObservationDetector):
    name = "three_sigma_raw"

    def __init__(self):
        self.mu: dict[str, float] = {}
        self.sigma: dict[str, float] = {}

    def fit_raw(self, raw: list[dict[str, float]]) -> None:
        for f in RAW_FEATURES:
            vals = np.asarray([r[f] for r in raw])
            self.mu[f] = float(vals.mean())
            self.sigma[f] = float(vals.std() + 1e-6)

    def predict_raw(self, round_: int, raw: dict[str, float]) -> list[BaselineAlert]:
        for f in RAW_FEATURES:
            if raw[f] > self.mu.get(f, 0.0) + 3.0 * self.sigma.get(f, 1.0):
                return [BaselineAlert(round=round_, validator=None,
                                       score=float(raw[f]), detector_name=self.name)]
        return []


class EWMARawDetector(RawObservationDetector):
    name = "ewma_raw"

    def __init__(self, alpha: float = 0.2, k: float = 3.0):
        self.alpha = alpha; self.k = k
        self.mu: dict[str, float] = {}
        self.sigma: dict[str, float] = {}
        self.state: dict[str, float] = {}

    def fit_raw(self, raw: list[dict[str, float]]) -> None:
        for f in RAW_FEATURES:
            vals = np.asarray([r[f] for r in raw])
            self.mu[f] = float(vals.mean())
            self.sigma[f] = float(vals.std() + 1e-6)
            self.state[f] = self.mu[f]

    def predict_raw(self, round_: int, raw: dict[str, float]) -> list[BaselineAlert]:
        alerts = []
        for f in RAW_FEATURES:
            new = self.alpha * raw[f] + (1 - self.alpha) * self.state.get(f, 0.0)
            self.state[f] = new
            if new > self.mu.get(f, 0.0) + self.k * self.sigma.get(f, 1.0):
                alerts.append(BaselineAlert(round=round_, validator=None,
                                             score=float(new), detector_name=self.name))
        return alerts[:1]  # at most one alert per round


class ViewChangeRawDetector(RawObservationDetector):
    name = "view_change_raw"

    def __init__(self, sigma_mult: float = 3.0):
        self.threshold: float = 0.0
        self.sigma_mult = sigma_mult

    def fit_raw(self, raw: list[dict[str, float]]) -> None:
        vals = np.asarray([r["n_view_changes"] for r in raw])
        self.threshold = float(vals.mean() + self.sigma_mult * vals.std())

    def predict_raw(self, round_: int, raw: dict[str, float]) -> list[BaselineAlert]:
        if raw["n_view_changes"] > self.threshold:
            return [BaselineAlert(round=round_, validator=None,
                                   score=raw["n_view_changes"],
                                   detector_name=self.name)]
        return []


class IsolationForestRawDetector(RawObservationDetector):
    name = "isolation_forest_raw"

    def __init__(self, contamination: float = 0.05, random_state: int = 42):
        from sklearn.ensemble import IsolationForest
        self.model = IsolationForest(contamination=contamination,
                                      random_state=random_state)
        self._fitted = False

    def fit_raw(self, raw: list[dict[str, float]]) -> None:
        X = np.asarray([[r[f] for f in RAW_FEATURES] for r in raw])
        if len(X) > 0:
            self.model.fit(X)
            self._fitted = True

    def predict_raw(self, round_: int, raw: dict[str, float]) -> list[BaselineAlert]:
        if not self._fitted:
            return []
        x = np.asarray([[raw[f] for f in RAW_FEATURES]])
        pred = self.model.predict(x)[0]
        if pred == -1:
            score = float(-self.model.score_samples(x)[0])
            return [BaselineAlert(round=round_, validator=None, score=score,
                                   detector_name=self.name)]
        return []


class OCSVMRawDetector(RawObservationDetector):
    name = "ocsvm_raw"

    def __init__(self, nu: float = 0.05):
        from sklearn.svm import OneClassSVM
        self.model = OneClassSVM(nu=nu, kernel="rbf", gamma="scale")
        self._fitted = False

    def fit_raw(self, raw: list[dict[str, float]]) -> None:
        X = np.asarray([[r[f] for f in RAW_FEATURES] for r in raw])
        if len(X) > 0:
            self.model.fit(X)
            self._fitted = True

    def predict_raw(self, round_: int, raw: dict[str, float]) -> list[BaselineAlert]:
        if not self._fitted:
            return []
        x = np.asarray([[raw[f] for f in RAW_FEATURES]])
        pred = self.model.predict(x)[0]
        if pred == -1:
            score = float(-self.model.score_samples(x)[0])
            return [BaselineAlert(round=round_, validator=None, score=score,
                                   detector_name=self.name)]
        return []


RAW_BASELINE_REGISTRY = {
    "three_sigma_raw": ThreeSigmaRawDetector,
    "ewma_raw": EWMARawDetector,
    "view_change_raw": ViewChangeRawDetector,
    "isolation_forest_raw": IsolationForestRawDetector,
    "ocsvm_raw": OCSVMRawDetector,
}
