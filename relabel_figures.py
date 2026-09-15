#!/usr/bin/env python3
"""
relabel_figures.py -- regenerate Figures 4, 5 and 6 with current scenario
names.

The figure PDFs carry axis labels derived from directory names such as
A6_fork_warning and A11_log_tampering. Those names are obsolete in the
manuscript (A6 is equivocation; A11 is measurement-path manipulation),
so the images disagree with the text.

This patches the label function in plot_figures_v2.py and
plot_figures_v3.py, then you re-run both scripts. It changes labels only
-- no data, no ordering, no values.

    python relabel_figures.py            # patch
    python plot_figures_v2.py all --results results-merged-final \
        --sensitivity results-sensitivity --out figures-v2
    python plot_figures_v3.py all --metrics artefacts/reviewer_experiments \
        --out figures-v3

Then copy the regenerated PDFs to wherever the manuscript sources them.
"""
from pathlib import Path

LABELS = '''
SCENARIO_LABELS = {
    "A1": "A1 Delayed proposal",
    "A2": "A2 Selective propagation",
    "A3": "A3 Spurious timeout",
    "A4": "A4 Coordinated timeout",
    "A5": "A5 VDF speedup",
    "A6": "A6 Equivocation",
    "A7": "A7 Leader starvation",
    "A8": "A8 Composition",
    "A9": "A9 On-off",
    "A10": "A10 Chronic delay",
    "A11": "A11 Measurement-path manipulation",
    "A12": "A12 Partition confound (diagnostic)",
    "B0": "B0 Normal",
    "B1": "B1 Geographic latency",
    "B2": "B2 Jitter",
    "B3": "B3 Crash faults",
}


def _short(name):
    """Current scenario label from a result-directory name."""
    return SCENARIO_LABELS.get(name.split("_")[0], name.replace("_", " "))
'''


def patch(path: Path) -> None:
    if not path.exists():
        print(f"  skip (not found): {path}")
        return
    s = path.read_text()
    if "SCENARIO_LABELS" in s:
        print(f"  already patched: {path}")
        return
    # Replace an existing _short definition if present, else insert one.
    import re
    m = re.search(r'\ndef _short\([^)]*\)[^\n]*:\n(?:    .*\n|\n)*', s)
    if m:
        s = s[:m.start()] + "\n" + LABELS + s[m.end():]
    else:
        anchor = s.find("\ndef ")
        s = s[:anchor] + "\n" + LABELS + s[anchor:]
    path.write_text(s)
    print(f"  patched: {path}")


if __name__ == "__main__":
    for f in ("plot_figures_v2.py", "plot_figures_v3.py"):
        patch(Path(f))
    print("\nNow re-run both plotting scripts, then copy the PDFs across.")
    print("Check each figure: long labels may need rotation=45 or a smaller"
          " font at two-column width.")
