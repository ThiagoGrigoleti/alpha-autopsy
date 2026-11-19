# GitHub Actions Diagnosis

## Observed failure

GitHub rejects scheduling before it creates any jobs. The authenticated [manual run on main](https://github.com/ThiagoGrigoleti/alpha-autopsy/actions/runs/44584347947) displayed this annotation:

> The job was not started because recent account payments have failed or your spending limit needs to be increased.

The account banner explicitly reported a billing problem. The run API returned `completed/startup_failure`, zero jobs, zero check runs and no billable job timing. `gh run view 44584347947 --log` returned `failed to get run log: log not found`. The [automatic main push](https://github.com/ThiagoGrigoleti/alpha-autopsy/actions/runs/44584239884) and [PR #28 run](https://github.com/ThiagoGrigoleti/alpha-autopsy/actions/runs/44612339669) also returned startup failures with zero jobs under the synthetic `BuildFailed` workflow path.

The repository allows Actions and the actual `CI` workflow is active. It exists on `main` and handles pushes to `main`, pull requests, and manual dispatch. There are no path filters. The action pins resolve to the stated release tags. The workflow has read-only repository contents access. There were no pending deployment approvals or configured self-hosted runners. The evidence places this failure before runner assignment or execution.

After PR recovery, `gh workflow run CI --ref main` dispatched [run 44614573098](https://github.com/ThiagoGrigoleti/alpha-autopsy/actions/runs/44614573098) for `8b9afc46bb7bb2467ed7da8f4d5e465016bf0f4b`. It ended in `startup_failure` with zero jobs and the same missing-log response. The core adds a lightweight contract smoke test to the existing matrix. This change expands validation once jobs are allowed to start.

After the M1 review integrated PR #29, [run 44619882297](https://github.com/ThiagoGrigoleti/alpha-autopsy/actions/runs/44619882297) on `514e596` again ended in `startup_failure` with zero jobs. M1 used the unchanged workflow and recorded the [local validation](M1_VALIDATION.md).

The account owner must resolve the billing lock in GitHub Billing & Licensing. If the settings show no actionable payment issue, GitHub documents requesting support to review the lock. After the lock is cleared, dispatch the existing workflow on `main` and verify all matrix jobs complete. A workflow rewrite or a smaller job cannot establish remote success before the scheduling gate permits jobs. [Issue #22](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/22) · [Official billing recovery](https://docs.github.com/en/billing/how-tos/troubleshooting/locked-account)

## Local verification while hosted CI is blocked

From the repository root, run the production checks on Python 3.12:

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m pytest -q
uv run --locked rift --version
uv run --locked rift verify --trace experiments/ce03/evidence/backtrader.json --scenario round_trip
uv build
```

The fast tests replay committed artifacts without importing simulation packages. For live checks on Windows, set `RIFT_CE03_BACKEND_PYTHON` to the isolated Backtrader interpreter and run:

```powershell
$testDir = Join-Path $env:TEMP ('rift-test-' + [guid]::NewGuid().ToString('N'))
uv run --locked python -m pytest -q tests experiments/ce01 experiments/ce03 --basetemp $testDir
& $ce02TestPython -m pytest -q experiments/ce02
```

Use the test interpreter from [CE-02](../../experiments/ce02/README.md#reproduce) for `$ce02TestPython`. Follow the [CE-01](../../experiments/ce01/README.md#reproduce), [CE-02](../../experiments/ce02/README.md#reproduce), and [CE-03](../../experiments/ce03/README.md#reproduce) instructions to regenerate engine captures. These fixtures run offline without a database. Keep #22 open until a hosted run completes.
