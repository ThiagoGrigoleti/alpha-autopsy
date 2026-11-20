# M2 Baseline Audit

Audit date: 2026-11-20, America/Sao_Paulo. Evidence source: the dated operator snapshot archived with the mission evidence, cross-checked against `docs/ROADMAP.md`, `docs/PROJECT_STATE.md`, `docs/ops/PR_RECOVERY.md`, `docs/architecture/CAPTURE_V1.md` and `src/rift/cli.py`. This audit records the observed baseline only. It does not assert acceptance of M1 or M2, and it does not add evidence the snapshot lacks.

## Base choice

The original clone was clean, had one worktree and no tags, and stood on `feat/M1-alpha-readiness` at `9d585949f8effad8810cf11dbe7057cde9ba8ae3`. GitHub was authenticated against a private repository. Remote `main` was confirmed at `514e5968736c674eb27c5110b01a7d9a9994ab9d`, which is the merge of PR 29.

PR 30 was the only open PR, shared the same candidate HEAD, reported a `CLEAN` merge state and had no status checks. Hosted workflow runs `44621552283`, `44621550249` and `44621535402` ended in `startup_failure`.

The candidate branch was selected as the stack base so the M1 fixes are retained. No M1 release was made; the base is a review candidate, not a released tag.

## Relevant history and handoff

`PR_RECOVERY.md` records the pre-integration inventory: the starting checkout on 2026-11-19 was clean at #28, remote `main` was `82eafaf4ffdfb46f921950ac6c1f3dcc095b6553`, and seven open, mergeable PRs had no required review or check rollup. The repository was private, `main` was reported unprotected, merge commits were enabled, automatic head-branch deletion was disabled, and remote CI was blocked before job creation. The rulesets endpoint returned HTTP 403 with a plan restriction, and the REST resource had no native stack metadata.

The seven PRs were integrated in dependency order with merge commits: #21 Phase 0 planning, #23 HftBacktest audit, #24 TickChaos audit, #25 NautilusTrader audit, #26 CE-01 accounting, #27 CE-02 stateful oracle, #28 CE-03 portability. Each row depended on the previous row; source branches were kept and no history rewrite was performed. Resulting merge commits on `main` were:

| PR | Merge commit |
| --- | --- |
| #21 | `6784179feb926f94c07ffe5d71533dfefb81a86d` |
| #23 | `fb6cf919d1a72b88913e4c9ae012b464cf20d786` |
| #24 | `c2c174043411f451acfaec00957668fc1aa3c8a5` |
| #25 | `593990b1c26fe1bcfa6d7643ae157d940cf27d64` |
| #26 | `ba0e48c29d8a503c69d2220b0853f2f8b045cbd4` |
| #27 | `02845de5619f1cd49ed3330fccb9150dd3c55de7` |
| #28 | `8b9afc46bb7bb2467ed7da8f4d5e465016bf0f4b` |

`PROJECT_STATE.md` records PR #29 as completed, merged at `514e5968736c674eb27c5110b01a7d9a9994ab9d`, with local validation and explicit CI status; CE-01/02/03 and the ten-competitor matrix remain preserved. The M1 candidate branch `feat/M1-alpha-readiness` is in review. The local `main` was fast-forwarded to the final merge during recovery, and the conformance-core branch started from that consolidated `main`.

The snapshot's short history confirms the ordering: `9d58594` (docs: prepare M1 release gates and independent quickstart), `6563b5c` (feat: harden conformance diagnostics and alpha regression tests), `514e596` (Merge PR #29), `5ea0567` (fix: qualify capture ordering and preserve earlier findings), `c655ff1` (docs(ops): record the foundation review checkpoint), `fd77b0e` (feat: add reusable simulator conformance verifier), then the #28, #27, #26, #25, #24, #23 and #21 merges.

Handoff state: PR 30 is the only open PR on the same candidate HEAD with a clean merge state, hosted CI is non-running (startup failures), and no M1 release exists. Any continuation must treat the candidate branch as the base and must not infer that CI passed.

## M1 status

`PROJECT_STATE.md` places M1 in review: it hardens the first offline verifier and prepares a private `0.1.0a1` candidate. The validated code commit is `6563b5c43bc538fea90ab2a63d21c7353e659b95`, reported as passing 91 tests on Python 3.12 and 59 core tests on 3.13, with both clean wheel installations producing the expected diagnostics and stable report bytes. The snapshot independently records the candidate baseline as 59 tests on each of Python 3.12 and 3.13.

M1 is not accepted or released. Blocking gates in `PROJECT_STATE.md` are hosted CI rejected before job creation by the billing lock in #22, and public distribution requiring an approved license and notices tracked in #4. Active work is review of the M1 PR, hosted verification in #9 and release-gate review in #20. Independent researcher evaluation is planned pending authorization in #19. The snapshot corroborates the CI block: three workflow runs ended in `startup_failure` rather than completing, and PR 30 has no status checks.

No M1 release tag exists (the clone had no tags, and the snapshot states no M1 release). The candidate remains reviewable locally only.

## Supported CLI and tests versus missing pairwise compare

`src/rift/cli.py` exposes a single subcommand, `verify`, over an existing normalized capture:

- `rift verify --trace PATH` (required input capture JSON)
- `rift verify --trace PATH --scenario NAME` (evaluate one named scenario)
- `rift verify --trace PATH --output DIRECTORY` (write report artifacts to a new directory)
- `rift --version` reports the installed `rift-bench` package version.

