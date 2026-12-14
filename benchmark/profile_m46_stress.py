"""M4.6 Numerical robustness, AUD-02 rational bit-length stress, and scaling profiler.

Profiles realistic traces (1k up to 1M records) and adversarial workloads separately:
1. Coprime prime denominators (N = 30, 100, 300, 600 primes)
2. Repeated partial closes with distinct prime quantities (basis denominator blowup)
3. Alternating reversals with fractional prices & multipliers
4. Extreme supported numerical magnitudes (1e200, 1e-200)
5. Large order registries & dense checkpoints (O(C * O) snapshot scaling)
6. Deeply nested malformed JSON (depth 65, 250, 1000)
7. Realistic scaling up to 1,000,000 records

Measures wall time, CPU time, peak tracemalloc MiB, actual OS process RSS MiB,
maximum rational numerator/denominator bit lengths, and snapshot serialization cost.
"""

from __future__ import annotations

import argparse
import ctypes
import gc
import hashlib
import json
import platform
import sys
import time
import tracemalloc
from fractions import Fraction
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rift.conformance import verify_capture, verify_run
from rift.conformance.report import serialize


def _process_rss_mib() -> float | None:
    """Read current process resident set size (MiB) using OS stdlib/ctypes."""
    if platform.system() == "Windows":
        try:

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            psapi.GetProcessMemoryInfo.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
                ctypes.c_ulong,
            ]
            psapi.GetProcessMemoryInfo.restype = ctypes.c_int
            handle = kernel32.GetCurrentProcess()
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return round(counters.WorkingSetSize / (1024 * 1024), 3)
        except Exception:  # noqa: BLE001
            return None
    return None


def _first_n_primes(n: int, start: int = 101) -> list[int]:
    primes: list[int] = []
    cand = start
    while len(primes) < n:
        is_p = True
        d = 2
        while d * d <= cand:
            if cand % d == 0:
                is_p = False
                break
            d += 1
        if is_p:
            primes.append(cand)
        cand += 1
    return primes


def _build_coprime_trace(
    n_primes: int, *, use_short_actual: bool = True
) -> tuple[dict[str, Any], int]:
    primes = _first_n_primes(n_primes)
    records = []
    pos = Fraction(0)
    flow = Fraction(0)
    orders = {}
    ts = 1
    for i, p in enumerate(primes):
        oid = f"p{i}"
        q = Fraction(1, p)
        records.append(
            {"kind": "submit", "order": oid, "ts_ns": ts, "side": 1, "qty": str(q)}
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": oid,
                "id": f"fp{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": 1,
                "qty": str(q),
                "price": "100",
                "fee": "0",
                "currency": "USD",
            }
        )
        ts += 1
        pos += q
        flow -= q * 100
        orders[oid] = {"state": "FILLED", "executed": str(q)}
    max_bits = max(
        pos.numerator.bit_length(),
        pos.denominator.bit_length(),
        flow.numerator.bit_length(),
        flow.denominator.bit_length(),
    )
    actual = (
        {
            "position": "0",
            "gross_flow": "0",
            "fees": "0",
            "realized_gross": "0",
            "realized_net": "0",
            "orders": orders,
        }
        if use_short_actual
        else {
            "position": str(pos),
            "gross_flow": str(flow),
            "fees": "0",
            "realized_gross": "0",
            "realized_net": "0",
            "orders": orders,
        }
    )
    records.append({"kind": "checkpoint", "id": "end", "ts_ns": ts, "actual": actual})
    return {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": records,
    }, max_bits


def _build_repeated_partial_closes(steps: int) -> tuple[dict[str, Any], int]:
    """Repeated add + partial close with coprime prices/quantities and valid short checkpoints."""
    primes = _first_n_primes(steps * 2 + 5, start=101)
    records = []
    orders = {}
    ts = 1
    pos = Fraction(0)
    basis = Fraction(0)
    flow = Fraction(0)
    pnl = Fraction(0)
    max_bits = 0

    for i in range(steps):
        pa, pb = primes[2 * i], primes[2 * i + 1]
        q_buy = Fraction(2) + Fraction(1, pa)
        px_buy = Fraction(100) + Fraction(1, pb)
        ob = f"b{i}"
        records.append(
            {"kind": "submit", "order": ob, "ts_ns": ts, "side": 1, "qty": str(q_buy)}
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": ob,
                "id": f"fb{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": 1,
                "qty": str(q_buy),
                "price": str(px_buy),
                "fee": "0",
                "currency": "USD",
            }
        )
        ts += 1
        basis += q_buy * px_buy
        pos += q_buy
        flow -= q_buy * px_buy
        orders[ob] = {"state": "FILLED", "executed": str(q_buy)}

        q_sell = Fraction(1)
        px_sell = Fraction(101) + Fraction(1, pa)
        os_ = f"s{i}"
        records.append(
            {
                "kind": "submit",
                "order": os_,
                "ts_ns": ts,
                "side": -1,
                "qty": str(q_sell),
            }
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": os_,
                "id": f"fs{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": -1,
                "qty": str(q_sell),
                "price": str(px_sell),
                "fee": "0",
                "currency": "USD",
            }
        )
        ts += 1
        avg = basis / pos
        pnl += (px_sell - avg) * q_sell
        pos -= q_sell
        basis = pos * avg
        flow += q_sell * px_sell
        orders[os_] = {"state": "FILLED", "executed": str(q_sell)}
        for x in (pos, basis, flow, pnl):
            max_bits = max(
                max_bits, x.numerator.bit_length(), x.denominator.bit_length()
            )

    records.append(
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": ts,
            "actual": {
                "position": "0",
                "gross_flow": "0",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": orders,
            },
        }
    )
    return {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": records,
    }, max_bits


