"""M5.0 adversarial audit of the M4 exploratory microstructure prototype.

The M4 prototype (`prototype_microstructure_checker.py`) is preserved UNMODIFIED as
historical evidence. This script reproduces each suspected foundational weakness with
a hand-derived counterexample and records:

- the prototype's observed verdict,
- the scientifically defensible verdict under the stated evidence model,
- the consequence class (false PASS, false FAIL, silent coercion, unqualified PASS).

A weakness is CONFIRMED only when the observed verdict differs from the defensible one
or when the prototype accepts semantically malformed evidence without diagnosis.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from experiments.m5_microstructure.prototype_microstructure_checker import (
    verify_microstructure_trace,
)


def _l2(obs: int, exe: int, bid="100", bq="10", ask="101", aq="10") -> dict:
    return {
        "kind": "l2_top",
        "obs_ns": obs,
        "exec_ns": exe,
        "best_bid": bid,
        "bid_qty": bq,
        "best_ask": ask,
        "ask_qty": aq,
    }


def _sub(oid="o1", obs=1100, side=1, otype="LIMIT", limit="101", qty="2", **kw) -> dict:
    rec = {
        "kind": "submit",
        "order": oid,
        "obs_ns": obs,
        "side": side,
        "order_type": otype,
        "limit_price": limit,
        "qty": qty,
    }
    rec.update(kw)
    return rec


def _fill(
    oid="o1", obs=1400, exe=1300, price="101", qty="2", liq="taker", **kw
) -> dict:
    rec = {
        "kind": "fill",
        "order": oid,
        "obs_ns": obs,
        "exec_ns": exe,
        "price": price,
        "qty": qty,
        "liquidity": liq,
    }
    rec.update(kw)
    return rec


# Each case: (weakness_id, description, trace, defensible_verdict, consequence)
CASES: list[tuple[str, str, dict[str, Any], str, str]] = [
    (
        "W01-info-availability",
        (
            "Quote exchange event at 100 delivered locally at 150; decision/submit at 125 "
            "references it. Event time precedes decision but information was NOT available."
        ),
        {
            "records": [
                _l2(obs=150, exe=100),
                _sub(obs=125, signal_quote_event_ns=100),
            ]
        },
        "FAIL",
        "misattributed_fail",
    ),
    (
        "W01b-records-in-local-order",
        (
            "Same as W01 but records emitted in local-time order (submit first). With no "
            "observation regression to trip over, the information dependency goes undetected."
        ),
        {
            "records": [
                _sub(obs=125, signal_quote_event_ns=100),
                _l2(obs=150, exe=100),
            ]
        },
        "FAIL",
        "false_pass",
    ),
    (
        "W02-quote-ids-unused",
        (
            "Submit references a quote event timestamp that never appears in the trace. "
            "Unknown reference cannot establish availability; must not PASS."
        ),
        {
            "records": [
                _l2(obs=1000, exe=900),
                _sub(obs=1100, signal_quote_event_ns=777),
            ]
        },
        "INCONCLUSIVE",
        "false_pass",
    ),
    (
        "W03-match-quote-unimplemented",
        (
            "Fill declares match_quote_event_ns AFTER its own exec_ns (documented INV-MKT-04 "
            "sub-condition) - matching against a quote that did not yet exist."
        ),
        {
            "records": [
                _l2(obs=1000, exe=900),
                _sub(obs=1100),
                _fill(exe=1300, obs=1400, match_quote_event_ns=5000),
            ]
        },
        "FAIL",
        "false_pass",
    ),
    (
        "W04-empty-evidence",
        "No records at all. Absence of evidence is not evidence of conformance.",
        {"records": []},
        "INCONCLUSIVE",
        "unqualified_pass",
    ),
    (
        "W05-unknown-record-kind",
        "Unrecognized record kind ('trade_bust') silently ignored.",
        {"records": [_l2(1000, 900), {"kind": "trade_bust", "obs_ns": 1200}]},
        "INCONCLUSIVE",
        "unqualified_pass",
    ),
    (
        "W06-float-timestamp-truncation",
        (
            "Float timestamps silently truncated by int(): 1299.9 -> 1299 changes ordering "
            "semantics without diagnosis."
        ),
        {
            "records": [
                _l2(1000, 900),
                _sub(obs=1100),
                _fill(exe=1599.9, obs=1600.0),
            ],
            "min_order_latency_ns": 500,
        },
        "INCOMPARABLE",
        "silent_coercion",
    ),
    (
        "W07-boolean-timestamp",
        "Boolean timestamp True coerced to 1.",
        {"records": [_l2(obs=True, exe=True)]},
        "INCOMPARABLE",
        "silent_coercion",
    ),
    (
        "W08-negative-fill-qty",
        (
            "Negative fill quantity accepted; also INCREASES displayed depth in the "
            "depletion bookkeeping."
        ),
        {"records": [_l2(1000, 900), _sub(obs=1100), _fill(qty="-3")]},
        "INCOMPARABLE",
        "silent_coercion",
    ),
    (
        "W09-replay-depth-false-fail",
        (
            "Historical immutable replay with no market-impact model: two independent "
            "simulated taker orders each fill 6 at a displayed ask of 10. Under replay the "
            "simulated fills do not consume shared historical liquidity, so a depth "
            "violation cannot be asserted."
        ),
        {
            "records": [
                _l2(1000, 900),
                _sub("o1", obs=1100, qty="6"),
                _sub("o2", obs=1101, qty="6"),
                _fill("o1", exe=1300, obs=1400, qty="6"),
                _fill("o2", exe=1301, obs=1401, qty="6"),
            ]
        },
        "INCONCLUSIVE",
        "false_fail",
    ),
    (
        "W10-crossed-book-auction",
        (
            "Crossed book during an opening auction (indicative uncrossing). Valid market "
            "state; continuous-market ordering does not apply."
        ),
        {
            "records": [
                {**_l2(1000, 900, bid="102", ask="101"), "market_state": "AUCTION"}
            ]
        },
        "INCOMPARABLE",
        "false_fail",
    ),
    (
        "W11-locked-book-consolidated",
        (
            "Locked book (bid == ask) in a consolidated multi-venue feed. Locked markets can "
            "transiently occur across venues / under feed skew."
        ),
        {
            "records": [
                {**_l2(1000, 900, bid="101", ask="101"), "book_scope": "consolidated"}
            ]
        },
        "INCOMPARABLE",
        "false_fail",
    ),
    (
        "W12-missing-limit-price",
        "LIMIT order without limit_price: price bound silently skipped -> PASS.",
        {
            "records": [
                _l2(1000, 900),
                _sub(obs=1100, limit=None),
                _fill(price="150"),
            ]
        },
        "INCOMPARABLE",
        "unqualified_pass",
    ),
    (
        "W13-duplicate-order-id",
        "Two submits with the same order ID: second overwrites first silently.",
        {
            "records": [
                _l2(1000, 900),
                _sub("o1", obs=1100, side=1, limit="101"),
                _sub("o1", obs=1150, side=-1, limit="90"),
                _fill("o1", price="95", exe=1300),
            ]
        },
        "FAIL",
        "false_pass",
    ),
    (
        "W14-unsupported-order-type",
        "STOP_LIMIT order type: no semantics declared, price check skipped -> PASS.",
        {
            "records": [
                _l2(1000, 900),
                _sub(obs=1100, otype="STOP_LIMIT"),
                _fill(price="150"),
            ]
        },
        "INCOMPARABLE",
        "unqualified_pass",
    ),
    (
        "W15-cumulative-overfill",
        "Two fills of 2 on an order of quantity 2 (overfill) -> PASS.",
        {
            "records": [
                _l2(1000, 900, aq="100"),
                _sub(obs=1100, qty="2"),
                _fill(exe=1300, obs=1400, qty="2"),
                _fill(exe=1310, obs=1410, qty="2"),
            ]
        },
        "FAIL",
        "false_pass",
    ),
    (
        "W16-missing-exec-clock-defaults",
        (
            "Fill without exec_ns: prototype silently uses obs_ns as exchange time, which "
            "then satisfies obs>=exec trivially and feeds the latency check."
        ),
        {
            "records": [
                _l2(1000, 900),
                _sub(obs=1100),
                {k: v for k, v in _fill(obs=1700).items() if k != "exec_ns"},
            ],
            "min_order_latency_ns": 500,
        },
        "INCONCLUSIVE",
        "unqualified_pass",
    ),
    (
        "W17-clock-domain-mixing",
        (
            "Latency check compares local submit clock with exchange exec clock under an "
            "undeclared 10_000 ns clock offset; result is not interpretable."
        ),
        {
            "records": [
                _l2(1000, 900),
                _sub(obs=1100),
                _fill(exe=1300, obs=11_400),
            ],
            "min_order_latency_ns": 100,
            "clock_offset_ns_exchange_minus_local": 10_000,
        },
        "INCONCLUSIVE",
        "unqualified_pass",
    ),
    (
        "W18-zero-qty-order",
        "Submit with qty 0 accepted.",
        {"records": [_l2(1000, 900), _sub(obs=1100, qty="0")]},
        "INCOMPARABLE",
        "silent_coercion",
    ),
]


def run_audit() -> dict[str, Any]:
    results = []
    confirmed = 0
    for wid, desc, trace, defensible, consequence in CASES:
        try:
            out = verify_microstructure_trace(trace)
            observed = out["status"]
            detail = {
                "findings": [f["invariant"] for f in out["findings"]],
                "abstentions": [a["invariant"] for a in out["abstentions"]],
            }
        except Exception as exc:  # noqa: BLE001 - a crash is itself an audit outcome
            observed = f"EXCEPTION:{type(exc).__name__}"
            detail = {"error": str(exc)}
        # A FAIL for the wrong reason is still a defect (misattribution).
        is_confirmed = observed != defensible or consequence == "misattributed_fail"
        if consequence == "misattributed_fail":
            is_confirmed = "INV-MKT-04" not in detail.get("findings", [])
        confirmed += int(is_confirmed)
        results.append(
            {
                "weakness_id": wid,
                "description": desc,
                "prototype_verdict": observed,
                "defensible_verdict": defensible,
                "consequence": consequence,
                "confirmed": is_confirmed,
                "prototype_detail": detail,
            }
        )
    by_consequence: dict[str, int] = {}
    for r in results:
        if r["confirmed"]:
            by_consequence[r["consequence"]] = (
                by_consequence.get(r["consequence"], 0) + 1
            )
    return {
        "audit": "m5.0-prototype-adversarial-audit",
        "prototype": "experiments/m5_microstructure/prototype_microstructure_checker.py",
        "total_cases": len(results),
        "confirmed_weaknesses": confirmed,
        "confirmed_by_consequence": by_consequence,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path)
    args = ap.parse_args(argv)
    rep = run_audit()
    raw = (json.dumps(rep, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(raw)
        (args.output.parent / "manifest.json").write_text(
            json.dumps({args.output.name: hashlib.sha256(raw).hexdigest()}, indent=2)
            + "\n",
            encoding="utf-8",
        )
    for r in rep["results"]:
        flag = "CONFIRMED" if r["confirmed"] else "not-reproduced"
        print(
            f"{r['weakness_id']:<36} proto={r['prototype_verdict']:<14} "
            f"defensible={r['defensible_verdict']:<13} {flag}"
        )
    print(
        f"Confirmed {rep['confirmed_weaknesses']}/{rep['total_cases']}: {rep['confirmed_by_consequence']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
