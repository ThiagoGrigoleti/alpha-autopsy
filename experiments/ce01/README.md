# CE-01 — Accounting Conservation

**Recommendation: REFINE.** An engine-independent ledger detected a known HftBacktest accounting defect from that engine's own outputs. Four correct cases reconciled. This supports a small simulator-conformance auditor as the next research hypothesis. The experiment establishes one accounting invariant on synthetic data, with one known positive detection.

## Minimal trace contract

| Record | Fields and semantics |
| --- | --- |
| Run | Engine and Python versions, scenario and clock, seed where available, starting quote balance, quote currency, gross or net balance basis, and relevant model settings. One instrument, one linear order, starting position zero, and fills as the only balance-changing events. |
| Order | Case-local ID, side, requested quantity, limit price, and submission timestamp. |
| Fill | Order ID, executed quantity and price, fee and currency, fee evidence source, event nanoseconds and engine-observed nanoseconds. Rows are ordered by observation time. |
| Accounting checkpoint | Timestamp, order status, cumulative order fill, signed position, cash balance, and cumulative fees. A checkpoint includes fills received through that timestamp. |
| Coverage and provenance | Collector coverage issues, native report extract, pinned inputs and code hashes, process status, and hashes of repeated outputs. |

Amounts use decimal strings. The evaluator accumulates signed quantity, gross quote cash movement, and fees from the observed fills before each checkpoint. It checks the order quantity and status, position, balance and fees independently. A gross cash ledger excludes fees from balance. A net cash ledger subtracts them. The fixture uses an absolute `1e-8` tolerance for native numeric conversion. A field violation returns **FAIL**. Complete reconciliation returns **PASS**. Missing or causally invalid trace evidence returns **INCONCLUSIVE**. Unsupported ledger semantics or a cross-engine matching comparison without matched assumptions returns **INCOMPARABLE**.

## Capture and semantic boundaries

| Engine | Fill evidence | Native accounting and reporting | Model boundary |
| --- | --- | --- | --- |
| HftBacktest `2.4.4` | Last executed quantity and price on the local order response, change in leaves, exchange timestamp, and receipt time. The controlled fixture permits one fill trigger per interval. A decrease in leaves without a matching execution and fresh response is a coverage issue. Fees are derived from the configured maker rate on observed executions. | Native `Recorder` supplied gross balance, position, fees, and trade count at 4 and 6 s. The order API showed a filled order. The recorder ended with position 15. [Order and state audit](../../docs/competitive/hftbacktest-audit.md#issue-316--partial-fill-accounting) · [Recorder source](https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/py-hftbacktest/hftbacktest/recorder.py) |
| NautilusTrader `1.231.0` | `OrderFilled` callbacks, including event and initialization timestamps and the reported commission per fill. The fill callback and native report were compared on time, quantity, price, fee, and currency. | The native fills report listed both executions. Order, portfolio, and account values reconciled at the 25 and 35 ms checkpoints. Account balance is net of fees. [NT-03 audit](../../docs/competitive/nautilustrader-audit.md#experiments) · [Report source](https://github.com/nautechsystems/nautilus_trader/blob/27a8e54e7ac3c57d6cbf8891f0283dfbaee97317/nautilus_trader/analysis/reporter.py#L84-L122) |

HftBacktest executes the first chunk from a sell trade through a modeled queue and the remainder on an ask cross. NautilusTrader uses two crossing L2 depth offers. The clocks, latency, liquidity model, and quote denominations also differ. **Matching equivalence is INCOMPARABLE.** The portable question is whether each engine's own observed executions reconcile with its own reported state.

## Results

| Engine and case | Executions | Verdict and evidence |
| --- | --- | --- |
| HftBacktest split, known detection case | 5, 15 | **FAIL.** At 4 s the expected position, gross balance and fees were `5`, `−500`, `0.5`, and all three were reported as zero. At 6 s expected `20`, `−2000`, `2.0` versus reported `15`, `−1500`, `1.5`. The local order itself reflected both chunks. |
| HftBacktest full trade and full cross controls | 5 once and 20 once | **PASS** at both checkpoints in both controls. |
| NautilusTrader split | 5, 15 | **PASS.** Position was 5 then 20, fees 0.5 then 2 USDT, and net cash 999,499.5 then 997,998 USDT. |
| NautilusTrader full cross control | 20 once | **PASS.** Final position, cash and fees matched the split case. |

The HftBacktest recorder preserved the incorrect reported values without identifying their discrepancy with the order response stream. The check computed a finding within that engine alone. A test perturbed only NautilusTrader's saved balance and triggered a balance finding with the same evaluator. NautilusTrader's existing reports already explain the correct fills in its fixture. [Recorded verdicts](evidence/verdicts.json) · [Evidence manifest](evidence/manifest.json)

## Decision

1. **Additional evidence.** The evaluator localized a discrepancy to three accounting fields at two checkpoints. It exposed a known bug by joining two native views. Discovery of an unknown bug remains untested.
2. **Independent detection.** Each run is evaluated on its own trace. A second engine supplies a portability check for the invariant.
3. **Reuse.** Both fixtures use the same reconciliation function. Collection remains specific to the engine's event and balance APIs. HftBacktest's interval collector would be ambiguous with several fills between samples. Multi-currency fees, margin, inverse contracts, transfers, and funding are outside this contract.
4. **Maintenance.** A narrow ledger check is small enough to continue testing. Event completeness, model semantics, and version drift dominate adapter cost. The experiment gives no evidence that maintaining a broad engine matrix is worthwhile.
5. **Continuity.** The same evaluator passed four controls, found the missing 5 in the known case, and detected an independent balance mutation. Two new processes per engine produced identical stdout hashes on the tested environment. Cross-platform determinism remains unverified.
6. **Specialization.** Refine toward simulator conformance before expanding the scope. A stronger next gate is a third backend or an unseen injected regression, with the same evaluator and a comparison against a thin engine-specific check. A specialized auditor is the stronger candidate if those tests show recurring value from portable evidence. If collection dominates the work and native checks provide equivalent evidence, pivot or stop before building the framework.

## Reproduce

The evidence was collected on Windows x64 with CPython 3.12.13. Each engine has a separate environment and a full pinned dependency list. Tests use only synthetic inputs and in-memory simulation, including the cash account. NautilusTrader uses the pinned seed 73. The HftBacktest fixture has no configured seed. Both collectors run with `PYTHONHASHSEED=0`.

```powershell
$hft = Join-Path $env:TEMP 'ce01-hft'
$nt = Join-Path $env:TEMP 'ce01-nautilus'
uv venv --python 3.12.13 $hft
uv venv --python 3.12.13 $nt
$hp = Join-Path $hft 'Scripts/python.exe'
$np = Join-Path $nt 'Scripts/python.exe'
uv pip install --python $hp --only-binary :all: -r experiments/ce01/hftbacktest-requirements.txt
uv pip install --python $np --only-binary :all: -r docs/competitive/nautilustrader/requirements.txt
python experiments/ce01/run.py --hft-python $hp --nt-python $np --out (Join-Path $env:TEMP ('ce01-evidence-' + [guid]::NewGuid().ToString('N')))
uv run --locked python -m pytest -q tests experiments/ce01
```

The runner preserves structured stderr for both attempts, normalizes the local checkout path, and hashes normalized UTF-8/LF stdout. The known accounting **FAIL** is data in the output. The command exits nonzero for an unsuccessful or non-reproducible collection. For upstream releases and complete model context see the [HftBacktest audit](../../docs/competitive/hftbacktest-audit.md) and [NautilusTrader audit](../../docs/competitive/nautilustrader-audit.md).
