"""Feature extraction — Section 4 of the paper.

Six features per validator, per round:

  D  proposal-delay residual        (per-validator, uses per-pair baseline)
  V  view-change intensity          (per-validator initiation frequency;
                                     review fix — round-level V remains for
                                     round-scores only)
  E  early-proof deviation          (per-validator, per-validator baseline)
  F  fork-warning rate              (per-leader, review fix)
  T  timeout concentration          (per-validator share)
  L  leader-starvation index        (per-validator, tracked as a CONTEXT /
                                     victim signal — review fix)

The extractor is stateful and streaming; call `update(event)` for every
event in order, then `snapshot(round_)` at end of round to obtain
per-validator and round-level feature vectors.
"""
from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass, field

from .baseline_profiler import BaselineProfile, BaselineProfiler
from .events import Event, EventType


def _clip01(x: float) -> float:
    return 0.0 if x < 0 else (1.0 if x > 1.0 else x)


def _robust_score(x: float, med: float, mad: float) -> float:
    """Positive-side robust z-score, then squashed into [0, 1] via tanh."""
    z = (x - med) / max(mad, 1e-6)
    z = max(0.0, z)
    return _clip01(math.tanh(z / 3.0))


@dataclass
class FeatureVector:
    """Snapshot of features at end of a round."""
    round: int
    per_validator: dict[str, dict[str, float]] = field(default_factory=dict)
    round_level: dict[str, float] = field(default_factory=dict)


