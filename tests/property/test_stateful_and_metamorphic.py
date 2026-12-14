"""Property-based, stateful, and metamorphic conformance tests (Track B, M3.2).

Uses Hypothesis to cross-check the production verifier (`rift.conformance.verify_run`)
against the structurally isolated lot-pool reference oracle
(`tests.reference.reference_oracle.evaluate_run`) and to verify seven explicitly
scoped metamorphic relations and invalid-scenario controls.
"""

from __future__ import annotations

from copy import deepcopy
from fractions import Fraction

from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from rift.conformance import verify_run
from rift.mutations import MUTATION_REGISTRY, apply_all_applicable
from rift.scenarios import ScenarioConfig, generate_qualified_run
from tests.reference.reference_oracle import ReferenceState, apply_event, evaluate_run

# ---------------------------------------------------------------------------
# 1. Hypothesis Stateful Machine: Production Verifier vs Independent Reference
# ---------------------------------------------------------------------------


class DualOracleStateMachine(RuleBasedStateMachine):
    """Generates interleaved order lifecycles and asserts dual-oracle equivalence."""

    def __init__(self) -> None:
        super().__init__()
        self.multiplier = Fraction(1)
        self.ref = ReferenceState(multiplier=self.multiplier)
        self.records: list[dict] = []
        self.checkpoints: list[str] = []
        self.submit_times: dict[str, int] = {}
        self.ts_ns = 100
        self.last_fill_ev = 100
        self.order_seq = 0
        self.fill_seq = 0

    def _next_ts(self, delta: int) -> int:
        self.ts_ns += delta
        return self.ts_ns

    def _snapshot_and_check(self) -> None:
        cid = f"cp_{len(self.checkpoints) + 1}"
        metrics = self.ref.metrics()
        actual = {
            **{k: str(v) for k, v in metrics.items()},
            "orders": self.ref.public_orders(),
        }
        cp_rec = {
            "kind": "checkpoint",
            "id": cid,
            "ts_ns": self._next_ts(1),
            "actual": actual,
        }
        run = {
            "basis": "linear_average_cost",
            "multiplier": str(self.multiplier),
            "currency": "USD",
            "coverage": [],
            "checkpoints": [*self.checkpoints, cid],
            "records": [*self.records, cp_rec],
        }
        prod = verify_run(run)
        ref_verdict = evaluate_run(run)
        assert prod["status"] == "PASS", prod
        assert ref_verdict["status"] == "PASS", ref_verdict
        assert prod["snapshots"] == ref_verdict["snapshots"]

    @rule(
        mult=st.sampled_from(
            [Fraction(1), Fraction(2), Fraction(1, 2), Fraction(5, 2), Fraction(1, 3)]
        )
    )
    @precondition(lambda self: not self.records)
    def choose_multiplier(self, mult: Fraction) -> None:
        self.multiplier = mult
        self.ref = ReferenceState(multiplier=mult)

    @rule(
        side=st.sampled_from([-1, 1]),
        qty_num=st.integers(1, 40),
        qty_den=st.sampled_from([1, 2, 4]),
        dt=st.integers(1, 20),
    )
    def submit_order(self, side: int, qty_num: int, qty_den: int, dt: int) -> None:
        self.order_seq += 1
        oid = f"o{self.order_seq}"
        ts = self._next_ts(dt)
        rec = {
            "kind": "submit",
            "order": oid,
            "ts_ns": ts,
            "side": side,
            "qty": str(Fraction(qty_num, qty_den)),
        }
        self.ref = apply_event(self.ref, rec)
        self.records.append(rec)
        self.submit_times[oid] = ts

    @precondition(
        lambda self: any(snap.state == "SUBMITTED" for _, snap in self.ref.orders)
    )
    @rule(data=st.data(), rejected=st.booleans(), dt=st.integers(0, 10))
    def ack_submission(self, data: st.DataObject, rejected: bool, dt: int) -> None:
        candidates = [oid for oid, snap in self.ref.orders if snap.state == "SUBMITTED"]
        oid = data.draw(st.sampled_from(candidates))
        rec = {
            "kind": "reject" if rejected else "accept",
            "order": oid,
            "ts_ns": self._next_ts(dt),
        }
        self.ref = apply_event(self.ref, rec)
        self.records.append(rec)

    @precondition(
        lambda self: any(
            snap.state in {"SUBMITTED", "OPEN", "PARTIAL"}
            for _, snap in self.ref.orders
        )
    )
    @rule(
        data=st.data(),
        price_num=st.integers(1, 2000),
        price_den=st.sampled_from([1, 2, 4, 10]),
        fee_ticks=st.integers(-50, 50),
        dt=st.integers(0, 15),
    )
    def execute_fill(
        self,
        data: st.DataObject,
        price_num: int,
        price_den: int,
        fee_ticks: int,
        dt: int,
    ) -> None:
        candidates = [
            (oid, snap)
            for oid, snap in self.ref.orders
            if snap.state in {"SUBMITTED", "OPEN", "PARTIAL"}
        ]
        oid, snap = data.draw(st.sampled_from(candidates))
        rem = snap.limit_qty - snap.executed
        part = data.draw(st.sampled_from([Fraction(1, 4), Fraction(1, 2), Fraction(1)]))
        qty = rem if part == 1 else rem * part
        ts = self._next_ts(dt)
        min_ev = max(self.last_fill_ev, self.submit_times[oid])
        if ts < min_ev:
            self.ts_ns = min_ev
            ts = min_ev
        ev = data.draw(st.integers(min_ev, ts))
        self.last_fill_ev = ev
        self.fill_seq += 1
        rec = {
            "kind": "fill",
            "order": oid,
            "id": f"f{self.fill_seq}",
            "ts_ns": ts,
            "event_ns": ev,
            "side": snap.side,
            "qty": str(qty),
            "price": str(Fraction(price_num, price_den)),
            "fee": str(Fraction(fee_ticks, 100)),
            "currency": "USD",
        }
        self.ref = apply_event(self.ref, rec)
        self.records.append(rec)

    @precondition(
        lambda self: any(
            snap.state in {"OPEN", "PARTIAL"} and not snap.pending_cancel
            for _, snap in self.ref.orders
        )
    )
    @rule(data=st.data(), dt=st.integers(0, 10))
    def request_cancel(self, data: st.DataObject, dt: int) -> None:
        candidates = [
            oid
            for oid, snap in self.ref.orders
            if snap.state in {"OPEN", "PARTIAL"} and not snap.pending_cancel
        ]
        oid = data.draw(st.sampled_from(candidates))
        rec = {"kind": "cancel_request", "order": oid, "ts_ns": self._next_ts(dt)}
        self.ref = apply_event(self.ref, rec)
        self.records.append(rec)

    @precondition(lambda self: any(snap.pending_cancel for _, snap in self.ref.orders))
    @rule(data=st.data(), accept_cancel=st.booleans(), dt=st.integers(0, 10))
    def respond_cancel(self, data: st.DataObject, accept_cancel: bool, dt: int) -> None:
        candidates = [
            (oid, snap) for oid, snap in self.ref.orders if snap.pending_cancel
        ]
        oid, snap = data.draw(st.sampled_from(candidates))
        kind = (
            "cancel_ack"
            if (accept_cancel and snap.state != "FILLED")
            else "cancel_reject"
        )
        rec = {"kind": kind, "order": oid, "ts_ns": self._next_ts(dt)}
        self.ref = apply_event(self.ref, rec)
        self.records.append(rec)

    @precondition(
        lambda self: bool(self.records) and self.records[-1]["kind"] != "checkpoint"
    )
    @rule()
    def record_checkpoint(self) -> None:
        cid = f"cp_{len(self.checkpoints) + 1}"
        metrics = self.ref.metrics()
        rec = {
            "kind": "checkpoint",
            "id": cid,
            "ts_ns": self._next_ts(1),
            "actual": {
                **{k: str(v) for k, v in metrics.items()},
                "orders": self.ref.public_orders(),
            },
        }
        self.checkpoints.append(cid)
        self.records.append(rec)

    @invariant()
    def production_matches_reference(self) -> None:
        self._snapshot_and_check()


