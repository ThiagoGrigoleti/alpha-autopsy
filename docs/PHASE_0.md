# Phase 0 — Discovery, Architecture, and Proof of Concept

**Historical plan.** CE-03 led to an approved scope pivot. Use the [current roadmap](ROADMAP.md) for active milestones. The original research gates and rationale remain below for reference.

Prepare four weekly sprints leading to the M0 decision. The issue estimates total 62 hours. Start Week 1 after the project owner gives the go-ahead. Schedule later work only after the preceding sprint meets its gate.

Use one active issue at a time. Each issue records its evidence, dependencies, and acceptance check. Use Python 3.12 as the reference interpreter for the proof of concept and retain the current 3.13 compatibility check. The installed Python package and CLI are both named `rift`.

## Sprint 1 — Research baseline

Establish the gap, the measurable research question, and the data path before committing to the contracts.

| Issue | Task | Estimate | Depends on | Acceptance evidence |
| --- | --- | --- | --- | --- |
| RIFT-001 | Set up repository workflow and backlog | 2h | — | Private repository, issue and PR conventions, four milestones, and the status of Projects and branch protection are documented. |
| RIFT-002 | Audit ten or more competitors | 4h | — | Each entry has primary evidence linked to a version or commit, license information, comparable capability fields, and a record of what was exercised. |
| RIFT-003 | Write Research Specification v0.1 | 3h | RIFT-002 | Define the measured conclusion, paired comparison, intervention taxonomy, primary metrics, and confirmation criteria. |
| RIFT-004 | Review data, licenses, and dependencies | 2h | — | Document an original synthetic path, an external data option with verified terms, third-party constraints, and the decision on the source-code license. |
| RIFT-005 | State the contribution and falsifiable hypotheses | 3h | RIFT-002, RIFT-003, RIFT-004 | Support the differentiation with evidence and give at least two hypotheses with outcomes that would falsify them. |

All five issues are P0. The first research issue is **RIFT-002**, starting with HftBacktest as the first evidence record and using the same rubric for the rest. GitHub planning and the code license can be resolved in their own issues while the private review proceeds.

**Gate — Research Baseline Approved.** At least ten audited tools, a measurable research question, at least two falsifiable hypotheses with primary metrics, and a documented synthetic and external data path under applicable terms. Update the [competitor matrix](research/COMPETITOR_MATRIX.md), [research specification](research/RESEARCH_SPEC.md), [data policy](research/DATA_LICENSES.md), [research log](RESEARCH_LOG.md), and [project state](PROJECT_STATE.md) with the evidence.

## Sprint 2 — Canonical contracts

Define the market truth stream, delivered observations, policy decisions, and simulated execution records independently of any engine.

| Issue | Task | Estimate | Depends on | Acceptance evidence |
| --- | --- | --- | --- | --- |
| RIFT-006 | Define canonical contracts and types | 4h | Sprint 1 gate | Specify `MarketEvent`, `Observation`, `Order`, `Fill`, `Scenario`, and `ExperimentResult` and record temporal and numeric semantics in a new ADR. |
| RIFT-007 | Define scenario and seed schema | 3h | RIFT-006 | The same schema represents nominal and delayed-observation cases with explicit units, seeds, and ordering rules. |
| RIFT-008 | Define policy and adapter interfaces | 3h | RIFT-006 | A minimal policy can operate on observations available at decision time via an engine-independent interface. |
| RIFT-009 | Set up invariant tests, typing, and CI | 3h | RIFT-006 | Run at least 12 meaningful contract and invariant checks across the sprint; record type checks and hosted CI status. |
| RIFT-010 | Author deterministic contract fixtures | 3h | RIFT-007, RIFT-008 | Version nominal and delayed-observation fixtures and verify that both are expressible under the same contracts. |

**Gate — Canonical Model v0.1.** All six contracts and a canonical-model ADR, explicit `event_time`, `observation_time`, `decision_time`, and execution time where applicable, integer price ticks, explicit quantity units, deterministic ordering and seed rules, at least 12 passing contract and invariant tests, and nominal and intervened fixtures. Assign the next available ADR number after the existing scope ADR.

