"""Engineering hardening, schema consistency, and stress tests (Track J, M3.6)."""

from __future__ import annotations

import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from rift.conformance import verify_capture, verify_run
from rift.conformance.report import serialize
from rift.scenarios import DEV_SEED_START, generate_qualified_run, wrap_capture

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "docs/architecture/schemas"


@pytest.mark.parametrize(
    "schema_name",
    [
        "capture_v1.schema.json",
        "report_v1.schema.json",
        "campaign_v1.schema.json",
    ],
)
def test_published_json_schemas_are_valid_json_draft_2020_12(schema_name: str):
    path = SCHEMA_DIR / schema_name
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert data["type"] == "object"
    assert "properties" in data


@pytest.mark.parametrize(
    "subcommand",
    ["verify", "compare", "minimize", "campaign", "report"],
)
def test_cli_subcommands_expose_help_cleanly(subcommand: str):
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "from rift.cli import main; raise SystemExit(main())",
            subcommand,
            "--help",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=20,
    )
    assert proc.returncode == 0
    assert f"rift {subcommand}" in proc.stdout


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"null",
        b"[]",
        b"42",
        b'{"schema_version": true, "engine": "e", "version": "1", "runs": {"s": {}}}',
        b'{"schema_version": 1, "engine": "", "version": "1", "runs": {"s": {}}}',
        b'{"schema_version": 1, "engine": "e", "version": "   ", "runs": {"s": {}}}',
        b'{"schema_version": 1, "engine": "e", "version": "1", "runs": {"": {}}}',
        b'{"schema_version": 1, "engine": "e", "version": "1", "runs": {"s": "not-a-dict"}}',
    ],
)
def test_malformed_capture_envelopes_fail_closed_inconclusive(payload: bytes):
    report = verify_capture(payload)
    assert report["status"] == "INCONCLUSIVE"
    assert serialize(report)


def test_deterministic_serialization_stability_across_repeated_calls():
    run = generate_qualified_run(DEV_SEED_START + 99)
    raw = wrap_capture({"det_99": run}, seed=DEV_SEED_START + 99)
    first = serialize(verify_capture(raw))
    second = serialize(verify_capture(raw))
    assert first == second


def test_aud02_coprime_rational_denominators_reconcile_accurately():
    """Verify exact arithmetic remains accurate under 20 distinct prime denominators."""
    primes = [
        101,
        103,
        107,
        109,
        113,
        127,
        131,
        137,
        139,
        149,
        151,
        157,
        163,
        167,
        173,
        179,
        181,
        191,
        193,
        197,
    ]
    records = []
    pos = Fraction(0)
    flow = Fraction(0)
    orders = {}
    ts = 1
    for i, p in enumerate(primes):
        oid = f"o{i}"
        q = Fraction(1, p)
        records.append(
            {"kind": "submit", "order": oid, "ts_ns": ts, "side": 1, "qty": str(q)}
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": oid,
                "id": f"f{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": 1,
                "qty": str(q),
                "price": "10",
                "fee": "0",
                "currency": "USD",
            }
        )
        ts += 1
        pos += q
        flow -= q * 10
        orders[oid] = {"state": "FILLED", "executed": str(q)}
    records.append(
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": ts,
            "actual": {
                "position": str(pos),
                "gross_flow": str(flow),
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": orders,
            },
        }
    )
    run = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": records,
    }
    verdict = verify_run(run)
    assert verdict["status"] == "PASS"
    assert verdict["snapshots"][0]["position"] == str(pos)