def _build_realistic_trace(n_records: int, n_checkpoints: int = 1) -> dict[str, Any]:
    cycles = max(1, (n_records - n_checkpoints) // 4)
    cp_every = max(1, cycles // max(1, n_checkpoints))
    records = []
    orders = {}
    checkpoints = []
    ts = 1
    fees = Fraction(0)
    pnl = Fraction(0)
    for i in range(cycles):
        ob, os_ = f"b{i}", f"s{i}"
        records.append(
            {"kind": "submit", "order": ob, "ts_ns": ts, "side": 1, "qty": "2"}
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": ob,
                "id": f"fb{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": 1,
                "qty": "2",
                "price": "100",
                "fee": "0.10",
                "currency": "USD",
            }
        )
        ts += 1
        records.append(
            {"kind": "submit", "order": os_, "ts_ns": ts, "side": -1, "qty": "2"}
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": os_,
                "id": f"fs{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": -1,
                "qty": "2",
                "price": "101",
                "fee": "0.10",
                "currency": "USD",
            }
        )
        ts += 1
        fees += Fraction("0.20")
        pnl += Fraction(2)
        orders[ob] = {"state": "FILLED", "executed": "2"}
        orders[os_] = {"state": "FILLED", "executed": "2"}
        if (i + 1) % cp_every == 0 and len(checkpoints) < n_checkpoints - 1:
            cid = f"cp_{len(checkpoints) + 1}"
            checkpoints.append(cid)
            records.append(
                {
                    "kind": "checkpoint",
                    "id": cid,
                    "ts_ns": ts,
                    "actual": {
                        "position": "0",
                        "gross_flow": str(pnl),
                        "fees": str(fees),
                        "realized_gross": str(pnl),
                        "realized_net": str(pnl - fees),
                        "orders": dict(orders),
                    },
                }
            )
            ts += 1
    checkpoints.append("end")
    records.append(
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": ts,
            "actual": {
                "position": "0",
                "gross_flow": str(pnl),
                "fees": str(fees),
                "realized_gross": str(pnl),
                "realized_net": str(pnl - fees),
                "orders": dict(orders),
            },
        }
    )
    return {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": checkpoints,
        "records": records,
    }


