"""Capture v1 differential tests and a deterministic control fixture."""

import hashlib
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from rift import cli
from rift.conformance.comparison import compare_captures, write_comparison

SCENARIO = "control"


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha(payload):
    return hashlib.sha256(payload).hexdigest()


def make_capture(engine="synthetic"):
    """Return UTF-8 Capture v1 bytes: buy two, fill one, cancel the rest."""
    return _encode(
        {
            "schema_version": 1,
            "engine": engine,
            "version": "1.0",
            "provenance": {
                "comparison": {
                    SCENARIO: {
                        "policy": "partial-cancel-v1",
                        "input_sha256": _sha(b"synthetic control input"),
                        "period": "2025-01-01",
                        "price_unit": "USD/share",
                        "quantity_unit": "share",
                        "fee_model": "fixed",
                        "execution_model": "partial",
                    }
                }
            },
            "runs": {
                SCENARIO: {
                    "instrument": "SYN",
                    "currency": "USD",
                    "basis": "linear_average_cost",
                    "multiplier": "1",
                    "coverage": [],
                    "checkpoints": ["close"],
                    "records": [
                        {
                            "kind": "submit",
                            "order": "o1",
                            "ts_ns": 1,
                            "side": 1,
                            "qty": "2",
                        },
                        {
                            "kind": "fill",
                            "order": "o1",
                            "id": "f1",
                            "ts_ns": 2,
                            "event_ns": 2,
                            "side": 1,
                            "qty": "1",
                            "price": "10",
                            "fee": "0.25",
                            "currency": "USD",
                        },
                        {"kind": "cancel_request", "order": "o1", "ts_ns": 3},
                        {"kind": "cancel_ack", "order": "o1", "ts_ns": 4},
                        {
                            "kind": "checkpoint",
                            "id": "close",
                            "ts_ns": 5,
                            "actual": {
                                "position": "1",
                                "gross_flow": "-10",
                                "fees": "0.25",
                                "realized_gross": "0",
                                "realized_net": "-0.25",
                                "orders": {
                                    "o1": {"state": "CANCELED", "executed": "1"}
                                },
                            },
                        },
                    ],
                }
            },
        }
    )


def _records(capture):
    return capture["runs"][SCENARIO]["records"]


def _controls(capture):
    return capture["provenance"]["comparison"][SCENARIO]


def _reconcile(records):
    # This fixture only buys, so no fill realizes a gross gain or loss.
    fills = [record for record in records if record["kind"] == "fill"]
    position = sum(Decimal(fill["qty"]) for fill in fills)
    gross_flow = -sum(Decimal(fill["price"]) * Decimal(fill["qty"]) for fill in fills)
    fees = sum(Decimal(fill["fee"]) for fill in fills)
    actual = records[-1]["actual"]
    actual.update(
        position=str(position),
        gross_flow=str(gross_flow),
        fees=str(fees),
        realized_gross="0",
        realized_net=str(-fees),
    )
    actual["orders"][records[0]["order"]]["executed"] = str(position)


