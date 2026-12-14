"""Run the M4.2 formal verification and bounded model checking suite."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.m4_formal.accounting_bmc import run_accounting_bmc
from experiments.m4_formal.lifecycle_bmc import (
    run_multi_order_interleaved_bmc,
    run_single_order_bmc,
)
from experiments.m4_formal.smt_z3_proof import run_z3_accounting_proofs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-limit-qty", type=int, default=4)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    single_lc = run_single_order_bmc(max_limit_qty=args.max_limit_qty)
    t1 = time.perf_counter()
    multi_lc = run_multi_order_interleaved_bmc(num_orders=2, limit_qty=2)
    t2 = time.perf_counter()
    acct_bmc = run_accounting_bmc(max_len_full=3, include_len4_reversals=True)
    t3 = time.perf_counter()
    smt = run_z3_accounting_proofs()
    t4 = time.perf_counter()

    report = {
        "suite": "m42-formal-verification",
        "single_order_lifecycle_bmc": {
            **single_lc,
            "elapsed_sec": round(t1 - t0, 3),
        },
        "multi_order_lifecycle_bmc": {
            **multi_lc,
            "elapsed_sec": round(t2 - t1, 3),
        },
        "accounting_three_oracle_bmc": {
            **acct_bmc,
            "elapsed_sec": round(t3 - t2, 3),
        },
        "smt_unbounded_single_step_proofs": {
            **smt,
            "elapsed_sec": round(t4 - t3, 3),
        },
        "assumptions": [
            "Single linear instrument with positive rational multiplier M > 0, single quote currency, flat start q_0 = 0.",
            "Bounded model checking establishes exhaustive guarantees strictly within declared state/length/domain bounds, NOT unbounded general proof.",
            "Z3 SMT proofs establish unbounded universal single-step inductive preservation over exact real arithmetic (QF_NRA), which by mathematical induction extends to arbitrary finite fill sequences of the modeled step relation.",
            "Unsupported Capture v1 semantics (FIFO/LIFO tax lots, multi-currency collateral, funding/carry rates, non-flat initial positions, gap-invariant checks under declared coverage) are explicitly excluded.",
        ],
        "all_bmc_verified": (
            single_lc["all_properties_verified"]
            and multi_lc["all_properties_verified"]
            and acct_bmc["all_properties_verified"]
        ),
    }
    raw = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    out_file = args.output / "m42_formal_verification.json"
    out_file.write_bytes(raw)
    manifest = {
        "m42_formal_verification.json": hashlib.sha256(raw).hexdigest(),
        "all_bmc_verified": report["all_bmc_verified"],
        "smt_available": smt["available"],
        "smt_all_proved": smt.get("all_proved"),
    }
    (args.output / "manifest.json").write_bytes(
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    print(json.dumps(manifest, indent=2))
    print(
        f"Single-order BMC: {single_lc['explored_states']} states, "
        f"{single_lc['explored_transitions']} transitions ({round(t1 - t0, 2)}s) | "
        f"Multi-order BMC: {multi_lc['explored_states']} states, "
        f"{multi_lc['explored_transitions']} transitions ({round(t2 - t1, 2)}s) | "
        f"Accounting 3-oracle BMC: {acct_bmc['sequences_checked']} sequences, "
        f"{acct_bmc['metamorphic_relations_checked']} metamorphic ({round(t3 - t2, 2)}s)"
    )
    if smt["available"]:
        print(
            f"Z3 SMT ({smt['solver_version']}): "
            f"{sum(1 for p in smt['proofs'].values() if p['proved'])}/{len(smt['proofs'])} proved ({round(t4 - t3, 2)}s)"
        )
    return 0 if report["all_bmc_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
