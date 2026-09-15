#!/usr/bin/env python3
"""
relabel_fig5.py -- fix the detection-delay figure (Figure 5).

That figure is produced by the original scripts/plot_figures.py, which
neither relabel_figures.py nor relabel_figures2.py touched. It still
shows old directory names (A4_viewchange_coord, A6_fork_warning,
A11_log_tampering) and sorts scenarios alphabetically, so A10 and A11
land between A1 and A2.

This patch makes it match Figures 4 and 6: bare A1..A12 identifiers in
numerical order. Full names go in the caption.

    python relabel_fig5.py
    python scripts/plot_figures.py results-merged-final --out figures-final
    cp figures-final/fig_detection_delay.pdf "<wherever Overleaf reads from>"

Data and values are untouched; only tick text and ordering change.
"""
import re
from pathlib import Path

HELPERS = '''
def _sid(name):
    """Bare scenario identifier: 'A6_fork_warning' -> 'A6'."""
    return name.split("_")[0]


def _sort_key(name):
    """Benign first, then attacks in numerical order (A2 before A10)."""
    sid = _sid(name)
    prefix = sid[0] if sid else "Z"
    try:
        num = int(sid[1:])
    except ValueError:
        num = 999
    return (0 if prefix == "B" else 1, num, name)
'''


def main() -> None:
    p = Path("scripts/plot_figures.py")
    if not p.exists():
        raise SystemExit(f"not found: {p} (run from the repository root)")
    s = p.read_text()

    if "_sort_key" not in s:
        anchor = s.find("\ndef ")
        s = s[:anchor] + "\n" + HELPERS + s[anchor:]
        print("  inserted helpers")

    # The delay figure builds its category labels from scenario directory
    # names. Replace whatever labelling expression it uses with _sid, and
    # sort by _sort_key. The exact source line varies, so try the common
    # shapes and report if none match.
    patterns = [
        (r'\[e\["scenario"\][^\]]*\]',            '[_sid(e["scenario"]) for e in entries]'),
        (r'\[s\.replace\("_", " "\) for s in [a-z_]+\]', '[_sid(s) for s in scen]'),
        (r'sorted\(set\(e\["scenario"\] for e in entries\)\)',
         'sorted(set(e["scenario"] for e in entries), key=_sort_key)'),
    ]
    hits = 0
    for pat, rep in patterns:
        s2 = re.sub(pat, rep, s)
        if s2 != s:
            s = s2; hits += 1
    p.write_text(s)

    if hits:
        print(f"  patched {hits} expression(s) in {p}")
    else:
        print(f"  WARNING: no label expression matched in {p}.")
        print("  Open fig_detection_delay in that file and change its")
        print("  xticklabels to use _sid(), and its ordering to _sort_key.")


if __name__ == "__main__":
    main()
