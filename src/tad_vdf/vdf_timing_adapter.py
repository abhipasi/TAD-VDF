"""VDF timing adapter — feeds measured VDF timings into feature analysis.

This module accepts a CSV of measured VDF completion times from an
external verified implementation and produces per-validator VDF
observations that can be fed into the E-feature analysis.

The adapter itself does NOT implement a cryptographic VDF. It provides
a clean interface so a verified external implementation (in Rust or Go,
for example) can be plugged in via CSV.

Expected CSV format:
    trial_id,difficulty,generation_ms,verification_ms,proof_valid,hardware_label

Where:
    trial_id           — integer identifier
    difficulty         — the VDF difficulty parameter (T in Wesolowski)
    generation_ms      — measured generation time in milliseconds
    verification_ms    — measured verification time in milliseconds
    proof_valid        — True if the verifier accepted the proof
    hardware_label     — human-readable label (e.g. "baseline-x86",
                          "accelerated-gpu")

Only rows with proof_valid == True are used for downstream analysis.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass
class VDFMeasurement:
    trial_id: int
    difficulty: int
    generation_ms: float
    verification_ms: float
    proof_valid: bool
    hardware_label: str


def read_measurements(csv_path: Path) -> list[VDFMeasurement]:
    """Read a measurements CSV.

    Skips rows where proof_valid is not truthy or generation_ms is not
    positive. Raises ValueError if the header is missing required
    columns.
    """
    required = {"trial_id", "difficulty", "generation_ms",
                "verification_ms", "proof_valid", "hardware_label"}
    out: list[VDFMeasurement] = []
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"missing columns: {sorted(missing)}")
        for row in reader:
            try:
                pv = str(row["proof_valid"]).strip().lower() in \
                     ("true", "1", "yes", "y")
                if not pv:
                    continue
                gen = float(row["generation_ms"])
                if gen <= 0:
                    continue
                out.append(VDFMeasurement(
                    trial_id=int(row["trial_id"]),
                    difficulty=int(row["difficulty"]),
                    generation_ms=gen,
                    verification_ms=float(row["verification_ms"]),
                    proof_valid=True,
                    hardware_label=str(row["hardware_label"]),
                ))
            except (ValueError, KeyError):
                continue
    return out


def summarise(measurements: list[VDFMeasurement]) -> dict:
    """Return summary statistics per (hardware_label, difficulty)."""
    from collections import defaultdict
    import statistics

    grouped = defaultdict(list)
    for m in measurements:
        grouped[(m.hardware_label, m.difficulty)].append(m.generation_ms)

    result = {}
    for (label, diff), times in grouped.items():
        result[f"{label}_diff{diff}"] = {
            "n": len(times),
            "mean_ms": statistics.mean(times) if times else None,
            "median_ms": statistics.median(times) if times else None,
            "stdev_ms": statistics.stdev(times) if len(times) > 1 else None,
            "min_ms": min(times) if times else None,
            "max_ms": max(times) if times else None,
        }
    return result


def to_per_validator_baseline(
    measurements: list[VDFMeasurement], validator_ids: list[str]
) -> dict[str, list[float]]:
    """Distribute measured generation times across validators.

    Deterministic round-robin. This is a simple substitution model: each
    validator gets a repeatable slice of the measurement stream so E
    feature behaviour can be examined with real hardware timings while
    the rest of the simulation stays deterministic.
    """
    if not measurements or not validator_ids:
        return {}
    result: dict[str, list[float]] = {v: [] for v in validator_ids}
    for i, m in enumerate(measurements):
        vid = validator_ids[i % len(validator_ids)]
        result[vid].append(m.generation_ms)
    return result
