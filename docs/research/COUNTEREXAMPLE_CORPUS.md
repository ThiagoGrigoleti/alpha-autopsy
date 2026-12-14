# RIFT-Bench Counterexample Corpus (M3.3)

This corpus records dependency-aware reductions produced by `rift minimize` (`src/rift/minimizer.py`) and reproduced via `benchmark/build_counterexample_corpus.py`. Every entry preserves Capture v1 qualification, referential integrity, lifecycle dependencies, checkpoint horizon validity, and the exact targeted `FAIL` signature.

## Trace-Only Reduction Results

Generated on CPython 3.12.13 with `rift-bench 0.1.0a1`. Full minimized traces and SHA-256 manifests are stored in `D:\Projetos\_artifacts\rift-bench\counterexamples\m33-corpus\`.

| Corpus ID | Source Engine | Original Records | Reduced Records | Reduction Ratio | Verifier Evals | Preserved Signature | Original SHA-256 (prefix) | Reduced SHA-256 (prefix) |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| `CX-01-noisy-dup-fill` | `synthetic-generator 1.0` | 110 | 5 | 95.45% | 13 | `FAIL / lifecycle / Duplicate fill ID` | `d16f5dbdfc76` | `898d9ea61814` |
| `CX-02-noisy-overfill` | `synthetic-generator 1.0` | 107 | 3 | 97.20% | 4 | `FAIL / lifecycle / Order overfilled` | `41249b60d226` | `00694e5f516d` |
| `CX-03-noisy-fill-after-cancel` | `synthetic-generator 1.0` | 97 | 6 | 93.81% | 10 | `FAIL / lifecycle / Invalid fill from CANCELED` | `346f530942d7` | `14f893ac044e` |
| `CX-04-noisy-checkpoint-cash` | `synthetic-generator 1.0` | 86 | 3 | 96.51% | 7 | `FAIL / checkpoint / fault_point.gross_flow` | `a6441fdd3b6f` | `bca8ef17d4c2` |
| `CX-05-hftbacktest-ce02-partial-cancel` | `hftbacktest 2.4.4` | 6 | 5 | 16.67% | 4 | `FAIL / checkpoint / final.position` | `2b31d8475c1d` | `eb7862856fd1` |
| `CX-06-quickstart-cash-mismatch` | `synthetic-demo 1` | 6 | 3 | 50.00% | 4 | `FAIL / checkpoint / opened.gross_flow` | `683c0fa9d42c` | `f5235d9b9592` |

## Scientific Distinction: Trace-Only vs Native Executable Minimization

1. **Trace-only reduction (`minimize_capture` / `rift minimize`)** projects captured Capture v1 records without modifying any numeric checkpoint observation (`position`, `gross_flow`, `fees`, `realized_gross`, `realized_net`). It applies five dependency-preserving passes: post-failure horizon truncation, DDmin intermediate checkpoint pruning, DDmin unfilled-order pruning, DDmin irrelevant-order pruning (strictly for pure lifecycle failures where replay halts before checkpoints), and redundant non-economic lifecycle pruning (such as `accept` prior to an implicitly accepted first `fill`).
2. **Native executable scenario minimization (`minimize_native_commands`)** runs dependency-aware DDmin directly on the simulator's input command list, grouping commands by order alias and re-executing the real simulator subprocess to verify that the native output reproduces the exact `FAIL` signature. Live HftBacktest 2.4.4 native command minimization is executed in M3.4 (`docs/research/PRIVATE_DISCREPANCY_DOSSIER.md`).
3. **Irreducible failures and non-FAIL traces:** When no observation-faithful pass decreases record count, or when the trace is `PASS`, `INCONCLUSIVE`, or `INCOMPARABLE`, the minimizer explicitly reports `minimized: false` with a `not_reducible_reason` rather than degenerating a trace into a malformed-input failure.

## Reproduction

```powershell
uv run --locked python benchmark/build_counterexample_corpus.py --output D:\Projetos\_artifacts\rift-bench\counterexamples\m33-corpus
uv run --locked rift minimize --trace examples/round_trip.json --scenario cash_mismatch --output D:\Projetos\_artifacts\rift-bench\counterexamples\cli-demo
uv run --locked rift verify --trace D:\Projetos\_artifacts\rift-bench\counterexamples\cli-demo\reduced_trace.json --scenario cash_mismatch
```
