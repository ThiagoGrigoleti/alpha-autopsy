# External Evaluation Brief

## Problem and task

A simulator can report the correct final portfolio even when an earlier checkpoint disagrees with the observed executions. A reviewer needs the earliest divergence and enough evidence to distinguish an accounting contradiction from a missing trace record. RIFT-Bench rebuilds linear accounting and lifecycle state from normalized events and compares the result with each checkpoint the collector supplies.

Use the [install guide](../INSTALL.md) and [synthetic quickstart](../../examples/README.md) to run the clean scenario and the artificial `cash_mismatch` case. Compare the terminal checkpoints first. They agree. Then inspect the independent report: it identifies `opened` and explains why gross flow should have been USD -2,000 instead of USD -1,800. Both results can be reproduced with the same input hash.

## Comparison with native reporting

In the actual Backtrader CE-03 round trip, the native closed-trade analyzer already measured USD 20 gross and USD 19.58 net, consistent with the oracle. The external verifier additionally reconciled open-trade checkpoints and a partial-fill cancellation against the ordered execution record. In the separate HftBacktest example, the collector exposes the known partial-cancel discrepancy and separately marks coalesced receipts as inconclusive. The quickstart's cash mismatch is injected and represents no engine bug. [Backtrader evidence](../../experiments/ce03/README.md#incremental-value-and-cost) · [HftBacktest evidence](../../experiments/ce02/README.md#engine-results)

## What the verdict establishes

A PASS means the captured lifecycle and required checkpoints reconcile under the declared flat-start, single-instrument, single-quote, positive-price average-cost model. FAIL identifies the checkpoint or lifecycle event with conflicting evidence. INCONCLUSIVE describes missing or ambiguous observations. INCOMPARABLE identifies a valid convention outside v1. A source can omit executions and publish mutually consistent observations, so the verifier depends on capture qualification. It does not validate matching accuracy, market realism, or arbitrary instruments. [Capture contract](../architecture/CAPTURE_V1.md) · [Engine compatibility](../architecture/ENGINE_COMPATIBILITY.md)

## Questions for a researcher

1. Could you reproduce both results from the wheel and capture alone? Record any missing step.
2. Could you locate the first bad checkpoint and explain the expected value before reading the solution?
3. Which native tool would you normally use? Would the capture and portable report help with a real investigation?
4. Which data would be hardest to collect from your simulator? Can you distinguish unobservable cases from actual failures?
5. Which unsupported accounting convention would most affect adoption, and why?

The materials are ready for private review. No independent user feedback or outreach is recorded.
