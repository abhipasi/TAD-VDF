# TAD-VDF: Timing Anomaly Detection Framework

**Companion codebase for**: *TAD-VDF: Runtime Detection of Timing Manipulation
and View-Change Abuse in VDF-Paced PoS–BFT Consensus.*

This repository is the reference implementation and experimental artefact
for the TAD-VDF paper. It provides (a) a discrete-event simulator of a
VDF-paced PoS–BFT protocol, (b) the runtime detector described in
Section 4 of the paper, (c) five baseline comparators (view-change
threshold, 3σ delay rule, EWMA change-point, Isolation Forest,
One-Class SVM), and (d) end-to-end experiment runners for the 15
reported scenarios in Section 5 (four benign and eleven adversarial,
including A10 threshold-hugging and A11 log-tampering). A12 is retained
only as an exploratory regional-partition confound and is excluded from
the paper's quantitative evaluation.

The simulator is a **complementary** artefact to the Rust simulator used
for the IEEE Access and IET Blockchain papers; it is Python-based to
maximise iteration speed on the detector, ML baselines, and feature
engineering. It is not intended as a replacement for the Rust codebase.

## Quick start

```bash
# Install
pip install -r requirements.txt
pip install -e .

# Smoke test — ~15 seconds
python scripts/smoke_test.py

# Development iteration — legacy single-run mode (calibration and test
# on the SAME seed, do NOT report these numbers in the paper):
python scripts/run_experiment.py configs/A1_delayed_proposal.yaml

# Publication workflow — held-out calibration + test seeds, frozen bundle
python scripts/run_publication.py configs/A1_delayed_proposal.yaml \
    --calib-seeds 10 --test-seeds 15

# Full publication sweep (10 calibration + 15 test seeds per config)
python scripts/run_publication.py configs/ --all \
    --calib-seeds 10 --test-seeds 15

# Aggregate with 95% CIs and paired significance tests
python scripts/analyze.py results_publication/
python scripts/plot_figures.py results_publication/ --out figures/
```

## Two-phase experimental protocol

Publication-quality results come from `scripts/run_publication.py`, which
enforces held-out evaluation:

1. **Calibration phase**: run simulator on `--calib-seeds` benign-only
   seeds. Fit TAD-VDF thresholds, weights, baseline profile, and all
   comparator ML models. Serialise as a `CalibrationBundle` to disk.
2. **Test phase**: run simulator on separate `--test-seeds` (which
   include the attack window). Load the bundle read-only. Evaluate.

The bundle is never mutated by test seeds. Recommended split:
`--calib-seeds 10 --test-seeds 15` for a 25-seed sweep. Only test-seed
metrics are reported in the paper.

Hardware speed and region assignment for each validator are derived
deterministically from the validator ID (not the seed), so calibration
and test seeds share the same "deployment" — only timing noise varies.
This mirrors real-world operation where operator hardware is fixed.

## Metrics

The evaluator reports two families:

**Attribution metrics** — did we correctly identify the perpetrator?
- `precision`, `recall`, `f1` — per (round, validator) pair
- `pr_auc`, `roc_auc` — from continuous scores
- `top1_attribution`, `top3_attribution` — is the attacker top-ranked?
- `far_alert` — fraction of attribution alerts naming an honest validator
- `far_validator` — fraction of honest validators flagged at least once
- `detection_delay_rounds` — first high/critical alert after onset

