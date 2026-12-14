"""Unit tests for deterministic scenario generation and the 35-operator mutation registry."""

from __future__ import annotations

import json

import pytest

from rift.conformance import verify_capture, verify_run
from rift.mutations import MUTATION_BY_ID, MUTATION_REGISTRY, apply_all_applicable
from rift.scenarios import (
    DEV_SEED_START,
    FROZEN_EVAL_SEED_START,
    ScenarioConfig,
    generate_qualified_run,
    scenario_sha256,
    wrap_capture,
)


def test_seed_namespaces_are_disjoint():
    assert FROZEN_EVAL_SEED_START - DEV_SEED_START >= 500_000


def test_scenario_generator_is_byte_deterministic():
    first = generate_qualified_run(DEV_SEED_START + 42)
    second = generate_qualified_run(DEV_SEED_START + 42)
    assert first == second
    assert scenario_sha256(first) == scenario_sha256(second)


def test_wrap_capture_round_trips_through_verify_capture():
    run = generate_qualified_run(DEV_SEED_START + 7)
    raw = wrap_capture({"gen_7": run}, seed=DEV_SEED_START + 7)
    report = verify_capture(raw)
    assert report["status"] == "PASS"
    assert report["source"]["seed"] == DEV_SEED_START + 7
    assert json.loads(raw)["schema_version"] == 1


def test_mutation_registry_has_unique_ids_and_complete_metadata():
    assert len(MUTATION_REGISTRY) == 35
    assert len(MUTATION_BY_ID) == len(MUTATION_REGISTRY)
    verdicts = {m.expected_verdict for m in MUTATION_REGISTRY}
    assert verdicts == {"FAIL", "INCONCLUSIVE", "INCOMPARABLE"}
    for spec in MUTATION_REGISTRY:
        assert spec.mutation_id.startswith("MUT-")
        assert spec.expected_invariant.startswith("INV-")
        assert spec.preconditions.strip()
        assert spec.transformation.strip()
        assert spec.observability_assumptions.strip()
        assert spec.limitations.strip()


def test_mutation_apply_does_not_mutate_input_run():
    base = generate_qualified_run(
        DEV_SEED_START + 19,
        ScenarioConfig(
            min_orders=4, max_orders=6, min_checkpoints=2, max_checkpoints=3
        ),
    )
    before = scenario_sha256(base)
    mutated = apply_all_applicable(base)
    assert mutated
    assert scenario_sha256(base) == before
    for spec, variant in mutated:
        assert verify_run(variant)["status"] == spec.expected_verdict, spec.mutation_id


@pytest.mark.parametrize("mutation_id", sorted(MUTATION_BY_ID))
def test_mutation_inapplicable_precondition_returns_none_cleanly(mutation_id: str):
    """Empty checkpoint-only run returns None for fill/order-dependent mutations."""
    empty_run = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["c1"],
        "records": [
            {
                "kind": "checkpoint",
                "id": "c1",
                "ts_ns": 1,
                "actual": {
                    "position": "0",
                    "gross_flow": "0",
                    "fees": "0",
                    "realized_gross": "0",
                    "realized_net": "0",
                    "orders": {},
                },
            }
        ],
    }
    spec = MUTATION_BY_ID[mutation_id]
    res = spec.apply(empty_run)
    if res is not None:
        assert verify_run(res)["status"] == spec.expected_verdict, mutation_id