TestDualOracleStateful = DualOracleStateMachine.TestCase
TestDualOracleStateful.settings = settings(
    max_examples=80,
    stateful_step_count=30,
    derandomize=True,
    database=None,
    deadline=None,
)


# ---------------------------------------------------------------------------
# 2. Metamorphic Relations with Formal Preconditions
# ---------------------------------------------------------------------------


def _recompute_checkpoints_with_reference(run: dict) -> dict:
    """Populate exact checkpoint actuals using the independent reference oracle."""
    out = deepcopy(run)
    state = ReferenceState(multiplier=Fraction(out["multiplier"]))
    for rec in out["records"]:
        if rec["kind"] != "checkpoint":
            state = apply_event(state, rec)
        else:
            metrics = state.metrics()
            rec["actual"] = {
                **{k: str(v) for k, v in metrics.items()},
                "orders": state.public_orders(),
            }
    return out


@settings(max_examples=120, derandomize=True, database=None, deadline=None)
@given(
    seed=st.integers(10_000, 15_000),
    split_parts=st.integers(2, 5),
)
def test_metamorphic_fill_splitting_preserves_accounting(seed: int, split_parts: int):
    """MR-1: Splitting a fill at identical price & partitioned fees preserves all checkpoints.

    Precondition: same order, same price, positive sub-quantities summing to original qty,
    sub-fees summing to original fee, no intermediate checkpoint inside the split, identical
    or nondecreasing timestamps preserving clock monotonicity.
    """
    base = generate_qualified_run(seed)
    fill_indices = [i for i, r in enumerate(base["records"]) if r["kind"] == "fill"]
    if not fill_indices:
        return
    idx = fill_indices[0]
    transformed = deepcopy(base)
    orig = transformed["records"].pop(idx)
    qty = Fraction(orig["qty"])
    fee = Fraction(orig["fee"])
    part_qty = qty / split_parts
    part_fee = fee / split_parts
    inserted = [
        {
            **orig,
            "id": f"{orig['id']}__part_{p}",
            "qty": str(part_qty),
            "fee": str(part_fee),
        }
        for p in range(split_parts)
    ]
    transformed["records"][idx:idx] = inserted

    v_base = verify_run(base)
    v_split = verify_run(transformed)
    assert v_base["status"] == v_split["status"] == "PASS"
    assert v_base["snapshots"] == v_split["snapshots"]
    assert evaluate_run(transformed)["snapshots"] == v_base["snapshots"]


