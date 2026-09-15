#!/usr/bin/env python3
"""
relabel_figures2.py -- use bare scenario IDs on figure axes.

Supersedes relabel_figures.py. Two problems it fixes:

  1. fig_f1_by_scenario_v2 builds its tick labels inline with
     s.replace("_", " ") and never calls _short(), so the first patch
     did not reach it. It still showed A6 fork warning, A11 log
     tampering and so on.

  2. fig_attribution now carries the correct names, but eleven labels of
     up to 33 characters collide on a 432pt-wide axis.

Both are solved by printing A1, A2, ... B3 on the axis and putting the
full scenario names in the figure caption, which is the conventional
treatment at journal column width.

    python relabel_figures2.py
    python plot_figures_v2.py all --results results-merged-final \
        --sensitivity results-sensitivity --out figures-v2
    python plot_figures_v3.py all --metrics artefacts/reviewer_experiments \
        --out figures-v3

Data, ordering and values are untouched; only tick text changes.
"""
import re
from pathlib import Path

ID_FN = '''
def _sid(name):
    """Bare scenario identifier, e.g. 'A6_fork_warning' -> 'A6'."""
    return name.split("_")[0]
'''


def patch_v2(p: Path) -> None:
    if not p.exists():
        print(f"  skip (not found): {p}"); return
    s = p.read_text()
    if "_sid(" not in s:
        anchor = s.find("\ndef ")
        s = s[:anchor] + "\n" + ID_FN + s[anchor:]
    old = 'ax.set_xticklabels([s.replace("_", " ") for s in scen],\n                       rotation=45, ha="right")'
    new = 'ax.set_xticklabels([_sid(s) for s in scen], rotation=0, ha="center")'
    if old in s:
        s = s.replace(old, new); print(f"  patched tick labels: {p}")
    else:
        # tolerate reflowed source
        s2 = re.sub(r'ax\.set_xticklabels\(\[s\.replace\("_", " "\) for s in scen\][^)]*\)',
                    new, s)
        if s2 != s:
            s = s2; print(f"  patched tick labels (regex): {p}")
        else:
            print(f"  WARNING: tick-label line not found in {p} — check by hand")
    p.write_text(s)


def patch_v3(p: Path) -> None:
    if not p.exists():
        print(f"  skip (not found): {p}"); return
    s = p.read_text()
    # fig_attribution and fig_crosscal both build `names` from _short()
    before = s
    s = s.replace('names = [_short(r["scenario"]) for r in att]',
                  'names = [r["scenario"].split("_")[0] for r in att]')
    n = 0 if s == before else before.count('names = [_short(r["scenario"]) for r in att]')
    # rotation no longer needed for short ids
    s = s.replace('ax.set_xticklabels(names, rotation=45, ha="right")',
                  'ax.set_xticklabels(names, rotation=0, ha="center")')
    p.write_text(s)
    print(f"  patched {n} label list(s) and tick rotation: {p}")


if __name__ == "__main__":
    patch_v2(Path("plot_figures_v2.py"))
    patch_v3(Path("plot_figures_v3.py"))
    print("\nRe-run both plotting scripts, then copy the PDFs across.")
