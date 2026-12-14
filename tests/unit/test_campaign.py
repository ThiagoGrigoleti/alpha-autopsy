"""Unit, CLI, and adversarial integrity tests for the local campaign runner (M3.5 / M4.1)."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest

from rift import cli
from rift.campaign import (
    CampaignIntegrityError,
    CampaignResumeError,
    _checkpoint_record_sha256,
    compute_code_identity,
    format_report,
    run_campaign,
    verify_campaign_artifacts,
)
from rift.scenarios import generate_qualified_run

ROOT = Path(__file__).resolve().parents[2]


def _write_sample_config(tmp_path: Path, *, seed_base: int = 10200) -> Path:
    cfg = {
        "schema_version": 1,
        "name": "unit-smoke-campaign",
        "seed_namespace": "development",
        "enforce_disjoint_seeds": True,
        "adapter_capability_filter": {
            "required_checkpoint_fields": ["realized_gross", "realized_net"],
            "requires_partial_fills": True,
        },
        "cohorts": [
            {
                "name": "clean_dev",
                "type": "generated_clean",
                "seed_start": seed_base,
                "seed_end": seed_base + 9,
                "count": 10,
            },
            {
                "name": "mut_dev",
                "type": "generated_mutated",
                "seed_start": seed_base + 100,
                "seed_end": seed_base + 50_000,
                "count": 15,
                "minimize": True,
            },
            {
                "name": "mr_dev",
                "type": "generated_metamorphic",
                "seed_start": seed_base + 60_000,
                "seed_end": seed_base + 70_000,
                "count": 14,
                "relations": [
                    "affine_time",
                    "qty_fee_scale",
                    "sign_reflection",
                    "fill_splitting",
                    "fee_repartition",
                    "multiplier_fee_scale",
                    "rejected_order_insert",
                ],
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


def _write_capture_campaign(tmp_path: Path) -> tuple[Path, Path, dict]:
    clean_run = generate_qualified_run(10_555)
    cap_path = tmp_path / "trace.json"
    cap_payload = {
        "schema_version": 1,
        "engine": "synthetic",
        "version": "1.0",
        "runs": {"s1": clean_run},
    }
    cap_path.write_text(json.dumps(cap_payload), encoding="utf-8")
    cfg = {
        "schema_version": 1,
        "name": "capture-integrity-test",
        "cohorts": [
            {
                "name": "c1",
                "type": "capture_file",
                "path": "trace.json",
                "expected_scenarios": {"s1": "PASS"},
            }
        ],
    }
    cfg_path = tmp_path / "campaign.json"
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg_path, cap_path, cap_payload


def test_campaign_runner_executes_deduplicates_and_resumes(tmp_path):
    cfg_path = _write_sample_config(tmp_path)
    out = tmp_path / "run_out"

    summary = run_campaign(cfg_path, out, workers=2, resume=False)
    assert summary["total_tasks"] == 41
    assert summary["matched_count"] == 41
    assert summary["failure_count"] == 0
    assert summary["incorrect_conclusive_verdicts"] == 0
    assert summary["eligible_engines"] == ["backtrader", "nautilustrader"]
    assert summary["counterexample_reduction"]["count"] > 0

    # Verify manifest SHA-256 hashes and independent artifact verifier
    manifest = json.loads((out / "manifest.json").read_bytes())
    assert "checkpoint.jsonl" in manifest["outputs"]
    assert "campaign_state.json" in manifest["outputs"]
    for name, digest in manifest["outputs"].items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    audit = verify_campaign_artifacts(out)
    assert audit["valid"] is True, audit

    # Refuses to overwrite without --resume
    with pytest.raises(FileExistsError):
        run_campaign(cfg_path, out, workers=1, resume=False)

    # Resume skips all 41 already-checkpointed tasks
    resumed = run_campaign(cfg_path, out, workers=1, resume=True)
    assert resumed["resumed_tasks"] == 41
    assert resumed["executed_this_run"] == 0
    assert resumed["matched_count"] == 41
    assert resumed["canonical_results_sha256"] == summary["canonical_results_sha256"]


def test_campaign_determinism_across_worker_counts(tmp_path):
    cfg_path = _write_sample_config(tmp_path)
    out_w1 = tmp_path / "w1"
    out_w4 = tmp_path / "w4"
    s1 = run_campaign(cfg_path, out_w1, workers=1, resume=False)
    s4 = run_campaign(cfg_path, out_w4, workers=4, resume=False)
    assert s1["canonical_results_sha256"] == s4["canonical_results_sha256"]
    assert (out_w1 / "failures.jsonl").read_bytes() == (
        out_w4 / "failures.jsonl"
    ).read_bytes()
    assert verify_campaign_artifacts(out_w1)["valid"] is True
    assert verify_campaign_artifacts(out_w4)["valid"] is True


def test_resume_rejects_modified_input_capture_file(tmp_path):
    """M4-AUD-01 regression: mutating trace.json must reject stale resume even if config is unchanged."""
    cfg_path, cap_path, cap_payload = _write_capture_campaign(tmp_path)
    out = tmp_path / "out"
    s1 = run_campaign(cfg_path, out, workers=1, resume=False)
    assert s1["verdict_distribution"] == {"PASS": 1}

    # Mutate trace.json on disk without touching campaign.json
    mutated = deepcopy(cap_payload)
    for rec in mutated["runs"]["s1"]["records"]:
        if rec["kind"] == "checkpoint":
            rec["actual"]["position"] = "999999"
            break
    cap_path.write_text(json.dumps(mutated), encoding="utf-8")

    with pytest.raises(CampaignResumeError, match="task_fingerprint"):
        run_campaign(cfg_path, out, workers=1, resume=True)


def test_resume_rejects_changed_config_expected_verdict_and_code_identity(tmp_path):
    cfg_path, _, _ = _write_capture_campaign(tmp_path)
    out = tmp_path / "out"
    run_campaign(cfg_path, out, workers=1, resume=False)

    # 1. Change expected verdict in config -> rejected
    cfg_data = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg_data["cohorts"][0]["expected_scenarios"]["s1"] = "FAIL"
    cfg_path.write_text(json.dumps(cfg_data), encoding="utf-8")
    with pytest.raises(CampaignResumeError, match="config_sha256"):
        run_campaign(cfg_path, out, workers=1, resume=True)

    # Restore original config
    cfg_data["cohorts"][0]["expected_scenarios"]["s1"] = "PASS"
    cfg_path.write_text(json.dumps(cfg_data, indent=2), encoding="utf-8")

    # 2. Simulate verifier/implementation source change with identical package version -> rejected
    orig_code = compute_code_identity()
    fake_code = {
        **orig_code,
        "implementation_sha256": "0" * 64,
        "verifier_sha256": "f" * 64,
    }
    out2 = tmp_path / "out2"
    run_campaign(cfg_path, out2, workers=1, resume=False)
    with (
        patch("rift.campaign.compute_code_identity", return_value=fake_code),
        pytest.raises(CampaignResumeError, match="implementation_sha256"),
    ):
        run_campaign(cfg_path, out2, workers=1, resume=True)

    # 3. Simulate Python interpreter version change -> rejected
    fake_py = {**orig_code, "python_version": "3.99.0"}
    with (
        patch("rift.campaign.compute_code_identity", return_value=fake_py),
        pytest.raises(CampaignResumeError, match="python_version"),
    ):
        run_campaign(cfg_path, out2, workers=1, resume=True)


def test_crash_consistent_interrupted_run_and_truncated_jsonl_recovery(tmp_path):
    cfg_path = _write_sample_config(tmp_path)
    out_fresh = tmp_path / "fresh"
    s_fresh = run_campaign(cfg_path, out_fresh, workers=1, resume=False)

    # Simulate an interrupted run: copy first 12 checkpoint lines + append a half-written truncated tail
    out_crash = tmp_path / "crashed"
    out_crash.mkdir()
    (out_crash / "campaign_state.json").write_bytes(
        (out_fresh / "campaign_state.json").read_bytes()
    )
    all_lines = (
        (out_fresh / "checkpoint.jsonl").read_text(encoding="utf-8").splitlines()
    )
    partial_with_trunc = "\n".join(all_lines[:12]) + '\n{"task_id":"broken_trunc'
    (out_crash / "checkpoint.jsonl").write_text(partial_with_trunc, encoding="utf-8")

    s_resumed = run_campaign(cfg_path, out_crash, workers=2, resume=True)
    assert s_resumed["resumed_tasks"] == 12
    assert s_resumed["executed_this_run"] == 41 - 12
    assert s_resumed["runtime_metrics"]["recovered_truncated_lines"] == 1
    assert s_resumed["canonical_results_sha256"] == s_fresh["canonical_results_sha256"]
    assert verify_campaign_artifacts(out_crash)["valid"] is True


def test_corrupted_nonfinal_or_tampered_checkpoint_rejected(tmp_path):
    cfg_path = _write_sample_config(tmp_path)
    out = tmp_path / "out"
    run_campaign(cfg_path, out, workers=1, resume=False)

    ckpt_path = out / "checkpoint.jsonl"
    lines = ckpt_path.read_text(encoding="utf-8").splitlines()

    # 1. Tamper with observed_status in line 0 without updating record_sha256
    tampered = list(lines)
    rec0 = json.loads(tampered[0])
    rec0["observed_status"] = "FAIL"
    tampered[0] = json.dumps(rec0, sort_keys=True)
    ckpt_path.write_text("\n".join(tampered) + "\n", encoding="utf-8")
    with pytest.raises(CampaignIntegrityError, match="checksum mismatch"):
        run_campaign(cfg_path, out, workers=1, resume=True)

    # 2. Corrupt non-final JSON line
    bad_json = list(lines)
    bad_json[1] = "{not valid json"
    ckpt_path.write_text("\n".join(bad_json) + "\n", encoding="utf-8")
    with pytest.raises(CampaignIntegrityError, match="Corrupted non-final"):
        run_campaign(cfg_path, out, workers=1, resume=True)

    # 3. Conflicting duplicate checkpoint records for same task_id
    dup_conflict = list(lines)
    rec_dup = json.loads(dup_conflict[0])
    rec_dup["observed_status"] = "FAIL"
    rec_dup["matched"] = False
    rec_dup["record_sha256"] = _checkpoint_record_sha256(rec_dup)
    dup_conflict.append(json.dumps(rec_dup, sort_keys=True))
    ckpt_path.write_text("\n".join(dup_conflict) + "\n", encoding="utf-8")
    with pytest.raises(CampaignIntegrityError, match="Conflicting duplicate"):
        run_campaign(cfg_path, out, workers=1, resume=True)


def test_duplicate_task_ids_and_overlapping_seed_ranges_rejected(tmp_path):
    # 1. Duplicate task_id across identical cohort names
    dup_cfg = {
        "schema_version": 1,
        "name": "dup-task-test",
        "cohorts": [
            {
                "name": "same",
                "type": "generated_clean",
                "seed_start": 10000,
                "count": 2,
            },
            {
                "name": "same",
                "type": "generated_clean",
                "seed_start": 10001,
                "count": 2,
            },
        ],
    }
    dup_path = tmp_path / "dup.json"
    dup_path.write_text(json.dumps(dup_cfg), encoding="utf-8")
    with pytest.raises(CampaignIntegrityError, match="Duplicate task_id"):
        run_campaign(dup_path, tmp_path / "out_dup")

    # 2. Overlapping seed ranges when enforce_disjoint_seeds=True
    overlap_cfg = {
        "schema_version": 1,
        "name": "overlap-seed-test",
        "enforce_disjoint_seeds": True,
        "cohorts": [
            {
                "name": "c1",
                "type": "generated_clean",
                "seed_start": 10000,
                "seed_end": 10050,
                "count": 5,
            },
            {
                "name": "c2",
                "type": "generated_clean",
                "seed_start": 10040,
                "seed_end": 10090,
                "count": 5,
            },
        ],
    }
    ov_path = tmp_path / "ov.json"
    ov_path.write_text(json.dumps(overlap_cfg), encoding="utf-8")
    with pytest.raises(CampaignIntegrityError, match="Overlapping seed ranges"):
        run_campaign(ov_path, tmp_path / "out_ov")


def test_strict_seed_bounds_never_escape_partition(tmp_path):
    cfg = {
        "schema_version": 1,
        "name": "strict-bounds-test",
        "enforce_disjoint_seeds": True,
        "cohorts": [
            {
                "name": "bounded_mut",
                "type": "generated_mutated",
                "seed_start": 11000,
                "seed_end": 11004,
                "count": 5,
                "mutation_ids": ["MUT-FILL-AFTER-CANCEL"],
                "retry_stride": 1009,
            }
        ],
    }
    cfg_path = tmp_path / "bounded.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "out_bounded"
    run_campaign(cfg_path, out, workers=1, resume=False)
    for line in (out / "checkpoint.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if "used_seed" in row:
            assert 11000 <= row["used_seed"] <= 11004


def test_explicit_timeout_and_operational_error_handling(tmp_path):
    cfg = {
        "schema_version": 1,
        "name": "timeout-error-test",
        "cohorts": [
            {"name": "c1", "type": "generated_clean", "seed_start": 12000, "count": 2},
        ],
    }
    cfg_path = tmp_path / "to.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    # 1. Operational exception produces ERROR, never incorrect conclusive PASS/FAIL
    with patch("rift.campaign.verify_run", side_effect=RuntimeError("boom")):
        s_err = run_campaign(cfg_path, tmp_path / "out_err", workers=1)
    assert s_err["operational_error_count"] == 2
    assert s_err["incorrect_conclusive_verdicts"] == 0
    assert s_err["verdict_distribution"] == {"ERROR": 2}

    # 2. Enforced task timeout produces TIMEOUT, never incorrect conclusive verdict
    def slow_verify(run):
        time.sleep(0.15)
        return {"status": "PASS", "reason": "late"}

    with patch("rift.campaign.verify_run", side_effect=slow_verify):
        s_to = run_campaign(
            cfg_path, tmp_path / "out_to", workers=1, task_timeout_sec=0.05
        )
    assert s_to["timeout_count"] == 2
    assert s_to["incorrect_conclusive_verdicts"] == 0
    assert s_to["verdict_distribution"] == {"TIMEOUT": 2}

    with patch("rift.campaign.verify_run", side_effect=slow_verify):
        s_to_w2 = run_campaign(
            cfg_path, tmp_path / "out_to_w2", workers=2, task_timeout_sec=0.05
        )
    assert s_to_w2["timeout_count"] == 2
    assert s_to_w2["incorrect_conclusive_verdicts"] == 0


def test_identical_duplicate_checkpoint_lines_deduplicated_safely(tmp_path):
    cfg_path, _, _ = _write_capture_campaign(tmp_path)
    out = tmp_path / "out_dup_ok"
    s1 = run_campaign(cfg_path, out, workers=1, resume=False)
    ckpt = out / "checkpoint.jsonl"
    line0 = ckpt.read_text(encoding="utf-8").strip()
    ckpt.write_text(f"{line0}\n{line0}\n", encoding="utf-8")

    s2 = run_campaign(cfg_path, out, workers=1, resume=True)
    assert s2["resumed_tasks"] == 1
    assert s2["runtime_metrics"]["deduplicated_checkpoint_lines"] == 1
    assert s2["canonical_results_sha256"] == s1["canonical_results_sha256"]
    assert verify_campaign_artifacts(out)["valid"] is True


def test_verify_campaign_artifacts_detects_tampering(tmp_path):
    cfg_path, _, _ = _write_capture_campaign(tmp_path)
    out = tmp_path / "out"
    run_campaign(cfg_path, out, workers=1, resume=False)
    assert verify_campaign_artifacts(out)["valid"] is True

    # Tamper with deduplicated artifact file
    art_file = next((out / "artifacts").rglob("*.json"))
    art_file.write_text('{"tampered": true}\n', encoding="utf-8")
    audit = verify_campaign_artifacts(out)
    assert audit["valid"] is False
    assert any("Artifact integrity mismatch" in e for e in audit["errors"])


def test_campaign_report_and_verify_artifacts_cli_end_to_end(tmp_path):
    cfg_path = _write_sample_config(tmp_path)
    out = tmp_path / "cli_run"
    with patch.object(
        sys,
        "argv",
        ["rift", "campaign", "--config", str(cfg_path), "--output", str(out)],
    ):
        assert cli.main() == 0

    with patch.object(
        sys,
        "argv",
        ["rift", "verify-artifacts", "--dir", str(out)],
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


def test_enforce_disjoint_seeds_auto_widens_retry_stride_above_count(tmp_path):
    """Regression test for M4.8 Rev 1 finding: retry_stride >= count prevents within-cohort collisions."""
    from rift.campaign import compute_code_identity, expand_campaign_tasks

    cfg = {
        "schema_version": 1,
        "campaign_name": "wide-cohort-stride-check",
        "enforce_disjoint_seeds": True,
        "cohorts": [
            {
                "name": "large_mut",
                "type": "generated_mutated",
                "seed_start": 6000000,
                "seed_end": 6099999,
                "count": 1050,
                "mutation_ids": ["MUT-FILL-AFTER-CANCEL", "MUT-FILL-AFTER-REJECT"],
            },
            {
                "name": "large_meta",
                "type": "generated_metamorphic",
                "seed_start": 6100000,
                "seed_end": 6199999,
                "count": 1050,
                "relations": ["affine_time"],
            },
        ],
    }
    tasks = expand_campaign_tasks(cfg, tmp_path, code_identity=compute_code_identity())
    for t in tasks:
        assert t["retry_stride"] >= 1050
    # Verify pairwise disjointness of residue classes across first 5 retry offsets
    all_candidates: set[int] = set()
    for t in tasks:
        for offset in range(5):
            cand = t["seed"] + offset * t["retry_stride"]
            assert cand not in all_candidates
            all_candidates.add(cand)


def test_enforce_disjoint_seeds_rejects_too_small_explicit_retry_stride(tmp_path):
    from rift.campaign import compute_code_identity, expand_campaign_tasks

    cfg = {
        "schema_version": 1,
        "campaign_name": "bad-explicit-stride",
        "enforce_disjoint_seeds": True,
        "cohorts": [
            {
                "name": "mut",
                "type": "generated_mutated",
                "seed_start": 6000000,
                "seed_end": 6099999,
                "count": 150,
                "retry_stride": 100,
                "mutation_ids": ["MUT-DUP-FILL"],
            }
        ],
    }
    with pytest.raises(CampaignIntegrityError, match="retry_stride"):
        expand_campaign_tasks(cfg, tmp_path, code_identity=compute_code_identity())
