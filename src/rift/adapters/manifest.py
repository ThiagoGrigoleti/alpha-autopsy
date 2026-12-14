"""Versioned machine-readable engine capability manifests (Track E, M3.4).

Declares verified capture capabilities, observability boundaries, timestamp and
fee semantics, and known capture limitations for each supported simulator
without importing any engine packages into the core verifier.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

CAPABILITY_MANIFEST_VERSION = 1


@dataclass(frozen=True)
class EngineCapability:
    """Versioned capability declaration for one pinned simulator adapter."""

    engine: str
    pinned_version: str
    license_spdx: str
    python_requires: str
    supported_order_types: tuple[str, ...]
    supported_accounting_conventions: tuple[str, ...]
    fill_observability: str
    native_checkpoint_availability: dict[str, str]
    order_lifecycle_coverage: tuple[str, ...]
    timestamp_semantics: str
    fee_and_currency_semantics: str
    known_capture_limitations: tuple[str, ...]
    reproducibility_status: str
    supports_partial_fills: bool
    supports_reversals: bool
    supports_short_selling: bool
    supports_post_only_reject: bool

    def available_checkpoint_fields(self) -> frozenset[str]:
        return frozenset(
            field
            for field, status in self.native_checkpoint_availability.items()
            if status != "unavailable"
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


ENGINE_CAPABILITIES: dict[str, EngineCapability] = {
    "hftbacktest": EngineCapability(
        engine="hftbacktest",
        pinned_version="2.4.4",
        license_spdx="MIT",
        python_requires=">=3.11,<3.13",
        supported_order_types=("LIMIT",),
        supported_accounting_conventions=("linear_average_cost",),
        fill_observability=(
            "polled_order_cache_delta: leaves_qty delta cross-checked against "
            "exec_qty and order_latency receipt tuple; coalesced responses declared as coverage gaps"
        ),
        native_checkpoint_availability={
            "position": "native (state_values.position)",
            "gross_flow": "native (state_values.balance)",
            "fees": "native (state_values.fee)",
            "realized_gross": "unavailable",
            "realized_net": "unavailable",
            "orders": "native_polled (orders cache leaves_qty & status)",
        },
        order_lifecycle_coverage=(
            "submit",
            "accept",
            "fill",
            "cancel_request",
            "cancel_ack",
        ),
        timestamp_semantics=(
            "Integer relative simulation nanoseconds: local current_timestamp as ts_ns, "
            "order.exch_timestamp as event_ns with explicit entry/response latency model"
        ),
        fee_and_currency_semantics=(
            "Single synthetic quote currency; per-fill fee derived from fixture maker/taker rates "
            "while native aggregate fee is reconciled independently from state_values.fee"
        ),
        known_capture_limitations=(
            "Coalesced order responses within one poll window hide individual fills and must abstain (INCONCLUSIVE).",
            "Native realized_gross and realized_net PnL are unavailable in state_values; non-failing runs abstain on PnL fields.",
            "Known native partial-fill accounting defect (upstream issue #316): local state_values omits partial fill chunks until full fill.",
            "L3 FIFO depth is rejected by Python builder when combined with PartialFillExchange.",
        ),
        reproducibility_status="verified_byte_identical_two_process_windows_py312",
        supports_partial_fills=True,
        supports_reversals=True,
        supports_short_selling=True,
        supports_post_only_reject=False,
    ),
    "nautilustrader": EngineCapability(
        engine="nautilustrader",
        pinned_version="1.231.0",
        license_spdx="LGPL-3.0-or-later",
        python_requires=">=3.12,<3.13",
        supported_order_types=("LIMIT", "LIMIT_POST_ONLY", "MARKET"),
        supported_accounting_conventions=("linear_average_cost",),
        fill_observability=(
            "event_callback: typed OrderFilled callbacks with unique trade_id, "
            "last_qty, last_px, commission, and ts_event"
        ),
        native_checkpoint_availability={
            "position": "native (portfolio.net_position)",
            "gross_flow": "derived_from_native_cash (balance_total - starting_cash + fees)",
            "fees": "native (account.commission)",
            "realized_gross": "derived_from_native_pnl (realized_net + fees)",
            "realized_net": "native (sum of cache.positions realized_pnl)",
            "orders": "native (strategy order cache status & filled_qty)",
        },
        order_lifecycle_coverage=(
            "submit",
            "accept",
            "reject",
            "fill",
            "cancel_request",
            "cancel_ack",
            "cancel_reject",
        ),
        timestamp_semantics=(
            "Simulated nanosecond clock: strategy clock.timestamp_ns() as ts_ns "
            "and event.ts_event as event_ns"
        ),
        fee_and_currency_semantics=(
            "Spot/cash venue quote currency (USDT in fixtures); per-fill commission "
            "reported in native Money object and reconciled with account.commission"
        ),
        known_capture_limitations=(
            "CASH account type prohibits net short positions; reversals require MARGIN/NETTING account configuration.",
            "FillModel mutates shared Python RNG state; deterministic runs require fresh isolated processes.",
            "Custom strategy attributes survive BacktestEngine.reset() unless explicitly reinitialized.",
        ),
        reproducibility_status="verified_byte_identical_two_process_windows_py312",
        supports_partial_fills=True,
        supports_reversals=True,
        supports_short_selling=True,
        supports_post_only_reject=True,
    ),
    "backtrader": EngineCapability(
        engine="backtrader",
        pinned_version="1.9.78.123",
        license_spdx="GPL-3.0-or-later",
        python_requires=">=3.12,<3.13",
        supported_order_types=("MARKET", "LIMIT"),
        supported_accounting_conventions=("linear_average_cost",),
        fill_observability=(
            "event_callback_exbits: notify_order iterates order.executed.iterpending() "
            "cross-checked against cumulative order.executed.size and final exbits count"
        ),
        native_checkpoint_availability={
            "position": "native (position.size)",
            "gross_flow": "derived_from_native_cash (broker.getcash - starting_cash + fees)",
            "fees": "native (sum of order.executed.comm)",
            "realized_gross": "native (sum of order.executed.pnl)",
            "realized_net": "derived_from_native (realized_gross - fees)",
            "orders": "native (order status & executed.size verified against callbacks)",
        },
        order_lifecycle_coverage=(
            "submit",
            "accept",
            "reject",
            "fill",
            "cancel_request",
            "cancel_ack",
        ),
        timestamp_semantics=(
            "Daily OHLCV bars mapped to UTC-midnight integer nanoseconds; "
            "callback emission order resolves same-day ties"
        ),
        fee_and_currency_semantics=(
            "Stocklike percentage commission (percabs=True, mult=1) in single quote currency; "
            "per-bit commission reconciled against cumulative order.executed.comm"
        ),
        known_capture_limitations=(
            "Bar-based next-open matching cannot be directly compared on fill timing with tick/book engines.",
            "Order execution timestamps have bar-level (daily) granularity only.",
            "Separately licensed GPLv3+ experiment dependency; strictly isolated outside core wheel.",
        ),
        reproducibility_status="verified_byte_identical_two_process_windows_py312",
        supports_partial_fills=True,
        supports_reversals=True,
        supports_short_selling=True,
        supports_post_only_reject=False,
    ),
}


def get_engine_capability(engine: str) -> EngineCapability:
    if engine not in ENGINE_CAPABILITIES:
        raise KeyError(
            f"Unknown engine {engine!r}; known engines: {sorted(ENGINE_CAPABILITIES)}"
        )
    return ENGINE_CAPABILITIES[engine]


def filter_engines_by_capability(
    *,
    required_checkpoint_fields: set[str] | None = None,
    requires_partial_fills: bool = False,
    requires_reversals: bool = False,
    requires_short_selling: bool = False,
    requires_post_only_reject: bool = False,
) -> list[str]:
    """Return sorted engine names satisfying all declared capability filters."""
    matched: list[str] = []
    req_fields = required_checkpoint_fields or set()
    for name, cap in sorted(ENGINE_CAPABILITIES.items()):
        if not req_fields <= cap.available_checkpoint_fields():
            continue
        if requires_partial_fills and not cap.supports_partial_fills:
            continue
        if requires_reversals and not cap.supports_reversals:
            continue
        if requires_short_selling and not cap.supports_short_selling:
            continue
        if requires_post_only_reject and not cap.supports_post_only_reject:
            continue
        matched.append(name)
    return matched


def export_capability_matrix() -> dict[str, Any]:
    """Return a deterministic JSON-serializable capability matrix payload."""
    return {
        "manifest_version": CAPABILITY_MANIFEST_VERSION,
        "engines": {
            name: cap.to_dict() for name, cap in sorted(ENGINE_CAPABILITIES.items())
        },
    }
