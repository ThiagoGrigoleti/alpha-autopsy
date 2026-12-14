"""Single-command local reproduction & artifact-integrity verifier for RIFT-Bench M4.

Zero third-party dependencies required for `--profile core` (runs purely on the
dependency-free core `rift-bench` package and Python stdlib).

Usage:
    # Fast scientific demonstration & reproducible private bundle (~15s):
    python benchmark/reproduce_m4.py --output ./m4-repro-bundle --profile core

    # Full reproduction including Gen-2 Rev 2 frozen evaluation (~90s):
    python benchmark/reproduce_m4.py --output ./m4-repro-bundle --profile full

    # Independent integrity verification of an existing bundle:
    python benchmark/reproduce_m4.py --verify ./m4-repro-bundle
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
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
from experiments.m4_formal.accounting_bmc import run_accounting_bmc
from experiments.m4_formal.lifecycle_bmc import (
    run_multi_order_interleaved_bmc,
    run_single_order_bmc,
)
from rift.campaign import (
    compute_code_identity,
    format_report,
    run_campaign,
    verify_campaign_artifacts,
)
from rift.conformance import verify_capture, verify_run
from rift.minimizer import minimize_capture
from rift.scenarios import wrap_capture


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _write_json(path: Path, obj: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return path


def _verify_bundle(bundle_dir: Path) -> dict[str, Any]:
    manifest_path = bundle_dir / "repro_manifest.json"
    if not manifest_path.is_file():
        return {"valid": False, "errors": [f"Missing {manifest_path.name}"]}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors: list[str] = []
    checked_files = 0
    for rel, expected_sha in sorted(manifest.get("artifacts", {}).items()):
        p = bundle_dir / rel
        if not p.is_file():
            errors.append(f"Missing artifact: {rel}")
            continue
        actual_sha = _sha256_file(p)
        checked_files += 1
        if actual_sha != expected_sha:
            errors.append(
                f"SHA-256 mismatch for {rel}: expected {expected_sha}, got {actual_sha}"
            )
    checked_campaigns = 0
    for rel_dir in manifest.get("campaign_dirs", []):
        cdir = bundle_dir / rel_dir
        audit = verify_campaign_artifacts(cdir)
        checked_campaigns += 1
        if not audit["valid"]:
            errors.append(f"Campaign dir {rel_dir} invalid: {audit['errors']}")
    return {
        "valid": not errors,
        "checked_files": checked_files,
        "checked_campaigns": checked_campaigns,
        "errors": errors,
    }


def _run_repro(out_dir: Path, profile: str) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    recorded_files: list[Path] = []
    campaign_dirs: list[str] = []

    # 1. M4.2 Bounded Formal Verification (Lifecycle + Accounting + Metamorphic)
    single_lc = run_single_order_bmc()
    multi_lc = run_multi_order_interleaved_bmc()
    acc_bmc = run_accounting_bmc()
    formal_summary = {
        "single_order_lifecycle": single_lc,
        "multi_order_interleaved_lifecycle": multi_lc,
        "accounting_and_metamorphic_bmc": acc_bmc,
        "all_zero_counterexamples": (
            single_lc["counterexamples"] == []
            and multi_lc["counterexamples"] == []
            and acc_bmc["counterexamples"] == []
        ),
    }
    recorded_files.append(_write_json(out_dir / "formal/m42_bmc.json", formal_summary))

    # 2. M4.3 Counterexample Minimization & Static HTML Demo
    ood_runs = {
        f"ood_clean_{i}": generate_ood_clean_run(7_000_000 + i) for i in range(5)
    }
    subtle_runs = {}
    for idx, fid in enumerate(SUBTLE_FAULT_IDS):
        run, _ = generate_subtle_fault_run(7_100_000 + idx, fid)
        subtle_runs[f"subtle_{fid}"] = run
    demo_capture = wrap_capture(
        {**ood_runs, **subtle_runs},
        engine="repro-demo",
        version="4.9",
        seed=7_000_000,
    )
    cap_path = out_dir / "demo/repro_capture.json"
    cap_path.parent.mkdir(parents=True, exist_ok=True)
    cap_path.write_bytes(demo_capture)
    recorded_files.append(cap_path)

    verify_rep = verify_capture(demo_capture)
    recorded_files.append(_write_json(out_dir / "demo/verify_report.json", verify_rep))
    verify_html_path = out_dir / "reports/verify_report.html"
    verify_html_path.parent.mkdir(parents=True, exist_ok=True)
    verify_html_path.write_text(format_report(verify_rep, fmt="html"), encoding="utf-8")
    recorded_files.append(verify_html_path)

    min_meta, reduced_bytes = minimize_capture(
        demo_capture, scenario="subtle_SUB-HFT316-PARTIAL-OMIT", mode="discrepancy"
    )
    recorded_files.append(_write_json(out_dir / "demo/minimized_meta.json", min_meta))
    red_path = out_dir / "demo/minimized_capture.json"
    red_path.write_bytes(reduced_bytes)
    recorded_files.append(red_path)
    min_html_path = out_dir / "reports/minimized_counterexample.html"
    min_html_path.write_text(format_report(min_meta, fmt="html"), encoding="utf-8")
    recorded_files.append(min_html_path)

    # 3. M4.6 AUD-02 Rational Bit-Length Fail-Safe Check
    from rift.conformance._oracle import DEFAULT_MAX_RATIONAL_BITS

    primes: list[int] = []
    cand = 101
    while len(primes) < 1500:
        if all(cand % d != 0 for d in range(2, int(cand**0.5) + 1)):
            primes.append(cand)
        cand += 1
    recs: list[dict[str, Any]] = []
    ts = 1
    for i, p in enumerate(primes):
        oid = f"p{i}"
        q = f"1/{p}"
        recs.append({"kind": "submit", "order": oid, "ts_ns": ts, "side": 1, "qty": q})
        recs.append(
            {
                "kind": "fill",
                "order": oid,
                "id": f"f{i}",
                "ts_ns": ts + 1,
                "event_ns": ts + 1,
                "side": 1,
                "qty": q,
                "price": "100",
                "fee": "0",
                "currency": "USD",
            }
        )
        ts += 2
    recs.append(
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": ts + 1,
            "actual": {
                "position": "0",
                "gross_flow": "0",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": {},
            },
        }
    )
    aud02_verdict = verify_run(
        {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": recs,
        }
    )
    aud02_summary = {
        "max_rational_bits_default": DEFAULT_MAX_RATIONAL_BITS,
        "status": aud02_verdict["status"],
        "resource_limit_exceeded": aud02_verdict.get("resource_limit_exceeded"),
        "reason": aud02_verdict["reason"],
    }
    recorded_files.append(
        _write_json(out_dir / "numerical/aud02_failsafe.json", aud02_summary)
    )

    # 4. M4.1 Crash-Consistent Campaign + Determinism + Static HTML Report
    camp_cfg = {
        "schema_version": 1,
        "name": "m4-repro-compact-campaign",
        "seed_namespace": "repro_demo_7200000_7299999",
        "enforce_disjoint_seeds": True,
        "task_timeout_sec": 30.0,
        "cohorts": [
            {
                "name": "clean_controls",
                "type": "generated_clean",
                "seed_start": 7_200_000,
                "seed_end": 7_209_999,
                "count": 40,
            },
            {
                "name": "fail_mutations",
                "type": "generated_mutated",
                "seed_start": 7_210_000,
                "seed_end": 7_229_999,
                "count": 21,
                "retry_stride": 1009,
                "mutation_ids": [
                    "MUT-DUP-FILL",
                    "MUT-DROP-FILL-UNQUAL",
                    "MUT-FILL-QTY",
                    "MUT-FILL-PRICE",
                    "MUT-FILL-FEE",
                    "MUT-FILL-SIDE-INV",
                    "MUT-FILL-OVERFILL",
                    "MUT-FILL-AFTER-CANCEL",
                    "MUT-FILL-AFTER-REJECT",
                    "MUT-FILL-AFTER-FILLED",
                    "MUT-CANCEL-ACK-WITHOUT-REQ",
                    "MUT-DOUBLE-SUBMIT",
                    "MUT-UNKNOWN-ORDER-FILL",
                    "MUT-CKPT-POSITION",
                    "MUT-CKPT-GROSS-FLOW",
                    "MUT-CKPT-FEES",
                    "MUT-CKPT-REALIZED-GROSS",
                    "MUT-CKPT-REALIZED-NET",
                    "MUT-CKPT-ORDER-STATE",
                    "MUT-CKPT-ORDER-EXEC",
                    "MUT-CKPT-GHOST-ORDER",
                ],
            },
            {
                "name": "metamorphic_all7",
                "type": "generated_metamorphic",
                "seed_start": 7_230_000,
                "seed_end": 7_249_999,
                "count": 14,
                "retry_stride": 1009,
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
        ],
    }
    cfg_path = _write_json(out_dir / "campaign/config.json", camp_cfg)
    recorded_files.append(cfg_path)
    camp_w1_dir = out_dir / "campaign/run_w1"
    camp_w2_dir = out_dir / "campaign/run_w2"
    s_w1 = run_campaign(cfg_path, camp_w1_dir, workers=1, resume=False)
    s_w2 = run_campaign(cfg_path, camp_w2_dir, workers=2, resume=False)
    campaign_dirs.extend(["campaign/run_w1", "campaign/run_w2"])
    camp_html_path = out_dir / "reports/campaign_report.html"
    camp_html_path.write_text(format_report(s_w1, fmt="html"), encoding="utf-8")
    recorded_files.append(camp_html_path)

    # Optional full profile: run Gen-2 Rev 2 frozen confirmatory evaluation
    full_gen2_passed: bool | None = None
    if profile == "full":
        gen2_dir = out_dir / "frozen_eval_gen2_rev2"
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "benchmark/evaluate_gen2_frozen.py"),
                "--config",
                str(ROOT / "benchmark/frozen_eval_m4_gen2_rev2.json"),
                "--seed-base",
                "6000000",
                "--output",
                str(gen2_dir),
            ],
            cwd=ROOT,
            check=False,
        )
        full_gen2_passed = proc.returncode == 0
        recorded_files.append(gen2_dir / "gen2_evaluation_bundle.json")
        campaign_dirs.extend(
            [
                "frozen_eval_gen2_rev2/campaign_w1",
                "frozen_eval_gen2_rev2/campaign_w4",
                "frozen_eval_gen2_rev2/campaign_crash_resume",
            ]
        )

    # Build relative-path machine-readable evidence manifest
    uv_lock = ROOT / "uv.lock"
    pyproject = ROOT / "pyproject.toml"
    artifacts_map = {
        p.relative_to(out_dir).as_posix(): _sha256_file(p)
        for p in sorted(set(recorded_files))
    }
    manifest = {
        "schema_version": 1,
        "profile": profile,
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "uv_lock_sha256": _sha256_file(uv_lock) if uv_lock.is_file() else None,
            "pyproject_sha256": _sha256_file(pyproject)
            if pyproject.is_file()
            else None,
        },
        "code_identity": compute_code_identity(),
        "checks": {
            "formal_bmc_zero_counterexamples": formal_summary[
                "all_zero_counterexamples"
            ],
            "demo_ood_clean_all_pass": all(
                verify_rep["scenarios"][k]["status"] == "PASS" for k in ood_runs
            ),
            "demo_subtle_faults_all_fail": all(
                verify_rep["scenarios"][k]["status"] == "FAIL" for k in subtle_runs
            ),
            "minimizer_preserved_signature": min_meta["preserved_signature"]["status"]
            == "FAIL",
            "aud02_failsafe_inconclusive": aud02_summary["status"] == "INCONCLUSIVE"
            and aud02_summary["resource_limit_exceeded"] == "rational_bit_length",
            "campaign_w1_w2_canonical_match": s_w1["canonical_results_sha256"]
            == s_w2["canonical_results_sha256"],
            "campaign_w1_all_matched": s_w1["matched_count"] == s_w1["total_tasks"],
            "full_gen2_rev2_passed": full_gen2_passed,
        },
        "campaign_dirs": campaign_dirs,
        "artifacts": artifacts_map,
    }
    _write_json(out_dir / "repro_manifest.json", manifest)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Output bundle directory")
    parser.add_argument(
        "--profile",
        choices=("core", "full"),
        default="core",
        help="Reproduction scope (default: core)",
    )
    parser.add_argument(
        "--verify",
        type=Path,
        help="Verify SHA-256 manifest & campaign integrity of an existing bundle",
    )
    args = parser.parse_args(argv)

    if args.verify is not None:
        res = _verify_bundle(args.verify)
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res["valid"] else 1

    if args.output is None:
        parser.error(
            "Provide --output <dir> to generate a bundle or --verify <dir> to audit one."
        )

    manifest = _run_repro(args.output, args.profile)
    audit = _verify_bundle(args.output)
    checks_ok = all(v is not False for v in manifest["checks"].values())
    print(
        f"M4 Reproduction Bundle ({args.profile}): "
        f"checks_ok={checks_ok}, manifest_valid={audit['valid']}, "
        f"files={audit['checked_files']}, campaigns={audit['checked_campaigns']}, "
        f"elapsed={manifest['elapsed_sec']}s"
    )
    return 0 if (checks_ok and audit["valid"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
