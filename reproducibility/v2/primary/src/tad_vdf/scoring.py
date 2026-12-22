"""Composite scoring, attribution, and threshold calibration.

Addresses review points:
- Perpetrator vs victim separation: L feeds a separate 'victim score'; it
  does NOT elevate the per-validator perpetrator score.
- Weight learning: PR-AUC-maximising grid search over the simplex, with a
  clean train/validation split provided by the caller.
- Threshold calibration: quantiles of the *benign* score distribution.
- Persistence-K: consecutive persistence required to escalate.
- Baseline poisoning: threshold updates only in explicit calibration mode.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Iterable

import numpy as np


PERP_FEATURES = ("D", "V", "E", "F", "T")
VICTIM_FEATURES = ("L",)


@dataclass
class Weights:
    D: float = 0.25
    V: float = 0.15
    E: float = 0.20
    F: float = 0.10
    T: float = 0.30

    def normalise(self) -> "Weights":
        s = self.D + self.V + self.E + self.F + self.T
        if s <= 0:
            return Weights()
        return Weights(self.D / s, self.V / s, self.E / s, self.F / s, self.T / s)

    def as_dict(self) -> dict[str, float]:
        return {"D": self.D, "V": self.V, "E": self.E, "F": self.F, "T": self.T}


@dataclass
class Thresholds:
    suspicious: float = 0.5
    high: float = 0.7
    critical: float = 0.9


@dataclass
class ScoreResult:
    per_validator: dict[str, float] = field(default_factory=dict)
    per_validator_victim: dict[str, float] = field(default_factory=dict)
    round_score: float = 0.0
    dominant_features: dict[str, list[str]] = field(default_factory=dict)


class Scorer:
    def __init__(self, weights: Weights, lambda_round: float = 0.5):
        self.weights = weights.normalise()
        self.lambda_round = lambda_round

    def score(self, per_validator: dict[str, dict[str, float]],
              round_level: dict[str, float]) -> ScoreResult:
        """Compute per-validator perpetrator scores and a separate round-
        level score.

        Per-validator scores use ONLY per-validator features. Round-
        context terms (V_round, C_round) are used only for the round-
        level score, never for individual validator attribution. This
        prevents noisy rounds from flagging everyone (a bug found in
        v0.2 which produced ~600 false alerts per benign seed).
        """
        res = ScoreResult()
        vals: list[float] = []
        w = self.weights.as_dict()
        for vid, feats in per_validator.items():
            perp = sum(w[f] * feats.get(f, 0.0) for f in PERP_FEATURES)
            score = min(1.0, perp)
            res.per_validator[vid] = score
            res.per_validator_victim[vid] = feats.get("L", 0.0)
            contribs = [(f, w[f] * feats.get(f, 0.0)) for f in PERP_FEATURES]
            contribs.sort(key=lambda x: x[1], reverse=True)
            res.dominant_features[vid] = [f for f, v in contribs[:2] if v > 0.01]
            vals.append(score)
        # Round-level score is a separate quantity for round-level
        # detection. Context terms enter here — not in per-validator.
        round_ctx = 0.5 * round_level.get("V_round", 0.0) + \
                    0.3 * round_level.get("C_round", 0.0) + \
                    0.2 * round_level.get("F_round", 0.0)
        if vals:
            perp_agg = self.lambda_round * max(vals) + \
                       (1 - self.lambda_round) * (sum(vals) / len(vals))
            res.round_score = min(1.0, 0.7 * perp_agg + 0.3 * round_ctx)
        return res


def calibrate_thresholds(benign_scores: Iterable[float],
                          quantiles: dict[str, float],
                          floor: tuple[float, float, float] = (0.10, 0.20, 0.35)
                          ) -> Thresholds:
    """Calibrate thresholds from benign scores.

    Uses quantiles by default but enforces an absolute minimum floor
    per (suspicious, high, critical) level. Design intent for floors:
      - suspicious 0.10: any single feature firing weakly (~0.5) crosses.
      - high 0.20: single feature at 1.0 crosses (typical weight is ~0.20).
      - critical 0.35: requires two features co-firing.

    Without this floor, extremely clean benign runs would produce
    near-zero thresholds that any minor test-time noise trips.
    """
    arr = np.asarray(list(benign_scores))
    if len(arr) == 0:
        return Thresholds(*floor)
    q_susp = float(np.quantile(arr, quantiles.get("suspicious", 0.95)))
    q_high = float(np.quantile(arr, quantiles.get("high", 0.99)))
    q_crit = float(np.quantile(arr, quantiles.get("critical", 0.999)))
    return Thresholds(
        suspicious=max(q_susp, floor[0]),
        high=max(q_high, floor[1]),
        critical=max(q_crit, floor[2]),
    )


def attribute_attack_type(dominant: list[str]) -> str:
    s = set(dominant)
    if {"D", "T"}.issubset(s) or {"D", "V"}.issubset(s):
        return "delayed_proposal_or_selective_propagation"
    if {"V", "T"}.issubset(s):
        return "view_change_abuse"
    if "E" in s and "D" not in s:
        return "early_proof_or_hw_speedup"
    if "F" in s and "V" in s:
        return "equivocation_or_fork_symptom"
    return "mixed_or_uncategorised"


# --------------------------------------------------------------------------
# Weight learning (review point on unspecified optimisation procedure)

def _generate_simplex_grid(step: float = 0.1) -> list[Weights]:
    grid: list[Weights] = []
    values = np.arange(0.0, 1.0 + 1e-9, step)
    for d, v, e, f in itertools.product(values, repeat=4):
        t = 1.0 - (d + v + e + f)
        if -1e-9 <= t <= 1.0 + 1e-9:
            grid.append(Weights(D=float(d), V=float(v), E=float(e),
                                F=float(f), T=float(max(0.0, t))))
    return grid


def learn_weights(
    score_fn_factory,
    train_features: list[tuple[dict[str, dict[str, float]], dict[str, float]]],
    train_labels: list[dict[str, int]],
    objective: str = "pr_auc",
    step: float = 0.2,
) -> Weights:
    """Simple simplex grid search.

    `score_fn_factory(weights)` -> a callable that scores one round.
    `train_labels[i][vid]` = 1 if validator vid is an attacker in round i.
    """
    from sklearn.metrics import average_precision_score, f1_score

    best_w = Weights()
    best_score = -1.0
    for w in _generate_simplex_grid(step=step):
        scorer = Scorer(w)
        y_true: list[int] = []
        y_score: list[float] = []
        for (pv, rl), lbl in zip(train_features, train_labels):
            res = scorer.score(pv, rl)
            for vid, score in res.per_validator.items():
                y_true.append(int(lbl.get(vid, 0)))
                y_score.append(score)
        if not any(y_true):
            continue
        if objective == "pr_auc":
            metric = average_precision_score(y_true, y_score)
        else:
            preds = [1 if s > 0.5 else 0 for s in y_score]
            metric = f1_score(y_true, preds, zero_division=0)
        if metric > best_score:
            best_score = metric
            best_w = w
    return best_w
