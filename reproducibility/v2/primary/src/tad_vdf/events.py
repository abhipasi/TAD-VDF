"""Event dataclasses for TAD-VDF.

Every simulator action produces one or more events conforming to
`schema/event_schema.json`. The schema is the single source of truth for
reproducibility; these dataclasses are its Python counterpart.

Design decisions from the paper review:
- `provenance` distinguishes self-reported events (weaker evidence,
  vulnerable to log tampering) from network-observed events (stronger).
- `attack_label` carries ground truth for evaluation. The detector must
  NEVER read this field — it is stripped before the detector sees events.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any


class EventType(str, Enum):
    VDF_SEED_RELEASED = "VDF_SEED_RELEASED"
    VDF_STARTED = "VDF_STARTED"
    VDF_COMPLETED = "VDF_COMPLETED"
    PROOF_SENT = "PROOF_SENT"
    PROOF_RECEIVED = "PROOF_RECEIVED"
    PROPOSAL_CREATED = "PROPOSAL_CREATED"
    PROPOSAL_SENT = "PROPOSAL_SENT"
    PROPOSAL_RECEIVED = "PROPOSAL_RECEIVED"
    VOTE_SENT = "VOTE_SENT"
    VOTE_RECEIVED = "VOTE_RECEIVED"
    TIMEOUT_GENERATED = "TIMEOUT_GENERATED"
    VIEW_CHANGE = "VIEW_CHANGE"
    COMMIT = "COMMIT"
    CONFLICTING_PROPOSAL = "CONFLICTING_PROPOSAL"
    NETWORK_CONDITION = "NETWORK_CONDITION"


class ProvenanceKind(str, Enum):
    SELF_REPORTED = "self_reported"
    NETWORK_OBSERVED = "network_observed"
    CORROBORATED = "corroborated"


class SubjectRole(str, Enum):
    PERPETRATOR = "perpetrator"
    VICTIM = "victim"
    BYSTANDER = "bystander"
    NONE = "none"


@dataclass
class Provenance:
    kind: ProvenanceKind
    self_reported: bool
    witness_ids: list[str] = field(default_factory=list)


@dataclass
class AttackLabel:
    """Ground-truth label. STRIPPED before events reach the detector."""
    active_attack_ids: list[str] = field(default_factory=list)
    subject_role: SubjectRole = SubjectRole.NONE


@dataclass
class Event:
    event_type: EventType
    round: int
    view: int
    timestamp_mono_ms: float
    origin_node: str
    provenance: Provenance
    timestamp_wall_ms: float | None = None
    attack_label: AttackLabel | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["event_type"] = self.event_type.value
        d["provenance"]["kind"] = self.provenance.kind.value
        if self.attack_label is not None:
            d["attack_label"]["subject_role"] = self.attack_label.subject_role.value
        return d

    def strip_label(self) -> "Event":
        """Return a copy without ground-truth labels — for detector consumption."""
        return Event(
            event_type=self.event_type,
            round=self.round,
            view=self.view,
            timestamp_mono_ms=self.timestamp_mono_ms,
            origin_node=self.origin_node,
            provenance=self.provenance,
            timestamp_wall_ms=self.timestamp_wall_ms,
            attack_label=None,
            payload=dict(self.payload),
        )
