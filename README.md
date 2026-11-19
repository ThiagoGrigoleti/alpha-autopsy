# RIFT-Bench

RIFT-Bench independently verifies financial accounting and order-lifecycle invariants in quantitative trading simulators. It reconciles ordered execution evidence with native checkpoints and reports when evidence is incomplete or uses unsupported semantics.

## Verify a capture

The first alpha candidate is built and tested locally. See the [installation guide](docs/INSTALL.md) for a clean wheel install and the [quickstart](examples/README.md) for an original synthetic control and an intermediate cash mismatch.

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.11.28 or newer. The project defaults to Python 3.12 and supports Python 3.13.

```sh
uv sync --locked
uv run --locked rift verify --trace experiments/ce03/evidence/backtrader.json --output ce03-report
```

The command prints a report and, with `--output`, creates a new directory with JSON, text, and a SHA-256 manifest. Use `--scenario NAME` to select one captured scenario. Exit codes are `0` for PASS, `1` for FAIL, and `2` for INCONCLUSIVE, INCOMPARABLE, or a command error. With several scenarios, the exit code prioritizes FAIL, then INCONCLUSIVE, then INCOMPARABLE. The JSON preserves every individual verdict.

```python
from pathlib import Path

from rift.conformance import verify_capture

data = Path("experiments/ce03/evidence/backtrader.json").read_bytes()
report = verify_capture(data, scenario="round_trip")
assert report["status"] == "PASS"
```

The verifier runs offline without simulation packages or databases. The [capture contract](docs/architecture/CAPTURE_V1.md) defines the accounting and evidence requirements. The [engine matrix](docs/architecture/ENGINE_COMPATIBILITY.md) lists supported HftBacktest, NautilusTrader and Backtrader fixtures and known capture gaps.

## Develop and validate

Run the [local checks](docs/ops/CI_DIAGNOSIS.md#local-verification-while-hosted-ci-is-blocked) and record their results in the PR. See [Contributing](CONTRIBUTING.md), the [changelog](CHANGELOG.md), the [release checklist](docs/ops/RELEASE_CHECKLIST.md), and the [project state](docs/PROJECT_STATE.md). The experiments and their original artifacts live under `experiments/`.
