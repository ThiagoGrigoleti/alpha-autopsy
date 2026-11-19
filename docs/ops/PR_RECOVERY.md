# Pull Request Recovery

## Pre-integration inventory

The starting checkout on 2026-11-19 was clean at #28. Remote `main` was `82eafaf4ffdfb46f921950ac6c1f3dcc095b6553`. GitHub listed seven open, mergeable PRs with no required review or check rollup. The REST resource had no native stack metadata. The repository is private, `main` was reported unprotected, and merge commits were enabled. The rulesets endpoint returned HTTP 403 with a plan restriction. Automatic head-branch deletion was disabled. Remote CI was blocked before job creation. [CI diagnosis](CI_DIAGNOSIS.md) · [GitHub stack API](https://docs.github.com/en/pull-requests/reference/stacked-pull-requests-apis-and-webhooks)

| PR | Purpose | Original base → head | Head commit | Effective diff | Validation |
| --- | --- | --- | --- | --- | --- |
| [#21](https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/21) | Phase 0 planning | `main` → `docs/RIFT-001-phase-0` | `0d2a43bc10ebcc3b7586f30bf4ed523aa1288648` | 8 planning, contribution and template files | Documentation delta and whitespace checked. Inherited core checks covered by validation at #28. |
| [#23](https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/23) | HftBacktest audit | `docs/RIFT-001-phase-0` → `docs/RIFT-002-hftbacktest-audit` | `58ea1922c1214d97a1b63eda889fe3a3771fd650` | 5 files, including Python probe and audit | Standalone 2.3.0 and 2.4.4 probes exited zero during recovery. CE-01 and CE-02 cover the 2.4.4 capture path. |
| [#24](https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/24) | TickChaos audit | `docs/RIFT-002-hftbacktest-audit` → `docs/RIFT-002-tickchaos-audit` | `2bd87284c63082c9c516b239845e84d95b11705c` | 5 files, including Rust probe and audit | Historical 119 passing upstream tests plus three audit probes. Source and whitespace checked during recovery. |
| [#25](https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/25) | NautilusTrader audit | `docs/RIFT-002-tickchaos-audit` → `docs/RIFT-002-nautilustrader-audit` | `47cedc2fe097d87ff3b1803caede499417f8cda4` | 10 files, including probe, fixture, dependency pins and results | Standalone 1.231.0 probe exited zero during recovery. CE-01 and CE-02 cover the accounting capture path. |
| [#26](https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/26) | CE-01 accounting | `docs/RIFT-002-nautilustrader-audit` → `experiment/CE-01-accounting-conformance` | `e296fc3cc1e06f40c5fdc85b6eb4aa9ef19abba2` | 14 files, including evaluator, adapters, fixtures, tests and evidence | CE-01 tests and isolated capture rerun. |
| [#27](https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/27) | CE-02 stateful oracle | `experiment/CE-01-accounting-conformance` → `experiment/CE-02-stateful-accounting` | `33e57aa0722d5829e7d1f8dc2223aacd583eaba4` | 15 files, including oracle, mutations, tests and evidence | 17 tests and isolated capture rerun. |
| [#28](https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/28) | CE-03 portability | `experiment/CE-02-stateful-accounting` → `experiment/CE-03-independent-backend` | `e4bc40aefe683b6acbebc4b4392ff609659b458f` | 14 files, including Backtrader controls and competitor triage | Core, CE-01 and CE-03 combined 16 tests with live Backtrader. |

Git shows one unique content commit per PR. Each row depends on the previous row. Squashing, rebasing or deleting parent branches during recovery could obscure patch ancestry or disturb dependent PRs.

## Checkpoint and integration procedure

Local backup refs under `refs/recovery/rift-20261119/` retain `main` and each `pr-<number>` at its original commit. The full SHAs above also identify content retained on the existing remote head branches.

Integrate #21 → #23 → #24 → #25 → #26 → #27 → #28 with merge commits. Retarget each dependent PR to `main` after integrating its parent. Confirm the exact head, mergeability, unchanged effective paths and the expected parent tree before merging. Confirm the resulting `main` tree matches the merged head after each merge. Keep all source branches and avoid history rewrites.

## Outcome

| PR | Merge commit on `main` |
| --- | --- |
| #21 | `6784179feb926f94c07ffe5d71533dfefb81a86d` |
| #23 | `fb6cf919d1a72b88913e4c9ae012b464cf20d786` |
| #24 | `c2c174043411f451acfaec00957668fc1aa3c8a5` |
| #25 | `593990b1c26fe1bcfa6d7643ae157d940cf27d64` |
| #26 | `ba0e48c29d8a503c69d2220b0853f2f8b045cbd4` |
| #27 | `02845de5619f1cd49ed3330fccb9150dd3c55de7` |
| #28 | `8b9afc46bb7bb2467ed7da8f4d5e465016bf0f4b` |

GitHub merged all seven PRs in order without conflicts or branch deletion. Each merge tree matched its original head and had the previous `main` and original PR head as parents. Local `main` was fast-forwarded to the final merge. The new conformance-core branch starts at the consolidated `main`.
