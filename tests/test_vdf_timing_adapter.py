"""Tests for the VDF timing adapter — reads measurement CSVs and rejects
malformed input."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tad_vdf.vdf_timing_adapter import (
    VDFMeasurement, read_measurements, summarise, to_per_validator_baseline,
)


def _write_csv(rows: list[str]) -> Path:
    tmp = Path(tempfile.mkstemp(suffix=".csv")[1])
    tmp.write_text("\n".join(rows) + "\n")
    return tmp


def test_read_valid_measurements():
    csv = _write_csv([
        "trial_id,difficulty,generation_ms,verification_ms,proof_valid,hardware_label",
        "1,100000,50.0,0.5,True,baseline-x86",
        "2,100000,52.0,0.6,True,baseline-x86",
    ])
    try:
        m = read_measurements(csv)
        assert len(m) == 2
        assert m[0].generation_ms == 50.0
    finally:
        csv.unlink()


def test_skips_invalid_rows():
    csv = _write_csv([
        "trial_id,difficulty,generation_ms,verification_ms,proof_valid,hardware_label",
        "1,100000,50.0,0.5,True,baseline",
        "2,100000,-1.0,0.5,True,baseline",     # negative generation
        "3,100000,50.0,0.5,False,baseline",    # invalid proof
        "4,100000,not-a-number,0.5,True,baseline",  # bad number
    ])
    try:
        m = read_measurements(csv)
        assert len(m) == 1
    finally:
        csv.unlink()


def test_missing_columns_raises():
    csv = _write_csv([
        "trial_id,difficulty,generation_ms",
        "1,100000,50.0",
    ])
    try:
        with pytest.raises(ValueError, match="missing columns"):
            read_measurements(csv)
    finally:
        csv.unlink()


def test_summarise_produces_stats():
    ms = [
        VDFMeasurement(1, 1000, 50, 1, True, "cpu"),
        VDFMeasurement(2, 1000, 60, 1, True, "cpu"),
        VDFMeasurement(3, 1000, 55, 1, True, "cpu"),
    ]
    s = summarise(ms)
    assert "cpu_diff1000" in s
    assert s["cpu_diff1000"]["n"] == 3


def test_summarise_empty_returns_empty_dict():
    assert summarise([]) == {}


def test_per_validator_distribution_is_deterministic():
    ms = [
        VDFMeasurement(i, 1000, float(i * 10), 1, True, "cpu")
        for i in range(6)
    ]
    a = to_per_validator_baseline(ms, ["v001", "v002", "v003"])
    b = to_per_validator_baseline(ms, ["v001", "v002", "v003"])
    assert a == b
    # Round-robin: v001 gets indices 0,3; v002 gets 1,4; v003 gets 2,5
    assert a["v001"] == [0.0, 30.0]
    assert a["v002"] == [10.0, 40.0]
    assert a["v003"] == [20.0, 50.0]
