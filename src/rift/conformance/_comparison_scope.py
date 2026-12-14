"""Comparability qualification for normalized simulator captures."""

import json
import re
from fractions import Fraction

from . import verify_capture

_FIELDS = (
    "policy",
    "input_sha256",
    "period",
    "price_unit",
    "quantity_unit",
    "fee_model",
    "execution_model",
)
_SHARED = ("policy", "input_sha256", "period", "price_unit", "quantity_unit")
_HEX = re.compile(r"[0-9a-f]{64}")


def _verdict(report, scenario):
    verdict = report["scenarios"].get(scenario)
    if isinstance(verdict, dict):
        return verdict
    return {"status": report["status"], "reason": report["reason"]}


def _entry(report, verdict):
    source = report["source"]
    return {
        "trace_sha256": report["trace_sha256"],
        "engine": source.get("engine"),
        "version": source.get("version"),
        "status": verdict["status"],
        "reason": verdict["reason"],
        "verdict": verdict,
    }


def _declaration(capture, scenario):
    provenance = capture.get("provenance")
    if not isinstance(provenance, dict):
        return None, "Capture provenance is missing"
    comparison = provenance.get("comparison")
    if not isinstance(comparison, dict):
        return None, "Capture comparison declarations are missing"
    declared = comparison.get(scenario)
    if not isinstance(declared, dict):
        return None, f"Scenario {scenario!r} comparison declaration is missing"
    for name in _FIELDS:
        value = declared.get(name)
        if not isinstance(value, str) or not value.strip():
            return None, f"Comparison declaration lacks a valid {name!r}"
    if _HEX.fullmatch(declared["input_sha256"]) is None:
        return None, "Comparison input_sha256 must be 64 lowercase hex characters"
    return declared, None


def _raw(data):
    try:
        return json.loads(data.decode("utf-8")), None
    except (ValueError, RecursionError) as error:
        return None, f"Capture could not be reconstructed: {error}"


def _report(status, reason, inputs, controls, contrast=False, pair=None):
    context = {
        "status": status,
        "reason": reason,
        "inputs": inputs,
        "controls": controls,
        "model_contrast": contrast,
    }
    return context, pair


def _coherence_error(capture, declared, run, side):
    """Detect internal contradictions between provenance declarations and run/settings."""
    decl_inst = declared.get("instrument")
    run_inst = run.get("instrument")
    if (
        isinstance(decl_inst, str)
        and decl_inst.strip()
        and isinstance(run_inst, str)
        and decl_inst != run_inst
    ):
        return (
            f"{side} comparison declaration instrument {decl_inst!r} "
            f"contradicts run instrument {run_inst!r}"
        )
    settings = capture.get("settings")
    if isinstance(settings, dict):
        ds_sha = settings.get("dataset_sha256")
        if (
            isinstance(ds_sha, str)
            and ds_sha.strip()
            and ds_sha != declared["input_sha256"]
        ):
            return (
                f"{side} comparison input_sha256 {declared['input_sha256']!r} "
                f"contradicts settings.dataset_sha256 {ds_sha!r}"
            )
    return None


