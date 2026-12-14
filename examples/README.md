# Verify a synthetic round trip

Use the installed wheel from the [installation guide](../docs/INSTALL.md). Copy [round_trip.json](round_trip.json) to a working directory outside the source checkout. The input is an original synthetic capture with no downloaded data, engine software, or third-party metadata. Its eventual redistribution is subject to the project's release terms.

On POSIX:

```sh
.venv/bin/rift verify --trace round_trip.json --scenario clean --output clean-report
.venv/bin/rift verify --trace round_trip.json --scenario cash_mismatch --output fault-report
```

In PowerShell:

```powershell
& ./.venv/Scripts/rift.exe verify --trace round_trip.json --scenario clean --output clean-report
& ./.venv/Scripts/rift.exe verify --trace round_trip.json --scenario cash_mismatch --output fault-report
```

| Scenario | Expected exit and verdict | Diagnostic |
| --- | --- | --- |
| `clean` | `0`, PASS | Both `opened` and `closed` reconcile. The position finishes flat, gross realized PnL is USD 60, fees are USD 2.25 and net realized PnL is USD 57.75. |
| `cash_mismatch` | `1`, FAIL | The first failing checkpoint is `opened`. Gross flow reconstructed from the fill is USD -2,000. The observed checkpoint reports USD -1,800. The terminal checkpoint still reconciles. |

The capture declares one instrument, a multiplier of 10, USD fees, a flat start, expected checkpoint IDs and complete observation for the authored scenario. Buying two units at 100 uses USD 2,000 before fees. Selling both at 103 returns USD 2,060 before fees. Net realized PnL subtracts both fees. The verifier derives those values from the ordered fills and compares each checkpoint independently.

Open `report.txt` for the first failing checkpoint and `report.json` for exact observations and expected values. `manifest.json` hashes both reports and identifies the input by SHA-256. Use a new `--output` directory each time. An explicit capture gap gives INCONCLUSIVE. A different accounting basis that v1 cannot interpret gives INCOMPARABLE. Both return exit code `2`. [Capture v1](../docs/architecture/CAPTURE_V1.md)

## Counterexample minimization, campaigns, and report formatting (M3)

From the same installed wheel environment, you can minimize a failing scenario while preserving its Capture v1 qualification and `FAIL` signature, run declarative verification campaigns, and render deterministic Markdown or text summaries:

```powershell
# Minimize the failing cash_mismatch scenario (reduces 6 records -> 3 records)
& ./.venv/Scripts/rift.exe minimize --trace round_trip.json --scenario cash_mismatch --output min-fault

# Independently verify the minimized counterexample (exits 1 with identical first failing checkpoint)
& ./.venv/Scripts/rift.exe verify --trace min-fault/reduced_trace.json --scenario cash_mismatch

# Run a declarative local campaign (from repository checkout) and render Markdown summary
uv run --locked rift campaign --config benchmark/frozen_eval_m3.json --output campaign-out
uv run --locked rift report --input campaign-out/summary.json --format markdown --output campaign-out/summary-rendered.md
```
