"""Tests for the common-B0 cross-calibration runner.

Verifies invariants of the SHA-256 bundle hash and scenario enumeration
that do NOT require running the simulator. Tests that exercise the
simulator itself belong in the repository's integration suite and are
not duplicated here (they are prohibitively slow for unit tests).
"""
from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

# The runner script imports from tad_vdf.*; skip cleanly if the package
# is not on the import path (e.g. when running tests from the delivery
# pack before dropping the scripts into the repo).
try:
    from run_cross_calibration import (
        sha256_of_dir, EXCLUDED_CONFIGS, CALIBRATION_BUNDLE_NAME
    )
except ImportError as e:
    pytest.skip(
        f"tad_vdf package not importable ({e}); "
        "run these tests inside the tad-vdf repo",
        allow_module_level=True,
    )


def test_a12_is_in_excluded_configs():
    """A12 must never enter the reported analysis."""
    assert "A12_partition_confound.yaml" in EXCLUDED_CONFIGS


def test_calibration_bundle_name_starts_with_underscore():
    """Underscore prefix ensures the bundle directory is filtered out
    when enumerating scenario configs."""
    assert CALIBRATION_BUNDLE_NAME.startswith("_")


def test_sha256_of_dir_is_deterministic():
    """The same content in two directories must produce the same hash."""
    tmp = Path(tempfile.mkdtemp())
    try:
        d1 = tmp / "a"
        d2 = tmp / "b"
        d1.mkdir()
        d2.mkdir()
        (d1 / "meta.json").write_text('{"seeds": [1000]}')
        (d1 / "baseline_profile.pkl").write_bytes(b"pickle_bytes_A")
        (d1 / "fitted_baseline_models.pkl").write_bytes(b"pickle_bytes_B")
        (d2 / "meta.json").write_text('{"seeds": [1000]}')
        (d2 / "baseline_profile.pkl").write_bytes(b"pickle_bytes_A")
        (d2 / "fitted_baseline_models.pkl").write_bytes(b"pickle_bytes_B")
        assert sha256_of_dir(d1) == sha256_of_dir(d2)
    finally:
        shutil.rmtree(tmp)


def test_sha256_of_dir_changes_when_content_changes():
    tmp = Path(tempfile.mkdtemp())
    try:
        d = tmp / "a"
        d.mkdir()
        (d / "meta.json").write_text('{"seeds": [1000]}')
        (d / "baseline_profile.pkl").write_bytes(b"content_v1")
        (d / "fitted_baseline_models.pkl").write_bytes(b"models_v1")
        h1 = sha256_of_dir(d)

        # Change the profile
        (d / "baseline_profile.pkl").write_bytes(b"content_v2")
        h2 = sha256_of_dir(d)
        assert h1 != h2
    finally:
        shutil.rmtree(tmp)


def test_sha256_of_dir_missing_files_still_produces_hash():
    """If a bundle is partial (e.g. mid-write), hash still computes
    (but the caller should treat this as an incomplete bundle)."""
    tmp = Path(tempfile.mkdtemp())
    try:
        d = tmp / "a"
        d.mkdir()
        (d / "meta.json").write_text('{}')
        # Deliberately omit the pickle files
        h = sha256_of_dir(d)
        # Should be a 64-char hex string
        assert len(h) == 64
        assert all(c in "0123456789abcdef" for c in h)
    finally:
        shutil.rmtree(tmp)
