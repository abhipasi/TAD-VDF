#!/usr/bin/env python3
"""Patch fig_detection_delay in scripts/plot_figures.py: bare scenario IDs
in numerical order, matching Figures 4 and 6. Data untouched."""
from pathlib import Path

p = Path("scripts/plot_figures.py")
s = p.read_text()

old_row   = 'rows.append({"config": e["experiment_id"], "delay": d})'
new_row   = 'rows.append({"config": _sid(e["experiment_id"]), "delay": d})'
old_order = 'order = sorted(df["config"].unique())'
new_order = ('order = sorted(df["config"].unique(),\n'
             '                   key=lambda c: (0 if c.startswith("B") else 1,\n'
             '                                  int(c[1:]) if c[1:].isdigit() else 999))')
old_tick  = "    plt.xticks(rotation=45, ha=\"right\")\n    plt.ylabel(\"Detection delay (rounds)\")"
new_tick  = "    plt.xticks(rotation=0, ha=\"center\")\n    plt.ylabel(\"Detection delay (rounds)\")"

for old, new, label in ((old_row, new_row, "row labels"),
                        (old_order, new_order, "ordering"),
                        (old_tick, new_tick, "tick rotation")):
    if old in s:
        s = s.replace(old, new, 1); print(f"  OK   {label}")
    else:
        print(f"  MISS {label}")
p.write_text(s)
