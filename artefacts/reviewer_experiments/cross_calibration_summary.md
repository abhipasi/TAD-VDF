# Common-B0 cross-calibration summary

This experiment tests whether TAD-VDF's advantage survives under a single deployment-realistic calibration profile (B0_normal), rather than the per-scenario calibration used in the paper's primary results.

## Interpretation guide

- Positive `delta_f1` means the common B0 calibration OUTperforms the scenario-specific bundle in that scenario.
- Negative `delta_f1` means the scenario-specific bundle captured that scenario better than a universal one would.
- For B0-B3 benign configurations, the primary metric is `total_attribution_alerts` — it should remain near zero.

## Per-scenario deltas

| Scenario | Δ F1 | Δ precision | Δ recall | Δ FAR-alert |
| --- | ---:| ---:| ---:| ---:|
| A1_delayed_proposal | +0.000 | +0.000 | +0.000 | +0.000 |
| A2_selective_propagation | +0.000 | +0.000 | +0.000 | +0.000 |
| A3_timeout_triggering | -0.000 | -0.000 | +0.000 | +0.000 |
| A4_viewchange_coord | -0.000 | -0.000 | +0.000 | +0.000 |
| A5_early_proof | +0.000 | +0.000 | +0.000 | +0.000 |
| A6_fork_warning | +0.000 | +0.000 | +0.000 | +0.000 |
| A7_leader_starvation | +0.000 | +0.000 | +0.000 | +0.000 |
| A8_mixed | -0.002 | -0.001 | -0.003 | +0.001 |
| A9_onoff | +0.000 | +0.000 | +0.000 | +0.000 |
| A10_threshold_hugging | +0.000 | +0.000 | +0.000 | +0.000 |
| A11_log_tampering | +0.000 | +0.000 | +0.000 | +0.000 |
| B0_normal | — | — | — | — |
| B1_geo_latency | +0.000 | +0.000 | +0.000 | +0.000 |
| B2_jitter | +0.000 | +0.000 | +0.000 | +0.000 |
| B3_crash | +0.000 | +0.000 | +0.000 | +0.000 |

## Benign alert integrity

Under the common B0 bundle, B1-B3 should continue to produce zero (or near-zero) attribution alerts. Elevated counts here would indicate the bundle is over-fit to the specific B0 profile.

| B config | Original alerts | Cross-cal alerts |
| --- | ---:| ---:|
| B0_normal | 0 | — |
| B1_geo_latency | 0 | 0 |
| B2_jitter | 0 | 0 |
| B3_crash | 0 | 0 |