@settings(max_examples=120, derandomize=True, database=None, deadline=None)
@given(
    seed=st.integers(10_000, 15_000),
    shift_ticks=st.integers(-500, 500),
)
def test_metamorphic_fee_repartition_between_checkpoints_preserves_totals(
    seed: int, shift_ticks: int
):
    """MR-2: Shifting fee +delta/-delta between two fills in the same checkpoint interval.

    Precondition: both fills lie strictly between the same consecutive checkpoints (no
    checkpoint intervenes between them) so checkpoint-observed cumulative fees are invariant.
    """
    base = generate_qualified_run(seed)
    recs = base["records"]
    # Find two fills in the same checkpoint segment
    segment_fills: list[int] = []
    pair: tuple[int, int] | None = None
    for i, r in enumerate(recs):
        if r["kind"] == "fill":
            segment_fills.append(i)
            if len(segment_fills) >= 2:
                pair = (segment_fills[0], segment_fills[1])
                break
        elif r["kind"] == "checkpoint":
            segment_fills.clear()
    if pair is None:
        return

    i, j = pair
    delta = Fraction(shift_ticks, 100)
    transformed = deepcopy(base)
    transformed["records"][i]["fee"] = str(Fraction(recs[i]["fee"]) + delta)
    transformed["records"][j]["fee"] = str(Fraction(recs[j]["fee"]) - delta)

    v_base = verify_run(base)
    v_trans = verify_run(transformed)
    assert v_base["status"] == v_trans["status"] == "PASS"
    assert v_base["snapshots"] == v_trans["snapshots"]


@settings(max_examples=120, derandomize=True, database=None, deadline=None)
@given(
    seed=st.integers(10_000, 15_000),
    offset=st.integers(-10_000_000, 10_000_000),
    scale=st.integers(1, 100),
)
def test_metamorphic_affine_timestamp_translation_preserves_verdict(
    seed: int, offset: int, scale: int
):
    """MR-3: Affine monotone timestamp remapping `t' = scale*t + offset` (scale > 0).

    Precondition: strictly order-preserving integer affine map preserves `ts_ns`
    nondecreasing order, `event_ns <= ts_ns`, fill `event_ns` monotonicity, and causality.
    """
    base = generate_qualified_run(seed)
    transformed = deepcopy(base)
    for rec in transformed["records"]:
        rec["ts_ns"] = rec["ts_ns"] * scale + offset
        if "event_ns" in rec:
            rec["event_ns"] = rec["event_ns"] * scale + offset

    v_base = verify_run(base)
    v_trans = verify_run(transformed)
    assert v_base == v_trans
    assert evaluate_run(transformed)["status"] == "PASS"


