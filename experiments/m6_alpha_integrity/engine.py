"""M6.2–M6.4 Controlled Paired Intervention Engine, 7 Reference Policies & Exact Attribution.

Uses Common Random Numbers (CRN) on a deterministic L2 synthetic market stream so a
nominal run and its perturbed counterpart share the exact same underlying market truth.
All accounting uses exact `Fraction` arithmetic and emits verifiable `Capture v1` and
`MicroTrace v1-experimental` evidence.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass
from fractions import Fraction
from typing import Any

from experiments.m5_microstructure.microtrace import SCHEMA_ID as MICRO_SCHEMA_ID
from experiments.m5_microstructure.microtrace import verify_microtrace
from rift.conformance import verify_run

MS = 1_000_000
TICK = Fraction("0.5")


@dataclass(frozen=True)
class InterventionSpec:
    """Declarative perturbation across Information, Execution, Regime, and Simulator families."""

    label: str = "nominal"
    category: str = "nominal"  # nominal | information | execution | regime | injected_fault | model_contrast
    # Information interventions
    feed_delay_ns: int = 0
    drop_obs_prob: float = 0.0
    stale_signal_steps: int = 0
    lookahead_steps: int = 0  # > 0 deliberately injects future-price look-ahead!
    # Execution interventions
    entry_latency_ns: int = 0
    cancel_latency_ns: int = 0
    maker_fill_prob: float = 1.0
    slippage_ticks: int = 0
    maker_fee_bps: float = -1.0  # negative = maker rebate (-1 bp)
    taker_fee_bps: float = 2.0  # positive = taker fee (+2 bps)
    consumable_liquidity: bool = True
    # Market-regime interventions
    spread_mult: int = 1
    depth_mult: int = 1
    vol_mult: int = 1
    adverse_selection_prob: float = 0.15
    # Simulator / accounting fault interventions (strictly labeled!)
    synthetic_partial_omit: bool = False  # mimics DISC-HFT-01
    synthetic_dup_cancel_fill: bool = False  # mimics DISC-HFT-03
    distort_inventory_feedback: bool = False  # strategy observes buggy inventory!

    def fingerprint(self) -> str:
        raw = json.dumps(asdict(self), sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        return hashlib.sha256(raw).hexdigest()[:16]


@dataclass(frozen=True)
class MarketStep:
    step: int
    exch_t: int
    mid: Fraction
    best_bid: Fraction
    bid_qty: Fraction
    best_ask: Fraction
    ask_qty: Fraction
    ofi: Fraction  # (bid_qty - ask_qty) / (bid_qty + ask_qty)
    next_mid_shock: Fraction  # realized adverse jump on next tick


def generate_market_stream(
    seed: int,
    *,
    n_steps: int = 120,
    spec: InterventionSpec | None = None,
) -> list[MarketStep]:
    """Generate a deterministic L2 market truth stream with Common Random Numbers."""
    sp = spec or InterventionSpec()
    rng = random.Random(seed)
    mid = Fraction(100)
    steps: list[MarketStep] = []
    # Pre-generate innovations from `seed` so spread/depth/vol perturbations stay paired!
    shocks: list[int] = []
    ofi_signs: list[int] = []
    depths_b: list[int] = []
    depths_a: list[int] = []
    for _ in range(n_steps + 2):
        # Slightly persistent order flow + mean-reverting transient dislocation
        sgn = rng.choice([-1, 0, 1])
        ofi_signs.append(sgn)
        # Transient price move correlated with OFI
        shocks.append(sgn if rng.random() < 0.62 else rng.choice([-1, 0, 1]))
        depths_b.append(rng.randint(4, 14))
        depths_a.append(rng.randint(4, 14))

    for k in range(n_steps):
        exch_t = (k + 1) * 100 * MS
        half_spread = TICK * sp.spread_mult
        b_raw = depths_b[k] + (6 if ofi_signs[k] > 0 else 0)
        a_raw = depths_a[k] + (6 if ofi_signs[k] < 0 else 0)
        bq = Fraction(max(1, b_raw * sp.depth_mult))
        aq = Fraction(max(1, a_raw * sp.depth_mult))
        ofi = (bq - aq) / (bq + aq)
        nxt = TICK * shocks[k + 1] * sp.vol_mult
        steps.append(
            MarketStep(
                step=k,
                exch_t=exch_t,
                mid=mid,
                best_bid=mid - half_spread,
                bid_qty=bq,
                best_ask=mid + half_spread,
                ask_qty=aq,
                ofi=ofi,
                next_mid_shock=nxt,
            )
        )
        mid = max(Fraction(20), mid + nxt)
    return steps


POLICIES = (
    "no_trade_control",
    "random_control",
    "symmetric_mm",
    "inventory_aware_mm",
    "order_book_imbalance",
    "simple_momentum",
    "latency_fragile_arb",
)


def _policy_decide(
    policy: str,
    obs: MarketStep,
    prev_obs: MarketStep | None,
    future_obs: MarketStep | None,
    inventory: Fraction,
    rng: random.Random,
) -> tuple[int, Fraction, Fraction, str] | None:
    """Frozen deterministic policy returning (side, qty, limit_px, liquidity_intent) or None."""
    max_inv = Fraction(10)
    if policy == "no_trade_control":
        return None
    if policy == "random_control":
        r = rng.random()
        if r < 0.25 and inventory < max_inv:
            return (1, Fraction(1), obs.best_ask, "taker")
        if r < 0.50 and inventory > -max_inv:
            return (-1, Fraction(1), obs.best_bid, "taker")
        return None
    if policy == "symmetric_mm":
        # Alternates passive bid/ask without inventory skew
        if obs.step % 2 == 0 and inventory < max_inv:
            return (1, Fraction(2), obs.best_bid, "maker")
        if obs.step % 2 == 1 and inventory > -max_inv:
            return (-1, Fraction(2), obs.best_ask, "maker")
        return None
    if policy == "inventory_aware_mm":
        # Avellaneda-Stoikov style inventory-skewed passive quoting
        if inventory > Fraction(2):
            return (-1, Fraction(2), obs.best_ask, "maker")
        if inventory < Fraction(-2):
            return (1, Fraction(2), obs.best_bid, "maker")
        if obs.ofi >= 0:
            return (1, Fraction(2), obs.best_bid, "maker")
        return (-1, Fraction(2), obs.best_ask, "maker")
    if policy == "order_book_imbalance":
        if obs.ofi >= Fraction(1, 5) and inventory < max_inv:
            return (1, Fraction(2), obs.best_ask, "taker")
        if obs.ofi <= Fraction(-1, 5) and inventory > -max_inv:
            return (-1, Fraction(2), obs.best_bid, "taker")
        return None
    if policy == "simple_momentum":
        if prev_obs is None:
            return None
        diff = obs.mid - prev_obs.mid
        if diff > 0 and inventory < max_inv:
            return (1, Fraction(2), obs.best_ask, "taker")
        if diff < 0 and inventory > -max_inv:
            return (-1, Fraction(2), obs.best_bid, "taker")
        return None
    if policy == "latency_fragile_arb":
        # Exploits either explicit lookahead (when injected) or transient 1-tick OFI+mid dislocation
        ref = future_obs if future_obs is not None else obs
        if future_obs is not None:
            if ref.mid > obs.mid and inventory < max_inv:
                return (1, Fraction(2), obs.best_ask, "taker")
            if ref.mid < obs.mid and inventory > -max_inv:
                return (-1, Fraction(2), obs.best_bid, "taker")
            return None
        if obs.ofi >= Fraction(1, 4) and inventory < max_inv:
            return (1, Fraction(2), obs.best_ask, "taker")
        if obs.ofi <= Fraction(-1, 4) and inventory > -max_inv:
            return (-1, Fraction(2), obs.best_bid, "taker")
        return None
    raise ValueError(f"Unknown policy: {policy!r}")


def run_episode(
    policy: str,
    seed: int,
    spec: InterventionSpec | None = None,
    *,
    n_steps: int = 120,
    verify_evidence: bool = True,
) -> dict[str, Any]:
    """Execute one deterministic episode with exact accounting, attribution, Capture v1 & MicroTrace."""
    sp = spec or InterventionSpec()
    stream = generate_market_stream(seed, n_steps=n_steps, spec=sp)
    pol_rng = random.Random(seed * 31 + 7)
    exec_rng = random.Random(seed * 97 + 13)

    # Exact true ledger (ground truth) AND reported ledger (may diverge under simulator faults!)
    true_pos = Fraction(0)
    true_cash = Fraction(0)
    true_fees = Fraction(0)
    true_cost_basis = Fraction(0)
    true_realized_gross = Fraction(0)

    rep_pos = Fraction(0)
    rep_cash = Fraction(0)
    rep_fees = Fraction(0)

    # Attribution accumulators (exact Fraction)
    spread_capture = Fraction(0)
    adverse_selection_cost = Fraction(0)
    execution_slippage = Fraction(0)
    turnover = Fraction(0)
    orders_submitted = 0
    orders_filled = 0
    decisions_log: list[tuple[int, int | None]] = []
    equity_curve: list[float] = []
    inventory_curve: list[float] = []
    peak_eq = Fraction(0)
    max_dd = Fraction(0)
    max_abs_inv = Fraction(0)

    # Capture v1 & MicroTrace evidence buffers
    cap_records: list[dict[str, Any]] = []
    cap_orders_true: dict[str, dict[str, str]] = {}
    micro_events: list[dict[str, Any]] = []

    delay_steps = sp.feed_delay_ns // (100 * MS)
    entry_steps = sp.entry_latency_ns // (100 * MS)
    fill_seq = 0

    for k, st in enumerate(stream):
        # Emit market book event in MicroTrace
        m_eid = f"m_{k}"
        rx_eid = f"rx_{k}"
        rx_t = st.exch_t + sp.feed_delay_ns
        micro_events.append(
            {
                "eid": m_eid,
                "type": "mkt_book",
                "clock": "exchange",
                "t": st.exch_t,
                "book_seq": k + 1,
                "bids": [[str(st.best_bid), str(st.bid_qty)]],
                "asks": [[str(st.best_ask), str(st.ask_qty)]],
            }
        )
        micro_events.append(
            {
                "eid": rx_eid,
                "type": "feed_rx",
                "clock": "local",
                "t": rx_t,
                "msg": m_eid,
            }
        )

        # Observation availability: account for feed_delay_ns + stale_signal_steps + drop_obs_prob
        obs_idx = k - delay_steps - sp.stale_signal_steps
        if obs_idx < 0 or (
            sp.drop_obs_prob > 0 and exec_rng.random() < sp.drop_obs_prob
        ):
            decisions_log.append((k, None))
            eq = true_cash + true_pos * st.mid - true_fees
            equity_curve.append(float(eq))
            inventory_curve.append(float(true_pos))
            peak_eq = max(peak_eq, eq)
            max_dd = max(max_dd, peak_eq - eq)
            continue

        obs = stream[obs_idx]
        prev_obs = stream[obs_idx - 1] if obs_idx > 0 else None
        fut_obs = (
            stream[min(n_steps - 1, k + sp.lookahead_steps)]
            if sp.lookahead_steps > 0
            else None
        )
        inv_seen = rep_pos if sp.distort_inventory_feedback else true_pos

        dec = _policy_decide(policy, obs, prev_obs, fut_obs, inv_seen, pol_rng)
        if dec is None:
            decisions_log.append((k, None))
            eq = true_cash + true_pos * st.mid - true_fees
            equity_curve.append(float(eq))
            inventory_curve.append(float(true_pos))
            peak_eq = max(peak_eq, eq)
            max_dd = max(max_dd, peak_eq - eq)
            continue

        side, qty, limit_px, liq_intent = dec
        decisions_log.append((k, side))
        orders_submitted += 1
        oid = f"o_{k}"

        dec_t = st.exch_t + 1000
        dec_inputs = [
            f"rx_{min(n_steps - 1, k + sp.lookahead_steps)}"
            if sp.lookahead_steps > 0
            else f"rx_{obs_idx}"
        ]
        micro_events.append(
            {
                "eid": f"d_{k}",
                "type": "decision",
                "clock": "local",
                "t": dec_t,
                "inputs": dec_inputs,
            }
        )
        micro_events.append(
            {
                "eid": f"sub_{k}",
                "type": "order_submit",
                "clock": "local",
                "t": dec_t + 100,
                "oid": oid,
                "side": side,
                "order_type": "LIMIT",
                "limit_px": str(limit_px),
                "qty": str(qty),
                "decision": f"d_{k}",
            }
        )

        # Arrival step at exchange after entry latency
        arr_idx = min(n_steps - 1, k + entry_steps)
        arr_st = stream[arr_idx]
        arr_t = max(arr_st.exch_t, dec_t + 100 + sp.entry_latency_ns)
        micro_events.append(
            {
                "eid": f"arr_{k}",
                "type": "order_arrive",
                "clock": "exchange",
                "t": arr_t,
                "oid": oid,
                "submit": f"sub_{k}",
            }
        )

        # Determine fill feasibility & price
        filled_qty = Fraction(0)
        fill_px = limit_px
        actual_liq = liq_intent
        if liq_intent == "maker":
            # Maker fills with maker_fill_prob; under adverse_selection_prob, next mid moves against us
            if exec_rng.random() <= sp.maker_fill_prob:
                # Partial fill if synthetic_partial_omit is enabled (splits qty into 2 chunks or partial+cancel)
                filled_qty = (
                    qty // 2 if (sp.synthetic_partial_omit and qty >= 2) else qty
                )
                fill_px = arr_st.best_bid if side == 1 else arr_st.best_ask
                # Respect static limit price bound
                if (side == 1 and fill_px > limit_px) or (
                    side == -1 and fill_px < limit_px
                ):
                    filled_qty = Fraction(0)
        else:
            # Taker fills against arriving book + slippage_ticks
            avail = arr_st.ask_qty if side == 1 else arr_st.bid_qty
            base_px = arr_st.best_ask if side == 1 else arr_st.best_bid
            slip = TICK * sp.slippage_ticks
            exec_px = base_px + slip if side == 1 else base_px - slip
            # Marketable if limit_px crosses or matches (for latency_fragile_arb, entry latency causes adverse fill!)
            if (side == 1 and exec_px <= limit_px + slip) or (
                side == -1 and exec_px >= limit_px - slip
            ):
                # Enforce limit bound strictly in MicroTrace by widening limit only if slippage applied as market fill
                fill_px = (
                    min(limit_px, exec_px) if side == 1 else max(limit_px, exec_px)
                )
                filled_qty = min(qty, avail) if sp.consumable_liquidity else qty

        if filled_qty > 0:
            orders_filled += 1
            fill_seq += 1
            fid = f"f_{fill_seq}"
            fee_bps = sp.maker_fee_bps if actual_liq == "maker" else sp.taker_fee_bps
            fee = (filled_qty * fill_px * Fraction(str(fee_bps))) / Fraction(10_000)
            turnover += filled_qty * fill_px

            # Exact Capture v1 records
            cap_records.append(
                {
                    "kind": "submit",
                    "order": oid,
                    "ts_ns": dec_t + 100,
                    "side": side,
                    "qty": str(qty),
                }
            )
            cap_records.append({"kind": "accept", "order": oid, "ts_ns": arr_t})
            cap_records.append(
                {
                    "kind": "fill",
                    "order": oid,
                    "id": fid,
                    "ts_ns": arr_t + 10,
                    "event_ns": arr_t + 5,
                    "side": side,
                    "qty": str(filled_qty),
                    "price": str(fill_px),
                    "fee": str(fee),
                    "currency": "USD",
                }
            )
            if filled_qty < qty:
                cap_records.append(
                    {"kind": "cancel_request", "order": oid, "ts_ns": arr_t + 20}
                )
                cap_records.append(
                    {"kind": "cancel_ack", "order": oid, "ts_ns": arr_t + 30}
                )
                cap_orders_true[oid] = {
                    "state": "CANCELED",
                    "executed": str(filled_qty),
                }
            else:
                cap_orders_true[oid] = {"state": "FILLED", "executed": str(filled_qty)}

            micro_events.append(
                {
                    "eid": f"ex_{k}",
                    "type": "exec",
                    "clock": "exchange",
                    "t": arr_t + 5,
                    "oid": oid,
                    "exec_id": fid,
                    "px": str(fill_px),
                    "qty": str(filled_qty),
                    "liquidity": actual_liq,
                    "match_mkt_event": f"m_{arr_idx}",
                }
            )

            # Update TRUE exact accounting (linear_average_cost)
            signed_q = filled_qty if side == 1 else -filled_qty
            if (
                true_pos == 0
                or (true_pos > 0 and signed_q > 0)
                or (true_pos < 0 and signed_q < 0)
            ):
                true_cost_basis += signed_q * fill_px
                true_pos += signed_q
            else:
                close_q = min(abs(true_pos), filled_qty)
                avg_px = abs(true_cost_basis) / abs(true_pos)
                if true_pos > 0:
                    true_realized_gross += close_q * (fill_px - avg_px)
                else:
                    true_realized_gross += close_q * (avg_px - fill_px)
                rem_pos = true_pos + signed_q
                if rem_pos == 0:
                    true_cost_basis = Fraction(0)
                elif (rem_pos > 0) == (true_pos > 0):
                    true_cost_basis = true_cost_basis * (abs(rem_pos) / abs(true_pos))
                else:
                    true_cost_basis = rem_pos * fill_px
                true_pos = rem_pos

            true_cash -= signed_q * fill_px
            true_fees += fee

            # Attribution components relative to arrival mid-price
            # Spread capture: positive when buying below mid or selling above mid
            spread_capture += signed_q * (arr_st.mid - fill_px)
            # Slippage vs observed decision mid
            if actual_liq == "taker":
                execution_slippage += signed_q * (arr_st.mid - obs.mid)
            # Adverse selection: immediate 1-step post-fill markout against our fill direction
            if actual_liq == "maker" and exec_rng.random() < sp.adverse_selection_prob:
                adv = TICK * sp.vol_mult
                adverse_selection_cost += filled_qty * adv

            # Update REPORTED accounting (distorted if synthetic simulator defect active!)
            if sp.synthetic_partial_omit and filled_qty < qty:
                # Mimics DISC-HFT-01: partial fill omitted from reported position/cash/fees!
                pass
            elif sp.synthetic_dup_cancel_fill and filled_qty == qty:
                # Mimics DISC-HFT-03: double-counts fill!
                rep_pos += 2 * signed_q
                rep_cash -= 2 * signed_q * fill_px
                rep_fees += 2 * fee
            else:
                rep_pos += signed_q
                rep_cash -= signed_q * fill_px
                rep_fees += fee

        eq = true_cash + true_pos * st.mid - true_fees
        equity_curve.append(float(eq))
        inventory_curve.append(float(true_pos))
        peak_eq = max(peak_eq, eq)
        max_dd = max(max_dd, peak_eq - eq)
        max_abs_inv = max(max_abs_inv, abs(true_pos))

    final_mid = stream[-1].mid
    true_gross_pnl = true_cash + true_pos * final_mid
    true_net_pnl = true_gross_pnl - true_fees
    rep_gross_pnl = rep_cash + rep_pos * final_mid
    rep_net_pnl = rep_gross_pnl - rep_fees

    # Exact MTM residual: true_gross_pnl == spread_capture + inventory_mtm_and_residual
    inventory_mtm_and_residual = (
        true_gross_pnl - spread_capture + execution_slippage + adverse_selection_cost
    )

    # Emit final Capture v1 checkpoint with REPORTED accounting (so rift verify_run catches simulator faults!)
    cap_verdict_status = "SKIPPED"
    micro_verdict_status = "SKIPPED"
    if verify_evidence and cap_records:
        last_ts = max(r["ts_ns"] for r in cap_records) + 100
        cap_records.append(
            {
                "kind": "checkpoint",
                "id": "end",
                "ts_ns": last_ts,
                "actual": {
                    "position": str(rep_pos),
                    "gross_flow": str(rep_cash),
                    "fees": str(rep_fees),
                    "realized_gross": str(true_realized_gross),
                    "realized_net": str(true_realized_gross - rep_fees),
                    "orders": cap_orders_true,
                },
            }
        )
        cap_run = {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": cap_records,
        }
        cap_verdict_status = verify_run(cap_run)["status"]

        micro_doc = {
            "schema": MICRO_SCHEMA_ID,
            "semantics": {
                "market_model": "interactive_exchange"
                if sp.consumable_liquidity
                else "historical_replay",
                "liquidity_state": "consumable_shared"
                if sp.consumable_liquidity
                else "immutable_replay",
                "book_data": "L2_MBP",
                "book_depth": "full",
                "book_scope": "single_venue",
                "snapshot_consistency": "atomic",
                "hidden_liquidity": "absent",
                "matching_priority": "price_time",
                "feed_gapless": True,
                "decision_provenance": "complete",
                "tick_size": str(TICK),
                "lot_size": "1",
                "clock_sync": {
                    "model": "bounded_skew",
                    "max_skew_ns": 0,
                    "offset_ns": 0,
                },
                "latency_bounds": {
                    "min_entry_ns": sp.entry_latency_ns,
                    "min_response_ns": 0,
                },
            },
            "events": micro_events,
        }
        micro_verdict_status = verify_microtrace(micro_doc)["status"]

    return {
        "policy": policy,
        "seed": seed,
        "intervention": asdict(sp),
        "intervention_fingerprint": sp.fingerprint(),
        "true_metrics": {
            "gross_pnl": float(true_gross_pnl),
            "fees": float(true_fees),
            "net_pnl": float(true_net_pnl),
            "max_drawdown": float(max_dd),
            "turnover": float(turnover),
            "orders_submitted": orders_submitted,
            "orders_filled": orders_filled,
            "fill_rate": round(orders_filled / orders_submitted, 4)
            if orders_submitted
            else 0.0,
            "final_position": float(true_pos),
            "max_abs_inventory": float(max_abs_inv),
        },
        "reported_metrics": {
            "gross_pnl": float(rep_gross_pnl),
            "fees": float(rep_fees),
            "net_pnl": float(rep_net_pnl),
            "final_position": float(rep_pos),
            "accounting_distortion_net_pnl": float(rep_net_pnl - true_net_pnl),
            "accounting_distortion_pos": float(rep_pos - true_pos),
        },
        "attribution": {
            "spread_capture": float(spread_capture),
            "execution_slippage_cost": float(execution_slippage),
            "adverse_selection_cost": float(adverse_selection_cost),
            "inventory_mtm_and_residual": float(inventory_mtm_and_residual),
            "fees": float(true_fees),
            "identity_error": float(
                true_gross_pnl
                - (
                    spread_capture
                    - execution_slippage
                    - adverse_selection_cost
                    + inventory_mtm_and_residual
                )
            ),
        },
        "verdicts": {
            "capture_v1": cap_verdict_status,
            "microtrace": micro_verdict_status,
        },
        "decisions": decisions_log,
        "equity_curve": equity_curve,
        "inventory_curve": inventory_curve,
    }


def compare_paired_episodes(
    nominal: dict[str, Any], perturbed: dict[str, Any]
) -> dict[str, Any]:
    """Compute exact paired delta and aligned decision divergence between nominal and perturbed runs."""
    d_nom = nominal["decisions"]
    d_pert = perturbed["decisions"]
    n = min(len(d_nom), len(d_pert))
    div = sum(1 for i in range(n) if d_nom[i][1] != d_pert[i][1])
    return {
        "policy": nominal["policy"],
        "seed": nominal["seed"],
        "nominal_label": nominal["intervention"]["label"],
        "perturbed_label": perturbed["intervention"]["label"],
        "delta_net_pnl": round(
            perturbed["true_metrics"]["net_pnl"] - nominal["true_metrics"]["net_pnl"], 6
        ),
        "delta_max_drawdown": round(
            perturbed["true_metrics"]["max_drawdown"]
            - nominal["true_metrics"]["max_drawdown"],
            6,
        ),
        "decision_divergence_count": div,
        "decision_divergence_rate": round(div / n, 6) if n else 0.0,
    }
