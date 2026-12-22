# TAD VDF supplementary simulations v3

Local design record. No public registration. This version supersedes the unposted v2 design. The original detector alone is evaluated. All previous diagnostics including the original threshold sweep, comparator search, network warning breakdown and failed exploratory ablation were inspected before choosing this design. No model changes or threshold tuning on these supplementary outcomes.

## Design

Run 194 seeded local simulations with 20 validators and 3000 rounds. Use the verified reduced event simulator. It preserves detector-relevant events and random draws while omitting the full vote and proof message logs. Report these as simulations. Keep the original detector with its primary weights, histories, K of 3 and threshold floors. The main incident spans rounds 1500 through 2499 inclusive. The machine plan gives the exact parameters.

1. Four paired profile checks use A1 and B0 on primary seeds 5000 and 5001, replacing only profile 1009 with the archived 1008 profile. Compare to archived decisions. These checks are dependent on the primary data.
2. For 120 delay tests use the A1 bundle. Pair seeds 7000 through 7014 across eight injected lags. Multiply the median of 19 outgoing v007 calibrated link scales by 0, 3, 4.5, 5.25, 5.75, 3 atanh(0.20 times 1.06 divided by 0.22), 6.25 and 7. Zero is a benign control. The instantaneous delay-only boundary is 5.983476 standardized residual units subject to sample gates. The lag grid is in median link scale units. Link variation, residual aggregation and persistence may broaden or shift the empirical transition. Report every point including null effects, actual dispatch delay and actor opportunities.
3. For 40 mixed simulations calibrate only the original detector using ten benign A8 seeds 1100 through 1109, pooled thresholds and last reference profile. Freeze before testing. On seeds 7100 through 7114 pair the original A8 delay and selective suppression with an arm adding one 10 ms early timeout from v007 each incident round. Verify 1000 early emissions versus none, dispatch lag and suppressed recipients. Report differences without replacing the primary A8.
4. For 30 sham simulations compare B0 with the A1 path at zero added delay, both on the B0 bundle, paired on seeds 7100 through 7114. Require identical projected event hashes, simulated exposure, features, scores and decisions. Report every discrepancy.

## Analysis

Count high or critical validator-round flags and separate network warnings. Report mean per-seed precision, recall, F1 and conditional first correct delay in rounds, misses and total post-incident flags through round 2999. For controls report exposure and flags without attack F1. Report seed-paired descriptive differences and percentile intervals where applicable. No supplementary superiority test or parameter selection. Report integrity failures, failures to detect, residuals and adverse outcomes. Retain incomplete records. Local hashes establish file integrity only. Do not interpret this as externally timestamped preregistration.
