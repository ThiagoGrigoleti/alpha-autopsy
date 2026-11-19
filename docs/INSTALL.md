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
