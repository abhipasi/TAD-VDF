#!/usr/bin/env python3
"""Final figure corrections: separate coincident labels with leader
lines, annotate ablation values, cap F1 axes at 1.0. Presentation only."""
import re
from pathlib import Path

# ---- 1. tradeoff: four separate labels, leader lines -----------------
v3 = Path("plot_figures_v3.py"); s = v3.read_text()
old = '''    for (far, t1), ids in groups.items():
        ids.sort(key=lambda s: int(s[1:]))
        ax.scatter(far, t1, s=26, color=NAVY, zorder=3)
        ax.annotate(", ".join(ids), (far, t1),
                    textcoords="offset points",
                    xytext=_LABEL_OFFSETS.get(ids[0], (5, 5)),
                    fontsize=6)'''
new = '''    for (far, t1), ids in groups.items():
        ids.sort(key=lambda s: int(s[1:]))
        ax.scatter(far, t1, s=26, color=NAVY, zorder=3)
        if len(ids) == 1:
            ax.annotate(ids[0], (far, t1), textcoords="offset points",
                        xytext=_LABEL_OFFSETS.get(ids[0], (5, 5)), fontsize=6)
        else:
            # Coincident points: fan the labels out and draw leader lines
            # so each identifier is individually readable.
            fan = [(-13, 9), (11, 9), (-13, -13), (11, -13)]
            for k, sid in enumerate(ids):
                ax.annotate(sid, (far, t1), textcoords="offset points",
                            xytext=fan[k % len(fan)], fontsize=6,
                            arrowprops=dict(arrowstyle="-", lw=0.35,
                                            color="0.45", shrinkA=0,
                                            shrinkB=2))'''
assert old in s, "tradeoff block not found"
v3.write_text(s.replace(old, new, 1)); print("  OK   tradeoff: separate labels + leader lines")

# ---- 2 & 3. ablation annotations, axis caps, legends -----------------
v2 = Path("plot_figures_v2.py"); s = v2.read_text()
n = 0

old_ab = '''    ax.set_xticks(list(x))
    ax.set_xticklabels([f"−{f}" for f in feats])
    ax.set_ylabel("F1")'''
new_ab = '''    for i, val in enumerate(removed):
        ax.annotate(f"{val:.3f}", (i + 0.21, val), ha="center", va="bottom",
                    fontsize=6, xytext=(0, 2), textcoords="offset points")
    ax.set_xticks(list(x))
    ax.set_xticklabels([f"−{f}" for f in feats])
    ax.set_ylabel("F1")'''
if old_ab in s:
    s = s.replace(old_ab, new_ab, 1); n += 1; print("  OK   ablation: value annotations")
else:
    print("  MISS ablation: value annotations")

for old, new, label in [
    ('ax.set_ylim(0, 1.22)\n    ax.legend(loc="upper right", ncol=2, framealpha=0.95)',
     'ax.set_ylim(0, 1.0)\n    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01),\n              ncol=2, frameon=False)',
     "ablation: ylim 1.0, legend above axes"),
    ('ax.set_ylim(0, 1.28)\n    ax.legend(loc="upper left", ncol=5, framealpha=0.95)',
     'ax.set_ylim(0, 1.0)\n    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01),\n              ncol=5, frameon=False)',
     "f1: ylim 1.0, legend above axes"),
]:
    if old in s:
        s = s.replace(old, new, 1); n += 1; print(f"  OK   {label}")
    else:
        print(f"  MISS {label}")
v2.write_text(s); print(f"\napplied {n + 1} edits")
