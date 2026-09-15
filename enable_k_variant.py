#!/usr/bin/env python3
"""Enable the persistence-K sensitivity variant.

DEFERRED_VARIANTS.md says K needs a bundle-vs-config reconciliation
layer. It does not: two_phase_runner.py:280 constructs the detector from
cfg_seed.detector, so overriding persistence_k on the scenario config is
sufficient. The bundle is untouched, so the frozen calibration still
applies.

Windows (Ws, Wl) remain genuinely deferred -- those change what the
baseline profiler accumulates and do require recalibration.
"""
import re
from pathlib import Path

p = Path("scripts/run_sensitivity.py")
s = p.read_text()
n = 0

# 1. register the variant class
old = '    "benign":    ["B1_geo_latency.yaml", "B2_jitter.yaml"],\n}'
new = ('    "benign":    ["B1_geo_latency.yaml", "B2_jitter.yaml"],\n'
       '    "K":         ["A1_delayed_proposal.yaml", "A9_onoff.yaml"],\n}')
if old in s:
    s = s.replace(old, new, 1); n += 1; print("  OK   registered K in VARIANT_SCENARIOS")
else:
    print("  MISS VARIANT_SCENARIOS")

# 2. helper
helper = '''

def _detector_with_k(det, k: int):
    """DetectorConfig with persistence_k overridden. The calibration
    bundle is unaffected: K is applied at alert time, not during
    baseline fitting."""
    return replace(det, persistence_k=k)
'''
if "_detector_with_k" not in s:
    anchor = s.find("def _weights_with_feature_removed")
    s = s[:anchor] + helper.lstrip("\n") + "\n" + s[anchor:]
    n += 1; print("  OK   added _detector_with_k")

# 3. build the K variants wherever the variant list is assembled
m = re.search(r'\n(\s*)variants\s*=\s*\[\]', s)
if m:
    ind = m.group(1)
    inject = (f'\n{ind}for _k in (1, 3, 5):\n'
              f'{ind}    if "K" in requested:\n'
              f'{ind}        variants.append({{\n'
              f'{ind}            "class": "K", "label": f"K={{_k}}",\n'
              f'{ind}            "scenarios": VARIANT_SCENARIOS["K"],\n'
              f'{ind}            "patch_weights": None, "patch_thresholds": None,\n'
              f'{ind}            "patch_detector": (lambda d, k=_k: _detector_with_k(d, k)),\n'
              f'{ind}        }})')
    s = s[:m.end()] + inject + s[m.end():]
    n += 1; print("  OK   injected K variant construction")
else:
    print("  MISS variants list -- paste the block that builds `variants`")

# 4. apply patch_detector when building var_cfg
old_cfg = "            var_cfg = replace(base_cfg, experiment_id=var_id)"
new_cfg = ("            var_cfg = replace(base_cfg, experiment_id=var_id)\n"
           "            if variant.get(\"patch_detector\"):\n"
           "                var_cfg = replace(var_cfg,\n"
           "                    detector=variant[\"patch_detector\"](var_cfg.detector))")
if old_cfg in s:
    s = s.replace(old_cfg, new_cfg, 1); n += 1; print("  OK   applied patch_detector to var_cfg")
else:
    print("  MISS var_cfg line")

p.write_text(s)
print(f"\napplied {n}/4")
print("If any MISS above, paste the named block and I'll write that part.")
