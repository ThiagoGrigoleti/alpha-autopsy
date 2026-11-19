# HftBacktest Technical Audit

**RIFT-002 · 2026-11-19.** HftBacktest is a candidate replay and execution backend. Fixed feed delay, user-prepared observation perturbations, and execution sensitivity examples overlap with the RIFT-Bench proposal. The candidate contribution is a reusable experiment protocol for pairing runs, verifying controls, aligning decisions, and recording evidence across engines. That gap remains a hypothesis for the wider competitor audit.

## Reviewed versions and evidence

- The latest Python release on PyPI was `2.4.4`. The `py-v2.4.4` and `rust-v0.9.4` tags both pointed to `a244a14250b42d97fc305569c93c4117cd5e1dff`. The source license is MIT. The Python build metadata references the license and specifies Python 3.11 or newer. [Release][release] · [PyPI][pypi] · [License][license] · [Python metadata][pyproject]
- The issue comparison also ran the `2.3.0` wheel and inspected the relevant source at `a7ae7cc7194ac842453a1b7b48afa854ae315c9c`. For the current upstream `master` at `5f3ec40b2afb764e0fea112f941ed85523ef4e88`, the review checked the relevant accounting condition only. [Older release][pypi-old] · [Older exchange source][old-exchange] · [Master accounting condition][master-local]
- **E0** means uninvestigated. **E1** means documented. **E2** means verified in pinned source. **E3** means reproduced locally in the configuration described here. Negative search results apply only to the release and surfaces inspected.

## Replay, execution, and existing tests

| Capability | Evidence and interpretation |
| --- | --- |
| Event sequencing and determinism | **E2/E3.** Each asset has four scheduler slots for local data, local order responses, exchange data, and exchange orders. For a tie the scheduler keeps the earliest slot index. Each processor consumes its side of the event stream using the corresponding timestamp. The L2 observation traces repeated exactly on fixed inputs in both runs of each scenario. This is repeatability for the tested fixture on one environment. [Scheduler][scheduler] · [Replay loop][replay] · [Local event processor][local-feed] |
| L2 and L3 reconstruction | **E3.** The L2 probe exercised price-level updates. The L3 FIFO probe used order IDs and observed bid quantity `2 → 5 → 0` after add, modify, and cancel. The Python HashMap builder rejects L3 FIFO with `PartialFillExchange`. [Event schema][event-schema] · [L3 processor][l3-feed] · [Python builder][python-builder] |
| Feed and order latency | **E3** for a native `latency_offset(250_000_000)` feed offset in the fixture. **E2** for distinct constant order entry/response and interpolated order latency models. Rust exposes `LatencyModel` for custom implementations. Feed offset updates `local_ts` and checks it against `exch_ts`. [Python feed-offset API][py-offset] · [Feed preprocessor][reader-offset] · [Latency trait and models][latency-source] · [Latency guide][latency-docs] |
| Fills, queue, and fees | **E3** for the L2 `PartialFillExchange` running the `power_prob_queue_model(2)` and a maker fee in the four cases below. **E2** for the risk-averse and alternative queue models, fee options, and L2 nonpartial exchange. The replayed market is fixed. Simulated orders can fill without depleting the depth shown in the historical replay. [Queue models][queue] · [Python builder][python-builder] · [Fill guide][fill-docs] |
| Multiple assets and data sources | **E2.** Python initializes one processor pair and reader per asset, then passes all of them to one backtest. Different venue streams can be supplied as separate assets. The local probes cover one asset. [Python builder][python-builder] · [Official feature list][pypi] |
| Existing test coverage | **E2 inspection.** The pinned tree includes Rust depth and FIFO queue unit tests. The upstream Python smoke test depends on a local `tmp_20240501.npz`. The E3 evidence comes from the separate synthetic probe. [Rust depth tests][depth-tests] · [Rust queue tests][queue-tests] · [Python test][py-test] |

## Observation integrity probes

HftBacktest accepts NumPy structured events with separate `exch_ts`, `local_ts`, and exchange/local flags. The probe kept exchange-side event rows identical and supplied separate local rows for the changed observations. A bid level starts at quantity 2. The reference updates it to 8 at 2.0 s and to 1 at 2.1 s. All cases sample the same four decision timestamps. Delay of 250 ms is an illustrative parameter on a synthetic clock. [Data format and reordering][data-docs] · [Event schema][event-schema] · [Local event processor][local-feed] · [Probe](hftbacktest-probe.py)

