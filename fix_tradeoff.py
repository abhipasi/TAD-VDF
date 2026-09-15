#!/usr/bin/env python3
"""Merge coincident-point labels in fig_attribution_vs_far.

A3/A4, A5/A11 and A1/A10 land on the same coordinates, so separate
labels cannot be placed without collision. Group points that round to
the same position and label the group once. Presentation only."""
from pathlib import Path
p = Path("plot_figures_v3.py"); s = p.read_text()

old = """    fig, ax = plt.subplots(figsize=(COL_W, 2.6))
    for r in att:
        far = _f(r, "crosscal_mean_far_alert")
        t1 = _f(r, "crosscal_mean_top1_attribution")
        ax.scatter(far, t1, s=26, color=NAVY, zorder=3)"""
new = """    fig, ax = plt.subplots(figsize=(COL_W, 2.6))
    from collections import defaultdict
    groups = defaultdict(list)
    for r in att:
        far = _f(r, "crosscal_mean_far_alert")
        t1 = _f(r, "crosscal_mean_top1_attribution")
        groups[(round(far, 3), round(t1, 3))].append(
            r["scenario"].split("_")[0])
    for (far, t1), ids in groups.items():
        ids.sort(key=lambda s: int(s[1:]))
        ax.scatter(far, t1, s=26, color=NAVY, zorder=3)
        ax.annotate(", ".join(ids), (far, t1),
                    textcoords="offset points",
                    xytext=_LABEL_OFFSETS.get(ids[0], (5, 5)),
                    fontsize=6)
    for r in []:
        far = t1 = 0"""
assert old in s, "pattern not found"
s = s.replace(old, new, 1)

# drop the now-dead per-point annotate block
import re
s = re.sub(r'\n        _off = _LABEL_OFFSETS\.get.*?if abs\(_off\[0\]\) > 8 or abs\(_off\[1\]\) > 8 else None\)',
           '', s, flags=re.S)

s = s.replace('''_LABEL_OFFSETS = {
    "A1": (5, 4), "A2": (6, -9), "A3": (5, 5), "A4": (5, -10),
    "A5": (-14, 5), "A6": (6, 6), "A7": (6, -10), "A8": (-16, -8),
    "A9": (6, 4), "A10": (-18, 6), "A11": (-16, -9),
}''', '''_LABEL_OFFSETS = {
    "A1": (5, -10), "A2": (-18, -10), "A3": (-8, 6), "A5": (4, 5),
    "A6": (-22, -9), "A7": (5, 4), "A8": (-20, 4), "A9": (6, 3),
}''')
p.write_text(s); print("tradeoff labels merged")

# --- legend collisions -------------------------------------------------
from pathlib import Path as _P
v2 = _P("plot_figures_v2.py"); s2 = v2.read_text()
n = 0
# ablation: legend covers the -T bar
if 'ax.legend(loc="upper right")\n    fig.savefig(out / "fig_ablation.pdf")' in s2:
    s2 = s2.replace('ax.legend(loc="upper right")\n    fig.savefig(out / "fig_ablation.pdf")',
                    'ax.set_ylim(0, 1.22)\n    ax.legend(loc="upper right", ncol=2, framealpha=0.95)\n'
                    '    fig.savefig(out / "fig_ablation.pdf")', 1); n += 1
# f1: legend covers the tallest bars
if 'ax.set_ylim(0, 1.05)\n    ax.legend(loc="upper left", ncol=5)' in s2:
    s2 = s2.replace('ax.set_ylim(0, 1.05)\n    ax.legend(loc="upper left", ncol=5)',
                    'ax.set_ylim(0, 1.28)\n    ax.legend(loc="upper left", ncol=5, framealpha=0.95)', 1); n += 1
v2.write_text(s2); print(f"legend fixes applied: {n}/2")
