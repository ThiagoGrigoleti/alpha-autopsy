# Conformance Roadmap

The release target is a usable offline verifier for normalized trading-simulator evidence. Dates are relative to review of the consolidated foundation. See the [project state](PROJECT_STATE.md) for delivery status and the [historical Phase 0 plan](PHASE_0.md) for the original research sequence.

| Window | Work | Acceptance |
| --- | --- | --- |
| Weeks 1–2 | Review the M1 candidate, restore hosted CI, and resolve the distribution terms. | Review the [release checklist](ops/RELEASE_CHECKLIST.md) and record the CI and license decisions. See #4, #9, #20 and #22. |
| Weeks 3–4 | Run the standalone task with a practitioner after authorization. Identify the first obstacle to validating a real simulator trace. | Record time to first useful diagnostic and which required fields were hardest to observe. See #19. |
| Weeks 5–6 | Improve the highest-impact capture or diagnostic obstacle supported by feedback, and rerun pinned controls. | Repeat a candidate's real investigation with reproducible provenance and documented limits. Prioritize #7, #8, #10, #17 and #18 by evidence. |
| M3 (Completed on private branch) | Adversarial oracle audit, independent lot-pool reference oracle, 35-operator trace mutation & 22-mutant software mutation suites, dependency-aware trace/native minimizer, capability manifests, differential hardening, local campaign runner, frozen confirmatory evaluation, and live 3-engine discrepancy dossier. | All 8 frozen confirmatory gates passed (`3211/3211`), 0 incorrect conclusive verdicts, clean offline Python 3.12 & 3.13 wheels verified. See [Technical Report](research/TECHNICAL_REPORT_M3.md) and [Handoff](ops/MISSION_HANDOFF.md). |

The reusable core and research evidence are integrated. The M1–M3 progression focuses on correctness, independent verification, adversarial testing, counterexample reduction, isolated engine provenance, and offline wheel reproducibility. Public release remains gated on licensing (#4) and hosted CI billing resolution (#22). Broad matching comparisons, additional engines and dashboards require evidence of user demand.
