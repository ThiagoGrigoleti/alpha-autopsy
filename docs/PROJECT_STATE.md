# Project State

Independent accounting and order-lifecycle conformance for quantitative simulators. M3 advances the offline verifier into an adversarial conformance research framework on branch `feat/RIFT-M3-adversarial-conformance` (stacked on PR #32 / M2-02) while preserving the zero-dependency `0.1.0a1` core wheel. [Scope ADR](adr/0003-conformance-core.md) · [M3 ADR](adr/0005-adversarial-conformance-and-campaign-architecture.md) · [Roadmap](ROADMAP.md)

| State | Evidence or work |
| --- | --- |
| Completed (main) | [PR #29](https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/29) merged at `514e5968736c674eb27c5110b01a7d9a9994ab9d`. CE-01/02/03 and the ten-competitor matrix remain preserved unmodified. [Recovery inventory](ops/PR_RECOVERY.md) |
| In review (PR stack) | Open PR #30 (`feat/M1-alpha-readiness`), PR #31 (`feat/RIFT-M2-01-differential-validation-v31`), and PR #32 (`feat/RIFT-M2-02-controlled-cross-engine`, `6e7d917`). Not auto-merged. |
| Active (M3 branch) | `feat/RIFT-M3-adversarial-conformance`: formal invariant catalog & isolated lot-pool reference oracle (`M3.1`), 10,000-scenario stateful/metamorphic campaign + 35-operator trace mutation lab + 22/22 software mutation kills (`M3.2`), dependency-aware trace & native DDmin minimizer (`M3.3`), versioned engine capability manifest + hardened `rift compare` + live 3-engine adversarial experiments & discrepancy dossier (`M3.4`), local campaign runner (`rift campaign`, `rift report`) + pre-registered frozen confirmatory evaluation (`3211/3211`, 0 incorrect conclusive verdicts, `M3.5`), JSON schemas + clean wheel verification on Python 3.12 & 3.13 + private technical report (`M3.6`). [Technical report](research/TECHNICAL_REPORT_M3.md) · [Handoff](ops/MISSION_HANDOFF.md) |
| Blocked | Hosted CI is rejected before job creation by the billing lock in #22 (local CI-equivalent verification used instead). Public distribution requires an approved project license and third-party notices, tracked in #4. [Diagnosis](ops/CI_DIAGNOSIS.md) · [Compliance](ops/RELEASE_COMPLIANCE.md) |
| Planned | Owner review of the stacked PRs (#30–#32 and M3), resolution of #4 and #22, and authorized external practitioner evaluation (#19). [Evaluation brief](research/M1_EVALUATION.md) |
| Superseded | Paired stale-feed, generic replay and policy-ranking product milestones. [Historical plan](PHASE_0.md) |

All three pinned simulators (`hftbacktest 2.4.4`, `nautilus-trader 1.231.0`, `backtrader 1.9.78.123`) remain isolated in external subprocess environments; the core wheel declares zero third-party runtime dependencies. [Capability matrix](architecture/ENGINE_CAPABILITY_MATRIX.md) · [Discrepancy dossier](research/PRIVATE_DISCREPANCY_DOSSIER.md)
