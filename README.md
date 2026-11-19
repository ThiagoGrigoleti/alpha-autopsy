# RIFT-Bench

RIFT-Bench independently verifies financial accounting and order-lifecycle invariants in quantitative trading simulators. It reconciles ordered execution evidence with native checkpoints and reports when evidence is incomplete or uses unsupported semantics.

## Verify a capture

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

The verifier runs offline without simulation packages or databases. The [capture contract](docs/architecture/CAPTURE_V1.md) describes supported assumptions, the engine-specific collection commands, and limits of the verdicts. HftBacktest, NautilusTrader and Backtrader each have supported captured fixtures. The [project state](docs/PROJECT_STATE.md) and [roadmap](docs/ROADMAP.md) track release readiness.

## Develop and validate

Run the [local checks](docs/ops/CI_DIAGNOSIS.md#local-verification-while-hosted-ci-is-blocked) and record their results in the PR. See [Contributing](CONTRIBUTING.md), the [research log](docs/RESEARCH_LOG.md), and the [data policy](docs/research/DATA_LICENSES.md). The experiments and their original artifacts live under `experiments/`.
