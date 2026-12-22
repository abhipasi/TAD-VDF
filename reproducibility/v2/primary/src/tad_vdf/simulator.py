"""Discrete-event simulator with a simplified VDF-paced BFT protocol.

The protocol is deliberately minimal so that the observable events match
Section 3.4 of the paper without committing to a specific BFT flavour:

Per round:
  1. VDF seed released (derived from previous round's finalised block).
  2. All validators start VDF evaluation (delay = vdf_target_ms / hw_speed).
  3. VDF completion emits a proof; the fastest-completing validator that
     meets stake-weighted eligibility becomes the leader (VDF-paced
     leader derivation).
  4. Leader creates and broadcasts a proposal (with attack-controlled delay).
  5. Validators vote when they receive the proposal.
  6. On 2f+1 votes → COMMIT. Otherwise round timeout → VIEW_CHANGE.

This is not intended to replicate the full Fairness Witness protocol; it
captures the timing surface TAD-VDF monitors, which is what the paper
claims. The simulator is the artefact for the runtime-detection
experiments and does NOT overlap with the IEEE Access / IET Blockchain
simulator contributions.
"""
from __future__ import annotations

import hashlib
import heapq
import itertools
import random
from dataclasses import dataclass, field
from typing import Callable

from .attacks import AttackContext, Behaviour, build_behaviour
from .config import ExperimentConfig
from .events import (
    AttackLabel,
    Event,
    EventType,
    Provenance,
    ProvenanceKind,
    SubjectRole,
)
from .network import Network
from .validator import Validator


# Priority for tie-breaking events scheduled at the same time.
_EVENT_ID = itertools.count()


@dataclass(order=True)
class ScheduledEvent:
    time_ms: float
    priority: int
    seq: int = field(compare=True)
    callback: Callable = field(compare=False, default=lambda: None)


