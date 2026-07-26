"""Verify A12 window gating end-to-end.

Runs a compressed A12 scenario (n_rounds=300, window=150..249) through the
Simulator and Detector using the same event-streaming pattern as
two_phase_runner.py, then reports alert counts split by pre/during/post
interval.

Compressed so the sandbox can complete a run in < 60 s. The full sweep
(3000 rounds, window 1500..2499) uses identical mechanics.
"""
from __future__ import annotations

import sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from tad_vdf.config import (
    ExperimentConfig, AttackConfig, DetectorConfig,
    NetworkConfig, ProtocolConfig, ValidatorConfig,
)
from tad_vdf.simulator import Simulator
from tad_vdf.detector import TADVDFDetector


def build_cfg(attack_id: str, seed: int) -> ExperimentConfig:
    """Compressed config that preserves the pre/during/post structure."""
    return ExperimentConfig(
        experiment_id=f"{attack_id}_verify",
        n_rounds=300,
        warmup_rounds=50,
        seed=seed,
        output_dir="/tmp/a12_verify",
        network=NetworkConfig(profile="geo_aws", jitter_ms=5.0, packet_loss=0.0),
        protocol=ProtocolConfig(clock_skew_ms=5.0,
                                 round_timeout_ms=3000.0,
                                 vdf_target_ms=1000.0),
        validators=ValidatorConfig(
            n_validators=20, stake_distribution="uniform",
            hw_speed_mean=1.0, hw_speed_std=0.05,
        ),
        attack=AttackConfig(
            attack_id=attack_id,
            onset_round=150,
            duration_rounds=100,
            params={"partition_region": "ap-south-1"} if attack_id == "A12" else {},
            target_validators=[],
        ),
        detector=DetectorConfig(
            weights={"D": 0.22, "V": 0.15, "E": 0.22,
                     "F": 0.25, "T": 0.22, "L": 0.0},
            threshold_quantiles={"suspicious": 0.95, "high": 0.99, "critical": 0.999},
            persistence_k=3,
            window_short=50,
            window_long=500,
            lambda_round=0.5,
            baseline_update_hysteresis=100,
        ),
    )


def run_one(attack_id: str, seed: int, topology_snapshot_rounds=None):
    cfg = build_cfg(attack_id, seed)
    onset, end = cfg.attack.onset_round, \
        cfg.attack.onset_round + cfg.attack.duration_rounds

    t0 = time.perf_counter()
    sim = Simulator(cfg)

    # Instrument: capture partition-block count at specific rounds.
    topology_at_round: dict[int, int] = {}
    if topology_snapshot_rounds is not None:
        _orig_start = sim._start_round
        def _instrumented_start_round():
            _orig_start()
            r = sim._current_round
            if r in topology_snapshot_rounds:
                topology_at_round[r] = len(sim.network.temporary_blocks)
        sim._start_round = _instrumented_start_round  # type: ignore[method-assign]

    events = sim.run()
    t_sim = time.perf_counter() - t0

    validators = list(sim.validators.keys())
    regions = {v.id: v.region for v in sim.validators.values()}
    stakes = {v.id: v.stake for v in sim.validators.values()}

    detector = TADVDFDetector(cfg.detector, validators,
                                regions=regions, stakes=stakes)

    all_alerts = []
    max_score_per_interval = {"pre": 0.0, "during": 0.0, "post": 0.0}
    current_round = -1
    for e in events:
        if e.round != current_round:
            while current_round < e.round:
                if current_round >= 0:
                    _, res, alerts = detector.close_round(current_round)
                    all_alerts.extend(alerts)
                    # Track max score per interval
                    if res.per_validator:
                        max_here = max(res.per_validator.values())
                        if current_round < onset:
                            bucket = "pre"
                        elif current_round < end:
                            bucket = "during"
                        else:
                            bucket = "post"
                        if max_here > max_score_per_interval[bucket]:
                            max_score_per_interval[bucket] = max_here
                current_round += 1
        detector.ingest(e.strip_label())
    if current_round >= 0:
        _, res, alerts = detector.close_round(current_round)
        all_alerts.extend(alerts)

    print(f"{attack_id} seed={seed}: {len(events):,} events in {t_sim:.1f}s, "
          f"{len(all_alerts)} raw alerts")
    return cfg, all_alerts, max_score_per_interval, topology_at_round


