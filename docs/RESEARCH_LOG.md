# Research Log

## 2026-11-19 — HftBacktest audit

RIFT-002 reviewed `py-v2.4.4` / `rust-v0.9.4` at `a244a14250b42d97fc305569c93c4117cd5e1dff` and used synthetic events to exercise observation and fill behavior. The engine accepted native feed delay and local-only dropped, reordered, and altered updates on fixed exchange inputs. The audit wrapper measured divergence on matched decision timestamps. The issue #316 probe confirmed missing local partial accounting on `2.3.0` and `2.4.4`. Full-fill controls passed, including their maker fees. The result applies to the tested L2 configuration and fixtures. [Audit and reproduction](competitive/hftbacktest-audit.md)

Keep HftBacktest as an execution adapter candidate. Evaluate the integrated experiment, control, and evidence workflow across additional competitors before making a gap claim. The hosted CI startup failure is tracked independently. [Infrastructure issue](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/22)

## 2026-11-19 — RIFT-Bench scope

The project pivot established a focus on how quantitative conclusions change under controlled observation, execution, and regime interventions. The first research gate calls for a verified competitor comparison and falsifiable hypotheses.

For each study, record the question, target metric, hypothesis status, code and data identifiers, protocol, run references, evidence, limitations, and resulting decision. Retain unsuccessful runs and negative results.
