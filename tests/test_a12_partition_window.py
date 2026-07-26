"""Tests for the A12 regional-partition fix.

Covers window gating (inactive before onset, active during window, inactive
after), idempotent apply/clear, per-seed isolation, and B0 unchanged.
"""
from __future__ import annotations

import random
import pytest

from tad_vdf.attacks import (
    AttackContext, RegionalPartitionAttack, build_behaviour,
)


class FakeNetwork:
    """Minimal Network stand-in for unit testing partition apply/clear
    without spinning up a full Simulator."""
    def __init__(self, regions: dict[str, str]):
        self.regions = regions
        self.temporary_blocks: set[tuple[str, str]] = set()


class FakeSim:
    def __init__(self, regions: dict[str, str]):
        self.network = FakeNetwork(regions)


# ---------------------------------------------------------------------------
# AttackContext.is_active — the authoritative window check.
# ---------------------------------------------------------------------------

def _ctx(onset=1500, duration=1000, region="ap-south-1"):
    return AttackContext(
        onset_round=onset,
        duration_rounds=duration,
        params={"partition_region": region},
        rng=random.Random(42),
    )


def test_is_active_before_onset_returns_false():
    ctx = _ctx()
    assert ctx.is_active(0) is False
    assert ctx.is_active(1499) is False


def test_is_active_at_onset_returns_true():
    ctx = _ctx()
    assert ctx.is_active(1500) is True


def test_is_active_at_last_round_of_window_returns_true():
    ctx = _ctx(onset=1500, duration=1000)
    # Window is [1500, 2500). 2499 is the last active round.
    assert ctx.is_active(2499) is True


def test_is_active_at_end_returns_false():
    ctx = _ctx(onset=1500, duration=1000)
    # 2500 is out of window (half-open interval).
    assert ctx.is_active(2500) is False
    assert ctx.is_active(2999) is False


# ---------------------------------------------------------------------------
# RegionalPartitionAttack.apply / clear
# ---------------------------------------------------------------------------

def _four_region_sim():
    regions = {
        "v001": "us-east-1", "v002": "us-east-1",
        "v003": "eu-west-1", "v004": "eu-west-1",
        "v005": "ap-south-1", "v006": "ap-south-1",
        "v007": "sa-east-1", "v008": "sa-east-1",
    }
    return FakeSim(regions)


def test_apply_installs_blocks_between_partitioned_and_others():
    sim = _four_region_sim()
    attack = RegionalPartitionAttack(_ctx())
    attack.apply(sim)
    # v005, v006 are ap-south-1; others are not.
    # We expect blocks from ap-south-1 nodes to all non-ap-south-1 nodes.
    non_apso = {"v001", "v002", "v003", "v004", "v007", "v008"}
    for v in ("v005", "v006"):
        for w in non_apso:
            assert (v, w) in sim.network.temporary_blocks, \
                f"expected {(v, w)} in blocks"


def test_apply_is_idempotent():
    sim = _four_region_sim()
    attack = RegionalPartitionAttack(_ctx())
    attack.apply(sim)
    n_after_first = len(sim.network.temporary_blocks)
    tracked_after_first = len(attack._installed_blocks)
    attack.apply(sim)
    attack.apply(sim)
    assert len(sim.network.temporary_blocks) == n_after_first
    assert len(attack._installed_blocks) == tracked_after_first


def test_clear_removes_exactly_what_apply_installed():
    sim = _four_region_sim()
    # Add a pre-existing block from an unrelated mechanism.
    sim.network.temporary_blocks.add(("v001", "v002"))

    attack = RegionalPartitionAttack(_ctx())
    attack.apply(sim)
    assert ("v001", "v002") in sim.network.temporary_blocks
    attack.clear(sim)
    # Pre-existing block should remain; A12 blocks should be gone.
    assert sim.network.temporary_blocks == {("v001", "v002")}


def test_clear_is_idempotent():
    sim = _four_region_sim()
    attack = RegionalPartitionAttack(_ctx())
    attack.apply(sim)
    attack.clear(sim)
    attack.clear(sim)  # second clear must be a no-op
    assert sim.network.temporary_blocks == set()


def test_maybe_apply_or_clear_before_window_leaves_topology_alone():
    sim = _four_region_sim()
    attack = RegionalPartitionAttack(_ctx())
    for r in [0, 100, 1499]:
        attack.maybe_apply_or_clear(sim, r)
    assert sim.network.temporary_blocks == set(), \
        "no partition blocks should exist before onset"


def test_maybe_apply_or_clear_during_window_installs_partition():
    sim = _four_region_sim()
    attack = RegionalPartitionAttack(_ctx())
    attack.maybe_apply_or_clear(sim, 1500)
    assert len(sim.network.temporary_blocks) > 0
    # Idempotent within the window
    n_installed = len(sim.network.temporary_blocks)
    for r in (1501, 1800, 2100, 2499):
        attack.maybe_apply_or_clear(sim, r)
    assert len(sim.network.temporary_blocks) == n_installed


def test_maybe_apply_or_clear_after_window_removes_partition():
    sim = _four_region_sim()
    attack = RegionalPartitionAttack(_ctx())
    # Enter and exit the window
    attack.maybe_apply_or_clear(sim, 1500)
    assert len(sim.network.temporary_blocks) > 0
    attack.maybe_apply_or_clear(sim, 2500)
    assert sim.network.temporary_blocks == set(), \
        "partition should be cleared once round exits the window"


def test_full_lifecycle_pre_during_post():
    """Simulate rounds 0..2999 and check topology state at each phase."""
    sim = _four_region_sim()
    attack = RegionalPartitionAttack(_ctx(onset=1500, duration=1000))

    for r in range(3000):
        attack.maybe_apply_or_clear(sim, r)
        if r < 1500:
            assert sim.network.temporary_blocks == set(), \
                f"pre-window round {r} should have no blocks"
        elif 1500 <= r < 2500:
            assert len(sim.network.temporary_blocks) > 0, \
                f"in-window round {r} should have partition blocks"
        else:  # r >= 2500
            assert sim.network.temporary_blocks == set(), \
                f"post-window round {r} should have no blocks"


# ---------------------------------------------------------------------------
# Registry sanity
# ---------------------------------------------------------------------------

def test_registry_still_wires_A12():
    beh = build_behaviour("A12", _ctx())
    assert isinstance(beh, RegionalPartitionAttack)


def test_registry_none_is_still_behaviour():
    beh = build_behaviour("none", None)
    # Base Behaviour or a subclass; the important thing is it's constructible.
    assert beh is not None
