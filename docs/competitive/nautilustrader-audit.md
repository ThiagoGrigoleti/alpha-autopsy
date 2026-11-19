# NautilusTrader Technical Audit

**RIFT-002 · 2026-11-19.** NautilusTrader covers native batch backtests, deterministic ordering on the tested stream, injectable strategy observations, partial-fill accounting, and an enforceable risk halt. These are direct overlaps. A defensible RIFT-Bench contribution remains a portable, falsifiable protocol for deciding whether two engines and policies satisfy the same experiment contract. This audit demonstrates prerequisite behavior and does not establish that a separate product is necessary.

## Scope and environment

- Audited Python wheel **1.231.0** and release commit `27a8e54e7ac3c57d6cbf8891f0283dfbaee97317`, the latest released version reported by GitHub on the audit date. Python metadata requires `>=3.12,<3.15`. Windows x64 CPython 3.12.13 ran the published wheel. The source workspace declares Rust 1.97.1. The wheel required neither a Rust build nor a database. [Release][upstream-release] · [Wheel metadata][wheel] · [Python metadata][package] · [Cargo metadata][cargo]
- The probes use the Python/Cython 1.x interface backed by Rust components, a dedicated frozen environment, a synthetic venue and in-memory cache. NT-01 creates a temporary local Parquet catalog. The fixture uses instrument metadata from the bundled test kit and synthetic prices, not exchange data. No live adapter was started.
- Evidence uses [E0–E3](hftbacktest-audit.md#reviewed-versions-and-evidence). Runtime claims concern the identified wheel and fixture. Source inspection covers the pinned Python backtest, matching and risk paths, reports, config, and targeted regression tests.

## Implementation findings

| Area | Evidence |
| --- | --- |
| Engine and batches | **E2/E3.** `BacktestEngine` composes the data, simulated exchange, execution, portfolio, and risk components. `BacktestNode` builds engines by config ID and synchronously iterates distinct configs. Duplicate IDs collapse at construction. The native batch probe used two configurations over a local catalog and obtained iterations `[1, 2]` and matching config IDs. Set `raise_exception=True` for audit runs to avoid omitting failed runs from a batch result. [Run guide][api] · [Node config storage][node] · [Build][node-build] · [Run loop][node-run] |
| Clocks and ordering | **E2/E3.** `add_data` stable-sorts the materialized stream on `ts_init`. The multi-stream iterator ties on priority and cursor. The engine advances its simulation clock with `ts_init`, sends built-in market data through the exchange, then publishes it through the data engine. `ts_event` remains the source-event timestamp and enters some matching freshness checks. The equal-time fixture isolates data order, rather than asserting a universal timer or venue ordering. [Sort][sort] · [Iterator][iterator] · [Dispatch and timers][dispatch] · [Matching][matching] |
| Matching, latency, and execution | **E2/E3.** Configurable venue latency separates base, insert, update, and cancel delays. Matching configuration includes queue position, liquidity consumption, fee and fill models, and execution algorithms. NT-03 verifies two L2 matched fills with zero configured order latency. Its price-crossing trigger differs from the HftBacktest probability-queue scenario. [Venue config][configs] · [Latency][latency] · [Execution flow][execution] · [Matching][matching] · [Fill models][fills-doc] |
| Observations and extensions | **E2/E3.** Strategies subscribe to typed `CustomData`. NT-02 keeps native quotes fixed and shifts only one custom observation's `ts_init`. Changing the native quote's arrival instead could also change venue processing. Simulation modules expose venue-side preprocessing, timed processing, diagnostics, and reset hooks. Module behavior was inspected at E2. [CustomData][custom] · [Dispatch][dispatch] · [Simulation modules][modules] |
| Risk and invariants | **E2/E3.** The risk engine checks trading state, order constraints and throttles. Strategy/algorithm hooks can supply interventions. NT-04 uses an external staleness guard to set native `HALTED` and verifies `OrderDenied`, zero fill, unchanged cash, and zero position. [Risk implementation][risk] · [Execution flow][execution] |
| Reset and seeds | **E2/E3.** Reset retains strategy objects and loaded data. The observed trace repeated after manually clearing the custom trace, which reset itself retained. `FillModel` reseeds and consumes Python's process-global RNG. Constructing a second seeded model changed the state sampled by the first. Separate worker processes and explicit seeds can provide a testable isolation boundary for stochastic runs. [Reset][reset] · [Fill implementation][fill] |
| Observability and provenance | **E2/E3.** Run results carry config/run IDs, timestamps and statistics. Native reports expose orders, fills, positions and account state. Strategy callbacks expose decisions and events to user code. Batch IDs and event callbacks were exercised. The reviewed paths do not establish a native journal of intervention lineage, paired decision alignment, and control verdicts. The probe records its own fixture and output hashes. [Run results][result] · [Report factory][reporter] |
| Upstream coverage | **E2 source inspection.** Existing tests check stream priority, same-time timer delivery, passive partial fills, book freshness and matching regressions, risk and node behavior. The upstream suites were inspected, and the four independent probes below were executed against the installed wheel. [Iterator][iterator-tests] · [Timers][timer-tests] · [Partial fills][partial-tests] · [Matching][matching-tests] · [Risk][risk-tests] · [Node][node-tests] · [Acceptance][acceptance-tests] |

## Experiments

Common invariants were fixed synthetic inputs and simulated time in integer nanoseconds. Every case captured relevant callbacks/state, and two fresh processes emitted identical JSON. The [fixture](nautilustrader/fixture.json), [probe](nautilustrader/probe.py), [trace](nautilustrader/results.json), [stderr](nautilustrader/warnings.txt), and [hash manifest](nautilustrader/SHA256SUMS) preserve the evidence.

| Probe | Hypothesis, control and invariant | Observed result and boundary |
| --- | --- | --- |
| **NT-01 Equal-Timestamp Event Ordering** | Two events have `ts_init=10 ms` and descending `ts_event=8,7 ms`; a third arrives at 12 ms. Require stable order, clock equal to `ts_init`, and unchanged trace after reset and explicit trace clearing. Reverse stream priority as a control. Also verify two native node configs and fill RNG isolation behavior. | **E3.** Delivery was `[1,2,3]`. Append vs prepend gave `[1,2]` vs `[2,1]`. Node iterations were `[1,2]`. Custom trace state survived reset. Fill RNG was shared within the process. Timer races and cross-platform identity remain outside this fixture. |
| **NT-02 Controlled Observation Staleness** | Keep quotes `102→95` and decision slots `10,30,50 ms` fixed. Delay the 20 ms custom observation's arrival by 25 ms. Zero-delay and delayed cases both repeat, reference quotes agree, and every decision requires `ts_event ≤ ts_init ≤ decision time`. | **E3.** Nominal decisions were `[true,false,false]`; delayed were `[true,true,false]`. Only the middle decision diverged. The probe's observation and decision schema are custom. This demonstrates policy staleness in replay, without measuring delay on live transport or native execution. |
| **NT-03 Partial Fill Accounting** | One passive L2 buy of 20 at 100. A 5-unit crossing offer is followed by 15. Control fills 20 once. Require order and position to evolve `5→20`, full control equivalence at the endpoint, both commissions, and balance reconciliation. | **E3.** Fills at 20 and 30 ms were 5 and 15 at 100. Cumulative commission was 0.5 then 2 USDT. Cash was 999,499.5 then 997,998 USDT from 1,000,000. The control ended at the same position, cash and commission. Conformance applies to an accounting invariant under matched fills, not equivalence of matching or queue semantics. |
| **NT-04 Risk Control Response** | At decision time 20 ms compare fresh (3 ms old) guarded, stale (20 ms old) unguarded, and stale guarded. The external guard sets `HALTED` when age exceeds 10 ms. Keep the quote and order intent fixed. | **E3.** Both controls filled 1. The stale guarded order was denied at 20 ms with `TradingState.HALTED`, zero fills and zero position. This verifies the native response to an explicit state transition. Automated stale-feed detection and restart safety remain outside the fixture. |

## Cross-engine comparison

HftBacktest and TickChaos levels refer to the prior audits. Quantities below are tested within their own scenarios. The accounting comparison uses the invariant `position = sum of signed executed chunks` and requires compatible fee and fill semantics.

| Capability | HftBacktest | TickChaos | NautilusTrader | Possible RIFT-Bench contribution | Evidence and gap verdict |
| --- | --- | --- | --- | --- | --- |
| Repeatable execution and multi-run setup | Tick replay and sweeps | Seeded effect vectors and transport controls | Native multi-config node, stable tested order, explicit reset | Portable run inputs and fresh-process isolation where required | **E2/E3. Refuted** as a unique batch/replay capability. |
| Controlled observation changes | Native feed delay and local-event rewrites | Declarative seeded UDP interventions | Custom observation channel with fixed native quotes | Same reference and decision-clock contract, no-fault and fault controls | **E3. Refuted** for injection and basic paired comparisons assembled with hooks. Native automatic pairing across engines **not verified**. |
| Partial fill invariant | Prior #316 case booked only 15 of 20 on 2.4.4 | Transport counters | NT-03 booked both chunks, fees and cash | Attribute divergence to accounting after matching assumptions and observed fills are reconciled | **E3 for each tested fixture.** Portable conformance case is a viable hypothesis. Engine equivalence **not verified**. |
| Risk intervention | Strategy examples and custom guard logic | Packet effects and counters | Native HALTED response and risk events | Comparable safety verdicts aligned to decisions and controls | **E2/E3. Refuted** for enforcing a guard in a backtest. Cross-engine verdict contract **not verified**. |
| Cross-engine provenance and robustness | Engine-local statistics and artifacts | Single-run transport report | Run results, IDs and detailed event reports | Evidence bundle with trace hashes, comparable decision IDs, controls, assumption mapping, and verdict | **E2 scoped inspection.** An equivalent integrated workflow was not located. The cross-engine gap is **not verified** beyond these inspected surfaces. |

[HftBacktest audit](hftbacktest-audit.md) · [TickChaos audit](tickchaos-audit.md)

**Verdict.** Retain a narrow, conditional thesis. The overlap eliminates a generic stress-testing harness as a defensible differentiator. A benchmark can earn its place by taking one scenario through independent adapters, detecting a seeded accounting or decision discrepancy, and explaining semantic exclusions with the same evidence format. Compare that result with a thin script around NautilusTrader's built-in node and reports. If the portable protocol provides little additional evidence or backend semantics cannot be matched, narrow or pivot before implementing the core.

## Integration and license

Package metadata declares **LGPL-3.0-or-later**. The audit uses the published, unmodified package in a user-installable isolated environment. A backend can remain optional and independently replaceable. Distribution of a combined work or modified library requires reviewing obligations such as notices, corresponding source for the library, and user replacement/relinking under the applicable terms. A process boundary helps test isolation and does not itself settle distribution obligations. Decide packaging only after review against the actual integration. [Package metadata][package] · [License text][license] · [LGPL §4][lgpl]

## Reproduction

On Windows with Python 3.12.13, from the RIFT-Bench checkout:

```powershell
$audit = 'docs/competitive/nautilustrader'
$venv = Join-Path $env:TEMP 'rift-nautilus-repro-1231'
uv venv --python 3.12.13 $venv
$python = Join-Path $venv 'Scripts/python.exe'
uv pip install --python $python --only-binary :all: -r "$audit/requirements.txt"
$env:PYTHONHASHSEED = '0'
$env:PYTHONIOENCODING = 'utf-8'
& $python "$audit/probe.py"
```

The published Windows wheel SHA-256 is `0697f51e9143f9d8d040f75d2e6a45218003cc34f7ea5b0eb2f9cda6935427de`. Logs use structured trace capture with engine logging bypassed. The retained stderr contains a pandas deprecation warning. RIFT-Bench hosted CI remains tracked separately in [#22](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/22).

[upstream-release]: https://github.com/nautechsystems/nautilus_trader/releases/tag/v1.231.0
[wheel]: https://pypi.org/project/nautilus-trader/1.231.0/#files
[package]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/pyproject.toml#L1-L35
[cargo]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/Cargo.toml#L51-L57
[license]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/LICENSE#L10-L125
[lgpl]: https://www.gnu.org/licenses/lgpl-3.0.en.html
[api]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/docs/concepts/backtesting/apis-and-runs.md
[node]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/node.py#L79-L111
[node-run]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/node.py#L459-L490
[node-build]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/node.py#L241-L259
[sort]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/engine.pyx#L783-L919
[dispatch]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/engine.pyx#L1681-L1740
[iterator]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/engine.pyx#L2550-L2612
[reset]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/engine.pyx#L1178-L1238
[latency]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/models/latency.pyx
[execution]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/docs/concepts/backtesting/execution-flow.md
[matching]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/docs/concepts/backtesting/fill-prices-and-matching.md
[fill]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/models/fill.pyx
[fills-doc]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/docs/concepts/backtesting/fill-models.md
[risk]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/risk/engine.pyx
[configs]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/config.py
[custom]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/model/data.pyx#L2067-L2179
[modules]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/modules.pyx#L42-L89
[reporter]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/analysis/reporter.py
[result]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/backtest/results.py#L20-L43
[timer-tests]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/tests/unit_tests/backtest/test_engine_timers.py
[iterator-tests]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/tests/unit_tests/backtest/test_data_iterator.py
[matching-tests]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/tests/unit_tests/backtest/test_matching_engine.py
[partial-tests]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/tests/unit_tests/backtest/test_exchange_l2_mbp.py#L314-L347
[risk-tests]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/tests/unit_tests/risk/test_engine.py
[node-tests]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/tests/unit_tests/backtest/test_node.py
[acceptance-tests]: https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/tests/acceptance_tests/test_backtest.py
