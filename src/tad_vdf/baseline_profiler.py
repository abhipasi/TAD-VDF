"""Baseline profiler.

Learns robust profiles of normal timing behaviour, conditioned on the
right granularity per the review:

- Proposal-arrival delays: per (src, dst) pair. Cold-start for a new
  leader falls back to per (src_region, dst_region) pair, then global.
- VDF completion times: per validator (hardware heterogeneity).
- View-change rate and equivocation rate: global (rare events).

The profiler uses medians and median absolute deviations rather than
means and standard deviations, since occasional extreme delays would
otherwise inflate the "normal" estimate and cause the detector to miss
sustained low-intensity attacks.
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

import numpy as np

from .events import Event, EventType


def _median_mad(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 1.0
    arr = np.asarray(values, dtype=float)
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    # Scale MAD to be consistent with standard deviation for Gaussian data
    return med, max(1.4826 * mad, 1e-3)


@dataclass
class BaselineProfile:
    """Snapshot of what 'normal' looks like."""
    proposal_delay: dict[tuple[str, str], tuple[float, float]] = field(default_factory=dict)
    proposal_delay_region: dict[tuple[str, str], tuple[float, float]] = field(default_factory=dict)
    proposal_delay_global: tuple[float, float] = (0.0, 1.0)
    vdf_time: dict[str, tuple[float, float]] = field(default_factory=dict)
    vdf_time_global: tuple[float, float] = (0.0, 1.0)
    view_change_rate: tuple[float, float] = (0.0, 1.0)
    equivocation_rate: tuple[float, float] = (0.0, 1.0)


class BaselineProfiler:
    """Streaming profiler.

    `observe(event)` updates rolling statistics. `snapshot()` returns a
    frozen BaselineProfile for the detector to use in normalisation.

    The hysteresis rule (review point 13): the *caller* — the detector —
    decides when to feed events to the profiler. During any high-suspicion
    interval, no updates happen. This module is therefore agnostic to
    'benign vs attack' and simply accumulates whatever it is given.
    """

    def __init__(self, regions: dict[str, str], window: int = 5000):
        self.regions = regions
        self.window = window
        self._delays: dict[tuple[str, str], deque[float]] = defaultdict(
            lambda: deque(maxlen=window)
        )
        self._delays_region: dict[tuple[str, str], deque[float]] = defaultdict(
            lambda: deque(maxlen=window)
        )
        self._delays_all: deque[float] = deque(maxlen=window)
        self._vdf_time: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=window)
        )
        self._vdf_time_all: deque[float] = deque(maxlen=window)
        self._view_changes_per_round: deque[int] = deque(maxlen=window)
        self._equivocations_per_round: deque[int] = deque(maxlen=window)
        self._round_view_change_counter: dict[int, int] = defaultdict(int)
        self._round_equiv_counter: dict[int, int] = defaultdict(int)

        # Track proposal-created times so PROPOSAL_RECEIVED can measure delay.
        self._proposal_created_at: dict[tuple[int, str], float] = {}

    # ---- ingest ----

    def observe(self, event: Event) -> None:
        if event.event_type == EventType.PROPOSAL_CREATED:
            key = (event.round, event.payload.get("leader") or event.origin_node)
            self._proposal_created_at[key] = event.timestamp_mono_ms
        elif event.event_type == EventType.PROPOSAL_RECEIVED:
            src = event.payload.get("src") or event.payload.get("leader")
            dst = event.origin_node
            created = self._proposal_created_at.get(
                (event.round, event.payload.get("leader") or src)
            )
            if created is None or src is None:
                return
            delay = event.timestamp_mono_ms - created
            if delay < 0:
                return
            self._delays[(src, dst)].append(delay)
            r_src = self.regions.get(src, "")
            r_dst = self.regions.get(dst, "")
            self._delays_region[(r_src, r_dst)].append(delay)
            self._delays_all.append(delay)
        elif event.event_type == EventType.VDF_COMPLETED:
            vid = event.payload.get("validator") or event.origin_node
            elapsed = event.payload.get("elapsed_ms")
            if elapsed is not None:
                self._vdf_time[vid].append(float(elapsed))
                self._vdf_time_all.append(float(elapsed))
        elif event.event_type == EventType.VIEW_CHANGE:
            self._round_view_change_counter[event.round] += 1
        elif event.event_type == EventType.CONFLICTING_PROPOSAL:
            self._round_equiv_counter[event.round] += 1

    def close_round(self, round_: int) -> None:
        self._view_changes_per_round.append(self._round_view_change_counter.pop(round_, 0))
        self._equivocations_per_round.append(self._round_equiv_counter.pop(round_, 0))

    # ---- snapshot ----

    def snapshot(self) -> BaselineProfile:
        prof = BaselineProfile()
        for k, v in self._delays.items():
            prof.proposal_delay[k] = _median_mad(list(v))
        for k, v in self._delays_region.items():
            prof.proposal_delay_region[k] = _median_mad(list(v))
        prof.proposal_delay_global = _median_mad(list(self._delays_all))
        for k, v in self._vdf_time.items():
            prof.vdf_time[k] = _median_mad(list(v))
        prof.vdf_time_global = _median_mad(list(self._vdf_time_all))
        prof.view_change_rate = _median_mad([float(x) for x in self._view_changes_per_round])
        prof.equivocation_rate = _median_mad([float(x) for x in self._equivocations_per_round])
        return prof

    # ---- helpers used by the feature extractor ----

    def expected_delay(self, src: str, dst: str, prof: BaselineProfile) -> tuple[float, float]:
        if (src, dst) in prof.proposal_delay:
            return prof.proposal_delay[(src, dst)]
        r_src = self.regions.get(src, "")
        r_dst = self.regions.get(dst, "")
        if (r_src, r_dst) in prof.proposal_delay_region:
            return prof.proposal_delay_region[(r_src, r_dst)]
        return prof.proposal_delay_global

    def expected_vdf_time(self, vid: str, prof: BaselineProfile) -> tuple[float, float]:
        return prof.vdf_time.get(vid, prof.vdf_time_global)
