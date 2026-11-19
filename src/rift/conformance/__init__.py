"""Independent verification of normalized simulator evidence."""

import hashlib
import json
import math
from fractions import Fraction
from importlib.metadata import version
from typing import Any, TypedDict

from ._oracle import audit
from .contracts import Run, Status, Verdict, is_name, run_error

__all__ = ["CaptureReport", "Run", "Status", "Verdict", "verify_capture", "verify_run"]
SCHEMA_VERSION = 1
MAX_JSON_DEPTH = 64


class CaptureReport(TypedDict):
    schema_version: int
    tool_version: str
    trace_sha256: str
    status: Status
    reason: str
    source: dict[str, Any]
    scenarios: dict[str, Verdict]
    assumptions: dict[str, dict[str, Any]]


def verify_run(run: object) -> Verdict:
    """Qualify the whole trace before evaluating accounting and lifecycle rules."""
    if not isinstance(run, dict):
        return {
            "status": "INCONCLUSIVE",
            "reason": "Scenario evidence must be an object",
        }
    coverage = run.get("coverage")
    if not isinstance(coverage, list) or not all(
        is_name(reason) for reason in coverage
    ):
        return {"status": "INCONCLUSIVE", "reason": "Capture coverage must be declared"}
    if coverage:
        return audit(run)
    error = run_error(run)
    if error is not None:
        return {"status": "INCONCLUSIVE", "reason": error}
    if Fraction(run.get("initial_position", 0)) != 0:
        return {
            "status": "INCOMPARABLE",
            "reason": "Only a flat starting position is supported",
        }
    instruments = {
        record["instrument"] for record in run["records"] if "instrument" in record
    }
    if "instrument" in run:
        instruments.add(run["instrument"])
    if len(instruments) > 1:
        return {
            "status": "INCOMPARABLE",
            "reason": "Only a single instrument is supported",
        }
    return audit(run)


def unique_fields(pairs):
    fields = {}
    for name, value in pairs:
        if name in fields:
            raise ValueError(f"Duplicate JSON field {name!r}")
        fields[name] = value
    return fields


def finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON number")
    return number


def allowed_depth(value, depth=0):
    if depth > MAX_JSON_DEPTH:
        return False
    if isinstance(value, dict):
        return all(allowed_depth(child, depth + 1) for child in value.values())
    if isinstance(value, list):
        return all(allowed_depth(child, depth + 1) for child in value)
    return True


def verify_capture(data: bytes, *, scenario: str | None = None) -> CaptureReport:
    """Verify a UTF-8 JSON capture and identify its original bytes by SHA-256."""
    report: CaptureReport = {
        "schema_version": SCHEMA_VERSION,
        "tool_version": version("rift-bench"),
        "trace_sha256": hashlib.sha256(data).hexdigest(),
        "status": "INCONCLUSIVE",
        "reason": "Capture must be a JSON object with engine, version and named runs",
        "source": {},
        "scenarios": {},
        "assumptions": {},
    }
    try:
        capture = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=unique_fields,
            parse_constant=finite_float,
            parse_float=finite_float,
        )
    except (ValueError, RecursionError) as error:
        report["reason"] = f"Invalid capture JSON: {error}"
        return report
    if not allowed_depth(capture):
        report["reason"] = f"Capture JSON exceeds {MAX_JSON_DEPTH} levels of nesting"
        return report
    if not isinstance(capture, dict):
        return report
    schema = capture.get("schema_version", SCHEMA_VERSION)
    if type(schema) is not int:
        report["reason"] = "Capture schema version must be an integer"
        return report
    if schema != SCHEMA_VERSION:
        report.update(
            status="INCOMPARABLE", reason=f"Unsupported capture schema {schema}"
        )
        return report
    engine = capture.get("engine", capture.get("backend"))
    if "backend" in capture and capture["backend"] != engine:
        report["reason"] = "Conflicting engine and backend identities"
        return report
    runs = capture.get("runs")
    if (
        not is_name(engine)
        or not is_name(capture.get("version"))
        or not isinstance(runs, dict)
        or not runs
        or not all(is_name(name) for name in runs)
    ):
        return report
    report["source"] = {
        "engine": engine,
        "version": capture["version"],
        **{
            key: capture[key]
            for key in ("python", "system", "seed", "settings", "provenance")
            if key in capture
        },
    }
    if scenario is not None:
        if scenario not in runs:
            report["reason"] = f"Scenario {scenario!r} is absent from the capture"
            return report
        runs = {scenario: runs[scenario]}
    report["scenarios"] = {name: verify_run(run) for name, run in runs.items()}
    report["assumptions"] = {
        name: {
            key: run[key]
            for key in (
                "basis",
                "currency",
                "multiplier",
                "instrument",
                "initial_position",
            )
            if key in run
        }
        for name, run in runs.items()
        if isinstance(run, dict)
    }
    statuses = {verdict["status"] for verdict in report["scenarios"].values()}
    for status in ("FAIL", "INCONCLUSIVE", "INCOMPARABLE", "PASS"):
        if status in statuses:
            report["status"] = status
            break
    report["reason"] = f"Evaluated {len(runs)} scenario(s)"
    return report
