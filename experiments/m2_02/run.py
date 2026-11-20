"""M2_02 runner: Backtrader vs NautilusTrader round-trip differential.

Offline only. Four comparator cases:
  S1 = BT1 vs NT, S2 = BT2 vs NT, S3 = BT1 vs NT with the round_trip
  comparison policy deleted from the right provenance, S4 = two fresh
  Backtrader baseline reruns. Uses the real rift comparator for all cases.

CLI: --backtrader-python --nautilus-python --output
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

from rift.conformance.comparison import (
    compare_captures,
    describe_comparison,
    write_comparison,
)

MODULE = "experiments.m2_02"
SCENARIO = "round_trip"
LABELS = ("S1", "S2", "S3", "S4")


def _run_module(python: str, args: list[str]) -> bytes:
    """Run an engine module in its own subprocess from the project root."""
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = "0"
    return subprocess.check_output(
        [python, "-m", *args],
        env=env,
        cwd=Path(__file__).resolve().parent.parent.parent,
    )


def _backtrader(python: str, scale: str) -> bytes:
    return _run_module(python, [f"{MODULE}.adapters", scale])


def _nautilus(python: str) -> bytes:
    return _run_module(python, [f"{MODULE}.nautilus"])


def _strip_policy(raw: bytes) -> bytes:
    """Delete provenance.comparison.round_trip.policy from a capture."""
    payload = json.loads(raw)
    payload["provenance"]["comparison"][SCENARIO].pop("policy", None)
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def _check(name: str, ok: bool, detail: str = "") -> None:
    if not ok:
        raise RuntimeError(f"{name}: {detail}")


def _expect(report: dict, label: str) -> dict:
    """Enforce the scenario verdict contract for one comparator report."""
    status = report.get("status")
    left = report.get("inputs", {}).get("left", {})
    right = report.get("inputs", {}).get("right", {})
    _check(f"{label} left status", left.get("status") == "PASS", left.get("status"))
    _check(f"{label} right status", right.get("status") == "PASS", right.get("status"))
    if label in ("S1", "S2"):
        _check(f"{label} status", status == "INCONCLUSIVE", status)
        _check(
            f"{label} model_contrast",
            bool(report.get("model_contrast")),
            "expected true",
        )
    if label == "S2":
        _check(
            "S2 fee difference",
            any(entry["field"] in {"fee", "fees"} for entry in report["differences"]),
            "expected a fee/fees difference field",
        )
    if label == "S3":
        _check("S3 status", status == "INCONCLUSIVE", status)
        _check(
            "S3 differences empty",
            not (report.get("differences")),
            report.get("differences"),
        )
        _check(
            "S3 reason mentions policy",
            "policy" in str(report.get("reason", "")),
            report.get("reason"),
        )
    return report


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _verdicts(reports: dict) -> dict:
    return {
        label: {"status": rep.get("status"), "reason": rep.get("reason")}
        for label, rep in reports.items()
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backtrader-python", required=True)
    parser.add_argument("--nautilus-python", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)

    out = Path(args.output)
    if out.exists():
        raise RuntimeError(f"refusing to overwrite existing output directory: {out}")

    bt1 = _backtrader(args.backtrader_python, "1")
    bt2 = _backtrader(args.backtrader_python, "2")
    nt = _nautilus(args.nautilus_python)

    # Determinism: repeated legacy-engine captures must be byte identical.
    bt1_again = _backtrader(args.backtrader_python, "1")
    _check(
        "backtrader determinism", bt1 == bt1_again, "repeated BT1 capture bytes differ"
    )
    nt_again = _nautilus(args.nautilus_python)
    _check("nautilus determinism", nt == nt_again, "repeated NT capture bytes differ")

    out.mkdir()
    traces = {"BT1": bt1, "BT2": bt2, "NT": nt}
    for name, raw in traces.items():
        (out / f"trace_{name}.json").write_bytes(raw)
    # Persist the repeat captures and the S3-derived right provenance so every
    # report hash in the manifest resolves to a file on disk.
    (out / "trace_BT1_repeat.json").write_bytes(bt1_again)
    (out / "trace_NT_repeat.json").write_bytes(nt_again)
    s3_right = _strip_policy(nt)
    (out / "trace_S3_right.json").write_bytes(s3_right)

    cases = {
        "S1": (bt1, nt),
        "S2": (bt2, nt),
        "S3": (bt1, s3_right),
    }
    reports: dict[str, dict] = {}
    for label, (left, right) in cases.items():
        report = compare_captures(left, right, scenario=SCENARIO)
        _expect(report, label)
        reports[label] = report
        write_comparison(out / label, report, describe_comparison(report))

    # S4: BT1 repeat vs NT repeat (both already fetched above).
    report4 = compare_captures(bt1_again, nt_again, scenario=SCENARIO)
    _expect(report4, "S4")
    _check(
        "S4 status matches S1",
        report4.get("status") == reports["S1"].get("status"),
        report4.get("status"),
    )
    _check(
        "S4 reason matches S1",
        report4.get("reason") == reports["S1"].get("reason"),
        report4.get("reason"),
    )
    _check(
        "S4 differences match S1",
        report4.get("differences") == reports["S1"].get("differences"),
        "differences differ from S1",
    )
    reports["S4"] = report4
    write_comparison(out / "S4", report4, describe_comparison(report4))

    versions = {
        "backtrader": json.loads(bt1)["version"],
        "nautilus": json.loads(nt)["version"],
    }
    dataset_sha256 = json.loads(bt1).get("provenance", {}).get(
        "dataset_sha256"
    ) or json.loads(bt1).get("settings", {}).get("dataset_sha256")

    manifest = {
        "scenario": SCENARIO,
        "labels": list(LABELS),
        "pinned_versions": versions,
        "dataset_sha256": dataset_sha256,
        "treatment": (
            "offline round-trip differential: Backtrader (fee scales 1 and 2) "
            "vs NautilusTrader, real rift comparator, deterministic subprocess "
            "captures (PYTHONHASHSEED=0), no database, network or live trading"
        ),
        "verdicts": _verdicts(reports),
        "sha256": {
            p.relative_to(out).as_posix(): _sha256(p.read_bytes())
            for p in sorted(out.rglob("*"))
            if p.is_file() and p.relative_to(out).as_posix() != "manifest.json"
        },
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
