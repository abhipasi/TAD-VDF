# Version 2 evidence guide

## Check the archive

From the repository root, run `python reproducibility/v2/verify_results.py`. Python 3.13 was used to test the verifier. It requires only the standard library. No private workspace paths, network access or AWS account are needed.

The verifier checks 40 files against [the campaign lock](primary/LOCK.sha256) and 52 against [the result manifest](RESULTS.sha256). It checks ZIP integrity and member names, recalculates the primary macro-F1 from per-run confusion counts, aggregates stored comparator metrics, checks supplementary row counts and recomputes the direction and size of the disturbance contrasts. A failed check exits with an error. The manifests check file integrity and are not externally timestamped registrations.

The verifier does not rerun the simulator, reconstruct original events, refit models, regenerate figures, or independently recompute every score and interval. The archived primary inputs are extracts. Original full event logs are unavailable. Later feature analyses used reconstructed inputs. The package supports summary verification. Some original analysis scripts and fitted-model caches are outside this release.

## Evidence map

| Directory | Contents and interpretation |
|---|---|
| [primary](primary/) | Frozen simulator, configurations, requirements and protocol. Use this implementation for the December campaign. |
| [Primary results](results/primary/) | Three extracts per test run, comprising alerts, simulated exposure and scores. Also includes the decision audit and provenance table. |
| [Baselines](results/baselines/) | Comparator operating points, grids, paired seed summaries and intervals. |
| [Attribution](results/attribution/) | Retrospective five-feature refits and controlled masking of L in the original six-feature SVM. |
| [Zero-benign development selection](results/attribution/zero-benign/) | Secondary selection with no benign development flags. Benign test flags were allowed and reported. |
| [Sensitivity](results/sensitivity/) | Threshold sweep, supplementary simulation summaries and figures. |
| [Supplementary](results/supplementary/) | Supplementary protocol, controls, warnings, profile checks and round-level comparisons. |
| [Disturbances](results/disturbances/) | Separate exploratory study with mixed synthetic network and hardware changes. |

## Interpreting the numbers

Each of 15 configurations used 10 calibration seeds (1000–1009) and 15 test seeds (5000–5014), giving 150 calibration and 225 test runs. Each run simulated 20 validators for 3,000 rounds. The original plan retained ten perpetrator scenarios. The later nine-scenario summary averages A1–A6, A8, A9 and A11 equally. A10 duplicated A1 alert decisions. A7 models self-suppression and cannot establish attribution to honest victims. A12 is outside the primary campaign. The primary A8 did not emit early timeouts.

| Method | Attribution macro-F1 | Wrong in-window validator-rounds | Benign validator-round flags |
|---|---:|---:|---:|
| TAD-VDF | 0.8629 | 0 | 0 |
| Six-feature SVM | 0.8266 | 37,499 | 31 |
| Same fitted SVM with L masked | 0.8766 | 0 | 31 |
| Five-feature SVM | 0.8912 | 140 | 614 |
| Five-feature SVM with K = 2 | 0.8896 | 0 | 59 |

Wrong flags name non-designated validators during the scheduled incident. Post-attack persistence is separate. Benign totals cover B0–B3. The 59 flags represent three contiguous episodes. The five-feature refit changes the fitted model and operating point. Only fixed masking isolates the effect of setting L to zero in the original model.

## Where the finding changes

In a separate 270-simulation study, masking L removed 4,132 wrong flags on A2 and A8 without added stress but increased wrong flags by 21,861 and 10,142 under moderate and heavy stress. The prespecified robustness criterion failed. The joint stress design cannot identify individual causes. See the [study report](results/disturbances/Results.md). Do not pool these results with the main campaign.
