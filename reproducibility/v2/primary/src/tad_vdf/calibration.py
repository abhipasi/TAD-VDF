"""CalibrationBundle: frozen detector state produced by calibration
seeds and consumed read-only by test seeds.

This enforces the review's Gate 3 (experimental validity): thresholds,
weights, normalisation statistics, and ML hyperparameters are frozen
before any test-run information is evaluated.

Serialisation uses pickle for fitted sklearn models and JSON for the
rest. The bundle knows how to write itself to disk and reload.
"""
from __future__ import annotations

import json
import pickle
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .baselines import BASELINE_REGISTRY, BaseDetector
from .baseline_profiler import BaselineProfile
from .scoring import Thresholds, Weights


@dataclass
class CalibrationBundle:
    """Frozen calibration artefacts.

    Once written, this should be treated as read-only. `run_test` must
    never mutate any field.
    """
    experiment_id: str
    calibration_seeds: list[int]
    tad_vdf_thresholds: Thresholds
    tad_vdf_weights: Weights
    tad_vdf_baseline_profile: BaselineProfile
    fitted_baseline_models: dict[str, Any] = field(default_factory=dict)
    # Provenance metadata
    n_calib_rounds_total: int = 0
    n_calib_events_total: int = 0

    def save(self, path: Path) -> None:
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        meta = {
            "experiment_id": self.experiment_id,
            "calibration_seeds": self.calibration_seeds,
            "n_calib_rounds_total": self.n_calib_rounds_total,
            "n_calib_events_total": self.n_calib_events_total,
            "tad_vdf_thresholds": asdict(self.tad_vdf_thresholds),
            "tad_vdf_weights": asdict(self.tad_vdf_weights),
        }
        (path / "meta.json").write_text(json.dumps(meta, indent=2))
        with open(path / "baseline_profile.pkl", "wb") as f:
            pickle.dump(self.tad_vdf_baseline_profile, f)
        with open(path / "fitted_baseline_models.pkl", "wb") as f:
            pickle.dump(self.fitted_baseline_models, f)

    @classmethod
    def load(cls, path: Path) -> "CalibrationBundle":
        path = Path(path)
        meta = json.loads((path / "meta.json").read_text())
        with open(path / "baseline_profile.pkl", "rb") as f:
            profile = pickle.load(f)
        with open(path / "fitted_baseline_models.pkl", "rb") as f:
            models = pickle.load(f)
        return cls(
            experiment_id=meta["experiment_id"],
            calibration_seeds=meta["calibration_seeds"],
            tad_vdf_thresholds=Thresholds(**meta["tad_vdf_thresholds"]),
            tad_vdf_weights=Weights(**meta["tad_vdf_weights"]),
            tad_vdf_baseline_profile=profile,
            fitted_baseline_models=models,
            n_calib_rounds_total=meta.get("n_calib_rounds_total", 0),
            n_calib_events_total=meta.get("n_calib_events_total", 0),
        )
