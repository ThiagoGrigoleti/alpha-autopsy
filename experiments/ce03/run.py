"""Run CE-03 twice and audit the completed traces with the CE-02 oracle."""

import argparse
import hashlib
import json
import os
import subprocess
from copy import deepcopy
from pathlib import Path

from experiments.ce02 import oracle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, value):
    path.write_bytes((json.dumps(value, indent=2, sort_keys=True) + "\n").encode())


def mutations(round_trip, partial_cancel):
    for name, field, value in (
        ("quantity", "qty", "1"),
        ("price", "price", "101"),
        ("commission", "fee", "0"),
    ):
        run = deepcopy(round_trip)
        fill = next(row for row in run["records"] if row["kind"] == "fill")
        fill[field] = value
        yield name, run, "FAIL"

    duplicated = deepcopy(partial_cancel)
    rows = duplicated["records"]
    index = next(i for i, row in enumerate(rows) if row["kind"] == "fill")
    rows.insert(index + 1, rows[index].copy())
    yield "duplicate_fill", duplicated, "FAIL"

    dropped = deepcopy(partial_cancel)
    del dropped["records"][index]
    dropped["coverage"].append("Injected capture gap at the first execution")
    yield "missing_fill_with_capture_gap", dropped, "INCONCLUSIVE"

    missing_checkpoint = deepcopy(round_trip)
    missing_checkpoint["records"].pop()
    yield "missing_checkpoint", missing_checkpoint, "INCONCLUSIVE"


def summarize(capture):
    runs = capture["runs"]
    return {
        "controls": {name: oracle.audit(run) for name, run in runs.items()},
        "mutations": {
            name: {"expected_status": expected, **oracle.audit(run)}
            for name, run, expected in mutations(
                runs["round_trip"], runs["partial_cancel"]
            )
        },
        "matching": {
            "status": "INCOMPARABLE",
            "reason": "Daily next-open matching and bar volume caps have distinct semantics",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-python", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if any(args.out.iterdir()):
        parser.error("--out must be empty")

    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8")
    repeats = [
        subprocess.run(
            [str(args.backend_python.resolve()), "-m", "experiments.ce03.collect"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=60,
        )
        for _ in range(2)
    ]
    hashes = [digest(run.stdout.encode()) for run in repeats]
    codes = [run.returncode for run in repeats]
    identical = codes == [0, 0] and hashes[0] == hashes[1]
    write(
        args.out / "stderr.json",
        [run.stderr.replace(str(ROOT), "<checkout>") for run in repeats],
    )
    summary = {
        "repeats": {
            "identical": identical,
            "returncodes": codes,
            "stdout_sha256": hashes,
            "python_hash_seed": "0",
        }
    }
    passed = False
    if identical:
        (args.out / "backtrader.json").write_bytes(repeats[0].stdout.encode())
        summary.update(summarize(json.loads(repeats[0].stdout)))
        passed = all(row["status"] == "PASS" for row in summary["controls"].values())
        passed &= all(
            row["status"] == row["expected_status"]
            for row in summary["mutations"].values()
        )
    else:
        summary.update(status="INCONCLUSIVE", reason="Collection or repetition failed")
        write(args.out / "attempts.json", [run.stdout for run in repeats])
    write(args.out / "summary.json", summary)
    inputs = [
        HERE / name
        for name in (
            "collect.py",
            "run.py",
            "fixture.json",
            "bars.csv",
            "requirements.txt",
        )
    ] + [Path(oracle.__file__).resolve()]
    write(
        args.out / "manifest.json",
        {
            "inputs": {
                path.relative_to(ROOT).as_posix(): digest(
                    path.read_bytes().replace(b"\r\n", b"\n")
                )
                for path in inputs
            },
            "outputs": {
                path.name: digest(path.read_bytes()) for path in args.out.glob("*.json")
            },
        },
    )
    print(f"Identical traces: {identical}. Expected verdicts: {passed}.")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
