"""Tests for false-attribution diagnostics functions."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from analyze_false_attribution import (
    _per_seed_diagnostics,
    _consecutive_run_lengths,
    _bootstrap_ci,
    _top1_investigation_precision,
    _top3_investigation_recall,
)


def _mk_alerts(rows):
    return pd.DataFrame(rows, columns=["round", "level", "validator"])


def _mk_scores(rows):
    return pd.DataFrame(rows, columns=["round", "validator", "score"])


def test_consecutive_run_lengths_empty():
    assert _consecutive_run_lengths([]) == []


def test_consecutive_run_lengths_all_consecutive():
    assert _consecutive_run_lengths([1, 2, 3, 4]) == [4]


def test_consecutive_run_lengths_broken():
    assert _consecutive_run_lengths([1, 2, 3, 5, 6, 10]) == [3, 2, 1]


def test_per_seed_diagnostics_no_alerts():
    alerts = _mk_alerts([])
    m = _per_seed_diagnostics(alerts, {"v007"}, 1500, 2500, None)
    assert m == {}


def test_per_seed_diagnostics_all_true_perpetrator():
    alerts = _mk_alerts([
        (r, "high", "v007") for r in range(1500, 1550)
    ])
    m = _per_seed_diagnostics(alerts, {"v007"}, 1500, 2500, None)
    assert m["n_false_alerts"] == 0
    assert m["per_seed_FAP"] == 0.0


def test_per_seed_diagnostics_all_false():
    alerts = _mk_alerts([
        (r, "high", "v001") for r in range(1500, 1550)
    ])
    m = _per_seed_diagnostics(alerts, {"v007"}, 1500, 2500, None)
    assert m["n_false_alerts"] == 50
    assert m["per_seed_FAP"] == 1.0


def test_per_seed_diagnostics_repeated_targeting():
    """20 false alerts on v001, 10 on v002 → max_false = 20, mean = 15."""
    alerts = _mk_alerts(
        [(r, "high", "v001") for r in range(1500, 1520)]
        + [(r, "high", "v002") for r in range(1500, 1510)]
    )
    m = _per_seed_diagnostics(alerts, {"v007"}, 1500, 2500, None)
    assert m["max_false_alerts_on_one_honest"] == 20
    assert m["mean_false_alerts_per_alerted_honest"] == 15.0
    assert m["n_honest_validators_alerted"] == 2


def test_per_seed_diagnostics_excludes_out_of_window():
    """Alerts outside the attack window must NOT contribute to FAP."""
    alerts = _mk_alerts([
        (1000, "high", "v001"),      # pre-window: excluded
        (1600, "high", "v001"),      # in-window false
        (2600, "high", "v001"),      # post-window: excluded
        (1700, "high", "v007"),      # in-window true
    ])
    m = _per_seed_diagnostics(alerts, {"v007"}, 1500, 2500, None)
    assert m["n_total_alerts_in_window"] == 2
    assert m["n_false_alerts"] == 1
    assert m["per_seed_FAP"] == 0.5


def test_per_seed_diagnostics_longest_run():
    alerts = _mk_alerts(
        [(r, "high", "v001") for r in [1600, 1601, 1602, 1603, 1608, 1609]]
    )
    m = _per_seed_diagnostics(alerts, {"v007"}, 1500, 2500, None)
    assert m["longest_consecutive_false_alert_run_rounds"] == 4


def test_bootstrap_ci_reproducible():
    rng1 = np.random.default_rng(42)
    rng2 = np.random.default_rng(42)
    v = [0.1, 0.2, 0.3, 0.4, 0.5]
    a = _bootstrap_ci(v, 1000, rng1)
    b = _bootstrap_ci(v, 1000, rng2)
    assert a == b, "same seed must produce same bootstrap CI"


def test_bootstrap_ci_empty():
    rng = np.random.default_rng(42)
    a = _bootstrap_ci([], 100, rng)
    assert all(x != x for x in a)  # all NaN


def test_top1_investigation_precision():
    """Top-1 by score in each alert round; v007 should top the ranking."""
    alerts = _mk_alerts([
        (1600, "high", "v001"),
        (1700, "high", "v002"),
    ])
    scores = _mk_scores([
        (1600, "v007", 0.9), (1600, "v001", 0.5), (1600, "v002", 0.2),
        (1700, "v007", 0.8), (1700, "v001", 0.3), (1700, "v002", 0.1),
    ])
    prec = _top1_investigation_precision(alerts, scores, {"v007"},
                                          1500, 2500)
    assert prec == 1.0, \
        "v007 tops the ranking in both alert rounds → precision 1.0"
