# Statistical method — reproducibility notes

## Software versions used to produce this analysis

- Python: `3.12.3`
- SciPy: `1.18.0`
- NumPy: `2.5.1`
- pandas: `3.0.3`
- Platform: `Linux-6.6.87.2-microsoft-standard-WSL2-x86_64-with-glibc2.39`

## Wilcoxon signed-rank test

- Test: `scipy.stats.wilcoxon(x, y, alternative='greater', zero_method='wilcox', method='auto')`
- Alternative: `greater` — x is stochastically larger than y.
- Zero-difference handling: `wilcox` — drops zero-difference pairs before ranking (the classical Wilcoxon procedure).
- Method: `auto` — `auto` picks exact for small n, asymptotic normal otherwise. For 15 paired seeds SciPy uses the exact method (n × (n+1) / 2 = 120 possible orderings; the exact distribution is enumerable).
- Test statistic reported: sum of positive ranks. Under complete rank separation with n = 15 paired seeds, this attains its maximum value W = 120.

## Effect size

- Matched-pairs rank-biserial correlation: `r_rb = (W_pos − W_neg) / (W_pos + W_neg)` with ranks over |d_i| for non-zero differences. Under complete rank separation (all differences positive, all differences negative), |r_rb| = 1.00. This bound is the same one that produces the W = 120 value above; the two are equivalent under complete rank separation for n = 15.

## Correction family

- Feature-matched attribution family: 5 baselines (ewma, three_sigma, isolation_forest, ocsvm, view_change_threshold).
- Raw-observation family (separate, evaluated only on round-level F1): 5 baselines (ewma_raw, three_sigma_raw, isolation_forest_raw, ocsvm_raw, view_change_raw).
- Holm-Bonferroni correction applied **within each scenario** across the 5-baseline feature-matched family. This gives 10 scenarios × 5 baselines = 50 comparisons total, but the correction unit is 5-per-scenario, not 50 or 100.

## Confidence-interval interpretation

The bootstrap intervals reported in Table 3 of the manuscript are narrow because:

- The simulator is fully deterministic given the seed.
- Scenario parameters are fixed across seeds.
- Between-seed variation arises only from the pseudo-random draws   used inside the attack hooks (e.g. A6 equivocation timing) and   the network jitter model.
- Under complete rank separation, the paired-difference   distribution has no negative mass, so its bootstrap dispersion   is small.

These narrow intervals **describe the controlled simulation** and should not be interpreted as evidence of universal robustness. External-validity limitations are enumerated in the manuscript's threats-to-validity section.

## Reproducibility

The exact CSV file used for the paper's Table 5 significance values is `results-merged-final/paired_significance.csv` in the artefact repository. Running this script writes `paired_significance_verified.csv` in the output directory. The two files should agree bit-for-bit modulo floating-point precision at the 12th decimal digit. Any material disagreement is a bug and should be reported.