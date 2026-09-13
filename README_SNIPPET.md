# Snippet to add to README.md

Append the following section to your existing README.md, immediately
before the "Licence" section (or wherever fits your current structure).
Do not rewrite unrelated README content.

---

## Reviewer Validation Experiments

Peer-review comments motivated a set of additional experiments that
supplement (but do not replace) the paper's original evaluation. These
run locally, produce outputs under `artefacts/reviewer_experiments/`,
and leave the frozen publication results in `results-merged-final/`
untouched.

```bash
# One-time: create the review branch
git checkout -b reviewer-validation-experiments

# Recovery analysis, false-attribution diagnostics, attack-active labels,
# statistical reproducibility — all quick and use only frozen artefacts:
python scripts/analyze_recovery.py \
    --input-dir results-merged-final \
    --output-dir artefacts/reviewer_experiments --plot
python scripts/analyze_false_attribution.py \
    --input-dir results-merged-final \
    --output-dir artefacts/reviewer_experiments
python scripts/analyze_attack_active_ground_truth.py \
    --input-dir results-merged-final \
    --output-dir artefacts/reviewer_experiments
python scripts/export_seed_level_statistics.py \
    --input-dir results-merged-final \
    --output-dir artefacts/reviewer_experiments --plot

# Cross-calibration and sensitivity — hours of runtime:
python scripts/run_cross_calibration.py \
    --calibration-config configs/B0_normal.yaml \
    --config-dir configs --output-dir results-cross-calibration
python scripts/run_sensitivity.py \
    --config-dir configs \
    --calibration-bundle results-cross-calibration/_common_b0_calibration_bundle \
    --output-dir results-sensitivity
```

Full documentation: `docs/REVIEWER_VALIDATION_EXPERIMENTS.md`.
Round-level baseline conversion: `docs/ROUND_LEVEL_BASELINE_EVALUATION.md`.

Tests:

```bash
pytest -q tests/
```
