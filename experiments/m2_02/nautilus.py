"""Nautilus capture adapter for the M2_02 round-trip differential experiment.

Offline only: synthetic SYNTH-SPOT quotes projected from the shared CE03
dataset, simulated account, no live orders and no database access.
"""

from __future__ import annotations

import csv
import importlib.metadata
import json
import sys

from experiments.m2_02.adapters import (
    CHECKPOINTS,
    DATASET,
    DATASET_RELATIVE,
    INSTRUMENT,
    SCENARIO,
    _dataset_sha256,
    attach,
)

REQUIRED_NAUTILUS_VERSION = "1.231.0"
QUOTE_OFFSETS_MS = (0, 10, 20, 30, 40)
ORDER_QTY = 2
QUOTE_VOLUME = 100


def _opens_from_csv() -> tuple[int, ...]:
    """Derive opens from the shared CE03 CSV (csv.DictReader, int(row["open"]))."""
    with DATASET.open(newline="") as fh:
        opens = tuple(int(row["open"]) for row in csv.DictReader(fh))
    if len(opens) != len(QUOTE_OFFSETS_MS):
        raise RuntimeError(
            f"expected {len(QUOTE_OFFSETS_MS)} rows in {DATASET_RELATIVE}, found {len(opens)}"
        )
    return opens


def _check_version() -> str:
    version = importlib.metadata.version("nautilus-trader")
    if version != REQUIRED_NAUTILUS_VERSION:
        raise RuntimeError(
            f"nautilus-trader {REQUIRED_NAUTILUS_VERSION} required, found {version}"
        )
    return version


def _case():
    """Build the round_trip case: quote triples [ms, bid, ask] + commands.

    ce.nautilustrader expects quotes as sequence triples [ms, bid, ask], not
    dicts. Every row is projected to a nonlocked, noncrossed spread; index 3
    (the exit row) gets bid=open, ask=open+1, all other rows bid=open-1,
    ask=open. Prices derive from the shared CSV via csv.DictReader.
    """
    opens = _opens_from_csv()
    # Nonlocked spread projection: index 3 bid=open ask=open+1; otherwise
    # bid=open-1 ask=open. Triples [ms, bid, ask] (not dicts) as ce expects.
    quotes = [
        [ms, open, open + 1] if i == 3 else [ms, open - 1, open]
        for i, (ms, open) in enumerate(zip(QUOTE_OFFSETS_MS, opens))
    ]
    commands = [
        # Distinct order aliases 'entry'/'exit' (run order registry + event
        # routing); 11ms buys at row 2 ask, 31ms sells at row 4 bid.
        [11, "buy", "entry", ORDER_QTY, quotes[1][2]],
        [15, "checkpoint", "opened"],
        [31, "sell", "exit", ORDER_QTY, quotes[3][1]],
        [35, "checkpoint", "closed"],
    ]
    return {
        "quotes": quotes,
        "commands": commands,
        "instrument": INSTRUMENT,
        "volume": QUOTE_VOLUME,
    }


def capture() -> dict:
    version = _check_version()
    import experiments.ce02.collect as ce

    original = dict(ce.CONFIG.get("nautilustrader", {}))
    try:
        ce.CONFIG.setdefault("nautilustrader", {})["cases"] = {SCENARIO: _case()}
        native = ce.nautilustrader()
    finally:
        ce.CONFIG["nautilustrader"] = original

    run = native["runs"][SCENARIO]
    run["instrument"] = INSTRUMENT
    settings = dict(native["settings"])
    settings.update(
        {
            "currency": "USDT",
            "cash": "1000000",
            "instrument": INSTRUMENT,
            "dataset_path": DATASET_RELATIVE,
            "dataset_source_projection": (
                "synthetic SYNTH-SPOT quotes derived from the shared CE03 CSV "
                "(csv.DictReader, int(row['open'])); index 3 bid=open ask=open+1, "
                "all other rows bid=open-1 ask=open; quote volume 100"
            ),
            "dataset_sha256": _dataset_sha256(),
            "quote_offsets_ms": list(QUOTE_OFFSETS_MS),
            "checkpoints": list(CHECKPOINTS),
            "required_version": REQUIRED_NAUTILUS_VERSION,
            "fee_model": (
                "nautilus-maker-taker-rates: rates sourced from native settings "
                "(maker_rate/taker_rate); percent treatment shared with the "
                "Backtrader commission rate and documented here"
            ),
            "execution_model": (
                "nautilus-event-driven-limit-at-quote: fills at the commanded "
                "quote timestamp (11ms/31ms) rather than Backtrader's next "
                "daily open; time projection from quote offsets 0/10/20/30/40 "
                "ms is an assumption, zero configured latency (latency_ns=0) "
                "so fills are instantaneous at the projected time"
            ),
            "known_limits": (
                "quote timestamps are projected from daily opens; no partial "
                "fills modeled; fee parity with Backtrader percent rate is a "
                "documented assumption, not a native equivalence"
            ),
        }
    )
    # Serialized metadata must use relative dataset paths, never absolute.
    for key, value in list(settings.items()):
        if (
            isinstance(value, str)
            and "path" in key
            and value.startswith(str(DATASET.parent.parent))
        ):
            settings[key] = DATASET_RELATIVE if key == "dataset_path" else value
    payload = {
        "engine": "nautilustrader",
        "version": version,
        "instrument": INSTRUMENT,
        "scenario": SCENARIO,
        "fee_scale": "1",
        "seed": native.get("seed"),
        "runs": {SCENARIO: run},
        "settings": settings,
    }
    return attach(
        payload,
        fee_model=settings["fee_model"],
        execution_model=settings["execution_model"],
    )


def main(argv=None) -> int:
    json.dump(capture(), sys.stdout, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
