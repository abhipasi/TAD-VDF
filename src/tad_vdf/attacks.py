"""Attack injection framework.

Each attack is a `Behaviour` that modifies validator actions during its
active window. This covers A1-A9 from the paper plus A10-A12 from the
review (threshold-hugging, log-tampering, partition-confound).

Attacks compose with normal validator behaviour rather than replacing it,
so 'mixed' and 'on/off' variants fall out naturally.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .validator import Validator
    from .simulator import Simulator


@dataclass
class AttackContext:
    onset_round: int
    duration_rounds: int
    params: dict
    rng: random.Random

    def is_active(self, round_: int) -> bool:
        return self.onset_round <= round_ < self.onset_round + self.duration_rounds


class Behaviour:
    """Base class. All hooks default to no-op — override what you need."""
    name = "honest"

    def __init__(self, ctx: AttackContext | None = None):
        self.ctx = ctx

    def is_active(self, round_: int) -> bool:
        return self.ctx is not None and self.ctx.is_active(round_)

    def vdf_time_modifier(self, round_: int, base_ms: float) -> float:
        return base_ms

    def proposal_send_delay_ms(self, round_: int) -> float:
        return 0.0

    def should_send_to(self, round_: int, dst: str) -> bool:
        return True

    def timeout_offset_ms(self, round_: int, base_timeout_ms: float) -> float:
        """Positive = fire timeout later; negative = fire earlier."""
        return 0.0

    def early_timeout_ms(self, round_: int, base_timeout_ms: float) -> float | None:
        """If not None, attacker will proactively emit a spurious TIMEOUT_GENERATED
        event at this many ms after round start, regardless of whether the round
        has committed. Used by A3/A4 to force view changes.
        """
        return None

    def should_equivocate(self, round_: int) -> bool:
        return False

    def tamper_self_report(self, round_: int, field: str, value: float) -> float:
        return value


# ---------- A1: Delayed leader proposal ----------

class DelayedProposalAttack(Behaviour):
    name = "A1_delayed_proposal"

    def proposal_send_delay_ms(self, round_: int) -> float:
        if not self.is_active(round_):
            return 0.0
        # Delay by X% of the round timeout slack
        slack_frac = self.ctx.params.get("slack_fraction", 0.6)
        base_timeout = self.ctx.params.get("base_timeout_ms", 3000.0)
        return slack_frac * base_timeout


# ---------- A2: Selective proposal propagation ----------

class SelectivePropagationAttack(Behaviour):
    name = "A2_selective_propagation"

    def should_send_to(self, round_: int, dst: str) -> bool:
        if not self.is_active(round_):
            return True
        rate = self.ctx.params.get("suppression_rate", 0.4)
        return self.ctx.rng.random() > rate


# ---------- A3: Repeated timeout triggering ----------

class RepeatedTimeoutAttack(Behaviour):
    name = "A3_timeout_triggering"

    def early_timeout_ms(self, round_: int, base_timeout_ms: float) -> float | None:
        if not self.is_active(round_):
            return None
        # Fire spurious timeout very early — before the round has time to
        # commit — so the event lands during the current round's epoch.
        # The attacker is trying to force view changes, not wait politely.
        return self.ctx.params.get("early_fire_ms", 10.0)

    def timeout_offset_ms(self, round_: int, base_timeout_ms: float) -> float:
        # Kept for API compatibility; the real work happens in early_timeout_ms.
        return 0.0


# ---------- A4: Coordinated view-change abuse ----------
# Same behaviour as A3 but applied to multiple validators — controlled by
# targeting more than one validator in the config.

class CoordinatedViewChangeAttack(RepeatedTimeoutAttack):
    name = "A4_viewchange_coord"


# ---------- A5: Early-proof timing anomaly ----------

class EarlyProofAttack(Behaviour):
    name = "A5_early_proof"

    def vdf_time_modifier(self, round_: int, base_ms: float) -> float:
        if not self.is_active(round_):
            return base_ms
        speedup = self.ctx.params.get("hw_speedup", 1.5)
        return base_ms / speedup


# ---------- A6: Fork-warning / equivocation ----------

class EquivocationAttack(Behaviour):
    name = "A6_fork_warning"

    def should_equivocate(self, round_: int) -> bool:
        if not self.is_active(round_):
            return False
        return self.ctx.rng.random() < self.ctx.params.get("equiv_rate", 0.3)


# ---------- A7: Leader starvation ----------
# This is really an effect not a first-class behaviour. It is realised by
# combining A1/A2/A3 against a small set of validators over a long window.

class StarvationAttack(SelectivePropagationAttack):
    name = "A7_leader_starvation"


# ---------- A8: Mixed timing attack ----------

class MixedAttack(Behaviour):
    """Composes delay + selective propagation + timeout advance."""
    name = "A8_mixed"

    def __init__(self, ctx: AttackContext):
        super().__init__(ctx)
        self._delay = DelayedProposalAttack(ctx)
        self._selective = SelectivePropagationAttack(ctx)
        self._timeout = RepeatedTimeoutAttack(ctx)

    def proposal_send_delay_ms(self, round_): return self._delay.proposal_send_delay_ms(round_)
    def should_send_to(self, round_, dst): return self._selective.should_send_to(round_, dst)
    def timeout_offset_ms(self, round_, b): return self._timeout.timeout_offset_ms(round_, b)
    def early_timeout_ms(self, round_, b): return self._timeout.early_timeout_ms(round_, b)


# ---------- A9: On/off adaptive attack ----------

class OnOffAttack(Behaviour):
    name = "A9_onoff"

    def __init__(self, ctx: AttackContext):
        super().__init__(ctx)
        self._inner = DelayedProposalAttack(ctx)

    def _phase_active(self, round_: int) -> bool:
        if not self.is_active(round_):
            return False
        on = self.ctx.params.get("on_rounds", 50)
        off = self.ctx.params.get("off_rounds", 50)
        rel = round_ - self.ctx.onset_round
        return (rel % (on + off)) < on

    def proposal_send_delay_ms(self, round_: int) -> float:
        return self._inner.proposal_send_delay_ms(round_) if self._phase_active(round_) else 0.0


# ---------- A10: Threshold-hugging (review addition) ----------

class ThresholdHuggingAttack(Behaviour):
    """Permanent low-intensity chronic delay.

    Whether it evades detection depends on delay_fraction. The configured
    0.15 does NOT evade (F1 0.927); the evasion sweep locates the
    boundary below 0.008. See results-evasion/.
    """
    name = "A10_threshold_hugging"

    def proposal_send_delay_ms(self, round_: int) -> float:
        if not self.is_active(round_):
            return 0.0
        # Very small, chronic delay — sub-threshold by design
        base_timeout = self.ctx.params.get("base_timeout_ms", 3000.0)
        return self.ctx.params.get("delay_fraction", 0.1) * base_timeout


# ---------- A11: Log-tampering (review addition) ----------

class LogTamperingAttack(Behaviour):
    name = "A11_log_tampering"

    def tamper_self_report(self, round_: int, field: str, value: float) -> float:
        if not self.is_active(round_):
            return value
        if field == "vdf_completed_ms":
            # Under-report VDF completion time to look faster
            return value * self.ctx.params.get("tamper_factor", 0.7)
        return value


# ---------- A12: Regional partition confound (review addition) ----------

class RegionalPartitionAttack(Behaviour):
    """Simulates a benign regional partition that is active only during the
    configured window [onset_round, onset_round + duration_rounds).

    Design points:
      - apply(sim) installs partition blocks idempotently.
      - clear(sim) removes exactly the blocks installed by apply, leaving any
        pre-existing blocks (from other mechanisms) untouched.
      - The Simulator calls maybe_apply_or_clear(sim, round_id) at each round
        transition; this is the single authoritative window check.
    """
    name = "A12_partition_confound"

    def __init__(self, ctx=None):
        super().__init__(ctx)
        # Blocks this instance installed. Kept separate from any pre-existing
        # entries in sim.network.temporary_blocks so clear() is exact.
        self._installed_blocks: set[tuple[str, str]] = set()
        self._is_currently_applied: bool = False

    def _target_region(self) -> str:
        return self.ctx.params.get("partition_region", "ap-south-1") \
            if self.ctx is not None else "ap-south-1"

    def _compute_partition_pairs(self, sim: "Simulator") -> set[tuple[str, str]]:
        """Deterministically compute the set of (src, dst) pairs that
        constitute the partition. Idempotent: computes only the pair set."""
        target_region = self._target_region()
        pairs: set[tuple[str, str]] = set()
        for vid, region in sim.network.regions.items():
            if region == target_region:
                for other_vid, other_region in sim.network.regions.items():
                    if other_region != target_region:
                        pairs.add((vid, other_vid))
        return pairs

    def apply(self, sim: "Simulator") -> None:
        """Install partition blocks. Idempotent: repeated calls do not
        accumulate additional entries."""
        if self._is_currently_applied:
            return
        pairs = self._compute_partition_pairs(sim)
        # Only track pairs we actually add (avoid stealing pre-existing ones).
        for pair in pairs:
            if pair not in sim.network.temporary_blocks:
                sim.network.temporary_blocks.add(pair)
                self._installed_blocks.add(pair)
        self._is_currently_applied = True

    def clear(self, sim: "Simulator") -> None:
        """Remove exactly the blocks this instance installed. Idempotent:
        repeated calls are safe."""
        if not self._is_currently_applied:
            return
        for pair in self._installed_blocks:
            sim.network.temporary_blocks.discard(pair)
        self._installed_blocks.clear()
        self._is_currently_applied = False

    def maybe_apply_or_clear(self, sim: "Simulator", round_id: int) -> None:
        """Single authoritative window check called by the Simulator once per
        round transition. Uses AttackContext.is_active as the ground truth."""
        if self.ctx is None:
            return
        if self.ctx.is_active(round_id):
            self.apply(sim)
        else:
            self.clear(sim)

    # Preserved for backwards compatibility with any external callers, but
    # NOT used by the Simulator any more. Emits nothing.
    def install_network_effects(self, sim: "Simulator") -> None:  # pragma: no cover
        # Deliberate no-op: window-gated apply/clear replaces one-shot install.
        return


ATTACK_REGISTRY: dict[str, type[Behaviour]] = {
    "none": Behaviour,
    "A1": DelayedProposalAttack,
    "A2": SelectivePropagationAttack,
    "A3": RepeatedTimeoutAttack,
    "A4": CoordinatedViewChangeAttack,
    "A5": EarlyProofAttack,
    "A6": EquivocationAttack,
    "A7": StarvationAttack,
    "A8": MixedAttack,
    "A9": OnOffAttack,
    "A10": ThresholdHuggingAttack,
    "A11": LogTamperingAttack,
    "A12": RegionalPartitionAttack,
	}


def build_behaviour(attack_id: str, ctx: AttackContext | None) -> Behaviour:
    cls = ATTACK_REGISTRY.get(attack_id, Behaviour)
    return cls(ctx) if ctx is not None else cls()
