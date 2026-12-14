# Engine Capability Matrix (Manifest v1)

This document summarizes the versioned, machine-readable engine capability manifest defined in `src/rift/adapters/manifest.py` (`CAPABILITY_MANIFEST_VERSION = 1`). All native simulator dependencies remain isolated in pinned subprocess environments (`src/rift/adapters/runner.py`) and are absent from the `rift-bench` core wheel.

## 1. Pinned Engines and Licensing

| Engine | Pinned Version | License (SPDX) | Python | Reproducibility Status |
| --- | --- | --- | --- | --- |
| HftBacktest | `2.4.4` | `MIT` | `>=3.11,<3.13` | Byte-identical two-process repeats on Windows Python 3.12 |
| NautilusTrader | `1.231.0` | `LGPL-3.0-or-later` | `>=3.12,<3.13` | Byte-identical two-process repeats on Windows Python 3.12 |
| Backtrader | `1.9.78.123` | `GPL-3.0-or-later` | `>=3.12,<3.13` | Byte-identical two-process repeats on Windows Python 3.12 |

## 2. Capture v1 Checkpoint Field Observability

| Checkpoint Field | HftBacktest `2.4.4` | NautilusTrader `1.231.0` | Backtrader `1.9.78.123` |
| --- | --- | --- | --- |
| `position` | Native (`state_values.position`) | Native (`portfolio.net_position`) | Native (`position.size`) |
| `gross_flow` | Native (`state_values.balance`) | Derived from native cash + fees | Derived from native cash + fees |
| `fees` | Native (`state_values.fee`) | Native (`account.commission`) | Native (`sum(order.executed.comm)`) |
| `realized_gross` | **Unavailable** (abstains unless contradiction elsewhere) | Derived (`realized_net + fees`) | Native (`sum(order.executed.pnl)`) |
| `realized_net` | **Unavailable** | Native (`sum(positions.realized_pnl)`) | Derived (`realized_gross - fees`) |
| `orders` | Native polled cache (`leaves_qty`, `status`) | Native strategy order cache | Native order status + `executed.size` |

## 3. Feature and Lifecycle Coverage

| Dimension | HftBacktest `2.4.4` | NautilusTrader `1.231.0` | Backtrader `1.9.78.123` |
| --- | --- | --- | --- |
| Order types tested | `LIMIT` | `LIMIT`, `LIMIT_POST_ONLY`, `MARKET` | `MARKET`, `LIMIT` |
| Lifecycle events | `submit`, `accept`, `fill`, `cancel_request`, `cancel_ack` | `submit`, `accept`, `reject`, `fill`, `cancel_request`, `cancel_ack`, `cancel_reject` | `submit`, `accept`, `reject`, `fill`, `cancel_request`, `cancel_ack` |
| Partial fills | Yes (`PartialFillExchange`) | Yes (L2 book liquidity consumption) | Yes (`FixedSize` filler) |
| Reversals / Shorting | Yes (linear perpetual-like asset) | Yes on `MARGIN` + `NETTING` (`CASH` forbids shorting) | Yes (stocklike shorting supported) |
| Post-only rejection | No | Yes | No |
| Clock semantics | Integer simulation ns (`local_ts` vs `exch_ts`, explicit latency) | Simulated ns (`clock.timestamp_ns` vs `ts_event`) | Daily bar UTC-midnight ns; callback order breaks ties |

## 4. Known Capture Limitations

- **HftBacktest `2.4.4`:** Polled order cache coalesces multiple responses arriving in the same poll window (declared as coverage gaps -> `INCONCLUSIVE`). Native `realized_gross`/`realized_net` are unavailable in `state_values`. Upstream partial-fill accounting defect (#316) causes local state to omit partial chunks until full fill.
- **NautilusTrader `1.231.0`:** `CASH` accounts disallow short positions (reversals require `MARGIN` + `NETTING`). `FillModel` mutates shared Python RNG state; deterministic runs require fresh isolated processes. Custom strategy attributes persist across `BacktestEngine.reset()`.
- **Backtrader `1.9.78.123`:** Bar-based next-open execution has daily granularity only and is incomparable on fill timing with tick/order-book engines. Separate `GPL-3.0-or-later` experiment environment.

Programmatic filtering is exposed via `rift.adapters.filter_engines_by_capability(...)` and `rift.adapters.export_capability_matrix()`.
