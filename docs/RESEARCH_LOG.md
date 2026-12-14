# Research Log

## 2026-12-14 — M3 Adversarial Conformance Research Program (M3.0–M3.6)

Executed the full M3 adversarial conformance research program on `feat/RIFT-M3-adversarial-conformance` stacked on PR #32 (`6e7d917`). Built a formal invariant catalog and structurally isolated functional lot-pool reference oracle (`M3.1`), executed a 10,000-scenario stateful/metamorphic/35-operator mutation campaign and 22-mutant verifier software mutation suite (20/22 initial -> 22/22 after closing overfill and contract-clock gaps, `M3.2`), implemented dependency-aware trace and native DDmin minimization (`M3.3`), hardened differential provenance coherence (`INV-DIFF-06`) and executed live isolated experiments across Backtrader `1.9.78.123`, NautilusTrader `1.231.0`, and HftBacktest `2.4.4` (`M3.4`), and ran a pre-registered frozen confirmatory evaluation over held-out seeds `900_000..904_999` (`M3.5`: `3211/3211` tasks matched, `0` incorrect conclusive verdicts, `3200/3200` dual-oracle agreement, 89.25% mean minimization across 105 noisy traces, 16.6k–19.0k rec/s linear throughput). Live native findings extended HftBacktest `2.4.4` partial-fill local accounting loss to short-side partial cancels and non-coalesced multi-partial completions (with live native DDmin reducing 8 commands to 3), isolated a NautilusTrader `NETTING` `cache.positions()` vs `position_snapshots()` adapter pitfall and `PositionSnapshot.id` UUID4 non-determinism boundary, and confirmed 5/5 clean Backtrader controls. [Technical Report](research/TECHNICAL_REPORT_M3.md) · [Frozen Results](research/FROZEN_EVALUATION_RESULTS.md) · [Discrepancy Dossier](research/PRIVATE_DISCREPANCY_DOSSIER.md)

## 2026-11-20 — RIFT-M2-01 differential validation

Synthetic controls exercise equivalent traces, qualified economic and accounting divergences, and uncertainty when comparison declarations are missing or execution assumptions differ. The comparison retains each independent verifier verdict and stops at the first structural mismatch. A matching scenario supports a conclusion about the aligned observations. [Contract and reproduction](architecture/DIFFERENTIAL_V1.md)

## 2026-11-19 — M1 core hardening

Independent review reproduced temporal qualification and report boundary defects in PR #29. The packaged verifier now rejects fill times that precede submission or move backwards, and retains the earliest failing checkpoint when a later lifecycle violation ends replay. Accounting formulas and experiment sources remain intact. The synthetic quickstart uses a terminally reconciled control and a mutated earlier cash checkpoint to isolate the benefit of checking the complete captured trace. [Validation](ops/M1_VALIDATION.md) · [Evaluation brief](research/M1_EVALUATION.md)

## 2026-11-19 — Conformance foundation

The approved CE-03 pivot focuses the product on simulator accounting and order lifecycles. The reusable verifier reproduced the nine archived CE-02/03 engine verdicts and retained the known native discrepancy, qualified controls, synthetic mutations and capture gaps as distinct evidence. The capture boundary adds structural validation before the byte-identical CE-02 oracle. [Architecture and falsifiers](architecture/OVERVIEW.md) · [Contract](architecture/CAPTURE_V1.md)

## 2026-11-19 — CE-03 Independent Backend Challenge

Backtrader reconciled a full round trip and two partial fills followed by cancellation using the unchanged CE-02 oracle. Two isolated processes emitted identical traces. Quantity, price, commission, and a repeated fill ID triggered accounting or lifecycle failures. Missing fill coverage and a missing checkpoint were inconclusive. Compared with the native closed-trade summary, the common evaluator adds open-trade checkpoints and verdicts for inconsistent or insufficient evidence. The seven pinned RIFT-002 source triages sharpen the distinction between native verification, engine-independent statistical auditing, and portable event accounting. Recommend **PIVOT DE ESCOPO** to simulator accounting and lifecycle conformance. [Experiment and evidence](../experiments/ce03/README.md) · [Competitive matrix](research/COMPETITOR_MATRIX.md)

