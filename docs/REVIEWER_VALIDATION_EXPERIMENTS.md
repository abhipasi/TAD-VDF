# Reviewer Validation Experiments

This document describes the experiments added to the TAD-VDF repository
in response to peer-review comments. All experiments run **locally**
and never overwrite the frozen publication results in
`results-merged-final/`.

## What is new vs the paper's original evaluation

The paper's original evaluation is preserved without modification. The
following additions live under `artefacts/reviewer_experiments/` and
`docs/`:

| Reviewer concern | Deliverable |
|---|---|
| 1  Real-VDF microbenchmark | `scripts/benchmark_real_vdf.py` (scaffold), `src/tad_vdf/vdf_timing_adapter.py`, `scripts/evaluate_measured_vdf_timings.py` |
| 2  Production-BFT integration | *Not implemented in this cycle* — see "unresolved concerns" below |
| 3  Parameter ablation | `scripts/run_sensitivity.py`, `scripts/analyze_sensitivity.py` |
| 4  Common-B0 cross-calibration | `scripts/run_cross_calibration.py`, `scripts/analyze_cross_calibration.py` |
| 5  Attack-active ground truth | `scripts/analyze_attack_active_ground_truth.py` |
| 6  False-attribution diagnostics | `scripts/analyze_false_attribution.py` |
| 7  A1/A10 framing (documentation) | Handled in the manuscript (§5.3, §6.2, Table 5) |
| 8  Recovery quantification | `scripts/analyze_recovery.py` |

