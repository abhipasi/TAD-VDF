# Victim evidence under benign disturbances

Local prospective analysis plan. Frozen before study simulation, after short software tests on disjoint seeds 910001–910005. This is an internal checksum record, not public preregistration. Exploratory extension of V12 after seeing its findings. No changes to the primary experiment. All outcomes, including contrary and failed checks, will be retained. No tuning on test results.

## Design

At each level, use 10 benign B0 calibration seeds 84000–84009, five development seeds 85000–85004 and 15 test seeds 86000–86014. Each development and test seed has B0, A2, A7 and A8 with matched disturbance schedule, validator set and leader sequence. The same seed IDs pair the levels. B0 is shared once per level and seed. Total 30 + 60 + 180 = 270 simulations. Each has 20 validators, 3000 rounds. Label designated actors in rounds 1500–2499. A2 and A8 designate v007. Keep the original A8 without early timeouts. A7 labels v003 and v011 as self-suppressing leaders, never as identifiable honest victims. Exclude A7 from tuning and the primary pair. Report its results separately.

## Synthetic stress conditions

Use the V3 reduced-event simulator as the potential proposal stream. Level 0 passes it through unchanged. Recompute timing and quorum in levels 1 and 2. Each proposal needs 14 peer receipts by 3000 ms. Late proposals beyond the deadline are discarded. A failed round generates timeouts at all 20 local monitors and a view change. Temporary outages affect proposal transport only. The local processes keep observing. Committed rounds have no local timeouts. T can rise through its failed-leader component. These are artificial stress levels, with no empirical frequency claim or full network simulation.

| Per 3000 rounds | 1 moderate | 2 heavy |
|---|---:|---:|
| Independent proposal loss per receiver | 0.5% | 3% |
| Common congestion episodes | 4 × 3 rounds +2150 ms | 12 × 5 rounds +2500 ms |
| One receiver processing pause +2300 ms | 15 × 3 rounds | 45 × 6 rounds |
| Two validators unavailable for sending/receiving | 5 × 6 rounds | 12 × 12 rounds |
| Additional per-validator compute time fixed per run | uniform 0–3% | uniform 0–12% |

Starts drawn uniformly over valid starts, overlaps allowed, same-type overlaps do not stack. Draws independent of attack labels. Underlying jitter streams can diverge after suppression. Check nonzero V, T and L in disturbed benign calibration and test runs. The joint design cannot isolate individual disturbances. Endpoints depend on this timeout convention.

## Frozen estimators and selection

One common benign bundle per level. Original detector weights and histories, pooled validator and round score quantiles 95/99/99.9% with original floors, frozen last calibration profile, high-or-higher at K=3. S6 uses D,V,E,F,T,L. S5 drops L. Z6 refits six columns with L always zero. Fit RBF One-Class SVM nu .05 with gamma scale on all 600000 calibration observations, identical rows grouped by frequency with gamma computed before grouping. Z6 need not equal S5 under gamma scale. Mask is the controlled contrast, applying S6 with L zero only at scoring and retaining the exact same fit, cutoff and K. S5 and Z6 are separate comparisons.

For each refit, development persistence K in 1,2,3,5,10. Strictly exceed the cutoff on each of K consecutive scores. Consider zero and quantiles .25,.5,.75,.85,.9,.95,.97,.98,.99,.995,.999,.9999,1 of valid rolling minima separately for benign and pooled A2/A8. Maximise mean over 10 attack runs of 2 TP / (1000 + predicted flags + total benign flags / 10). Ties prefer fewer benign flags, smaller K and earlier index. Write and hash selections before test generation. No A7 tuning.

## Decision rule and falsifiers

Primary contrast is fixed S6 versus mask on A2 and A8 jointly at each level. Predict fewer wrong flagged validator-rounds and preserved correct attribution. Require BOTH disturbed levels to meet all of the following for a robust result.

* Lower endpoint of the paired 95% bootstrap interval for wrong counts removed (S6 minus mask) above zero.
* At least 50% reduction of total wrong flags, with zero baseline considered no evidence.
* Lower endpoint for mean actor F1 change (mask minus S6) above zero and lower endpoint for recall change at least −0.01.

Failure at either level limits the claim. A rise in wrong flags or loss of correct detections counts against universal benefit. Summarise benign flags and round F1 independently. A7 and level 0 are descriptive checks. The margins are study-specific choices. Resample 15 matched seed IDs as blocks jointly over scenarios, 10000 percentile draws with NumPy seed 42, pointwise, no deployment inference. No post hoc exclusions.

Count all actor flags over 3000 rounds for F1, true only inside the designated window and actor set. Wrong means non-designated inside the window. Count distinct affected rounds and validators, longest consecutive wrong streak per validator, pooled wrong flags per affected round, and post-window persistence separately. Round F1 uses any actor flag plus persistent network warnings for TAD. Benign actor flags use all B0 rounds. Give per-seed results and checksums.
