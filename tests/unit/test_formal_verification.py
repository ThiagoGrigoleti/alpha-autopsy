"""Unit tests for M4.2 formal verification, 3rd oracle isolation, and bounded model checking."""

from __future__ import annotations

import ast
from fractions import Fraction
from pathlib import Path

from experiments.m4_formal.accounting_bmc import run_accounting_bmc
from experiments.m4_formal.epoch_conservation_oracle import (
    Fill,
    evaluate_fills_epoch_conservation,
)
from experiments.m4_formal.lifecycle_bmc import (
    run_multi_order_interleaved_bmc,
    run_single_order_bmc,
)

ROOT = Path(__file__).resolve().parents[2]


def test_epoch_conservation_oracle_has_zero_rift_or_reference_imports():
    """Verify structural isolation of the third accounting oracle via AST inspection."""
    src = (ROOT / "experiments/m4_formal/epoch_conservation_oracle.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(src)
    forbidden = {"rift", "tests"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in forbidden
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] not in forbidden


def test_epoch_conservation_oracle_multi_epoch_reversal_and_reopen():
    """Hand-derived multi-epoch scenario with adds, partial close, reversal, flatten, reopen."""
    fills = (
        Fill(1, Fraction(4), Fraction(100), Fraction("0.4")),  # +4 @ 100
        Fill(1, Fraction(2), Fraction(112), Fraction("0.2")),  # +6 @ avg 104
        Fill(
            -1, Fraction(3), Fraction(110), Fraction("0.3")
        ),  # partial close 3 -> +3 @ 104, rg=+18*2=+36
        Fill(
            -1, Fraction(5), Fraction(100), Fraction("0.5")
        ),  # reverse +3->-2 @ 100, rg+= -12*2=-24 => +12
        Fill(
            1, Fraction(2), Fraction(95), Fraction("0.2")
        ),  # flatten -2->0, rg+= +10*2=+20 => +32
        Fill(1, Fraction(1), Fraction(105), Fraction("0.1")),  # reopen +1 @ 105
    )
    snap = evaluate_fills_epoch_conservation(fills, Fraction(2))
    assert snap.position == Fraction(1)
    assert snap.carrying_cost == Fraction(105)
    assert snap.realized_gross == Fraction(32)
    assert snap.fees == Fraction("1.7")
    assert snap.realized_net == Fraction("30.3")
    assert snap.epoch_count == 3


def test_single_order_lifecycle_bmc_exhaustive():
    res = run_single_order_bmc(max_limit_qty=4)
    assert res["all_properties_verified"] is True, res
    assert res["counterexample_count"] == 0
    assert res["reachable_control_states_count"] == 9
    assert res["explored_states"] >= 20
    assert res["explored_transitions"] >= 200


def test_multi_order_interleaved_lifecycle_bmc_exhaustive():
    res = run_multi_order_interleaved_bmc(num_orders=2, limit_qty=2)
    assert res["all_properties_verified"] is True, res
    assert res["counterexample_count"] == 0
    # 11 distinct (state, pending_cancel, executed) states per Q=2 order (unsubmitted + 9 control states,
    # with CANCELED split into executed=0 and executed=1) => 11^2 = 121 reachable product states
    assert res["explored_states"] == 121
    assert res["explored_transitions"] >= 1000


def test_three_oracle_accounting_bmc_exhaustive():
    res = run_accounting_bmc(max_len_full=3, include_len4_reversals=False)
    assert res["all_properties_verified"] is True, res
    assert res["counterexample_count"] == 0
    assert res["sequences_checked"] >= 2000
    assert res["metamorphic_relations_checked"] >= 1000
    assert res["regimes_exercised"]["reversals"] > 0
    assert res["regimes_exercised"]["partial_closes"] > 0
    assert res["regimes_exercised"]["exact_flattens"] > 0
    assert res["regimes_exercised"]["reopens_after_flat"] > 0
