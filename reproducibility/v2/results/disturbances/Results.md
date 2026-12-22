# Masking victim evidence failed the two stress tests

**The frozen robustness criterion failed at both disturbed levels.** In the new no-added-stress runs the fixed SVM improved when L was masked. The direction reversed under both joint disturbances, in both A2 and A8. A7 responded differently. The study does not establish that benign timeouts alone explain the reversal.

## Controlled intervention

Mean attribution F1 across A2 and A8. Each level contains 30 attack runs paired by 15 seeds. The contrast is always within one fitted six-feature SVM and one selected operating point at a given level. Positive changes in wrong flags below mean more errors after masking. The downloadable intervals file uses the opposite sign for this metric to count removals.

| Stress | Wrong before → after | Net added [paired 95% interval] | Correct before → after | F1 before → after | Δ F1 [paired 95% interval] |
|---|---:|---:|---:|---:|---:|
| None added | 4,132 → 0 | −4,132 [−6,057, −2,207] | 27,502 → 27,502 | .7225 → .7581 | +.03557 [.01918, .05169] |
| Moderate | 346,630 → 368,491 | +21,861 [12,060, 31,872] | 29,654 → 29,654 | .0479 → .0463 | −.00159 [−.00214, −.00105] |
| Heavy | 310,107 → 320,249 | +10,142 [3,566, 16,732] | 29,511 → 29,521 | .0532 → .0509 | −.00230 [−.00304, −.00166] |

With no added stress 410 rounds contained wrong flags, averaging 10.08 non-designated validators. None remained after masking. Under either disturbance all 30,000 incident rounds were affected before and after. The average rose from 11.55 to 12.28 under moderate stress and from 10.34 to 10.67 under heavy stress. Some validators were flagged throughout the 1,000-round window. Round F1 was unchanged by masking at .7581, .5011 and .5011. Near-complete recall under stress reflects pervasive alerting.

## Refit comparisons

Each entry gives A2/A8 mean attribution F1 followed by benign flagged validator-rounds out of 900,000. Five-feature S5 and zero-column Z6 used their own fitted models and selected settings. The zero-column refit differs from masking L at inference. It estimates a different question.

| Method | None added | Moderate | Heavy |
|---|---:|---:|---:|
| TAD-VDF | .7220 / 0 | .0598 / 470,872 | .0601 / 471,855 |
| S6 | .7225 / 0 | .0479 / 609,545 | .0532 / 542,267 |
| S6 masked | .7581 / 0 | .0463 / 621,926 | .0509 / 562,804 |
| S5 | .7720 / 2 | .0589 / 490,216 | .0595 / 481,256 |
| Z6 | .7720 / 2 | .0587 / 490,812 | .0507 / 565,689 |

Even an always-positive actor prediction scores 2,000 / 61,000 = .0328 on each of these single-actor runs. None of the disturbed operating points provides credible operational attribution. The original nine-scenario aggregate does not describe this experiment. Development used only A2, A8 and B0. S6 selected K=3 without disturbances and K=10 with cutoff zero at both disturbed levels. Model, calibration and operating point thus vary across levels.

## What changed in benign data

All 10 calibration and 15 benign test runs per disturbed level activated V, T and L. In the 600,000 calibration observations at each level, L appeared 0, 64,218 and 184,401 times. V and T both activated 0, 108,941 and 354,025 times. T came through the failed-leader term, not an independent sample of honest local timeouts in successful rounds.

**Exploratory diagnostic.** Hardware speed is constant within a run but changes across runs. Adaptive calibration saw E equal to zero in all 1.8 million training observations. Testing used the last calibration seed's fixed reference. A faster benign machine relative to that reference can saturate E because within-validator time dispersion has a 0.001 ms floor. E alone can contribute 0.22 / 1.06 ≈ 0.20755 against the TAD high threshold of 0.20. The disturbed benign tests had positive E in 470,991 and 470,989 observations. TAD flagged 470,677 and 470,675 of those, respectively.

At each disturbed level, all 292,000 wrong TAD flags in the A2/A8 windows had positive E and also occurred at the matching validator and round in B0. S6 and masked S6 flagged that same set. Their net difference arose entirely among the other 278,000 non-designated observations with E equal to zero. Moderate errors there increased from 54,630 to 76,491 and heavy errors from 18,107 to 28,249. This is descriptive stratification of unchanged decisions. It does not simulate a hardware-free world. The large common error burden and the reversal of the masking contrast are distinct findings.

For a radial kernel with L always zero during fitting, the similarity of a test point to every support vector contains the same factor exp(−γ L²). Setting L to zero can only increase that similarity. When the support vectors include positive L values the factor becomes exp(−γ (L−Lᵢ)²), so masking can decrease similarity to some benign observations. This explains why the direction is no longer guaranteed. It does not isolate the contribution of each disturbance.

## A7 and historical evidence

A7 designates two self-suppressing validators and cannot establish honest-victim identification. For the fresh A7 tests masking changed wrong counts from 92,125 to 0, 234,789 to 180,685 and 167,668 to 159,516. Correct counts fell by 184, 251 and 92. Corresponding F1 changed from .3443 to .7657, .0815 to .0863 and .0939 to .0918. These are separate from the primary contrast.

Recounting historical A2/A8 predictions confirms 37,499 wrong flags across 3,206 affected rounds, or 11.70 per affected round. Correct counts stayed at 28,249. In historical A7, masking removed 167,860 wrong flags but reduced correct flags from 28,469 to 28,071. Historical settings and calibration differ from the fresh study.

## Interpretation

Restrict the original benefit to the tested clean calibration and settings. Do not generalise zero benign flags, superiority of removing L, or suitability for automated penalties. Hardware variation, congestion, loss, pauses and outages were varied together. The synthetic proposal-level model cannot identify their separate effects or measure real deployment rates. If another study is pursued, first separate fixed versus varying hardware from quiet versus disrupted networks and evaluate calibration and test features under comparable frozen references. No such follow-up was run.

The study used 270 simulations and 9 SVM fits. Seven software checks passed. A second persistence implementation recounted all 900 model-run outputs and checked episode totals, selection from the grids and calibration thresholds. No cloud resources, publication or manuscript changes were made.
