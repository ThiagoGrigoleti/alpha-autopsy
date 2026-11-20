# Project State

Independent accounting and order-lifecycle conformance for quantitative simulators. M1 hardens the first offline verifier and prepares a private `0.1.0a1` candidate for review. [Scope ADR](adr/0003-conformance-core.md) · [Roadmap](ROADMAP.md)

| State | Evidence or work |
| --- | --- |
| Completed | [PR #29](https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/29) merged at `514e5968736c674eb27c5110b01a7d9a9994ab9d` with local validation and explicit CI status. CE-01/02/03 and the ten-competitor matrix remain preserved. [Recovery inventory](ops/PR_RECOVERY.md) |
| In review | M1 candidate branch `feat/M1-alpha-readiness`. Validated code commit `6563b5c43bc538fea90ab2a63d21c7353e659b95` passed 91 tests on Python 3.12 and 59 core tests on 3.13. Both clean wheel installations produced the expected diagnostics and stable report bytes. [Validation](ops/M1_VALIDATION.md) · [Open PRs](https://github.com/ThiagoGrigoleti/alpha-autopsy/pulls) |
| Blocked | Hosted CI is rejected before job creation by the billing lock in #22. Public distribution also requires an approved project license and notices, tracked in #4. [Diagnosis](ops/CI_DIAGNOSIS.md) · [Compliance](ops/RELEASE_COMPLIANCE.md) |
| Active | Review the M1 PR, complete hosted verification in #9, and review release gates in #20. |
| Experimental | RIFT-M2-01 compares two normalized Capture v1 traces for one scenario under declared controls. [Contract and reproduction](architecture/DIFFERENTIAL_V1.md) |
| Planned | Obtain authorization for independent researcher evaluation in #19, then use findings to prioritize collection and diagnostic improvements. [Evaluation brief](research/M1_EVALUATION.md) |
| Superseded | Paired stale-feed, generic replay and policy-ranking product milestones. [Historical plan](PHASE_0.md) |

Coalesced responses and unavailable native PnL limit HftBacktest coverage. A correctly qualified native discrepancy remains distinct from artificial case mutations. The wheel contains no collectors or engine dependencies. [Engine matrix](architecture/ENGINE_COMPATIBILITY.md) · [Release checklist](ops/RELEASE_CHECKLIST.md)