Statistical reproducibility (paper's Table 5 and Wilcoxon method) is
verified by `scripts/export_seed_level_statistics.py`.

## Guarantees

- **A12 is exploratory only.** No script touches `A12_partition_confound.yaml`; the runner scripts explicitly exclude it.
- **Real-VDF results are not fabricated.** `benchmark_real_vdf.py` refuses to invent numbers; if no verified VDF implementation is available, it writes a clear "unavailable" report and exits with status 2.
- **Publication results are not overwritten.** All new outputs go to `artefacts/reviewer_experiments/` or `results-cross-calibration/`.

## Runtime and hardware

All experiments run on a single machine (WSL2 Ubuntu on a Windows host
is fine). No AWS, no cluster, no accelerator required.

| Experiment | Approximate local runtime | Memory |
|---|---|---|
| Recovery analysis | 30 s – 2 min | < 1 GB |
| False attribution | 30 s – 2 min | < 1 GB |
| Attack-active labels (A9) | 10 s | < 1 GB |
| Seed-level statistics | 30 s | < 1 GB |
| Cross-calibration full sweep | 6 – 10 h (14 scenarios × 15 test seeds) | ~ 8 GB peak |
| Sensitivity full sweep | 4 – 6 h | ~ 8 GB peak |
| VDF microbenchmark | depends on external VDF | — |

The four analysis-only scripts (recovery, false attribution, attack
active, seed-level stats) are fast because they read frozen CSVs. Only
the two runner scripts (cross-calibration, sensitivity) invoke the
simulator; those are the ones that take hours.

## Exact commands

### 0. Set up branch

```bash
cd ~/TAD_VDF/tad-vdf
git checkout -b reviewer-validation-experiments
```

### 1. Common-B0 cross-calibration (workstream 1)

Smoke test first:

```bash
python scripts/run_cross_calibration.py \
    --calibration-config configs/B0_normal.yaml \
    --config-dir configs \
    --smoke \
    --output-dir results-cross-calibration
```

Full sweep:

```bash
python scripts/run_cross_calibration.py \
    --calibration-config configs/B0_normal.yaml \
    --config-dir configs \
    --calib-seed-base 1000 --calib-seeds 10 \
    --test-seed-base 5000 --test-seeds 15 \
    --output-dir results-cross-calibration
```

Analyse:

```bash
python scripts/analyze_cross_calibration.py \
    --original-dir results-merged-final \
    --crosscal-dir results-cross-calibration \
    --output-dir artefacts/reviewer_experiments
```

Outputs:
- `results-cross-calibration/_common_b0_calibration_bundle/` — frozen bundle
- `results-cross-calibration/manifest.json` — SHA-256 hash, seeds, git commit
- `artefacts/reviewer_experiments/cross_calibration_metrics.csv`
- `artefacts/reviewer_experiments/cross_calibration_deltas.csv`
- `artefacts/reviewer_experiments/cross_calibration_summary.md`

The run is resumable: interrupt with Ctrl-C and re-run the same command to continue from the last completed (config, seed) pair.

### 2. Attack-active ground truth (workstream 2)

```bash
python scripts/analyze_attack_active_ground_truth.py \
    --input-dir results-merged-final \
    --output-dir artefacts/reviewer_experiments \
    --a9-on-rounds 40 --a9-off-rounds 40 \
    --attack-onset 1500 --attack-duration 1000
```

Outputs:
- `artefacts/reviewer_experiments/a9_label_comparison.csv`
- `artefacts/reviewer_experiments/attack_active_metrics.csv`
- `artefacts/reviewer_experiments/attack_active_summary.md`

For A2 and A6, hook-active labels require an instrumented re-simulation (out of scope for this pass; see attack_active_summary.md for the reason).

### 3. Recovery analysis (workstream 3)

```bash
python scripts/analyze_recovery.py \
    --input-dir results-merged-final \
    --output-dir artefacts/reviewer_experiments \
    --attack-end 2500 --n-rounds 3000 \
    --plot
```

Outputs:
- `artefacts/reviewer_experiments/recovery_by_seed.csv`
- `artefacts/reviewer_experiments/recovery_by_scenario.csv`
- `artefacts/reviewer_experiments/recovery_summary.md`
- `artefacts/reviewer_experiments/recovery_timeline_A{2,6,7,8}.png`

Censored recoveries are reported as `>499 rounds; not recovered within the observation horizon`. No recovery time is invented.

### 4. False-attribution diagnostics (workstream 4)

```bash
python scripts/analyze_false_attribution.py \
    --input-dir results-merged-final \
    --output-dir artefacts/reviewer_experiments \
    --scenarios A2_selective_propagation A6_fork_warning A8_mixed \
    --attack-onset 1500 --attack-end 2500 \
    --bootstrap 10000
```

Outputs:
- `artefacts/reviewer_experiments/false_attribution_by_seed.csv`
- `artefacts/reviewer_experiments/false_attribution_by_validator.csv`
- `artefacts/reviewer_experiments/false_attribution_summary.csv`
- `artefacts/reviewer_experiments/false_attribution_summary.md`

Bootstrap seed is fixed (`--seed 42`) for reproducibility.

### 5. Parameter sensitivity study (workstream 5)

Smoke test first:

```bash
python scripts/run_sensitivity.py --smoke \
    --config-dir configs \
    --output-dir results-sensitivity
```

Full run (uses the B0 bundle from workstream 1 to save time):

```bash
python scripts/run_sensitivity.py \
    --config-dir configs \
    --calibration-bundle results-cross-calibration/_common_b0_calibration_bundle \
    --test-seed-base 5000 --test-seeds 15 \
    --output-dir results-sensitivity
```

Analyse:

```bash
python scripts/analyze_sensitivity.py \
    --input results-sensitivity/sensitivity_results.csv \
    --output-dir artefacts/reviewer_experiments
```

Outputs:
- `results-sensitivity/sensitivity_results.csv` — per (variant × scenario × seed)
- `artefacts/reviewer_experiments/sensitivity_summary.csv`
- `artefacts/reviewer_experiments/sensitivity_heatmap.png`
- `artefacts/reviewer_experiments/sensitivity_summary.md`

### 6. VDF timing microbenchmark (workstream 6)

Try the auto-detecting scaffold:

```bash
python scripts/benchmark_real_vdf.py \
    --output artefacts/reviewer_experiments/vdf_microbenchmark.csv \
    --difficulties 100000 500000 1000000 --trials 10
```

If no verified implementation is installed, this exits with status 2 and writes a clear "unavailable" report to `artefacts/reviewer_experiments/vdf_microbenchmark_summary.md`.

If you have external measurements from a real VDF implementation, load them into the E-feature transform:

```bash
python scripts/evaluate_measured_vdf_timings.py \
    --measurements your_external_measurements.csv \
    --output artefacts/reviewer_experiments/vdf_feature_comparison.csv
```

CSV schema is documented in `src/tad_vdf/vdf_timing_adapter.py`.

### 7. Round-level baseline procedure (workstream 7)

No script — documentation only.

Read: `docs/ROUND_LEVEL_BASELINE_EVALUATION.md`.

The documented procedure is verified by `tests/test_round_level_baseline_documentation.py`.

### 8. Statistical reproducibility (workstream 8)

```bash
python scripts/export_seed_level_statistics.py \
    --input-dir results-merged-final \
    --output-dir artefacts/reviewer_experiments \
    --alternative two-sided \
    --zero-method wilcox \
    --method auto \
    --plot
```

Outputs:
- `artefacts/reviewer_experiments/seed_level_f1.csv`
- `artefacts/reviewer_experiments/paired_significance_verified.csv`
- `artefacts/reviewer_experiments/statistical_method.md`
- `artefacts/reviewer_experiments/f1_boxplots.png`

The reported W statistic is **W_pos** (sum of positive-difference ranks), not scipy's default `min(W_pos, W_neg)`. See `statistical_method.md` for the reason. Under complete rank separation with 15 paired seeds, W_pos = 15 × 16 / 2 = 120, matching the paper.

## Running the tests

```bash
pytest -q tests/
```

All tests are self-contained: they use synthetic fixtures and do not require `results-merged-final/` to be present. Coverage includes:

- A9 hook-active label determinism
- Recovery metric edge cases (no alerts, censored recoveries, missing scores)
- False-attribution bootstrap reproducibility, run-length calculation, in-window filtering
- Statistical family definitions (5 feature-matched, 5 raw; A7 and A12 excluded)
- Wilcoxon W_pos calculation and Holm-Bonferroni monotonicity
- VDF timing adapter CSV parsing and validation
- Round-level baseline documentation cross-check

Should compile all scripts:

```bash
python -m py_compile scripts/*.py
```

## What is not addressed in this pass

**Real-VDF microbenchmark**: The scaffold exists but no verified VDF implementation is installed in the current environment. To close this out, install `chiavdf` or an equivalent and re-run `benchmark_real_vdf.py`. Do not commit fabricated timings.

**Production BFT integration**: Trace-replay from a Tendermint or HotStuff client is not implemented in this cycle. This remains the strongest limitation of the paper's evaluation and should be positioned as the primary next step.

**A2 and A6 hook-active labels**: Their attack hooks make per-message RNG draws that are not reconstructable from frozen artefacts. Requires instrumented re-simulation.

## Assumptions

1. `configs/B0_normal.yaml`, `configs/A[1-11]_*.yaml`, and `configs/B[1-3]_*.yaml` exist in the repo's `configs/` directory. Files starting with `_` are ignored. A12 is explicitly excluded.
2. Test seeds are 5000–5014. Calibration seeds are 1000–1009.
3. Attack onset is round 1500 and duration is 1000 rounds unless overridden by CLI flags.
4. Perpetrator identities are hard-coded in `analyze_false_attribution.py::PERPETRATORS` and match the frozen YAMLs exactly. Cross-check by grep if in doubt.
5. All Python dependencies are the same versions as the frozen publication run; see `PIP_FREEZE.txt`.

## Recovering from failures

- **A cross-calibration seed crashes**: rerun the same command. Completed (config, seed) pairs are skipped via `summary.json` presence check.
- **A sensitivity variant fails**: the script logs and continues. Rerun after fixing the root cause; already-completed variants are not repeated.
- **A bundle load fails**: check that `results-cross-calibration/_common_b0_calibration_bundle/{meta.json,baseline_profile.pkl,fitted_baseline_models.pkl}` exist. If not, delete the incomplete directory and rerun `run_cross_calibration.py` — it will rebuild the bundle.

## Reproducing the manuscript tables

The paper's Tables 3–5 and headline numbers were computed from `results-merged-final/`. The reviewer-response experiments in this document produce **complementary** results:

- Table 3 (per-scenario detection) → augmented with recovery numbers in `recovery_by_scenario.csv`
- Table 4 (attribution and delay) → augmented with false-attribution CIs in `false_attribution_summary.csv`
- Table 5 (paired significance) → verified reproduction in `paired_significance_verified.csv`
- Section 6.8 (threats to validity) → concrete numbers in `recovery_summary.md` and `attack_active_summary.md`
