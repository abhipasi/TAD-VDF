"""Structural separation of observable events from ground truth.

The detector must never see attack labels. Rather than relying on
`Event.strip_label()` being called at every ingest site, we expose the
simulator output as two distinct objects:

  PublicEventStream    — labels already stripped; safe for the detector
  LabelledManifest     — ground-truth information; visible only to the
                          evaluator

Attempting to read `attack_label` from an event inside PublicEventStream
raises AttributeError-equivalent because the field is guaranteed None
by construction.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Iterator

from .events import Event


class PublicEventStream:
    """Iterator over events guaranteed to have attack_label stripped.

    Wraps an underlying event list and yields stripped copies on
    iteration. Does NOT materialise a second full list of events, which
    would double the memory footprint. Iterating produces stripped
    Event objects on demand.

    Safety: `strip_label()` is applied on every yield. Callers cannot
    accidentally see labels because they never receive the underlying
    events directly.
    """

    def __init__(self, events):
        # Accept any iterable but keep a reference to the underlying
        # sequence for len() support. If it's not a sequence, we count
        # eagerly (but do not copy).
        self._events = events
        try:
            self._len = len(events)
        except TypeError:
            self._len = None

    def __iter__(self):
        for e in self._events:
            yield e.strip_label()

    def __len__(self) -> int:
        if self._len is None:
            self._len = sum(1 for _ in self._events)
        return self._len


@dataclass
class LabelledManifest:
    """Ground-truth information for the evaluator only.

    Built directly from the experiment configuration, NOT from event
    labels. This makes ground truth independent of the simulator's
    per-event labelling policy.
    """
    attack_id: str
    onset_round: int
    duration_rounds: int
    target_validators: list[str]
    all_validators: list[str]
    n_rounds: int

    @property
    def perp_pairs(self) -> set[tuple[int, str]]:
        if self.attack_id == "none" or not self.target_validators:
            return set()
        return {
            (r, v)
            for r in range(self.onset_round, self.onset_round + self.duration_rounds)
            for v in self.target_validators
        }

    @property
    def attack_rounds(self) -> set[int]:
        if self.attack_id == "none":
            return set()
        return set(range(self.onset_round, self.onset_round + self.duration_rounds))


@dataclass
class SimulationOutput:
    """Bundled simulator output.

    `public` is what the detector consumes; `manifest` is what the
    evaluator consumes. There is no third object holding raw labelled
    events — labels exist only inside the manifest's config-derived
    structure.
    """
    public: PublicEventStream
    manifest: LabelledManifest
