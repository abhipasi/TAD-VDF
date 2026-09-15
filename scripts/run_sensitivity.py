
from __future__ import annotations
 
import argparse
import json
import sys
import time
from dataclasses import replace, asdict
from pathlib import Path
 
import yaml
 
from tad_vdf.calibration import CalibrationBundle
from tad_vdf.config import ExperimentConfig
from tad_vdf.scoring import Weights, Thresholds
from tad_vdf.two_phase_runner import run_test
 
 
SCENARIOS_FOR_VARIANT = {
    "ablate_D":  ["A1_delayed_proposal.yaml"],
    "ablate_V":  ["A4_viewchange_coord.yaml"],
    "ablate_E":  ["A5_early_proof.yaml"],
    "ablate_F":  ["A6_fork_warning.yaml"],
    "ablate_T":  ["A3_timeout_triggering.yaml"],
    "floors":    ["A1_delayed_proposal.yaml", "A9_onoff.yaml"],
    "benign":    ["B1_geo_latency.yaml", "B2_jitter.yaml"],
    "K":         ["A1_delayed_proposal.yaml", "A9_onoff.yaml"],
}
 
 
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config-dir", type=Path, default=Path("configs"))
    p.add_argument("--calibration-bundle", type=Path, required=True,
                   help="Path to a saved calibration bundle. The bundle is "
                        "mutated per variant then restored between variants.")
    p.add_argument("--test-seed-base", type=int, default=5000)
    p.add_argument("--test-seeds", type=int, default=15)
    p.add_argument("--output-dir", type=Path,
                   default=Path("results-sensitivity"))
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--variants", nargs="+", default=None,
                   help="Only run specific variant classes.")
    return p.parse_args()
 
 
def load_yaml_config(yaml_path: Path,
                     output_dir: Path) -> ExperimentConfig:
    from tad_vdf.config import (
        AttackConfig, DetectorConfig, NetworkConfig,
        ProtocolConfig, ValidatorConfig,
    )
    with open(yaml_path) as f:
        raw = yaml.safe_load(f)
    return ExperimentConfig(
        experiment_id=raw["experiment_id"],
        n_rounds=raw["n_rounds"],
        warmup_rounds=raw.get("warmup_rounds", 500),
        seed=raw.get("seed", 42),
        output_dir=str(output_dir),
        network=NetworkConfig(**raw.get("network", {})),
        protocol=ProtocolConfig(**raw.get("protocol", {})),
        validators=ValidatorConfig(**raw.get("validators", {})),
        detector=DetectorConfig(**raw.get("detector", {})),
        attack=AttackConfig(**raw.get("attack", {})),
    )
 
 
def _detector_with_k(det, k: int):
    """DetectorConfig with persistence_k overridden. The calibration
    bundle is unaffected: K is applied at alert time, not during
    baseline fitting."""
    return replace(det, persistence_k=k)

def _weights_with_feature_removed(w: Weights, feature: str) -> Weights:
    d = w.as_dict()
    if feature not in d:
        return w
    d[feature] = 0.0
    orig_total = sum(w.as_dict().values())
    remaining_total = sum(d.values())
    if remaining_total > 0 and orig_total > 0:
        scale = orig_total / remaining_total
        d = {k: v * scale for k, v in d.items()}
    return Weights(**d)
 
 
def _thresholds_with_floor_factor(t: Thresholds, factor: float,
                                  base_floors=(0.10, 0.20, 0.35)) -> Thresholds:
    """Apply a scaled floor via max(). Stricter floors (factor > 1.0) lift
    thresholds; looser floors (factor < 1.0) leave thresholds unchanged if
    they are already above the reduced floor. This matches the semantic of
    calibrate_thresholds's floor argument."""
    return Thresholds(
        suspicious=max(t.suspicious, base_floors[0] * factor),
        high=max(t.high, base_floors[1] * factor),
        critical=max(t.critical, base_floors[2] * factor),
    )
 
 
def build_variant_configs() -> list[dict]:
    variants = []
    for _k in (1, 3, 5):
        variants.append({
            "class": "K", "label": f"K={_k}",
            "scenarios": SCENARIOS_FOR_VARIANT["K"],
            "patch_weights": None, "patch_thresholds": None,
            "patch_detector": (lambda d, k=_k: _detector_with_k(d, k)),
        })
 
    for feat in ["D", "V", "E", "F", "T"]:
        variants.append({
            "class": f"ablate_{feat}",
            "label": f"remove {feat}",
            "patch_weights": lambda w, f=feat: _weights_with_feature_removed(w, f),
            "patch_thresholds": None,
            "scenarios": SCENARIOS_FOR_VARIANT[f"ablate_{feat}"],
        })
 
    for factor, name in [(0.8, "-20%"), (1.0, "default"), (1.2, "+20%")]:
        variants.append({
            "class": "floors",
            "label": f"floors {name}",
            "patch_weights": None,
            "patch_thresholds": lambda t, f=factor:
                _thresholds_with_floor_factor(t, f),
            "scenarios": SCENARIOS_FOR_VARIANT["floors"],
        })
 
    variants.append({
        "class": "benign",
        "label": "default",
        "patch_weights": None,
        "patch_thresholds": None,
        "scenarios": SCENARIOS_FOR_VARIANT["benign"],
    })
 
    return variants
 
 
