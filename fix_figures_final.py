#!/usr/bin/env python3
"""
fix_figures_final.py -- five cosmetic figure corrections.

Touches only presentation: bar placement, label positions, legend text,
axis spacing. No value, no data source, no ordering, no axis range and
no colour is altered.

    python fix_figures_final.py
    python plot_figures_v2.py all --results results-merged-final \
        --sensitivity results-sensitivity --out figures-v2
    python plot_figures_v3.py all --metrics artefacts/reviewer_experiments \
        --out figures-v3
    cp figures-v2/*.pdf figures-v3/*.pdf "<destination>"

Each edit reports OK or MISS. A MISS means the source has moved since I
last saw it -- paste the relevant function and I will write that one by
hand rather than guess.
"""
from pathlib import Path

V2, V3 = Path("plot_figures_v2.py"), Path("plot_figures_v3.py")


def edit(path: Path, pairs):
    if not path.exists():
        print(f"  skip (not found): {path}")
        return
    s = path.read_text()
    for old, new, label in pairs:
        if old in s:
            s = s.replace(old, new, 1)
            print(f"  OK   {label}")
        else:
            print(f"  MISS {label}")
    path.write_text(s)


# ---- 1. ablation: true side-by-side bars -----------------------------
# Bars were drawn at i-0.2 and i+0.2 with width 0.4, so they abut and an
# equal pair reads as one block. Narrow to 0.38 with a gap, and outline
# the second series so an equal pair stays legible.
ablation = [
 ('ax.bar([i - 0.2 for i in x], full, 0.4, label="all features",\n           color=NAVY)',
  'ax.bar([i - 0.21 for i in x], full, 0.38, label="all features",\n           color=NAVY)',
  "ablation: left bar width/offset"),
 ('ax.bar([i + 0.2 for i in x], removed, 0.4, label="feature removed",\n           color=RED)',
  'ax.bar([i + 0.21 for i in x], removed, 0.38, label="feature removed",\n           color=RED, edgecolor="black", linewidth=0.4)',
  "ablation: right bar width/offset/outline"),
]

# ---- 3. floor sensitivity: legend labels -----------------------------
floors = [
 ('label=scen.replace("_", " "))',
  'label=_SCEN_LEGEND.get(scen, scen.replace("_", " ")))',
  "floors: legend label lookup"),
]

# ---- 4. score timeline: legend text ----------------------------------
timeline = [
 ('label=f"attacker ({attacker})")',
  'label=f"representative attacker ({attacker})")',
  "timeline: legend text"),
]

# ---- 5. f1 by scenario: gap between benign and attack blocks ---------
f1gap = [
 ('    ax.set_xticks(range(len(scen)))\n    ax.set_xticklabels([_sid(s) for s in scen], rotation=0, ha="center")',
  '    n_benign = sum(1 for s in scen if s.startswith("B"))\n'
  '    if 0 < n_benign < len(scen):\n'
  '        ax.axvline(n_benign - 0.5, color="0.55", lw=0.7, ls="--", zorder=0)\n'
  '    ax.set_xticks(range(len(scen)))\n'
  '    ax.set_xticklabels([_sid(s) for s in scen], rotation=0, ha="center")',
  "f1: benign/attack separator"),
]

LEGEND_MAP = '''
_SCEN_LEGEND = {
    "A1_delayed_proposal": "A1 Delayed proposal",
    "A9_onoff": "A9 On-off",
}
'''

# ---- 2. attribution vs FAR: non-overlapping labels -------------------
# Replace the fixed (4, 3) offset with a per-point offset and a leader
# line, so crowded points in the high-attribution/low-FAR corner separate.
tradeoff_old = '''        ax.annotate(r["scenario"].split("_")[0], (far, t1),
                    textcoords="offset points", xytext=(4, 3), fontsize=6)'''
tradeoff_new = '''        _off = _LABEL_OFFSETS.get(r["scenario"].split("_")[0], (5, 4))
        ax.annotate(r["scenario"].split("_")[0], (far, t1),
                    textcoords="offset points", xytext=_off, fontsize=6,
                    arrowprops=dict(arrowstyle="-", lw=0.3, color="0.5",
                                    shrinkA=0, shrinkB=1.5)
                    if abs(_off[0]) > 8 or abs(_off[1]) > 8 else None)'''

OFFSETS = '''
# Manual label offsets in points, to separate the cluster at high
# attribution and low false-alarm rate. Presentation only.
_LABEL_OFFSETS = {
    "A1": (5, 4), "A2": (6, -9), "A3": (5, 5), "A4": (5, -10),
    "A5": (-14, 5), "A6": (6, 6), "A7": (6, -10), "A8": (-16, -8),
    "A9": (6, 4), "A10": (-18, 6), "A11": (-16, -9),
}
'''


def main() -> None:
    # helper tables first
    for path, block, marker in ((V2, LEGEND_MAP, "_SCEN_LEGEND"),
                                (V3, OFFSETS, "_LABEL_OFFSETS")):
        if path.exists():
            s = path.read_text()
            if marker not in s:
                a = s.find("\ndef ")
                s = s[:a] + "\n" + block + s[a:]
                path.write_text(s)
                print(f"  inserted {marker} into {path}")

    print("plot_figures_v2.py")
    edit(V2, ablation + floors + timeline + f1gap)
    print("plot_figures_v3.py")
    edit(V3, [(tradeoff_old, tradeoff_new, "tradeoff: label offsets")])
    print("\nRegenerate both, then inspect fig_attribution_vs_far.pdf --")
    print("the offsets are hand-set and may need nudging.")


if __name__ == "__main__":
    main()
