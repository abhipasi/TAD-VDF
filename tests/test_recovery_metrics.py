"""Tests for recovery-analysis functions.

Uses synthetic pandas dataframes so tests run without the frozen
results directory.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

# Make analyze_recovery importable
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from analyze_recovery import _recovery_for_seed


def _mk_alerts(rows: list[tuple[int, str, str]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["round", "level", "validator"])


def _mk_scores(rows: list[tuple[int, str, float]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["round", "validator", "score"])


THRESHOLDS = {"suspicious": 0.10, "high": 0.20, "critical": 0.35}


def test_no_alerts_reports_zero_post_window_records():
    alerts = _mk_alerts([])
    scores = _mk_scores([(r, "v007", 0.01) for r in range(3000)])
    m = _recovery_for_seed(alerts, scores, attack_end=2500,
                            n_rounds=3000, thresholds=THRESHOLDS)
    assert m["post_window_alert_records"] == 0
    assert m["latest_high_critical_alert_round"] is None


def test_immediate_recovery_reports_small_recovery_time():
    alerts = _mk_alerts([
        (1600, "critical", "v007"),
        (1700, "critical", "v007"),
    ])
    scores = _mk_scores(
        [(r, "v007", 0.5) for r in range(1500, 2500)]
        + [(r, "v007", 0.05) for r in range(2500, 3000)]
    )
    m = _recovery_for_seed(alerts, scores, attack_end=2500,
                            n_rounds=3000, thresholds=THRESHOLDS)
    assert m["every_validator_recovered"] is True
    assert m["recovery_time_rounds"] == 0, \
        "score drops below suspicious at round 2500 → recovery time 0"


def test_censored_recovery():
    """Scores stay above suspicious through the end of the run."""
    alerts = _mk_alerts([
        (r, "critical", "v007") for r in range(1600, 3000, 10)
    ])
    scores = _mk_scores(
        [(r, "v007", 0.4) for r in range(1500, 3000)]
    )
    m = _recovery_for_seed(alerts, scores, attack_end=2500,
                            n_rounds=3000, thresholds=THRESHOLDS)
    assert m["censored"] is True, "must mark censored when no recovery observed"
    assert m["recovery_time_rounds"] is None
    assert m["every_validator_recovered"] is False


def test_alerts_grouped_by_round_and_validator():
    """Two alerts in the same round should be one unique pair."""
    alerts = _mk_alerts([
        (2700, "critical", "v003"),
        (2700, "high", "v003"),
        (2700, "critical", "v008"),
    ])
    scores = _mk_scores(
        [(r, "v003", 0.5) for r in range(1500, 3000)]
        + [(r, "v008", 0.5) for r in range(1500, 3000)]
    )
    m = _recovery_for_seed(alerts, scores, attack_end=2500,
                            n_rounds=3000, thresholds=THRESHOLDS)
    assert m["post_window_alert_records"] == 3
    assert m["post_window_unique_validator_round_alerts"] == 2


def test_max_post_window_score_is_the_maximum_score_after_end():
    alerts = _mk_alerts([])
    scores = _mk_scores(
        [(2500, "v007", 0.6), (2600, "v007", 0.2), (2700, "v007", 0.9)]
    )
    m = _recovery_for_seed(alerts, scores, attack_end=2500,
                            n_rounds=3000, thresholds=THRESHOLDS)
    assert m["max_post_window_score"] == 0.9


def test_never_invents_recovery_when_scores_missing():
    """No scores → recovery_time_rounds is None (not fabricated)."""
    alerts = _mk_alerts([(1600, "high", "v007")])
    m = _recovery_for_seed(alerts, None, attack_end=2500,
                            n_rounds=3000, thresholds=THRESHOLDS)
    assert m["recovery_time_rounds"] is None
    assert m["censored"] is False, "no scores means we can't say either way"
