"""Execute the M4.5 105-scenario native engine adversarial campaign across 3 engines.

Runs isolated collectors for Backtrader 1.9.78.123 (36 scenarios), NautilusTrader 1.231.0
(36 scenarios), and HftBacktest 2.4.4 (33 scenarios) across two fresh processes each
(105 unique scenarios, 210 total native executions), verifies every normalized Capture v1
trace independently, separates raw native evidence from normalized captures, and applies
the formal 8-class defect-triage taxonomy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rift.conformance import verify_capture
from rift.minimizer import classify_verdict

TRIAGE_CLASSES: tuple[str, ...] = (
    "confirmed_native_defect",
    "suspected_native_defect",
    "adapter_defect",
    "specification_mismatch",
    "unsupported_behavior",
    "observation_limitation",
    "model_contrast",
    "negative_result",
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_collector(
    python_exe: Path, script: Path, cap_out: Path, raw_out: Path
) -> float:
    t0 = time.perf_counter()
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8")
    proc = subprocess.run(
        [
            str(python_exe),
            str(script),
            "--capture-out",
            str(cap_out),
            "--raw-out",
            str(raw_out),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=300,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Collector {script.name} failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
    return round(time.perf_counter() - t0, 3)


def _triage_scenario(
    engine: str,
    scenario: str,
    verdict: dict[str, Any],
    raw_meta: dict[str, Any],
) -> tuple[str, str]:
    """Assign each native outcome to the formal 8-class defect-triage taxonomy."""
    status = verdict["status"]
    findings = verdict.get("findings") or []
    coverage = verdict.get("coverage") or []
    unavailable = verdict.get("unavailable") or []

    if status == "PASS":
        return (
            "negative_result",
            "Reconciled cleanly against exact linear_average_cost oracle",
        )

    if status == "FAIL":
        if engine == "hftbacktest" and scenario.startswith(
            (
                "hft_19_",
                "hft_20_",
                "hft_21_",
                "hft_22_",
                "hft_23_",
                "hft_24_",
                "hft_25_",
            )
        ):
            return (
                "confirmed_native_defect",
                "DISC-HFT-01: local.rs omits Status::PartiallyFilled accounting",
            )
        if engine == "hftbacktest" and scenario.startswith(
            ("hft_30_", "hft_31_", "hft_32_")
        ):
            return (
                "confirmed_native_defect",
                "DISC-HFT-03: local.rs double-counts fill on rejected cancel of FILLED order",
            )
        return (
            "suspected_native_defect",
            f"Unclassified FAIL ({verdict.get('reason')}); requires manual audit",
        )

    if status == "INCONCLUSIVE":
        if coverage:
            if engine == "hftbacktest" and scenario.startswith(
                ("hft_26_", "hft_27_", "hft_28_", "hft_29_")
            ):
                # Verified independently in M4.4 Phase A/B/C as DISC-HFT-02 (exchange suppressed intermediate responses)
                return (
                    "confirmed_native_defect",
                    "DISC-HFT-02: PartialFillExchange ack_new suppressed intermediate sweep/IOC responses (flagged by capture completeness guard)",
                )
            return (
                "observation_limitation",
                f"Declared capture coverage limitation: {coverage[0]}",
            )
        if unavailable and not findings:
            return (
                "observation_limitation",
                f"Available fields reconcile with 0 findings; unavailable={unavailable}",
            )
        return "adapter_defect", f"Unexpected INCONCLUSIVE ({verdict.get('reason')})"

    if status == "INCOMPARABLE":
        return "unsupported_behavior", str(verdict.get("reason"))

    return "observation_limitation", str(verdict.get("reason"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backtrader-python", required=True, type=Path)
    parser.add_argument("--nautilus-python", required=True, type=Path)
    parser.add_argument("--hft-python", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    engines = [
        (
            "backtrader",
            args.backtrader_python,
            ROOT / "experiments/m4_native/collect_backtrader.py",
        ),
        (
            "nautilustrader",
            args.nautilus_python,
            ROOT / "experiments/m4_native/collect_nautilus.py",
        ),
        (
            "hftbacktest",
            args.hft_python,
            ROOT / "experiments/m4_native/collect_hftbacktest.py",
        ),
    ]

    triage_counts: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()
    per_engine_summary: dict[str, Any] = {}
    all_rows: list[dict[str, Any]] = []
    total_unique = 0
    total_executions = 0

    for eng, py_exe, script in engines:
        cap1 = args.output / "normalized_captures" / f"{eng}_run1.json"
        raw1 = args.output / "raw_native" / f"{eng}_raw_run1.json"
        cap2 = args.output / "normalized_captures" / f"{eng}_run2.json"
        raw2 = args.output / "raw_native" / f"{eng}_raw_run2.json"

        t1 = _run_collector(py_exe, script, cap1, raw1)
        t2 = _run_collector(py_exe, script, cap2, raw2)
        cap_sha1, cap_sha2 = _sha256_file(cap1), _sha256_file(cap2)
        raw_sha1, raw_sha2 = _sha256_file(raw1), _sha256_file(raw2)
        repeat_identical = cap_sha1 == cap_sha2

        cap_bytes = cap1.read_bytes()
        raw_data = json.loads(raw1.read_text(encoding="utf-8"))
        report = verify_capture(cap_bytes)

        eng_triage: Counter[str] = Counter()
        eng_status: Counter[str] = Counter()
        eng_geoms: set[str] = set()
        unexpected: list[dict[str, Any]] = []

        for sname, verdict in sorted(report["scenarios"].items()):
            rmeta = raw_data["raw_scenarios"][sname]
            tclass, tnote = _triage_scenario(eng, sname, verdict, rmeta)
            diag = classify_verdict(verdict)
            eng_triage[tclass] += 1
            eng_status[verdict["status"]] += 1
            triage_counts[tclass] += 1
            status_counts[verdict["status"]] += 1
            eng_geoms.add(rmeta["geometry"])
            row = {
                "engine": eng,
                "engine_version": report["source"]["version"],
                "scenario": sname,
                "geometry": rmeta["geometry"],
                "verdict_status": verdict["status"],
                "verdict_reason": verdict["reason"],
                "finding_count": len(verdict.get("findings") or []),
                "unavailable": verdict.get("unavailable", []),
                "coverage_count": len(verdict.get("coverage") or []),
                "diagnostic_ids": diag["diagnostic_ids"],
                "triage_class": tclass,
                "triage_note": tnote,
            }
            all_rows.append(row)
            if tclass in {"suspected_native_defect", "adapter_defect"}:
                unexpected.append(row)

        n_scen = len(report["scenarios"])
        total_unique += n_scen
        total_executions += n_scen * 2
        per_engine_summary[eng] = {
            "version": report["source"]["version"],
            "unique_scenarios": n_scen,
            "total_executions": n_scen * 2,
            "distinct_geometries": len(eng_geoms),
            "run1_elapsed_sec": t1,
            "run2_elapsed_sec": t2,
            "capture_sha256_run1": cap_sha1,
            "capture_sha256_run2": cap_sha2,
            "raw_sha256_run1": raw_sha1,
            "raw_sha256_run2": raw_sha2,
            "cross_process_capture_identical": repeat_identical,
            "verdict_distribution": dict(sorted(eng_status.items())),
            "triage_distribution": dict(sorted(eng_triage.items())),
            "unexpected_findings": unexpected,
        }
        print(
            f"{eng} {report['source']['version']}: {n_scen} unique ({n_scen * 2} execs), "
            f"repeat_identical={repeat_identical}, verdicts={dict(sorted(eng_status.items()))}, "
            f"triage={dict(sorted(eng_triage.items()))}"
        )
        if unexpected:
            for u in unexpected:
                print(
                    f"  [INVESTIGATE] {u['scenario']}: {u['verdict_status']} — {u['verdict_reason']} (findings={u['finding_count']})"
                )

    summary = {
        "campaign": "m45-native-adversarial-campaign",
        "total_unique_scenarios": total_unique,
        "total_native_executions": total_executions,
        "verdict_distribution": dict(sorted(status_counts.items())),
        "triage_distribution": dict(sorted(triage_counts.items())),
        "engines": per_engine_summary,
        "scenarios": all_rows,
    }
    raw_summary = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (args.output / "m45_campaign_summary.json").write_bytes(raw_summary)
    manifest = {
        "m45_campaign_summary.json": hashlib.sha256(raw_summary).hexdigest(),
        "total_unique_scenarios": total_unique,
        "total_native_executions": total_executions,
    }
    (args.output / "manifest.json").write_bytes(
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
