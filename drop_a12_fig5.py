#!/usr/bin/env python3
"""Exclude A12 from the detection-delay figure, matching Figure 4."""
from pathlib import Path
p = Path("scripts/plot_figures.py"); s = p.read_text()
old = 'rows.append({"config": _sid(e["experiment_id"]), "delay": d})'
new = ('sid = _sid(e["experiment_id"])\n'
       '        if sid == "A12":          # excluded confound, not an attack\n'
       '            continue\n'
       '        rows.append({"config": sid, "delay": d})')
assert old in s, "row-append line not found"
p.write_text(s.replace(old, new, 1)); print("A12 excluded from fig_detection_delay")
