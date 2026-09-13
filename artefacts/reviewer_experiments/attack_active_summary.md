# Attack-active ground truth: A9

## Method

- Configuration window: rounds [1500, 2500).
- Hook-active window: within the configuration window, only rounds where `(round - onset) mod (on + off) < on`, with `on = 40` and `off = 40`.

The hook-active labels are computed **deterministically from the frozen YAML** (no re-simulation, no RNG). This mirrors `OnOffAttack._phase_active` in `src/tad_vdf/attacks.py`.

## Results

| Labelling | Positive rounds | Mean F1 | Mean recall |
| --- | ---:| ---:| ---:|
| Configuration-window | 1000 | 0.525 | 0.356 |
| Hook-active | 520 | 0.418 | 0.352 |

Under hook-active labelling, the recall increase from 0.356 to 0.352 indicates how much of the A9 recall shortfall is caused by the over-broad configuration-window label versus the persistence-K design.

## Limitations for A2 and A6

A2's hook (`SelectivePropagationAttack.should_send_to`) and A6's hook (`EquivocationAttack.should_equivocate`) make per-message RNG draws that are not reconstructable from frozen artefacts alone. Reporting hook-active labels for those scenarios requires an instrumented re-simulation that records which rounds actually fired the attack effect. This is beyond the analysis-only scope of this script; a follow-up script would need to add an evaluation-only `attack_hook_active` structural field to the event log and re-run those two configurations.

Attack labels never enter the detector under either labelling — labels are only used to compute metrics outside the detector.