## 2026-11-19 — CE-01 Accounting Conservation

One independent evaluator reconciled fills, cash and fees in HftBacktest and NautilusTrader. HftBacktest's known split-fill case failed at both checkpoints. Four controls passed. A NautilusTrader balance mutation was detected using only that engine's trace. Matching equivalence was classified INCOMPARABLE because the triggers and model settings differ. The result supports refining the hypothesis around portable accounting checks before building a broader benchmark. [CE-01 specification, evidence and decision](../experiments/ce01/README.md)

## 2026-11-19 — NautilusTrader audit

Four local probes passed against `1.231.0` (`27a8e54`) in an isolated Python 3.12.13 environment. The native node ran two configs. Stable arrival-order ties, a custom observation delay, 5+15 fills with reconciled commissions and cash, and explicit `HALTED` risk denial all reproduced. The fill model also changed shared Python RNG state and custom strategy state survived engine reset. Two fresh processes produced identical captured traces. [Audit and evidence](competitive/nautilustrader-audit.md)

Native batch runs, intervention hooks, reporting, and risk enforcement substantially overlap with a generic benchmark. A common cross-engine protocol remains conditional on demonstrating additional, reproducible evidence over a thin NautilusTrader wrapper. The executed partial-fill fixtures compare the accounting invariant under matched fills, with distinct matching triggers. [Cross-engine comparison](competitive/nautilustrader-audit.md#cross-engine-comparison)

## 2026-11-19 — TickChaos audit

RIFT-002 examined TickChaos at `6288bbb391430c2886672709adc4b0bf96ad8524` (Cargo `0.1.0`). Rust `1.96.0` on WSL passed 119 upstream tests with one performance test ignored. Three in-memory audit probes passed. A seed-only replay claim failed for the rate limiter when arrival timing changed. On a fixed four-slot synthetic trace, a missing observation caused one quote outside the declared constraint. An external freshness guard paused at that slot and preserved the nominal decisions on the no-fault control. [Audit, fixture, and evidence levels](competitive/tickchaos-audit.md)

The result supports treating TickChaos as a candidate for transport perturbations and HftBacktest as a candidate for replay and execution. The comparative claim to test is whether a common protocol can tie observation faults to aligned decisions and known controls across engines. The first source triage prioritizes NautilusTrader, followed by ABIDES and QuantReplay. Preserve the existing HftBacktest #316 reproduction as an execution-accounting conformance candidate. [Triage](competitive/tickchaos-audit.md#initial-triage-for-the-next-deep-audit)

## 2026-11-19 — HftBacktest audit

RIFT-002 reviewed `py-v2.4.4` / `rust-v0.9.4` at `a244a14250b42d97fc305569c93c4117cd5e1dff` and used synthetic events to exercise observation and fill behavior. The engine accepted native feed delay and local-only dropped, reordered, and altered updates on fixed exchange inputs. The audit wrapper measured divergence on matched decision timestamps. The issue #316 probe confirmed missing local partial accounting on `2.3.0` and `2.4.4`. Full-fill controls passed, including their maker fees. The result applies to the tested L2 configuration and fixtures. [Audit and reproduction](competitive/hftbacktest-audit.md)

Keep HftBacktest as an execution adapter candidate. Evaluate the integrated experiment, control, and evidence workflow across additional competitors before making a gap claim. The hosted CI startup failure is tracked independently. [Infrastructure issue](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/22)

## 2026-11-19 — RIFT-Bench scope

The project pivot established a focus on how quantitative conclusions change under controlled observation, execution, and regime interventions. The first research gate calls for a verified competitor comparison and falsifiable hypotheses.

For each study, record the question, target metric, hypothesis status, code and data identifiers, protocol, run references, evidence, limitations, and resulting decision. Retain unsuccessful runs and negative results.
