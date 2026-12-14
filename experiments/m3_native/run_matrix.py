"""Execute M3.4 live adversarial native experiments, differential matrix, and live minimization.

All simulator packages run strictly in isolated pinned Python 3.12 subprocesses.
No live trading, no databases, no external network calls; synthetic fixtures only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rift.adapters.runner import run_isolated_collector, summarize_adapter_result
from rift.conformance.comparison import compare_captures
from rift.minimizer import minimize_native_commands


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_json(path: Path, obj: object) -> str:
    raw = (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return _sha256(raw)


def _run_hft_native_minimization(hft_python: Path) -> dict:
    """Minimize a noisy 4-order HftBacktest 2.4.4 scenario down to minimal native repro."""
    market_rows = [
        ["bid", 1000, 100.0, 10.0],
        ["ask", 1000, 100.5, 10.0],
        ["sell_trade", 3000, 100.0, 15.0],
        ["bid", 15000, 100.0, 10.0],
    ]
    # 3 distractor full-fill crossing orders + 1 buggy resting partial-cancel order + 3 checkpoints
    noisy_commands = [
        [1200, "buy", "10", 2, 100.5],  # distractor full fill
        [1500, "sell", "11", 2, 100.0],  # distractor flatten
        [1800, "checkpoint", "pre_bug"],
        [
            2000,
            "buy",
            "1",
            20,
            100.0,
        ],  # triggers #316 partial fill (5 filled, 15 leaves)
        [4000, "cancel", "1"],
        [5000, "checkpoint", "after_bug"],
        [6000, "buy", "12", 1, 100.5],  # post-bug distractor
        [8000, "checkpoint", "final"],
    ]
    fee_rates = {"10": "0.002", "11": "0.002", "1": "0.001", "12": "0.002"}

    def run_engine(cmds: list[list]) -> dict:
        payload = json.dumps(
            {
                "market_rows": market_rows,
                "commands": cmds,
                "fee_rates": fee_rates,
            }
        )
        env = dict(os.environ, PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8")
        out = subprocess.check_output(
            [
                str(hft_python.resolve()),
                "-m",
                "experiments.m3_native.probe_hftbacktest",
                "--case-json",
                payload,
            ],
            cwd=ROOT,
            env=env,
            timeout=60,
        )
        return json.loads(out.decode("utf-8"))

    return minimize_native_commands(
        noisy_commands,
        order_key_fn=lambda c: c[2] if c[1] != "checkpoint" else None,
        is_checkpoint_fn=lambda c: c[1] == "checkpoint",
        run_engine=run_engine,
        max_runs=32,
    )


def _run_differential_matrix(bt_python: Path, nt_python: Path, out: Path) -> dict:
    """Run expanded Backtrader vs NautilusTrader differential scenario matrix."""
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8")
    bt1 = subprocess.check_output(
        [str(bt_python.resolve()), "-m", "experiments.m2_02.adapters", "1"],
        cwd=ROOT,
        env=env,
        timeout=60,
    )
    bt2 = subprocess.check_output(
        [str(bt_python.resolve()), "-m", "experiments.m2_02.adapters", "2"],
        cwd=ROOT,
        env=env,
        timeout=60,
    )
    nt = subprocess.check_output(
        [str(nt_python.resolve()), "-m", "experiments.m2_02.nautilus"],
        cwd=ROOT,
        env=env,
        timeout=60,
    )
    (out / "diff_bt1.json").write_bytes(bt1)
    (out / "diff_bt2.json").write_bytes(bt2)
    (out / "diff_nt.json").write_bytes(nt)

    real_ds_sha = json.loads(bt1)["provenance"]["comparison"]["round_trip"][
        "input_sha256"
    ]

    # S3: missing policy
    s3_nt = json.loads(nt)
    s3_nt["provenance"]["comparison"]["round_trip"].pop("policy", None)
    s3_bytes = json.dumps(s3_nt, sort_keys=True, separators=(",", ":")).encode()

    # S5: spoofed input_sha256 contradicting settings.dataset_sha256
    s5_nt = json.loads(nt)
    s5_nt["provenance"]["comparison"]["round_trip"]["input_sha256"] = "0" * 64
    s5_bytes = json.dumps(s5_nt, sort_keys=True, separators=(",", ":")).encode()

    # S6: spoofed instrument in provenance contradicting run instrument
    s6_nt = json.loads(nt)
    s6_nt["provenance"]["comparison"]["round_trip"]["instrument"] = "SPOOFED-SYM"
    s6_bytes = json.dumps(s6_nt, sort_keys=True, separators=(",", ":")).encode()

    # S8: independent native side violation takes precedence
    s8_nt = json.loads(nt)
    s8_nt["runs"]["round_trip"]["records"][-1]["actual"]["position"] = "999"
    s8_bytes = json.dumps(s8_nt, sort_keys=True, separators=(",", ":")).encode()

    # S9: qualified self-comparison control (BT1 vs BT1 with manifest hash binding)
    matrix_cases = {
        "S1_bt1_vs_nt_model_contrast": compare_captures(
            bt1, nt, scenario="round_trip", expected_input_sha256=real_ds_sha
        ),
        "S2_bt2_vs_nt_fee_divergence": compare_captures(
            bt2, nt, scenario="round_trip", expected_input_sha256=real_ds_sha
        ),
        "S3_missing_policy": compare_captures(bt1, s3_bytes, scenario="round_trip"),
        "S5_spoofed_input_sha256_coherence": compare_captures(
            bt1, s5_bytes, scenario="round_trip"
        ),
        "S6_spoofed_provenance_instrument": compare_captures(
            bt1, s6_bytes, scenario="round_trip"
        ),
        "S7_wrong_expected_manifest_hash": compare_captures(
            bt1, nt, scenario="round_trip", expected_input_sha256="a" * 64
        ),
        "S8_side_violation_precedence": compare_captures(
            bt1, s8_bytes, scenario="round_trip"
        ),
        "S9_bt1_self_qualified_pass": compare_captures(
            bt1, bt1, scenario="round_trip", expected_input_sha256=real_ds_sha
        ),
        "S10_nt_self_qualified_pass": compare_captures(
            nt, nt, scenario="round_trip", expected_input_sha256=real_ds_sha
        ),
    }
    return {
        name: {
            "status": rep["status"],
            "reason": rep["reason"],
            "model_contrast": rep["model_contrast"],
            "difference_count": len(rep["differences"]),
            "left_status": rep["inputs"]["left"]["status"],
            "right_status": rep["inputs"]["right"]["status"],
        }
        for name, rep in matrix_cases.items()
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backtrader-python", required=True, type=Path)
    parser.add_argument("--nautilus-python", required=True, type=Path)
    parser.add_argument("--hft-python", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    probes = [
        (
            "backtrader",
            args.backtrader_python,
            ["-m", "experiments.m3_native.probe_backtrader"],
        ),
        (
            "nautilustrader",
            args.nautilus_python,
            ["-m", "experiments.m3_native.probe_nautilus"],
        ),
        (
            "hftbacktest",
            args.hft_python,
            ["-m", "experiments.m3_native.probe_hftbacktest"],
        ),
    ]

    probe_summaries = {}
    for engine, py_exe, mod_args in probes:
        res = run_isolated_collector(
            engine=engine,
            python_executable=py_exe,
            module_or_script=mod_args,
            cwd=ROOT,
            repeats=2,
            timeout_sec=120,
        )
        (args.output / f"raw_{engine}.json").write_bytes(res.raw_capture)
        if res.report is not None:
            _write_json(args.output / f"report_{engine}.json", res.report)
        summary = summarize_adapter_result(res)
        probe_summaries[engine] = summary
        print(
            f"[{engine}] rc={res.returncode} repeat={res.repeatable_bytes} "
            f"overall={summary['overall_status']} elapsed={res.elapsed_sec}s"
        )
        for sname, sinfo in summary["scenarios"].items():
            print(
                f"   - {sname}: {sinfo['status']} ({sinfo['reason']}) "
                f"findings={sinfo['finding_count']} unavail={sinfo['unavailable']}"
            )
        if res.returncode != 0:
            print(f"   STDERR: {res.stderr_text[:500]}")

    print("\n=== Live HftBacktest 2.4.4 Native Command Minimization ===")
    hft_min = _run_hft_native_minimization(args.hft_python)
    _write_json(args.output / "hft_native_minimization.json", hft_min)
    print(
        f"commands: {hft_min['original_command_count']} -> {hft_min['reduced_command_count']} "
        f"({hft_min['command_reduction_ratio']:.1%}), "
        f"records: {hft_min['original_record_count']} -> {hft_min['reduced_record_count']} "
        f"({hft_min['record_reduction_ratio']:.1%}), "
        f"engine_runs={hft_min['engine_executions']}, reduced_cmds={hft_min['reduced_commands']}"
    )

    print("\n=== Expanded Differential Conformance Matrix ===")
    diff_matrix = _run_differential_matrix(
        args.backtrader_python, args.nautilus_python, args.output
    )
    _write_json(args.output / "differential_matrix.json", diff_matrix)
    for cname, cinfo in diff_matrix.items():
        print(
            f"   - {cname}: {cinfo['status']} (contrast={cinfo['model_contrast']}, "
            f"diffs={cinfo['difference_count']}) — {cinfo['reason']}"
        )

    master = {
        "probes": probe_summaries,
        "hft_native_minimization": {
            k: v for k, v in hft_min.items() if k != "reduced_run"
        },
        "differential_matrix": diff_matrix,
    }
    _write_json(args.output / "summary.json", master)
    manifest = {
        "outputs": {
            p.name: _sha256(p.read_bytes())
            for p in sorted(args.output.iterdir())
            if p.is_file() and p.name != "manifest.json"
        }
    }
    _write_json(args.output / "manifest.json", manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