| Scenario on 2.4.4 | Bid quantity at 2.05, 2.20, 2.30, 2.40 s | Different decisions out of 4 |
| --- | --- | ---: |
| Nominal | `8, 1, 1, 1` | 0 |
| Delay both local updates by 250 ms | `2, 2, 8, 1` | 2 |
| Built-in feed offset of 250 ms | `2, 2, 8, 1` | 2 |
| Omit second local update | `8, 8, 8, 8` | 3 |
| Deliver first local update after the second | `2, 1, 8, 8` | 3 |
| Change first local quantity from 8 to 4 | `4, 1, 1, 1` | 1 |

**E3.** The last column uses an external rule (`bid quantity > 5`) paired with nominal at fixed decision times. The wrapper supplies the alignment and divergence measure. For reordering, the local delivery timestamps are still increasing. A late update with an older exchange timestamp can overwrite a newer observed L2 quantity in this setup. The payload probe covers a changed quantity within the valid numeric format.

**E2/E3 timestamp handling.** The preparation helpers can split and order rows across the two streams and shift local times when a feed latency goes negative. The probe confirmed that `validate_event_order` rejects a descending stream and accepts monotone streams with a negative cross-stream latency. A separate call to `correct_local_timestamp` turned fixture offsets of `+10` and `−5` ns into `+115` and `+100` ns with the requested 100 ns base, leaving exchange timestamps unchanged. [Validation helpers][validation-source] · [Data guide][data-docs]

## Issue #316 — Partial fill accounting

