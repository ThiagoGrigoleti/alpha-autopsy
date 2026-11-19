# M1 Validation Record

Windows validation of code commit `6563b5c43bc538fea90ab2a63d21c7353e659b95` used CPython 3.12.13 and 3.13.5. The standalone example and pinned engine probes use synthetic data and no database or live order connection.

| Check | Observed result |
| --- | --- |
| Python 3.12 core, CE-01 and live CE-03 pytest | 74 passed, zero failures or skips |
| Python 3.12 isolated CE-02 pytest | 17 passed, zero failures or skips |
| Python 3.13 core pytest | 59 passed, zero failures or skips |
| Accounting property | Deterministic Hypothesis 6.170.16, 96 generated input sets per run, with long and short partial closes, reversals, closure, signed fees, and equivalent split opening fills. The example database is disabled. |
| CE-01 HftBacktest and NautilusTrader | HftBacktest full-fill controls passed and known split-fill case failed. Both NautilusTrader controls passed. |
| CE-02 HftBacktest and NautilusTrader | Each capture matched its own second fresh-process output. HftBacktest partial-cancel reproduced the known failure. Co-timed, round-trip and reversal cases were INCONCLUSIVE. All three NautilusTrader cases passed. |
| CE-03 Backtrader | Both controls passed, including partial cancellation. Two fresh processes produced identical captured output. |
| Packaged verifier vs fresh captures | All nine CE-02/03 scenario verdicts, findings and computed snapshots matched their fresh experiment reference results. |
| Clean installation | Wheel installed outside the checkout with no engine or runtime dependencies on both Python versions. The synthetic control exited 0. The artificial intermediate cash mismatch exited 1 and named `opened`. Two fresh invocations per scenario and Python version produced byte-identical reports. Input and output hashes matched. |
| Independent first-use review | A separate reviewer installed the same wheel offline and reproduced both verdicts on 3.12. The initial guide reused the quickstart output directory and assumed shell activation. After correcting both, the documented setup and quickstart ran consecutively in a fresh offline environment. |
| Distribution contents | Wheel contained 13 entries with six modules byte-identical to the candidate source. Sdist contained nine files. No license metadata, engine modules, datasets, examples or runtime requirements were included. |

## Commands

From the checkout, set `$hp`, `$np`, `$bp` and `$tp` to the pinned HftBacktest, NautilusTrader, Backtrader and CE-02 test interpreters from the experiment READMEs. Choose fresh paths for `$testDir`, `$testDir313`, `$dist` and `$ce01Out` through `$ce03Out`.

```powershell
uv lock --check
uv run --locked ruff check .
uv run --locked ruff format --check .
actionlint .github/workflows/ci.yml
$env:RIFT_CE03_BACKEND_PYTHON = $bp
uv run --locked python -m pytest -q tests experiments/ce01 experiments/ce03 --basetemp $testDir
& $tp -m pytest -q experiments/ce02
uv run --isolated --locked --python 3.13 python -m pytest -q --basetemp $testDir313
uv run --locked python experiments/ce01/run.py --hft-python $hp --nt-python $np --out $ce01Out
uv run --locked python experiments/ce02/run.py --hft-python $hp --nt-python $np --out $ce02Out
uv run --locked python -m experiments.ce03.run --backend-python $bp --out $ce03Out
uv build --out-dir $dist
```

Repeat the [installed-wheel quickstart](../INSTALL.md) outside the checkout on both Python versions. Use `Get-FileHash` on the copied capture and each exported report, and compare with its manifest. These hashes identify the locally tested byte sequences:

| Artifact | SHA-256 |
| --- | --- |
| `rift_bench-0.1.0a1-py3-none-any.whl` | `ed04558cdea2a992758097f74d5d845213c7fb6f12cb417675df83daa6d203c0` |
| `rift_bench-0.1.0a1.tar.gz` | `fc8c7321b17e4ea0f0a121841d8d69b7d89fd6722d807642f729c2a6c9550a10` |
| `round_trip.json` | `683c0fa9d42c45c17f4d4efacd35a0214a108ec85f5eeb58cb63511be3f8f3a5` |

The final local suite had no failed or skipped tests. Hosted CI is still pending because Actions is blocked before jobs start. [CI diagnosis](CI_DIAGNOSIS.md)
