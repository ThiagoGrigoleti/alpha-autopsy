# Conformance Roadmap

The release target is a usable offline verifier for normalized trading-simulator evidence. Dates are relative to review of the consolidated foundation. See the [project state](PROJECT_STATE.md) for delivery status and the [historical Phase 0 plan](PHASE_0.md) for the original research sequence.

| Window | Work | Acceptance |
| --- | --- | --- |
| Weeks 1–2 | Ship the trace contract, oracle, CLI and deterministic reports. Review the scientific assumptions and restore hosted CI when billing allows. | Core tests preserve the CE-02/03 verdicts, validate malformed inputs, and verify installed-wheel use. See #3, #5, #6, #8, #9, #15 and #22. |
| Weeks 3–4 | Standardize collector handoffs, fixture provenance and lifecycle controls. Exercise partial fills, cancellation, rejection and reversal. | Reproduce supported cases for each pinned engine. Each run declares its completeness and reproduces an expected verdict. See #7, #10, #17 and #18. |
| Weeks 5–6 | Review release terms and practitioner utility. Review held-out controls and counterexample diagnostics. | Evidence review, packaged install and report smoke checks, hosted CI, and approved terms and release scope. See #4, #19 and #20. |

**Completed and evidenced:** CE-01 through CE-03 and the ten-competitor review. **Implemented and locally validated:** first reusable core, pending PR review. **Blocked:** hosted CI scheduling and any release that depends on it. **Planned:** held-out controls, collector packaging review, and a release decision. **Superseded:** standalone replay, intervention taxonomy and stale-feed policy ranking as product milestones.
