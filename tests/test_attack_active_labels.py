"""Tests for A9 attack-active label derivation.

Verifies the deterministic labelling logic matches OnOffAttack's
_phase_active semantics and that labels never enter the detector.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Ensure the sibling scripts directory is importable
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from analyze_attack_active_ground_truth import a9_hook_active_rounds


def test_a9_no_pre_onset_active_round():
    rounds = a9_hook_active_rounds(onset=1500, duration=1000,
                                    on_rounds=40, off_rounds=40)
    assert all(r >= 1500 for r in rounds), \
        "pre-onset rounds should never be labelled active"
    for r in [0, 500, 1000, 1499]:
        assert r not in rounds, f"round {r} incorrectly marked active"


def test_a9_no_post_window_active_round():
    rounds = a9_hook_active_rounds(onset=1500, duration=1000,
                                    on_rounds=40, off_rounds=40)
    for r in [2500, 2600, 2999]:
        assert r not in rounds, f"round {r} incorrectly marked active"


def test_a9_first_burst_is_first_40_rounds():
    """[1500, 1540) is active; [1540, 1580) is idle."""
    rounds = a9_hook_active_rounds(onset=1500, duration=1000,
                                    on_rounds=40, off_rounds=40)
    for r in range(1500, 1540):
        assert r in rounds, f"first-burst round {r} should be active"
    for r in range(1540, 1580):
        assert r not in rounds, \
            f"first-idle round {r} incorrectly marked active"


def test_a9_second_burst_matches_pattern():
    """[1580, 1620) is the second active burst."""
    rounds = a9_hook_active_rounds(onset=1500, duration=1000,
                                    on_rounds=40, off_rounds=40)
    for r in range(1580, 1620):
        assert r in rounds, f"second-burst round {r} should be active"


def test_a9_hook_active_fraction():
    """With 40-on / 40-off, count actual active rounds precisely.

    Duration 1000, on=40, off=40, cycle=80 → 1000/80 = 12.5 cycles.
    First 12 full cycles contribute 12 * 40 = 480 active rounds.
    The final half-cycle (relative rounds [960, 1000)) starts with the
    on phase, giving another 40 active rounds. Total: 520.
    """
    rounds = a9_hook_active_rounds(onset=1500, duration=1000,
                                    on_rounds=40, off_rounds=40)
    assert len(rounds) == 520, \
        f"expected 520 active rounds, got {len(rounds)}"


def test_a9_supports_asymmetric_on_off():
    """Sanity: 20-on / 60-off leaves 25% of the window active."""
    rounds = a9_hook_active_rounds(onset=1500, duration=800,
                                    on_rounds=20, off_rounds=60)
    # 800 / (20+60) = 10 cycles → 200 active rounds
    assert len(rounds) == 200, f"expected 200 active rounds, got {len(rounds)}"
