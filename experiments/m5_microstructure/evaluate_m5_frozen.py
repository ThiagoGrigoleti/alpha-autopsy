"""M5.10 Frozen Confirmatory Evaluation for MicroTrace v1-experimental (seeds 9_000_000..9_999_999)."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import time
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.m5_microstructure.m57_formal_and_mutations import (
    MICRO_MUTATIONS,
    WORKLOAD_REGIMES,
    generate_clean_microtrace,
    independent_reference_status,
    translate_timestamps,
)
from experiments.m5_microstructure.microtrace import SCHEMA_ID, verify_microtrace


def _wilson_95(ok: int, n: int) -> dict[str, float]:
    if n == 0:
        return {"rate": 0.0, "ci95_low": 0.0, "ci95_high": 1.0}
    z = 1.959963984540054
    p = ok / n
    den = 1.0 + (z * z) / n
    cen = (p + (z * z) / (2.0 * n)) / den
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / den
    return {
        "rate": round(p, 6),
        "ci95_low": round(max(0.0, cen - half), 6),
        "ci95_high": round(min(1.0, cen + half), 6),
    }


def _gen_ood_clean(seed: int) -> dict[str, Any]:
    """Independent OOD clean generator: fractional tick 1/8, negative clock offset, t_unc=3, CME qty-decrease amend."""
    rng = random.Random(seed)
    mid = Fraction(rng.randint(40, 90))
    tick = Fraction(1, 8)
    bid = mid - tick * 2
    ask = mid + tick * 2
    off = -2500
    skew = 5
    unc = 3
    t0 = 50_000
    t_rx = t0 + off + 100
    t_dec = t_rx + 50
    t_sub = t_dec + 20
    t_arr = (t_sub - off) + 200
    oid = f"ood_{seed}"
    return {
        "schema": SCHEMA_ID,
        "semantics": {
            "market_model": "interactive_exchange",
            "liquidity_state": "consumable_shared",
            "book_data": "L3_MBO",
            "book_depth": "full",
            "book_scope": "single_venue",
            "snapshot_consistency": "atomic",
            "hidden_liquidity": "absent",
            "matching_priority": "price_time",
            "priority_loss_rule": "cme_like",
            "ioc_fok_atomic_at_arrival": True,
            "post_only_semantics": "reject_if_crossing",
            "feed_gapless": True,
            "decision_provenance": "complete",
            "tick_size": "1/8",
            "lot_size": "1/2",
            "clock_sync": {
                "model": "bounded_skew",
                "max_skew_ns": skew,
                "offset_ns": off,
            },
            "latency_bounds": {"min_entry_ns": 50, "min_response_ns": 50},
        },
        "events": [
            {
                "eid": "mb1",
                "type": "mbo_add",
                "clock": "exchange",
                "t": t0,
                "t_unc": unc,
                "ref": "r1",
                "side": "bid",
                "px": str(bid),
                "qty": "5/2",
            },
            {
                "eid": "rx1",
                "type": "feed_rx",
                "clock": "local",
                "t": t_rx,
                "t_unc": unc,
                "msg": "mb1",
            },
            {
                "eid": "d1",
                "type": "decision",
                "clock": "local",
                "t": t_dec,
                "t_unc": unc,
                "inputs": ["rx1"],
            },
            {
                "eid": "s1",
                "type": "order_submit",
                "clock": "local",
                "t": t_sub,
                "t_unc": unc,
                "oid": oid,
                "side": 1,
                "order_type": "LIMIT",
                "limit_px": str(bid),
                "qty": "3",
                "post_only": True,
                "decision": "d1",
            },
            {
                "eid": "a1",
                "type": "order_arrive",
                "clock": "exchange",
                "t": t_arr,
                "t_unc": unc,
                "oid": oid,
                "submit": "s1",
            },
            {
                "eid": "ac1",
                "type": "order_accept",
                "clock": "exchange",
                "t": t_arr + 20,
                "t_unc": unc,
                "oid": oid,
            },
            {
                "eid": "md1",
                "type": "mbo_delete",
                "clock": "exchange",
                "t": t_arr + 40,
                "ref": "r1",
            },
            {
                "eid": "mb2",
                "type": "mbo_add",
                "clock": "exchange",
                "t": t_arr + 50,
                "ref": "r2",
                "side": "bid",
                "px": str(bid),
                "qty": "4",
            },
            # CME-like qty DECREASE (3 -> 2) preserves priority ahead of r2!
            {
                "eid": "as1",
                "type": "amend_submit",
                "clock": "local",
                "t": t_sub + 10,
                "oid": oid,
                "new_qty": "2",
            },
            {
                "eid": "aa1",
                "type": "amend_arrive",
                "clock": "exchange",
                "t": t_arr + 60,
                "oid": oid,
                "submit": "as1",
            },
            {
                "eid": "ak1",
                "type": "amend_ack",
                "clock": "exchange",
                "t": t_arr + 70,
                "oid": oid,
                "new_qty": "2",
            },
            {
                "eid": "e1",
                "type": "exec",
                "clock": "exchange",
                "t": t_arr + 90,
                "t_unc": unc,
                "oid": oid,
                "exec_id": f"ex_{seed}",
                "px": str(bid),
                "qty": "2",
                "liquidity": "maker",
            },
            {
                "eid": "rrx1",
                "type": "response_rx",
                "clock": "local",
                "t": (t_arr + 90) + off + 150,
                "t_unc": unc,
                "response": "e1",
            },
        ],
    }


def _run_once() -> dict[str, Any]:
    t0 = time.perf_counter()
    consumed_seeds: list[int] = []
    canonical_rows: list[dict[str, Any]] = []
    incorrect_conclusive = 0

    def _record(
        cohort: str, seed: int, exp: str, v: dict[str, Any], exp_inv: str | None = None
    ) -> bool:
        nonlocal incorrect_conclusive
        consumed_seeds.append(seed)
        inv_ok = exp_inv is None or any(
            x.get("invariant") == exp_inv
            for x in (*v["findings"], *v["abstentions"], *v["incompatibilities"])
        )
        ok = v["status"] == exp and inv_ok
        if not ok and v["status"] in ("PASS", "FAIL"):
            incorrect_conclusive += 1
        canonical_rows.append(
            {
                "cohort": cohort,
                "seed": seed,
                "expected": exp,
                "observed": v["status"],
                "ok": ok,
            }
        )
        return ok

    # 1. Clean controls (1,000)
    g1_ok = 0
    g1_dual = 0
    for i in range(1000):
        seed = 9_000_000 + i
        doc = generate_clean_microtrace(
            seed, WORKLOAD_REGIMES[i % len(WORKLOAD_REGIMES)]
        )
        v = verify_microtrace(doc)
        if _record("m5_clean_controls", seed, "PASS", v):
            g1_ok += 1
        if v["status"] == independent_reference_status(doc):
            g1_dual += 1

    # 2. OOD independent clean controls (500)
    g2_ok = 0
    for i in range(500):
        seed = 9_100_000 + i
        v = verify_microtrace(_gen_ood_clean(seed))
        if _record("m5_ood_independent_clean", seed, "PASS", v):
            g2_ok += 1

    # 3. Temporal causality faults (8 ops x 100 = 800)
    caus_ops = [m for m in MICRO_MUTATIONS if m.family == "causality"]
    g3_ok = 0
    g3_skipped = 0
    for oi, op in enumerate(caus_ops):
        for rep in range(100):
            seed = 9_200_000 + oi * 100 + rep
            mut = op.apply_fn(
                generate_clean_microtrace(seed, "deep_book_narrow_spread")
            )
            if mut is None:
                g3_skipped += 1
                continue
            if _record(
                "m5_temporal_causality_faults",
                seed,
                op.expected_status,
                verify_microtrace(mut),
                op.expected_invariant,
            ):
                g3_ok += 1

    # 4. Book / Execution / Queue faults (8 ops x 100 = 800)
    beq_ops = [m for m in MICRO_MUTATIONS if m.family in ("book", "execution", "queue")]
    g4_ok = 0
    g4_skipped = 0
    for oi, op in enumerate(beq_ops):
        for rep in range(100):
            seed = 9_300_000 + oi * 100 + rep
            reg = (
                "l3_mbo_queue_depletion"
                if op.mut_id == "MMUT-MBO-QUEUE-JUMP"
                else "deep_book_narrow_spread"
            )
            mut = op.apply_fn(generate_clean_microtrace(seed, reg))
            if mut is None:
                g4_skipped += 1
                continue
            if _record(
                "m5_book_exec_queue_faults",
                seed,
                op.expected_status,
                verify_microtrace(mut),
                op.expected_invariant,
            ):
                g4_ok += 1

    # 5. Abstention & ambiguity (300 -> INCONCLUSIVE)
    g5_ok = 0
    for i in range(300):
        seed = 9_400_000 + i
        doc = generate_clean_microtrace(seed, "deep_book_narrow_spread")
        if i < 100:
            doc["semantics"]["market_model"] = "historical_replay"
            doc["semantics"]["liquidity_state"] = "immutable_replay"
        elif i < 200:
            doc["semantics"]["hidden_liquidity"] = "possible"
        else:
            # Uncertainty overlap between feed_rx and decision
            rx = next(e for e in doc["events"] if e["type"] == "feed_rx")
            dec = next(e for e in doc["events"] if e["type"] == "decision")
            rx["t_unc"] = 100
            dec["t_unc"] = 100
        if _record(
            "m5_abstention_ambiguity", seed, "INCONCLUSIVE", verify_microtrace(doc)
        ):
            g5_ok += 1

    # 6. Unsupported semantics (200 -> INCOMPARABLE)
    g6_ok = 0
    for i in range(200):
        seed = 9_500_000 + i
        doc = generate_clean_microtrace(seed, "deep_book_narrow_spread")
        if i < 100:
            bk = next(e for e in doc["events"] if e["type"] == "mkt_book")
            bk["market_state"] = "AUCTION"
            bk["bids"][0][0] = bk["asks"][0][0]
            doc["events"] = [
                e for e in doc["events"] if e["type"] not in ("exec", "response_rx")
            ]
        else:
            sub = next(e for e in doc["events"] if e["type"] == "order_submit")
            sub["order_type"] = "STOP_LIMIT"
            doc["events"] = [
                e for e in doc["events"] if e["type"] not in ("exec", "response_rx")
            ]
        if _record(
            "m5_unsupported_semantics", seed, "INCOMPARABLE", verify_microtrace(doc)
        ):
            g6_ok += 1

    # 7. Metamorphic timestamp translations (300)
    g7_ok = 0
    for i in range(300):
        seed = 9_600_000 + i
        doc = generate_clean_microtrace(seed)
        shifted = translate_timestamps(
            doc, delta_exch=100_000 + i * 11, delta_local=250_000 + i * 17
        )
        if _record(
            "m5_metamorphic_translations", seed, "PASS", verify_microtrace(shifted)
        ):
            g7_ok += 1

    seed_counts = Counter(consumed_seeds)
    collisions = sum(1 for c in seed_counts.values() if c > 1)
    escapes = sum(1 for s in consumed_seeds if not (9_000_000 <= s <= 9_999_999))
    total = len(canonical_rows)
    matched = sum(1 for r in canonical_rows if r["ok"])
    canonical_sha = hashlib.sha256(
        json.dumps(canonical_rows, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()

    return {
        "total_tasks": total,
        "matched": matched,
        "incorrect_conclusive": incorrect_conclusive,
        "skipped": g3_skipped + g4_skipped,
        "cohorts": {
            "m5_clean_controls": {
                "matched": g1_ok,
                "total": 1000,
                "dual_oracle_agreed": g1_dual,
            },
            "m5_ood_independent_clean": {"matched": g2_ok, "total": 500},
            "m5_temporal_causality_faults": {
                "matched": g3_ok,
                "total": 800,
                "skipped": g3_skipped,
            },
            "m5_book_exec_queue_faults": {
                "matched": g4_ok,
                "total": 800,
                "skipped": g4_skipped,
            },
            "m5_abstention_ambiguity": {"matched": g5_ok, "total": 300},
            "m5_unsupported_semantics": {"matched": g6_ok, "total": 200},
            "m5_metamorphic_translations": {"matched": g7_ok, "total": 300},
        },
        "seed_audit": {
            "total_consumed": len(consumed_seeds),
            "unique_consumed": len(seed_counts),
            "collisions": collisions,
            "escapes": escapes,
            "min_seed": min(consumed_seeds),
            "max_seed": max(consumed_seeds),
        },
        "canonical_results_sha256": canonical_sha,
        "wilson_95_ci": {
            "overall_match_rate": _wilson_95(matched, total),
            "incorrect_conclusive_rate": _wilson_95(incorrect_conclusive, total),
        },
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--worker-mode", action="store_true")
    args = ap.parse_args(argv)

    if args.worker_mode:
        res = _run_once()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(
            (json.dumps(res, indent=2, sort_keys=True) + "\n").encode("utf-8")
        )
        return 0

    args.output.mkdir(parents=True, exist_ok=True)
    r1_path = args.output / "run1.json"
    r2_path = args.output / "run2.json"
    env = dict(os.environ, PYTHONHASHSEED="0")
    for p in (r1_path, r2_path):
        proc = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--worker-mode",
                "--output",
                str(p),
            ],
            cwd=ROOT,
            env=env,
            check=True,
        )
        if proc.returncode != 0:
            raise RuntimeError("Worker failed")

    r1 = json.loads(r1_path.read_text(encoding="utf-8"))
    r2 = json.loads(r2_path.read_text(encoding="utf-8"))
    c = r1["cohorts"]
    gates = {
        "G1_clean_controls": c["m5_clean_controls"]["matched"] == 1000
        and c["m5_clean_controls"]["dual_oracle_agreed"] == 1000,
        "G2_ood_clean": c["m5_ood_independent_clean"]["matched"] == 500,
        "G3_temporal_causality_faults": c["m5_temporal_causality_faults"]["matched"]
        == 800,
        "G4_book_exec_queue_faults": c["m5_book_exec_queue_faults"]["matched"] == 800,
        "G5_abstention_ambiguity": c["m5_abstention_ambiguity"]["matched"] == 300,
        "G6_unsupported_semantics": c["m5_unsupported_semantics"]["matched"] == 200,
        "G7_metamorphic_translations": c["m5_metamorphic_translations"]["matched"]
        == 300,
        "G8_zero_incorrect_conclusive": r1["incorrect_conclusive"] == 0,
        "G9_zero_seed_collisions_and_escapes": r1["seed_audit"]["collisions"] == 0
        and r1["seed_audit"]["escapes"] == 0,
        "G10_cross_process_determinism": r1["canonical_results_sha256"]
        == r2["canonical_results_sha256"],
    }
    bundle = {
        "protocol": "docs/research/EVALUATION_PROTOCOL_M5.md",
        "run1": r1,
        "run2_canonical_sha256": r2["canonical_results_sha256"],
        "gates": gates,
        "all_gates_passed": all(gates.values()),
    }
    raw = (json.dumps(bundle, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (args.output / "m5_frozen_eval_bundle.json").write_bytes(raw)
    (args.output / "manifest.json").write_text(
        json.dumps(
            {"m5_frozen_eval_bundle.json": hashlib.sha256(raw).hexdigest()}, indent=2
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        f"M5.10 Frozen Evaluation: ALL_GATES={bundle['all_gates_passed']} | "
        f"matched={r1['matched']}/{r1['total_tasks']} | incorrect_conclusive={r1['incorrect_conclusive']} | "
        f"collisions={r1['seed_audit']['collisions']} escapes={r1['seed_audit']['escapes']} | "
        f"sha={r1['canonical_results_sha256'][:16]}... | elapsed={r1['elapsed_sec']}s"
    )
    return 0 if bundle["all_gates_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
