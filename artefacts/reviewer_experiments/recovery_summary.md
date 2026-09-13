# Recovery analysis summary

Attack window ends at round 2500.
Recovery time is defined as the number of rounds after the attack window ends until the maximum per-round score across all validators first falls below the suspicious threshold (0.1) and stays below it for the remainder of the experiment.

Where recovery is not observed before the end of the experiment (round 3000), the scenario is marked **censored** and the recovery time is reported as `>499 rounds; not recovered within the observation horizon`.

## A10_threshold_hugging

- Seeds analysed: 15
- Seeds censored: 0
- Mean maximum post-window score: 0.2075
- Mean post-window high/critical alert count: 104.0
- Mean recovery time (uncensored seeds): 104.0 rounds

## A11_log_tampering

- Seeds analysed: 15
- Seeds censored: 0
- Mean maximum post-window score: 0.2193
- Mean post-window high/critical alert count: 60.7
- Mean recovery time (uncensored seeds): 60.7 rounds

## A1_delayed_proposal

- Seeds analysed: 15
- Seeds censored: 0
- Mean maximum post-window score: 0.2075
- Mean post-window high/critical alert count: 104.0
- Mean recovery time (uncensored seeds): 104.0 rounds

## A2_selective_propagation

- Seeds analysed: 15
- Seeds censored: 15
- Mean maximum post-window score: 0.5566
- Mean post-window high/critical alert count: 928.7
- All seeds censored; no recovery time reported.

## A3_timeout_triggering

- Seeds analysed: 15
- Seeds censored: 0
- Mean maximum post-window score: 0.2145
- Mean post-window high/critical alert count: 26.1
- Mean recovery time (uncensored seeds): 38.4 rounds

## A4_viewchange_coord

- Seeds analysed: 15
- Seeds censored: 1
- Mean maximum post-window score: 0.2287
- Mean post-window high/critical alert count: 77.7
- Mean recovery time (uncensored seeds): 39.0 rounds

## A5_early_proof

- Seeds analysed: 15
- Seeds censored: 0
- Mean maximum post-window score: 0.2152
- Mean post-window high/critical alert count: 60.8
- Mean recovery time (uncensored seeds): 60.8 rounds

## A6_fork_warning

- Seeds analysed: 15
- Seeds censored: 15
- Mean maximum post-window score: 0.2642
- Mean post-window high/critical alert count: 500.0
- All seeds censored; no recovery time reported.

## A7_leader_starvation

- Seeds analysed: 15
- Seeds censored: 15
- Mean maximum post-window score: 0.5566
- Mean post-window high/critical alert count: 1431.9
- All seeds censored; no recovery time reported.

## A8_mixed

- Seeds analysed: 15
- Seeds censored: 15
- Mean maximum post-window score: 0.5131
- Mean post-window high/critical alert count: 528.3
- All seeds censored; no recovery time reported.

## A9_onoff

- Seeds analysed: 15
- Seeds censored: 0
- Mean maximum post-window score: 0.0604
- Mean post-window high/critical alert count: 0.0
- Mean recovery time (uncensored seeds): 0.0 rounds
