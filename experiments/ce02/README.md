# CE-02 — Stateful Accounting Falsification

**Recommendation: REFINE.** The oracle detects distinct failures in accounting and order lifecycle without using HftBacktest #316 as its expected result. The evidence supports a simulator-audit hypothesis. The main constraint is access to complete execution evidence, especially in HftBacktest's Python API.

## Execution observability

In HftBacktest `2.4.4` (`a244a14`), `wait_next_feed(True, ...)` can stop after an order response is processed. It does not expose a per-response journal. The scheduler calls the local processor before it returns control. The processor drains the responses at that timestamp and updates one cached order. The Rust path exposes an internal handler option. The standard Python path calls it without a handler. [Python binding](https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/py-hftbacktest/hftbacktest/binding.py#L868-L903) · [Scheduler](https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/mod.rs#L799-L819) · [Local processor](https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/proc/local.rs#L76-L122) · [Default dispatch](https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/proc/local.rs#L312-L317)

The co-timed fixture sends a sell trade through the queue and an ask cross at simulated 3 s. At receipt 3.001 s, the observed order moved from 20 leaves to zero, while the visible last execution was 15. Both the raw response and this coverage failure are preserved. The verdict is **INCONCLUSIVE**. The adapter did not reconstruct a missing chunk from position, assume its price, or infer that the engine failed to emit it internally. [Captured HftBacktest trace](evidence/hftbacktest.json)

For HftBacktest, the accepted scope is one active order at a time, controlled depth and trade inputs, and at most one identifiable execution per observed response. For each decrease in leaves, require a matching last executed quantity and fresh receipt timestamp. Acknowledgments with unchanged leaves do not generate fills, even when execution fields are retained. Full or partial fills may imply acceptance if no separate acceptance is visible. These rules qualify the selected fixtures. General burst capture remains unverified on the stock wheel. NautilusTrader records typed fill and order callbacks, with coverage limited to these simulated runs.

## Reference contract

- One linear instrument, a fixed positive multiplier (`1` for both engine fixtures), one quote currency per trace (`SYNTH`, `USDT`, or `UNIT`), starting position and flow zero. Inputs use exact rational arithmetic. Native checkpoint amounts are compared to `1e-8` absolute tolerance in this experiment. Fees are quote amounts, sourced from NautilusTrader callbacks or calculated from configured HftBacktest rates for the fixture's known maker/taker roles.
- Each record carries a kind, observation time in integer nanoseconds, and order or checkpoint identity. Fills also carry execution ID, side, quantity, price, fee, fee currency, and exchange/event time. Array order binds ties. Checkpoints identify the required capture points and record native quantities and account values where exposed. The oracle requires complete marked coverage before asserting a failure. HftBacktest times are relative to the fixture. NautilusTrader uses the pinned epoch and decision offsets.
- Signed position is the sum of signed fills. Gross quote flow is the sum of `−side × quantity × price × multiplier`. Fees accumulate separately. Average open price is weighted by absolute open quantity. An opposing fill realizes PnL on the closed quantity. A reversal opens the residual at the reversal execution price. Net realized PnL here is gross realized PnL minus all accrued fees, including fees on open input fills.
- Submissions remain pending until an accept, reject or execution. A fill can be the first evidence of acceptance. A cancel request leaves the order active until a cancellation acknowledgment, or a cancel reject leaves it active. Execution may occur during cancel-pending. After a cancel acknowledgment, a further fill is an invalid transition in this contract. A rejection and a cancellation acknowledgment do not create position or cash movements.
- **PASS** means all required observations reconcile. **FAIL** requires observed evidence of an invalid transition or mismatch. **INCONCLUSIVE** covers unobservable fields, missing records, malformed timestamps or insufficient coverage. **INCOMPARABLE** covers unsupported conventions, mixed fee currencies, or matching comparisons across different models. A qualified accounting failure can still be reported when a separate field such as native PnL is unavailable.

## Engine results

| Engine | Case | Result |
| --- | --- | --- |
| HftBacktest 2.4.4 | Partial execution, then cancel | **FAIL** for the known partial accounting path. The order canceled with 5 executed. The native position, gross flow and fees remained `0, 0, 0` versus `5, −500, 0.5` from the captured fill. The cancellation was valid. |
| HftBacktest 2.4.4 | Co-timed responses | **INCONCLUSIVE.** The change in leaves and last visible fill disagree, so the available responses cannot prove a complete ledger. |
| HftBacktest 2.4.4 | Round trip and reversal | Position, gross flow, fees and order states reconcile. Final positions are `0` and `−1`. Both overall **INCONCLUSIVE** because this API's account state exposes no direct realized-PnL field. The oracle's PnL is derived from fills, and a cash identity at flat is not independent native PnL evidence. |
| NautilusTrader 1.231.0 (`27a8e54`) | Partial execution, then cancel | **PASS.** Five executed units remained in position after cancellation and a subsequent crossing offer. The fees and full checkpoint state reconciled. |
| NautilusTrader 1.231.0 | Marketable post-only order | **PASS.** Rejected with no executions, position, fees or quote flow. |
| NautilusTrader 1.231.0 | Round trip | **PASS.** Buy 2 at 101, sell 2 at 109, flat position, gross realized PnL 16 USDT and net 15.58. Native realized PnL includes fees, so the native gross view is derived as reported net plus reported fees. [Position implementation](https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/model/position.pyx#L885-L957) |

HftBacktest and NautilusTrader use different venues, liquidity, fees and execution triggers. Matching equivalence is **INCOMPARABLE**. The comparable invariant is conservation given each engine's evidenced fills and declared accounting convention. NautilusTrader reversal is outside the tested spot-cash configuration. The synthetic reference fixture and HftBacktest reversal cover the oracle's basis transition.

## Falsification and controls

The synthetic control was hand-calculated independently. It opens a long, cancels its remainder, sells enough to reverse, covers the short, and rejects an unrelated order. The oracle reconciles at all three checkpoints. [Control input](oracle-fixture.json)

| Mutation or control | Verdict | Why |
| --- | --- | --- |
| Wrong positive quantity, inverted side | **FAIL** | Quantity breaks position and order reconciliation. Side contradicts the submitted order. |
| Modified price, omitted accounted fee | **FAIL** | Price breaks cash and PnL. Explicit zero fee breaks fee and net PnL reconciliation. |
| Duplicate fill, fill after cancel acknowledgment | **FAIL** | Duplicate execution identity and a terminal lifecycle violation are independently detected. |
| Missing accounting application with retained checkpoint | **FAIL** | A stale account checkpoint conflicts with the still-observed closing execution. |
| Missing checkpoint, unobserved fill, absent fee field | **INCONCLUSIVE** | The contradictory accounting claim lacks sufficient evidence. |
| Mixed fee currency | **INCOMPARABLE** | The single-currency contract does not define FX conversion. |
| Valid control and cancel acknowledgment with retained fill fields | **PASS** | Retained fill fields on a cancel acknowledgment do not book another execution. |

The property tests generate 100 stateful examples with up to 35 steps over accepted and rejected submissions, fills, cancellations and cancel responses. They check order transitions and signed flow against separate accumulators. Another 100 generated examples compare one fill with two adjacent fills at the same price and side, with exact proportional fees and no intervening decisions or fills. Only the final accounting state is compared. Minimum fees, per-fill rounding and different observation times can invalidate that equivalence. The metamorphic test does not claim engine timing or matching equivalence. Hypothesis uses a fixed deterministic configuration with its example database disabled.

## Decision and limits

Seven explicit mutations produced failures across quantity and position, price and cash, fee and PnL, and lifecycle. Missing evidence cases did not produce false accounting failures. These results generalize the check beyond #316 under synthetic fault injection, and the native NautilusTrader controls verify positive behavior for actual callbacks and state. The HftBacktest partial-cancel failure remains the known accounting family. Discovery of a new native defect, full event capture, larger workloads, fee currencies, inverse contracts, funding, and provenance across unrelated engine features remain unverified. Keep the research scope at simulator auditing and qualify collectors before a wider benchmark.

## Reproduce

Tested on Windows x64 with CPython 3.12.13, HftBacktest 2.4.4, NautilusTrader 1.231.0, and Hypothesis 6.170.16. Separate engine and test environments use pinned dependencies. The probes run solely with synthetic, in-memory simulation. HftBacktest has no configured seed in these cases. NautilusTrader uses seed 73 and deterministic venue IDs from the prior probe. `PYTHONHASHSEED=0` is set for each collector process.

```powershell
$h = Join-Path $env:TEMP 'ce02-hft'
$n = Join-Path $env:TEMP 'ce02-nt'
$t = Join-Path $env:TEMP 'ce02-tests'
foreach ($envPath in @($h, $n, $t)) { uv venv --python 3.12.13 $envPath }
$hp = Join-Path $h 'Scripts/python.exe'
$np = Join-Path $n 'Scripts/python.exe'
$tp = Join-Path $t 'Scripts/python.exe'
uv pip install --python $hp --only-binary :all: -r experiments/ce01/hftbacktest-requirements.txt
uv pip install --python $np --only-binary :all: -r docs/competitive/nautilustrader/requirements.txt
uv pip install --python $tp --only-binary :all: -r experiments/ce02/requirements-test.txt
python experiments/ce02/run.py --hft-python $hp --nt-python $np --out (Join-Path $env:TEMP ('ce02-' + [guid]::NewGuid().ToString('N')))
& $tp -m pytest -q experiments/ce02
```

The runner captures both attempts per engine, stderr, and SHA-256 hashes of normalized stdout, source and pinned inputs. The accounting verdicts are data in the report. [Fixture](fixture.json) · [Full verdicts and mutation evidence](evidence/summary.json) · [Hash manifest](evidence/manifest.json). Hosted CI startup remains tracked in [#22](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/22).
