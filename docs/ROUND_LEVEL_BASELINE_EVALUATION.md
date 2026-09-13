# Round-level baseline evaluation

This note documents exactly how per-validator baseline detector outputs
are converted into a single round-level score, so that raw-observation
comparators can be evaluated on a task they are designed for.

## Where the conversion happens in the code

The conversion is not a separate stage; it lives inside
`src/tad_vdf/metrics.py:evaluate`. The relevant block is:

```python
# Round-level detection: was any alert (of any kind) fired per round?
alerts_by_round: dict[int, list[Alert]] = {}
for a in alerts:
    if a.level in ("high", "critical"):
        alerts_by_round.setdefault(a.round, []).append(a)
predicted_attack_rounds = set(alerts_by_round.keys())
true_attack_rounds = gt.attack_rounds
```

Precision, recall, and F1 are then computed against `true_attack_rounds`
from the ground-truth manifest.

## Algorithm

```
INPUT
    alerts      : list of Alert (per detector, all rounds)
    ground_truth: set of attack rounds (from LabelledManifest)
    total_rounds: int
    ← thresholds already applied to per-validator scores by the detector,
      severity level "high" or "critical" set on Alert

STEP 1  aggregate: for each round r, the round is predicted "positive"
        if any high or critical alert (per-validator OR round-level)
        fires in round r.

STEP 2  compute confusion values:
        TP = |predicted ∩ true|
        FP = |predicted \ true|
        FN = |true \ predicted|

STEP 3  precision = TP / max(1, TP + FP)
        recall    = TP / max(1, TP + FN)
        F1        = 2·P·R / max(1e-9, P + R)
```

## Design points

The conversion uses an **any-validator-alert** rule rather than
`max(per_validator_score)` for two reasons:

1. **It matches what raw-observation baselines actually produce.** A raw
   observer emits a per-round alert or does not; it has no per-validator
   score to aggregate. Using "any alert" therefore evaluates every
   detector on its natural output type.

2. **It reuses the same persistence-K semantics for every family.**
   Because the alert list has already been filtered through
   `detector.close_round()`'s persistence logic (per
   `src/tad_vdf/detector.py:530-591`), both TAD-VDF and the baselines
   arrive at metrics computation with persistence already applied. No
   secondary aggregation rule is needed.

## Threshold handling

Round-level detection uses **the same alert levels** as per-validator
detection (`high` or `critical`). There is no separate round-level
threshold. This is consistent with the paper's decision to keep the
alert taxonomy uniform across output channels.

## Persistence handling

Persistence is applied inside the detector (`_recent_scores` and
`_recent_round_scores` in `TADVDFDetector.close_round`). Any Alert
already reflects K-round persistence. The round-level evaluation just
reads `alerts` and does not re-apply persistence.

## Feature inputs

- TAD-VDF: five perpetrator-oriented features D, V, E, F, T; scoring
  via `scoring.Scorer.score()`.
- Feature-matched baselines (EWMA, three-sigma, Isolation Forest,
  OCSVM, view-change threshold): the same five features.
- Raw-observation baselines (EWMA-raw, three-sigma-raw, Isolation
  Forest-raw, OCSVM-raw, view-change-raw): six per-round aggregate
  metrics extracted by
  `src/tad_vdf/baselines.py:extract_raw_observations` (mean proposal
  latency, mean VDF duration, timeout count, view-change count, commit
  latency, fork count).

## Fairness justification

- Feature-matched baselines and TAD-VDF are compared on validator
  attribution because they can produce per-validator outputs from the
  same inputs.
- Raw-observation baselines cannot attribute; they are compared only on
  round-level F1 because that is the task they are designed for.
- The "any high/critical alert per round" aggregation rule is the same
  across all detectors, ensuring symmetric evaluation.

## Where round-level metrics appear in outputs

- `summary.json` under `tad_vdf.round_level_{precision,recall,f1}` and
  `baselines.<detector_name>.round_level_{precision,recall,f1}`.
- `paired_significance.csv` compares seed-level F1 (Table 5 in the
  paper); round-level significance is deferred to future work as noted
  in the paper.
