"""Unit tests for the zero-dependency static HTML reporter (`rift report --format html`)."""

from __future__ import annotations

import json
import sys
from unittest.mock import patch

from rift import cli
from rift.campaign import format_report
from rift.conformance import verify_capture
from rift.minimizer import minimize_capture
from rift.mutations import MUTATION_BY_ID
from rift.scenarios import ScenarioConfig, generate_qualified_run, wrap_capture


def test_html_report_renders_verify_minimizer_campaign_and_native_bundles(tmp_path):
    base = generate_qualified_run(
        15100,
        ScenarioConfig(
            min_orders=4, max_orders=5, min_checkpoints=2, max_checkpoints=2
        ),
    )
    mut = MUTATION_BY_ID["MUT-CKPT-POSITION"].apply(base)
    assert mut is not None
    raw = wrap_capture(
        {"clean": base, "broken": mut}, engine="unit", version="1.0", seed=15100
    )

    vrep = verify_capture(raw)
    vhtml = format_report(vrep, fmt="html")
    assert "<!DOCTYPE html>" in vhtml
    assert "RIFT-Bench Verification Report" in vhtml
    assert "Earliest Failing Checkpoints" in vhtml
    assert "http://" not in vhtml and "https://" not in vhtml

    meta, _ = minimize_capture(raw, scenario="broken", mode="discrepancy")
    mhtml = format_report(meta, fmt="html")
    assert "Minimized Counterexample" in mhtml
    assert "Preserved Structured Signature" in mhtml

    native_stub = {
        "total_unique_scenarios": 105,
        "total_native_executions": 210,
        "all_cross_process_identical": True,
        "git_commit": "abc1234",
        "engines": {
            "hftbacktest": {
                "version": "2.4.4",
                "unique_scenarios": 33,
                "cross_process_identical": True,
                "verdict_counts": {"PASS": 19, "FAIL": 14},
                "triage_counts": {"confirmed_native_defect": 14, "clean_control": 18},
            }
        },
    }
    nhtml = format_report(native_stub, fmt="html")
    assert "Multi-Engine Native Adversarial Comparison" in nhtml
    assert "confirmed_native_defect=14" in nhtml

    # Test CLI `rift report --format html` end-to-end
    in_json = tmp_path / "verify.json"
    out_html = tmp_path / "verify.html"
    in_json.write_text(json.dumps(vrep), encoding="utf-8")
    with patch.object(
        sys,
        "argv",
        [
            "rift",
            "report",
            "--input",
            str(in_json),
            "--format",
            "html",
            "--output",
            str(out_html),
        ],
    ):
        assert cli.main() == 0
    assert "<!DOCTYPE html>" in out_html.read_text(encoding="utf-8")
