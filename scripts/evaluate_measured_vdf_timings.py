"""Evaluate measured VDF timings against the E feature.

Reads a measurements CSV (schema defined in
`src/tad_vdf/vdf_timing_adapter.py`), computes the same robust z-score
transform the E feature uses, and reports summary comparisons against
the simulator's synthetic timings.

Does NOT execute a real VDF. Consumes only pre-recorded measurements.

Usage:
  python scripts/evaluate_measured_vdf_timings.py \\
      --measurements artefacts/reviewer_experiments/vdf_microbenchmark.csv \\
      --output artefacts/reviewer_experiments/vdf_feature_comparison.csv
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
from statistics import median

import pandas as pd

from tad_vdf.vdf_timing_adapter import read_measurements, summarise


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--measurements", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--simulated-mean-ms", type=float, default=1000.0,
                   help="Simulator's VDF target for comparison.")
    return p.parse_args()


def _mad(values: list[float], med: float) -> float:
    return median([abs(v - med) for v in values]) if values else 1.0


def _robust_z(x: float, med: float, mad: float) -> float:
    z = (x - med) / max(mad, 1e-6)
    return max(0.0, z)


def _tanh_squash(z: float) -> float:
    return math.tanh(z / 3.0)


def main() -> None:
    args = parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)

    measurements = read_measurements(args.measurements)
    if not measurements:
        print(f"No usable measurements in {args.measurements}. "
              "Nothing to write.")
        return

    summary = summarise(measurements)

    rows = []
    for group_key, stats in summary.items():
        med = stats["median_ms"] or 0.0
        # Use MAD of the raw values in this group
        group_vals = [m.generation_ms for m in measurements
                      if f"{m.hardware_label}_diff{m.difficulty}" == group_key]
        mad = _mad(group_vals, med) if group_vals else 1.0

        # Compare a hypothetical accelerated measurement (max in group) to
        # the group median. This mimics the E-feature computation for the
        # A5 attacker's under-reported time.
        max_ms = stats["max_ms"] or med
        min_ms = stats["min_ms"] or med
        z_max = _robust_z(max_ms, med, mad)
        z_min = _robust_z(min_ms, med, mad)
        e_max = _tanh_squash(z_max)
        e_min = _tanh_squash(z_min)

        rows.append({
            "group": group_key,
            "n_measurements": stats["n"],
            "median_ms": med,
            "mad_ms": mad,
            "max_ms": max_ms,
            "min_ms": min_ms,
            "E_at_max": e_max,
            "E_at_min": e_min,
            "simulator_mean_ms": args.simulated_mean_ms,
            "notes":
                "E_at_max close to zero means measured VDF exhibits no "
                "positive-side timing anomaly; nonzero E_at_max would indicate "
                "a real acceleration signal analogous to the A5 scenario.",
        })

    df = pd.DataFrame(rows)
    df.to_csv(args.output, index=False)
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
