"""Reproducible local verification campaign runner (Track G, M3.5).

Pure stdlib implementation supporting:
- Declarative JSON campaign configurations (`schema_version: 1`)
- Deterministic seeds and scenario cohorts (`generated_clean`, `generated_mutated`,
  `generated_metamorphic`, `capture_file`, `differential_pair`)
- Adapter capability filtering (`rift.adapters.manifest`)
- Bounded local parallelism and per-task timeout tracking
- Incremental `checkpoint.jsonl` resume support
- Content-addressed SHA-256 artifact deduplication
- Canonical `summary.json`, `summary.txt`, `summary.md`, and `manifest.json` outputs
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import subprocess
import time
import tracemalloc
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from typing import Any

from .adapters.manifest import export_capability_matrix, filter_engines_by_capability
from .conformance import verify_capture, verify_run
from .conformance.comparison import compare_captures
from .conformance.report import serialize
from .minimizer import minimize_run
from .mutations import MUTATION_BY_ID, MUTATION_REGISTRY
from .scenarios import ScenarioConfig, generate_qualified_run

CAMPAIGN_SCHEMA_VERSION = 1


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git_head(cwd: Path) -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return out.decode("ascii").strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _store_dedup_artifact(store_dir: Path, payload: bytes) -> tuple[str, bool]:
    """Store bytes content-addressed by SHA-256; return (digest, was_new)."""
    digest = _sha256(payload)
    sub = store_dir / digest[:2]
    target = sub / f"{digest}.json"
    if target.exists():
        return digest, False
    sub.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return digest, True


def _apply_metamorphic(run: dict[str, Any], relation: str) -> dict[str, Any]:
    out = deepcopy(run)
    if relation == "affine_time":
        for rec in out["records"]:
            rec["ts_ns"] = rec["ts_ns"] * 2 + 500
            if "event_ns" in rec:
                rec["event_ns"] = rec["event_ns"] * 2 + 500
        return out
    if relation == "qty_fee_scale":
        k = Fraction(3, 2)
        for rec in out["records"]:
            if rec["kind"] in {"submit", "fill"}:
                rec["qty"] = str(Fraction(rec["qty"]) * k)
            if rec["kind"] == "fill":
                rec["fee"] = str(Fraction(rec["fee"]) * k)
            if rec["kind"] == "checkpoint":
                a = rec["actual"]
                for f in (
                    "position",
                    "gross_flow",
                    "fees",
                    "realized_gross",
                    "realized_net",
                ):
                    a[f] = str(Fraction(a[f]) * k)
                for o in a["orders"].values():
                    o["executed"] = str(Fraction(o["executed"]) * k)
        return out
    if relation == "sign_reflection":
        for rec in out["records"]:
            if rec["kind"] in {"submit", "fill"}:
                rec["side"] = -rec["side"]
            elif rec["kind"] == "checkpoint":
                a = rec["actual"]
                fees = Fraction(a["fees"])
                rg = -Fraction(a["realized_gross"])
                a["position"] = str(-Fraction(a["position"]))
                a["gross_flow"] = str(-Fraction(a["gross_flow"]))
                a["realized_gross"] = str(rg)
                a["realized_net"] = str(rg - fees)
        return out
    raise ValueError(f"Unknown metamorphic relation: {relation!r}")


def _build_tasks(config: dict[str, Any], base_dir: Path) -> list[dict[str, Any]]:
    """Expand declarative campaign JSON cohorts into deterministic unit tasks."""
    tasks: list[dict[str, Any]] = []
    for cohort in config.get("cohorts", []):
        cname = cohort["name"]
        ctype = cohort["type"]
        if ctype == "generated_clean":
            start = int(cohort["seed_start"])
            count = int(cohort["count"])
            for i in range(count):
                seed = start + i
                tasks.append(
                    {
                        "task_id": f"{cname}:seed_{seed}",
                        "cohort": cname,
                        "type": ctype,
                        "seed": seed,
                        "expected_status": "PASS",
                        "scenario_config": cohort.get("scenario_config", {}),
                    }
                )
        elif ctype == "generated_mutated":
            start = int(cohort["seed_start"])
            count = int(cohort["count"])
            mut_ids = cohort.get("mutation_ids") or [
                m.mutation_id for m in MUTATION_REGISTRY
            ]
            for i in range(count):
                seed = start + i
                mid = mut_ids[i % len(mut_ids)]
                tasks.append(
                    {
                        "task_id": f"{cname}:seed_{seed}:{mid}",
                        "cohort": cname,
                        "type": ctype,
                        "seed": seed,
                        "mutation_id": mid,
                        "expected_status": MUTATION_BY_ID[mid].expected_verdict,
                        "scenario_config": cohort.get("scenario_config", {}),
                        "minimize": bool(cohort.get("minimize", False)),
                    }
                )
        elif ctype == "generated_metamorphic":
            start = int(cohort["seed_start"])
            count = int(cohort["count"])
            relations = cohort.get("relations") or [
                "affine_time",
                "qty_fee_scale",
                "sign_reflection",
            ]
            for i in range(count):
                seed = start + i
                rel = relations[i % len(relations)]
                tasks.append(
                    {
                        "task_id": f"{cname}:seed_{seed}:{rel}",
                        "cohort": cname,
                        "type": ctype,
                        "seed": seed,
                        "relation": rel,
                        "expected_status": "PASS",
                        "scenario_config": cohort.get("scenario_config", {}),
                    }
                )
        elif ctype == "capture_file":
            path = (base_dir / cohort["path"]).resolve()
            scenarios = cohort.get("expected_scenarios", {})
            for sname, expected in sorted(scenarios.items()):
                tasks.append(
                    {
                        "task_id": f"{cname}:{sname}",
                        "cohort": cname,
                        "type": ctype,
                        "path": str(path),
                        "scenario": sname,
                        "expected_status": expected,
                        "minimize": bool(cohort.get("minimize", False)),
                    }
                )
        elif ctype == "differential_pair":
            left = (base_dir / cohort["left"]).resolve()
            right = (base_dir / cohort["right"]).resolve()
            tasks.append(
                {
                    "task_id": f"{cname}:{cohort['scenario']}",
                    "cohort": cname,
                    "type": ctype,
                    "left": str(left),
                    "right": str(right),
                    "scenario": cohort["scenario"],
                    "expected_status": cohort["expected_status"],
                    "expected_input_sha256": cohort.get("expected_input_sha256"),
                }
            )
        else:
            raise ValueError(f"Unsupported cohort type: {ctype!r}")
    return tasks


def _execute_task(task: dict[str, Any], store_dir: Path | None) -> dict[str, Any]:
    t0 = time.perf_counter()
    ttype = task["type"]
    artifact_sha: str | None = None
    dedup_hit = False
    reduction_ratio: float | None = None

    if ttype == "generated_clean":
        cfg = ScenarioConfig(**task.get("scenario_config", {}))
        run = generate_qualified_run(task["seed"], cfg)
        verdict = verify_run(run)
        observed = verdict["status"]
        matched = observed == task["expected_status"]
        extra: dict[str, Any] = {"record_count": len(run["records"])}
    elif ttype == "generated_mutated":
        cfg = ScenarioConfig(**task.get("scenario_config", {}))
        spec = MUTATION_BY_ID[task["mutation_id"]]
        # Advance seed deterministically if preconditions do not hold on initial seed
        mutated = None
        used_seed = task["seed"]
        for offset in range(40):
            base = generate_qualified_run(task["seed"] + offset * 1009, cfg)
            mutated = spec.apply(base)
            if mutated is not None:
                used_seed = task["seed"] + offset * 1009
                break
        if mutated is None:
            return {
                "task_id": task["task_id"],
                "cohort": task["cohort"],
                "type": ttype,
                "mutation_id": task["mutation_id"],
                "expected_status": task["expected_status"],
                "observed_status": "SKIPPED_PRECONDITION",
                "matched": False,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
            }
        verdict = verify_run(mutated)
        observed = verdict["status"]
        matched = observed == task["expected_status"]
        extra = {
            "mutation_id": task["mutation_id"],
            "mutation_family": spec.family,
            "used_seed": used_seed,
            "record_count": len(mutated["records"]),
        }
        if task.get("minimize") and observed == "FAIL":
            mres = minimize_run(mutated, max_evals=500)
            reduction_ratio = mres["reduction_ratio"]
            extra["minimized"] = mres["minimized"]
            extra["reduced_record_count"] = mres["reduced_record_count"]
    elif ttype == "generated_metamorphic":
        cfg = ScenarioConfig(**task.get("scenario_config", {}))
        base = generate_qualified_run(task["seed"], cfg)
        trans = _apply_metamorphic(base, task["relation"])
        verdict = verify_run(trans)
        observed = verdict["status"]
        matched = observed == "PASS"
        extra = {"relation": task["relation"], "record_count": len(trans["records"])}
    elif ttype == "capture_file":
        raw = Path(task["path"]).read_bytes()
        rep = verify_capture(raw, scenario=task["scenario"])
        verdict = rep["scenarios"].get(task["scenario"], rep)
        observed = verdict["status"]
        matched = observed == task["expected_status"]
        if store_dir is not None:
            artifact_sha, was_new = _store_dedup_artifact(store_dir, serialize(verdict))
            dedup_hit = not was_new
        extra = {"scenario": task["scenario"], "trace_sha256": rep["trace_sha256"]}
    elif ttype == "differential_pair":
        left_raw = Path(task["left"]).read_bytes()
        right_raw = Path(task["right"]).read_bytes()
        rep = compare_captures(
            left_raw,
            right_raw,
            scenario=task["scenario"],
            expected_input_sha256=task.get("expected_input_sha256"),
        )
        observed = rep["status"]
        matched = observed == task["expected_status"]
        if store_dir is not None:
            artifact_sha, was_new = _store_dedup_artifact(store_dir, serialize(rep))
            dedup_hit = not was_new
        extra = {
            "scenario": task["scenario"],
            "model_contrast": rep["model_contrast"],
            "difference_count": len(rep["differences"]),
        }
    else:
        raise ValueError(f"Unknown task type: {ttype!r}")

    out: dict[str, Any] = {
        "task_id": task["task_id"],
        "cohort": task["cohort"],
        "type": ttype,
        "expected_status": task["expected_status"],
        "observed_status": observed,
        "matched": matched,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
        **extra,
    }
    if artifact_sha is not None:
        out["artifact_sha256"] = artifact_sha
        out["dedup_hit"] = dedup_hit
    if reduction_ratio is not None:
        out["reduction_ratio"] = reduction_ratio
    return out


def run_campaign(
    config_path: Path,
    output_dir: Path,
    *,
    workers: int = 1,
    resume: bool = False,
) -> dict[str, Any]:
    """Execute a declarative campaign configuration and write reproducible outputs."""
    config_bytes = config_path.read_bytes()
    config_sha = _sha256(config_bytes)
    config = json.loads(config_bytes.decode("utf-8"))
    if config.get("schema_version") != CAMPAIGN_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported campaign schema_version: {config.get('schema_version')!r}"
        )

    if output_dir.exists() and not resume:
        raise FileExistsError(
            f"Output directory already exists (pass --resume to continue): {output_dir}"
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    store_dir = output_dir / "artifacts"
    checkpoint_path = output_dir / "checkpoint.jsonl"

    completed_by_id: dict[str, dict[str, Any]] = {}
    if resume and checkpoint_path.exists():
        for line in checkpoint_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                entry = json.loads(line)
                completed_by_id[entry["task_id"]] = entry

    base_dir = config_path.resolve().parent
    all_tasks = _build_tasks(config, base_dir)
    pending = [t for t in all_tasks if t["task_id"] not in completed_by_id]

    cap_filter = config.get("adapter_capability_filter")
    eligible_engines = (
        filter_engines_by_capability(
            required_checkpoint_fields=set(
                cap_filter.get("required_checkpoint_fields", [])
            ),
            requires_partial_fills=bool(
                cap_filter.get("requires_partial_fills", False)
            ),
            requires_reversals=bool(cap_filter.get("requires_reversals", False)),
            requires_short_selling=bool(
                cap_filter.get("requires_short_selling", False)
            ),
            requires_post_only_reject=bool(
                cap_filter.get("requires_post_only_reject", False)
            ),
        )
        if isinstance(cap_filter, dict)
        else sorted(export_capability_matrix()["engines"])
    )

    tracemalloc.start()
    t0 = time.perf_counter()
    new_results: list[dict[str, Any]] = []
    bounded_workers = max(1, min(workers, 4))

    if bounded_workers == 1:
        for task in pending:
            res = _execute_task(task, store_dir)
            new_results.append(res)
            with checkpoint_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(res, sort_keys=True) + "\n")
    else:
        with ThreadPoolExecutor(max_workers=bounded_workers) as pool:
            futures = {
                pool.submit(_execute_task, task, store_dir): task for task in pending
            }
            for fut in as_completed(futures):
                res = fut.result()
                new_results.append(res)
                with checkpoint_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(res, sort_keys=True) + "\n")

    elapsed_sec = round(time.perf_counter() - t0, 4)
    _, peak_mem_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    for res in new_results:
        completed_by_id[res["task_id"]] = res

    ordered_results = [completed_by_id[t["task_id"]] for t in all_tasks]
    failures = [r for r in ordered_results if not r["matched"]]

    cohort_stats: dict[str, dict[str, Any]] = {}
    verdict_counts: Counter[str] = Counter()
    incorrect_conclusive = 0
    reduction_ratios: list[float] = []

    for r in ordered_results:
        verdict_counts[r["observed_status"]] += 1
        cs = cohort_stats.setdefault(
            r["cohort"],
            {
                "type": r["type"],
                "executed": 0,
                "matched": 0,
                "mismatched": 0,
                "observed_verdicts": Counter(),
            },
        )
        cs["executed"] += 1
        if r["matched"]:
            cs["matched"] += 1
        else:
            cs["mismatched"] += 1
            if r["observed_status"] in {"PASS", "FAIL"}:
                incorrect_conclusive += 1
        cs["observed_verdicts"][r["observed_status"]] += 1
        if "reduction_ratio" in r:
            reduction_ratios.append(float(r["reduction_ratio"]))

    for cs in cohort_stats.values():
        cs["observed_verdicts"] = dict(sorted(cs["observed_verdicts"].items()))

    failures_bytes = "".join(
        json.dumps(f, sort_keys=True) + "\n" for f in failures
    ).encode("utf-8")
    failures_log = output_dir / "failures.jsonl"
    failures_log.write_bytes(failures_bytes)

    summary: dict[str, Any] = {
        "schema_version": CAMPAIGN_SCHEMA_VERSION,
        "tool_version": importlib.metadata.version("rift-bench"),
        "campaign_name": config["name"],
        "seed_namespace": config.get("seed_namespace", "unspecified"),
        "config_sha256": config_sha,
        "git_commit": _git_head(Path.cwd()),
        "python_version": platform.python_version(),
        "system": platform.system(),
        "eligible_engines": eligible_engines,
        "total_tasks": len(ordered_results),
        "resumed_tasks": len(all_tasks) - len(pending),
        "executed_this_run": len(pending),
        "matched_count": len(ordered_results) - len(failures),
        "failure_count": len(failures),
        "incorrect_conclusive_verdicts": incorrect_conclusive,
        "verdict_distribution": dict(sorted(verdict_counts.items())),
        "cohorts": cohort_stats,
        "counterexample_reduction": {
            "count": len(reduction_ratios),
            "mean_ratio": (
                round(sum(reduction_ratios) / len(reduction_ratios), 6)
                if reduction_ratios
                else None
            ),
            "min_ratio": min(reduction_ratios) if reduction_ratios else None,
            "max_ratio": max(reduction_ratios) if reduction_ratios else None,
        },
        "runtime_metrics": {
            "elapsed_sec": elapsed_sec,
            "peak_traced_memory_mib": round(peak_mem_bytes / (1024 * 1024), 3),
            "workers": bounded_workers,
        },
        "reproduction_command": (
            f"rift campaign --config {config_path.name} --output <fresh-output-dir>"
        ),
        "limitations": [
            "Synthetic cohort results measure verifier behavior under controlled contracts, not live market execution.",
            "Peak memory reflects Python tracemalloc allocations inside the campaign process.",
        ],
    }

    summary_json_bytes = serialize(summary)
    summary_txt_bytes = format_report(summary, fmt="text").encode("utf-8")
    summary_md_bytes = format_report(summary, fmt="markdown").encode("utf-8")
    (output_dir / "summary.json").write_bytes(summary_json_bytes)
    (output_dir / "summary.txt").write_bytes(summary_txt_bytes)
    (output_dir / "summary.md").write_bytes(summary_md_bytes)

    manifest = {
        "schema_version": CAMPAIGN_SCHEMA_VERSION,
        "tool_version": summary["tool_version"],
        "campaign_name": summary["campaign_name"],
        "git_commit": summary["git_commit"],
        "python_version": summary["python_version"],
        "config_sha256": config_sha,
        "outputs": {
            "summary.json": _sha256(summary_json_bytes),
            "summary.txt": _sha256(summary_txt_bytes),
            "summary.md": _sha256(summary_md_bytes),
            "failures.jsonl": _sha256(failures_bytes),
        },
    }
    (output_dir / "manifest.json").write_bytes(serialize(manifest))
    return summary


def format_report(data: dict[str, Any], *, fmt: str = "text") -> str:
    """Format a campaign summary, verify report, or comparison report deterministically."""
    if "campaign_name" in data:
        if fmt == "markdown":
            lines = [
                f"# RIFT-Bench Campaign Report: `{data['campaign_name']}`",
                "",
                f"- **Tool version:** `{data['tool_version']}`",
                f"- **Python:** `{data['python_version']}` (`{data['system']}`)",
                f"- **Seed namespace:** `{data['seed_namespace']}`",
                f"- **Config SHA-256:** `{data['config_sha256']}`",
                f"- **Total tasks:** {data['total_tasks']} (matched: {data['matched_count']}, failures: {data['failure_count']}, incorrect conclusive: {data['incorrect_conclusive_verdicts']})",
                f"- **Eligible engines:** `{', '.join(data['eligible_engines'])}`",
                f"- **Runtime:** {data['runtime_metrics']['elapsed_sec']}s | **Peak memory:** {data['runtime_metrics']['peak_traced_memory_mib']} MiB",
                "",
                "## Cohort Breakdown",
                "",
                "| Cohort | Type | Executed | Matched | Mismatched | Observed Verdicts |",
                "| --- | --- | ---: | ---: | ---: | --- |",
            ]
            for name, cs in sorted(data["cohorts"].items()):
                verdicts_str = ", ".join(
                    f"{k}={v}" for k, v in cs["observed_verdicts"].items()
                )
                lines.append(
                    f"| `{name}` | `{cs['type']}` | {cs['executed']} | {cs['matched']} | {cs['mismatched']} | {verdicts_str} |"
                )
            lines.append("")
            return "\n".join(lines)

        lines = [
            f"RIFT-Bench Campaign {data['campaign_name']} (tool {data['tool_version']})",
            f"Seed namespace: {data['seed_namespace']} | Config SHA-256: {data['config_sha256']}",
            (
                f"Tasks: {data['matched_count']}/{data['total_tasks']} matched "
                f"(failures={data['failure_count']}, incorrect_conclusive={data['incorrect_conclusive_verdicts']})"
            ),
            f"Verdicts: {data['verdict_distribution']}",
            f"Runtime: {data['runtime_metrics']['elapsed_sec']}s | Peak traced memory: {data['runtime_metrics']['peak_traced_memory_mib']} MiB",
        ]
        for name, cs in sorted(data["cohorts"].items()):
            lines.append(
                f"  - {name} ({cs['type']}): {cs['matched']}/{cs['executed']} matched {cs['observed_verdicts']}"
            )
        return "\n".join(lines) + "\n"

    # Generic fallback for verify / compare JSON reports
    if fmt == "markdown":
        return (
            f"# RIFT-Bench Report (`{data.get('status', 'UNKNOWN')}`)\n\n"
            f"- **Reason:** {data.get('reason', '')}\n"
            f"- **Tool version:** `{data.get('tool_version', '')}`\n"
        )
    return (
        f"RIFT-Bench Report: {data.get('status', 'UNKNOWN')}\n"
        f"Reason: {data.get('reason', '')}\n"
    )
