"""Evaluation metrics.

Ground-truth policy (review point):
- Positive = a (validator, round) pair where the validator is a
  perpetrator in a currently active attack.
- Round-level positive = a round where any perpetrator is active.

Detection delay = first round with a persistent alert MINUS attack onset.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

from .detector import Alert
from .events import Event, SubjectRole


@dataclass
class GroundTruth:
    """Per (round, validator) pairs, plus round-level attack windows."""
    perp_pairs: set[tuple[int, str]] = field(default_factory=set)
    attack_rounds: set[int] = field(default_factory=set)
    attack_onset_round: int | None = None
    attack_id: str = "none"


@dataclass
class Metrics:
    precision: float = 0.0
    recall: float = 0.0
    f1: float = 0.0
    pr_auc: float = 0.0
    roc_auc: float = 0.0
    fpr: float = 0.0
    tpr: float = 0.0
    detection_delay_rounds: int | None = None
    top1_attribution: float = 0.0
    top3_attribution: float = 0.0
    # Round-level detection: was ANY alert fired in an attack round?
    # This is the metric that raw-observation detectors are actually
    # capable of; feature-matched detectors also perform well on it.
    # Reported so raw comparators can be scored on the task they can do.
    round_level_precision: float = 0.0
    round_level_recall: float = 0.0
    round_level_f1: float = 0.0
    # Two separate false-accusation rates (round-level context alerts are
    # excluded from both denominators — they don't attribute a validator).
    far_validator: float = 0.0
    far_alert: float = 0.0
    n_positives: int = 0
    n_negatives: int = 0

    def as_dict(self) -> dict:
        return {
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
            "pr_auc": self.pr_auc,
            "roc_auc": self.roc_auc,
            "fpr": self.fpr,
            "tpr": self.tpr,
            "detection_delay_rounds": self.detection_delay_rounds,
            "top1_attribution": self.top1_attribution,
            "top3_attribution": self.top3_attribution,
            "round_level_precision": self.round_level_precision,
            "round_level_recall": self.round_level_recall,
            "round_level_f1": self.round_level_f1,
            "far_validator": self.far_validator,
            "far_alert": self.far_alert,
            "n_positives": self.n_positives,
            "n_negatives": self.n_negatives,
        }


def extract_ground_truth(
    attack_id: str,
    onset: int,
    duration: int,
    target_validators: list[str],
) -> GroundTruth:
    """Build ground truth directly from the experiment config.

    A validator is labelled a perpetrator for every (round, validator)
    pair in the attack window. This is the clean interpretation the
    review recommended (per (validator, round) pair labels).
    """
    gt = GroundTruth(attack_onset_round=onset, attack_id=attack_id)
    if attack_id == "none" or not target_validators:
        return gt
    for r in range(onset, onset + duration):
        gt.attack_rounds.add(r)
        for v in target_validators:
            gt.perp_pairs.add((r, v))
    return gt


def ground_truth_from_manifest(manifest) -> GroundTruth:
    """Build a GroundTruth from a LabelledManifest.

    This is the preferred entry point — the manifest is the authoritative
    source of labels, isolated from the event stream by design.
    """
    return extract_ground_truth(
        attack_id=manifest.attack_id,
        onset=manifest.onset_round,
        duration=manifest.duration_rounds,
        target_validators=manifest.target_validators,
    )


def evaluate(
    alerts: list[Alert],
    gt: GroundTruth,
    all_validators: list[str],
    n_rounds: int,
    all_scores: list[tuple[int, str, float]] | None = None,
) -> Metrics:
    """
    all_scores optionally supplies (round, validator, score) tuples for
    every round/validator pair. Enables PR-AUC and ROC-AUC.
    """
    m = Metrics()

    positives = gt.perp_pairs
    all_pairs = {(r, v) for r in range(n_rounds) for v in all_validators}
    negatives = all_pairs - positives

    m.n_positives = len(positives)
    m.n_negatives = len(negatives)

    # Predictions from alerts (validator-level, high or critical)
    predicted_positives = {(a.round, a.validator) for a in alerts
                            if a.validator is not None
                            and a.level in ("high", "critical")}

    tp = len(predicted_positives & positives)
    fp = len(predicted_positives & negatives)
    fn = len(positives - predicted_positives)
    tn = len(negatives - predicted_positives)

    m.precision = tp / max(1, tp + fp)
    m.recall = tp / max(1, tp + fn)
    m.f1 = 2 * m.precision * m.recall / max(1e-9, m.precision + m.recall)
    m.fpr = fp / max(1, fp + tn)
    m.tpr = m.recall

    # PR/ROC-AUC from full score tuples
    if all_scores:
        y_true = []
        y_score = []
        for r, v, s in all_scores:
            y_true.append(1 if (r, v) in positives else 0)
            y_score.append(s)
        if sum(y_true) > 0 and sum(y_true) < len(y_true):
            m.pr_auc = float(average_precision_score(y_true, y_score))
            m.roc_auc = float(roc_auc_score(y_true, y_score))

    # Detection delay: first high/critical alert after onset
    if gt.attack_onset_round is not None:
        first = None
        for a in alerts:
            if a.round >= gt.attack_onset_round and a.level in ("high", "critical"):
                first = a.round
                break
        if first is not None:
            m.detection_delay_rounds = first - gt.attack_onset_round

    # Attribution: for each attack round, rank validators by score.
    if all_scores:
        # Build score map by round
        by_round: dict[int, list[tuple[str, float]]] = {}
        for r, v, s in all_scores:
            by_round.setdefault(r, []).append((v, s))
        top1_hits = 0
        top3_hits = 0
        n_attack_rounds = 0
        for r in gt.attack_rounds:
            attackers_in_round = {v for (rr, v) in gt.perp_pairs if rr == r}
            if not attackers_in_round:
                continue
            n_attack_rounds += 1
            ranked = sorted(by_round.get(r, []), key=lambda x: x[1], reverse=True)
            top1 = {ranked[0][0]} if ranked else set()
            top3 = {v for v, _ in ranked[:3]}
            if top1 & attackers_in_round:
                top1_hits += 1
            if top3 & attackers_in_round:
                top3_hits += 1
        m.top1_attribution = top1_hits / max(1, n_attack_rounds)
        m.top3_attribution = top3_hits / max(1, n_attack_rounds)

    # False-accusation rates. Round-level context alerts (validator=None or
    # is_round_level=True) are EXCLUDED from both denominators — they don't
    # attribute a specific validator, so they can't be false-accusation events.
    attribution_alerts = [a for a in alerts
                          if a.validator is not None
                          and not getattr(a, "is_round_level", False)
                          and a.level in ("high", "critical")]

    # far_alert: fraction of attribution alerts that name an honest validator
    if attribution_alerts:
        honest_hits = sum(
            1 for a in attribution_alerts
            if (a.round, a.validator) not in positives
        )
        m.far_alert = honest_hits / len(attribution_alerts)
    else:
        m.far_alert = 0.0

    # far_validator: fraction of honest validators that were flagged at any
    # point in the run (deduplicated per validator per run)
    attacker_ids = {v for (_r, v) in positives}
    honest_ids = set(all_validators) - attacker_ids
    if honest_ids:
        flagged_honest = {a.validator for a in attribution_alerts
                          if a.validator in honest_ids}
        m.far_validator = len(flagged_honest) / len(honest_ids)
    else:
        m.far_validator = 0.0

    # Round-level detection: was any alert (of any kind) fired per round?
    alerts_by_round: dict[int, list[Alert]] = {}
    for a in alerts:
        if a.level in ("high", "critical"):
            alerts_by_round.setdefault(a.round, []).append(a)
    predicted_attack_rounds = set(alerts_by_round.keys())
    true_attack_rounds = gt.attack_rounds
    all_rounds = set(range(n_rounds))

    rtp = len(predicted_attack_rounds & true_attack_rounds)
    rfp = len(predicted_attack_rounds - true_attack_rounds)
    rfn = len(true_attack_rounds - predicted_attack_rounds)
    m.round_level_precision = rtp / max(1, rtp + rfp)
    m.round_level_recall = rtp / max(1, rtp + rfn)
    m.round_level_f1 = (
        2 * m.round_level_precision * m.round_level_recall
        / max(1e-9, m.round_level_precision + m.round_level_recall)
    )

    return m
