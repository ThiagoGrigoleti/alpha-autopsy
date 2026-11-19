# Product and Architecture

RIFT-Bench verifies accounting and order-lifecycle conformance in quantitative simulation engines. It consumes normalized evidence, independently replays recorded execution, reconciles native checkpoints, and emits auditable verdicts. Capture qualification is part of the result.

| Component | Responsibility |
| --- | --- |
| Engine collectors | Build synthetic scenarios and record engine-specific evidence in isolated environments. Declare missing or coalesced observations. |
| Capture contract | Identify source, scenario, ordered records, accounting assumptions, and required checkpoints. Validate structure before evaluation. |
| Independent oracle | Replay signed quantities, gross cash flow, fees, average-cost realized PnL, and supported lifecycle transitions. |
| Reports and provenance | Preserve scenario verdicts, exact expected and observed values, capture gaps and SHA-256 digests. |
| Regression tests | Replay preserved engine evidence and controlled mutations. Separate a reproduced native discrepancy from injected trace errors. |

The first release scope includes partial fills, cancellations, rejections, round trips, reversals, mutations and reproducibility. Counterexample minimization is planned where event dependencies permit it. Strategy discovery, forecasting, exchange simulation, dashboards, autonomous financial decisions and large-scale infrastructure are outside this release scope. [ADR 0003](../adr/0003-conformance-core.md)

## Research claims and falsifiers

1. **Portability.** One ledger and lifecycle rule set can reproduce the predeclared verdicts on all supported scenarios from distinct engines. Compare each scenario's status and independently derived checkpoints with its committed reference. A supported control requiring engine-specific mathematics or producing a wrong verdict falsifies this claim for that case.
2. **Evidence qualification.** The verifier detects declared, independently observable trace inconsistencies while preserving valid controls and withholding verdicts for known capture gaps. Measure verdict agreement on held-out controls, mutations and missing observations. One wrong conclusive verdict on a qualified control or a known capture gap, or an undetected predeclared observable fault, falsifies the claim for that suite.

The existing CE-01 through CE-03 results are exploratory evidence. The tested cases do not establish correctness for arbitrary instruments, realistic matching, independent correctness of all source data, or market outcomes. [Competitive matrix](../research/COMPETITOR_MATRIX.md) · [Capture contract](CAPTURE_V1.md)
