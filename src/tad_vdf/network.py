"""Network delay model.

Supports three profiles per Section 5.4 of the paper:
- lan: low-latency homogeneous (5-20 ms)
- geo_aws: geo-distributed RTTs derived from AWS measurements (reused as
  input only; not the paper's contribution)
- adverse: jitter and packet loss above normal
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from .config import NetworkConfig


# Approximate median RTT (ms) between AWS regions, derived from public
# AWS latency measurements. Round-trip; one-way is half.
AWS_RTT_MS: dict[tuple[str, str], float] = {
    ("us-east-1", "us-east-1"): 2.0,
    ("us-east-1", "eu-west-1"): 76.0,
    ("us-east-1", "ap-northeast-1"): 155.0,
    ("us-east-1", "ap-south-1"): 190.0,
    ("us-east-1", "ap-southeast-2"): 210.0,
    ("eu-west-1", "eu-west-1"): 2.0,
    ("eu-west-1", "ap-northeast-1"): 220.0,
    ("eu-west-1", "ap-south-1"): 130.0,
    ("eu-west-1", "ap-southeast-2"): 265.0,
    ("ap-northeast-1", "ap-northeast-1"): 2.0,
    ("ap-northeast-1", "ap-south-1"): 130.0,
    ("ap-northeast-1", "ap-southeast-2"): 105.0,
    ("ap-south-1", "ap-south-1"): 2.0,
    ("ap-south-1", "ap-southeast-2"): 155.0,
    ("ap-southeast-2", "ap-southeast-2"): 2.0,
}


def _symmetric_lookup(a: str, b: str) -> float | None:
    return AWS_RTT_MS.get((a, b)) or AWS_RTT_MS.get((b, a))


@dataclass
class NetworkMessage:
    src: str
    dst: str
    kind: str
    payload: dict


class Network:
    """Discrete-event network. `send` schedules delivery after a sampled delay."""

    def __init__(self, cfg: NetworkConfig, validators_by_region: dict[str, str],
                 rng: random.Random):
        self.cfg = cfg
        self.regions = validators_by_region  # validator_id -> region
        self.rng = rng
        # Optional network events (e.g., transient partition) can be scheduled
        # by the simulator; see attacks.NetworkPartitionAttack.
        self.temporary_blocks: set[tuple[str, str]] = set()

    def one_way_delay_ms(self, src: str, dst: str) -> float:
        if self.cfg.profile == "lan":
            base = self.rng.uniform(2.0, 8.0)
        elif self.cfg.profile == "adverse":
            base = self.rng.uniform(20.0, 60.0)
        else:  # geo_aws
            r_src = self.regions.get(src, "us-east-1")
            r_dst = self.regions.get(dst, "us-east-1")
            rtt = _symmetric_lookup(r_src, r_dst) or 100.0
            base = rtt / 2.0
        jitter = self.rng.gauss(0.0, self.cfg.jitter_ms)
        return max(0.5, base + jitter)

    def is_dropped(self) -> bool:
        return self.cfg.packet_loss > 0 and self.rng.random() < self.cfg.packet_loss

    def is_blocked(self, src: str, dst: str) -> bool:
        return (src, dst) in self.temporary_blocks or (dst, src) in self.temporary_blocks
