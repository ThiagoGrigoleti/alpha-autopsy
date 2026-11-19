"""Run CE-01 in two fresh processes per engine and save the evidence."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

from evaluate import reconcile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, data):
    path.write_bytes((json.dumps(data, sort_keys=True, indent=2) + "\n").encode())


def capture(python, engine):
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [python, str(HERE / "collect.py"), engine],
        env=env,
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hft-python", required=True)
    parser.add_argument("--nt-python", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if any(args.out.iterdir()):
        parser.error("--out must be an empty evidence directory")
    reproducibility, results = {}, {}
    for engine, python in (
        ("hftbacktest", args.hft_python),
        ("nautilustrader", args.nt_python),
    ):
        first, second = capture(python, engine), capture(python, engine)
        logs = [
            trial.stderr.replace(str(ROOT), "<checkout>") for trial in (first, second)
        ]
        write_json(args.out / f"{engine}-logs.json", logs)
        identical = (
            not first.returncode
            and not second.returncode
            and first.stdout == second.stdout
        )
        reproducibility[engine] = {
            "identical": bool(identical),
            "stdout_sha256": [
                digest(trial.stdout.encode()) for trial in (first, second)
            ],
            "returncodes": [first.returncode, second.returncode],
        }
        if not identical:
            write_json(
                args.out / f"{engine}-attempts.json", [first.stdout, second.stdout]
            )
            results[engine] = {
                "status": "INCONCLUSIVE",
                "reason": "Execution or fresh-process repeatability failed.",
            }
            continue
        (args.out / f"{engine}.json").write_bytes(first.stdout.encode())
        trace = json.loads(first.stdout)
        results[engine] = {
            name: reconcile(trace["config"], run) for name, run in trace["runs"].items()
        }

    write_json(
        args.out / "verdicts.json",
        {
            "runs": results,
            "reproducibility": reproducibility,
            "matching_comparison": {
                "status": "INCOMPARABLE",
                "reason": "Queue and trade-driven fills versus crossing L2 depth, different clock and liquidity semantics.",
            },
        },
    )
    inputs = [
        HERE / name
        for name in (
            "fixture.json",
            "collect.py",
            "evaluate.py",
            "run.py",
            "hftbacktest-requirements.txt",
        )
    ]
    inputs += [
        ROOT / "docs/competitive" / name
        for name in (
            "hftbacktest-probe.py",
            "nautilustrader/fixture.json",
            "nautilustrader/probe.py",
            "nautilustrader/requirements.txt",
        )
    ]
    outputs = sorted(args.out.glob("*.json"))
    write_json(
        args.out / "manifest.json",
        {
            "inputs": {
                path.relative_to(ROOT).as_posix(): digest(path.read_bytes())
                for path in inputs
            },
            "outputs": {
                path.name: digest(path.read_bytes())
                for path in outputs
                if path.name != "manifest.json"
            },
        },
    )
    for engine, cases in results.items():
        print(
            engine,
            cases.get("status")
            or {name: value["status"] for name, value in cases.items()},
        )
    return 0 if all(item["identical"] for item in reproducibility.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
