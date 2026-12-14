"""Systematic Capture v1 trace mutation and fault-injection framework.

Every mutation operator declares explicit preconditions, expected verdict
(`FAIL`, `INCONCLUSIVE`, or `INCOMPARABLE`), expected invariant ID, and
observability assumptions. Operators return `None` when their preconditions
do not hold on a given baseline trace so campaign denominators stay exact.
"""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Literal

ExpectedVerdict = Literal["FAIL", "INCONCLUSIVE", "INCOMPARABLE"]


@dataclass(frozen=True)
class MutationSpec:
    """Metadata and transformation for one trace fault-injection operator."""

    mutation_id: str
    family: str
    expected_verdict: ExpectedVerdict
    expected_invariant: str
    preconditions: str
    transformation: str
    observability_assumptions: str
    limitations: str
    apply_fn: Callable[[dict[str, Any]], dict[str, Any] | None]

    def apply(self, run: dict[str, Any]) -> dict[str, Any] | None:
        """Apply the mutation to a deep copy of `run`, or return None if inapplicable."""
        return self.apply_fn(deepcopy(run))


def _first_index(records: list[dict[str, Any]], kind: str) -> int | None:
    return next((i for i, r in enumerate(records) if r.get("kind") == kind), None)


def _submit_qty_map(records: list[dict[str, Any]]) -> dict[str, Fraction]:
    return {
        r["order"]: Fraction(r["qty"]) for r in records if r.get("kind") == "submit"
    }


def _executed_map(records: list[dict[str, Any]]) -> dict[str, Fraction]:
    totals: dict[str, Fraction] = {}
    for r in records:
        if r.get("kind") == "fill":
            oid = r["order"]
            totals[oid] = totals.get(oid, Fraction(0)) + Fraction(r["qty"])
    return totals


# ---------------------------------------------------------------------------
# FAIL — Execution & Economic Mutations
# ---------------------------------------------------------------------------


