"""M4.8 Second-generation frozen evaluation suite (separate generation + blind evaluation).

Executes:
1. Subprocess A (Generator): generates 1,000 independent OOD clean controls (5_100_000..5_100_999)
   and 1,000 subtle realistic faults (5_200_000..5_200_999) using `gen2_ood_generator.py`
   (grounded in the Epoch-Conservation 3rd oracle), writing UNLABELED Capture v1 JSON fixtures
   plus a separate sealed `expected_labels.json` and SHA-256 fixture/seed manifests.
2. Subprocess B (Blind Evaluator): verifies ONLY the unlabeled Capture v1 JSON fixtures
   (zero access to `expected_labels.json`) via `verify_capture`, writing blind verdicts.
3. Scoring & Statistical Intervals: compares blind verdicts against `expected_labels.json`,
   computes exact Wilson 95% confidence intervals, and audits 0 seed collisions / 0 partition escapes.
4. Campaign Execution (2 fresh processes, workers=1 vs workers=4, plus crash-resume test):
   executes `benchmark/frozen_eval_m4_gen2.json` (4,450 tasks across strictly disjoint
   100,000-wide partitions in 5_000_000..5_699_999), verifying `verify_campaign_artifacts` and
   exact `canonical_results_sha256` match across processes, workers, and crash-resume.
5. Held-out v2 Minimization (5_700_000..5_700_104, 105 noisy traces, mode='discrepancy').
6. Triple-oracle cross-check on the 1,000 OOD clean controls.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmark.gen2_ood_generator import (
    SUBTLE_FAULT_IDS,
    generate_ood_clean_run,
    generate_subtle_fault_run,
)
from rift.campaign import compute_code_identity, run_campaign, verify_campaign_artifacts
from rift.conformance import verify_capture, verify_run
from rift.minimizer import extract_signature, minimize_run
from rift.mutations import MUTATION_BY_ID
from rift.scenarios import ScenarioConfig, generate_qualified_run, wrap_capture
from tests.reference.reference_oracle import evaluate_run


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _wilson_95_ci(successes: int, total: int) -> dict[str, float]:
    """Compute Wilson 95% confidence interval for a binomial proportion (z = 1.959964)."""
    if total == 0:
        return {"rate": 0.0, "ci95_low": 0.0, "ci95_high": 1.0}
    z = 1.959963984540054
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return {
        "rate": round(p, 6),
        "ci95_low": round(max(0.0, center - half), 6),
        "ci95_high": round(min(1.0, center + half), 6),
    }


def _phase_generate(fixtures_dir: Path, *, seed_base: int = 5_000_000) -> None:
    """Subprocess A: generate frozen unlabeled Capture v1 fixtures + sealed labels."""
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    ood_runs: dict[str, Any] = {}
    subtle_runs: dict[str, Any] = {}
    labels: dict[str, dict[str, str]] = {"ood_clean": {}, "subtle_faults": {}}
    consumed_seeds: list[dict[str, Any]] = []

    ood_start = seed_base + 100_000
    subtle_start = seed_base + 200_000
    for i in range(1000):
        seed = ood_start + i
        sname = f"ood_clean_{seed}"
        ood_runs[sname] = generate_ood_clean_run(seed)
        labels["ood_clean"][sname] = "PASS"
        consumed_seeds.append({"cohort": "gen2_ood_independent_clean", "seed": seed})

    for i in range(1000):
        seed = subtle_start + i
        fid = SUBTLE_FAULT_IDS[i % len(SUBTLE_FAULT_IDS)]
        sname = f"subtle_{seed}_{fid}"
        run, exp = generate_subtle_fault_run(seed, fid)
        subtle_runs[sname] = run
        labels["subtle_faults"][sname] = exp
        consumed_seeds.append(
            {"cohort": "gen2_subtle_realistic_faults", "seed": seed, "fault_id": fid}
        )

    ood_bytes = wrap_capture(
        ood_runs, engine="ood-epoch-generator", version="2.0", seed=ood_start
    )
    subtle_bytes = wrap_capture(
        subtle_runs, engine="ood-subtle-generator", version="2.0", seed=subtle_start
    )

    (fixtures_dir / "unlabeled_ood_clean.json").write_bytes(ood_bytes)
    (fixtures_dir / "unlabeled_subtle_faults.json").write_bytes(subtle_bytes)
    labels_bytes = (json.dumps(labels, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (fixtures_dir / "sealed_expected_labels.json").write_bytes(labels_bytes)
    seeds_bytes = (json.dumps(consumed_seeds, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    (fixtures_dir / "ood_consumed_seeds.json").write_bytes(seeds_bytes)

    manifest = {
        "unlabeled_ood_clean.json": _sha256(ood_bytes),
        "unlabeled_subtle_faults.json": _sha256(subtle_bytes),
        "sealed_expected_labels.json": _sha256(labels_bytes),
        "ood_consumed_seeds.json": _sha256(seeds_bytes),
    }
    (fixtures_dir / "fixtures_manifest.json").write_bytes(
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )


def _phase_blind_eval(fixtures_dir: Path, blind_out: Path) -> None:
    """Subprocess B: blind verifier reading ONLY unlabeled Capture v1 JSON files."""
    ood_raw = (fixtures_dir / "unlabeled_ood_clean.json").read_bytes()
    subtle_raw = (fixtures_dir / "unlabeled_subtle_faults.json").read_bytes()

    ood_rep = verify_capture(ood_raw)
    subtle_rep = verify_capture(subtle_raw)

    # Also cross-check reference oracle independently on the unlabeled OOD clean runs
    ood_obj = json.loads(ood_raw.decode("utf-8"))
    dual_agree = 0
    for sname, run in ood_obj["runs"].items():
        ref = evaluate_run(run)
        prod = ood_rep["scenarios"][sname]
        if prod["status"] == ref["status"] and prod.get("snapshots") == ref.get(
            "snapshots"
        ):
            dual_agree += 1

    out = {
        "ood_clean_trace_sha256": ood_rep["trace_sha256"],
        "subtle_faults_trace_sha256": subtle_rep["trace_sha256"],
        "ood_dual_oracle_agreed": dual_agree,
        "ood_clean_predictions": {
            k: {"status": v["status"], "reason": v["reason"]}
            for k, v in sorted(ood_rep["scenarios"].items())
        },
        "subtle_faults_predictions": {
            k: {
                "status": v["status"],
                "reason": v["reason"],
                "finding_count": len(v.get("findings") or []),
            }
            for k, v in sorted(subtle_rep["scenarios"].items())
        },
    }
    blind_out.write_bytes(
        (json.dumps(out, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )


def _run_self(args_list: list[str]) -> None:
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8")
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), *args_list],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=300,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Subprocess {args_list} failed:\n{proc.stdout}\n{proc.stderr}"
        )


def _heldout_v2_minimization(
    seed_start: int = 5_700_000, seed_end: int = 5_799_999
) -> dict[str, Any]:
    fail_muts = sorted(
        m.mutation_id for m in MUTATION_BY_ID.values() if m.expected_verdict == "FAIL"
    )
    cfg = ScenarioConfig(
        min_orders=12, max_orders=16, min_checkpoints=3, max_checkpoints=4
    )
    ratios: list[float] = []
    evals: list[int] = []
    preserved = 0
    reduced = 0
    used_seeds: list[int] = []

    for idx, mid in enumerate(fail_muts):
        spec = MUTATION_BY_ID[mid]
        for rep in range(5):
            base_seed = seed_start + idx * 5 + rep
            mutated = None
            chosen_seed = None
            for off in range(40):
                cand_seed = base_seed + off * 1013
                if cand_seed > seed_end:
                    break
                cand = spec.apply(generate_qualified_run(cand_seed, cfg))
                if cand is not None:
                    mutated = cand
                    chosen_seed = cand_seed
                    break
            if mutated is None or chosen_seed is None:
                continue
            used_seeds.append(chosen_seed)
            orig_sig = extract_signature(verify_run(mutated), mode="discrepancy")
            res = minimize_run(mutated, max_evals=1000, mode="discrepancy")
            recheck_sig = extract_signature(
                verify_run(res["reduced_run"]), mode="discrepancy"
            )
            if recheck_sig == orig_sig and recheck_sig["status"] == "FAIL":
                preserved += 1
            if res["minimized"]:
                reduced += 1
            ratios.append(res["reduction_ratio"])
            evals.append(res["verifier_evaluations"])

    return {
        "seed_bounds": [seed_start, seed_end],
        "used_seed_min": min(used_seeds),
        "used_seed_max": max(used_seeds),
        "unique_used_seeds": len(set(used_seeds)),
        "all_within_bounds": all(seed_start <= s <= seed_end for s in used_seeds),
        "total_cases": len(ratios),
        "v2_discrepancy_signature_preserved": preserved,
        "cases_reduced": reduced,
        "mean_reduction_ratio": round(sum(ratios) / len(ratios), 6),
        "median_reduction_ratio": round(sorted(ratios)[len(ratios) // 2], 6),
        "mean_oracle_evals": round(sum(evals) / len(evals), 2),
    }


def _audit_consumed_seeds(
    ckpt_path: Path,
    ood_seeds_path: Path,
    min_info: dict[str, Any],
    *,
    seed_base: int = 5_000_000,
) -> dict[str, Any]:
    rows = [
        json.loads(line)
        for line in ckpt_path.read_text("utf-8").splitlines()
        if line.strip()
    ]
    all_used: list[tuple[int, str]] = []
    for r in rows:
        if "used_seed" in r:
            all_used.append((int(r["used_seed"]), r["cohort"]))
    for item in json.loads(ood_seeds_path.read_text("utf-8")):
        all_used.append((int(item["seed"]), item["cohort"]))

    counts = Counter(s for s, _ in all_used)
    collisions = {s: c for s, c in counts.items() if c > 1}
    out_of_partition = [
        s for s, _ in all_used if not (seed_base <= s <= seed_base + 999_999)
    ]
    return {
        "total_consumed_seeds": len(all_used),
        "unique_consumed_seeds": len(counts),
        "collision_count": len(collisions),
        "escaped_partition_count": len(out_of_partition),
        "min_seed": min(counts),
        "max_seed": max(counts),
        "minimization_within_bounds": min_info["all_within_bounds"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("full", "generate", "blind_eval"), default="full"
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--config", type=Path, default=ROOT / "benchmark/frozen_eval_m4_gen2.json"
    )
    parser.add_argument("--seed-base", type=int, default=5_000_000)
    args = parser.parse_args(argv)

    if args.mode == "generate":
        _phase_generate(args.output, seed_base=args.seed_base)
        return 0
    if args.mode == "blind_eval":
        _phase_blind_eval(
            args.output / "fixtures", args.output / "blind_predictions.json"
        )
        return 0

    args.output.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    # 1. Separate Process A: generate frozen unlabeled OOD + subtle-fault fixtures
    print(
        "=== 1. Subprocess A: Generating Frozen Unlabeled OOD & Subtle-Fault Fixtures (N=2,000) ==="
    )
    _run_self(
        [
            "--mode",
            "generate",
            "--output",
            str(args.output / "fixtures"),
            "--seed-base",
            str(args.seed_base),
        ]
    )

    # 2. Separate Process B: blind evaluation (never reads sealed_expected_labels.json)
    print("=== 2. Subprocess B: Blind Verification of Unlabeled Fixtures ===")
    _run_self(["--mode", "blind_eval", "--output", str(args.output)])

    # Score blind predictions against sealed labels
    labels = json.loads(
        (args.output / "fixtures/sealed_expected_labels.json").read_text("utf-8")
    )
    preds = json.loads((args.output / "blind_predictions.json").read_text("utf-8"))
    ood_ok = sum(
        1
        for k, exp in labels["ood_clean"].items()
        if preds["ood_clean_predictions"][k]["status"] == exp
    )
    subtle_ok = sum(
        1
        for k, exp in labels["subtle_faults"].items()
        if preds["subtle_faults_predictions"][k]["status"] == exp
    )
    per_subtle: dict[str, dict[str, int]] = {}
    for k, exp in labels["subtle_faults"].items():
        fid = k.split("_", 2)[2]
        bucket = per_subtle.setdefault(fid, {"total": 0, "matched": 0})
        bucket["total"] += 1
        if preds["subtle_faults_predictions"][k]["status"] == exp:
            bucket["matched"] += 1
    blind_incorrect_conclusive = sum(
        1
        for k, exp in labels["ood_clean"].items()
        if preds["ood_clean_predictions"][k]["status"] != exp
        and preds["ood_clean_predictions"][k]["status"] in {"PASS", "FAIL"}
    ) + sum(
        1
        for k, exp in labels["subtle_faults"].items()
        if preds["subtle_faults_predictions"][k]["status"] != exp
        and preds["subtle_faults_predictions"][k]["status"] in {"PASS", "FAIL"}
    )

    # 3. Frozen Gen-2 Campaign: workers=1 vs workers=4 + crash-consistent resume check
    print(
        "=== 3. Executing Frozen Gen-2 Campaign (N=4,450): w=1, w=4, and Crash-Resume ==="
    )
    out_w1 = args.output / "campaign_w1"
    out_w4 = args.output / "campaign_w4"
    s_w1 = run_campaign(args.config, out_w1, workers=1, resume=False)
    s_w4 = run_campaign(args.config, out_w4, workers=4, resume=False)
    art_w1 = verify_campaign_artifacts(out_w1)
    art_w4 = verify_campaign_artifacts(out_w4)

    # Crash-resume test: copy first 500 checkpoint lines + truncated tail, then resume with w=2
    out_crash = args.output / "campaign_crash_resume"
    out_crash.mkdir(parents=True, exist_ok=True)
    (out_crash / "campaign_state.json").write_bytes(
        (out_w1 / "campaign_state.json").read_bytes()
    )
    lines = (out_w1 / "checkpoint.jsonl").read_text("utf-8").splitlines()
    (out_crash / "checkpoint.jsonl").write_text(
        "\n".join(lines[:500]) + '\n{"task_id":"torn', encoding="utf-8"
    )
    s_crash = run_campaign(args.config, out_crash, workers=2, resume=True)
    art_crash = verify_campaign_artifacts(out_crash)

    # 4. Held-out v2 minimization (N=105, seeds seed_base+700_000..seed_base+799_999)
    print("=== 4. Held-Out v2 Discrepancy Minimization (N=105) ===")
    min_eval = _heldout_v2_minimization(
        seed_start=args.seed_base + 700_000,
        seed_end=args.seed_base + 799_999,
    )

    # 5. Complete consumed-seed & zero-collision audit
    seed_audit = _audit_consumed_seeds(
        out_w1 / "checkpoint.jsonl",
        args.output / "fixtures/ood_consumed_seeds.json",
        min_eval,
        seed_base=args.seed_base,
    )

    total_tasks_all = (
        s_w1["total_tasks"] + len(labels["ood_clean"]) + len(labels["subtle_faults"])
    )
    total_matched_all = s_w1["matched_count"] + ood_ok + subtle_ok
    total_inc_concl = s_w1["incorrect_conclusive_verdicts"] + blind_incorrect_conclusive

    gates = {
        "G1_clean_controls_gen2": s_w1["cohorts"]["gen2_clean_controls"]["matched"]
        == 2000,
        "G2_independent_ood_clean": ood_ok == 1000
        and preds["ood_dual_oracle_agreed"] == 1000,
        "G3_subtle_realistic_faults": subtle_ok == 1000,
        "G4_fail_mutations_21ops": s_w1["cohorts"]["gen2_fail_mutations"]["matched"]
        == 1050,
        "G5_abstentions_and_incomparable": (
            s_w1["cohorts"]["gen2_inconclusive_abstentions"]["matched"] == 450
            and s_w1["cohorts"]["gen2_incomparable_semantics"]["matched"] == 250
        ),
        "G6_metamorphic_all7_relational": s_w1["cohorts"]["gen2_metamorphic_all7"][
            "matched"
        ]
        == 700,
        "G7_zero_incorrect_conclusive": total_inc_concl == 0,
        "G8_zero_seed_collisions_and_escapes": (
            seed_audit["collision_count"] == 0
            and seed_audit["escaped_partition_count"] == 0
            and seed_audit["minimization_within_bounds"]
        ),
        "G9_determinism_w1_w4_crash_resume": (
            s_w1["canonical_results_sha256"]
            == s_w4["canonical_results_sha256"]
            == s_crash["canonical_results_sha256"]
            and s_crash["runtime_metrics"]["recovered_truncated_lines"] == 1
            and art_w1["valid"]
            and art_w4["valid"]
            and art_crash["valid"]
        ),
        "G10_heldout_v2_minimization": min_eval["v2_discrepancy_signature_preserved"]
        == min_eval["total_cases"]
        == 105,
    }

    bundle = {
        "protocol": "docs/research/EVALUATION_PROTOCOL_M4_GEN2.md",
        "code_identity": compute_code_identity(),
        "config_sha256": s_w1["config_sha256"],
        "fixtures_manifest": json.loads(
            (args.output / "fixtures/fixtures_manifest.json").read_text("utf-8")
        ),
        "total_evaluated_tasks": total_tasks_all,
        "total_matched": total_matched_all,
        "total_incorrect_conclusive": total_inc_concl,
        "empirical_wilson_95_ci": {
            "overall_match_rate": _wilson_95_ci(total_matched_all, total_tasks_all),
            "overall_incorrect_conclusive_rate": _wilson_95_ci(
                total_inc_concl, total_tasks_all
            ),
            "ood_clean_acceptance": _wilson_95_ci(ood_ok, 1000),
            "subtle_fault_detection": _wilson_95_ci(subtle_ok, 1000),
        },
        "blind_ood_evaluation": {
            "ood_clean_matched": ood_ok,
            "ood_clean_total": 1000,
            "ood_dual_oracle_agreed": preds["ood_dual_oracle_agreed"],
            "subtle_faults_matched": subtle_ok,
            "subtle_faults_total": 1000,
            "per_subtle_fault": per_subtle,
            "incorrect_conclusive": blind_incorrect_conclusive,
        },
        "campaign_summary_w1": s_w1,
        "determinism_and_crash_resume": {
            "w1_canonical_sha256": s_w1["canonical_results_sha256"],
            "w4_canonical_sha256": s_w4["canonical_results_sha256"],
            "crash_resume_canonical_sha256": s_crash["canonical_results_sha256"],
            "crash_recovered_truncated_lines": s_crash["runtime_metrics"][
                "recovered_truncated_lines"
            ],
            "artifacts_valid": {
                "w1": art_w1["valid"],
                "w4": art_w4["valid"],
                "crash_resume": art_crash["valid"],
            },
        },
        "seed_hygiene_audit": seed_audit,
        "heldout_v2_minimization": min_eval,
        "quality_gates": gates,
        "all_gates_passed": all(gates.values()),
        "total_elapsed_sec": round(time.perf_counter() - t0, 3),
    }

    raw = (json.dumps(bundle, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (args.output / "gen2_evaluation_bundle.json").write_bytes(raw)
    (args.output / "manifest.json").write_bytes(
        (
            json.dumps(
                {
                    "gen2_evaluation_bundle.json": _sha256(raw),
                    "all_gates_passed": bundle["all_gates_passed"],
                },
                indent=2,
            )
            + "\n"
        ).encode("utf-8")
    )
    print(
        f"\nALL M4.8 GEN-2 GATES PASSED: {bundle['all_gates_passed']} ({total_matched_all}/{total_tasks_all}, {bundle['total_elapsed_sec']}s)"
    )
    print("Seed audit:", seed_audit)
    print("Wilson 95% CI:", bundle["empirical_wilson_95_ci"])
    return 0 if bundle["all_gates_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
