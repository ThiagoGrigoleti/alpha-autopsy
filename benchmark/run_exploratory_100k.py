"""Execute the M4.8 100,000-scenario exploratory stress campaign (seeds 2_000_000..2_099_999).

Strictly disjoint from both M3 development (10_000..19_999), M3 frozen (900_000..919_999),
and M4 Gen-2 frozen confirmatory (5_000_000..5_999_999) partitions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmark.gen2_ood_generator import (
    SUBTLE_FAULT_IDS,
    generate_ood_clean_run,
    generate_subtle_fault_run,
)
from rift.conformance import verify_run
from rift.mutations import MUTATION_REGISTRY
from rift.scenarios import ScenarioConfig, generate_qualified_run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--total", type=int, default=100_000)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    # Partition 2_000_000..2_999_999:
    # 50% standard clean (50,000), 20% OOD clean (20,000), 20% 35-op mutations (20,000), 10% subtle faults (10,000)
    n_clean = args.total // 2
    n_ood = args.total // 5
    n_mut = args.total // 5
    n_sub = args.total - n_clean - n_ood - n_mut

    cfg_std = ScenarioConfig(
        min_orders=2, max_orders=6, min_checkpoints=1, max_checkpoints=3
    )
    cfg_mut = ScenarioConfig(
        min_orders=4, max_orders=7, min_checkpoints=2, max_checkpoints=3
    )

    verdicts: Counter[str] = Counter()
    matched = 0
    incorrect_conclusive = 0
    skipped = 0
    failures_sample: list[dict] = []

    # 1. Standard clean controls: 2_000_000..
    for i in range(n_clean):
        seed = 2_000_000 + i
        v = verify_run(generate_qualified_run(seed, cfg_std))
        verdicts[v["status"]] += 1
        if v["status"] == "PASS":
            matched += 1
        else:
            if v["status"] in {"PASS", "FAIL"}:
                incorrect_conclusive += 1
            if len(failures_sample) < 20:
                failures_sample.append(
                    {
                        "cohort": "std_clean",
                        "seed": seed,
                        "status": v["status"],
                        "reason": v["reason"],
                    }
                )

    # 2. Independent OOD clean controls: 2_200_000..
    for i in range(n_ood):
        seed = 2_200_000 + i
        v = verify_run(generate_ood_clean_run(seed))
        verdicts[v["status"]] += 1
        if v["status"] == "PASS":
            matched += 1
        else:
            if v["status"] in {"PASS", "FAIL"}:
                incorrect_conclusive += 1
            if len(failures_sample) < 20:
                failures_sample.append(
                    {
                        "cohort": "ood_clean",
                        "seed": seed,
                        "status": v["status"],
                        "reason": v["reason"],
                    }
                )

    # 3. 35-operator trace mutations: 2_400_000..
    for i in range(n_mut):
        seed = 2_400_000 + i
        spec = MUTATION_REGISTRY[i % len(MUTATION_REGISTRY)]
        mutated = spec.apply(generate_qualified_run(seed, cfg_mut))
        if mutated is None:
            skipped += 1
            verdicts["SKIPPED_PRECONDITION"] += 1
            continue
        v = verify_run(mutated)
        verdicts[v["status"]] += 1
        if v["status"] == spec.expected_verdict:
            matched += 1
        else:
            if v["status"] in {"PASS", "FAIL"}:
                incorrect_conclusive += 1
            if len(failures_sample) < 20:
                failures_sample.append(
                    {
                        "cohort": "mut35",
                        "seed": seed,
                        "op": spec.mutation_id,
                        "exp": spec.expected_verdict,
                        "obs": v["status"],
                    }
                )

    # 4. 10 subtle realistic faults: 2_700_000..
    for i in range(n_sub):
        seed = 2_700_000 + i
        fid = SUBTLE_FAULT_IDS[i % len(SUBTLE_FAULT_IDS)]
        run, exp = generate_subtle_fault_run(seed, fid)
        v = verify_run(run)
        verdicts[v["status"]] += 1
        if v["status"] == exp:
            matched += 1
        else:
            if v["status"] in {"PASS", "FAIL"}:
                incorrect_conclusive += 1
            if len(failures_sample) < 20:
                failures_sample.append(
                    {
                        "cohort": "subtle",
                        "seed": seed,
                        "fault": fid,
                        "exp": exp,
                        "obs": v["status"],
                    }
                )

    elapsed = round(time.perf_counter() - t0, 3)
    applicable = args.total - skipped
    report = {
        "campaign": "m48-exploratory-100k",
        "seed_partition": "2_000_000..2_999_999",
        "total_attempted": args.total,
        "skipped_precondition": skipped,
        "total_applicable": applicable,
        "matched": matched,
        "mismatched": applicable - matched,
        "incorrect_conclusive": incorrect_conclusive,
        "elapsed_sec": elapsed,
        "scenarios_per_sec": round(args.total / elapsed, 1) if elapsed > 0 else 0.0,
        "verdict_distribution": dict(sorted(verdicts.items())),
        "failures_sample": failures_sample,
    }
    raw = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (args.output / "exploratory_100k_report.json").write_bytes(raw)
    (args.output / "manifest.json").write_bytes(
        (
            json.dumps(
                {"exploratory_100k_report.json": hashlib.sha256(raw).hexdigest()},
                indent=2,
            )
            + "\n"
        ).encode("utf-8")
    )
    print(
        f"Exploratory 100k: attempted={args.total}, applicable={applicable}, skipped={skipped}, "
        f"matched={matched}/{applicable}, incorrect_conclusive={incorrect_conclusive}, "
        f"elapsed={elapsed}s ({report['scenarios_per_sec']} scen/s)"
    )
    return 0 if (matched == applicable and incorrect_conclusive == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
