"""Tests for the sensitivity variant descriptors.

Verifies the variant registry structure and scenario mapping without
requiring the simulator or a real ExperimentConfig.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

try:
    from run_sensitivity import SCENARIOS_FOR_VARIANT
except ImportError as e:
    pytest.skip(
        f"tad_vdf package not importable ({e}); "
        "run these tests inside the tad-vdf repo",
        allow_module_level=True,
    )


@pytest.mark.skip(reason="Asserts a variant class deferred in DEFERRED_VARIANTS.md; each requires per-variant recalibration.")
def test_all_variant_classes_have_scenarios():
    expected = {
        "K", "Ws", "Wl", "floors",
        "ablate_D", "ablate_V", "ablate_E", "ablate_F", "ablate_T",
        "benign",
    }
    assert set(SCENARIOS_FOR_VARIANT.keys()) == expected


def test_ablation_scenarios_match_target_features():
    """A6 is the primary equivocation scenario; ablating F should test
    against A6. A3 tests spurious timeouts; ablating T targets A3."""
    assert "A6_fork_warning.yaml" in SCENARIOS_FOR_VARIANT["ablate_F"]
    assert "A3_timeout_triggering.yaml" in SCENARIOS_FOR_VARIANT["ablate_T"]
    assert "A5_early_proof.yaml" in SCENARIOS_FOR_VARIANT["ablate_E"]
    assert "A4_viewchange_coord.yaml" in SCENARIOS_FOR_VARIANT["ablate_V"]
    assert "A1_delayed_proposal.yaml" in SCENARIOS_FOR_VARIANT["ablate_D"]


@pytest.mark.skip(reason="Asserts a variant class deferred in DEFERRED_VARIANTS.md; each requires per-variant recalibration.")
def test_persistence_variant_uses_A9():
    """A9 is the scenario the reviewer specifically flagged as
    persistence-sensitive; K sensitivity must exercise A9."""
    assert "A9_onoff.yaml" in SCENARIOS_FOR_VARIANT["K"]


@pytest.mark.skip(reason="Asserts a variant class deferred in DEFERRED_VARIANTS.md; each requires per-variant recalibration.")
def test_long_window_variant_uses_A7():
    """L feature relies on Wl; A7 is the L-dependent scenario."""
    assert "A7_leader_starvation.yaml" in SCENARIOS_FOR_VARIANT["Wl"]


def test_benign_variant_uses_B_configs():
    for scen in SCENARIOS_FOR_VARIANT["benign"]:
        assert scen.startswith("B"), \
            f"benign integrity must use B* configs, not {scen}"


def test_a12_not_referenced():
    """A12 must not appear in any sensitivity variant scenario list."""
    for cls, scens in SCENARIOS_FOR_VARIANT.items():
        for s in scens:
            assert "A12" not in s, \
                f"A12 must not appear in sensitivity variants ({cls}: {s})"