@settings(max_examples=120, derandomize=True, database=None, deadline=None)
@given(
    seed=st.integers(10_000, 15_000),
    k=st.sampled_from([Fraction(2), Fraction(3), Fraction(1, 2), Fraction(5, 4)]),
)
def test_metamorphic_quantity_and_fee_scaling_preserves_linear_ratios(
    seed: int, k: Fraction
):
    """MR-4: Scaling all order quantities, fill quantities, and fees by k > 0.

    Precondition: exact rational scaling of submit qty, fill qty, and fee by positive k
    scales position, gross_flow, fees, realized_gross, realized_net, and order executed by k.
    """
    base = generate_qualified_run(seed)
    scaled = deepcopy(base)
    for rec in scaled["records"]:
        if rec["kind"] in {"submit", "fill"}:
            rec["qty"] = str(Fraction(rec["qty"]) * k)
        if rec["kind"] == "fill":
            rec["fee"] = str(Fraction(rec["fee"]) * k)
        if rec["kind"] == "checkpoint":
            actual = rec["actual"]
            for field in (
                "position",
                "gross_flow",
                "fees",
                "realized_gross",
                "realized_net",
            ):
                actual[field] = str(Fraction(actual[field]) * k)
            for info in actual["orders"].values():
                info["executed"] = str(Fraction(info["executed"]) * k)

    v_base = verify_run(base)
    v_scaled = verify_run(scaled)
    assert v_base["status"] == v_scaled["status"] == "PASS"
    for s_base, s_scaled in zip(
        v_base["snapshots"], v_scaled["snapshots"], strict=True
    ):
        for field in (
            "position",
            "gross_flow",
            "fees",
            "realized_gross",
            "realized_net",
        ):
            assert Fraction(s_scaled[field]) == Fraction(s_base[field]) * k
        for oid, info in s_base["orders"].items():
            assert s_scaled["orders"][oid]["state"] == info["state"]
            assert (
                Fraction(s_scaled["orders"][oid]["executed"])
                == Fraction(info["executed"]) * k
            )


@settings(max_examples=120, derandomize=True, database=None, deadline=None)
@given(
    seed=st.integers(10_000, 15_000),
    m=st.sampled_from([Fraction(2), Fraction(5), Fraction(1, 3), Fraction(7, 2)]),
)
def test_metamorphic_multiplier_and_fee_scaling_leaves_position_invariant(
    seed: int, m: Fraction
):
    """MR-5: Scaling contract multiplier and fees by m > 0 preserves position & orders.

    Precondition: exact rational scaling of run.multiplier and fill.fee by m > 0 leaves
    position and order states/executed unchanged while scaling cash flow, fees, and PnL by m.
    """
    base = generate_qualified_run(seed)
    scaled = deepcopy(base)
    scaled["multiplier"] = str(Fraction(scaled["multiplier"]) * m)
    for rec in scaled["records"]:
        if rec["kind"] == "fill":
            rec["fee"] = str(Fraction(rec["fee"]) * m)
        elif rec["kind"] == "checkpoint":
            actual = rec["actual"]
            for field in ("gross_flow", "fees", "realized_gross", "realized_net"):
                actual[field] = str(Fraction(actual[field]) * m)

    v_base = verify_run(base)
    v_scaled = verify_run(scaled)
    assert v_base["status"] == v_scaled["status"] == "PASS"
    for s_base, s_scaled in zip(
        v_base["snapshots"], v_scaled["snapshots"], strict=True
    ):
        assert s_scaled["position"] == s_base["position"]
        assert s_scaled["orders"] == s_base["orders"]
        for field in ("gross_flow", "fees", "realized_gross", "realized_net"):
            assert Fraction(s_scaled[field]) == Fraction(s_base[field]) * m


