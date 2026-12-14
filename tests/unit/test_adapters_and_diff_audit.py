"""Tests for Track E adapter manifests/runner and Track F differential hardening (M3.4)."""

from __future__ import annotations

import json
import sys

import pytest

from rift.adapters import (
    CAPABILITY_MANIFEST_VERSION,
    ENGINE_CAPABILITIES,
    export_capability_matrix,
    filter_engines_by_capability,
    get_engine_capability,
    run_isolated_collector,
)
from rift.conformance.comparison import compare_captures, describe_comparison
from tests.unit.test_differential import SCENARIO, make_capture


def _encode(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


# ---------------------------------------------------------------------------
# Track E: Capability manifest and isolated subprocess runner
# ---------------------------------------------------------------------------


def test_capability_manifest_covers_all_three_engines():
    matrix = export_capability_matrix()
    assert matrix["manifest_version"] == CAPABILITY_MANIFEST_VERSION
    assert set(matrix["engines"]) == {"backtrader", "hftbacktest", "nautilustrader"}
    for name in ("backtrader", "hftbacktest", "nautilustrader"):
        cap = get_engine_capability(name)
        assert cap.pinned_version
        assert cap.known_capture_limitations
        assert set(cap.native_checkpoint_availability) == {
            "position",
            "gross_flow",
            "fees",
            "realized_gross",
            "realized_net",
            "orders",
        }


def test_capability_filtering_excludes_unavailable_fields_and_unsupported_features():
    # HftBacktest lacks native realized_gross / realized_net
    with_pnl = filter_engines_by_capability(
        required_checkpoint_fields={"realized_gross", "realized_net"}
    )
    assert with_pnl == ["backtrader", "nautilustrader"]

    post_only = filter_engines_by_capability(requires_post_only_reject=True)
    assert post_only == ["nautilustrader"]

    partials = filter_engines_by_capability(requires_partial_fills=True)
    assert partials == ["backtrader", "hftbacktest", "nautilustrader"]

    with pytest.raises(KeyError):
        get_engine_capability("nonexistent_engine")


def test_isolated_runner_executes_subprocess_and_checks_repeatability(tmp_path):
    script = tmp_path / "dummy_collector.py"
    sample = make_capture("dummy").decode("utf-8")
    script.write_text(f"print({sample!r})\n", encoding="utf-8")
    res = run_isolated_collector(
        engine="dummy",
        python_executable=sys.executable,
        module_or_script=[str(script)],
        cwd=tmp_path,
        repeats=2,
    )
    assert res.returncode == 0
    assert res.repeatable_bytes is True
    assert res.report is not None
    assert res.report["status"] == "PASS"
    assert len(ENGINE_CAPABILITIES) == 3


# ---------------------------------------------------------------------------
# Track F: Differential conformance hardening (AUD-07 / INV-DIFF-06)
# ---------------------------------------------------------------------------


def test_comparison_rejects_instrument_contradiction_between_provenance_and_run():
    left = make_capture("left")
    right = json.loads(make_capture("right"))
    right["provenance"]["comparison"][SCENARIO]["instrument"] = "DIFFERENT-SYM"
    report = compare_captures(left, _encode(right), scenario=SCENARIO)
    assert report["status"] == "INCONCLUSIVE"
    assert "contradicts run instrument" in report["reason"]


def test_comparison_rejects_input_sha256_contradiction_with_settings():
    left = make_capture("left")
    right = json.loads(make_capture("right"))
    right["settings"] = {"dataset_sha256": "0" * 64}
    report = compare_captures(left, _encode(right), scenario=SCENARIO)
    assert report["status"] == "INCONCLUSIVE"
    assert "contradicts settings.dataset_sha256" in report["reason"]


def test_comparison_binds_optional_expected_input_sha256_manifest():
    left = make_capture("left")
    right = make_capture("right")
    real_sha = json.loads(left)["provenance"]["comparison"][SCENARIO]["input_sha256"]

    ok = compare_captures(
        left, right, scenario=SCENARIO, expected_input_sha256=real_sha
    )
    assert ok["status"] == "PASS"

    spoofed = compare_captures(
        left, right, scenario=SCENARIO, expected_input_sha256="f" * 64
    )
    assert spoofed["status"] == "INCONCLUSIVE"
    assert "does not match expected manifest hash" in spoofed["reason"]


def test_comparison_names_both_sides_when_both_fail_independently():
    left = json.loads(make_capture("left"))
    right = json.loads(make_capture("right"))
    left["runs"][SCENARIO]["records"][-1]["actual"]["position"] = "99"
    right["runs"][SCENARIO]["records"][-1]["actual"]["position"] = "88"
    report = compare_captures(_encode(left), _encode(right), scenario=SCENARIO)
    assert report["status"] == "FAIL"
    assert "Both captures" in report["reason"]
    text = describe_comparison(report)
    assert "left (FAIL)" in text and "right (FAIL)" in text


def test_comparison_explicitly_reports_missing_right_instrument():
    left = make_capture("left")
    right = json.loads(make_capture("right"))
    del right["runs"][SCENARIO]["instrument"]
    report = compare_captures(left, _encode(right), scenario=SCENARIO)
    assert report["status"] == "INCONCLUSIVE"
    assert "right run lacks a declared instrument" in report["reason"]
