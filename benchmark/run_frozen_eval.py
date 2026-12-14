"""Execute the pre-registered M3.5 frozen confirmatory evaluation suite.

Strictly uses held-out seeds (`900_000..904_999`) defined in
`docs/research/EVALUATION_PROTOCOL.md` and `benchmark/frozen_eval_m3.json`.
Executes:
1. Two isolated fresh-process runs of `rift campaign --config benchmark/frozen_eval_m3.json`
   and verifies canonical cross-process determinism.
2. Independent dual-oracle verification against `tests/reference/reference_oracle.py`
   on all 3,200 generated frozen scenarios.
3. Counterexample reduction benchmark on 105 held-out noisy failing traces
   (5 per FAIL mutation operator, seeds 904_000..904_104).
4. Runtime & peak memory (`tracemalloc`) scaling benchmark across 10..50,000 records
   plus coprime-denominator stress profiling (AUD-02).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import tracemalloc
from collections import Counter
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rift.campaign import _apply_metamorphic
from rift.conformance import verify_run
from rift.minimizer import extract_signature, minimize_run
from rift.mutations import MUTATION_BY_ID
from rift.scenarios import ScenarioConfig, generate_qualified_run
from tests.reference.reference_oracle import evaluate_run


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_summary_without_timing(summary: dict) -> bytes:
    cleaned = {k: v for k, v in summary.items() if k not in {"runtime_metrics"}}
    return (json.dumps(cleaned, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )


def _run_isolated_campaign(config_path: Path, out_dir: Path) -> dict:
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8")
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "from rift.cli import main; raise SystemExit(main())",
            "campaign",
            "--config",
            str(config_path),
            "--output",
            str(out_dir),
            "--workers",
            "1",
        ],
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
            f"Campaign subprocess failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
    return json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))


def _dual_oracle_frozen_check(config: dict) -> dict:
    total = 0
    agreed = 0
    disagreements = []
    for cohort in config["cohorts"]:
        ctype = cohort["type"]
        if ctype not in {
            "generated_clean",
            "generated_mutated",
            "generated_metamorphic",
        }:
            continue
        cfg = ScenarioConfig(**cohort.get("scenario_config", {}))
        start = int(cohort["seed_start"])
        count = int(cohort["count"])
        for i in range(count):
            seed = start + i
            if ctype == "generated_clean":
                run = generate_qualified_run(seed, cfg)
            elif ctype == "generated_mutated":
                mut_ids = cohort["mutation_ids"]
                mid = mut_ids[i % len(mut_ids)]
                spec = MUTATION_BY_ID[mid]
                run = None
                for offset in range(40):
                    cand = spec.apply(generate_qualified_run(seed + offset * 1009, cfg))
                    if cand is not None:
                        run = cand
                        break
                assert run is not None
            else:
                rels = cohort["relations"]
                rel = rels[i % len(rels)]
                run = _apply_metamorphic(generate_qualified_run(seed, cfg), rel)

            prod = verify_run(run)
            ref = evaluate_run(run)
            total += 1
            same = prod["status"] == ref["status"] and prod.get("snapshots") == ref.get(
                "snapshots"
            )
            if same:
                agreed += 1
            else:
                disagreements.append(
                    {
                        "cohort": cohort["name"],
                        "seed": seed,
                        "prod": prod["status"],
                        "ref": ref["status"],
                    }
                )
    return {
        "total_checked": total,
        "agreed": agreed,
        "disagreement_count": len(disagreements),
        "disagreements_sample": disagreements[:10],
    }


def _heldout_minimization_eval(seed_start: int = 904_000) -> dict:
    fail_muts = [
        m.mutation_id for m in MUTATION_BY_ID.values() if m.expected_verdict == "FAIL"
    ]
    cfg = ScenarioConfig(
        min_orders=12, max_orders=16, min_checkpoints=3, max_checkpoints=4
    )
    ratios: list[float] = []
    per_family: dict[str, list[float]] = {}
    preserved_all = 0
    total = 0
    reduced_count = 0

    for idx, mid in enumerate(sorted(fail_muts)):
        spec = MUTATION_BY_ID[mid]
        for rep in range(5):
            base_seed = seed_start + idx * 5 + rep
            mutated = None
            for off in range(50):
                cand = spec.apply(generate_qualified_run(base_seed + off * 1013, cfg))
                if cand is not None:
                    mutated = cand
                    break
            if mutated is None:
                continue
            orig_sig = extract_signature(verify_run(mutated))
            res = minimize_run(mutated, max_evals=1000)
            recheck_sig = extract_signature(verify_run(res["reduced_run"]))
            total += 1
            if recheck_sig == orig_sig and recheck_sig["status"] == "FAIL":
                preserved_all += 1
            if res["minimized"]:
                reduced_count += 1
            ratios.append(res["reduction_ratio"])
            per_family.setdefault(spec.family, []).append(res["reduction_ratio"])

    return {
        "total_cases": total,
        "signature_preserved": preserved_all,
        "cases_reduced": reduced_count,
        "mean_reduction_ratio": round(sum(ratios) / len(ratios), 6) if ratios else 0.0,
        "median_reduction_ratio": (
            round(sorted(ratios)[len(ratios) // 2], 6) if ratios else 0.0
        ),
        "max_reduction_ratio": max(ratios) if ratios else 0.0,
        "per_family_mean": {
            fam: round(sum(vals) / len(vals), 6)
            for fam, vals in sorted(per_family.items())
        },
    }


def _build_scaled_trace(n_records: int) -> dict:
    """Build a valid reconciled Capture v1 trace with approximately `n_records` records."""
    # Each round-trip cycle = 4 records (submit_buy, fill_buy, submit_sell, fill_sell)
    cycles = max(1, (n_records - 1) // 4)
    records = []
    orders = {}
    ts = 1
    fees = Fraction(0)
    pnl = Fraction(0)
    for i in range(cycles):
        ob, os_ = f"b{i}", f"s{i}"
        records.append(
            {"kind": "submit", "order": ob, "ts_ns": ts, "side": 1, "qty": "2"}
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": ob,
                "id": f"fb{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": 1,
                "qty": "2",
                "price": "100",
                "fee": "0.10",
                "currency": "USD",
            }
        )
        ts += 1
        records.append(
            {"kind": "submit", "order": os_, "ts_ns": ts, "side": -1, "qty": "2"}
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": os_,
                "id": f"fs{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": -1,
                "qty": "2",
                "price": "101",
                "fee": "0.10",
                "currency": "USD",
            }
        )
        ts += 1
        fees += Fraction("0.20")
        pnl += Fraction(2)
        orders[ob] = {"state": "FILLED", "executed": "2"}
        orders[os_] = {"state": "FILLED", "executed": "2"}
    records.append(
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": ts,
            "actual": {
                "position": "0",
                "gross_flow": str(pnl),
                "fees": str(fees),
                "realized_gross": str(pnl),
                "realized_net": str(pnl - fees),
                "orders": orders,
            },
        }
    )
    return {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": records,
    }


def _profile_performance() -> dict:
    scaling = []
    for target_n in (10, 100, 1_000, 10_000, 50_000):
        trace = _build_scaled_trace(target_n)
        actual_n = len(trace["records"])
        tracemalloc.start()
        t0 = time.perf_counter()
        verdict = verify_run(trace)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert verdict["status"] == "PASS"
        scaling.append(
            {
                "target_records": target_n,
                "actual_records": actual_n,
                "verify_ms": elapsed_ms,
                "records_per_sec": round(actual_n / (elapsed_ms / 1000), 1)
                if elapsed_ms > 0
                else 0.0,
                "peak_traced_memory_mib": round(peak_bytes / (1024 * 1024), 3),
            }
        )

    # AUD-02 coprime denominator stress profile (small safe N=40 with distinct primes)
    primes = [
        101,
        103,
        107,
        109,
        113,
        127,
        131,
        137,
        139,
        149,
        151,
        157,
        163,
        167,
        173,
        179,
        181,
        191,
        193,
        197,
        199,
        211,
        223,
        227,
        229,
        233,
        239,
        241,
        251,
        257,
    ]
    records = []
    pos = Fraction(0)
    flow = Fraction(0)
    orders = {}
    ts = 1
    for i, p in enumerate(primes):
        oid = f"p{i}"
        q = Fraction(1, p)
        records.append(
            {"kind": "submit", "order": oid, "ts_ns": ts, "side": 1, "qty": str(q)}
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": oid,
                "id": f"fp{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": 1,
                "qty": str(q),
                "price": "100",
                "fee": "0",
                "currency": "USD",
            }
        )
        ts += 1
        pos += q
        flow -= q * 100
        orders[oid] = {"state": "FILLED", "executed": str(q)}
    records.append(
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": ts,
            "actual": {
                "position": str(pos),
                "gross_flow": str(flow),
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": orders,
            },
        }
    )
    coprime_run = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": records,
    }
    t0 = time.perf_counter()
    c_verdict = verify_run(coprime_run)
    coprime_ms = round((time.perf_counter() - t0) * 1000, 3)
    return {
        "scaling": scaling,
        "aud02_coprime_30_primes": {
            "status": c_verdict["status"],
            "reason": c_verdict["reason"],
            "result_denom_digits": len(str(pos.denominator)),
            "verify_ms": coprime_ms,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path, default=ROOT / "benchmark/frozen_eval_m3.json"
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    config = json.loads(args.config.read_text(encoding="utf-8"))

    print("=== 1. Running Frozen Campaign in Two Isolated Fresh Processes ===")
    s1 = _run_isolated_campaign(args.config, args.output / "run_1")
    s2 = _run_isolated_campaign(args.config, args.output / "run_2")
    h1 = _sha256(_canonical_summary_without_timing(s1))
    h2 = _sha256(_canonical_summary_without_timing(s2))
    deterministic = h1 == h2
    print(
        f"run_1 matched={s1['matched_count']}/{s1['total_tasks']} "
        f"incorrect_conclusive={s1['incorrect_conclusive_verdicts']} "
        f"elapsed={s1['runtime_metrics']['elapsed_sec']}s | deterministic={deterministic}"
    )

    print(
        "=== 2. Independent Dual-Oracle Cross-Check on 3,200 Frozen Generated Scenarios ==="
    )
    dual = _dual_oracle_frozen_check(config)
    print(
        f"dual_oracle={dual['agreed']}/{dual['total_checked']} disagreements={dual['disagreement_count']}"
    )

    print(
        "=== 3. Held-Out Counterexample Minimization Evaluation (105 Noisy Traces) ==="
    )
    min_eval = _heldout_minimization_eval()
    print(
        f"min_eval={min_eval['signature_preserved']}/{min_eval['total_cases']} preserved, "
        f"reduced={min_eval['cases_reduced']}/{min_eval['total_cases']}, "
        f"mean_ratio={min_eval['mean_reduction_ratio']:.2%}"
    )

    print("=== 4. Runtime & Peak Memory Scaling Profile (10..50,000 Records) ===")
    perf = _profile_performance()
    for row in perf["scaling"]:
        print(
            f"  n={row['actual_records']:>6}: {row['verify_ms']:>8.3f} ms "
            f"({row['records_per_sec']:>9.1f} rec/s), peak={row['peak_traced_memory_mib']:.3f} MiB"
        )
    print(f"  AUD-02 30-prime coprime test: {perf['aud02_coprime_30_primes']}")

    # Gate evaluation
    cohorts = s1["cohorts"]
    gates = {
        "G1_clean_control_acceptance": (
            cohorts["frozen_clean_controls"]["matched"]
            == cohorts["frozen_clean_controls"]["executed"]
            == 1000
        ),
        "G2_fail_mutation_detection": (
            cohorts["frozen_fail_mutations"]["matched"]
            == cohorts["frozen_fail_mutations"]["executed"]
            == 1050
        ),
        "G3_zero_incorrect_conclusive": s1["incorrect_conclusive_verdicts"] == 0,
        "G4_abstention_and_incomparable": (
            cohorts["frozen_inconclusive_abstentions"]["matched"] == 450
            and cohorts["frozen_incomparable_semantics"]["matched"] == 250
        ),
        "G5_dual_oracle_agreement": dual["agreed"] == dual["total_checked"] == 3200,
        "G6_historical_verdicts_preserved": all(
            cohorts[c]["matched"] == cohorts[c]["executed"]
            for c in (
                "historical_ce02_hftbacktest",
                "historical_ce02_nautilustrader",
                "historical_ce03_backtrader",
                "quickstart_controls",
            )
        ),
        "G8_cross_process_determinism": deterministic,
    }
    full = {
        "protocol": "docs/research/EVALUATION_PROTOCOL.md",
        "config_sha256": s1["config_sha256"],
        "campaign_summary": s1,
        "cross_process_determinism": {
            "canonical_sha256_run1": h1,
            "canonical_sha256_run2": h2,
            "identical": deterministic,
        },
        "dual_oracle_check": dual,
        "heldout_minimization": min_eval,
        "performance_profile": perf,
        "quality_gates": gates,
        "all_gates_passed": all(gates.values()),
    }
    raw = (json.dumps(full, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (args.output / "frozen_evaluation_bundle.json").write_bytes(raw)
    (args.output / "manifest.json").write_bytes(
        (
            json.dumps(
                {
                    "bundle_sha256": _sha256(raw),
                    "all_gates_passed": full["all_gates_passed"],
                    "gate_counts": Counter(gates.values()),
                },
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
    )
    print(f"\nALL FROZEN EVALUATION GATES PASSED: {full['all_gates_passed']} ({gates})")
    return 0 if full["all_gates_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
