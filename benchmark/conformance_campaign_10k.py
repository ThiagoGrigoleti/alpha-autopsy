"""Execute a 10,000-scenario deterministic conformance & mutation campaign (M3.2).

Uses development seeds (`10_000..`) strictly disjoint from frozen confirmatory
evaluation seeds (`900_000..`). Reports exact executed counts, dual-oracle
agreement, clean-control acceptance, per-mutation detection/abstention,
metamorphic preservation, and SHA-256 manifest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rift.conformance import verify_run
from rift.mutations import MUTATION_REGISTRY
from rift.scenarios import DEV_SEED_START, ScenarioConfig, generate_qualified_run
from tests.reference.reference_oracle import evaluate_run


def _apply_metamorphic_transform(run: dict, variant: int) -> tuple[str, dict]:
    """Apply one deterministic metamorphic transformation with exact preconditions."""
    if variant == 0:
        # Affine timestamp shift
        out = deepcopy(run)
        for rec in out["records"]:
            rec["ts_ns"] = rec["ts_ns"] * 3 + 777
            if "event_ns" in rec:
                rec["event_ns"] = rec["event_ns"] * 3 + 777
        return "MR-3-affine-time", out
    if variant == 1:
        # Linear quantity + fee scaling by 3/2
        k = Fraction(3, 2)
        out = deepcopy(run)
        for rec in out["records"]:
            if rec["kind"] in {"submit", "fill"}:
                rec["qty"] = str(Fraction(rec["qty"]) * k)
            if rec["kind"] == "fill":
                rec["fee"] = str(Fraction(rec["fee"]) * k)
            if rec["kind"] == "checkpoint":
                a = rec["actual"]
                for f in (
                    "position",
                    "gross_flow",
                    "fees",
                    "realized_gross",
                    "realized_net",
                ):
                    a[f] = str(Fraction(a[f]) * k)
                for o in a["orders"].values():
                    o["executed"] = str(Fraction(o["executed"]) * k)
        return "MR-4-qty-fee-scale", out
    # Sign reflection symmetry
    out = deepcopy(run)
    for rec in out["records"]:
        if rec["kind"] in {"submit", "fill"}:
            rec["side"] = -rec["side"]
        elif rec["kind"] == "checkpoint":
            a = rec["actual"]
            fees = Fraction(a["fees"])
            rg = -Fraction(a["realized_gross"])
            a["position"] = str(-Fraction(a["position"]))
            a["gross_flow"] = str(-Fraction(a["gross_flow"]))
            a["realized_gross"] = str(rg)
            a["realized_net"] = str(rg - fees)
    return "MR-6-sign-reflection", out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--clean-count", type=int, default=4000)
    parser.add_argument("--mutation-count", type=int, default=4500)
    parser.add_argument("--metamorphic-count", type=int, default=1500)
    parser.add_argument("--seed-start", type=int, default=DEV_SEED_START)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    cfg = ScenarioConfig(
        min_orders=2, max_orders=7, min_checkpoints=1, max_checkpoints=3
    )

    clean_pass = 0
    dual_oracle_agree = 0
    failures: list[dict] = []

    # 1. Clean qualified controls
    for i in range(args.clean_count):
        seed = args.seed_start + i
        run = generate_qualified_run(seed, cfg)
        prod = verify_run(run)
        ref = evaluate_run(run)
        if prod["status"] == "PASS":
            clean_pass += 1
        if prod["status"] == ref["status"] and prod.get("snapshots") == ref.get(
            "snapshots"
        ):
            dual_oracle_agree += 1
        else:
            failures.append(
                {
                    "cohort": "clean",
                    "seed": seed,
                    "prod_status": prod["status"],
                    "ref_status": ref["status"],
                }
            )

    # 2. Systematic trace mutations (exact count = args.mutation_count)
    mut_counts: Counter[str] = Counter()
    mut_expected_match: Counter[str] = Counter()
    mut_dual_agree = 0
    mut_executed = 0
    seed_cursor = args.seed_start + args.clean_count
    mut_idx = 0
    rich_cfg = ScenarioConfig(
        min_orders=4, max_orders=8, min_checkpoints=2, max_checkpoints=3
    )
    while mut_executed < args.mutation_count:
        base = generate_qualified_run(seed_cursor, rich_cfg)
        seed_cursor += 1
        # Cycle through registry evenly so every operator gets broad representation
        for _ in range(3):
            if mut_executed >= args.mutation_count:
                break
            spec = MUTATION_REGISTRY[mut_idx % len(MUTATION_REGISTRY)]
            mut_idx += 1
            mutated = spec.apply(base)
            if mutated is None:
                continue
            prod = verify_run(mutated)
            ref = evaluate_run(mutated)
            mut_executed += 1
            mut_counts[spec.mutation_id] += 1
            if prod["status"] == spec.expected_verdict:
                mut_expected_match[spec.mutation_id] += 1
            else:
                failures.append(
                    {
                        "cohort": "mutation",
                        "mutation_id": spec.mutation_id,
                        "seed": seed_cursor - 1,
                        "expected": spec.expected_verdict,
                        "actual": prod["status"],
                    }
                )
            if prod["status"] == ref["status"]:
                mut_dual_agree += 1
            else:
                failures.append(
                    {
                        "cohort": "mutation_dual",
                        "mutation_id": spec.mutation_id,
                        "seed": seed_cursor - 1,
                        "prod": prod["status"],
                        "ref": ref["status"],
                    }
                )

    # 3. Metamorphic transformed controls
    mr_counts: Counter[str] = Counter()
    mr_pass: Counter[str] = Counter()
    mr_seed_base = seed_cursor + 1000
    for i in range(args.metamorphic_count):
        seed = mr_seed_base + i
        base = generate_qualified_run(seed, cfg)
        mr_name, transformed = _apply_metamorphic_transform(base, i % 3)
        prod = verify_run(transformed)
        ref = evaluate_run(transformed)
        mr_counts[mr_name] += 1
        if (
            prod["status"] == "PASS"
            and ref["status"] == "PASS"
            and prod["snapshots"] == ref["snapshots"]
        ):
            mr_pass[mr_name] += 1
        else:
            failures.append(
                {
                    "cohort": "metamorphic",
                    "relation": mr_name,
                    "seed": seed,
                    "prod_status": prod["status"],
                    "ref_status": ref["status"],
                }
            )

    elapsed = round(time.perf_counter() - t0, 3)
    total_executed = args.clean_count + mut_executed + args.metamorphic_count
    report = {
        "campaign": "m32-dev-10k-conformance",
        "seed_namespace": "development",
        "seed_start": args.seed_start,
        "python_version": sys.version.split()[0],
        "total_executed": total_executed,
        "elapsed_sec": elapsed,
        "scenarios_per_sec": round(total_executed / elapsed, 1) if elapsed > 0 else 0.0,
        "clean_controls": {
            "executed": args.clean_count,
            "passed": clean_pass,
            "dual_oracle_agreed": dual_oracle_agree,
        },
        "mutations": {
            "executed": mut_executed,
            "dual_oracle_agreed": mut_dual_agree,
            "operators_covered": len(mut_counts),
            "total_registry_operators": len(MUTATION_REGISTRY),
            "per_operator": {
                mid: {
                    "executed": mut_counts[mid],
                    "matched_expected": mut_expected_match[mid],
                }
                for mid in sorted(mut_counts)
            },
        },
        "metamorphic": {
            "executed": args.metamorphic_count,
            "per_relation": {
                name: {"executed": mr_counts[name], "passed": mr_pass[name]}
                for name in sorted(mr_counts)
            },
        },
        "failure_count": len(failures),
        "failures_sample": failures[:20],
    }

    report_bytes = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (args.output / "campaign_report.json").write_bytes(report_bytes)
    manifest = {
        "campaign_report_sha256": hashlib.sha256(report_bytes).hexdigest(),
        "total_executed": total_executed,
        "failure_count": len(failures),
    }
    (args.output / "manifest.json").write_bytes(
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    print(
        f"Executed {total_executed} scenarios in {elapsed}s ({report['scenarios_per_sec']} scen/s) | "
        f"clean={clean_pass}/{args.clean_count} | "
        f"mutations={sum(mut_expected_match.values())}/{mut_executed} across {len(mut_counts)}/{len(MUTATION_REGISTRY)} ops | "
        f"metamorphic={sum(mr_pass.values())}/{args.metamorphic_count} | "
        f"failures={len(failures)}"
    )
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
