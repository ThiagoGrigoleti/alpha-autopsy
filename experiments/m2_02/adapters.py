"""Backtrader capture adapter for the M2_02 round-trip differential experiment.

Reads the shared CE03 dataset via experiments.ce03.collect (which loads
experiments/ce03/bars.csv itself) and returns a raw native run plus a
comparison declaration. Offline only: simulated USDT account, no live orders.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from pathlib import Path

SCENARIO = "round_trip"
POLICY = "round-trip-2-v1"
SHARED_SETTINGS_KEYS = ("currency", "cash")
CHECKPOINTS = ("opened", "closed")
DATASET_RELATIVE = "experiments/ce03/bars.csv"

# Shared DATASET: date,open,high,low,close,volume; opens 99,100,103,110,112
# on 2024-01-02..05 and 2024-01-08. Period bounds come from these rows.
DATASET = Path(__file__).resolve().parents[1] / "ce03" / "bars.csv"
PERIOD_START = date(2024, 1, 2)
PERIOD_END = date(2024, 1, 8)

REQUIRED_BACKTRADER_VERSION = "1.9.78.123"
INSTRUMENT = "SYNTH-SPOT"


def _dataset_sha256() -> str:
    return hashlib.sha256(DATASET.read_bytes()).hexdigest()


def attach(payload, fee_model, execution_model):
    """Set provenance.comparison[SCENARIO] on a capture payload.

    Shared with the Nautilus adapter: identical declaration shape, differing
    only in the explicit fee_model / execution_model labels.
    """
    provenance = payload.setdefault("provenance", {})
    comparisons = provenance.setdefault("comparison", {})
    comparisons[SCENARIO] = {
        "policy": POLICY,
        "input_sha256": _dataset_sha256(),
        "input_path": DATASET_RELATIVE,
        "period": f"{PERIOD_START.isoformat()}/{PERIOD_END.isoformat()}",
        "period_start": PERIOD_START.isoformat(),
        "period_end": PERIOD_END.isoformat(),
        "price_unit": "USDT/unit",
        "quantity_unit": "unit",
        "instrument": INSTRUMENT,
        "fee_model": fee_model,
        "execution_model": execution_model,
        "shared_settings_keys": list(SHARED_SETTINGS_KEYS),
    }
    return payload


def capture(fee_scale: str = "1") -> dict:
    """Run the Backtrader round_trip case and return the capture payload."""
    try:  # lazy import; backtrader is optional in this environment
        import backtrader

        if backtrader.__version__ != REQUIRED_BACKTRADER_VERSION:
            raise RuntimeError(
                f"backtrader {REQUIRED_BACKTRADER_VERSION} required, "
                f"found {backtrader.__version__}"
            )
    except AttributeError:  # pragma: no cover - defensive
        raise RuntimeError("backtrader module lacks expected version attribute")

    import experiments.ce03.collect as ce

    scale = str(fee_scale)
    if scale not in ("1", "2"):
        raise ValueError(f"fee_scale must be '1' or '2', got {scale!r}")
    rate = "0.001" if scale == "1" else "0.002"

    original = {
        "currency": ce.CONFIG.get("currency"),
        "starting_cash": ce.CONFIG.get("starting_cash"),
        "commission_rate": ce.CONFIG.get("commission_rate"),
    }
    try:
        ce.CONFIG["currency"] = "USDT"
        ce.CONFIG["starting_cash"] = "1000000"
        ce.CONFIG["commission_rate"] = rate

        case = ce.CONFIG["cases"][SCENARIO]
        run = ce.run_case(backtrader, case)
        run["instrument"] = INSTRUMENT
    finally:
        for key, value in original.items():
            if value is None:
                ce.CONFIG.pop(key, None)
            else:
                ce.CONFIG[key] = value

    payload = {
        "engine": "backtrader",
        "version": backtrader.__version__,
        "instrument": INSTRUMENT,
        "scenario": SCENARIO,
        "fee_scale": scale,
        "runs": {SCENARIO: run},
        "settings": {
            "currency": "USDT",
            "starting_cash": "1000000",
            "commission_rate": rate,
            "fee_scale": scale,
            "fee_model": f"backtrader-commission-percent-{rate}",
            "execution_model": (
                "backtrader-next-daily-open: market orders fill at the "
                "next bar's daily open from the CE03 OHLCV dataset"
            ),
            "dataset_path": DATASET_RELATIVE,
            "dataset_sha256": _dataset_sha256(),
            "dataset_opens": [99, 100, 103, 110, 112],
            "dataset_period": [PERIOD_START.isoformat(), PERIOD_END.isoformat()],
            "checkpoints": list(CHECKPOINTS),
            "required_version": REQUIRED_BACKTRADER_VERSION,
        },
    }
    return attach(
        payload,
        fee_model=payload["settings"]["fee_model"],
        execution_model=payload["settings"]["execution_model"],
    )


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    scale = argv[0] if argv else "1"
    json.dump(capture(scale), sys.stdout, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
