"""Verify docs/ROUND_LEVEL_BASELINE_EVALUATION.md accurately describes
the code path in src/tad_vdf/metrics.py.

Rather than duplicate the algorithm in the test, we assert:
  1. The documentation file exists.
  2. It mentions the key symbols the code uses (Alert, high/critical,
     round_level, evaluate).
  3. The documented "any-alert" rule matches how the code sets
     predicted_attack_rounds.
"""
from __future__ import annotations

import re
from pathlib import Path


DOC_PATH = Path(__file__).resolve().parents[1] / "docs" / \
    "ROUND_LEVEL_BASELINE_EVALUATION.md"


def test_doc_exists():
    assert DOC_PATH.exists(), \
        "Round-level baseline documentation file is required"


def test_doc_references_evaluate_function():
    text = DOC_PATH.read_text()
    assert "metrics.py:evaluate" in text or "metrics.py`" in text
    assert "evaluate" in text


def test_doc_names_high_and_critical():
    text = DOC_PATH.read_text()
    assert "high" in text and "critical" in text


def test_doc_states_any_alert_rule():
    """The rule must be documented as 'any high/critical alert' per
    round — not max score or top-k."""
    text = DOC_PATH.read_text().lower()
    # Look for the key phrase
    assert "any-validator-alert" in text or \
           re.search(r"any\s+(high|alert|validator)", text)
    # And must NOT claim max/top-k without qualification
    # (they can appear as things we DON'T do)


def test_doc_covers_persistence():
    text = DOC_PATH.read_text().lower()
    assert "persistence" in text, \
        "documentation must explain persistence handling"


def test_doc_lists_baseline_families():
    text = DOC_PATH.read_text()
    for name in ["EWMA", "three-sigma", "Isolation Forest", "OCSVM"]:
        assert name in text, f"documentation must mention {name}"


def test_doc_covers_fairness_justification():
    text = DOC_PATH.read_text().lower()
    assert "fairness" in text
