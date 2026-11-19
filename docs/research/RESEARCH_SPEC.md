# Research Specification

**Historical Week 1 draft.** The simulator conformance scope supersedes the paired-policy proposal below. See the [current scope and falsifiers](../architecture/OVERVIEW.md) and the [CE-03 decision](../../experiments/ce03/README.md).

## Research question

Under which controlled changes in observation quality, execution assumptions, and market regime do policy decisions, relative rankings, and predeclared risk constraints remain stable?

| Intervention family | Initial examples | Experimental target |
| --- | --- | --- |
| Observation integrity | Stale feed, latency, loss, duplication, event reordering | Information available to the policy |
| Execution-model uncertainty | Fees, latency, fill and queue assumptions, slippage | Mapping from simulated orders to outcomes |
| Market regime | Liquidity, spread, volatility, order-flow persistence | Market trace or scenario generating the experiment |

## First experiment

Use one synthetic trace, one simple policy, and a stale-feed intervention. Replay a nominal and an intervened run with matched inputs where the intervention permits. Keep the reference market events fixed while the policy receives the intervened observation stream. Compare the aligned decision traces and record the reason for any divergence.

Predeclare a fixture where an unchanged observation should preserve decisions and a fixture where a stale observation should cross the policy's decision boundary. Check that repeating a case with the same inputs reproduces the event ordering and decision trace. These fixtures establish software behavior under known conditions.

## Candidate hypothesis tests

- **Observation.** The fraction of differing decisions is at most a predeclared tolerance over selected stale-feed conditions. A paired estimate beyond that tolerance, with its uncertainty accounted for, falsifies the stability claim for that tested condition.
- **Execution.** A nominal policy ranking remains stable across the selected fill and latency assumptions. A statistically supported reversal in a matched scenario falsifies the ranking claim for that condition.

Fix the policy versions, paired units, primary ranking metric, tolerances, and decision rule before confirmatory evaluation. Keep held-out seeds or episodes separate from tuning. Record exploration and control multiplicity when making simultaneous claims.

## Reliability envelope

For each tested combination of observation, execution, and regime settings, report the estimated decision or ranking effect, uncertainty, and whether each predeclared risk constraint was met. An inconclusive result stays inconclusive. The envelope contains the tested combinations that satisfy the declared criteria. Untested combinations have unknown status.
