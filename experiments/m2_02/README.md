# m2_02 — Backtrader vs Nautilus round-trip conformance (RIFT, offline)

Synthetic-only differential comparison of two execution engines on one shared
round-trip scenario. **No database, no live orders, no network.**

## Baseline (honest record)
- main `514e596`, M1 `9d58594`, base draft #31 `629693b`
- 106 existing tests passed at the stacked base on Python 3.12. GitHub reported no checks on the base draft.
- Windows 3.12 pins: `experiments/ce03/requirements.txt` (hash-checked),
  `docs/competitive/nautilustrader/requirements.txt` (pinned)

## Scenarios
- **S1 baseline**: both upstream verifiers PASS; capture comparison is
  **INCONCLUSIVE** because the execution models are intentionally distinct.
- **S2 fee divergence**: Backtrader fee scale 2 vs unchanged NautilusTrader, both verifiers PASS,
  comparison must report the divergence (never silent PASS).
- **S3 missing policy**: derived right trace lacks the shared policy ->
  INCONCLUSIVE from the comparator qualification gate.
- **S4 repeatability**: repeat both engines and require identical trace bytes and equal cross-engine findings.

## Scientific limits (stated explicitly)
- **Timing contrast is by design**: Backtrader fills at the *next daily open*
  from `experiments/ce03/bars.csv`; Nautilus uses millisecond-offset quotes
  (11/15/31/35 ms) on projected intrabar prices. Absolute fills therefore may
  differ; the comparison judges round-trip *structure* and fees, not tick
  identity.
- **Fee treatment**: both engines may share a percent-rate treatment when
  documented in `settings`; sources are engine defaults, not vendor data.
- **Latency is zero-configured** in this stage; no slippage model is claimed.
- **Derived fixtures (S3)** are synthetic manipulations, not engine outputs.
- No hardcoded traces: every capture comes from a real engine run in the
  runner subprocesses.
- The unit tests cover offline plumbing. The runner separately starts each engine in its pinned interpreter.
## Observed Windows 3.12 run

Each engine independently passed Capture v1 verification. Both filled two units at 100 USDT and sold two at 110 USDT on the five-row CE03 dataset. Backtrader consumes daily bars and fills at the next open. NautilusTrader consumes a projected quote sequence and executes marketable limits using its event clock. S1 had zero observed differences and returned INCONCLUSIVE under these declared execution models.

In S2, the Backtrader fee rate changed from 0.001 to 0.002. The unchanged NautilusTrader and baseline Backtrader both charged 0.42 USDT. The perturbed Backtrader charged 0.84 USDT. The comparator reported the 0.42 USDT difference and the corresponding change in realized net PnL. S3 withheld the right-side policy declaration and returned INCONCLUSIVE. S4 repeated both captures byte for byte and reproduced S1. These observations apply to the declared single-instrument round trip.

Install the pinned runtimes in separate environments before running from the checkout root.

```powershell
uv venv --python 3.12 .venv-backtrader
uv venv --python 3.12 .venv-nautilus
uv pip install --python .venv-backtrader/Scripts/python.exe --only-binary :all: --require-hashes -r experiments/ce03/requirements.txt
uv pip install --python .venv-nautilus/Scripts/python.exe --only-binary :all: -r docs/competitive/nautilustrader/requirements.txt
New-Item -ItemType Directory -Force artifacts | Out-Null
uv run --locked --python 3.12 python -m experiments.m2_02.run --backtrader-python .venv-backtrader/Scripts/python.exe --nautilus-python .venv-nautilus/Scripts/python.exe --output artifacts/m2-02
```

Use a fresh output directory. The runner writes raw captures, a directory for each comparison and a manifest with SHA-256 hashes.