GitHub reported [issue #316][issue316] and [fix PR #323][fix323] open on the audit date. The reproduction uses the issue's partial-fill geometry with independent fixture code, plus a maker fee of 10 basis points. A simulated buy rests at 100 behind 10 units. A 15-unit sell trade leaves a 5-unit execution for the order. A later ask can reprice to 100 to exercise the remaining quantity. The full-by-trade and full-by-cross cases calibrate the controls. [Issue and upstream reproduction][issue316] · [Probe](hftbacktest-probe.py)

| Case | Expected position | 2.3.0 position / order status / last exec | 2.4.4 position / order status / last exec |
| --- | ---: | --- | --- |
| Five units, fill entirely by trade | 5 | `5 / Filled / 5` | `5 / Filled / 5` |
| Twenty units, partial only | 5 | `0 / PartiallyFilled / 5` | `0 / PartiallyFilled / 5` |
| Twenty units, partial then crossing ask | 20 | `0 / PartiallyFilled / 5` | `15 / Filled / 15` |
| Twenty units, crossing ask only | 20 | `20 / Filled / 20` | `20 / Filled / 20` |

**E3.** In `2.4.4`, the partial-only case leaves 15 units on the order, with position, balance, fee, and trade count all zero. After the later full completion, the order has no leaves, while local state reports position `15`, balance `−1500`, fees `1.5`, and one trade. Accounting for both chunks at 100 would give position `20`, balance `−2000`, fees `2.0`, and two trades. The full-fill controls matched their expected local accounting.

**E2 root cause.** The latest tagged exchange processor sets `exec_qty` to the current execution chunk, updates exchange-side state, and emits an order response. The local processor updates its accounting only for `Filled` responses, while still copying partial order updates. Its state and the Python recorder therefore omit the earlier chunk. The `2.3.0` exchange additionally queued the order for removal even after a partial match, consistent with the residual staying unfilled in that wheel. The current `master` L2 source retains the `Filled`-only condition. The open PR was inspected for status only. [Tagged local accounting][local-accounting] · [Tagged exchange fill][exchange-fill] · [Older exchange][old-exchange] · [State updates][state] · [Recorder][recorder] · [Master condition][master-local] · [Fix PR][fix323]

## What a benchmark layer could add

The search covered the tagged Rust backtest, Python bindings, data utilities, recorder and statistics, tests, docs, and relevant examples. HftBacktest already includes strategy parameter grid search, a notebook comparing order-latency configurations, extensible single-run metrics, and documentation for price protection. The price-protection tutorial in this tag is a markdown-only notebook. The audit did not locate a released API that defines controlled observation campaigns, pairs comparable decisions, checks positive and negative controls, and produces a provenance-linked robustness report or reliability envelope across engines. These are scoped search results. The study should compare the same workflow against the remaining candidates before making a differentiation claim. [Grid search][grid-search] · [Order-latency example][latency-example] · [Stats implementation][stats] · [Price-protection tutorial][protection]

**Disposition.** Keep HftBacktest on the candidate list for a pinned offline adapter. Reuse its replay, order and feed clocks, and execution model variants where the contract matches. Treat the issue #316 fixture as a model-accounting qualification case before reporting fill, position, or P&L results from the affected configuration. Evaluate RIFT-Bench on the experiment contract and verifiable comparisons. Feed delay and observation rewrites are already demonstrable with HftBacktest.

## Reproduction

The probe ran on Windows x64 with CPython `3.12.13`, NumPy `2.2.6`, Numba `0.68.1`, and llvmlite `0.50.0`. The backtests use only in-memory synthetic events, with no accounts, venue calls, or databases. The upstream checkout contained about 44 MiB of compressed example inputs. None were used or added to RIFT-Bench.

Run from the RIFT-Bench checkout. Package installation may download dependencies. The script runs four order cases on each wheel and the observation, timestamp, and L3 probes on `2.4.4`. Assertions pin the observed version behaviors, including the defect.

```powershell
foreach ($release in '2.3.0', '2.4.4') {
    uv run --isolated --no-project --no-build --python 3.12 `
        --with "hftbacktest==$release" --with "numpy==2.2.6" `
        --with "numba==0.68.1" --with "llvmlite==0.50.0" `
        python docs/competitive/hftbacktest-probe.py
    if ($LASTEXITCODE -ne 0) { throw "Probe failed for $release" }
}
```

The PyPI Windows CPython 3.12 wheels have SHA-256 `4061afcd10687a145b9875c535c78f7b37ca11701dc6480824df690156e06c15` (`2.3.0`) and `ec6b89437325e32941a934a9b8d186e7bc127e8cd90dca5c630025ab8f030339` (`2.4.4`). [2.3.0 files][pypi-old] · [2.4.4 files][pypi]

[release]: https://github.com/nkaz001/hftbacktest/releases/tag/rust-v0.9.4
[pypi]: https://pypi.org/project/hftbacktest/2.4.4/#files
[pypi-old]: https://pypi.org/project/hftbacktest/2.3.0/#files
[license]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/LICENSE
[pyproject]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/py-hftbacktest/pyproject.toml#L5-L19
[scheduler]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/evs.rs#L17-L88
[replay]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/mod.rs#L714-L865
[event-schema]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/types.rs#L314-L340
[local-feed]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/proc/local.rs#L281-L309
[l3-feed]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/proc/l3_local.rs#L221-L256
[python-builder]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/py-hftbacktest/src/lib.rs#L515-L569
[py-offset]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/py-hftbacktest/src/lib.rs#L166-L179
[reader-offset]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/data/reader.rs#L449-L494
[latency-source]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/models/latency.rs#L14-L131
[latency-docs]: https://hftbacktest.readthedocs.io/en/latest/latency_models.html
[queue]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/models/queue.rs#L25-L203
[fill-docs]: https://hftbacktest.readthedocs.io/en/latest/order_fill.html
[depth-tests]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/depth/hashmapmarketdepth.rs#L635-L812
[queue-tests]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/models/queue.rs#L1139-L1254
[py-test]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/py-hftbacktest/tests/test_hftbacktest.py#L54-L76
[data-docs]: https://hftbacktest.readthedocs.io/en/latest/data.html
[validation-source]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/py-hftbacktest/hftbacktest/data/validation.py#L16-L152
[issue316]: https://github.com/nkaz001/hftbacktest/issues/316
[fix323]: https://github.com/nkaz001/hftbacktest/pull/323
[local-accounting]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/proc/local.rs#L76-L123
[exchange-fill]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/proc/partialfillexchange.rs#L129-L245
[old-exchange]: https://github.com/nkaz001/hftbacktest/blob/a7ae7cc7194ac842453a1b7b48afa854ae315c9c/hftbacktest/src/backtest/proc/partialfillexchange.rs#L138-L202
[state]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/src/backtest/state.rs#L37-L46
[recorder]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/py-hftbacktest/hftbacktest/recorder.py#L19-L32
[master-local]: https://github.com/nkaz001/hftbacktest/blob/5f3ec40b2afb764e0fea112f941ed85523ef4e88/hftbacktest/src/backtest/proc/local.rs#L94-L123
[grid-search]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/hftbacktest/examples/6_gridsearch.py
[latency-example]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/examples/Impact%20of%20Order%20Latency.ipynb
[stats]: https://github.com/nkaz001/hftbacktest/tree/a244a14250b42d97fc305569c93c4117cd5e1dff/py-hftbacktest/hftbacktest/stats
[protection]: https://github.com/nkaz001/hftbacktest/blob/a244a14250b42d97fc305569c93c4117cd5e1dff/docs/tutorials/Risk%20Mitigation%20through%20Price%20Protection%20in%20Extreme%20Market%20Conditions.ipynb
