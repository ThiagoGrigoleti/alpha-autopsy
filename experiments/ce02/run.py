"""Reproduce CE-02 with two subprocesses for each isolated engine."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

from mutations import cases
from oracle import audit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, value):
    path.write_bytes((json.dumps(value, indent=2, sort_keys=True) + "\n").encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("--hft-python", "--nt-python", "--out"):
        parser.add_argument(name, required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if any(args.out.iterdir()):
        parser.error("--out must be empty")

    summary = {
        "engine_runs": {},
        "repeats": {},
        "mutations": {},
        "matching": {
            "status": "INCOMPARABLE",
            "reason": "Market and matching semantics are engine-specific",
        },
    }
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8")
    for name, python in (
        ("hftbacktest", args.hft_python),
        ("nautilustrader", args.nt_python),
    ):
        runs = [
            subprocess.run(
                [str(python), str(HERE / "collect.py"), name],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=60,
            )
            for _ in range(2)
        ]
        write(
            args.out / f"{name}-stderr.json",
            [run.stderr.replace(str(ROOT), "<checkout>") for run in runs],
        )
        codes = [run.returncode for run in runs]
        hashes = [digest(run.stdout.encode()) for run in runs]
        identical = codes == [0, 0] and hashes[0] == hashes[1]
        summary["repeats"][name] = {
            "identical": identical,
            "returncodes": codes,
            "stdout_sha256": hashes,
        }
        if not identical:
            write(args.out / f"{name}-attempts.json", [run.stdout for run in runs])
            summary["engine_runs"][name] = {
                "status": "INCONCLUSIVE",
                "reason": "Collector or repetition failed",
            }
            continue
        (args.out / f"{name}.json").write_bytes(runs[0].stdout.encode())
        engine_trace = json.loads(runs[0].stdout)
        summary["engine_runs"][name] = {
            case: audit(trace) for case, trace in engine_trace["runs"].items()
        }

    for name, trace, expected in cases():
        summary["mutations"][name] = {"expected_status": expected, **audit(trace)}
    write(args.out / "summary.json", summary)
    inputs = [
        path for pattern in ("*.py", "*.json", "*.txt") for path in HERE.glob(pattern)
    ]
    inputs.extend(
        ROOT / path
        for path in (
            "experiments/ce01/hftbacktest-requirements.txt",
            "docs/competitive/hftbacktest-probe.py",
            "docs/competitive/nautilustrader/probe.py",
            "docs/competitive/nautilustrader/fixture.json",
            "docs/competitive/nautilustrader/requirements.txt",
        )
    )
    write(
        args.out / "manifest.json",
        {
            "inputs": {
                path.relative_to(ROOT).as_posix(): digest(path.read_bytes())
                for path in inputs
            },
            "outputs": {
                path.name: digest(path.read_bytes()) for path in args.out.glob("*.json")
            },
        },
    )
    print(
        json.dumps(
            {
                "repeats": {
                    name: row["identical"] for name, row in summary["repeats"].items()
                },
                "mutations": {
                    name: row["status"] for name, row in summary["mutations"].items()
                },
            },
            sort_keys=True,
        )
    )
    return 0 if all(row["identical"] for row in summary["repeats"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
