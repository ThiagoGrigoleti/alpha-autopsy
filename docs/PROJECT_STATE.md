# Project State

Independent accounting and order-lifecycle conformance for quantitative simulators. The current milestone delivers the first offline verifier and reproducibility baseline. [Scope ADR](adr/0003-conformance-core.md) · [Roadmap](ROADMAP.md)

| State | Evidence or work |
| --- | --- |
| Completed | Research PRs #21 and #23–#28 are merged to `main` at `8b9afc46bb7bb2467ed7da8f4d5e465016bf0f4b`. CE-01/02/03 and the ten-competitor matrix remain preserved. [Recovery inventory](ops/PR_RECOVERY.md) |
| In review | [PR #29](https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/29) delivers the v1 capture contract, packaged oracle and CLI directly against `main`. The last validated code commit is `fd77b0e3cf9190cb9c8bc536a8ab5ee76d75259c`. Validation passed 68 tests on Python 3.12 and 36 core tests on 3.13. The installed 3.12 wheel verified both Backtrader controls. [Contract](architecture/CAPTURE_V1.md) |
| Blocked | Hosted CI is rejected before job creation by an account billing lock. Issue #22 remains open. [Diagnosis and local checks](ops/CI_DIAGNOSIS.md) |
| Active | Review #6 and #15 for the contract and CLI, #9 for core validation, and #4 for release terms. Four milestones track research evidence, the core, adapter reproducibility and pre-release readiness. Branch protection is unavailable for the current private-repository plan. |
| Planned | Review the pre-release after an end-to-end hosted run, terms review and maintainer approval. [Roadmap](ROADMAP.md) |
| Superseded | Paired stale-feed, generic replay and policy-ranking product milestones. [Historical plan](PHASE_0.md) |

The native HftBacktest defect and artificial mutations are recorded separately. Coalesced responses and unavailable native PnL limit some HftBacktest verdicts. Coverage declarations depend on collectors. Backtrader package terms need review before distribution. Historical experiments, limitations and negative results remain in the [research log](RESEARCH_LOG.md).