class DifferentialTests(unittest.TestCase):
    def setUp(self):
        self.left = make_capture()
        self.right = json.loads(self.left)

    def compare(self, status, *, left=None, right_status="PASS"):
        left = self.left if left is None else left
        right = _encode(self.right)
        report = compare_captures(left, right, scenario=SCENARIO)
        self.assertEqual(report["status"], status, report)
        for side, payload in (("left", left), ("right", right)):
            self.assertEqual(report["inputs"][side]["trace_sha256"], _sha(payload))
            expected = "PASS" if side == "left" else right_status
            self.assertEqual(report["inputs"][side]["status"], expected, report)
        differences = report["differences"]
        self.assertEqual(
            report["first_divergence"], differences[0] if differences else None
        )
        return report

    def test_identical_capture_passes(self):
        self.assertEqual(self.compare("PASS")["differences"], [])

    def test_order_and_fill_ids_are_local(self):
        self.right = json.loads(make_capture("other-synthetic"))
        records = _records(self.right)
        for record in records[:-1]:
            record["order"] = "local-order"
        records[1]["id"] = "local-fill"
        orders = records[-1]["actual"]["orders"]
        orders["local-order"] = orders.pop("o1")
        self.assertEqual(self.compare("PASS")["differences"], [])

    def test_matched_models_fail_on_above_tolerance_economics(self):
        for field, value in (("qty", "0.5"), ("price", "11"), ("fee", "0.50")):
            with self.subTest(field=field):
                self.right = json.loads(self.left)
                records = _records(self.right)
                records[1][field] = value
                _reconcile(records)
                entries = self.compare("FAIL")["differences"]
                self.assertIn(field, [entry["field"] for entry in entries])
                for entry in entries:
                    self.assertTrue(
                        {"category", "index", "left", "right", "delta", "tolerance"}
                        <= entry.keys(),
                        entry,
                    )

    def test_model_contrasts_are_inconclusive(self):
        for model in ("fee_model", "execution_model"):
            with self.subTest(model=model):
                self.right = json.loads(self.left)
                _controls(self.right)[model] = "alternative-model"
                report = self.compare("INCONCLUSIVE")
                self.assertTrue(report["model_contrast"])
                self.assertEqual(report["differences"], [])
                records = _records(self.right)
                records[1]["price"] = "11"
                _reconcile(records)
                self.assertTrue(self.compare("INCONCLUSIVE")["differences"])

    def test_mismatched_submit_intent_is_inconclusive(self):
        _records(self.right)[0]["qty"] = "3"
        self.compare("INCONCLUSIVE")

    def test_missing_comparison_declaration_is_inconclusive(self):
        del self.right["provenance"]
        self.assertEqual(self.compare("INCONCLUSIVE")["differences"], [])

    def test_exact_price_tolerance_boundary(self):
        for price, status in (
            ("10.000000009", "PASS"),
            ("10.000000010", "PASS"),
            ("10.000000011", "FAIL"),
        ):
            with self.subTest(price=price):
                self.right = json.loads(self.left)
                records = _records(self.right)
                records[1]["price"] = price
                _reconcile(records)
                report = self.compare(status)
                if status == "FAIL":
                    self.assertEqual(report["first_divergence"]["field"], "price")
                    self.assertEqual(
                        report["first_divergence"]["delta"], "11/1000000000"
                    )

    def test_fill_for_unknown_order_is_invalid(self):
        _records(self.right)[1]["order"] = "unknown"
        self.compare("FAIL", right_status="FAIL")

    def test_nonmonotonic_record_time_is_invalid(self):
        _records(self.right)[3]["ts_ns"] = 2
        report = self.compare("INCONCLUSIVE", right_status="INCONCLUSIVE")
        self.assertEqual(
            report["inputs"]["right"]["reason"], "Invalid observation clock"
        )

    def test_duplicate_fill_id_is_invalid_with_reconciled_totals(self):
        records = _records(self.right)
        records[0]["qty"] = "3"
        for record in records[2:]:
            record["ts_ns"] += 1
        records.insert(2, dict(records[1], id="f2", ts_ns=3, event_ns=3))
        _reconcile(records)
        distinct = _encode(self.right)
        self.compare("PASS", left=distinct)
        records[2]["id"] = records[1]["id"]
        self.compare("FAIL", left=distinct, right_status="FAIL")

    def test_wrong_checkpoint_position_is_invalid(self):
        _records(self.right)[-1]["actual"]["position"] = "9"
        self.compare("FAIL", right_status="FAIL")

    def test_wrong_checkpoint_gross_flow_is_invalid(self):
        _records(self.right)[-1]["actual"]["gross_flow"] = "10"
        self.compare("FAIL", right_status="FAIL")

    def test_cli_statuses_hashes_determinism_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            left, right = root / "left.json", root / "right.json"
            left.write_bytes(self.left)
            argv = [
                "rift",
                "compare",
                "--left",
                str(left),
                "--right",
                str(right),
                "--scenario",
                SCENARIO,
                "--output",
            ]

            def run(out):
                with patch.object(sys, "argv", argv + [str(out)]):
                    try:
                        return cli.main()
                    except SystemExit as exc:
                        return exc.code

            def outputs(out):
                manifest = json.loads((out / "manifest.json").read_bytes())
                result = {
                    name: (out / name).read_bytes()
                    for name in ("report.json", "report.txt")
                }
                self.assertEqual(
                    manifest["outputs"],
                    {name: _sha(data) for name, data in result.items()},
                )
                self.assertEqual(
                    manifest["inputs"],
                    {
                        side: {"trace_sha256": _sha(path.read_bytes())}
                        for side, path in (("left", left), ("right", right))
                    },
                )
                report = json.loads(result["report.json"])
                self.assertIs(type(manifest["schema_version"]), int)
                self.assertEqual(manifest["schema_version"], 1)
                self.assertEqual(manifest["tool_version"], report["tool_version"])
                self.assertEqual(manifest["scenario"], SCENARIO)
                self.assertEqual(
                    manifest["tolerances"],
                    {
                        field: "1/100000000"
                        for field in (
                            "position",
                            "gross_flow",
                            "fees",
                            "realized_gross",
                            "realized_net",
                            "qty",
                            "price",
                            "fee",
                        )
                    },
                )
                return result

            for code, status in enumerate(("PASS", "FAIL", "INCONCLUSIVE")):
                with self.subTest(status=status):
                    self.right = json.loads(self.left)
                    if code == 1:
                        records = _records(self.right)
                        records[1]["price"] = "11"
                        _reconcile(records)
                    elif code == 2:
                        _records(self.right)[0]["qty"] = "3"
                    right.write_bytes(_encode(self.right))
                    out = root / status
                    self.assertEqual(run(out), code)
                    snapshot = outputs(out)
                    self.assertEqual(
                        json.loads(snapshot["report.json"])["status"], status
                    )
            repeat = root / "repeat"
            self.assertEqual(run(repeat), 2)
            self.assertEqual(outputs(repeat), snapshot)
            before = {path.name: path.read_bytes() for path in out.iterdir()}
            right.write_bytes(self.left)
            try:
                self.assertNotIn(run(out), (None, 0))
            except (FileExistsError, ValueError):
                pass
            self.assertEqual(
                {path.name: path.read_bytes() for path in out.iterdir()}, before
            )

    def test_side_failure_takes_precedence_over_inconclusive_clock(self):
        invalid = json.loads(self.left)
        _records(invalid)[1]["order"] = "unknown"
        _records(self.right)[3]["ts_ns"] = 2
        failed, bad_clock = _encode(invalid), _encode(self.right)
        for fail_side, left, right in (
            ("left", failed, bad_clock),
            ("right", bad_clock, failed),
        ):
            with self.subTest(fail_side=fail_side):
                clock_side = "right" if fail_side == "left" else "left"
                report = compare_captures(left, right, scenario=SCENARIO)
                self.assertEqual(report["status"], "FAIL", report)
                self.assertEqual(report["inputs"][fail_side]["status"], "FAIL")
                clock = report["inputs"][clock_side]
                self.assertEqual(clock["status"], "INCONCLUSIVE")
                self.assertEqual(clock["reason"], "Invalid observation clock")

    def test_report_write_failure_cleans_output_and_allows_retry(self):
        report = self.compare("PASS")
        description = "Comparison passed.\n"
        write_bytes = Path.write_bytes
        error = OSError("simulated second report write failure")
        attempts = []

        def fail_second_write(path, data):
            attempts.append(path.name)
            if len(attempts) == 2:
                write_bytes(path, data[:1])
                raise error
            return write_bytes(path, data)

        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "comparison"
            with (
                patch.object(Path, "write_bytes", fail_second_write),
                self.assertRaises(OSError) as caught,
            ):
                write_comparison(out, report, description)
            self.assertIs(caught.exception, error)
            self.assertEqual(attempts, ["report.json", "report.txt"])
            self.assertFalse(out.exists())

            write_comparison(out, report, description)
            self.assertEqual(
                {path.name for path in out.iterdir()},
                {"report.json", "report.txt", "manifest.json"},
            )
            self.assertEqual(json.loads((out / "report.json").read_bytes()), report)
            self.assertEqual(
                (out / "report.txt").read_bytes(), description.encode("utf-8")
            )