## Sprint 3 — Deterministic vertical slice

Run the first paired experiment offline. Compare the nominal feed with a synthetic 250 ms delivery delay. Keep reference events, matched decision opportunities, and policy configuration fixed. Treat 250 ms as a demonstration parameter.

| Issue | Task | Estimate | Depends on | Acceptance evidence |
| --- | --- | --- | --- | --- |
| RIFT-011 | Generate a deterministic market trace | 3h | Sprint 2 gate | A fixed scenario and seed create identical ordered reference events across repeated runs. |
| RIFT-012 | Implement replay and its clock | 4h | RIFT-011 | Decisions consume only observations already delivered. Equal-time events follow the documented tie-breaking rule. |
| RIFT-013 | Add configurable observation delay | 3h | RIFT-012 | A zero-delay control preserves the nominal trace; changing delay leaves the reference events identical. |
| RIFT-014 | Add baseline policies and decision tracing | 3h | RIFT-012, RIFT-013 | Record actions, decision and observation times, and observed state for a sensitive baseline and a simple protection control. |
| RIFT-015 | Add report, CLI, and end-to-end checks | 4h | RIFT-013, RIFT-014 | A documented command runs both cases, reports aligned decision divergence, and reproduces the result with fixed inputs. |

**Gate — First Working Experiment.** A single offline command runs events → observations → policy → actions → metrics. Repeat runs agree on the experimental outputs. A sensitive fixture crosses a known decision boundary, and a negative control preserves the decisions expected by the fixture.

## Sprint 4 — Validation and M0 decision

Run the matched grid at **0, 50, 250, and 500 ms**. Treat every positive value as a synthetic test condition. Keep traces and policy settings matched within each comparison.

| Issue | Task | Estimate | Depends on | Acceptance evidence |
| --- | --- | --- | --- | --- |
| RIFT-016 | Run the preliminary delay grid | 4h | Sprint 3 gate | Compare the nominal control and three positive delays in matched cases. |
| RIFT-017 | Extend positive and negative controls | 3h | RIFT-015 | Verify the expected changes and invariances on fixtures beyond the first demonstration. |
| RIFT-018 | Record provenance and generate a report | 3h | RIFT-016, RIFT-017 | Report decision divergences and timestamps with seeds, code revision, data hashes, configuration, reproduction command, and limitations. |
| RIFT-019 | Seek qualified technical feedback | 2h | RIFT-015 | Prepare a redacted reproducible demo and record five authorized outreach attempts and the responses actually received. The owner authorizes external messages separately. |
| RIFT-020 | Update competitive review and write M0 decision | 3h | RIFT-016, RIFT-017, RIFT-018, RIFT-019 | Link the experiment, competitor evidence, data path, and feedback record to a documented decision and its rationale. |

**Gate — M0.** Review the comparison grid, experiment controls, reproducibility report, and feedback record. Report claims about the tested synthetic conditions separately from any anticipated economic or causal inference. Record responses received as such. Any unresolved gate should be reflected in the decision.

| Decision | Evidence required |
| --- | --- |
| Go | Defensible contribution, viable contracts, reproducible experiment, and sustainable data path. |
| Conditional Go | The technical case holds, and each unresolved question has an owner, a deadline, and a check. |
| Pivot | The competitor audit finds an equivalent workflow or the measured contribution is weak. |
| No-Go | Reproducibility, correctness, or viability requires a scope beyond the agreed constraints. |

## Release checkpoints

The planned tags are `v0.0.1` after Sprint 1, `v0.0.2` after Sprint 2, `v0.1.0-alpha.1` after Sprint 3, `v0.1.0-alpha.2` after Sprint 4, and `v0.1.0` at the Week 8 core milestone. Create a tag after its stated evidence is verified. Public release and data sharing require approval.
