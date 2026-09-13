"""Real-VDF timing microbenchmark harness.

This script exercises an EXTERNAL verified VDF implementation and records
generation/verification timings. It does NOT implement any cryptographic
VDF itself.

Currently the tad-vdf repository does not include a verified Wesolowski,
Pietrzak, or equivalent VDF dependency. Rather than fabricate benchmark
results, this script:

  1. Inspects `pip freeze` for known verified VDF packages (chia-vdf,
     py-vdf, klvm-vdf, etc.).
  2. If none is found, writes an "unavailable" report and exits with a
     non-zero status so downstream CI does not silently ignore the gap.
  3. If a supported package is found, runs the benchmark and produces
     `artefacts/reviewer_experiments/vdf_microbenchmark.csv` matching
     the schema accepted by `src/tad_vdf/vdf_timing_adapter.py`.

Do NOT modify this script to invent measurements. If no verified
implementation is available on your system, connect one and re-run.

Usage:
  python scripts/benchmark_real_vdf.py \\
      --output artefacts/reviewer_experiments/vdf_microbenchmark.csv \\
      --difficulties 100000 500000 1000000 \\
      --trials 10
"""
from __future__ import annotations

import argparse
import csv
import platform
import subprocess
import sys
from pathlib import Path


SUPPORTED_VDF_PACKAGES = [
    # (import_name, human_name)
    ("chiavdf", "chia-vdf"),
    ("vdf_py", "vdf-py"),
    ("classgroup", "classgroup (isogeny VDF utils)"),
]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True,
                   help="CSV output path.")
    p.add_argument("--difficulties", type=int, nargs="+",
                   default=[100000, 500000, 1000000])
    p.add_argument("--trials", type=int, default=10)
    p.add_argument("--hardware-label", type=str, default="unknown")
    return p.parse_args()


def _cpu_model() -> str:
    """Best-effort CPU model string across common platforms."""
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if line.startswith("model name"):
                        return line.split(":", 1)[1].strip()
        elif sys.platform == "darwin":
            out = subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                timeout=5
            )
            return out.decode().strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return platform.processor() or "unknown"


def _detect_vdf_package() -> tuple[str, str] | None:
    """Try to import each supported package. Return (import_name, human)
    for the first one that succeeds, else None."""
    for imp_name, human in SUPPORTED_VDF_PACKAGES:
        try:
            __import__(imp_name)
            return (imp_name, human)
        except ImportError:
            continue
    return None


def _write_unavailable_report(output: Path,
                              args: argparse.Namespace) -> None:
    """Write a clear "no VDF implementation available" report next to the
    CSV output path so downstream analysis surfaces the gap explicitly."""
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path = output.parent / "vdf_microbenchmark_summary.md"
    lines = [
        "# Real-VDF timing microbenchmark", "",
        "**Status: NOT RUN.**", "",
        "No verified VDF implementation is available in the current Python "
        "environment. This benchmark deliberately does not fabricate "
        "timings.",
        "",
        "## What was searched", "",
    ]
    for imp, human in SUPPORTED_VDF_PACKAGES:
        lines.append(f"- `import {imp}` → not found ({human}).")
    lines.append("")
    lines.append("## How to enable")
    lines.append("")
    lines.append(
        "Install a verified implementation and re-run this script. For "
        "example, `chiavdf` provides a well-audited Wesolowski VDF; "
        "`pip install chiavdf` (or the equivalent for your platform)."
    )
    lines.append("")
    lines.append("## Interim option — measured-timings CSV")
    lines.append("")
    lines.append(
        "If you have measurements from an external implementation, "
        "populate a CSV matching the schema documented in "
        "`src/tad_vdf/vdf_timing_adapter.py` and run:"
    )
    lines.append("")
    lines.append("```")
    lines.append(
        "python scripts/evaluate_measured_vdf_timings.py \\"
    )
    lines.append("    --measurements your_measurements.csv \\")
    lines.append("    --output artefacts/reviewer_experiments/"
                 "vdf_feature_comparison.csv")
    lines.append("```")
    report_path.write_text("\n".join(lines))


def main() -> int:
    args = parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)

    detected = _detect_vdf_package()
    if detected is None:
        _write_unavailable_report(args.output, args)
        print("No verified VDF implementation detected. See "
              f"{args.output.parent / 'vdf_microbenchmark_summary.md'}.")
        return 2

    imp_name, human = detected
    print(f"Detected: {human} ({imp_name})")

    # This branch requires the user to have a real implementation. We do NOT
    # invent timings. If you have chiavdf installed, this block would call
    # its API to generate and verify proofs; the exact API is
    # implementation-specific, so we leave a clear TODO here rather than
    # writing untested code that pretends to work.
    print("TODO: implement per-package benchmark calls for "
          f"{imp_name}. Do NOT commit fabricated timings.")
    return 3


if __name__ == "__main__":
    sys.exit(main())
