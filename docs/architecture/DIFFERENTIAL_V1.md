# Differential Capture Comparison (Differential v1)

`rift compare` compares two normalized Capture v1 traces for one named scenario.

## Exit codes

- `0` — PASS: both traces reconcile independently and the aligned fields agree within the stated tolerance.
- `1` — FAIL: at least one qualified difference.
- `2` — INCONCLUSIVE: missing or mismatched controls, submit intents, changed model IDs, or input errors.

## Outputs

Writes to the output directory:

- `report.json` — machine-readable result, capture SHA-256 hashes, analysis schema version and package version.
- `report.txt` — human-readable diff summary.
- `manifest.json` — input/output SHA-256, analysis and package versions.

## Capture v1 provenance: `provenance.comparison[scenario]`

Scenario-specific fields:

- `policy` — policy identifier string.
- `input_sha256` — 64 lowercase hex characters.
- `period` — evaluation period.
- `price_unit`, `quantity_unit` — unit labels.
- `fee_model`, `execution_model` — model identifiers.

Shared scenario controls (must match on both sides):

- `instrument`, `currency`, `basis` — exact string match.
- Multiplier — exact match.
- Checkpoint IDs — exact match, in order.

## Comparison rules

1. Reuse M1 verify independently per side. Any verified FAIL from M1 wins over other results.
2. Missing or mismatched controls, or mismatched submit intents, → INCONCLUSIVE.
3. Align engine-local order IDs by submit ordinal after matching all ordered submit sides and quantities. Fill IDs are local to each capture.
4. Stop at the first structural difference.
5. Apply an inclusive absolute tolerance of `1e-8` to aligned fill quantity, price and fee and to native position, gross flow, fees, realized gross PnL and realized net PnL. Observed order states and cumulative executed quantities must match exactly. Reports encode exact numbers as rational strings such as `1/100000000`.
6. No timing claims are made.
7. Changed model IDs → diffs are retained but result is INCONCLUSIVE (cause unknown).
8. A scenario-only PASS is valid: passing one scenario does not imply others.
9. The declared input SHA-256 must agree between captures. It identifies the shared scenario input supplied by the caller. The report separately computes SHA-256 over the exact bytes of each capture.
10. No causal claims are made — the report states *what* differs, not *why*.

## Quickstart (PowerShell, from repository root)

```powershell
$ErrorActionPreference = 'Stop'
$tmp = Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName())
New-Item -ItemType Directory $tmp | Out-Null

$left = Join-Path $tmp 'left.json'
$right = Join-Path $tmp 'right.json'
uv run --locked python -c "import runpy, sys; from pathlib import Path; make = runpy.run_path('tests/unit/test_differential.py')['make_capture']; Path(sys.argv[1]).write_bytes(make('left')); Path(sys.argv[2]).write_bytes(make('right'))" $left $right

$dir = Join-Path $tmp 'report-out'
uv run --locked rift compare --left $left --right $right --scenario control --output $dir
Get-Content (Join-Path $dir 'report.txt')
```

The synthetic control should exit 0 and write `report.json`, `report.txt`, and `manifest.json` under the new directory.