class Simulator:
    def __init__(self, cfg: ExperimentConfig):
        self.cfg = cfg
        self.rng = random.Random(cfg.seed)
        self.time_ms: float = 0.0
        self.event_queue: list[ScheduledEvent] = []
        self.event_log: list[Event] = []

        self.validators: dict[str, Validator] = {}
        self._init_validators()

        self.network = Network(
            cfg.network,
            {v.id: v.region for v in self.validators.values()},
            random.Random(cfg.seed + 1),
        )

        self._attack_ctx: AttackContext | None = None
        if cfg.attack.attack_id != "none":
            self._attack_ctx = AttackContext(
                onset_round=cfg.attack.onset_round,
                duration_rounds=cfg.attack.duration_rounds,
                params={**cfg.attack.params,
                        "base_timeout_ms": cfg.protocol.round_timeout_ms},
                rng=random.Random(cfg.seed + 2),
            )
        self._install_attack_behaviours()

        # Per-round state
        self._current_round: int = 0
        self._current_view: int = 0
        # Epoch counter — increments on every _start_round so that stale
        # callbacks (VDF completions, timeouts) scheduled for an earlier
        # round can detect they are obsolete and no-op.
        self._round_epoch: int = 0
        self._vdf_completions_this_round: list[tuple[float, str]] = []
        self._leader_this_round: str | None = None
        self._votes_this_round: set[str] = set()
        self._round_committed: bool = False
        self._equivocation_seen_this_round: bool = False

        # Total stake
        self._total_stake = sum(v.stake for v in self.validators.values())

    # ------------------------------------------------------------------
    # Setup

    def _init_validators(self) -> None:
        n = self.cfg.validators.n_validators
        stakes = self._stake_distribution(n)
        regions = self.cfg.network.regions or ["us-east-1"]
        # Hardware speed and region are properties of the validator identity,
        # not of a particular experimental seed. In a real deployment, a
        # validator's hardware is fixed across runs. We derive hw_speed
        # deterministically from the validator ID so that seed 1000 and
        # seed 5000 see the same v003 with the same hardware. Only the
        # timing noise (network jitter, VDF completion order) varies across
        # seeds.
        import hashlib
        for i in range(n):
            vid = f"v{i:03d}"
            region = regions[i % len(regions)]
            # Deterministic per-validator hw_speed
            h = hashlib.sha256(f"hwspeed:{vid}".encode()).digest()
            u = int.from_bytes(h[:8], "big") / (2**64)
            # Convert uniform u to a normal sample via inverse CDF approx
            import math
            # Box-Muller with a second hash
            h2 = hashlib.sha256(f"hwspeed2:{vid}".encode()).digest()
            u2 = int.from_bytes(h2[:8], "big") / (2**64)
            z = math.sqrt(-2 * math.log(max(u, 1e-12))) * math.cos(2 * math.pi * u2)
            hw = max(0.5, self.cfg.validators.hw_speed_mean
                     + z * self.cfg.validators.hw_speed_std)
            self.validators[vid] = Validator(id=vid, stake=stakes[i], region=region,
                                              hw_speed=hw)

    def _stake_distribution(self, n: int) -> list[float]:
        dist = self.cfg.validators.stake_distribution
        if dist == "uniform":
            return [1.0] * n
        if dist == "zipf":
            return [1.0 / (i + 1) for i in range(n)]
        if dist == "whale":
            stakes = [1.0] * n
            for i in range(max(1, n // 10)):
                stakes[i] = 10.0
            return stakes
        return [1.0] * n

    def _install_attack_behaviours(self) -> None:
        target_ids = self.cfg.attack.target_validators
        for v in self.validators.values():
            if v.id in target_ids:
                v.behaviour = build_behaviour(self.cfg.attack.attack_id,
                                               self._attack_ctx)
            else:
                v.behaviour = build_behaviour("none", None)
        self._partition_links = set()
        self.partition_trace = []
        if self.cfg.attack.attack_id == "A12":
            if self.cfg.attack.target_validators:
                raise ValueError("A12 is network-only. Set target_validators to [].")
            region = self.cfg.attack.params.get("partition_region", "ap-south-1")
            if region not in self.network.regions.values():
                raise ValueError("Unknown partition region")
        # Crash-fault targets (B3): mark validators for crash at onset.
        if self.cfg.attack.attack_id == "B3_crash":
            for vid in target_ids:
                self.validators[vid].crash_at_round = self.cfg.attack.onset_round

    # ------------------------------------------------------------------
    # Event scheduling

    def schedule(self, delay_ms: float, callback: Callable, priority: int = 5) -> None:
        heapq.heappush(
            self.event_queue,
            ScheduledEvent(self.time_ms + delay_ms, priority, next(_EVENT_ID), callback),
        )

    def _emit(self, event_type: EventType, origin_node: str,
              provenance: Provenance, payload: dict,
              subject_role: SubjectRole = SubjectRole.NONE,
              round_override: int | None = None,
              view_override: int | None = None) -> None:
        eff_round = round_override if round_override is not None else self._current_round
        eff_view = view_override if view_override is not None else self._current_view
        active_attacks = []
        if self._attack_ctx and self._attack_ctx.is_active(eff_round):
            active_attacks = [self.cfg.attack.attack_id]
        label = AttackLabel(active_attack_ids=active_attacks, subject_role=subject_role)
        self.event_log.append(Event(
            event_type=event_type,
            round=eff_round,
            view=eff_view,
            timestamp_mono_ms=self.time_ms,
            origin_node=origin_node,
            provenance=provenance,
            attack_label=label,
            payload=payload,
        ))

    # ------------------------------------------------------------------
    # Main loop

    def run(self) -> list[Event]:
        # Kick off first round.
        self.schedule(0.0, self._start_round)
        while self.event_queue and self._current_round < self.cfg.n_rounds:
            ev = heapq.heappop(self.event_queue)
            self.time_ms = ev.time_ms
            ev.callback()
        return self.event_log

    # ------------------------------------------------------------------
    # Per-round lifecycle

    def _start_round(self) -> None:
        if self.cfg.attack.attack_id == "A12":
            active = self._attack_ctx.is_active(self._current_round)
            links = self.network.temporary_blocks
            if active and not self._partition_links:
                prior = links.copy()
                build_behaviour("A12", self._attack_ctx).install_network_effects(self)
                self._partition_links = links - prior
            elif not active and self._partition_links:
                links.difference_update(self._partition_links)
                self._partition_links.clear()
            self.partition_trace.append((self._current_round, self.time_ms, len(self._partition_links)))
        self._round_epoch += 1
        epoch = self._round_epoch
        for v in self.validators.values():
            v.maybe_crash(self._current_round)
        self._vdf_completions_this_round = []
        self._votes_this_round = set()
        self._leader_this_round = None
        self._round_committed = False
        self._equivocation_seen_this_round = False
        self._spurious_timeout_emitters = set()

        seed = self._derive_seed(self._current_round)
        self._emit(
            EventType.VDF_SEED_RELEASED,
            origin_node="system",
            provenance=Provenance(ProvenanceKind.NETWORK_OBSERVED, self_reported=False),
            payload={"seed": seed},
        )

        # Stake-weighted leader derivation from the VDF seed. This mirrors
        # the Fairness Witness protocol's leader-eligibility mechanism at
        # a coarse level: one designated proposer per round, chosen by
        # cumulative-stake bucketing over a seed-derived draw.
        self._leader_this_round = self._derive_leader(seed)

        for v in self.validators.values():
            if not v.is_crashed:
                self._schedule_vdf(v, epoch)

        base_to = self.cfg.protocol.round_timeout_ms
        self.schedule(base_to, lambda e=epoch: self._on_round_timeout(e), priority=9)

        # A3/A4: if any attacker validator wants to emit an early spurious
        # timeout this round, schedule it now. Multiple such timeouts from
        # different attackers can jointly exceed the view-change quorum.
        for v in self.validators.values():
            if v.is_crashed or v.behaviour is None:
                continue
            fire_at = v.behaviour.early_timeout_ms(self._current_round, base_to)
            if fire_at is None:
                continue
            self.schedule(
                fire_at,
                lambda vv=v, e=epoch: self._emit_spurious_timeout(vv, e),
                priority=8,
            )

    def _emit_spurious_timeout(self, v: Validator, epoch: int) -> None:
        """Attacker-initiated timeout emission (A3/A4). Fires even if the
        round is progressing normally — that's exactly when it's most
        detectable and most disruptive."""
        if epoch != self._round_epoch or v.is_crashed:
            return
        self._emit(
            EventType.TIMEOUT_GENERATED,
            origin_node=v.id,
            provenance=Provenance(ProvenanceKind.SELF_REPORTED, self_reported=True),
            payload={"validator": v.id, "spurious": True},
            subject_role=SubjectRole.PERPETRATOR,
        )
        # Count towards view-change quorum. If we have 2f+1 timeout emitters,
        # trigger view change immediately.
        self._votes_this_round  # touched for consistency (no-op)
        if not hasattr(self, "_spurious_timeout_emitters"):
            self._spurious_timeout_emitters = set()
        self._spurious_timeout_emitters.add(v.id)
        n_alive = sum(1 for vv in self.validators.values() if not vv.is_crashed)
        quorum = int(self.cfg.protocol.quorum_fraction * n_alive) + 1
        if len(self._spurious_timeout_emitters) >= quorum:
            # View change forced by attacker-driven timeout quorum
            self._emit(
                EventType.VIEW_CHANGE,
                origin_node="system",
                provenance=Provenance(ProvenanceKind.NETWORK_OBSERVED, self_reported=False),
                payload={"old_view": self._current_view,
                         "new_view": self._current_view + 1,
                         "spurious_quorum": True},
            )
            self._current_view += 1
            self.schedule(1.0, self._advance_round)

    def _derive_leader(self, seed: str) -> str:
        """Stake-weighted deterministic leader derivation from seed."""
        # Deterministic uniform draw in [0, 1) from the seed
        draw = int(seed, 16) / (16 ** len(seed))
        alive_stake = [(v.id, v.stake) for v in self.validators.values()
                        if not v.is_crashed]
        total = sum(s for _, s in alive_stake)
        if total <= 0:
            return alive_stake[0][0]
        cursor = 0.0
        target = draw * total
        for vid, stake in alive_stake:
            cursor += stake
            if cursor >= target:
                return vid
        return alive_stake[-1][0]

    def _derive_seed(self, round_: int) -> str:
        h = hashlib.sha256(f"genesis-{self.cfg.seed}-round-{round_}-view-{self._current_view}".encode()).hexdigest()
        return h[:16]

    def _schedule_vdf(self, v: Validator, epoch: int) -> None:
        base_ms = self.cfg.protocol.vdf_target_ms / max(0.5, v.hw_speed)
        if v.behaviour:
            base_ms = v.behaviour.vdf_time_modifier(self._current_round, base_ms)
        # Emit VDF_STARTED (self-reported, weaker).
        self._emit(
            EventType.VDF_STARTED,
            origin_node=v.id,
            provenance=Provenance(ProvenanceKind.SELF_REPORTED, self_reported=True),
            payload={"validator": v.id},
        )
        v.vdf_start_ms[self._current_round] = self.time_ms
        self.schedule(
            base_ms,
            lambda vv=v, target_ms=base_ms, e=epoch: self._on_vdf_done(vv, target_ms, e),
        )

    def _on_vdf_done(self, v: Validator, target_ms: float, epoch: int) -> None:
        # Stale callback from an earlier round — ignore.
        if epoch != self._round_epoch:
            return
        if v.is_crashed:
            return
        reported_ms = target_ms
        if v.behaviour is not None:
            reported_ms = v.behaviour.tamper_self_report(
                self._current_round, "vdf_completed_ms", target_ms
            )
        v.vdf_completed_ms[self._current_round] = self.time_ms
        self._emit(
            EventType.VDF_COMPLETED,
            origin_node=v.id,
            provenance=Provenance(ProvenanceKind.SELF_REPORTED, self_reported=True),
            payload={"validator": v.id, "elapsed_ms": reported_ms},
        )
        for other in self.validators.values():
            if other.id == v.id or other.is_crashed:
                continue
            self._network_send(v.id, other.id, EventType.PROOF_RECEIVED,
                               {"validator": v.id, "round": self._current_round})
        self._vdf_completions_this_round.append((self.time_ms, v.id))
        # Only the designated leader for this round may propose. This is
        # the VDF-paced leader-derivation model: eligibility is fixed by
        # seed + stake, timing is gated by the VDF proof of completion.
        if v.id == self._leader_this_round:
            self._make_leader_propose(v)

    def _make_leader_propose(self, leader: Validator) -> None:
        # Step 1: Emit PROPOSAL_CREATED immediately (leader's self-reported
        # claim of creation). Under A11 this can be tampered with, but the
        # detector should cross-check against VDF_COMPLETED anyway.
        if self._round_committed or leader.is_crashed:
            return
        phash = hashlib.sha256(
            f"{leader.id}-{self._current_round}-{self.time_ms}".encode()
        ).hexdigest()[:12]
        leader.proposed_hash[self._current_round] = phash
        self._emit(
            EventType.PROPOSAL_CREATED,
            origin_node=leader.id,
            provenance=Provenance(ProvenanceKind.SELF_REPORTED, self_reported=True),
            payload={"leader": leader.id, "hash": phash,
                     "vdf_completed_ms": leader.vdf_completed_ms.get(self._current_round)},
            subject_role=(SubjectRole.PERPETRATOR
                          if leader.behaviour and leader.behaviour.is_active(self._current_round)
                          else SubjectRole.NONE),
        )

        # Step 2: Attack-controlled delay before actually propagating.
        delay = 0.0
        if leader.behaviour is not None:
            delay = leader.behaviour.proposal_send_delay_ms(self._current_round)

        def _propagate():
            if self._round_committed or leader.is_crashed:
                return
            equivocate = (leader.behaviour is not None
                          and leader.behaviour.should_equivocate(self._current_round))
            equiv_hash = phash
            if equivocate:
                equiv_hash = hashlib.sha256(
                    f"{leader.id}-{self._current_round}-equiv".encode()
                ).hexdigest()[:12]
                # Emit a network-observable equivocation event. In real BFT,
                # this is generated when witnesses see two conflicting
                # proposals attributed to the same leader-round pair. Here
                # we emit it directly at the point of equivocation since
                # the ground truth is known to the simulator.
                self._emit(
                    EventType.CONFLICTING_PROPOSAL,
                    origin_node="system",
                    provenance=Provenance(ProvenanceKind.NETWORK_OBSERVED,
                                           self_reported=False),
                    payload={"leader": leader.id, "h1": phash, "h2": equiv_hash},
                    subject_role=SubjectRole.PERPETRATOR,
                )
                self._equivocation_seen_this_round = True
            for other in self.validators.values():
                if other.id == leader.id or other.is_crashed:
                    continue
                if leader.behaviour and not leader.behaviour.should_send_to(
                        self._current_round, other.id):
                    continue
                use_hash = equiv_hash if (equivocate and self.rng.random() < 0.5) else phash
                self._network_send(leader.id, other.id, EventType.PROPOSAL_RECEIVED,
                                   {"leader": leader.id, "hash": use_hash,
                                    "created_ms": self.time_ms - delay})

        self.schedule(delay, _propagate)

    # ------------------------------------------------------------------
    # Networking

    def _network_send(self, src: str, dst: str, kind: EventType, payload: dict) -> None:
        if self.network.is_blocked(src, dst) or self.network.is_dropped():
            return
        delay = self.network.one_way_delay_ms(src, dst)
        # Capture the round and view at send-time so that the delivered
        # event is attributed to the correct round even if the sender's
        # local clock has already advanced.
        send_round = self._current_round
        send_view = self._current_view
        sender_kind_map = {
            EventType.PROPOSAL_RECEIVED: EventType.PROPOSAL_SENT,
            EventType.VOTE_RECEIVED: EventType.VOTE_SENT,
            EventType.PROOF_RECEIVED: EventType.PROOF_SENT,
        }
        sender_kind = sender_kind_map.get(kind)
        if sender_kind is not None:
            self._emit(
                sender_kind, origin_node=src,
                provenance=Provenance(ProvenanceKind.NETWORK_OBSERVED, self_reported=False),
                payload={**payload, "dst": dst},
                round_override=send_round, view_override=send_view,
            )

        def _deliver():
            self._emit(
                kind, origin_node=dst,
                provenance=Provenance(ProvenanceKind.NETWORK_OBSERVED, self_reported=False),
                payload={**payload, "src": src},
                round_override=send_round, view_override=send_view,
            )
            self._on_message_received(dst, kind, payload, send_round)

        self.schedule(delay, _deliver)

    def _on_message_received(self, dst_id: str, kind: EventType, payload: dict,
                              send_round: int) -> None:
        v = self.validators.get(dst_id)
        if v is None or v.is_crashed:
            return
        # Ignore messages for stale rounds — the round has already committed.
        if send_round != self._current_round:
            return
        if kind == EventType.PROPOSAL_RECEIVED:
            proposal_hash = payload.get("hash")
            seen = v.proposed_hash.get(self._current_round)
            if seen is not None and seen != proposal_hash:
                self._equivocation_seen_this_round = True
                self._emit(
                    EventType.CONFLICTING_PROPOSAL,
                    origin_node=dst_id,
                    provenance=Provenance(ProvenanceKind.NETWORK_OBSERVED, self_reported=False),
                    payload={"h1": seen, "h2": proposal_hash, "leader": payload.get("leader")},
                )
            v.proposed_hash[self._current_round] = proposal_hash
            for other in self.validators.values():
                if other.id == v.id or other.is_crashed:
                    continue
                self._network_send(v.id, other.id, EventType.VOTE_RECEIVED,
                                   {"voter": v.id, "hash": proposal_hash})
            self._votes_this_round.add(v.id)
            self._maybe_commit()
        elif kind == EventType.VOTE_RECEIVED:
            self._votes_this_round.add(payload.get("voter"))
            self._maybe_commit()

    # ------------------------------------------------------------------
    # Commit / timeout

    def _maybe_commit(self) -> None:
        if self._round_committed:
            return
        n_alive = sum(1 for v in self.validators.values() if not v.is_crashed)
        needed = int(self.cfg.protocol.quorum_fraction * n_alive) + 1
        if len(self._votes_this_round) >= needed:
            self._round_committed = True
            self._emit(
                EventType.COMMIT,
                origin_node="system",
                provenance=Provenance(ProvenanceKind.NETWORK_OBSERVED, self_reported=False),
                payload={"votes": len(self._votes_this_round),
                         "leader": self._leader_this_round},
            )
            # Advance round on a small delay so the commit event has effect
            self.schedule(1.0, self._advance_round)

    def _on_round_timeout(self, epoch: int) -> None:
        if epoch != self._round_epoch:
            return
        if self._round_committed:
            return
        # Each alive validator may emit a timeout event. Attackers can advance
        # their local timeout to trigger view change earlier.
        for v in self.validators.values():
            if v.is_crashed:
                continue
            offset = 0.0
            if v.behaviour is not None:
                offset = v.behaviour.timeout_offset_ms(
                    self._current_round, self.cfg.protocol.round_timeout_ms
                )
            # Only emit if effective offset says the local timeout has fired
            effective_time = self.cfg.protocol.round_timeout_ms + offset
            if effective_time <= self.cfg.protocol.round_timeout_ms + 1e-6:
                self._emit(
                    EventType.TIMEOUT_GENERATED,
                    origin_node=v.id,
                    provenance=Provenance(ProvenanceKind.SELF_REPORTED, self_reported=True),
                    payload={"validator": v.id},
                    subject_role=(SubjectRole.PERPETRATOR
                                  if v.behaviour and v.behaviour.is_active(self._current_round)
                                  else SubjectRole.NONE),
                )
        self._emit(
            EventType.VIEW_CHANGE,
            origin_node="system",
            provenance=Provenance(ProvenanceKind.NETWORK_OBSERVED, self_reported=False),
            payload={"old_view": self._current_view, "new_view": self._current_view + 1},
        )
        self._current_view += 1
        # Retry same round with new view (simplified — no new proposer election)
        self.schedule(1.0, self._advance_round)

    def _advance_round(self) -> None:
        self._current_round += 1
        self._current_view = 0
        if self._current_round < self.cfg.n_rounds:
            self._start_round()