class FeatureExtractor:
    def __init__(
        self,
        validators: list[str],
        regions: dict[str, str],
        stakes: dict[str, float],
        window_short: int = 50,
        window_long: int = 500,
    ):
        self.validators = validators
        self.regions = regions
        self.stakes = stakes
        self.total_stake = sum(stakes.values())
        self.window_short = window_short
        self.window_long = window_long

        self.profiler = BaselineProfiler(regions=regions, window=5000)

        # Per-validator running series
        self._delay_residuals: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=window_short)
        )
        self._vdf_deviations: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=window_short)
        )
        # PERPETRATOR signals — attributed to the LEADER of the failed round
        self._per_leader_failed_rounds_short: dict[str, deque[int]] = defaultdict(
            lambda: deque(maxlen=window_short)
        )
        # Any equivocation observed in the recent window is a smoking gun.
        # `_recent_equivocations` counts events per leader over window_short.
        self._per_leader_equivocations: dict[str, deque[int]] = defaultdict(
            lambda: deque(maxlen=window_short)
        )
        # VICTIM signals — validators that suffered a timeout because their
        # leader failed. Not part of perpetrator score, but reported for
        # context (routed via L).
        self._per_validator_timeouts_as_victim: dict[str, deque[int]] = defaultdict(
            lambda: deque(maxlen=window_short)
        )
        # A3/A4 PERPETRATOR signal — timeouts emitted in rounds that DID
        # commit successfully (i.e. spurious). Honest validators only
        # emit timeouts in genuinely failed rounds; attackers emit them
        # regardless. Counted per validator, updated at end of each round.
        self._per_validator_spurious_timeouts: dict[str, deque[int]] = defaultdict(
            lambda: deque(maxlen=window_short)
        )
        # Leader opportunities per validator (long window)
        self._leader_opps: dict[str, deque[int]] = defaultdict(
            lambda: deque(maxlen=window_long)
        )

        # Round accumulators
        self._round_timeouts: dict[int, dict[str, int]] = defaultdict(
            lambda: defaultdict(int)
        )
        self._round_view_change_inits: dict[int, set[str]] = defaultdict(set)
        self._round_view_changes: dict[int, int] = defaultdict(int)
        self._round_leader: dict[int, str] = {}
        self._round_forks: dict[int, dict[str, int]] = defaultdict(
            lambda: defaultdict(int)
        )
        self._round_committed: set[int] = set()
        # Per-leader failed-round series (rounds they led that didn't commit)
        self._per_leader_failed_rounds: dict[str, deque[int]] = defaultdict(
            lambda: deque(maxlen=window_short)
        )
        # Per-round validators that emitted a timeout (used for L victim signal)
        self._round_timeout_emitters: dict[int, set[str]] = defaultdict(set)
        # Per-round equivocation events (used to attribute smoking-gun to leader)
        self._round_equivocation_leaders: dict[int, set[str]] = defaultdict(set)

        # Baseline snapshot refresh — refresh often at start so the profile
        # populates quickly; the detector's hysteresis freezes it later.
        self._current_profile: BaselineProfile = BaselineProfile()
        self._profile_refresh_interval = 25
        self.profile_frozen = False
        self._last_profile_refresh = -25

        # Proposal-created timestamps (for delay residuals)
        self._proposal_created_at: dict[tuple[int, str], float] = {}

    # ------------------------------------------------------------------

    def update(self, event: Event) -> None:
        # Feed profiler unconditionally here; detector will gate updates
        # via a wrapper. For self-contained use, `update` is fine.
        self.profiler.observe(event)

        if event.event_type == EventType.PROPOSAL_CREATED:
            leader = event.payload.get("leader") or event.origin_node
            self._round_leader[event.round] = leader
            self._proposal_created_at[(event.round, leader)] = event.timestamp_mono_ms

        elif event.event_type == EventType.PROPOSAL_RECEIVED:
            src = event.payload.get("src") or event.payload.get("leader")
            dst = event.origin_node
            created = self._proposal_created_at.get(
                (event.round, event.payload.get("leader") or src)
            )
            if created is None or src is None:
                return
            observed_delay = event.timestamp_mono_ms - created
            # Only compute a residual once the per-pair baseline has enough
            # samples — otherwise every warm-up delay looks like an attack.
            pair_samples = self.profiler._delays.get((src, dst))
            if pair_samples is None or len(pair_samples) < 15:
                return
            med, mad = self.profiler.expected_delay(src, dst, self._current_profile)
            if mad < 1e-3:
                mad = 1.0
            # Signed per-pair z-score, positive = slower than baseline.
            z = (observed_delay - med) / mad
            self._delay_residuals[src].append(z)

        elif event.event_type == EventType.VDF_COMPLETED:
            vid = event.payload.get("validator") or event.origin_node
            elapsed = event.payload.get("elapsed_ms")
            if elapsed is None:
                return
            med, mad = self.profiler.expected_vdf_time(vid, self._current_profile)
            # Negative deviation = suspiciously fast
            deviation = med - float(elapsed)
            self._vdf_deviations[vid].append(deviation)

        elif event.event_type == EventType.TIMEOUT_GENERATED:
            vid = event.payload.get("validator") or event.origin_node
            self._round_timeouts[event.round][vid] += 1
            self._round_view_change_inits[event.round].add(vid)
            # Track that this validator emitted a timeout — they might be a
            # victim (never got the proposal) rather than a perpetrator.
            self._round_timeout_emitters[event.round].add(vid)

        elif event.event_type == EventType.VIEW_CHANGE:
            self._round_view_changes[event.round] += 1

        elif event.event_type == EventType.CONFLICTING_PROPOSAL:
            leader = event.payload.get("leader")
            if leader:
                self._round_forks[event.round][leader] += 1
                # Smoking-gun signal: any equivocation attributed to a leader
                # in the recent window fires their per-leader equivocation
                # buffer to 1. Honest leaders never equivocate.
                self._round_equivocation_leaders[event.round].add(leader)

        elif event.event_type == EventType.COMMIT:
            leader = event.payload.get("leader") or self._round_leader.get(event.round)
            if leader:
                self._leader_opps[leader].append(1)
            self._round_committed.add(event.round)

    # ------------------------------------------------------------------

    def snapshot(self, round_: int) -> FeatureVector:
        # Refresh profile periodically
        if not self.profile_frozen and round_ - self._last_profile_refresh >= self._profile_refresh_interval:
            self._current_profile = self.profiler.snapshot()
            self._last_profile_refresh = round_
        self.profiler.close_round(round_)

        # Determine round outcome and update the per-leader buffers.
        leader_of_round = self._round_leader.get(round_)
        round_committed = round_ in self._round_committed
        if leader_of_round:
            if round_committed:
                self._per_leader_failed_rounds[leader_of_round].append(0)
                self._per_leader_failed_rounds_short[leader_of_round].append(0)
            else:
                # Round failed — attribute to the leader for T + failure signals.
                self._per_leader_failed_rounds[leader_of_round].append(1)
                self._per_leader_failed_rounds_short[leader_of_round].append(1)
            # Equivocation: any conflicting-proposal event attributed to
            # this leader in the round is a smoking gun. Append 1 for this
            # round if it fired, else 0.
            equiv_this_round = 1 if leader_of_round in \
                self._round_equivocation_leaders.get(round_, set()) else 0
            self._per_leader_equivocations[leader_of_round].append(equiv_this_round)

        # Victim signal: validators that timed out despite not being the
        # leader are victims (never got the proposal or the leader stalled).
        # We record this so it can feed L (victim/context), NOT the
        # perpetrator score.
        # Also — spurious timeout signal: any validator that emitted a
        # timeout in a COMMITTED round is emitting spuriously. Honest
        # validators only time out when the round genuinely fails.
        emitters = self._round_timeout_emitters.get(round_, set())
        if not round_committed:
            for vid in emitters:
                if vid != leader_of_round:
                    self._per_validator_timeouts_as_victim[vid].append(1)
                else:
                    self._per_validator_timeouts_as_victim[vid].append(0)
                # In a failed round, timeout emission is NOT spurious.
                self._per_validator_spurious_timeouts[vid].append(0)
        else:
            # Committed round — any timeout emitter is spurious.
            for vid in emitters:
                self._per_validator_spurious_timeouts[vid].append(1)
        # Every alive validator that did NOT emit a timeout appends 0 so
        # windowed rates decay properly.
        for vid in self.validators:
            if vid not in emitters:
                self._per_validator_timeouts_as_victim[vid].append(0)
                self._per_validator_spurious_timeouts[vid].append(0)

        prof = self._current_profile
        fv = FeatureVector(round=round_)

        # Round-level view-change intensity V_r
        vc_count = self._round_view_changes.get(round_, 0)
        med_vc, mad_vc = prof.view_change_rate
        V_r = _robust_score(float(vc_count), med_vc, mad_vc)

        # Round-level fork-warning rate F_r
        total_forks = sum(self._round_forks.get(round_, {}).values())
        med_eq, mad_eq = prof.equivocation_rate
        F_r = _robust_score(float(total_forks), med_eq, mad_eq)

        # Round-level timeout concentration C_r (Herfindahl-Hirschman index)
        timeouts_r = self._round_timeouts.get(round_, {})
        total_to = sum(timeouts_r.values())
        C_r = 0.0
        if total_to > 0:
            for _v, q in timeouts_r.items():
                p = q / total_to
                C_r += p * p
        C_r = _clip01(C_r * 2.0)  # HHI is 1/N when uniform, scale up

        fv.round_level = {
            "V_round": V_r,
            "F_round": F_r,
            "C_round": C_r,
            "timeouts_total": float(total_to),
        }

        # Per-validator features
        for vid in self.validators:
            # D: median per-pair z-score over short window plus a
            # leader-failed-round boost. If a validator was leader and the
            # round failed to commit, that's an outsized signal that
            # delayed-proposal / selective-propagation is happening.
            residuals = list(self._delay_residuals[vid])
            D_delay = 0.0
            if len(residuals) >= 3:
                med_z = sorted(residuals)[len(residuals) // 2]
                D_delay = _clip01(math.tanh(max(0.0, med_z) / 3.0))
            failed_series = list(self._per_leader_failed_rounds[vid])
            D_fail = 0.0
            if failed_series:
                D_fail = _clip01(sum(failed_series) / max(1, len(failed_series)) * 2.0)
            D = max(D_delay, D_fail)

            # V: how often was this validator the leader of a failed round
            # (per-validator perpetrator signal, NOT a victim timeout rate)
            failed_short = list(self._per_leader_failed_rounds_short[vid])
            V = 0.0
            if failed_short:
                V = _clip01(sum(failed_short) / max(1, len(failed_short)) * 2.0)

            # E: max positive VDF deviation over short window (fast VDF)
            devs = list(self._vdf_deviations[vid])
            E = 0.0
            if devs:
                max_dev = max(devs)
                _, mad_ref = prof.vdf_time.get(vid, prof.vdf_time_global)
                E = _robust_score(max(0.0, max_dev), 0.0, mad_ref)

            # F: smoking-gun. Any equivocation in the recent window fires F
            # to 1.0. Honest leaders NEVER equivocate, so even one observed
            # conflicting proposal is dispositive evidence. This differs
            # from other features where a rate or magnitude matters — here
            # the presence/absence is what counts.
            eq_series = list(self._per_leader_equivocations[vid])
            F = 1.0 if sum(eq_series) > 0 else 0.0

            # T: perpetrator timeout blame. Blends two signals:
            # (a) leader-of-failed-round rate (A1/A2 attackers) — same as V
            # (b) spurious-timeout rate — validators emitting timeouts in
            #     rounds that committed successfully (A3/A4 attackers).
            # An honest validator scores near 0 on both.
            T_fail = 0.0
            if failed_short:
                T_fail = _clip01(sum(failed_short) / max(1, len(failed_short)) * 1.5)
            spurious_series = list(self._per_validator_spurious_timeouts[vid])
            T_spurious = 0.0
            if spurious_series:
                T_spurious = _clip01(
                    sum(spurious_series) / max(1, len(spurious_series)) * 2.0
                )
            T = max(T_fail, T_spurious)

            # L: victim/context signal — leader-starvation index PLUS
            # how often this validator has been a timeout victim. Not part
            # of perpetrator score; reported for attribution context.
            opps = sum(self._leader_opps[vid])
            expected = len(self._leader_opps[vid]) * (self.stakes[vid] / self.total_stake)
            L_starve = 0.0
            if expected > 0:
                deficit = max(0.0, expected - opps) / math.sqrt(expected)
                L_starve = _clip01(deficit / 3.0)
            victim_series = list(self._per_validator_timeouts_as_victim[vid])
            L_victim = 0.0
            if victim_series:
                L_victim = _clip01(sum(victim_series) / max(1, len(victim_series)) * 2.0)
            L = max(L_starve, L_victim)

            fv.per_validator[vid] = {
                "D": D,
                "V": V,
                "E": E,
                "F": F,
                "T": T,
                "L": L,
            }

        return fv
