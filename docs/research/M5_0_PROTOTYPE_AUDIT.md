# M5.0 — Adversarial Audit of the M4 Exploratory Microstructure Prototype

- **Subject:** `experiments/m5_microstructure/prototype_microstructure_checker.py` (M4 commit `4602cb2`, preserved **unmodified** as historical evidence)
- **Reproduction:** `uv run --locked python -m experiments.m5_microstructure.m50_prototype_audit --output <dir>/m50_prototype_audit.json`
- **Evidence:** `D:\Projetos\_artifacts\rift-bench\m5\m50-audit\m50_prototype_audit.json` (+ `manifest.json`)
- **Outcome:** **19 / 19 hand-derived counterexamples confirmed.** The M4 prototype's reported `12/12` result only showed that it agreed with the cases it was written alongside. It is **not** a qualified verifier and is withdrawn as evidence for any M5 claim.

## 1. Acceptance criteria (defined before running the audit)

A weakness is **confirmed** when, for a hand-derived trace, the prototype's verdict differs from the verdict the stated evidence model can defend. A `FAIL` raised for the wrong reason counts as confirmed (misattribution). Verdict vocabulary: `PASS`, `FAIL`, `INCONCLUSIVE` (evidence missing or unqualified), `INCOMPARABLE` (semantics outside the declared contract, or malformed input).

## 2. Findings register

| ID | Severity | Counterexample | Prototype | Defensible | Consequence |
| :--- | :---: | :--- | :---: | :---: | :--- |
| W01 | Critical | Quote event at exchange time 100, delivered locally at 150, referenced by a decision at 125 | `FAIL` (INV-MKT-05 clock regression) | `FAIL` (information availability) | Misattributed: right verdict only because records happened to be out of local order |
| W01b | Critical | Same dependency, records in local-time order | `PASS` | `FAIL` | **False PASS**. Comparing exchange event time with decision time does not show the message had arrived. |
| W02 | High | Decision references a quote timestamp absent from the trace | `PASS` | `INCONCLUSIVE` | False PASS. Quote identities were collected (`quote_events_seen`) but never used. |
| W03 | High | Fill declares `match_quote_event_ns` after its own `exec_ns` | `PASS` | `FAIL` | False PASS. The documented match-quote condition was **never implemented**. |
| W04 | High | Empty record list | `PASS` | `INCONCLUSIVE` | Unqualified PASS: absence of evidence treated as conformance |
| W05 | High | Unrecognized record kind | `PASS` | `INCONCLUSIVE` | Unqualified PASS: unknown evidence silently ignored |
| W06 | Medium | Float timestamp `1599.9` | `FAIL` (after `int()` truncation) | `INCOMPARABLE` | Silent coercion changes ordering semantics |
| W07 | Medium | Boolean timestamp `True` | `PASS` | `INCOMPARABLE` | Silent coercion (`True -> 1`) |
| W08 | High | Negative fill quantity | `PASS` | `INCOMPARABLE` | Silent coercion; also *increases* tracked displayed depth |
| W09 | Critical | Immutable historical replay, two simulated taker fills of 6 against a displayed ask of 10 | `FAIL` (INV-MKT-03) | `INCONCLUSIVE` | **False FAIL**: assumes simulated orders consume shared historical liquidity |
| W10 | High | Crossed book in an auction state | `FAIL` | `INCOMPARABLE` | False FAIL: continuous-market ordering applied universally |
| W11 | Medium | Locked book in a consolidated multi-venue feed | `FAIL` | `INCOMPARABLE` | False FAIL |
| W12 | High | `LIMIT` order with no limit price | `PASS` | `INCOMPARABLE` | Unqualified PASS: check skipped silently |
| W13 | High | Duplicate order ID (second submit overwrites the first) | `PASS` | `FAIL` | False PASS |
| W14 | Medium | `STOP_LIMIT` order type | `PASS` | `INCOMPARABLE` | Unqualified PASS: unsupported semantics |
| W15 | High | Cumulative overfill (2 + 2 on qty 2) | `PASS` | `FAIL` | False PASS |
| W16 | High | Fill missing `exec_ns` | `PASS` | `INCONCLUSIVE` | Unqualified PASS: `exec_ns := obs_ns` fabricates an exchange clock |
| W17 | High | Latency check across undeclared clock domains (10 µs offset) | `PASS` | `INCONCLUSIVE` | Unqualified PASS: local and exchange clocks mixed |
| W18 | Medium | Order with zero quantity | `PASS` | `INCOMPARABLE` | Silent acceptance |

Summary by consequence: **5 false PASS, 6 unqualified PASS, 3 false FAIL, 4 silent coercions, 1 misattribution.**

## 3. Scientific consequences

1. **Event time is not information availability (W01, W01b, W02).** A trace verifier can only show a look-ahead violation when the evidence links a decision to a specific message *and* records that message's local receipt time in the same clock domain as the decision. The prototype had neither.
2. **Unchecked conditions contributed to PASS (W04, W05, W12, W14, W16, W17).** Its verdict lattice had no coverage accounting, so a vacuous trace and a fully checked trace could not be told apart.
3. **Replay vs interactive liquidity (W09).** HftBacktest and NautilusTrader replay historical depth. Unless the evidence declares a shared, consumable liquidity state (for example an interactive simulated exchange that publishes its post-trade book), displayed-depth conservation cannot be asserted against simulated fills.
4. **Venue semantics are conditional (W10, W11).** Crossed or locked books are invalid only under a declared single-venue continuous-trading state with a coherent snapshot.
5. **Input semantics (W06–W08, W18).** Exact decimal or rational strings and strict integer timestamps must be enforced. `bool`, `float` and non-positive quantities must be rejected as `INCOMPARABLE`, never coerced.

## 4. Remediation decision

The M4 prototype stays frozen as a historical artifact. M5 builds a **new** evidence model (`MicroTrace v1-experimental`, M5.2) with:

- explicit clock domains;
- message-level identity and provenance links;
- per-invariant applicability and coverage accounting;
- a verdict lattice in which every unchecked or unsupported condition yields `INCONCLUSIVE` or `INCOMPARABLE`.

Each of W01–W18 becomes a mandatory regression case for the new verifier (`tests/unit/test_microtrace.py`).
