# ADR 0005 — Adversarial Conformance, Minimization, Adapter Isolation, and Campaign Architecture

**Status:** Accepted (M3 research program on `feat/RIFT-M3-adversarial-conformance`).

## Context

Following PR #29 (conformance core), PR #30 (M1 alpha readiness), PR #31 (Differential v1), and PR #32 (M2-02 controlled Backtrader vs NautilusTrader experiment), RIFT-Bench required systematic adversarial validation across five dimensions without compromising its dependency-free offline core wheel:

1. Independent scrutiny of the `linear_average_cost` oracle and order-lifecycle FSM.
2. Large-scale stateful scenario generation, trace fault injection, and verifier implementation mutation testing.
3. Dependency-aware counterexample minimization distinguishing observation-faithful trace reduction from executable native-scenario reduction.
4. Versioned engine capability manifests, isolated subprocess execution, and provenance-coherence hardening in `rift compare`.
5. Declarative, resumable, content-addressed local campaign execution for pre-registered frozen scientific evaluations.

## Decision

1. **Preserve the zero-dependency core wheel (`dependencies = []`):**
   - Implement deterministic scenario generation (`rift.scenarios`), the 35-operator trace mutation framework (`rift.mutations`), dependency-aware counterexample minimization (`rift.minimizer`), versioned engine capability manifests and subprocess runner (`rift.adapters`), and the local campaign runner (`rift.campaign`) using Python standard library modules only.
   - Expose `rift minimize`, `rift campaign`, and `rift report` alongside `rift verify` and `rift compare`.
2. **Isolate the independent reference oracle in `tests/reference/`:**
   - Implement a structurally distinct functional pro-rata lot-pool reference oracle and declarative FSM transition table in `tests/reference/reference_oracle.py`, enforced via static AST tests to have zero imports from `rift` or `experiments`.
   - Keep `experiments/ce02/oracle.py` byte-identical to preserve CE-02/CE-03 evidence hashes.
3. **Keep simulator packages strictly isolated in external pinned environments:**
   - Never add `hftbacktest`, `nautilus-trader`, or `backtrader` to `pyproject.toml` runtime or optional extras.
   - Execute collectors exclusively via subprocess handoff of UTF-8 Capture v1 JSON bytes with `PYTHONHASHSEED=0` and two-process repeatability checks.
4. **Harden differential provenance coherence (`INV-DIFF-06`):**
   - Reject internal contradictions between `provenance.comparison[scenario].instrument` and `run.instrument`, or between `input_sha256` and `settings.dataset_sha256`.
   - Support optional `expected_input_sha256` binding to an independently computed input manifest, report both sides when both fail independently, and explicitly state that unverified caller-supplied metadata does not prove matching execution semantics.
5. **Separate development seeds from frozen confirmatory evaluation seeds:**
   - Reserve `DEV_SEED_START = 10_000` for exploratory testing and `FROZEN_EVAL_SEED_START = 900_000` for pre-registered frozen confirmatory evaluations (`docs/research/EVALUATION_PROTOCOL.md`).

## Consequences

- The built wheel (`rift-bench`) retains zero third-party runtime dependencies and passes clean offline installation checks on Python 3.12 and 3.13.
- Trace-only minimization never alters numeric native checkpoint values; executable native scenario minimization explicitly re-executes the real simulator subprocess to preserve scientific validity.
- Historical CE-01, CE-02, CE-03, M1, and M2-02 artifacts and verdicts remain preserved and reproducible.
- Public release remains blocked on unresolved licensing (`#4`) and hosted CI billing (`#22`).