def qualify(
    left: bytes,
    right: bytes,
    scenario: str,
    *,
    expected_input_sha256: str | None = None,
):
    """Qualify two captures for the declared scenario and return a comparison pair."""
    left_report = verify_capture(left, scenario=scenario)
    right_report = verify_capture(right, scenario=scenario)
    left_verdict = _verdict(left_report, scenario)
    right_verdict = _verdict(right_report, scenario)
    inputs = {
        "left": _entry(left_report, left_verdict),
        "right": _entry(right_report, right_verdict),
    }
    controls = {}
    failed_sides = [
        side
        for side, verdict in (("left", left_verdict), ("right", right_verdict))
        if verdict["status"] == "FAIL"
    ]
    if failed_sides:
        if len(failed_sides) == 2:
            reason = "Both captures have independently verified violations"
        else:
            reason = f"{failed_sides[0].capitalize()} capture has an independently verified violation"
        return _report("FAIL", reason, inputs, controls)
    non_pass = [
        f"{side} is {verdict['status']}"
        for side, verdict in (("left", left_verdict), ("right", right_verdict))
        if verdict["status"] != "PASS"
    ]
    if non_pass:
        reason = f"Qualification requires two PASS captures ({non_pass[0]})"
        return _report("INCONCLUSIVE", reason, inputs, controls)

    left_capture = _raw(left)[0]
    right_capture = _raw(right)[0]
    if not isinstance(left_capture, dict) or not isinstance(right_capture, dict):
        return _report(
            "INCONCLUSIVE", "Capture could not be reconstructed", inputs, controls
        )
    left_declared, left_error = _declaration(left_capture, scenario)
    right_declared, right_error = _declaration(right_capture, scenario)
    if left_error or right_error:
        reason = left_error or right_error
        return _report("INCONCLUSIVE", reason, inputs, controls)

    left_run = left_capture["runs"][scenario]
    right_run = right_capture["runs"][scenario]
    for side, cap, decl, run in (
        ("left", left_capture, left_declared, left_run),
        ("right", right_capture, right_declared, right_run),
    ):
        coherence_err = _coherence_error(cap, decl, run, side)
        if coherence_err is not None:
            return _report("INCONCLUSIVE", coherence_err, inputs, controls)

    controls = {
        name: {"left": left_declared[name], "right": right_declared[name]}
        for name in _FIELDS
    }
    problems = []
    if expected_input_sha256 is not None:
        controls["expected_input_sha256"] = expected_input_sha256
        if left_declared["input_sha256"] != expected_input_sha256:
            problems.append("left input_sha256 does not match expected manifest hash")
        if right_declared["input_sha256"] != expected_input_sha256:
            problems.append("right input_sha256 does not match expected manifest hash")
    for name in _SHARED:
        if left_declared[name] != right_declared[name]:
            problems.append(f"{name} differs")
    for name in ("instrument", "currency", "basis"):
        left_value = left_run.get(name)
        right_value = right_run.get(name)
        controls[name] = {"left": left_value, "right": right_value}
        if not isinstance(left_value, str) or not left_value.strip():
            problems.append(f"left run lacks a declared {name}")
        elif not isinstance(right_value, str) or not right_value.strip():
            problems.append(f"right run lacks a declared {name}")
        elif left_value != right_value:
            problems.append(f"{name} differs")
    controls["multiplier"] = {
        "left": left_run.get("multiplier"),
        "right": right_run.get("multiplier"),
    }
    controls["checkpoints"] = {
        "left": left_run.get("checkpoints"),
        "right": right_run.get("checkpoints"),
    }
    try:
        same_multiplier = Fraction(left_run["multiplier"]) == Fraction(
            right_run["multiplier"]
        )
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        same_multiplier = False
    if not same_multiplier:
        problems.append("multiplier differs")
    if left_run.get("checkpoints") != right_run.get("checkpoints"):
        problems.append("ordered checkpoint IDs differ")
    if problems:
        return _report(
            "INCONCLUSIVE",
            f"Scenario controls do not match: {problems[0]}",
            inputs,
            controls,
        )

    pair = (left_run, right_run)
    left_models = (left_declared["execution_model"], left_declared["fee_model"])
    right_models = (right_declared["execution_model"], right_declared["fee_model"])
    if left_models != right_models:
        reason = (
            "Declared model identifiers differ: "
            f"execution_model left={left_models[0]!r} right={right_models[0]!r}, "
            f"fee_model left={left_models[1]!r} right={right_models[1]!r}"
        )
        return _report("INCONCLUSIVE", reason, inputs, controls, True, pair)
    reason = "Matched scenario controls and model identifiers"
    return _report("PASS", reason, inputs, controls, False, pair)
