#!/usr/bin/env python3
"""
bench_chiavdf.py -- Wesolowski VDF microbenchmark via chiavdf.

Produces the CSV schema documented in src/tad_vdf/vdf_timing_adapter.py:

    trial_id,difficulty,generation_ms,verification_ms,proof_valid,hardware_label

Every row is a real measurement. If chiavdf is absent, or a proof fails
verification, the script says so and exits non-zero rather than writing a
number it cannot stand behind.

    python bench_chiavdf.py \
        --output artefacts/reviewer_experiments/vdf_microbenchmark.csv \
        --difficulties 100000 500000 1000000 \
        --trials 10 \
        --hardware-label "WSL2 Ubuntu x86_64"

NOTE ON WHAT THIS MEASURES. chiavdf evaluates a Wesolowski VDF over a
class group of imaginary quadratic order, the construction Chia deploys.
The difficulty parameter is the number of sequential squarings, not a
wall-clock target, so generation time is the quantity being measured
rather than a quantity being controlled. Verification time is measured
on the same proof in the same process.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import platform
import sys
import time
from pathlib import Path

try:
    import chiavdf
except ImportError:
    sys.exit("chiavdf not installed. Run: pip install chiavdf")

# chiavdf's standard discriminant size for the Chia mainnet parameters.
DISCRIMINANT_BITS = 1024
FORM_SIZE = 100


def bench_one(trial_id: int, difficulty: int, label: str) -> dict:
    """One generation + verification pair at the given difficulty."""
    # A distinct challenge per trial, so no result is reused.
    challenge = hashlib.sha256(
        f"tad-vdf-bench-{trial_id}-{difficulty}".encode()).digest()
    disc = chiavdf.create_discriminant(challenge, DISCRIMINANT_BITS)

    # The identity element of the class group, in chiavdf's serialisation.
    initial = b"\x08" + (b"\x00" * 99)

    t0 = time.perf_counter()
    proof = chiavdf.prove(challenge, initial, DISCRIMINANT_BITS, difficulty)
    gen_ms = (time.perf_counter() - t0) * 1000.0

    result_y = proof[:FORM_SIZE]
    result_proof = proof[FORM_SIZE:]

    t0 = time.perf_counter()
    ok = chiavdf.verify_n_wesolowski(
        str(disc).encode(), initial, result_y + result_proof, difficulty, 0, 0)
    ver_ms = (time.perf_counter() - t0) * 1000.0

    return {
        "trial_id": trial_id,
        "difficulty": difficulty,
        "generation_ms": round(gen_ms, 4),
        "verification_ms": round(ver_ms, 4),
        "proof_valid": bool(ok),
        "hardware_label": label,
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--difficulties", type=int, nargs="+",
                   default=[100000, 500000, 1000000])
    p.add_argument("--trials", type=int, default=10)
    p.add_argument("--hardware-label", default=None)
    a = p.parse_args()

    label = a.hardware_label or f"{platform.machine()} {platform.system()}"
    a.output.parent.mkdir(parents=True, exist_ok=True)

    rows, failures = [], 0
    tid = 0
    for d in a.difficulties:
        print(f"difficulty {d:,}")
        for _ in range(a.trials):
            tid += 1
            r = bench_one(tid, d, label)
            rows.append(r)
            if not r["proof_valid"]:
                failures += 1
            print(f"  trial {tid:3}  gen={r['generation_ms']:9.2f} ms  "
                  f"ver={r['verification_ms']:7.3f} ms  "
                  f"valid={r['proof_valid']}")

    with open(a.output, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["trial_id", "difficulty",
                                          "generation_ms", "verification_ms",
                                          "proof_valid", "hardware_label"])
        w.writeheader()
        w.writerows(rows)
    print(f"\nwrote {len(rows)} rows to {a.output}")

    import statistics as st
    for d in a.difficulties:
        g = [r["generation_ms"] for r in rows
             if r["difficulty"] == d and r["proof_valid"]]
        v = [r["verification_ms"] for r in rows
             if r["difficulty"] == d and r["proof_valid"]]
        if g:
            print(f"  {d:>9,}: gen mean={st.mean(g):9.2f} ms "
                  f"sd={st.stdev(g) if len(g) > 1 else 0:7.2f}   "
                  f"ver mean={st.mean(v):6.3f} ms")

    if failures:
        sys.exit(f"{failures} proofs failed verification -- do not use this CSV")


if __name__ == "__main__":
    main()
