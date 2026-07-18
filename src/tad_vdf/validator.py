"""Validator state.

The validator is a passive holder of state and per-instance modifiers
(hardware speed, region, stake). All actions are driven by the Simulator.
Attack behaviour is attached via `self.behaviour`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .attacks import Behaviour


@dataclass
class Validator:
    id: str
    stake: float
    region: str
    hw_speed: float = 1.0
    # Runtime state
    current_view: int = 0
    behaviour: "Behaviour | None" = None
    # Per-round volatile state
    vdf_start_ms: dict[int, float] = field(default_factory=dict)
    vdf_completed_ms: dict[int, float] = field(default_factory=dict)
    votes_seen: dict[int, set[str]] = field(default_factory=dict)
    proposed_hash: dict[int, str] = field(default_factory=dict)
    is_crashed: bool = False
    crash_at_round: int | None = None

    def maybe_crash(self, round_: int) -> None:
        if self.crash_at_round is not None and round_ >= self.crash_at_round:
            self.is_crashed = True
