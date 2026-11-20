"""Offline unittest controls for the m2_02 (Backtrader / Nautilus) comparison.

These tests DO NOT run either engine (no backtrader, no nautilus_trader, no
network, no database). They validate the *conformance plumbing* only, using a
simple in-process fixture and the capture factory exposed by the existing
differential unit tests:

    tests/unit/test_differential.py -> make_capture

Run from the checkout root:

    python -m unittest experiments.m2_02.test_experiment -v
"""

import json
import unittest
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parents[2]
DIFFERENTIAL = CHECKOUT / "tests" / "unit" / "test_differential.py"


def _load_make_capture():
    """Reuse make_capture from the existing differential test module."""
    import runpy

    mod = runpy.run_path(str(DIFFERENTIAL))
    return mod["make_capture"]


SCENARIO = "control"


class OfflineControl(unittest.TestCase):
    def setUp(self):
        self.make_capture = _load_make_capture()

    def compare(self, left, right):
        from rift.conformance.comparison import compare_captures

        return compare_captures(left, right, scenario=SCENARIO)

    # 1. Missing declaration policy must fail closed (S3 analog) ------------
    def test_missing_policy_is_inconclusive_with_passing_sides(self):
        left = self.make_capture()
        right = json.loads(left)
        # Both sides are individually valid Capture v1 traces.
        self.assertIn("provenance", json.loads(left))
        del right["provenance"]["comparison"][SCENARIO]["policy"]
        report = self.compare(left, json.dumps(right).encode("utf-8"))
        self.assertEqual(report["status"], "INCONCLUSIVE", report)
        self.assertEqual(report["inputs"]["left"]["status"], "PASS", report)
        self.assertEqual(report["inputs"]["right"]["status"], "PASS", report)
        self.assertEqual(report["differences"], [], report)

    # 2. Determinism: identical fixture bytes -> stable PASS ----------------
    def test_identical_captures_pass_deterministically(self):
        left = self.make_capture()
        right = self.make_capture()
        first = self.compare(left, right)
        self.assertEqual(first["status"], "PASS", first)
        second = self.compare(left, right)
        self.assertEqual(second["status"], "PASS", second)
        self.assertEqual(
            json.dumps(first, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )

    # 3. Reconciled fee divergence with contrasting models (S2 analog) ------
    def test_fee_divergence_is_inconclusive_with_model_contrast(self):
        left = self.make_capture()
        right = json.loads(left)
        records = right["runs"][SCENARIO]["records"]
        # Alter the single fill record fee (baseline 0.25 -> 0.5) and keep
        # the right trace internally consistent by reconciling the final
        # checkpoint economics.
        records[1]["fee"] = "0.5"
        actual = records[-1]["actual"]
        actual["fees"] = "0.5"
        actual["realized_net"] = "-0.5"
        # The right declaration declares an alternate fee model: the
        # execution models are no longer matched, so this can only be
        # judged INCONCLUSIVE, never FAIL or silent PASS.
        right["provenance"]["comparison"][SCENARIO]["fee_model"] = "alternate"
        report = self.compare(left, json.dumps(right).encode("utf-8"))
        self.assertEqual(report["status"], "INCONCLUSIVE", report)
        self.assertEqual(report["inputs"]["left"]["status"], "PASS", report)
        self.assertEqual(report["inputs"]["right"]["status"], "PASS", report)
        self.assertTrue(report["model_contrast"], report)
        self.assertIn(
            "fee", [entry["field"] for entry in report["differences"]], report
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
