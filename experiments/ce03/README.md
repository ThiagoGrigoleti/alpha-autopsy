# CE-03 — Independent Backend Challenge

**Recommendation: PIVOT DE ESCOPO.** Narrow RIFT-Bench to independent accounting and order-lifecycle audits for simulators. The same CE-02 rules checked a third backend with a local adapter, distinguished four mutation families, and withheld a verdict when evidence was incomplete. The broader benchmark's replay, perturbation, batch, and reporting features overlap with mature tools. This is the final Phase 0 exploratory experiment. The original Sprint 2 gate remains pending. [Competitive evidence](../../docs/research/COMPETITOR_MATRIX.md)

## Candidate selection

| Candidate | Observability and portability | Decision |
| --- | --- | --- |
| Backtrader `1.9.78.123` | Python bar simulator. Order notifications expose order state, cumulative execution and per-fill execution bits. The broker exposes position and cash. `TradeAnalyzer` reports closed-trade PnL. The wheel runs in memory with one dependency and no required transitives. Its bar-driven scheduling and Python implementation exercise a different architecture from the Rust/Numba replay and NautilusTrader event-driven stack. | Selected. The adapter uses the documented strategy/broker interfaces and the version-specific `iterpending()` and `exbits` representation. [Order docs](https://www.backtrader.com/docu/order/) · [Filler docs](https://www.backtrader.com/docu/filler/) · [Execution bit source](https://github.com/mementum/backtrader/blob/b853d7c90b6721476eb5a5ea3135224e33db1f14/backtrader/order.py) · [Wheel](https://pypi.org/project/backtrader/1.9.78.123/) |
| QuantReplay `v13`, `39111b6` | C++ matching simulator with a FIX gateway. The reviewed execution report carries execution/client/venue IDs, execution price, last/cumulative/remaining quantity, and order state. Commission, cash, and position fields are absent from that report. Their availability through another interface is unverified. The documented Compose setup includes PostgreSQL. | Source triage only. Capturing comparable accounting would require a FIX client plus a separately established source of account state. [Execution report](https://github.com/Quod-Financial/quantreplay/blob/39111b63d24dc7e5a84fa758facbc2fbd9a49081/project/protocol/include/protocol/app/execution_report.hpp) · [Setup](https://github.com/Quod-Financial/quantreplay/blob/39111b63d24dc7e5a84fa758facbc2fbd9a49081/README.md) |

## Contract and capture

The runner imports the existing [CE-02 oracle](../ce02/oracle.py). Its SHA-256 is `94bd918567e4de3556d916b2203a99a432e2b6f21c248e98bc819fe69c2b766a`, identical to the LF-normalized file at CE-02 base `33e57aa`. Both scenarios start flat with USD 10,000. They use one stock-like linear instrument, multiplier 1, average cost, proportional fees of 0.1%, and no other cash movements. Orders and execution bits receive deterministic aliases. Each fill carries side, size, price, fee, currency, execution day and observed day. Records preserve callback order within a day. OHLC bars and the configured volume cap determine executions. Market orders first match at the next bar's open. Days are encoded as UTC-midnight nanoseconds for this fixture. Intraday timing, queue priority, and matching across engines are **INCOMPARABLE**. [Fixture](fixture.json) · [Bars](bars.csv)

The collector records strategy intent as `submit` or `cancel_request` and maps broker `Accepted` and `Canceled` notifications to acknowledgments. The local `Submitted` notification is retained as native evidence. Each per-notification signed sum must match the change in cumulative execution size. Native order status and executed size must align with callbacks at each checkpoint. A terminal notification must match the broker's order state and total execution-bit count. An unsupported status or discrepancy marks coverage incomplete.

The oracle rebuilds position, gross flow, accumulated fees, realized PnL, and order state from the sequence. Checkpoints read position and cash from the broker and cumulative commission, realized PnL and status from native order objects. With the stated cash assumptions, native gross flow is cash minus starting cash plus native cumulative commissions. The oracle's realized net subtracts all commissions paid so far, including fees on an open position. Backtrader's `TradeAnalyzer` reports net PnL for closed trades. Those net values are comparable when flat in this fixture. [Native analyzer](https://github.com/mementum/backtrader/blob/b853d7c90b6721476eb5a5ea3135224e33db1f14/backtrader/analyzers/tradeanalyzer.py)

## Results

Windows, CPython 3.12.13, Backtrader `1.9.78.123`. Two fresh processes ran both controls, with `PYTHONHASHSEED=0` and no matching RNG. They produced the same trace SHA-256 `49ce86373aab2ec1f61c9d1f7767aa530fe401549951fe842b167fae6c590d5d`. The local audit supports E3 for the following specific executions. [Trace](evidence/backtrader.json) · [Verdicts](evidence/summary.json) · [Manifest](evidence/manifest.json)

| Control | Independent findings | Backtrader report |
| --- | --- | --- |
| Round trip | **PASS** at both checkpoints. Buy 2 at 100, sell 2 at 110. Flat with gross flow and gross realized PnL of USD 20, fees of USD 0.42, and net PnL of USD 19.58. | Cash USD 10,019.58. One closed trade. Gross and net trade PnL match the oracle. |
| Partial fills and cancel | **PASS** at three checkpoints. Order for 5 fills 2 at 100 and 2 at 103 before the remaining 1 is canceled. Position 4, flow USD -406, fees USD 0.406 within CE-02 tolerance, and zero gross realized PnL. Native status confirms the cancel. | Cash about USD 9,593.594. One open trade, with no closed-trade PnL field. Individual order notifications are available. |

The following changes target captured records while leaving the native reporting side untouched. FAIL identifies inconsistent evidence, with no claim of a native engine defect.

| Controlled change | Verdict | Evidence |
| --- | --- | --- |
| Round-trip entry quantity 2 → 1 | **FAIL** | Position and order execution disagree, among other ledger fields. |
| Round-trip entry price 100 → 101 | **FAIL** | Gross flow and realized PnL disagree. |
| Round-trip entry commission omitted as zero | **FAIL** | Cumulative commission and realized net disagree. |
| Duplicate first partial fill | **FAIL** | Duplicate fill ID while the order can still legally receive another partial. |
| Remove first partial fill and declare capture gap | **INCONCLUSIVE** | Evidence is insufficient to infer engine behavior. |
| Remove terminal accounting checkpoint | **INCONCLUSIVE** | A required observation is missing. |

A live negative-control test suppresses the engine's pending-bit iterator. Native position still reaches 4 while cumulative-size and terminal capture-count checks expose the missing observations. The trace is **INCONCLUSIVE**. This demonstrates the capture guard separately from the synthetic missing-event flag.

## Incremental value and cost

The closed-trade summary already reports correct PnL. The adapter adds a checkpoint-by-checkpoint reconciliation against ordered fills, including an open trade and a partial cancellation. It also emits a portable verdict on corrupted or incomplete evidence without comparing another engine's fills. LEAN already demonstrates fixture-based accounting assertions in its own test suite. CE-03's contribution is reuse of the same rules and verdict semantics across simulators. The competitive review did not establish that the contribution is unique outside the inspected releases and surfaces. [Matrix](../../docs/research/COMPETITOR_MATRIX.md)

Integration added one collector of about 220 nonblank lines for broker setup, mapping and capture checks. The experiment runner, fixtures, tests and artifact recording are separate from the adapter. This required zero CE-02 oracle changes, zero production dependencies, and one isolated wheel of 419,517 bytes without optional plotting. The reviewed upstream `order.py`, broker, filler and analyzer source files match the corresponding wheel files after line-ending normalization. The runtime authority is the hashed wheel. Backtrader's GPLv3+ terms require review before any distribution that uses this adapter. The private experiment installs the wheel separately. [Wheel metadata](https://pypi.org/project/backtrader/1.9.78.123/) · [Upstream license](https://github.com/mementum/backtrader/blob/b853d7c90b6721476eb5a5ea3135224e33db1f14/LICENSE)

The collector supports only the documented simulated fixtures. HftBacktest's coalesced Python responses remain an example of coverage that cannot be inferred from snapshots. Backtrader's version-specific execution-bit interface is a maintenance obligation. Accounting checks may miss correlated reports and event errors, particularly when the same internally incorrect fee appears in both streams. The controls establish no guarantees for short sales, multi-instrument ledgers, corporate actions, financing, live brokers, or real-market realism. User demand and sustained adapter maintenance remain unmeasured. The narrow scope is justified for review as a conformance tool built around declared economics, capture qualification, native checkpoints, and portable fault controls.

## Reproduce

From the repository root in PowerShell. The experiment runs on local synthetic files and an in-memory broker.

```powershell
$ce03Env = Join-Path $env:TEMP 'rift-ce03-backtrader'
uv venv --python 3.12.13 $ce03Env
$env:RIFT_CE03_BACKEND_PYTHON = Join-Path $ce03Env 'Scripts/python.exe'
uv pip install --python $env:RIFT_CE03_BACKEND_PYTHON --only-binary :all: --require-hashes -r experiments/ce03/requirements.txt
$ce03Output = Join-Path $env:TEMP ('rift-ce03-run-' + [guid]::NewGuid().ToString('N'))
uv run --locked python -m experiments.ce03.run --backend-python $env:RIFT_CE03_BACKEND_PYTHON --out $ce03Output
$ce03Test = Join-Path $env:TEMP ('rift-ce03-test-' + [guid]::NewGuid().ToString('N'))
uv run --locked python -m pytest tests experiments/ce01 experiments/ce03 --basetemp $ce03Test
```