Exit behavior is defined by the CLI: `PASS` maps to exit 0, `FAIL` maps to exit 1, and any other status maps to 2. Unreadable input raises an `OSError`, which exits 2 with an error message. The CLI delegates parsing and verdicts to `verify_capture` and formats output through `describe`/`write_report`; there is no comparison command, no second-trace argument and no engine-to-engine mode.

The snapshot's executed checks were:

| Check | Command | Result |
| --- | --- | --- |
| Candidate baseline, Python 3.12 | `uv run --locked --python 3.12 python -m pytest --basetemp LOCAL_UNIQUE_PATH` | 59 tests passed |
| Candidate baseline, Python 3.13 | `uv run --locked --python 3.13 python -m pytest --basetemp LOCAL_UNIQUE_PATH` | 59 tests passed |
| CLI smoke, Backtrader round trip | `uv run --locked --python 3.12 rift verify --trace experiments/ce03/evidence/backtrader.json --scenario round_trip` | exited 0 |

The exit-0 result is consistent with a `PASS` verdict under the CLI mapping above; the snapshot records the exit code, not a verdict string. Bare `pytest` did not resolve `experiments` imports, and the default Windows pytest temporary directory was inaccessible, so the documented `uv run --locked` form and an explicit base temp path are part of the reproducible baseline. No database was involved, and the sandbox mock succeeded with four simulated calls.

Not present in the baseline: any pairwise or differential comparison across two captures, any cross-engine alignment subcommand, and any claim that two captures of the same scenario reconcile. These are absences in the observed CLI, not failures of the existing verifier.

## Formal roadmap versus proposed differential increment

The formal roadmap (`ROADMAP.md`) sets a release target of a usable offline verifier for normalized trading-simulator evidence across three windows:

1. Weeks 1–2: review the M1 candidate, restore hosted CI and resolve distribution terms; record CI and license decisions (see #4, #9, #20, #22).
2. Weeks 3–4: run the standalone practitioner task after authorization and identify the first obstacle to validating a real simulator trace (see #19), recording time to first useful diagnostic and the hardest required fields.
3. Weeks 5–6: improve the highest-impact capture or diagnostic obstacle supported by feedback and rerun pinned controls (prioritize #7, #8, #10, #17, #18 by evidence).

The roadmap explicitly says broad matching comparisons, additional engines and dashboards require evidence of user demand. It does not schedule pairwise comparison.

A proposed narrowly scoped differential research increment, offered here as a proposal only and not as an accepted roadmap change: given two normalized v1 captures of the same scenario, compare their declared-basis accounting checkpoints (position, gross flow, fees, realized gross/net) and lifecycle observations under `CAPTURE_V1.md` semantics, reporting aligned agreements and first divergence rather than a new verdict taxonomy. To stay narrow, it would:

- accept only captures both already supported by the existing verifier, with matching `schema_version`, `engine` identity recorded separately, scenario ID, basis `linear_average_cost`, currency and instrument;
- reuse the documented `1e-8` absolute numeric tolerance and exact native state/cumulative-quantity comparison;
- return `INCOMPARABLE` when schema, basis, currency, instrument or coverage qualifications do not align, and `INCONCLUSIVE` for declared gaps or missing checkpoints;
- emit findings in capture order and name the first divergence;
- require no new collector, database or network access.

This proposal is not implemented, not tested and not accepted. It must not be read as an M1/M2 acceptance claim.

## Representative fixtures and expected outcomes

`CAPTURE_V1.md` documents three supported normalization paths: HftBacktest 2.4.4 (CE-02 collector; coalesced responses can hide individual fills, native realized PnL unavailable in the tested collector, known partial-cancel accounting discrepancy independently supported), NautilusTrader 1.231.0 (CE-02 collector; fixtures cover a partial cancel, a round trip and a post-only reject) and Backtrader 1.9.78.123 (CE-03 collector; fixtures cover a round trip and two partial executions followed by cancellation, with bar-based matching and callback times having distinct semantics).

| Fixture / scenario | Source | Expected outcome |
| --- | --- | --- |
| Backtrader round trip, `experiments/ce03/evidence/backtrader.json`, scenario `round_trip` | Backtrader 1.9.78.123 / CE-03 | Documented command exited 0, consistent with `PASS` under the CLI exit mapping. |
| NautilusTrader round trip, partial cancel and post-only reject | NautilusTrader 1.231.0 / CE-02 | Each must be evaluated under v1 semantics; no pass claim is made here beyond the fixture coverage statement. |
| HftBacktest partial-cancel accounting case | HftBacktest 2.4.4 / CE-02 | Known partial-cancel discrepancy is independently supported; missing native PnL alone does not invalidate a separately supported quantity or cash discrepancy. |
| Backtrader two partial executions then cancellation | Backtrader 1.9.78.123 / CE-03 | Must reconcile under v1 lifecycle rules; no pass claim is made here. |

Verdict rules from `CAPTURE_V1.md`: `PASS` when all required observations reconcile under declared semantics; `FAIL` when qualified evidence contradicts a lifecycle rule or an available checkpoint; `INCONCLUSIVE` for malformed evidence, declared capture gaps, missing checkpoints or unavailable observations without an independent contradiction; `INCOMPARABLE` for unsupported schema or valid but unsupported accounting semantics such as mixed fee currencies or nonflat initialization. Artificial mutations must remain identified as such, and a declared complete capture cannot rule out hidden or correlated source errors.

## Limits of this audit

Only the six listed paths were read; no directories, databases, credentials or external services were accessed. Hosted CI success is not established; only `startup_failure` runs and absent status checks are recorded. Test counts and the single CLI result are those reported in the snapshot, not re-executed in this audit. Acceptance of M1, M2 or the proposed differential increment is not claimed.
