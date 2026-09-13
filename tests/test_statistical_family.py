"""Tests for the statistical-family definitions and Wilcoxon export."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from export_seed_level_statistics import (
    FEATURE_MATCHED, RAW_OBSERVATION, PERPETRATOR_SCENARIOS,
    _matched_pairs_rank_biserial, _holm, _wilcoxon_paired,
)


def test_feature_matched_family_has_five_members():
    assert len(FEATURE_MATCHED) == 5


def test_raw_and_feature_matched_are_disjoint():
    assert set(FEATURE_MATCHED).isdisjoint(set(RAW_OBSERVATION))


def test_a7_excluded_from_perpetrator_scenarios():
    """A7 is a victim scenario, not a perpetrator scenario."""
    assert "A7_leader_starvation" not in PERPETRATOR_SCENARIOS


def test_a12_excluded_from_perpetrator_scenarios():
    """A12 is exploratory; never in reported analyses."""
    assert not any("A12" in s for s in PERPETRATOR_SCENARIOS)


def test_perpetrator_family_has_ten_scenarios():
    assert len(PERPETRATOR_SCENARIOS) == 10


def test_rank_biserial_complete_positive_separation():
    """All differences positive → r_rb = 1.00."""
    x = np.array([0.9, 0.8, 0.7, 0.6, 0.5])
    y = np.array([0.1, 0.2, 0.3, 0.4, 0.5])  # last pair is a tie
    # After dropping the zero difference, all remaining are positive
    rrb = _matched_pairs_rank_biserial(x, y)
    assert abs(rrb - 1.0) < 1e-9


def test_rank_biserial_complete_negative_separation():
    x = np.array([0.1, 0.2, 0.3])
    y = np.array([0.9, 0.8, 0.7])
    rrb = _matched_pairs_rank_biserial(x, y)
    assert abs(rrb - (-1.0)) < 1e-9


def test_rank_biserial_all_ties_returns_zero():
    x = np.array([0.5, 0.5, 0.5])
    y = np.array([0.5, 0.5, 0.5])
    assert _matched_pairs_rank_biserial(x, y) == 0.0


def test_holm_ordering():
    """Given p = [0.001, 0.02, 0.5], Holm adjusted should be
    [0.003, 0.04, 0.5]."""
    p = [0.001, 0.02, 0.5]
    adj = _holm(p)
    assert abs(adj[0] - 0.003) < 1e-9
    assert abs(adj[1] - 0.04) < 1e-9
    assert abs(adj[2] - 0.5) < 1e-9


def test_holm_monotone():
    """Adjusted p-values must never decrease along the sorted order."""
    p = [0.05, 0.001, 0.03]
    adj = _holm(p)
    # Sort by original raw p and check adjusted values are non-decreasing
    order = np.argsort(p)
    sorted_adj = [adj[i] for i in order]
    for i in range(1, len(sorted_adj)):
        assert sorted_adj[i] >= sorted_adj[i-1]


def test_wilcoxon_all_zero_diffs_returns_p_one():
    x = np.array([0.5, 0.6, 0.7])
    y = np.array([0.5, 0.6, 0.7])
    w, p = _wilcoxon_paired(x, y, alternative="two-sided",
                              zero_method="wilcox", method="auto")
    assert p == 1.0
    assert w == 0.0


def test_wilcoxon_complete_separation_w_pos_equals_n_choose_2_plus_n():
    """For n=5 pairs all with positive x-y differences, W_pos = 1+2+3+4+5
    = 15. This is what the manuscript reports as W (and NOT what
    scipy.wilcoxon returns as .statistic under alternative='two-sided',
    which returns min(W_pos, W_neg))."""
    x = np.array([0.9, 0.8, 0.7, 0.6, 0.5])
    y = np.array([0.1, 0.2, 0.3, 0.4, 0.45])
    w, _ = _wilcoxon_paired(x, y, alternative="two-sided",
                              zero_method="wilcox", method="auto")
    assert w == 15.0, \
        f"expected W_pos = 15 under complete separation, got {w}"


def test_wilcoxon_w_pos_for_15_seeds_complete_separation_equals_120():
    """The specific paper claim: with n=15 paired seeds and complete
    rank separation, W_pos = 15*16/2 = 120."""
    x = np.linspace(0.9, 0.75, 15)
    y = np.linspace(0.4, 0.1, 15)
    w, _ = _wilcoxon_paired(x, y, alternative="two-sided",
                              zero_method="wilcox", method="auto")
    assert w == 120.0, f"expected W_pos = 120, got {w}"