def _measure(label: str, fn: Any) -> dict[str, Any]:
    gc.collect()
    tracemalloc.start()
    w0 = time.perf_counter()
    c0 = time.process_time()
    out = fn()
    w_ms = round((time.perf_counter() - w0) * 1000, 3)
    c_ms = round((time.process_time() - c0) * 1000, 3)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "label": label,
        "wall_ms": w_ms,
        "cpu_ms": c_ms,
        "peak_tracemalloc_mib": round(peak_bytes / (1024 * 1024), 3),
        "rss_mib": _process_rss_mib(),
        "result": out,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-realistic", type=int, default=1_000_000)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    # 1. Realistic scaling up to max_realistic records (1 checkpoint)
    realistic_rows = []
    sizes = [
        n
        for n in (1_000, 10_000, 50_000, 200_000, 500_000, 1_000_000)
        if n <= args.max_realistic
    ]
    for target in sizes:
        trace = _build_realistic_trace(target, n_checkpoints=1)
        actual_n = len(trace["records"])
        m = _measure(f"realistic_{target}", lambda t=trace: verify_run(t))
        verdict = m.pop("result")
        ser_t0 = time.perf_counter()
        ser_bytes = serialize(verdict)
        ser_ms = round((time.perf_counter() - ser_t0) * 1000, 3)
        row = {
            **m,
            "actual_records": actual_n,
            "status": verdict["status"],
            "records_per_sec": round(actual_n / (m["wall_ms"] / 1000), 1)
            if m["wall_ms"] > 0
            else 0.0,
            "snapshot_serialize_ms": ser_ms,
            "snapshot_bytes": len(ser_bytes),
        }
        realistic_rows.append(row)
        print(
            f"[REALISTIC n={actual_n:>7}] status={verdict['status']} wall={m['wall_ms']:>8.1f}ms "
            f"({row['records_per_sec']:>8.1f} rec/s) peak_py={m['peak_tracemalloc_mib']:>6.2f} MiB "
            f"rss={m['rss_mib']} MiB ser={ser_ms}ms"
        )
        del trace, verdict, ser_bytes
        gc.collect()

    # 2. Checkpoint density scaling (fixed 10,000 records, C = 1, 10, 50, 100 checkpoints)
    density_rows = []
    for n_cp in (1, 10, 50, 100):
        trace = _build_realistic_trace(10_000, n_checkpoints=n_cp)
        m = _measure(f"density_10k_cp{n_cp}", lambda t=trace: verify_run(t))
        verdict = m.pop("result")
        row = {
            **m,
            "checkpoints": n_cp,
            "records": len(trace["records"]),
            "status": verdict["status"],
        }
        density_rows.append(row)
        print(
            f"[DENSITY 10k cp={n_cp:>3}] status={verdict['status']} wall={m['wall_ms']:>7.1f}ms "
            f"peak_py={m['peak_tracemalloc_mib']:>6.2f} MiB"
        )
        del trace, verdict
        gc.collect()

    # 3. Adversarial AUD-02 coprime prime denominators
    coprime_rows = []
    for n_p in (30, 100, 300, 600, 1200):
        trace, max_bits = _build_coprime_trace(n_p)
        m = _measure(f"coprime_{n_p}", lambda t=trace: verify_run(t))
        verdict = m.pop("result")
        row = {
            **m,
            "num_primes": n_p,
            "max_rational_bits": max_bits,
            "status": verdict["status"],
            "reason": verdict["reason"],
        }
        coprime_rows.append(row)
        print(
            f"[COPRIME p={n_p:>4}] bits={max_bits:>6} status={verdict['status']:12s} "
            f"wall={m['wall_ms']:>7.2f}ms reason={verdict['reason']}"
        )

    # 4. Adversarial repeated partial closes (basis denominator growth)
    partial_rows = []
    for steps in (10, 30, 60, 120):
        trace, max_bits = _build_repeated_partial_closes(steps)
        m = _measure(f"partial_closes_{steps}", lambda t=trace: verify_run(t))
        verdict = m.pop("result")
        row = {
            **m,
            "steps": steps,
            "max_rational_bits": max_bits,
            "status": verdict["status"],
            "reason": verdict["reason"],
        }
        partial_rows.append(row)
        print(
            f"[PARTIAL_CLOSE s={steps:>3}] bits={max_bits:>6} status={verdict['status']:12s} "
            f"wall={m['wall_ms']:>7.2f}ms reason={verdict['reason']}"
        )

    # 5. Extreme supported numerical magnitudes (1e200 and 1e-200)
    extreme_run = {
        "basis": "linear_average_cost",
        "multiplier": "1e200",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": [
            {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "1e-200"},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": 2,
                "event_ns": 2,
                "side": 1,
                "qty": "1e-200",
                "price": "100",
                "fee": "0",
                "currency": "USD",
            },
            {
                "kind": "checkpoint",
                "id": "end",
                "ts_ns": 3,
                "actual": {
                    "position": "1e-200",
                    "gross_flow": "-100",
                    "fees": "0",
                    "realized_gross": "0",
                    "realized_net": "0",
                    "orders": {"o1": {"state": "FILLED", "executed": "1e-200"}},
                },
            },
        ],
    }
    ext_m = _measure("extreme_magnitudes_1e200", lambda: verify_run(extreme_run))
    ext_v = ext_m.pop("result")
    ext_row = {**ext_m, "status": ext_v["status"], "reason": ext_v["reason"]}
    print(f"[EXTREME 1e+-200] status={ext_v['status']} wall={ext_m['wall_ms']}ms")

    # 6. Deeply nested malformed JSON
    nested_rows = []
    for depth in (65, 250, 1000):
        payload = (b'{"a":' * depth) + b"1" + (b"}" * depth)
        m = _measure(f"nested_json_{depth}", lambda p=payload: verify_capture(p))
        rep = m.pop("result")
        row = {**m, "depth": depth, "status": rep["status"], "reason": rep["reason"]}
        nested_rows.append(row)
        print(
            f"[NESTED_JSON d={depth:>4}] status={rep['status']} wall={m['wall_ms']}ms reason={rep['reason']}"
        )

    report = {
        "benchmark": "m46-numerical-robustness-and-scaling",
        "python_version": platform.python_version(),
        "system": platform.system(),
        "realistic_scaling": realistic_rows,
        "checkpoint_density": density_rows,
        "adversarial_coprime": coprime_rows,
        "adversarial_repeated_partial_closes": partial_rows,
        "extreme_magnitudes": ext_row,
        "deeply_nested_json": nested_rows,
    }
    raw = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (args.output / "m46_profile_report.json").write_bytes(raw)
    (args.output / "manifest.json").write_bytes(
        (
            json.dumps(
                {"m46_profile_report.json": hashlib.sha256(raw).hexdigest()}, indent=2
            )
            + "\n"
        ).encode("utf-8")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