def main() -> int:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
 
    if args.smoke:
        args.test_seeds = 1
        print("SMOKE MODE: 1 test seed per variant.")
 
    if not args.calibration_bundle.exists():
        print(f"ERROR: bundle not found at {args.calibration_bundle}")
        return 1
 
    print(f"Loading calibration bundle from {args.calibration_bundle}")
    base_bundle = CalibrationBundle.load(args.calibration_bundle)
 
    orig_weights = replace(base_bundle.tad_vdf_weights)
    orig_thresholds = replace(base_bundle.tad_vdf_thresholds)
 
    print(f"Bundle defaults: weights={orig_weights.as_dict()}, "
          f"thresholds={asdict(orig_thresholds)}")
 
    variants = build_variant_configs()
    if args.variants:
        variants = [v for v in variants if v["class"] in args.variants]
 
    all_rows = []
    test_seeds = list(range(args.test_seed_base,
                             args.test_seed_base + args.test_seeds))
 
    for variant in variants:
        base_bundle.tad_vdf_weights = replace(orig_weights)
        base_bundle.tad_vdf_thresholds = replace(orig_thresholds)
 
        if variant["patch_weights"]:
            base_bundle.tad_vdf_weights = variant["patch_weights"](
                base_bundle.tad_vdf_weights
            )
        if variant["patch_thresholds"]:
            base_bundle.tad_vdf_thresholds = variant["patch_thresholds"](
                base_bundle.tad_vdf_thresholds
            )
 
        print(f"\n  variant {variant['class']} {variant['label']}")
        print(f"    weights: {base_bundle.tad_vdf_weights.as_dict()}")
        print(f"    thresholds: {asdict(base_bundle.tad_vdf_thresholds)}")
 
        for scen_name in variant["scenarios"]:
            scen_path = args.config_dir / scen_name
            if not scen_path.exists():
                print(f"    skip missing scenario {scen_name}")
                continue
 
            base_cfg = load_yaml_config(scen_path, args.output_dir)
            var_id = f"{base_cfg.experiment_id}__{variant['class']}__" \
                     f"{variant['label']}".replace(" ", "_")
            var_cfg = replace(base_cfg, experiment_id=var_id)
            if variant.get("patch_detector"):
                var_cfg = replace(var_cfg,
                    detector=variant["patch_detector"](var_cfg.detector))
 
            print(f"    × {base_cfg.experiment_id}")
            t0 = time.perf_counter()
            try:
                results = run_test(
                    var_cfg, test_seeds=test_seeds,
                    bundle=base_bundle, write_results=True
                )
            except Exception as e:
                print(f"      FAILED: {e}")
                continue
            elapsed = time.perf_counter() - t0
            print(f"      done in {elapsed:.1f}s")
 
            for r in results:
                m = r.tad_vdf_metrics
                all_rows.append({
                    "variant_class": variant["class"],
                    "variant_label": variant["label"],
                    "scenario": base_cfg.experiment_id,
                    "seed": r.seed,
                    "f1": m.f1,
                    "precision": m.precision,
                    "recall": m.recall,
                    "pr_auc": m.pr_auc,
                    "far_alert": m.far_alert,
                    "detection_delay_rounds": m.detection_delay_rounds,
                    "top1_attribution": m.top1_attribution,
                    "top3_attribution": m.top3_attribution,
                    "wallclock_s": r.wallclock_s,
                })
 
    base_bundle.tad_vdf_weights = orig_weights
    base_bundle.tad_vdf_thresholds = orig_thresholds
 
    if all_rows:
        import pandas as pd
        df = pd.DataFrame(all_rows)
        out_csv = args.output_dir / "sensitivity_results.csv"
        df.to_csv(out_csv, index=False)
        print(f"\nwrote {out_csv}")
 
    deferred_note = args.output_dir / "DEFERRED_VARIANTS.md"
    deferred_note.write_text(
        "# Deferred sensitivity variants\n\n"
        "The following parameter classes are not exercised by this run "
        "because they change calibration statistics (feature windows or "
        "persistence semantics) and require rebuilding the calibration "
        "bundle per variant:\n\n"
        "- Short window Ws in {25, 50, 100}: changes feature statistics; "
        "invalidates the frozen baseline profile.\n"
        "- Long window Wl in {250, 500, 1000}: same reason as Ws.\n"
        "- Persistence-K in {1, 3, 5}: applied at test time and could in "
        "principle be a post-load patch, but the DetectorConfig's K is used "
        "when the TADVDFDetector is constructed inside run_test rather than "
        "read from the bundle, so a robust patch would need a bundle-vs-cfg "
        "reconciliation layer. Deferred pending that refactor.\n\n"
        "Enabling any of these requires per-variant recalibration (each "
        "rebuild is a 10-seed calibration, roughly 30 minutes on this "
        "hardware).\n"
    )
    print(f"wrote {deferred_note}")
 
    print(f"Sensitivity run complete.")
    return 0
 
 
if __name__ == "__main__":
    sys.exit(main())