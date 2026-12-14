"""Deterministic differential comparison of qualified Capture v1 traces."""

import importlib.metadata
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from ._comparison_scope import qualify
from ._oracle import METRICS, TOLERANCE
from .report import serialize

_LIMIT = TOLERANCE
_LIMITATIONS = [
    "This comparison does not establish causality or engine equivalence.",
    "No cross-clock comparisons are made.",
    "Matching provenance metadata is caller-declared unless bound to an independent input manifest.",
]


def _intents(records):
    return [(r["side"], Fraction(r["qty"])) for r in records if r["kind"] == "submit"]


def _ordinals(records):
    return {
        r["order"]: i for i, r in enumerate(r for r in records if r["kind"] == "submit")
    }


def _structure(record, ordinals):
    kind = record["kind"]
    if kind == "checkpoint":
        return [kind, record["id"]]
    return [kind, ordinals[record["order"]]]


def _observed_orders(actual, ordinals):
    return sorted(
        [ordinals[order_id], order["state"], str(Fraction(order["executed"]))]
        for order_id, order in actual["orders"].items()
    )


def _difference(category, field, index, left, right, delta=None, tolerance=None):
    return {
        "category": category,
        "field": field,
        "index": index,
        "left": left,
        "right": right,
        "delta": delta,
        "tolerance": tolerance,
    }


def _numeric(differences, field, index, left, right):
    left, right = Fraction(left), Fraction(right)
    delta = abs(left - right)
    if delta > _LIMIT:
        differences.append(
            _difference(
                "numeric", field, index, str(left), str(right), str(delta), str(_LIMIT)
            )
        )


def _aligned_differences(left, right):
    differences = []
    left_ids, right_ids = _ordinals(left), _ordinals(right)
    overlap = min(len(left), len(right))
    for i in range(overlap):
        a, b = left[i], right[i]
        sa, sb = _structure(a, left_ids), _structure(b, right_ids)
        if sa != sb:
            differences.append(_difference("structural", "event", i, sa, sb))
            break
        if a["kind"] == "fill":
            for field in ("qty", "price", "fee"):
                _numeric(differences, field, i, a[field], b[field])
        elif a["kind"] == "checkpoint":
            aa, ab = a["actual"], b["actual"]
            for field in METRICS:
                _numeric(differences, field, i, aa[field], ab[field])
            oa, ob = _observed_orders(aa, left_ids), _observed_orders(ab, right_ids)
            if oa != ob:
                differences.append(_difference("economic", "orders", i, oa, ob))
    else:
        if len(left) != len(right):
            sa = _structure(left[overlap], left_ids) if len(left) > overlap else None
            sb = _structure(right[overlap], right_ids) if len(right) > overlap else None
            differences.append(_difference("structural", "event", overlap, sa, sb))
    return differences


def compare_captures(
    left: bytes,
    right: bytes,
    *,
    scenario: str,
    expected_input_sha256: str | None = None,
) -> dict:
    ctx, pair = qualify(
        left, right, scenario, expected_input_sha256=expected_input_sha256
    )
    report = dict(
        ctx,
        schema_version=1,
        tool_version=importlib.metadata.version("rift-bench"),
        scenario=scenario,
        tolerances={field: str(_LIMIT) for field in (*METRICS, "qty", "price", "fee")},
        differences=[],
        first_divergence=None,
        limitations=list(_LIMITATIONS),
    )
    if pair is None:
        return report
    a, b = pair
    left_records, right_records = a["records"], b["records"]
    li, ri = _intents(left_records), _intents(right_records)
    if li != ri:
        i = next(
            (i for i, (x, y) in enumerate(zip(li, ri)) if x != y), min(len(li), len(ri))
        )
        l = [li[i][0], str(li[i][1])] if i < len(li) else None
        r = [ri[i][0], str(ri[i][1])] if i < len(ri) else None
        differences = [_difference("structural", "submit_intent", i, l, r)]
        status, reason = "INCONCLUSIVE", "Ordered submit intents differ."
    else:
        differences = _aligned_differences(left_records, right_records)
        if ctx["model_contrast"]:
            status, reason = "INCONCLUSIVE", "Declared fee or execution models differ."
        elif differences:
            status, reason = (
                "FAIL",
                "Meaningful structural or economic differences observed.",
            )
        else:
            status, reason = (
                "PASS",
                "No meaningful structural or economic differences observed.",
            )
    report.update(
        status=status,
        reason=reason,
        differences=differences,
        first_divergence=differences[0] if differences else None,
    )
    return report


def describe_comparison(report: dict) -> str:
    first = report["first_divergence"]
    divergence = (
        "none"
        if first is None
        else (
            f"{first['category']} / {first['field']} at index {first['index']}: "
            f"{first['left']} vs {first['right']}"
        )
    )
    return (
        "\n".join(
            [
                f"Status: {report['status']}",
                f"Reason: {report['reason']}",
                f"Model contrast: {report.get('model_contrast', False)}",
                f"First divergence: {divergence}",
                *(
                    f"{side} ({report['inputs'][side]['status']}) trace SHA-256: "
                    f"{report['inputs'][side]['trace_sha256']}"
                    for side in ("left", "right")
                ),
                *report["limitations"],
            ]
        )
        + "\n"
    )


def write_comparison(directory: Path, report: dict, description: str) -> None:
    outputs = {
        "report.json": serialize(report),
        "report.txt": description.encode("utf-8"),
    }
    manifest = {
        key: report[key]
        for key in ("schema_version", "tool_version", "scenario", "tolerances")
    }
    manifest["inputs"] = {
        side: {"trace_sha256": report["inputs"][side]["trace_sha256"]}
        for side in ("left", "right")
    }
    manifest["outputs"] = {
        name: sha256(data).hexdigest() for name, data in outputs.items()
    }
    manifest_bytes = serialize(manifest)
    directory.mkdir()
    attempted = []
    try:
        for name, data in (*outputs.items(), ("manifest.json", manifest_bytes)):
            path = directory / name
            attempted.append(path)
            path.write_bytes(data)
    except OSError:
        for path in reversed(attempted):
            try:
                path.unlink()
            except OSError:
                pass
        try:
            directory.rmdir()
        except OSError:
            pass
        raise
