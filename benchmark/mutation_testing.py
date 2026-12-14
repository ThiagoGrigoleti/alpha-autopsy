"""Controlled software mutation testing of the verifier implementation (Track C).

Creates an isolated temporary copy of `src/rift` for each mutant (never modifying
working-tree source files), injects one targeted accounting, lifecycle, or
qualification bug into `rift/conformance/_oracle.py` or `contracts.py`, and runs
the test suite in an isolated subprocess with `PYTHONPATH` pointing to the mutant.

Usage:
    uv run --locked python benchmark/mutation_testing.py --output D:/Projetos/_artifacts/rift-bench/campaigns/m32-sw-mutants
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class CodeMutant:
    mutant_id: str
    rel_file: str
    description: str
    target: str
    replacement: str


MUTANTS: tuple[CodeMutant, ...] = (
    CodeMutant(
        "SWM-01",
        "rift/conformance/_oracle.py",
        "Relax inclusive tolerance > to >= (boundary bug)",
        "elif abs(value - Fraction(actual[field])) > TOLERANCE:",
        "elif abs(value - Fraction(actual[field])) >= TOLERANCE:",
    ),
    CodeMutant(
        "SWM-02",
        "rift/conformance/_oracle.py",
        "Inflate numeric tolerance 100x",
        'TOLERANCE = Fraction("0.00000001")',
        'TOLERANCE = Fraction("0.000001")',
    ),
    CodeMutant(
        "SWM-03",
        "rift/conformance/_oracle.py",
        "Disable duplicate fill ID detection",
        '        if event["id"] in self.fill_ids:\n            raise Violation("Duplicate fill ID")',
        "        if False:\n            pass",
    ),
    CodeMutant(
        "SWM-04",
        "rift/conformance/_oracle.py",
        "Disable order overfill check",
        '        if order.executed + qty > order.quantity:\n            raise Violation("Order overfilled")',
        "        if False:\n            pass",
    ),
    CodeMutant(
        "SWM-05",
        "rift/conformance/_oracle.py",
        "Omit contract multiplier from realized gross PnL",
        "                * (1 if self.qty > 0 else -1)\n                * self.multiplier",
        "                * (1 if self.qty > 0 else -1)",
    ),
    CodeMutant(
        "SWM-06",
        "rift/conformance/_oracle.py",
        "Invert short-side realized PnL sign",
        "* (1 if self.qty > 0 else -1)",
        "* (1 if self.qty >= 0 else 1)",
    ),
    CodeMutant(
        "SWM-07",
        "rift/conformance/_oracle.py",
        "Use average basis instead of crossing fill price on reversal",
        "                average if self.qty * remaining > 0 else price",
        "                average",
    ),
    CodeMutant(
        "SWM-08",
        "rift/conformance/_oracle.py",
        "Add fees instead of subtracting fees in realized_net",
        "(self.qty, self.flow, self.fees, self.pnl, self.pnl - self.fees),",
        "(self.qty, self.flow, self.fees, self.pnl, self.pnl + self.fees),",
    ),
    CodeMutant(
        "SWM-09",
        "rift/conformance/_oracle.py",
        "Omit multiplier from gross cash flow",
        "self.flow -= signed * price * self.multiplier",
        "self.flow -= signed * price",
    ),
    CodeMutant(
        "SWM-10",
        "rift/conformance/_oracle.py",
        "Allow cancel_ack without pending_cancel",
        'elif kind == "cancel_ack" and order.state in ACTIVE and order.pending_cancel:',
        'elif kind == "cancel_ack" and order.state in ACTIVE:',
    ),
    CodeMutant(
        "SWM-11",
        "rift/conformance/_oracle.py",
        "Allow cancel_ack on FILLED order with pending_cancel",
        'elif kind == "cancel_ack" and order.state in ACTIVE and order.pending_cancel:',
        'elif kind == "cancel_ack" and order.pending_cancel:',
    ),
    CodeMutant(
        "SWM-12",
        "rift/conformance/_oracle.py",
        "Allow fill on CANCELED order",
        'elif kind == "fill" and order.state in ACTIVE | {"SUBMITTED"}:',
        'elif kind == "fill" and order.state in ACTIVE | {"SUBMITTED", "CANCELED"}:',
    ),
    CodeMutant(
        "SWM-13",
        "rift/conformance/_oracle.py",
        "Allow fill side mismatch with order side",
        'if qty <= 0 or price <= 0 or order.side != event["side"]:',
        "if qty <= 0 or price <= 0:",
    ),
    CodeMutant(
        "SWM-14",
        "rift/conformance/_oracle.py",
        "Silently treat missing checkpoint metric as passing instead of unavailable",
        "            if field not in actual:\n                missing.add(field)",
        "            if field not in actual:\n                continue",
    ),
    CodeMutant(
        "SWM-15",
        "rift/conformance/_oracle.py",
        "Skip checkpoint orders map reconciliation",
        "            if orders != reported:",
        "            if False and orders != reported:",
    ),
    CodeMutant(
        "SWM-16",
        "rift/conformance/_oracle.py",
        "Drop earlier checkpoint findings when a later lifecycle violation occurs",
        "                if findings:\n                    return result(",
        "                if False and findings:\n                    return result(",
    ),
    CodeMutant(
        "SWM-17",
        "rift/conformance/_oracle.py",
        "Disable nondecreasing observation clock check",
        "    if times != sorted(times) or any(",
        "    if False and any(",
    ),
    CodeMutant(
        "SWM-18",
        "rift/conformance/contracts.py",
        "Allow event_ns > ts_ns in contract validator",
        "if type(ts) is not int or type(event_ns) is not int or event_ns > ts:",
        "if type(ts) is not int or type(event_ns) is not int:",
    ),
    CodeMutant(
        "SWM-19",
        "rift/conformance/contracts.py",
        "Disable fill-precedes-submission causality check",
        '            if event_time < submissions.get(record["order"], event_time):\n                return f"Record {index}: Fill event time precedes its submission"',
        "            if False:\n                pass",
    ),
    CodeMutant(
        "SWM-20",
        "rift/conformance/contracts.py",
        "Disable fill event_ns monotonicity check",
        '            if last_fill_time is not None and event_time < last_fill_time:\n                return f"Record {index}: Fill event times are out of order"',
        "            if False:\n                pass",
    ),
    CodeMutant(
        "SWM-21",
        "rift/conformance/contracts.py",
        "Allow unreconciled trailing records after final checkpoint",
        '    if records[-1]["kind"] != "checkpoint":\n        return "The evidence horizon must end at a required checkpoint"',
        "    if False:\n        pass",
    ),
    CodeMutant(
        "SWM-22",
        "rift/conformance/contracts.py",
        "Allow Python float in is_exact without rejection",
        "    if type(value) is int:\n        return abs(value) < 10**NUMBER_LIMIT",
        "    if type(value) in (int, float):\n        return abs(value) < 10**NUMBER_LIMIT",
    ),
)


def run_mutant(mutant: CodeMutant, base_tmp: Path) -> dict:
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=base_tmp, prefix=f"{mutant.mutant_id}_") as td:
        tmp = Path(td)
        src_copy = tmp / "src"
        shutil.copytree(ROOT / "src", src_copy)
        target_file = src_copy / mutant.rel_file
        original = target_file.read_text(encoding="utf-8")
        if mutant.target not in original:
            raise RuntimeError(
                f"{mutant.mutant_id}: target snippet not found in {mutant.rel_file}"
            )
        if original.count(mutant.target) != 1:
            raise RuntimeError(
                f"{mutant.mutant_id}: target snippet is not unique in {mutant.rel_file}"
            )
        mutated = original.replace(mutant.target, mutant.replacement, 1)
        target_file.write_text(mutated, encoding="utf-8")

        env = dict(os.environ)
        env["PYTHONPATH"] = f"{src_copy}{os.pathsep}{ROOT}"
        env["PYTHONHASHSEED"] = "0"
        pytest_tmp = tmp / "pytest_tmp"

        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/unit/test_conformance.py",
                "tests/unit/test_oracle_audit.py",
                "tests/unit/test_accounting_properties.py",
                "-x",
                "-q",
                "--no-header",
                "--basetemp",
                str(pytest_tmp),
            ],
            cwd=ROOT,
            check=False,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        elapsed = round(time.perf_counter() - start, 3)
        killed = proc.returncode != 0
        # Extract first failing test line for diagnostic summary
        failing_line = ""
        for line in proc.stdout.splitlines():
            if line.startswith("FAILED "):
                failing_line = line
                break
        return {
            "mutant_id": mutant.mutant_id,
            "file": mutant.rel_file,
            "description": mutant.description,
            "killed": killed,
            "returncode": proc.returncode,
            "elapsed_sec": elapsed,
            "first_killing_test": failing_line,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    scratch = args.output / "_work"
    scratch.mkdir(exist_ok=True)
    results = []
    t0 = time.perf_counter()
    for mutant in MUTANTS:
        res = run_mutant(mutant, scratch)
        results.append(res)
        status = "KILLED" if res["killed"] else "SURVIVED"
        print(
            f"[{status}] {res['mutant_id']} ({res['elapsed_sec']}s): {res['description']}"
        )

    shutil.rmtree(scratch, ignore_errors=True)
    total = len(results)
    killed_count = sum(1 for r in results if r["killed"])
    survivors = [r["mutant_id"] for r in results if not r["killed"]]
    summary = {
        "total_mutants": total,
        "killed": killed_count,
        "survived": total - killed_count,
        "kill_rate": round(killed_count / total, 6) if total else 0.0,
        "surviving_ids": survivors,
        "total_elapsed_sec": round(time.perf_counter() - t0, 3),
        "python_version": sys.version.split()[0],
        "results": results,
    }
    report_bytes = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    (args.output / "mutation_testing_report.json").write_bytes(report_bytes)
    manifest = {
        "report_sha256": hashlib.sha256(report_bytes).hexdigest(),
        "killed": killed_count,
        "total": total,
    }
    (args.output / "manifest.json").write_bytes(
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    print(
        f"\nMutation score: {killed_count}/{total} ({summary['kill_rate']:.1%}), survivors={survivors}"
    )
    return 0 if not survivors else 1


if __name__ == "__main__":
    raise SystemExit(main())