def report(attack_id: str, cfg, alerts):
    onset = cfg.attack.onset_round
    end = onset + cfg.attack.duration_rounds

    def bucket(a):
        r = a.round
        return "pre" if r < onset else ("during" if r < end else "post")

    interval_map = {"pre": [], "during": [], "post": []}
    for a in alerts:
        interval_map[bucket(a)].append(a)

    print()
    print(f"=== {attack_id}  window=[{onset}, {end})  n_rounds={cfg.n_rounds} ===")
    print(f"{'interval':<10} {'level':<10} {'alerts':>8} {'uniq_v':>8} "
          f"{'uniq_r':>8} {'first_r':>8} {'last_r':>8}")
    print("-" * 62)
    for name in ("pre", "during", "post"):
        for level in ("high", "critical"):
            xs = [a for a in interval_map[name] if a.level == level]
            if not xs:
                print(f"{name:<10} {level:<10} {'0':>8} {'-':>8} {'-':>8} "
                      f"{'-':>8} {'-':>8}")
                continue
            uv = len({a.validator for a in xs if a.validator is not None})
            ur = len({a.round for a in xs})
            fr = min(a.round for a in xs)
            lr = max(a.round for a in xs)
            print(f"{name:<10} {level:<10} {len(xs):>8} {uv:>8} {ur:>8} "
                  f"{fr:>8} {lr:>8}")

    pre_hc = [a for a in interval_map["pre"] if a.level in ("high", "critical")]
    during_hc = [a for a in interval_map["during"] if a.level in ("high", "critical")]
    post_hc = [a for a in interval_map["post"] if a.level in ("high", "critical")]

    print()
    print(f"summary  pre={len(pre_hc)}  during={len(during_hc)}  post={len(post_hc)}")
    if post_hc:
        n_short = sum(1 for a in post_hc if a.round < end + 50)
        print(f"post-window alerts within 50 rounds of window end: "
              f"{n_short}/{len(post_hc)}")
    return len(pre_hc), len(during_hc), len(post_hc)


if __name__ == "__main__":
    print("=" * 70)
    snapshot_rounds = {0, 50, 100, 149, 150, 151, 200, 249, 250, 251, 299}
    cfg, alerts, max_scores, topology = run_one(
        "A12", seed=5000, topology_snapshot_rounds=snapshot_rounds
    )

    print()
    print("Topology snapshot: partition blocks in Network.temporary_blocks")
    print(f"{'round':<8} {'partition blocks':>20}")
    print("-" * 30)
    for r in sorted(topology.keys()):
        print(f"{r:<8} {topology[r]:>20}")

    print()
    print(f"Max composite score by interval:")
    print(f"  pre    ({cfg.attack.onset_round}-  ): {max_scores['pre']:.4f}")
    print(f"  during ({cfg.attack.onset_round}\u2013"
          f"{cfg.attack.onset_round + cfg.attack.duration_rounds - 1}): "
          f"{max_scores['during']:.4f}")
    print(f"  post   ({cfg.attack.onset_round + cfg.attack.duration_rounds}\u2013"
          f"{cfg.n_rounds - 1}): {max_scores['post']:.4f}")

    a12_pre, a12_during, a12_post = report("A12", cfg, alerts)

    print()
    print("=" * 70)
    cfg_b, alerts_b, max_scores_b, _ = run_one("none", seed=5000)
    b0_pre, b0_during, b0_post = report("B0 (attack_id=none)", cfg_b, alerts_b)

    print()
    print("=" * 70)
    print("ACCEPTANCE CHECKS:")
    # 1. Topology: no blocks before window
    topo_pre_ok = all(topology.get(r, 0) == 0 for r in (0, 50, 100, 149))
    print(f"  1. Topology: 0 partition blocks at rounds 0/50/100/149: "
          f"{'PASS' if topo_pre_ok else 'FAIL'}")
    # 2. Topology: blocks present during window
    topo_during_ok = all(topology.get(r, 0) > 0 for r in (150, 151, 200, 249))
    print(f"  2. Topology: >0 partition blocks at rounds 150/151/200/249: "
          f"{'PASS' if topo_during_ok else 'FAIL'}")
    # 3. Topology: no blocks after window
    topo_post_ok = all(topology.get(r, 0) == 0 for r in (250, 251, 299))
    print(f"  3. Topology: 0 partition blocks at rounds 250/251/299: "
          f"{'PASS' if topo_post_ok else 'FAIL'}")
    # 4. Idempotent within window: block count doesn't grow at rounds 151, 200, 249
    counts_in_window = [topology.get(r, 0) for r in (150, 151, 200, 249)]
    topo_stable_ok = len(set(counts_in_window)) == 1
    print(f"  4. Topology: block count stable within window "
          f"(no accumulation): {'PASS' if topo_stable_ok else 'FAIL'}")
    # 5. Score elevation: max score during window > max score pre-window
    score_ok = max_scores["during"] > max_scores["pre"]
    print(f"  5. Composite score elevated during window "
          f"(during {max_scores['during']:.4f} > pre {max_scores['pre']:.4f}): "
          f"{'PASS' if score_ok else 'FAIL'}")
    # 6. No pre-window alerts (uncalibrated; test alerts=0 pre and post)
    print(f"  6. Zero high/critical alerts pre-window: "
          f"{'PASS' if a12_pre == 0 else f'FAIL ({a12_pre})'}")
    # 7. B0 baseline unchanged (attack_id=none produces no alerts)
    print(f"  7. B0 alert-free: "
          f"{'PASS' if b0_pre + b0_during + b0_post == 0 else 'FAIL'}")