**Round-level metrics** — did we detect that an attack was happening?
- `round_level_precision`, `round_level_recall`, `round_level_f1`
- Reported so raw-observation baselines (which can't attribute) can be
  scored on the task they can perform

## Comparator groups

Ten comparators total, split into two groups:

**Feature-matched** (consume the same D/V/E/F/T/L feature vectors as
TAD-VDF; isolates scoring model):
- `view_change_threshold`, `three_sigma`, `ewma`, `isolation_forest`, `ocsvm`

**Raw-observation** (consume only per-round operational measurements —
proposal latency, VDF duration, timeout count, view-change rate, commit
latency, fork count; isolates protocol-aware feature engineering):
- `three_sigma_raw`, `ewma_raw`, `view_change_raw`,
  `isolation_forest_raw`, `ocsvm_raw`

Raw comparators are round-level only — they cannot perform validator
attribution. Report attribution F1 for feature-matched comparators and
round-level F1 for raw comparators.

## Repository layout

```
tad-vdf/
├── schema/event_schema.json      # JSON Schema v1.0 for the event log
├── src/tad_vdf/
│   ├── events.py                 # Event, Provenance, AttackLabel dataclasses
│   ├── config.py                 # Typed configs, YAML loader
│   ├── network.py                # LAN / geo_aws / adverse delay models
│   ├── attacks.py                # A1–A11 plus exploratory A12 behaviours
│   ├── validator.py              # Validator state
│   ├── simulator.py              # Discrete-event VDF-paced BFT engine
│   ├── baseline_profiler.py      # Robust median/MAD baseline profiler
│   ├── features.py               # D, V, E, F, T, L feature extraction
│   ├── scoring.py                # Composite score, thresholds, attribution
│   ├── detector.py               # TAD-VDF detector orchestrator
│   ├── baselines.py              # Five comparator detectors
│   ├── metrics.py                # Evaluation (P/R/F1/PR-AUC/attribution)
│   └── runner.py                 # Experiment orchestration
├── configs/                      # 15 reported YAMLs: A1–A11 and B0–B3
│   └── exploratory/               # Unreported exploratory configurations
├── scripts/                      # CLI runners and diagnostics
├── aws/                          # EC2 spot-fleet deployment
└── tests/                        # Pytest integration tests
```

## Reproducibility policy

- **Event schema**: `schema/event_schema.json` is version-tagged. Any
  simulator or deployed node emitting an event log MUST conform to this
  schema for the detector to consume it.
- **Randomness**: every source of randomness is seeded from
  `ExperimentConfig.seed`. Different runs with the same seed are
  bit-identical.
- **Attack labels are stripped**: `Event.strip_label()` is called before
  events reach the detector. Ground truth is used only for evaluation.
- **Config is single source of truth**: no magic constants in the
  simulator; all knobs are in the YAML.

## Mapping to the paper

| Paper section | Code |
|---|---|
| §3 Event-log schema | `schema/event_schema.json`, `src/tad_vdf/events.py` |
| §4.1 Baseline profiling | `src/tad_vdf/baseline_profiler.py` |
| §4.2 Feature extraction D,V,E,F,T,L | `src/tad_vdf/features.py` |
| §4.3 Composite scoring | `src/tad_vdf/scoring.py` |
| §4.4 Threshold calibration | `scoring.calibrate_thresholds` |
| §4.5 Persistence and hysteresis | `src/tad_vdf/detector.py` |
| §4.6 Attribution | `scoring.attribute_attack_type` |
| §5.2 Attacks A1–A9 | `src/tad_vdf/attacks.py` |
| §5.2 Additional scenarios A10–A11 | `attacks.py` (Threshold/LogTampering) |
| Exploratory regional partition | `configs/exploratory/A12_partition_confound.yaml` |
| §5.3 Baseline comparators | `src/tad_vdf/baselines.py` |
| §5.4 Network profiles | `src/tad_vdf/network.py` |
| §6 Evaluation | `src/tad_vdf/metrics.py` |

## Threat-model summary

Per §3.1 of the paper:

- Adversary controls a fraction f < 1/3 of stake (BFT safety threshold).
- Adversary may delay, drop selectively, equivocate, or tamper with
  self-reported log fields (A11).
- Corroboration is available: `Provenance.kind == "network_observed"` and
  `witness_ids` provide independent evidence.
- Detector runs on any node with access to the event stream; it is
  stateless across experiments except for the baseline profile.

## What is NOT in scope

- Real cryptographic VDF. The simulator models VDF completion as a
  wall-clock delay proportional to `hw_speed`; no real algebra runs.
- Full BFT correctness. Commit is on 2f+1 votes; view-change is
  simplified. This is enough for the observable timing surface TAD-VDF
  monitors but is not a certified BFT implementation.
- Byzantine collusion beyond what's expressible via attack behaviours in
  `attacks.py`. Extending to more sophisticated coordinated adversaries
  is straightforward: subclass `Behaviour` and register in
  `ATTACK_REGISTRY`.

## Frozen publication experiment

The paper-associated release corresponds to:

- Run ID: `tad-vdf-20260718-030030`
- Reported configurations: 15 (`A1–A11` and `B0–B3`)
- Seeds per configuration: 25
- Calibration seeds: 10
- Held-out test seeds: 15
- Held-out summaries: 225
- Total reported runs: 375
- Rounds per run: 3,000
- Validators per run: 20
- AWS region: `us-east-1`
- AWS instance type: `c6i.2xlarge`

Full generated results are excluded from GitHub and will be archived
separately in IEEE DataPort.

## Known limitations and next steps

- Leader-failure signal is currently blended into D; consider making it a
  separate seventh feature for cleaner attribution.
- No differential-privacy or witness-corroboration primitives — the
  paper's §7 discussion of these is aspirational; the detector's
  handling of `provenance.kind` is per-event but no aggregate
  distrust weighting is implemented yet.
- A9 intermittent on-off manipulation is the weakest adversarial
  scenario and performs below the strongest simple baseline on held-out
  attribution F1.
- Regional network partitions are not evaluated quantitatively in the
  paper. A12 is retained only as an exploratory configuration because
  correlated infrastructure failures may resemble coordinated timing
  manipulation without topology or network-health corroboration.

## Example artifacts and publication dataset

The `examples/` directory contains reduced output files for schema
inspection and workflow testing. These files are not the complete
experimental dataset.

The complete frozen outputs, calibration artifacts, held-out summaries,
aggregate tables, figures, manifests, and checksums will be deposited
separately in IEEE DataPort. The dataset DOI will be added after publication.

## Citation

If you use this code:

```bibtex
@misc{tad-vdf-2026,
  title  = {{TAD-VDF}: Runtime Detection of Timing Manipulation and
            View-Change Abuse in VDF-Paced PoS-BFT Consensus},
  author = {Pasi, Abhijeet A.},
  year   = {2026},
  note   = {In submission}
}
```

## Licence

The source code is released under the MIT License. See `LICENSE`.
