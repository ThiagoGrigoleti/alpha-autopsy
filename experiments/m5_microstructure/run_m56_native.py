"""M5.6 Orchestrator: runs HftBacktest & NautilusTrader collectors (2 fresh runs each) and verifies with MicroTrace."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.m5_microstructure.microtrace import verify_microtrace

ENVS_ROOT = Path(r"D:\Projetos\_artifacts\rift-bench\envs")


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _run_collector(py_exe: Path, script: Path, out_json: Path) -> None:
    proc = subprocess.run(
        [str(py_exe), str(script), "--output", str(out_json)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Collector {script.name} failed:\n{proc.stdout}\n{proc.stderr}"
        )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    engines = [
        (
            "hftbacktest",
            ENVS_ROOT / "hftbacktest/Scripts/python.exe",
            ROOT / "experiments/m5_microstructure/m56_native_hftbacktest.py",
        ),
        (
            "nautilustrader",
            ENVS_ROOT / "nautilus/Scripts/python.exe",
            ROOT / "experiments/m5_microstructure/m56_native_nautilus.py",
        ),
    ]

    report: dict[str, Any] = {"experiment": "m5.6-native-microstructure", "engines": {}}
    for ename, py_exe, script in engines:
        r1 = args.output / f"{ename}_run1.json"
        r2 = args.output / f"{ename}_run2.json"
        _run_collector(py_exe, script, r1)
        _run_collector(py_exe, script, r2)
        sha1, sha2 = _sha256(r1), _sha256(r2)
        payload = json.loads(r1.read_text(encoding="utf-8"))
        verdicts: dict[str, Any] = {}
        for sname, trace in sorted(payload["traces"].items()):
            v = verify_microtrace(trace)
            verdicts[sname] = {
                "status": v["status"],
                "reason": v["reason"],
                "checked_invariants": v["checked_invariants"],
                "finding_count": len(v["findings"]),
                "abstention_count": len(v["abstentions"]),
                "raw_summary": payload["raw"][sname],
            }
        report["engines"][ename] = {
            "version": payload["version"],
            "cross_process_identical": sha1 == sha2,
            "sha256_run1": sha1,
            "sha256_run2": sha2,
            "scenarios": verdicts,
        }
        print(
            f"=== {ename} {payload['version']} (cross_process_identical={sha1 == sha2}) ==="
        )
        for sname, info in verdicts.items():
            print(
                f"  {sname:<44} status={info['status']:<13} findings={info['finding_count']} abst={info['abstention_count']}"
            )

    out_path = args.output / "m56_native_summary.json"
    raw = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    out_path.write_bytes(raw)
    (args.output / "manifest.json").write_text(
        json.dumps(
            {"m56_native_summary.json": hashlib.sha256(raw).hexdigest()}, indent=2
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
