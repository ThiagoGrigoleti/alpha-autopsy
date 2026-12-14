"""Build and verify the reproducible RIFT-Bench counterexample corpus (M3.3)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rift.minimizer import minimize_capture, write_minimized
from rift.mutations import MUTATION_BY_ID
from rift.scenarios import (
    DEV_SEED_START,
    ScenarioConfig,
    generate_qualified_run,
    wrap_capture,
)


def _noisy_checkpoint_trace(seed: int) -> bytes:
    """Build a trace with 25 unfilled distractors + 1 faulty fill checkpoint + 15 tail distractors."""
    records = []
    orders_map = {}
    ts = 100
    for i in range(25):
        oid = f"pre_rej_{i}"
        records.append(
            {"kind": "submit", "order": oid, "ts_ns": ts, "side": 1, "qty": "2"}
        )
        ts += 1
        records.append({"kind": "reject", "order": oid, "ts_ns": ts})
        ts += 1
        orders_map[oid] = {"state": "REJECTED", "executed": "0"}
    records.append(
        {
            "kind": "checkpoint",
            "id": "warm",
            "ts_ns": ts,
            "actual": {
                "position": "0",
                "gross_flow": "0",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": deepcopy(orders_map),
            },
        }
    )
    ts += 1
    records.extend(
        [
            {"kind": "submit", "order": "target", "ts_ns": ts, "side": 1, "qty": "4"},
            {"kind": "accept", "order": "target", "ts_ns": ts + 1},
            {
                "kind": "fill",
                "order": "target",
                "id": f"fill_{seed}_1",
                "ts_ns": ts + 2,
                "event_ns": ts + 2,
                "side": 1,
                "qty": "4",
                "price": "100",
                "fee": "0.40",
                "currency": "USD",
            },
        ]
    )
    ts += 3
    orders_map["target"] = {"state": "FILLED", "executed": "4"}
    records.append(
        {
            "kind": "checkpoint",
            "id": "fault_point",
            "ts_ns": ts,
            "actual": {
                "position": "4",
                "gross_flow": "-350",  # Corrupted vs -400
                "fees": "0.40",
                "realized_gross": "0",
                "realized_net": "-0.40",
                "orders": deepcopy(orders_map),
            },
        }
    )
    ts += 1
    for i in range(15):
        oid = f"post_rej_{i}"
        records.append(
            {"kind": "submit", "order": oid, "ts_ns": ts, "side": -1, "qty": "1"}
        )
        ts += 1
        records.append({"kind": "reject", "order": oid, "ts_ns": ts})
        ts += 1
        orders_map[oid] = {"state": "REJECTED", "executed": "0"}
    records.append(
        {
            "kind": "checkpoint",
            "id": "final",
            "ts_ns": ts,
            "actual": {
                "position": "4",
                "gross_flow": "-350",
                "fees": "0.40",
                "realized_gross": "0",
                "realized_net": "-0.40",
                "orders": deepcopy(orders_map),
            },
        }
    )
    run = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "instrument": "SYNTH-LIN",
        "coverage": [],
        "checkpoints": ["warm", "fault_point", "final"],
        "records": records,
    }
    return wrap_capture({"noisy_cash_fault": run}, seed=seed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    cfg = ScenarioConfig(
        min_orders=25, max_orders=30, min_checkpoints=4, max_checkpoints=5
    )

    # Corpus entries
    corpus_inputs: list[tuple[str, str, bytes]] = []

    # 1. Noisy duplicate fill
    base_dup = generate_qualified_run(DEV_SEED_START + 501, cfg)
    fills = [i for i, r in enumerate(base_dup["records"]) if r["kind"] == "fill"]
    mid = fills[len(fills) // 2]
    base_dup["records"].insert(mid + 1, deepcopy(base_dup["records"][mid]))
    corpus_inputs.append(
        (
            "CX-01-noisy-dup-fill",
            "dup_fill",
            wrap_capture({"dup_fill": base_dup}, seed=DEV_SEED_START + 501),
        )
    )

    # 2. Noisy overfill
    base_ovf = generate_qualified_run(DEV_SEED_START + 502, cfg)
    mut_ovf = MUTATION_BY_ID["MUT-FILL-OVERFILL"].apply(base_ovf)
    assert mut_ovf is not None
    corpus_inputs.append(
        (
            "CX-02-noisy-overfill",
            "overfill",
            wrap_capture({"overfill": mut_ovf}, seed=DEV_SEED_START + 502),
        )
    )

    # 3. Noisy fill after cancel
    for s in range(DEV_SEED_START + 503, DEV_SEED_START + 550):
        cand = generate_qualified_run(s, cfg)
        mut_fac = MUTATION_BY_ID["MUT-FILL-AFTER-CANCEL"].apply(cand)
        if mut_fac is not None:
            corpus_inputs.append(
                (
                    "CX-03-noisy-fill-after-cancel",
                    "fill_after_cancel",
                    wrap_capture({"fill_after_cancel": mut_fac}, seed=s),
                )
            )
            break

    # 4. Noisy checkpoint cash mismatch with 40 distractor orders
    corpus_inputs.append(
        (
            "CX-04-noisy-checkpoint-cash",
            "noisy_cash_fault",
            _noisy_checkpoint_trace(DEV_SEED_START + 504),
        )
    )

    # 5. Historical HftBacktest CE-02 partial_cancel (real native capture)
    hft_bytes = (ROOT / "experiments/ce02/evidence/hftbacktest.json").read_bytes()
    corpus_inputs.append(
        ("CX-05-hftbacktest-ce02-partial-cancel", "partial_cancel", hft_bytes)
    )

    # 6. Quickstart examples/round_trip.json cash_mismatch
    ex_bytes = (ROOT / "examples/round_trip.json").read_bytes()
    corpus_inputs.append(("CX-06-quickstart-cash-mismatch", "cash_mismatch", ex_bytes))

    summary_entries = []
    for cid, scenario, payload in corpus_inputs:
        meta, reduced_bytes = minimize_capture(payload, scenario=scenario)
        entry_dir = args.output / cid
        if entry_dir.exists():
            for child in entry_dir.iterdir():
                child.unlink()
            entry_dir.rmdir()
        write_minimized(entry_dir, meta, reduced_bytes)
        summary_entries.append({"corpus_id": cid, **meta})
        print(
            f"{cid}: {meta['original_record_count']} -> {meta['reduced_record_count']} "
            f"({meta['reduction_ratio']:.1%}) | minimized={meta['minimized']} | "
            f"sig={meta['preserved_signature']['kind']}:{meta['preserved_signature']['reason']}"
        )

    corpus_bytes = (
        json.dumps({"entries": summary_entries}, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    (args.output / "corpus_summary.json").write_bytes(corpus_bytes)
    manifest = {
        "corpus_summary_sha256": hashlib.sha256(corpus_bytes).hexdigest(),
        "entry_count": len(summary_entries),
    }
    (args.output / "manifest.json").write_bytes(
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
