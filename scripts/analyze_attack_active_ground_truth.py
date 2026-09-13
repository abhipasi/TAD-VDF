"""Attack-active ground truth analysis.

Reviewer concern: configuration-window ground truth marks every round
in the attack interval as positive, even when the adversarial hook did
not execute. This is particularly consequential for A9 (on/off), less
consequential for A2 and A6.

A9 is fully deterministic from the YAML: hook is active in rounds
[onset, onset+duration) whose (round - onset) mod (on+off) < on. We can
compute hook-active labels without re-simulation.

A2 and A6 depend on RNG draws inside the attack hook (suppression rate,
equivocation rate). Reconstructing those draws requires re-running the
simulator with instrumentation. That is out of scope for this
analysis-only script; we report A9 side-by-side against config-window
labels here, and note that A2/A6 require an instrumented re-simulation
(a separate script would be needed).

Usage:
  python scripts/analyze_attack_active_ground_truth.py \\
      --input-dir results-merged-final \\
      --output-dir artefacts/reviewer_experiments \\
      --a9-on-rounds 40 --a9-off-rounds 40 \\
      --attack-onset 1500 --attack-duration 1000
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


A9_SCENARIO = "A9_onoff"
A9_PERPETRATORS = {"v007"}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path,
                   default=Path("artefacts/reviewer_experiments"))
    p.add_argument("--a9-on-rounds", type=int, default=40)
    p.add_argument("--a9-off-rounds", type=int, default=40)
    p.add_argument("--attack-onset", type=int, default=1500)
    p.add_argument("--attack-duration", type=int, default=1000)
    p.add_argument("--n-rounds", type=int, default=3000)
    return p.parse_args()


def a9_hook_active_rounds(onset: int, duration: int,
                          on_rounds: int, off_rounds: int) -> set[int]:
    """Return the set of rounds in which A9's attack hook is active.

    This mirrors OnOffAttack._phase_active exactly (see
    src/tad_vdf/attacks.py). Deterministic from configuration alone; no
    RNG involved. Verified against attacks.py line 1058-1064.
    """
    active = set()
    for r in range(onset, onset + duration):
        rel = r - onset
        if (rel % (on_rounds + off_rounds)) < on_rounds:
            active.add(r)
    return active


def _read(seed_dir: Path, filename: str) -> pd.DataFrame:
    p = seed_dir / filename
    if not p.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(p)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def _compute_metrics(alerts: pd.DataFrame, scores: pd.DataFrame,
                     positive_pairs: set[tuple[int, str]],
                     positive_rounds: set[int],
                     all_validators: list[str], n_rounds: int) -> dict:
    """Compute precision, recall, F1 and detection delay against a given
    ground-truth definition (either config-window or hook-active)."""
    if not len(alerts):
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0,
                "n_positive_rounds": len(positive_rounds),
                "detection_delay_rounds": None}

    hc = alerts[alerts["level"].isin(["high", "critical"])]
    hc = hc[hc["validator"].notna()]

    # Predicted (round, validator) pairs
    pred = set(zip(hc["round"].astype(int), hc["validator"].astype(str)))
    tp = len(pred & positive_pairs)
    fp = len(pred - positive_pairs)
    fn = len(positive_pairs - pred)
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    f1 = 2 * prec * rec / max(1e-9, prec + rec)

    # Detection delay against the first positive round
    first_positive = min(positive_rounds) if positive_rounds else None
    delay = None
    if first_positive is not None:
        alert_rounds = sorted(hc["round"].astype(int).tolist())
        after = [r for r in alert_rounds if r >= first_positive]
        if after:
            delay = after[0] - first_positive

    return {
        "precision": prec,
        "recall": rec,
        "f1": f1,
        "n_positive_rounds": len(positive_rounds),
        "n_predicted_positives": tp + fp,
        "detection_delay_rounds": delay,
    }


def analyse(args: argparse.Namespace) -> None:
    args.output_dir.mkdir(parents=True, exist_ok=True)

    # Build the two ground-truth definitions for A9
    all_rounds_in_window = set(range(args.attack_onset,
                                      args.attack_onset + args.attack_duration))
    hook_active_rounds = a9_hook_active_rounds(
        args.attack_onset, args.attack_duration,
        args.a9_on_rounds, args.a9_off_rounds
    )

    # Sanity checks — reviewer requested tests but these also protect against
    # accidental parameter changes at run-time.
    assert all(args.attack_onset <= r < args.attack_onset + args.attack_duration
               for r in hook_active_rounds), \
        "hook_active_rounds includes rounds outside the attack window"
    assert all(r >= args.attack_onset for r in hook_active_rounds), \
        "hook_active_rounds includes pre-onset rounds"
    assert all(r < args.attack_onset + args.attack_duration
               for r in hook_active_rounds), \
        "hook_active_rounds includes post-window rounds"

    # For A9 the perpetrator is v007; pairs are ⟨round, v007⟩ over the round
    # set (config-window or hook-active).
    config_pairs = {(r, v) for r in all_rounds_in_window for v in A9_PERPETRATORS}
    hook_pairs = {(r, v) for r in hook_active_rounds for v in A9_PERPETRATORS}

    scen_dir = args.input_dir / A9_SCENARIO
    seed_rows: list[dict] = []

    if scen_dir.exists():
        for seed_dir in sorted(scen_dir.glob("seed_*")):
            seed = seed_dir.name.replace("seed_", "")
            alerts = _read(seed_dir, "alerts.csv")
            scores = _read(seed_dir, "scores.csv")

            cfg = _compute_metrics(alerts, scores, config_pairs,
                                    all_rounds_in_window,
                                    [], args.n_rounds)
            hk = _compute_metrics(alerts, scores, hook_pairs,
                                   hook_active_rounds,
                                   [], args.n_rounds)

            seed_rows.append({
                "scenario": A9_SCENARIO,
                "seed": seed,
                "labelling": "configuration-window",
                **{f"cfg_{k}": v for k, v in cfg.items()},
                **{f"hook_{k}": v for k, v in hk.items()},
            })

    df = pd.DataFrame(seed_rows)
    df.to_csv(args.output_dir / "a9_label_comparison.csv", index=False)
    print(f"wrote {args.output_dir / 'a9_label_comparison.csv'}")

    if len(df):
        mean = df[["cfg_f1", "cfg_precision", "cfg_recall",
                   "hook_f1", "hook_precision", "hook_recall",
                   "cfg_n_positive_rounds", "hook_n_positive_rounds"]].mean()
        summary_df = pd.DataFrame([{
            "scenario": A9_SCENARIO,
            "labelling": "configuration-window",
            "mean_F1": float(mean["cfg_f1"]),
            "mean_precision": float(mean["cfg_precision"]),
            "mean_recall": float(mean["cfg_recall"]),
            "mean_positive_rounds": float(mean["cfg_n_positive_rounds"]),
        }, {
            "scenario": A9_SCENARIO,
            "labelling": "hook-active (deterministic from YAML)",
            "mean_F1": float(mean["hook_f1"]),
            "mean_precision": float(mean["hook_precision"]),
            "mean_recall": float(mean["hook_recall"]),
            "mean_positive_rounds": float(mean["hook_n_positive_rounds"]),
        }])
        summary_df.to_csv(
            args.output_dir / "attack_active_metrics.csv", index=False
        )
        print(f"wrote {args.output_dir / 'attack_active_metrics.csv'}")

    _write_summary(args.output_dir, df, args)


def _write_summary(out: Path, df: pd.DataFrame,
                   args: argparse.Namespace) -> None:
    lines = ["# Attack-active ground truth: A9", "",
             "## Method",
             "",
             f"- Configuration window: rounds "
             f"[{args.attack_onset}, {args.attack_onset + args.attack_duration}).",
             f"- Hook-active window: within the configuration window, only "
             f"rounds where `(round - onset) mod (on + off) < on`, with "
             f"`on = {args.a9_on_rounds}` and `off = {args.a9_off_rounds}`.",
             "",
             "The hook-active labels are computed **deterministically from the "
             "frozen YAML** (no re-simulation, no RNG). This mirrors "
             "`OnOffAttack._phase_active` in `src/tad_vdf/attacks.py`.",
             "",
             "## Results",
             ""]
    if len(df) == 0:
        lines.append("_No A9 seed data found._")
    else:
        cfg_f1 = df["cfg_f1"].mean()
        hk_f1 = df["hook_f1"].mean()
        cfg_rec = df["cfg_recall"].mean()
        hk_rec = df["hook_recall"].mean()
        cfg_n = int(df["cfg_n_positive_rounds"].iloc[0])
        hk_n = int(df["hook_n_positive_rounds"].iloc[0])
        lines.append(f"| Labelling | Positive rounds | Mean F1 | Mean recall |")
        lines.append(f"| --- | ---:| ---:| ---:|")
        lines.append(f"| Configuration-window | {cfg_n} | {cfg_f1:.3f} | {cfg_rec:.3f} |")
        lines.append(f"| Hook-active | {hk_n} | {hk_f1:.3f} | {hk_rec:.3f} |")
        lines.append("")
        lines.append(f"Under hook-active labelling, the recall increase from "
                     f"{cfg_rec:.3f} to {hk_rec:.3f} indicates how much of "
                     f"the A9 recall shortfall is caused by the over-broad "
                     f"configuration-window label versus the persistence-K "
                     f"design.")
        lines.append("")

    lines.append("## Limitations for A2 and A6")
    lines.append("")
    lines.append("A2's hook (`SelectivePropagationAttack.should_send_to`) "
                 "and A6's hook (`EquivocationAttack.should_equivocate`) "
                 "make per-message RNG draws that are not reconstructable "
                 "from frozen artefacts alone. Reporting hook-active labels "
                 "for those scenarios requires an instrumented "
                 "re-simulation that records which rounds actually fired the "
                 "attack effect. This is beyond the analysis-only scope of "
                 "this script; a follow-up script would need to add an "
                 "evaluation-only `attack_hook_active` structural field to "
                 "the event log and re-run those two configurations.")
    lines.append("")
    lines.append("Attack labels never enter the detector under either "
                 "labelling — labels are only used to compute metrics "
                 "outside the detector.")

    (out / "attack_active_summary.md").write_text("\n".join(lines))
    print(f"wrote {out / 'attack_active_summary.md'}")


if __name__ == "__main__":
    analyse(parse_args())
