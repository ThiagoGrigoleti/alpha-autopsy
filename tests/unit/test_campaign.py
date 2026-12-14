"""Unit and CLI tests for the local reproducible campaign runner (Track G, M3.5)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from rift import cli
from rift.campaign import format_report, run_campaign

ROOT = Path(__file__).resolve().parents[2]


def _write_sample_config(tmp_path: Path) -> Path:
    cfg = {
        "schema_version": 1,
        "name": "unit-smoke-campaign",
        "seed_namespace": "development",
        "adapter_capability_filter": {
            "required_checkpoint_fields": ["realized_gross", "realized_net"],
            "requires_partial_fills": True,
        },
        "cohorts": [
            {
                "name": "clean_dev",
                "type": "generated_clean",
                "seed_start": 10200,
                "count": 10,
            },
            {
                "name": "mut_dev",
                "type": "generated_mutated",
                "seed_start": 10300,
                "count": 15,
                "minimize": True,
            },
            {
                "name": "mr_dev",
                "type": "generated_metamorphic",
                "seed_start": 10400,
                "count": 9,
            },
            {
                "name": "historical_bt",
                "type": "capture_file",
                "path": str(ROOT / "experiments/ce03/evidence/backtrader.json"),
                "expected_scenarios": {
                    "round_trip": "PASS",
                    "partial_cancel": "PASS",
                },
            },
        ],
    }
    cfg_path = tmp_path / "campaign.json"
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg_path


def test_campaign_runner_executes_deduplicates_and_resumes(tmp_path):
    cfg_path = _write_sample_config(tmp_path)
    out = tmp_path / "run_out"

    summary = run_campaign(cfg_path, out, workers=2, resume=False)
    assert summary["total_tasks"] == 36
    assert summary["matched_count"] == 36
    assert summary["failure_count"] == 0
    assert summary["incorrect_conclusive_verdicts"] == 0
    assert summary["eligible_engines"] == ["backtrader", "nautilustrader"]
    assert summary["counterexample_reduction"]["count"] > 0

    # Verify manifest SHA-256 hashes match output bytes
    manifest = json.loads((out / "manifest.json").read_bytes())
    for name, digest in manifest["outputs"].items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest

    # Refuses to overwrite without --resume
    with pytest.raises(FileExistsError):
        run_campaign(cfg_path, out, workers=1, resume=False)

    # Resume skips all 36 already-checkpointed tasks
    resumed = run_campaign(cfg_path, out, workers=1, resume=True)
    assert resumed["resumed_tasks"] == 36
    assert resumed["executed_this_run"] == 0
    assert resumed["matched_count"] == 36


def test_campaign_and_report_cli_end_to_end(tmp_path):
    cfg_path = _write_sample_config(tmp_path)
    out = tmp_path / "cli_run"
    with patch.object(
        sys,
        "argv",
        ["rift", "campaign", "--config", str(cfg_path), "--output", str(out)],
    ):
        assert cli.main() == 0

    md_path = tmp_path / "rendered.md"
    with patch.object(
        sys,
        "argv",
        [
            "rift",
            "report",
            "--input",
            str(out / "summary.json"),
            "--format",
            "markdown",
            "--output",
            str(md_path),
        ],
    ):
        assert cli.main() == 0

    rendered = md_path.read_text(encoding="utf-8")
    assert "# RIFT-Bench Campaign Report: `unit-smoke-campaign`" in rendered
    assert "| Cohort |" in rendered
    assert "RIFT-Bench Report: PASS" in format_report(
        {"status": "PASS", "reason": "ok"}, fmt="text"
    )