def _mut_dup_fill(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    records.insert(idx + 1, deepcopy(records[idx]))
    return run


def _mut_drop_fill_unqual(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    records.pop(idx)
    return run


def _mut_fill_qty(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    fill = records[idx]
    orig = Fraction(fill["qty"])
    # Halve the fill quantity so it remains strictly positive and never overfills
    fill["qty"] = str(orig / 2)
    return run


def _mut_fill_price(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    fill = records[idx]
    fill["price"] = str(Fraction(fill["price"]) + 1)
    return run


def _mut_fill_fee(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    fill = records[idx]
    fill["fee"] = str(Fraction(fill["fee"]) + Fraction(1, 2))
    return run


def _mut_fill_side_inv(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    records[idx]["side"] = -records[idx]["side"]
    return run


def _mut_fill_overfill(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    limits = _submit_qty_map(records)
    fill = records[idx]
    oid = fill["order"]
    if oid not in limits:
        return None
    fill["qty"] = str(limits[oid] + 1)
    return run


# ---------------------------------------------------------------------------
# FAIL — Order Lifecycle Mutations
# ---------------------------------------------------------------------------


def _mut_fill_after_terminal(
    run: dict[str, Any], target_kind: str
) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, target_kind)
    if idx is None:
        return None
    oid = records[idx]["order"]
    submit = next(
        (r for r in records if r["kind"] == "submit" and r["order"] == oid), None
    )
    if submit is None:
        return None
    # Pick a valid non-decreasing event_ns and ts_ns right after the terminal event
    later_fills_before = [
        r["event_ns"] for r in records[: idx + 1] if r["kind"] == "fill"
    ]
    next_fill_after = [r["event_ns"] for r in records[idx + 1 :] if r["kind"] == "fill"]
    min_ev = max([submit.get("event_ns", submit["ts_ns"]), *later_fills_before])
    ts = records[idx]["ts_ns"]
    if min_ev > ts:
        return None
    if next_fill_after and min_ev > next_fill_after[0]:
        return None
    records.insert(
        idx + 1,
        {
            "kind": "fill",
            "order": oid,
            "id": f"mut_late_{target_kind}_{oid}",
            "ts_ns": ts,
            "event_ns": min_ev,
            "side": submit["side"],
            "qty": "1/1000",
            "price": "100",
            "fee": "0",
            "currency": run["currency"],
        },
    )
    return run


def _mut_fill_after_cancel(run: dict[str, Any]) -> dict[str, Any] | None:
    return _mut_fill_after_terminal(run, "cancel_ack")


def _mut_fill_after_reject(run: dict[str, Any]) -> dict[str, Any] | None:
    return _mut_fill_after_terminal(run, "reject")


def _mut_fill_after_filled(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    limits = _submit_qty_map(records)
    running: dict[str, Fraction] = {}
    for idx, rec in enumerate(records):
        if rec.get("kind") == "fill":
            oid = rec["order"]
            running[oid] = running.get(oid, Fraction(0)) + Fraction(rec["qty"])
            if oid in limits and running[oid] == limits[oid]:
                records.insert(
                    idx + 1,
                    {
                        "kind": "fill",
                        "order": oid,
                        "id": f"mut_after_filled_{oid}",
                        "ts_ns": rec["ts_ns"],
                        "event_ns": rec["event_ns"],
                        "side": rec["side"],
                        "qty": "1/1000",
                        "price": rec["price"],
                        "fee": "0",
                        "currency": rec["currency"],
                    },
                )
                return run
    return None


def _mut_cancel_ack_without_req(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "accept")
    if idx is None:
        return None
    oid = records[idx]["order"]
    records.insert(
        idx + 1,
        {"kind": "cancel_ack", "order": oid, "ts_ns": records[idx]["ts_ns"]},
    )
    return run


def _mut_double_submit(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "submit")
    if idx is None:
        return None
    records.insert(idx + 1, deepcopy(records[idx]))
    return run


def _mut_unknown_order_fill(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    records[idx]["order"] = "__nonexistent_order__"
    return run


# ---------------------------------------------------------------------------
# FAIL — Corrupted Native Checkpoints
# ---------------------------------------------------------------------------


def _mut_ckpt_metric(
    run: dict[str, Any], field: str, delta: Fraction
) -> dict[str, Any] | None:
    records = run["records"]
    for rec in records:
        if rec.get("kind") == "checkpoint" and field in rec.get("actual", {}):
            rec["actual"][field] = str(Fraction(rec["actual"][field]) + delta)
            return run
    return None


def _mut_ckpt_position(run: dict[str, Any]) -> dict[str, Any] | None:
    return _mut_ckpt_metric(run, "position", Fraction(1))


def _mut_ckpt_gross_flow(run: dict[str, Any]) -> dict[str, Any] | None:
    return _mut_ckpt_metric(run, "gross_flow", Fraction(10))


def _mut_ckpt_fees(run: dict[str, Any]) -> dict[str, Any] | None:
    return _mut_ckpt_metric(run, "fees", Fraction(1))


def _mut_ckpt_realized_gross(run: dict[str, Any]) -> dict[str, Any] | None:
    return _mut_ckpt_metric(run, "realized_gross", Fraction(5))


def _mut_ckpt_realized_net(run: dict[str, Any]) -> dict[str, Any] | None:
    return _mut_ckpt_metric(run, "realized_net", Fraction(5))


def _mut_ckpt_order_state(run: dict[str, Any]) -> dict[str, Any] | None:
    for rec in run["records"]:
        if rec.get("kind") == "checkpoint":
            orders = rec.get("actual", {}).get("orders", {})
            if orders:
                first_oid = next(iter(orders))
                cur = orders[first_oid]["state"]
                orders[first_oid]["state"] = "CANCELED" if cur != "CANCELED" else "OPEN"
                return run
    return None


def _mut_ckpt_order_exec(run: dict[str, Any]) -> dict[str, Any] | None:
    for rec in run["records"]:
        if rec.get("kind") == "checkpoint":
            orders = rec.get("actual", {}).get("orders", {})
            if orders:
                first_oid = next(iter(orders))
                orig = Fraction(orders[first_oid]["executed"])
                orders[first_oid]["executed"] = str(orig + Fraction(1, 1000))
                return run
    return None


def _mut_ckpt_ghost_order(run: dict[str, Any]) -> dict[str, Any] | None:
    for rec in run["records"]:
        if rec.get("kind") == "checkpoint" and "orders" in rec.get("actual", {}):
            rec["actual"]["orders"]["__ghost__"] = {"state": "OPEN", "executed": "0"}
            return run
    return None


# ---------------------------------------------------------------------------
# INCONCLUSIVE — Temporal, Structural, & Coverage Abstentions
# ---------------------------------------------------------------------------


def _mut_drop_checkpoint(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    if not records or records[-1].get("kind") != "checkpoint":
        return None
    records.pop()
    return run


def _mut_reorder_checkpoints(run: dict[str, Any]) -> dict[str, Any] | None:
    if len(run.get("checkpoints", [])) < 2:
        return None
    run["checkpoints"][0], run["checkpoints"][1] = (
        run["checkpoints"][1],
        run["checkpoints"][0],
    )
    return run


def _mut_unreconciled_tail(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    if not records:
        return None
    records.append(
        {
            "kind": "submit",
            "order": "__tail_order__",
            "side": 1,
            "qty": "1",
            "ts_ns": records[-1]["ts_ns"] + 1,
        }
    )
    return run


def _mut_ts_regression(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    if len(records) < 2:
        return None
    records[1]["ts_ns"] = records[0]["ts_ns"] - 10
    if "event_ns" in records[1]:
        records[1]["event_ns"] = records[1]["ts_ns"]
    return run


def _mut_fill_event_before_submit(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    submits = {
        r["order"]: r.get("event_ns", r["ts_ns"])
        for r in records
        if r.get("kind") == "submit"
    }
    for rec in records:
        if rec.get("kind") == "fill" and rec["order"] in submits:
            rec["event_ns"] = submits[rec["order"]] - 1
            return run
    return None


def _mut_event_after_obs(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    records[idx]["event_ns"] = records[idx]["ts_ns"] + 1
    return run


def _mut_missing_ckpt_field(run: dict[str, Any]) -> dict[str, Any] | None:
    for rec in run["records"]:
        if rec.get("kind") == "checkpoint" and "realized_gross" in rec.get(
            "actual", {}
        ):
            del rec["actual"]["realized_gross"]
            rec["actual"].pop("realized_net", None)
            return run
    return None


def _mut_declared_coverage_gap(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    records.pop(idx)
    run["coverage"].append("Injected coalesced response gap; fill unobservable")
    return run


def _mut_float_coercion(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "submit")
    if idx is None:
        return None
    records[idx]["qty"] = float(Fraction(records[idx]["qty"]))
    return run


# ---------------------------------------------------------------------------
# INCOMPARABLE — Unsupported Accounting / Contract Semantics
# ---------------------------------------------------------------------------


def _mut_mixed_currency(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    records[idx]["currency"] = "OTHER_CCY"
    return run


def _mut_nonpos_multiplier(run: dict[str, Any]) -> dict[str, Any] | None:
    run["multiplier"] = "0"
    return run


def _mut_unsupported_basis(run: dict[str, Any]) -> dict[str, Any] | None:
    run["basis"] = "linear_fifo"
    return run


def _mut_nonflat_init(run: dict[str, Any]) -> dict[str, Any] | None:
    run["initial_position"] = "1"
    return run


def _mut_mixed_instrument(run: dict[str, Any]) -> dict[str, Any] | None:
    records = run["records"]
    idx = _first_index(records, "fill")
    if idx is None:
        return None
    run["instrument"] = "SYM_A"
    records[idx]["instrument"] = "SYM_B"
    return run


# ---------------------------------------------------------------------------
# Canonical Mutation Registry (34 operators)
# ---------------------------------------------------------------------------

MUTATION_REGISTRY: tuple[MutationSpec, ...] = (
    MutationSpec(
        mutation_id="MUT-DUP-FILL",
        family="execution",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-03",
        preconditions="Run contains at least one fill record.",
        transformation="Duplicate the first fill record verbatim immediately after itself.",
        observability_assumptions="Fill IDs are preserved by the collector.",
        limitations="Tests duplicate-ID detection, not duplicate economic fill with distinct IDs.",
        apply_fn=_mut_dup_fill,
    ),
    MutationSpec(
        mutation_id="MUT-DROP-FILL-UNQUAL",
        family="execution",
        expected_verdict="FAIL",
        expected_invariant="INV-ACC-01",
        preconditions="Run contains at least one fill record and complete checkpoints.",
        transformation="Delete the first fill record without declaring a coverage gap.",
        observability_assumptions="Downstream checkpoints report native position/cash/orders independently of the omitted fill.",
        limitations="Undetectable if checkpoints were derived from the same incomplete fill stream (correlated source error).",
        apply_fn=_mut_drop_fill_unqual,
    ),
    MutationSpec(
        mutation_id="MUT-FILL-QTY",
        family="execution",
        expected_verdict="FAIL",
        expected_invariant="INV-ACC-01",
        preconditions="Run contains at least one fill record.",
        transformation="Halve the first fill's reported quantity while leaving checkpoints unchanged.",
        observability_assumptions="Downstream checkpoint position, gross_flow, or order executed quantity is observed.",
        limitations="Halving avoids triggering overfill so accounting/order reconciliation is tested.",
        apply_fn=_mut_fill_qty,
    ),
    MutationSpec(
        mutation_id="MUT-FILL-PRICE",
        family="execution",
        expected_verdict="FAIL",
        expected_invariant="INV-ACC-02",
        preconditions="Run contains at least one fill record.",
        transformation="Increase the first fill's price by +1 quote unit.",
        observability_assumptions="Downstream checkpoint gross_flow or realized PnL is observed.",
        limitations="Requires price perturbation * qty * multiplier > 1e-8 tolerance.",
        apply_fn=_mut_fill_price,
    ),
    MutationSpec(
        mutation_id="MUT-FILL-FEE",
        family="execution",
        expected_verdict="FAIL",
        expected_invariant="INV-ACC-03",
        preconditions="Run contains at least one fill record.",
        transformation="Increase the first fill's fee by +0.5 quote units.",
        observability_assumptions="Downstream checkpoint fees or realized_net is observed.",
        limitations="Requires fee delta > 1e-8 tolerance.",
        apply_fn=_mut_fill_fee,
    ),
    MutationSpec(
        mutation_id="MUT-FILL-SIDE-INV",
        family="execution",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-04",
        preconditions="Run contains at least one fill record.",
        transformation="Negate the first fill's side relative to its parent order.",
        observability_assumptions="Both submit side and fill side are recorded.",
        limitations="Detected immediately at fill replay before checkpoints.",
        apply_fn=_mut_fill_side_inv,
    ),
    MutationSpec(
        mutation_id="MUT-FILL-OVERFILL",
        family="execution",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-04",
        preconditions="Run contains at least one fill referencing a submitted order.",
        transformation="Set the first fill's quantity to order.limit_qty + 1.",
        observability_assumptions="Parent submit quantity is recorded.",
        limitations="Triggers lifecycle overfill violation before checkpoint checks.",
        apply_fn=_mut_fill_overfill,
    ),
    MutationSpec(
        mutation_id="MUT-FILL-AFTER-CANCEL",
        family="lifecycle",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-08",
        preconditions="Run contains a cancel_ack record with non-conflicting fill clock window.",
        transformation="Insert a small fill immediately after cancel_ack on the canceled order.",
        observability_assumptions="Cancel acknowledgment and subsequent execution are both observed.",
        limitations="Skipped when inserting a monotonic fill event_ns is impossible between neighboring fills.",
        apply_fn=_mut_fill_after_cancel,
    ),
    MutationSpec(
        mutation_id="MUT-FILL-AFTER-REJECT",
        family="lifecycle",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-08",
        preconditions="Run contains a reject record with non-conflicting fill clock window.",
        transformation="Insert a small fill immediately after reject on the rejected order.",
        observability_assumptions="Rejection callback and post-reject fill are both recorded.",
        limitations="Skipped when clock window conflicts with existing fills.",
        apply_fn=_mut_fill_after_reject,
    ),
    MutationSpec(
        mutation_id="MUT-FILL-AFTER-FILLED",
        family="lifecycle",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-08",
        preconditions="Run contains at least one order that reaches FILLED state.",
        transformation="Insert an additional fill with distinct ID immediately after the completing fill.",
        observability_assumptions="Parent submit quantity and all fills are recorded.",
        limitations="Tests post-FILLED terminal guard separately from single-fill overfill.",
        apply_fn=_mut_fill_after_filled,
    ),
    MutationSpec(
        mutation_id="MUT-CANCEL-ACK-WITHOUT-REQ",
        family="lifecycle",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-05",
        preconditions="Run contains an accept record.",
        transformation="Insert a cancel_ack immediately after accept with no intervening cancel_request.",
        observability_assumptions="Adapter records cancel_request prior to cancel_ack under Capture v1.",
        limitations="Engines with unsolicited exchange cancels must declare a gap or explicit semantics.",
        apply_fn=_mut_cancel_ack_without_req,
    ),
    MutationSpec(
        mutation_id="MUT-DOUBLE-SUBMIT",
        family="lifecycle",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-01",
        preconditions="Run contains at least one submit record.",
        transformation="Duplicate the first submit record immediately after itself.",
        observability_assumptions="Order IDs are unique per run.",
        limitations="Tests duplicate submission rejection.",
        apply_fn=_mut_double_submit,
    ),
    MutationSpec(
        mutation_id="MUT-UNKNOWN-ORDER-FILL",
        family="lifecycle",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-02",
        preconditions="Run contains at least one fill record.",
        transformation="Rewrite the first fill's order ID to an unsubmitted order identifier.",
        observability_assumptions="Every fill belongs to an order submitted within the capture horizon.",
        limitations="Tests referential integrity against the order registry.",
        apply_fn=_mut_unknown_order_fill,
    ),
    MutationSpec(
        mutation_id="MUT-CKPT-POSITION",
        family="accounting_checkpoint",
        expected_verdict="FAIL",
        expected_invariant="INV-ACC-01",
        preconditions="Run has a checkpoint reporting actual.position.",
        transformation="Add +1 to the first checkpoint's observed position.",
        observability_assumptions="Native position checkpoint is populated.",
        limitations="Single-field native accounting corruption.",
        apply_fn=_mut_ckpt_position,
    ),
    MutationSpec(
        mutation_id="MUT-CKPT-GROSS-FLOW",
        family="accounting_checkpoint",
        expected_verdict="FAIL",
        expected_invariant="INV-ACC-02",
        preconditions="Run has a checkpoint reporting actual.gross_flow.",
        transformation="Add +10 to the first checkpoint's observed gross_flow.",
        observability_assumptions="Native gross cash flow checkpoint is populated.",
        limitations="Single-field cash corruption.",
        apply_fn=_mut_ckpt_gross_flow,
    ),
    MutationSpec(
        mutation_id="MUT-CKPT-FEES",
        family="accounting_checkpoint",
        expected_verdict="FAIL",
        expected_invariant="INV-ACC-03",
        preconditions="Run has a checkpoint reporting actual.fees.",
        transformation="Add +1 to the first checkpoint's observed fees.",
        observability_assumptions="Native fee checkpoint is populated.",
        limitations="Single-field fee accumulation corruption.",
        apply_fn=_mut_ckpt_fees,
    ),
    MutationSpec(
        mutation_id="MUT-CKPT-REALIZED-GROSS",
        family="accounting_checkpoint",
        expected_verdict="FAIL",
        expected_invariant="INV-ACC-04",
        preconditions="Run has a checkpoint reporting actual.realized_gross.",
        transformation="Add +5 to the first checkpoint's observed realized_gross.",
        observability_assumptions="Native realized gross PnL checkpoint is populated.",
        limitations="Not applicable to collectors where realized_gross is unavailable (e.g. HftBacktest CE-02).",
        apply_fn=_mut_ckpt_realized_gross,
    ),
    MutationSpec(
        mutation_id="MUT-CKPT-REALIZED-NET",
        family="accounting_checkpoint",
        expected_verdict="FAIL",
        expected_invariant="INV-ACC-06",
        preconditions="Run has a checkpoint reporting actual.realized_net.",
        transformation="Add +5 to the first checkpoint's observed realized_net.",
        observability_assumptions="Native realized net PnL checkpoint is populated.",
        limitations="Not applicable where realized_net is unavailable.",
        apply_fn=_mut_ckpt_realized_net,
    ),
    MutationSpec(
        mutation_id="MUT-CKPT-ORDER-STATE",
        family="accounting_checkpoint",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-07",
        preconditions="Run has a checkpoint with at least one order in actual.orders.",
        transformation="Flip the first checkpoint order's state to a premature/incorrect state.",
        observability_assumptions="Native order table is populated at checkpoints.",
        limitations="Requires full order map observability.",
        apply_fn=_mut_ckpt_order_state,
    ),
    MutationSpec(
        mutation_id="MUT-CKPT-ORDER-EXEC",
        family="accounting_checkpoint",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-07",
        preconditions="Run has a checkpoint with at least one order in actual.orders.",
        transformation="Perturb the first checkpoint order's cumulative executed quantity by +1/1000.",
        observability_assumptions="Native cumulative executed quantities are observed.",
        limitations="Exact rational equality is checked on orders.executed.",
        apply_fn=_mut_ckpt_order_exec,
    ),
    MutationSpec(
        mutation_id="MUT-CKPT-GHOST-ORDER",
        family="accounting_checkpoint",
        expected_verdict="FAIL",
        expected_invariant="INV-ORD-07",
        preconditions="Run has a checkpoint reporting actual.orders.",
        transformation="Inject an unsubmitted ghost order entry into actual.orders.",
        observability_assumptions="Complete order submission history is captured.",
        limitations="Detects spurious orders reported by broker state.",
        apply_fn=_mut_ckpt_ghost_order,
    ),
    MutationSpec(
        mutation_id="MUT-DROP-CHECKPOINT",
        family="qualification",
        expected_verdict="INCONCLUSIVE",
        expected_invariant="INV-QUAL-04",
        preconditions="Run ends at a checkpoint record.",
        transformation="Delete the final checkpoint record while leaving run.checkpoints unchanged.",
        observability_assumptions="Required checkpoints must be declared and observed.",
        limitations="Tests abstention on incomplete checkpoint coverage.",
        apply_fn=_mut_drop_checkpoint,
    ),
    MutationSpec(
        mutation_id="MUT-REORDER-CHECKPOINTS",
        family="qualification",
        expected_verdict="INCONCLUSIVE",
        expected_invariant="INV-QUAL-04",
        preconditions="Run declares at least two checkpoints.",
        transformation="Swap the first two checkpoint IDs in run.checkpoints.",
        observability_assumptions="Checkpoint declaration order must match stream order.",
        limitations="Requires >= 2 checkpoints.",
        apply_fn=_mut_reorder_checkpoints,
    ),
    MutationSpec(
        mutation_id="MUT-UNRECONCILED-TAIL",
        family="qualification",
        expected_verdict="INCONCLUSIVE",
        expected_invariant="INV-QUAL-04",
        preconditions="Run contains at least one record.",
        transformation="Append a submit record after the final checkpoint.",
        observability_assumptions="Evidence horizon must end at a required checkpoint.",
        limitations="Ensures trailing unobserved activity cannot silently PASS.",
        apply_fn=_mut_unreconciled_tail,
    ),
    MutationSpec(
        mutation_id="MUT-TS-REGRESSION",
        family="temporal",
        expected_verdict="INCONCLUSIVE",
        expected_invariant="INV-CLK-02",
        preconditions="Run contains at least two records.",
        transformation="Set record[1].ts_ns strictly below record[0].ts_ns.",
        observability_assumptions="Observation clock must be nondecreasing.",
        limitations="Tests clock qualification abstention.",
        apply_fn=_mut_ts_regression,
    ),
    MutationSpec(
        mutation_id="MUT-FILL-EVENT-BEFORE-SUBMIT",
        family="temporal",
        expected_verdict="INCONCLUSIVE",
        expected_invariant="INV-CLK-05",
        preconditions="Run contains a fill for a submitted order.",
        transformation="Set the first fill's event_ns strictly before its order's submission source time.",
        observability_assumptions="Fill source times and submission times share a normalized clock.",
        limitations="Tests causal timestamp qualification.",
        apply_fn=_mut_fill_event_before_submit,
    ),
    MutationSpec(
        mutation_id="MUT-EVENT-AFTER-OBS",
        family="temporal",
        expected_verdict="INCONCLUSIVE",
        expected_invariant="INV-CLK-03",
        preconditions="Run contains at least one fill record.",
        transformation="Set the first fill's event_ns = ts_ns + 1 (future source event).",
        observability_assumptions="Normalized clock guarantees event_ns <= ts_ns.",
        limitations="Tests source-vs-observation clock qualification.",
        apply_fn=_mut_event_after_obs,
    ),
    MutationSpec(
        mutation_id="MUT-MISSING-CKPT-FIELD",
        family="qualification",
        expected_verdict="INCONCLUSIVE",
        expected_invariant="INV-QUAL-05",
        preconditions="Run has a checkpoint reporting actual.realized_gross and no prior failure.",
        transformation="Omit realized_gross and realized_net from the first checkpoint.",
        observability_assumptions="Unavailable observations are omitted rather than coerced to zero.",
        limitations="On a failing baseline trace, an existing contradiction still yields FAIL.",
        apply_fn=_mut_missing_ckpt_field,
    ),
    MutationSpec(
        mutation_id="MUT-DECLARED-COVERAGE-GAP",
        family="qualification",
        expected_verdict="INCONCLUSIVE",
        expected_invariant="INV-QUAL-03",
        preconditions="Run contains at least one fill record.",
        transformation="Delete the first fill and append a capture-gap reason to run.coverage.",
        observability_assumptions="Collector explicitly declares coalesced/dropped responses.",
        limitations="Tests correct abstention on declared incomplete evidence.",
        apply_fn=_mut_declared_coverage_gap,
    ),
    MutationSpec(
        mutation_id="MUT-FLOAT-COERCION",
        family="qualification",
        expected_verdict="INCONCLUSIVE",
        expected_invariant="INV-QUAL-01",
        preconditions="Run contains at least one submit record.",
        transformation="Replace the first submit's exact string qty with a JSON float.",
        observability_assumptions="Exact rational encoding is required for accounting fields.",
        limitations="Prevents binary floating-point representation ambiguity.",
        apply_fn=_mut_float_coercion,
    ),
    MutationSpec(
        mutation_id="MUT-MIXED-CURRENCY",
        family="semantics",
        expected_verdict="INCOMPARABLE",
        expected_invariant="INV-QUAL-06",
        preconditions="Run contains at least one fill record.",
        transformation="Change the first fill's fee currency to 'OTHER_CCY'.",
        observability_assumptions="Capture v1 supports only single-currency fees matching quote currency.",
        limitations="Multi-currency fee conversion is outside Capture v1.",
        apply_fn=_mut_mixed_currency,
    ),
    MutationSpec(
        mutation_id="MUT-NONPOS-MULTIPLIER",
        family="semantics",
        expected_verdict="INCOMPARABLE",
        expected_invariant="INV-QUAL-06",
        preconditions="Any valid run.",
        transformation="Set run.multiplier to '0'.",
        observability_assumptions="Capture v1 requires a strictly positive linear multiplier.",
        limitations="Zero or inverse contracts are out of scope.",
        apply_fn=_mut_nonpos_multiplier,
    ),
    MutationSpec(
        mutation_id="MUT-UNSUPPORTED-BASIS",
        family="semantics",
        expected_verdict="INCOMPARABLE",
        expected_invariant="INV-QUAL-06",
        preconditions="Any valid run.",
        transformation="Set run.basis to 'linear_fifo'.",
        observability_assumptions="Capture v1 supports only linear_average_cost.",
        limitations="FIFO/LIFO accounting requires a versioned contract extension.",
        apply_fn=_mut_unsupported_basis,
    ),
    MutationSpec(
        mutation_id="MUT-NONFLAT-INIT",
        family="semantics",
        expected_verdict="INCOMPARABLE",
        expected_invariant="INV-QUAL-06",
        preconditions="Any valid run.",
        transformation="Set run.initial_position to '1'.",
        observability_assumptions="Capture v1 requires flat initial inventory.",
        limitations="Nonflat starts require carrying-basis initialization semantics.",
        apply_fn=_mut_nonflat_init,
    ),
    MutationSpec(
        mutation_id="MUT-MIXED-INSTRUMENT",
        family="semantics",
        expected_verdict="INCOMPARABLE",
        expected_invariant="INV-QUAL-06",
        preconditions="Run contains at least one fill record.",
        transformation="Set run.instrument='SYM_A' and record.instrument='SYM_B' on the first fill.",
        observability_assumptions="Capture v1 verifies one instrument per run.",
        limitations="Multi-instrument portfolio runs must be split or use a future contract version.",
        apply_fn=_mut_mixed_instrument,
    ),
)

MUTATION_BY_ID: dict[str, MutationSpec] = {m.mutation_id: m for m in MUTATION_REGISTRY}


def apply_all_applicable(
    run: dict[str, Any],
) -> list[tuple[MutationSpec, dict[str, Any]]]:
    """Return every mutation whose preconditions hold on `run`."""
    results: list[tuple[MutationSpec, dict[str, Any]]] = []
    for spec in MUTATION_REGISTRY:
        mutated = spec.apply(run)
        if mutated is not None:
            results.append((spec, mutated))
    return results
