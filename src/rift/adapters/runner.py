"""Subprocess-isolated native collector execution and repeatability verification.

Preserves strict dependency isolation between `rift` core and simulator packages
by launching collectors in their own pinned Python interpreters and handing off
raw UTF-8 Capture v1 JSON bytes over stdout.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..conformance import CaptureReport, verify_capture


@dataclass(frozen=True)
class AdapterRunResult:
    """Auditable outcome of executing an isolated native collector subprocess."""

    engine: str
    python_executable: str
    command: tuple[str, ...]
    returncode: int
    elapsed_sec: float
    repeats: int
    repeatable_bytes: bool
    stdout_sha256: str
    stderr_text: str
    raw_capture: bytes
    report: CaptureReport | None


def run_isolated_collector(
    *,
    engine: str,
    python_executable: Path | str,
    module_or_script: list[str],
    cwd: Path,
    repeats: int = 1,
    timeout_sec: int = 120,
    extra_env: dict[str, str] | None = None,
) -> AdapterRunResult:
    """Invoke a native collector in an isolated subprocess and verify its output.

    If `repeats >= 2`, executes the collector `repeats` times in fresh isolated
    processes with `PYTHONHASHSEED=0` and checks byte-for-byte stdout equality.
    """
    if repeats < 1:
        raise ValueError("repeats must be >= 1")
    py = str(Path(python_executable).resolve())
    cmd = [py, *module_or_script]
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = "0"
    env["PYTHONIOENCODING"] = "utf-8"
    if extra_env:
        env.update(extra_env)

    outputs: list[bytes] = []
    stderrs: list[str] = []
    codes: list[int] = []
    t0 = time.perf_counter()

    for _ in range(repeats):
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            capture_output=True,
            check=False,
            timeout=timeout_sec,
        )
        outputs.append(proc.stdout)
        stderrs.append(proc.stderr.decode("utf-8", errors="replace"))
        codes.append(proc.returncode)

    elapsed = round(time.perf_counter() - t0, 4)
    first_bytes = outputs[0]
    first_sha = hashlib.sha256(first_bytes).hexdigest()
    all_ok = all(code == 0 for code in codes)
    repeatable = all_ok and all(out == first_bytes for out in outputs)
    report: CaptureReport | None = (
        verify_capture(first_bytes) if all_ok and first_bytes else None
    )

    return AdapterRunResult(
        engine=engine,
        python_executable=py,
        command=tuple(cmd),
        returncode=codes[0] if all_ok else next(c for c in codes if c != 0),
        elapsed_sec=elapsed,
        repeats=repeats,
        repeatable_bytes=repeatable,
        stdout_sha256=first_sha,
        stderr_text=stderrs[0],
        raw_capture=first_bytes,
        report=report,
    )


def summarize_adapter_result(res: AdapterRunResult) -> dict[str, Any]:
    """Return a compact JSON-serializable summary of an AdapterRunResult."""
    return {
        "engine": res.engine,
        "returncode": res.returncode,
        "elapsed_sec": res.elapsed_sec,
        "repeats": res.repeats,
        "repeatable_bytes": res.repeatable_bytes,
        "stdout_sha256": res.stdout_sha256,
        "overall_status": res.report["status"] if res.report else "ERROR",
        "scenarios": (
            {
                name: {
                    "status": v["status"],
                    "reason": v["reason"],
                    "finding_count": len(v.get("findings", [])),
                    "unavailable": v.get("unavailable", []),
                }
                for name, v in sorted(res.report["scenarios"].items())
            }
            if res.report
            else {}
        ),
    }
