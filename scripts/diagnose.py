"""Diagnostic: run A1 experiment and dump per-round v003 feature values."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import numpy as np

from tad_vdf.config import (
    AttackConfig, DetectorConfig, ExperimentConfig,
    NetworkConfig, ProtocolConfig, ValidatorConfig,
)
from tad_vdf.detector import TADVDFDetector
from tad_vdf.simulator import Simulator


def main():
    cfg = ExperimentConfig(
        experiment_id="diag",
        n_rounds=800, warmup_rounds=200, seed=42,
        network=NetworkConfig(profile="geo_aws", jitter_ms=3.0),
        protocol=ProtocolConfig(vdf_target_ms=200.0, round_timeout_ms=1500.0),
        validators=ValidatorConfig(n_validators=10),
        attack=AttackConfig(attack_id="A1", target_validators=["v003"],
                            onset_round=400, duration_rounds=300,
                            params={"slack_fraction": 0.7}),
        detector=DetectorConfig(window_short=25, persistence_k=2),
    )
    sim = Simulator(cfg)
    events = sim.run()

    # Count leader-elections per validator during attack window
    leader_counts = {v.id: 0 for v in sim.validators.values()}
    attacker_delays = []
    normal_delays = []

    proposal_created = {}
    for e in events:
        if e.event_type.value == "PROPOSAL_CREATED":
            leader = e.payload.get("leader")
            if 400 <= e.round < 700:
                leader_counts[leader] = leader_counts.get(leader, 0) + 1
            proposal_created[(e.round, leader)] = e.timestamp_mono_ms
        elif e.event_type.value == "PROPOSAL_RECEIVED":
            leader = e.payload.get("leader")
            key = (e.round, leader)
            if key in proposal_created:
                delay = e.timestamp_mono_ms - proposal_created[key]
                if 400 <= e.round < 700 and leader == "v003":
                    attacker_delays.append(delay)
                elif 100 <= e.round < 400:
                    normal_delays.append(delay)

    print(f"Total events: {len(events)}")
    print(f"Leader wins during attack window (rounds 400-700):")
    for vid, c in sorted(leader_counts.items()):
        print(f"  {vid}: {c}")
    print()
    print(f"Normal-window proposal-delivery delays (n={len(normal_delays)})")
    if normal_delays:
        arr = np.array(normal_delays)
        print(f"  min={arr.min():.1f} median={np.median(arr):.1f} max={arr.max():.1f} mean={arr.mean():.1f}")
    print(f"Attacker-led proposal-delivery delays (n={len(attacker_delays)})")
    if attacker_delays:
        arr = np.array(attacker_delays)
        print(f"  min={arr.min():.1f} median={np.median(arr):.1f} max={arr.max():.1f} mean={arr.mean():.1f}")

    # Now run detector and dump scores for v003 in a few key rounds
    stakes = {v.id: v.stake for v in sim.validators.values()}
    regions = {v.id: v.region for v in sim.validators.values()}
    det = TADVDFDetector(cfg.detector, list(sim.validators.keys()),
                         regions=regions, stakes=stakes)

    events_by_round = {}
    for e in events:
        events_by_round.setdefault(e.round, []).append(e)

    det.enter_calibration()
    print()
    print(f"{'round':>6} {'D':>6} {'V':>6} {'E':>6} {'F':>6} {'T':>6} {'L':>6} {'score':>6} {'calib':>6}")
    calib_scores_v003 = []
    for r in range(cfg.n_rounds):
        for e in events_by_round.get(r, []):
            det.ingest(e.strip_label())
        if r == 300:
            det.finish_calibration()
            print(f"  -> thresholds after calibration: susp={det.state.thresholds.suspicious:.3f}, "
                  f"high={det.state.thresholds.high:.3f}, crit={det.state.thresholds.critical:.3f}")
        fv, res, alerts = det.close_round(r)
        f = fv.per_validator.get("v003", {})
        s = res.per_validator.get("v003", 0.0)
        if r < 300:
            calib_scores_v003.append(s)
        if r in (100, 200, 300, 350, 400, 401, 410, 425, 450, 500, 600, 700, 750):
            print(f"{r:>6d} {f.get('D',0):>6.3f} {f.get('V',0):>6.3f} {f.get('E',0):>6.3f} "
                  f"{f.get('F',0):>6.3f} {f.get('T',0):>6.3f} {f.get('L',0):>6.3f} {s:>6.3f} "
                  f"{'calib' if r<300 else 'test':>6}")


if __name__ == "__main__":
    main()