@settings(max_examples=120, derandomize=True, database=None, deadline=None)
@given(seed=st.integers(10_000, 15_000))
def test_metamorphic_long_short_sign_reflection_symmetry(seed: int):
    """MR-6: Negating every submit/fill side negates position, gross_flow, realized_gross.

    Precondition: identical prices, quantities, multiplier, and fees under negated sides
    map (pos, flow, fees, rg, rn) -> (-pos, -flow, fees, -rg, -rg - fees).
    """
    base = generate_qualified_run(seed)
    mirrored = deepcopy(base)
    for rec in mirrored["records"]:
        if rec["kind"] in {"submit", "fill"}:
            rec["side"] = -rec["side"]
        elif rec["kind"] == "checkpoint":
            actual = rec["actual"]
            pos = -Fraction(actual["position"])
            flow = -Fraction(actual["gross_flow"])
            fees = Fraction(actual["fees"])
            rg = -Fraction(actual["realized_gross"])
            actual["position"] = str(pos)
            actual["gross_flow"] = str(flow)
            actual["realized_gross"] = str(rg)
            actual["realized_net"] = str(rg - fees)

    v_base = verify_run(base)
    v_mir = verify_run(mirrored)
    assert v_base["status"] == v_mir["status"] == "PASS"
    assert evaluate_run(mirrored)["snapshots"] == v_mir["snapshots"]


@settings(max_examples=100, derandomize=True, database=None, deadline=None)
@given(seed=st.integers(10_000, 15_000))
def test_metamorphic_inserting_independent_rejected_order_preserves_accounting(
    seed: int,
):
    """MR-7: Inserting an independent unfilled rejected order preserves all 5 financial metrics.

    Precondition: the inserted submit+reject pair has a fresh order ID, valid nondecreasing
    timestamps inside the horizon, and zero fills; financial metrics at every checkpoint
    are strictly invariant while only the order map gains the rejected order.
    """
    base = generate_qualified_run(seed)
    augmented = deepcopy(base)
    first_ts = augmented["records"][0]["ts_ns"]
    augmented["records"][0:0] = [
        {
            "kind": "submit",
            "order": "__independent_rejected__",
            "ts_ns": first_ts - 2,
            "side": 1,
            "qty": "5",
        },
        {
            "kind": "reject",
            "order": "__independent_rejected__",
            "ts_ns": first_ts - 1,
        },
    ]
    for rec in augmented["records"]:
        if rec["kind"] == "checkpoint":
            rec["actual"]["orders"]["__independent_rejected__"] = {
                "state": "REJECTED",
                "executed": "0",
            }

    v_base = verify_run(base)
    v_aug = verify_run(augmented)
    assert v_base["status"] == v_aug["status"] == "PASS"
    for sb, sa in zip(v_base["snapshots"], v_aug["snapshots"], strict=True):
        for field in (
            "position",
            "gross_flow",
            "fees",
            "realized_gross",
            "realized_net",
        ):
            assert sa[field] == sb[field]


# ---------------------------------------------------------------------------
# 3. Trace Mutation Registry Exhaustiveness on Generated Scenarios
# ---------------------------------------------------------------------------


def test_all_34_mutation_operators_trigger_expected_verdicts_across_dev_seeds():
    """Verify every single mutation in MUTATION_REGISTRY fires and matches both oracles."""
    triggered: dict[str, int] = {m.mutation_id: 0 for m in MUTATION_REGISTRY}
    cfg = ScenarioConfig(
        min_orders=4, max_orders=8, min_checkpoints=2, max_checkpoints=3
    )

    for seed in range(10_000, 10_040):
        clean = generate_qualified_run(seed, cfg)
        assert verify_run(clean)["status"] == "PASS"
        assert evaluate_run(clean)["status"] == "PASS"
        for spec, mutated in apply_all_applicable(clean):
            prod = verify_run(mutated)
            ref = evaluate_run(mutated)
            assert prod["status"] == spec.expected_verdict, (
                f"{spec.mutation_id} seed={seed}: prod={prod}"
            )
            assert ref["status"] == spec.expected_verdict, (
                f"{spec.mutation_id} seed={seed}: ref={ref}"
            )
            triggered[spec.mutation_id] += 1

    # Every single one of the 34 mutation operators must be exercised at least once
    never_triggered = [mid for mid, count in triggered.items() if count == 0]
    assert not never_triggered, f"Mutations never triggered: {never_triggered}"
