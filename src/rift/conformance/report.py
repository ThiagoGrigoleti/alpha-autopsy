"""Deterministic JSON and human-readable conformance reports."""

import hashlib
import json
from pathlib import Path

from . import CaptureReport
from ._oracle import METRICS


def serialize(value: object) -> bytes:
    return (
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False)
        + "\n"
    ).encode("utf-8")


def describe(report: CaptureReport) -> str:
    lines = [
        f"RIFT-Bench {report['tool_version']}: {report['status']}",
        report["reason"],
        f"Input SHA-256: {report['trace_sha256']}",
    ]
    source = report["source"]
    if source:
        lines.append(f"Source: {source['engine']!r} {source['version']!r}")
    for name, verdict in sorted(report["scenarios"].items()):
        lines.append(f"\n{name!r}: {verdict['status']} - {verdict['reason']}")
        if verdict["status"] == "PASS":
            measures = ", ".join((*METRICS, "order states and executed quantities"))
            lines.append(
                f"  Verified at {len(verdict['snapshots'])} checkpoint(s): {measures}"
            )
        findings = verdict.get("findings", [])
        if findings:
            lines.append(f"  First failing checkpoint: {findings[0]['checkpoint']!r}")
        for finding in findings:
            lines.append(
                f"  {finding['checkpoint']!r} {finding['field']}: "
                f"expected {finding['expected']!r}, observed {finding['actual']!r}"
            )
        if "record" in verdict:
            record = verdict["record"]
            lines.append(
                f"  {record['kind']} on order {record.get('order')!r} at {record['ts_ns']} ns"
            )
        for gap in verdict.get("coverage", []):
            lines.append(f"  Capture gap: {gap!r}")
        if verdict.get("unavailable"):
            lines.append(
                f"  Unavailable observations: {', '.join(verdict['unavailable'])}"
            )
    return "\n".join(lines) + "\n"


def write_report(directory: Path, report: CaptureReport, description: str) -> None:
    payloads = {
        "report.json": serialize(report),
        "report.txt": description.encode("utf-8"),
    }
    manifest = {
        "trace_sha256": report["trace_sha256"],
        "outputs": {
            name: hashlib.sha256(data).hexdigest() for name, data in payloads.items()
        },
    }
    directory.mkdir()
    for name, data in payloads.items():
        (directory / name).write_bytes(data)
    (directory / "manifest.json").write_bytes(serialize(manifest))
