# Install and verify the alpha candidate

Use CPython 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.11.28 or newer. The candidate uses the Python standard library at runtime. Engine collectors remain separate. There is no public installation artifact yet.

## Build from an authorized checkout

```sh
uv build
```

The candidate wheel is `dist/rift_bench-0.1.0a1-py3-none-any.whl`. Copy the wheel and `examples/round_trip.json` to a fresh directory **outside** the checkout. From that directory, create a clean environment and install the wheel without dependencies.

POSIX:

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --no-deps ./rift_bench-0.1.0a1-py3-none-any.whl
.venv/bin/rift --version
.venv/bin/rift verify --trace round_trip.json --scenario clean --output install-smoke
```

PowerShell:

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe --no-deps ./rift_bench-0.1.0a1-py3-none-any.whl
& ./.venv/Scripts/rift.exe --version
& ./.venv/Scripts/rift.exe verify --trace round_trip.json --scenario clean --output install-smoke
```

Use the executable in that environment to run the [full quickstart](../examples/README.md), including the deliberate failure. The wheel expects caller-supplied evidence, and the sample is a separate file. The [release checklist](ops/RELEASE_CHECKLIST.md) records the distribution gates.

## Reproducing M4 Scientific Experiments & Verifying Artifacts

Core M4 experiments (bounded model checking, v2 counterexample minimization, `AUD-02` rational fail-safe, crash-consistent campaign determinism, and offline static HTML reports) require **zero third-party runtime dependencies** and run from any local checkout using relative artifact paths:

```sh
# Fast core scientific reproduction bundle (~4s, zero external packages):
python benchmark/reproduce_m4.py --output ./m4-repro-bundle --profile core

# Independently verify SHA-256 manifest and embedded campaign checksums:
python benchmark/reproduce_m4.py --verify ./m4-repro-bundle

# Full reproduction including Gen-2 Rev 2 blind frozen evaluation (~90s):
python benchmark/reproduce_m4.py --output ./m4-repro-bundle-full --profile full

# Audit any campaign output directory via CLI:
rift verify-artifacts --dir ./m4-repro-bundle/campaign/run_w1

# Render any campaign, verification, minimizer, or native bundle JSON to offline HTML:
rift report --input ./m4-repro-bundle/campaign/run_w1/summary.json --format html --output ./report.html
```

Optional research experiments (Z3 SMT proofs, isolated native simulator reproductions) use ephemeral or separate virtual environments so the core wheel remains strictly dependency-free:

```sh
# Ephemeral Z3 unbounded single-step inductive proofs (does not modify core deps):
uv run --with z3-solver python experiments/m4_formal/smt_z3_proof.py

# Standalone zero-RIFT HftBacktest forensic reproducer (inside an isolated hftbacktest==2.4.4 venv):
python experiments/m4_hft_forensics/standalone_repro.py
```
