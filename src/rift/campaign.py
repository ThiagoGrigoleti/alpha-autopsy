"""Reproducible, crash-consistent local verification campaign runner (M3.5 / M4.1).

Pure stdlib implementation providing:
- Declarative JSON campaign configurations (`schema_version: 1`)
- Strong semantic task identity (`task_fingerprint`) bound to canonical task specs,
  input artifact SHA-256 digests, verifier/generator/mutation/minimizer source digests,
  and Python interpreter identity (never trusting package version strings alone)
- Strict separation between semantic task identity and operational run identity
- Atomic file writes (`tmp` + `flush` + `fsync` + `os.replace`) and atomic content-addressed
  SHA-256 artifact deduplication safe under concurrent workers
- Crash-consistent `checkpoint.jsonl` with per-record SHA-256 integrity checksums,
  safe trailing-truncation recovery, duplicate detection, and stale-checkpoint rejection
- Strict optional seed-partition bounds (`seed_end`, `enforce_disjoint_seeds`)
- Bounded sliding-window worker scheduling, enforced per-task timeouts, and explicit
  operational `ERROR`/`TIMEOUT` outcomes with accurate denominators
- Relational metamorphic verification across all 7 formal relations
- Independent post-hoc artifact integrity verifier (`verify_campaign_artifacts`)
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import subprocess
import threading
import time
import tracemalloc
import uuid
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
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
from .scenarios import ScenarioConfig, generate_qualified_run, scenario_sha256

CAMPAIGN_SCHEMA_VERSION = 1
CHECKPOINT_FORMAT_VERSION = 2

METAMORPHIC_RELATIONS: tuple[str, ...] = (
    "affine_time",
    "qty_fee_scale",
    "sign_reflection",
    "fill_splitting",
    "fee_repartition",
    "multiplier_fee_scale",
    "rejected_order_insert",
)

_OPERATIONAL_RESULT_KEYS = frozenset(
    {"elapsed_ms", "dedup_hit", "record_sha256", "run_id"}
)


class CampaignIntegrityError(ValueError):
    """Raised when campaign configuration, checkpoints, or artifacts fail integrity checks."""


class CampaignResumeError(CampaignIntegrityError):
    """Raised when resuming a campaign would reuse stale or incompatible checkpoint state."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_json_bytes(obj: Any) -> bytes:
    return (
        json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    ).encode("utf-8")


def _canonical_sha256(obj: Any) -> str:
    return _sha256(_canonical_json_bytes(obj))


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write bytes atomically using sibling temp file + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    nonce = f"{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:12]}"
    tmp_path = path.parent / f".{path.name}.tmp.{nonce}"
    try:
        with tmp_path.open("wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def _git_metadata(cwd: Path) -> tuple[str | None, bool | None]:
    """Return (git_head_sha, git_dirty) for the package source directory."""
    try:
        head = (
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                cwd=cwd,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
            .decode("ascii")
            .strip()
        )
        status = subprocess.check_output(
            ["git", "status", "--porcelain"],
            cwd=cwd,
            stderr=subprocess.DEVNULL,
            timeout=5,
        ).decode("utf-8", errors="replace")
        return head, bool(status.strip())
    except (OSError, subprocess.SubprocessError):
        return None, None


def _hash_source_files(root: Path, rel_paths: list[str]) -> str:
    hasher = hashlib.sha256()
    for rel in sorted(rel_paths):
        full = root / rel
        if full.is_file():
            hasher.update(rel.encode("utf-8"))
            hasher.update(b"\x00")
            hasher.update(full.read_bytes())
            hasher.update(b"\x00")
    return hasher.hexdigest()


def compute_code_identity() -> dict[str, Any]:
    """Compute source-level cryptographic identity of the installed rift package.

    Binds task and campaign validity to actual Python source bytes rather than
    relying solely on mutable package version metadata.
    """
    pkg_root = Path(__file__).resolve().parent
    conformance_files = [
        p.relative_to(pkg_root).as_posix()
        for p in sorted((pkg_root / "conformance").glob("*.py"))
    ]
    adapter_files = [
        p.relative_to(pkg_root).as_posix()
        for p in sorted((pkg_root / "adapters").glob("*.py"))
    ]
    all_py = [
        p.relative_to(pkg_root).as_posix()
        for p in sorted(pkg_root.rglob("*.py"))
        if "__pycache__" not in p.parts
    ]
    verifier_sha = _hash_source_files(pkg_root, conformance_files)
    scenarios_sha = _hash_source_files(pkg_root, ["scenarios.py"])
    mutations_sha = _hash_source_files(pkg_root, ["mutations.py"])
    minimizer_sha = _hash_source_files(pkg_root, ["minimizer.py"])
    campaign_sha = _hash_source_files(pkg_root, ["campaign.py"])
    adapters_sha = _hash_source_files(pkg_root, adapter_files)
    implementation_sha = _hash_source_files(pkg_root, all_py)
    git_commit, git_dirty = _git_metadata(pkg_root)

    return {
        "tool_version": importlib.metadata.version("rift-bench"),
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "platform_system": platform.system(),
        "platform_machine": platform.machine(),
        "implementation_sha256": implementation_sha,
        "verifier_sha256": verifier_sha,
        "scenarios_sha256": scenarios_sha,
        "mutations_sha256": mutations_sha,
        "minimizer_sha256": minimizer_sha,
        "campaign_sha256": campaign_sha,
        "adapters_sha256": adapters_sha,
        "git_commit": git_commit,
        "git_dirty": git_dirty,
    }


def _store_dedup_artifact(store_dir: Path, payload: bytes) -> tuple[str, bool]:
    """Store bytes content-addressed by SHA-256 atomically; return (digest, was_new)."""
    digest = _sha256(payload)
    sub = store_dir / digest[:2]
    target = sub / f"{digest}.json"
    if target.exists():
        existing_bytes = target.read_bytes()
        if _sha256(existing_bytes) != digest:
            raise CampaignIntegrityError(
                f"Corrupted deduplicated artifact detected at {target} "
                f"(expected SHA-256 {digest})"
            )
        return digest, False
    _atomic_write_bytes(target, payload)
    return digest, True


def _apply_metamorphic_with_meta(
    run: dict[str, Any], relation: str
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Apply one formal metamorphic relation and return (transformed_run, relation_meta).

    Returns `(None, meta)` if the relation's precondition is not satisfied on `run`.
    """
    out = deepcopy(run)
    if relation == "affine_time":
        scale, offset = 2, 500
        for rec in out["records"]:
            rec["ts_ns"] = rec["ts_ns"] * scale + offset
            if "event_ns" in rec:
                rec["event_ns"] = rec["event_ns"] * scale + offset
        return out, {"relation": relation, "scale": scale, "offset": offset}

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
        return out, {"relation": relation, "k": str(k)}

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
        return out, {"relation": relation}

    if relation == "fill_splitting":
        fill_indices = [i for i, r in enumerate(out["records"]) if r["kind"] == "fill"]
        if not fill_indices:
            return None, {"relation": relation, "precondition_failed": "no_fill"}
        idx = fill_indices[0]
        orig = out["records"].pop(idx)
        parts = 3
        part_qty = Fraction(orig["qty"]) / parts
        part_fee = Fraction(orig["fee"]) / parts
        inserted = [
            {
                **orig,
                "id": f"{orig['id']}__split_{p}",
                "qty": str(part_qty),
                "fee": str(part_fee),
            }
            for p in range(parts)
        ]
        out["records"][idx:idx] = inserted
        return out, {"relation": relation, "parts": parts}

    if relation == "fee_repartition":
        segment_fills: list[int] = []
        pair: tuple[int, int] | None = None
        for i, rec in enumerate(out["records"]):
            if rec["kind"] == "fill":
                segment_fills.append(i)
                if len(segment_fills) >= 2:
                    pair = (segment_fills[0], segment_fills[1])
                    break
            elif rec["kind"] == "checkpoint":
                segment_fills.clear()
        if pair is None:
            return None, {
                "relation": relation,
                "precondition_failed": "no_same_segment_fill_pair",
            }
        delta = Fraction(37, 100)
        i, j = pair
        out["records"][i]["fee"] = str(Fraction(out["records"][i]["fee"]) + delta)
        out["records"][j]["fee"] = str(Fraction(out["records"][j]["fee"]) - delta)
        return out, {"relation": relation, "delta": str(delta)}

    if relation == "multiplier_fee_scale":
        m = Fraction(7, 2)
        out["multiplier"] = str(Fraction(out["multiplier"]) * m)
        for rec in out["records"]:
            if rec["kind"] == "fill":
                rec["fee"] = str(Fraction(rec["fee"]) * m)
            elif rec["kind"] == "checkpoint":
                a = rec["actual"]
                for f in ("gross_flow", "fees", "realized_gross", "realized_net"):
                    a[f] = str(Fraction(a[f]) * m)
        return out, {"relation": relation, "m": str(m)}

    if relation == "rejected_order_insert":
        first_ts = out["records"][0]["ts_ns"]
        oid = "__mr_rejected__"
        out["records"][0:0] = [
            {
                "kind": "submit",
                "order": oid,
                "ts_ns": first_ts - 2,
                "side": 1,
                "qty": "5",
            },
            {
                "kind": "reject",
                "order": oid,
                "ts_ns": first_ts - 1,
            },
        ]
        for rec in out["records"]:
            if rec["kind"] == "checkpoint":
                rec["actual"]["orders"][oid] = {"state": "REJECTED", "executed": "0"}
        return out, {"relation": relation, "inserted_order": oid}

    raise ValueError(f"Unknown metamorphic relation: {relation!r}")


def _apply_metamorphic(run: dict[str, Any], relation: str) -> dict[str, Any]:
    """Apply one metamorphic relation (backward-compatible helper)."""
    out, _ = _apply_metamorphic_with_meta(run, relation)
    if out is None:
        raise ValueError(f"Precondition failed for metamorphic relation: {relation!r}")
    return out


def _verify_metamorphic_snapshots(
    base_verdict: dict[str, Any],
    trans_verdict: dict[str, Any],
    relation: str,
    meta: dict[str, Any],
) -> tuple[bool, str | None]:
    """Assert the exact mathematical relationship between base and transformed snapshots."""
    if base_verdict.get("status") != "PASS":
        return False, f"Base run did not PASS ({base_verdict.get('status')!r})"
    if trans_verdict.get("status") != "PASS":
        return False, f"Transformed run did not PASS ({trans_verdict.get('status')!r})"
    base_snaps = base_verdict.get("snapshots", [])
    trans_snaps = trans_verdict.get("snapshots", [])
    if len(base_snaps) != len(trans_snaps):
        return False, "Snapshot count mismatch"

    for sb, st in zip(base_snaps, trans_snaps, strict=True):
        if sb["checkpoint"] != st["checkpoint"]:
            return False, "Checkpoint ID mismatch"
        if relation in {"affine_time", "fill_splitting", "fee_repartition"}:
            if sb != st:
                return False, f"{relation}: snapshot diverged at {sb['checkpoint']}"
        elif relation == "qty_fee_scale":
            k = Fraction(meta["k"])
            for f in (
                "position",
                "gross_flow",
                "fees",
                "realized_gross",
                "realized_net",
            ):
                if Fraction(st[f]) != Fraction(sb[f]) * k:
                    return False, f"qty_fee_scale: {f} failed linear scaling"
            if set(sb["orders"]) != set(st["orders"]):
                return False, "qty_fee_scale: order keys diverged"
            for oid, info in sb["orders"].items():
                if st["orders"][oid]["state"] != info["state"]:
                    return False, f"qty_fee_scale: state changed for {oid}"
                if (
                    Fraction(st["orders"][oid]["executed"])
                    != Fraction(info["executed"]) * k
                ):
                    return False, f"qty_fee_scale: executed scaling failed for {oid}"
        elif relation == "sign_reflection":
            if Fraction(st["position"]) != -Fraction(sb["position"]):
                return False, "sign_reflection: position not negated"
            if Fraction(st["gross_flow"]) != -Fraction(sb["gross_flow"]):
                return False, "sign_reflection: gross_flow not negated"
            if Fraction(st["fees"]) != Fraction(sb["fees"]):
                return False, "sign_reflection: fees changed"
            if Fraction(st["realized_gross"]) != -Fraction(sb["realized_gross"]):
                return False, "sign_reflection: realized_gross not negated"
            expected_net = -Fraction(sb["realized_gross"]) - Fraction(sb["fees"])
            if Fraction(st["realized_net"]) != expected_net:
                return False, "sign_reflection: realized_net identity violated"
            if sb["orders"] != st["orders"]:
                return False, "sign_reflection: order map changed"
        elif relation == "multiplier_fee_scale":
            m = Fraction(meta["m"])
            if sb["position"] != st["position"] or sb["orders"] != st["orders"]:
                return False, "multiplier_fee_scale: position or orders changed"
            for f in ("gross_flow", "fees", "realized_gross", "realized_net"):
                if Fraction(st[f]) != Fraction(sb[f]) * m:
                    return False, f"multiplier_fee_scale: {f} failed scaling"
        elif relation == "rejected_order_insert":
            for f in (
                "position",
                "gross_flow",
                "fees",
                "realized_gross",
                "realized_net",
            ):
                if st[f] != sb[f]:
                    return False, f"rejected_order_insert: {f} changed"
            oid = meta["inserted_order"]
            expected_orders = {
                **sb["orders"],
                oid: {"state": "REJECTED", "executed": "0"},
            }
            if st["orders"] != expected_orders:
                return False, "rejected_order_insert: orders map mismatch"
    return True, None


def _compute_task_fingerprint(task: dict[str, Any], code_id: dict[str, Any]) -> str:
    """Compute a cryptographic semantic identity binding all inputs & code to a task."""
    ttype = task["type"]
    payload: dict[str, Any] = {
        "checkpoint_format": CHECKPOINT_FORMAT_VERSION,
        "task_id": task["task_id"],
        "cohort": task["cohort"],
        "type": ttype,
        "expected_status": task["expected_status"],
        "tool_version": code_id["tool_version"],
        "python_version": code_id["python_version"],
        "verifier_sha256": code_id["verifier_sha256"],
    }
    if ttype == "generated_clean":
        payload["seed"] = task["seed"]
        payload["scenario_config"] = task.get("scenario_config", {})
        payload["scenarios_sha256"] = code_id["scenarios_sha256"]
    elif ttype == "generated_mutated":
        spec = MUTATION_BY_ID[task["mutation_id"]]
        payload["seed"] = task["seed"]
        payload["seed_bound_max"] = task.get("seed_bound_max")
        payload["retry_stride"] = task.get("retry_stride", 1009)
        payload["max_retries"] = task.get("max_retries", 40)
        payload["mutation_id"] = task["mutation_id"]
        payload["mutation_expected_verdict"] = spec.expected_verdict
        payload["mutation_expected_invariant"] = spec.expected_invariant
        payload["scenario_config"] = task.get("scenario_config", {})
        payload["minimize"] = bool(task.get("minimize", False))
        payload["scenarios_sha256"] = code_id["scenarios_sha256"]
        payload["mutations_sha256"] = code_id["mutations_sha256"]
        if task.get("minimize"):
            payload["minimizer_sha256"] = code_id["minimizer_sha256"]
    elif ttype == "generated_metamorphic":
        payload["seed"] = task["seed"]
        payload["seed_bound_max"] = task.get("seed_bound_max")
        payload["retry_stride"] = task.get("retry_stride", 1009)
        payload["max_retries"] = task.get("max_retries", 20)
        payload["relation"] = task["relation"]
        payload["scenario_config"] = task.get("scenario_config", {})
        payload["scenarios_sha256"] = code_id["scenarios_sha256"]
        payload["campaign_sha256"] = code_id["campaign_sha256"]
    elif ttype == "capture_file":
        payload["scenario"] = task["scenario"]
        payload["input_sha256"] = task["input_sha256"]
        payload["minimize"] = bool(task.get("minimize", False))
        if task.get("minimize"):
            payload["minimizer_sha256"] = code_id["minimizer_sha256"]
    elif ttype == "differential_pair":
        payload["scenario"] = task["scenario"]
        payload["left_sha256"] = task["left_sha256"]
        payload["right_sha256"] = task["right_sha256"]
        payload["expected_input_sha256"] = task.get("expected_input_sha256")
    else:
        raise CampaignIntegrityError(f"Unsupported task type: {ttype!r}")
    return _canonical_sha256(payload)


def _checkpoint_record_sha256(entry: dict[str, Any]) -> str:
    body = {k: v for k, v in entry.items() if k != "record_sha256"}
    return _canonical_sha256(body)


def _semantic_result_projection(entry: dict[str, Any]) -> dict[str, Any]:
    """Strip purely operational timing/dedup fields for deterministic hashing."""
    return {k: v for k, v in entry.items() if k not in _OPERATIONAL_RESULT_KEYS}


def _build_tasks(
    config: dict[str, Any],
    base_dir: Path,
    code_id: dict[str, Any],
) -> list[dict[str, Any]]:
    """Expand declarative campaign JSON cohorts into validated, fingerprinted tasks."""
    tasks: list[dict[str, Any]] = []
    seen_task_ids: set[str] = set()
    enforce_disjoint = bool(config.get("enforce_disjoint_seeds", False))
    claimed_ranges: list[tuple[str, int, int]] = []
    file_digest_cache: dict[Path, str] = {}

    def _file_sha(path: Path) -> str:
        if path not in file_digest_cache:
            if not path.is_file():
                raise CampaignIntegrityError(f"Campaign input file not found: {path}")
            file_digest_cache[path] = _sha256(path.read_bytes())
        return file_digest_cache[path]

    def _register_seed_range(cname: str, start: int, end: int) -> None:
        if end < start:
            raise CampaignIntegrityError(
                f"Cohort {cname!r} has invalid seed bounds: start={start} > end={end}"
            )
        if enforce_disjoint:
            for prev_name, p_start, p_end in claimed_ranges:
                if not (end < p_start or start > p_end):
                    raise CampaignIntegrityError(
                        f"Overlapping seed ranges between cohorts {prev_name!r} "
                        f"[{p_start}..{p_end}] and {cname!r} [{start}..{end}]"
                    )
        claimed_ranges.append((cname, start, end))

    def _add_task(task: dict[str, Any]) -> None:
        tid = task["task_id"]
        if tid in seen_task_ids:
            raise CampaignIntegrityError(
                f"Duplicate task_id detected in campaign configuration: {tid!r}"
            )
        seen_task_ids.add(tid)
        task["task_fingerprint"] = _compute_task_fingerprint(task, code_id)
        tasks.append(task)

    for cohort in config.get("cohorts", []):
        cname = cohort["name"]
        ctype = cohort["type"]
        if ctype == "generated_clean":
            start = int(cohort["seed_start"])
            count = int(cohort["count"])
            seed_end = (
                int(cohort["seed_end"]) if "seed_end" in cohort else start + count - 1
            )
            if start + count - 1 > seed_end:
                raise CampaignIntegrityError(
                    f"Cohort {cname!r} count={count} exceeds seed_end={seed_end}"
                )
            _register_seed_range(cname, start, seed_end)
            for i in range(count):
                seed = start + i
                _add_task(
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
            seed_end = cohort.get("seed_end")
            if seed_end is not None:
                seed_end = int(seed_end)
                if start + count - 1 > seed_end:
                    raise CampaignIntegrityError(
                        f"Cohort {cname!r} base seeds exceed seed_end={seed_end}"
                    )
                _register_seed_range(cname, start, seed_end)
            else:
                _register_seed_range(cname, start, start + count - 1)
            mut_ids = cohort.get("mutation_ids") or [
                m.mutation_id for m in MUTATION_REGISTRY
            ]
            for mid in mut_ids:
                if mid not in MUTATION_BY_ID:
                    raise CampaignIntegrityError(
                        f"Cohort {cname!r} references unknown mutation_id: {mid!r}"
                    )
            if "retry_stride" in cohort:
                retry_stride = int(cohort["retry_stride"])
                if enforce_disjoint and retry_stride < count:
                    raise CampaignIntegrityError(
                        f"Cohort {cname!r} retry_stride={retry_stride} < count={count} "
                        "can cause within-cohort seed collisions under enforce_disjoint_seeds"
                    )
            else:
                retry_stride = max(1009, count) if enforce_disjoint else 1009
            max_retries = int(cohort.get("max_retries", 40))
            for i in range(count):
                seed = start + i
                mid = mut_ids[i % len(mut_ids)]
                _add_task(
                    {
                        "task_id": f"{cname}:seed_{seed}:{mid}",
                        "cohort": cname,
                        "type": ctype,
                        "seed": seed,
                        "seed_bound_max": seed_end,
                        "retry_stride": retry_stride,
                        "max_retries": max_retries,
                        "mutation_id": mid,
                        "expected_status": MUTATION_BY_ID[mid].expected_verdict,
                        "scenario_config": cohort.get("scenario_config", {}),
                        "minimize": bool(cohort.get("minimize", False)),
                    }
                )
        elif ctype == "generated_metamorphic":
            start = int(cohort["seed_start"])
            count = int(cohort["count"])
            seed_end = cohort.get("seed_end")
            if seed_end is not None:
                seed_end = int(seed_end)
                _register_seed_range(cname, start, seed_end)
            else:
                _register_seed_range(cname, start, start + count - 1)
            relations = cohort.get("relations") or [
                "affine_time",
                "qty_fee_scale",
                "sign_reflection",
            ]
            for rel in relations:
                if rel not in METAMORPHIC_RELATIONS:
                    raise CampaignIntegrityError(
                        f"Cohort {cname!r} references unknown metamorphic relation: {rel!r}"
                    )
            if "retry_stride" in cohort:
                retry_stride = int(cohort["retry_stride"])
                if enforce_disjoint and retry_stride < count:
                    raise CampaignIntegrityError(
                        f"Cohort {cname!r} retry_stride={retry_stride} < count={count} "
                        "can cause within-cohort seed collisions under enforce_disjoint_seeds"
                    )
            else:
                retry_stride = max(1009, count) if enforce_disjoint else 1009
            max_retries = int(cohort.get("max_retries", 20))
            for i in range(count):
                seed = start + i
                rel = relations[i % len(relations)]
                _add_task(
                    {
                        "task_id": f"{cname}:seed_{seed}:{rel}",
                        "cohort": cname,
                        "type": ctype,
                        "seed": seed,
                        "seed_bound_max": seed_end,
                        "retry_stride": retry_stride,
                        "max_retries": max_retries,
                        "relation": rel,
                        "expected_status": "PASS",
                        "scenario_config": cohort.get("scenario_config", {}),
                    }
                )
        elif ctype == "capture_file":
            path = (base_dir / cohort["path"]).resolve()
            input_sha = _file_sha(path)
            scenarios = cohort.get("expected_scenarios", {})
            for sname, expected in sorted(scenarios.items()):
                _add_task(
                    {
                        "task_id": f"{cname}:{sname}",
                        "cohort": cname,
                        "type": ctype,
                        "path": str(path),
                        "input_sha256": input_sha,
                        "scenario": sname,
                        "expected_status": expected,
                        "minimize": bool(cohort.get("minimize", False)),
                    }
                )
        elif ctype == "differential_pair":
            left = (base_dir / cohort["left"]).resolve()
            right = (base_dir / cohort["right"]).resolve()
            left_sha = _file_sha(left)
            right_sha = _file_sha(right)
            _add_task(
                {
                    "task_id": f"{cname}:{cohort['scenario']}",
                    "cohort": cname,
                    "type": ctype,
                    "left": str(left),
                    "right": str(right),
                    "left_sha256": left_sha,
                    "right_sha256": right_sha,
                    "scenario": cohort["scenario"],
                    "expected_status": cohort["expected_status"],
                    "expected_input_sha256": cohort.get("expected_input_sha256"),
                }
            )
        else:
            raise CampaignIntegrityError(f"Unsupported cohort type: {ctype!r}")
    return tasks


def _diagnostic_summary(verdict: dict[str, Any]) -> dict[str, Any]:
    findings = verdict.get("findings") or []
    rec = verdict.get("record")
    return {
        "reason": verdict.get("reason"),
        "finding_count": len(findings),
        "first_finding": (
            {
                "checkpoint": findings[0]["checkpoint"],
                "field": findings[0]["field"],
            }
            if findings
            else None
        ),
        "record_kind": rec.get("kind") if isinstance(rec, dict) else None,
        "record_order": rec.get("order") if isinstance(rec, dict) else None,
        "unavailable": verdict.get("unavailable", []),
    }


def _execute_task(
    task: dict[str, Any],
    store_dir: Path | None,
    *,
    task_timeout_sec: float | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    deadline = (t0 + task_timeout_sec) if task_timeout_sec is not None else None
    ttype = task["type"]
    artifact_sha: str | None = None
    dedup_hit = False
    reduction_ratio: float | None = None

    def _check_timeout() -> None:
        if deadline is not None and time.perf_counter() > deadline:
            raise TimeoutError(
                f"Task {task['task_id']!r} exceeded timeout of {task_timeout_sec}s"
            )

    try:
        _check_timeout()
        if ttype == "generated_clean":
            cfg = ScenarioConfig(**task.get("scenario_config", {}))
            run = generate_qualified_run(task["seed"], cfg)
            _check_timeout()
            verdict = verify_run(run)
            observed = verdict["status"]
            matched = observed == task["expected_status"]
            extra: dict[str, Any] = {
                "used_seed": task["seed"],
                "generated_input_sha256": scenario_sha256(run),
                "record_count": len(run["records"]),
                "diagnostic": _diagnostic_summary(verdict),
            }
        elif ttype == "generated_mutated":
            cfg = ScenarioConfig(**task.get("scenario_config", {}))
            spec = MUTATION_BY_ID[task["mutation_id"]]
            bound_max: int | None = task.get("seed_bound_max")
            stride = int(task.get("retry_stride", 1009))
            max_retries = int(task.get("max_retries", 40))

            mutated = None
            used_seed = task["seed"]
            attempts = 0
            for offset in range(max_retries):
                _check_timeout()
                cand_seed = task["seed"] + offset * stride
                if bound_max is not None and cand_seed > bound_max:
                    break
                attempts += 1
                base = generate_qualified_run(cand_seed, cfg)
                mutated = spec.apply(base)
                if mutated is not None:
                    used_seed = cand_seed
                    break
            if mutated is None:
                entry: dict[str, Any] = {
                    "task_id": task["task_id"],
                    "task_fingerprint": task["task_fingerprint"],
                    "cohort": task["cohort"],
                    "type": ttype,
                    "mutation_id": task["mutation_id"],
                    "expected_status": task["expected_status"],
                    "observed_status": "SKIPPED_PRECONDITION",
                    "matched": False,
                    "attempts": attempts,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
                }
                if run_id is not None:
                    entry["run_id"] = run_id
                entry["record_sha256"] = _checkpoint_record_sha256(entry)
                return entry
            _check_timeout()
            verdict = verify_run(mutated)
            observed = verdict["status"]
            matched = observed == task["expected_status"]
            extra = {
                "mutation_id": task["mutation_id"],
                "mutation_family": spec.family,
                "used_seed": used_seed,
                "generated_input_sha256": scenario_sha256(mutated),
                "record_count": len(mutated["records"]),
                "diagnostic": _diagnostic_summary(verdict),
            }
            if task.get("minimize") and observed == "FAIL":
                _check_timeout()
                mres = minimize_run(mutated, max_evals=500)
                reduction_ratio = mres["reduction_ratio"]
                extra["minimized"] = mres["minimized"]
                extra["reduced_record_count"] = mres["reduced_record_count"]
        elif ttype == "generated_metamorphic":
            cfg = ScenarioConfig(**task.get("scenario_config", {}))
            bound_max = task.get("seed_bound_max")
            rel = task["relation"]
            base = None
            trans = None
            rel_meta: dict[str, Any] = {}
            stride = int(task.get("retry_stride", 1009))
            max_retries = int(task.get("max_retries", 20))
            used_seed = task["seed"]
            for offset in range(max_retries):
                _check_timeout()
                cand_seed = task["seed"] + offset * stride
                if bound_max is not None and cand_seed > bound_max:
                    break
                cand_base = generate_qualified_run(cand_seed, cfg)
                cand_trans, rel_meta = _apply_metamorphic_with_meta(cand_base, rel)
                if cand_trans is not None:
                    base = cand_base
                    trans = cand_trans
                    used_seed = cand_seed
                    break
            if base is None or trans is None:
                entry = {
                    "task_id": task["task_id"],
                    "task_fingerprint": task["task_fingerprint"],
                    "cohort": task["cohort"],
                    "type": ttype,
                    "relation": rel,
                    "expected_status": "PASS",
                    "observed_status": "SKIPPED_PRECONDITION",
                    "matched": False,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
                }
                if run_id is not None:
                    entry["run_id"] = run_id
                entry["record_sha256"] = _checkpoint_record_sha256(entry)
                return entry
            _check_timeout()
            base_verdict = verify_run(base)
            trans_verdict = verify_run(trans)
            rel_ok, rel_err = _verify_metamorphic_snapshots(
                base_verdict, trans_verdict, rel, rel_meta
            )
            observed = trans_verdict["status"] if rel_ok else "FAIL"
            matched = rel_ok and observed == "PASS"
            extra = {
                "relation": rel,
                "used_seed": used_seed,
                "generated_input_sha256": scenario_sha256(trans),
                "record_count": len(trans["records"]),
                "relational_verified": rel_ok,
                "relational_error": rel_err,
                "diagnostic": _diagnostic_summary(trans_verdict),
            }
        elif ttype == "capture_file":
            raw = Path(task["path"]).read_bytes()
            actual_sha = _sha256(raw)
            if actual_sha != task["input_sha256"]:
                raise CampaignIntegrityError(
                    f"Input file {task['path']!r} changed during campaign execution"
                )
            _check_timeout()
            rep = verify_capture(raw, scenario=task["scenario"])
            verdict = rep["scenarios"].get(task["scenario"], rep)
            observed = verdict["status"]
            matched = observed == task["expected_status"]
            if store_dir is not None:
                artifact_sha, was_new = _store_dedup_artifact(
                    store_dir, serialize(verdict)
                )
                dedup_hit = not was_new
            extra = {
                "scenario": task["scenario"],
                "trace_sha256": rep["trace_sha256"],
                "diagnostic": _diagnostic_summary(verdict),
            }
        elif ttype == "differential_pair":
            left_raw = Path(task["left"]).read_bytes()
            right_raw = Path(task["right"]).read_bytes()
            if (
                _sha256(left_raw) != task["left_sha256"]
                or _sha256(right_raw) != task["right_sha256"]
            ):
                raise CampaignIntegrityError(
                    "Differential input file changed during campaign execution"
                )
            _check_timeout()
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
                "diagnostic": {"reason": rep.get("reason")},
            }
        else:
            raise CampaignIntegrityError(f"Unknown task type: {ttype!r}")

        _check_timeout()
        out: dict[str, Any] = {
            "task_id": task["task_id"],
            "task_fingerprint": task["task_fingerprint"],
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
        if run_id is not None:
            out["run_id"] = run_id
        out["record_sha256"] = _checkpoint_record_sha256(out)
        return out
    except TimeoutError as exc:
        out = {
            "task_id": task["task_id"],
            "task_fingerprint": task["task_fingerprint"],
            "cohort": task["cohort"],
            "type": ttype,
            "expected_status": task["expected_status"],
            "observed_status": "TIMEOUT",
            "matched": False,
            "operational_error": str(exc),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
        }
        if run_id is not None:
            out["run_id"] = run_id
        out["record_sha256"] = _checkpoint_record_sha256(out)
        return out
    except CampaignIntegrityError:
        raise
    except Exception as exc:  # noqa: BLE001 — explicit operational failure capture
        out = {
            "task_id": task["task_id"],
            "task_fingerprint": task["task_fingerprint"],
            "cohort": task["cohort"],
            "type": ttype,
            "expected_status": task["expected_status"],
            "observed_status": "ERROR",
            "matched": False,
            "operational_error": f"{type(exc).__name__}: {exc}",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
        }
        if run_id is not None:
            out["run_id"] = run_id
        out["record_sha256"] = _checkpoint_record_sha256(out)
        return out


def _load_and_validate_checkpoints(
    checkpoint_path: Path,
    tasks_by_id: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], int, int]:
    """Load checkpoint.jsonl with strict integrity, truncation recovery, and dedup checks.

    Returns `(completed_by_id, recovered_truncated_lines, deduplicated_identical_lines)`.
    """
    if not checkpoint_path.exists():
        return {}, 0, 0

    raw_bytes = checkpoint_path.read_bytes()
    if not raw_bytes:
        return {}, 0, 0

    lines = raw_bytes.decode("utf-8", errors="strict").splitlines()
    completed: dict[str, dict[str, Any]] = {}
    valid_lines: list[str] = []
    recovered_truncated = 0
    dedup_identical = 0

    for idx, line in enumerate(lines):
        if not line.strip():
            continue
        is_last = idx == len(lines) - 1
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as exc:
            if is_last:
                recovered_truncated += 1
                break
            raise CampaignIntegrityError(
                f"Corrupted non-final JSONL record at line {idx + 1} in "
                f"{checkpoint_path}: {exc}"
            ) from exc

        if not isinstance(entry, dict) or "task_id" not in entry:
            if is_last:
                recovered_truncated += 1
                break
            raise CampaignIntegrityError(
                f"Malformed checkpoint entry at line {idx + 1} in {checkpoint_path}"
            )

        # Require per-record checksum & task_fingerprint (reject legacy unauthenticated checkpoints!)
        rec_sha = entry.get("record_sha256")
        if not isinstance(rec_sha, str) or _checkpoint_record_sha256(entry) != rec_sha:
            if is_last and not raw_bytes.endswith(b"\n"):
                recovered_truncated += 1
                break
            raise CampaignIntegrityError(
                f"Checkpoint integrity checksum mismatch at line {idx + 1} "
                f"(task_id={entry.get('task_id')!r})"
            )

        tid = entry["task_id"]
        if tid not in tasks_by_id:
            raise CampaignResumeError(
                f"Checkpoint contains task_id {tid!r} that is absent from current campaign config"
            )

        expected_fp = tasks_by_id[tid]["task_fingerprint"]
        recorded_fp = entry.get("task_fingerprint")
        if recorded_fp != expected_fp:
            raise CampaignResumeError(
                f"Stale or conflicting checkpoint for task {tid!r}: "
                f"recorded task_fingerprint={recorded_fp!r} != current {expected_fp!r}. "
                "Start a fresh output directory when config, inputs, or implementation change."
            )

        if tid in completed:
            prev_sem = _semantic_result_projection(completed[tid])
            curr_sem = _semantic_result_projection(entry)
            if prev_sem != curr_sem:
                raise CampaignIntegrityError(
                    f"Conflicting duplicate checkpoint records for task {tid!r}"
                )
            dedup_identical += 1
            continue

        completed[tid] = entry
        valid_lines.append(json.dumps(entry, sort_keys=True, separators=(",", ":")))

    if recovered_truncated > 0 or dedup_identical > 0:
        repaired = ("\n".join(valid_lines) + ("\n" if valid_lines else "")).encode(
            "utf-8"
        )
        _atomic_write_bytes(checkpoint_path, repaired)

    return completed, recovered_truncated, dedup_identical


def _append_checkpoint_record(checkpoint_path: Path, entry: dict[str, Any]) -> None:
    line = json.dumps(entry, sort_keys=True, separators=(",", ":")) + "\n"
    with checkpoint_path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())


def _validate_or_init_campaign_state(
    state_path: Path,
    *,
    campaign_name: str,
    config_sha: str,
    code_id: dict[str, Any],
    resume: bool,
    task_count: int,
) -> dict[str, Any]:
    campaign_fingerprint = _canonical_sha256(
        {
            "schema_version": CAMPAIGN_SCHEMA_VERSION,
            "checkpoint_format": CHECKPOINT_FORMAT_VERSION,
            "campaign_name": campaign_name,
            "config_sha256": config_sha,
            "implementation_sha256": code_id["implementation_sha256"],
            "python_version": code_id["python_version"],
            "tool_version": code_id["tool_version"],
        }
    )
    if resume and state_path.exists():
        try:
            prev = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CampaignIntegrityError(
                f"Corrupted campaign_state.json at {state_path}: {exc}"
            ) from exc
        checks = (
            ("config_sha256", config_sha),
            ("implementation_sha256", code_id["implementation_sha256"]),
            ("python_version", code_id["python_version"]),
            ("campaign_fingerprint", campaign_fingerprint),
        )
        for field, expected in checks:
            if prev.get(field) != expected:
                raise CampaignResumeError(
                    f"Cannot resume campaign: {field} changed "
                    f"(previous={prev.get(field)!r}, current={expected!r})"
                )
        return prev

    state = {
        "schema_version": CAMPAIGN_SCHEMA_VERSION,
        "checkpoint_format": CHECKPOINT_FORMAT_VERSION,
        "campaign_name": campaign_name,
        "campaign_fingerprint": campaign_fingerprint,
        "config_sha256": config_sha,
        "implementation_sha256": code_id["implementation_sha256"],
        "python_version": code_id["python_version"],
        "tool_version": code_id["tool_version"],
        "code_identity": code_id,
        "total_tasks": task_count,
        "runs": [],
    }
    _atomic_write_bytes(state_path, serialize(state))
    return state


def run_campaign(
    config_path: Path,
    output_dir: Path,
    *,
    workers: int = 1,
    resume: bool = False,
    task_timeout_sec: float | None = None,
) -> dict[str, Any]:
    """Execute a declarative campaign configuration and write crash-consistent outputs."""
    config_bytes = config_path.read_bytes()
    config_sha = _sha256(config_bytes)
    config = json.loads(config_bytes.decode("utf-8"))
    if config.get("schema_version") != CAMPAIGN_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported campaign schema_version: {config.get('schema_version')!r}"
        )

    effective_timeout = (
        task_timeout_sec
        if task_timeout_sec is not None
        else config.get("task_timeout_sec")
    )
    if effective_timeout is not None:
        effective_timeout = float(effective_timeout)
        if effective_timeout <= 0:
            raise ValueError("task_timeout_sec must be positive")

    if output_dir.exists() and not resume:
        raise FileExistsError(
            f"Output directory already exists (pass --resume to continue): {output_dir}"
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    store_dir = output_dir / "artifacts"
    checkpoint_path = output_dir / "checkpoint.jsonl"
    state_path = output_dir / "campaign_state.json"

    code_id = compute_code_identity()
    base_dir = config_path.resolve().parent
    all_tasks = _build_tasks(config, base_dir, code_id)
    tasks_by_id = {t["task_id"]: t for t in all_tasks}

    # If resuming without campaign_state.json but with an existing checkpoint.jsonl,
    # _load_and_validate_checkpoints will still strictly validate checksums & fingerprints.
    state = _validate_or_init_campaign_state(
        state_path,
        campaign_name=config["name"],
        config_sha=config_sha,
        code_id=code_id,
        resume=resume,
        task_count=len(all_tasks),
    )

    completed_by_id: dict[str, dict[str, Any]] = {}
    recovered_truncated = 0
    dedup_identical = 0
    if resume:
        completed_by_id, recovered_truncated, dedup_identical = (
            _load_and_validate_checkpoints(checkpoint_path, tasks_by_id)
        )

    pending = [t for t in all_tasks if t["task_id"] not in completed_by_id]
    run_id = f"run-{len(state['runs']) + 1:03d}"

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

    try:
        if bounded_workers == 1:
            for task in pending:
                res = _execute_task(
                    task,
                    store_dir,
                    task_timeout_sec=effective_timeout,
                    run_id=run_id,
                )
                new_results.append(res)
                _append_checkpoint_record(checkpoint_path, res)
        else:
            # Bounded sliding-window submission prevents unbounded memory growth on large campaigns
            max_in_flight = bounded_workers * 4
            pending_iter = iter(pending)
            in_flight: dict[Future[dict[str, Any]], tuple[dict[str, Any], float]] = {}

            with ThreadPoolExecutor(max_workers=bounded_workers) as pool:

                def _fill_window() -> None:
                    while len(in_flight) < max_in_flight:
                        nxt = next(pending_iter, None)
                        if nxt is None:
                            break
                        fut = pool.submit(
                            _execute_task,
                            nxt,
                            store_dir,
                            task_timeout_sec=effective_timeout,
                            run_id=run_id,
                        )
                        in_flight[fut] = (nxt, time.perf_counter())

                _fill_window()
                while in_flight:
                    poll_timeout = (
                        min(0.25, effective_timeout)
                        if effective_timeout is not None
                        else None
                    )
                    done, _ = wait(
                        in_flight.keys(),
                        timeout=poll_timeout,
                        return_when=FIRST_COMPLETED,
                    )
                    now = time.perf_counter()
                    if not done and effective_timeout is not None:
                        # Check for hard wall-clock timeouts on stuck workers
                        timed_out = [
                            fut
                            for fut, (_, start_ts) in in_flight.items()
                            if (now - start_ts) > effective_timeout
                        ]
                        for fut in timed_out:
                            task, start_ts = in_flight.pop(fut)
                            fut.cancel()
                            res = {
                                "task_id": task["task_id"],
                                "task_fingerprint": task["task_fingerprint"],
                                "cohort": task["cohort"],
                                "type": task["type"],
                                "expected_status": task["expected_status"],
                                "observed_status": "TIMEOUT",
                                "matched": False,
                                "operational_error": (
                                    f"Worker exceeded wall-clock timeout of {effective_timeout}s"
                                ),
                                "elapsed_ms": round((now - start_ts) * 1000, 3),
                                "run_id": run_id,
                            }
                            res["record_sha256"] = _checkpoint_record_sha256(res)
                            new_results.append(res)
                            _append_checkpoint_record(checkpoint_path, res)
                        _fill_window()
                        continue

                    for fut in done:
                        in_flight.pop(fut)
                        res = fut.result()
                        new_results.append(res)
                        _append_checkpoint_record(checkpoint_path, res)
                    _fill_window()
    finally:
        elapsed_sec = round(time.perf_counter() - t0, 4)
        _, peak_mem_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

    for res in new_results:
        completed_by_id[res["task_id"]] = res

    ordered_results = [completed_by_id[t["task_id"]] for t in all_tasks]

    # Atomically rewrite checkpoint.jsonl in canonical deterministic task order on clean completion
    canonical_checkpoint_bytes = "".join(
        json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n"
        for r in ordered_results
    ).encode("utf-8")
    _atomic_write_bytes(checkpoint_path, canonical_checkpoint_bytes)

    semantic_projections = [_semantic_result_projection(r) for r in ordered_results]
    canonical_results_sha = _canonical_sha256(semantic_projections)

    failures = [r for r in ordered_results if not r["matched"]]
    cohort_stats: dict[str, dict[str, Any]] = {}
    verdict_counts: Counter[str] = Counter()
    incorrect_conclusive = 0
    operational_errors = 0
    timeout_count = 0
    skipped_precondition = 0
    reduction_ratios: list[float] = []

    for r in ordered_results:
        obs = r["observed_status"]
        verdict_counts[obs] += 1
        cs = cohort_stats.setdefault(
            r["cohort"],
            {
                "type": r["type"],
                "executed": 0,
                "matched": 0,
                "mismatched": 0,
                "skipped_precondition": 0,
                "operational_errors": 0,
                "timeouts": 0,
                "observed_verdicts": Counter(),
            },
        )
        cs["executed"] += 1
        if r["matched"]:
            cs["matched"] += 1
        else:
            cs["mismatched"] += 1
            if obs in {"PASS", "FAIL"}:
                incorrect_conclusive += 1
            elif obs == "SKIPPED_PRECONDITION":
                skipped_precondition += 1
                cs["skipped_precondition"] += 1
            elif obs == "TIMEOUT":
                timeout_count += 1
                cs["timeouts"] += 1
            elif obs == "ERROR":
                operational_errors += 1
                cs["operational_errors"] += 1
        cs["observed_verdicts"][obs] += 1
        if "reduction_ratio" in r:
            reduction_ratios.append(float(r["reduction_ratio"]))

    for cs in cohort_stats.values():
        cs["observed_verdicts"] = dict(sorted(cs["observed_verdicts"].items()))

    failures_bytes = "".join(
        json.dumps(
            _semantic_result_projection(f), sort_keys=True, separators=(",", ":")
        )
        + "\n"
        for f in failures
    ).encode("utf-8")
    failures_log = output_dir / "failures.jsonl"
    _atomic_write_bytes(failures_log, failures_bytes)

    state["runs"].append(
        {
            "run_id": run_id,
            "workers": bounded_workers,
            "resumed_tasks": len(all_tasks) - len(pending),
            "executed_this_run": len(pending),
            "recovered_truncated_lines": recovered_truncated,
            "deduplicated_checkpoint_lines": dedup_identical,
            "elapsed_sec": elapsed_sec,
            "peak_traced_memory_mib": round(peak_mem_bytes / (1024 * 1024), 3),
        }
    )
    state_bytes = serialize(state)
    _atomic_write_bytes(state_path, state_bytes)

    summary: dict[str, Any] = {
        "schema_version": CAMPAIGN_SCHEMA_VERSION,
        "checkpoint_format": CHECKPOINT_FORMAT_VERSION,
        "tool_version": code_id["tool_version"],
        "campaign_name": config["name"],
        "campaign_fingerprint": state["campaign_fingerprint"],
        "seed_namespace": config.get("seed_namespace", "unspecified"),
        "config_sha256": config_sha,
        "implementation_sha256": code_id["implementation_sha256"],
        "canonical_results_sha256": canonical_results_sha,
        "git_commit": code_id["git_commit"],
        "git_dirty": code_id["git_dirty"],
        "python_version": code_id["python_version"],
        "system": code_id["platform_system"],
        "eligible_engines": eligible_engines,
        "total_tasks": len(ordered_results),
        "resumed_tasks": len(all_tasks) - len(pending),
        "executed_this_run": len(pending),
        "matched_count": len(ordered_results) - len(failures),
        "failure_count": len(failures),
        "incorrect_conclusive_verdicts": incorrect_conclusive,
        "skipped_precondition_count": skipped_precondition,
        "operational_error_count": operational_errors,
        "timeout_count": timeout_count,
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
            "run_id": run_id,
            "elapsed_sec": elapsed_sec,
            "peak_traced_memory_mib": round(peak_mem_bytes / (1024 * 1024), 3),
            "workers": bounded_workers,
            "task_timeout_sec": effective_timeout,
            "recovered_truncated_lines": recovered_truncated,
            "deduplicated_checkpoint_lines": dedup_identical,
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
    _atomic_write_bytes(output_dir / "summary.json", summary_json_bytes)
    _atomic_write_bytes(output_dir / "summary.txt", summary_txt_bytes)
    _atomic_write_bytes(output_dir / "summary.md", summary_md_bytes)

    artifact_digests: dict[str, str] = {}
    if store_dir.exists():
        for p in sorted(store_dir.rglob("*.json")):
            rel = p.relative_to(output_dir).as_posix()
            artifact_digests[rel] = _sha256(p.read_bytes())

    manifest = {
        "schema_version": CAMPAIGN_SCHEMA_VERSION,
        "checkpoint_format": CHECKPOINT_FORMAT_VERSION,
        "tool_version": summary["tool_version"],
        "campaign_name": summary["campaign_name"],
        "campaign_fingerprint": summary["campaign_fingerprint"],
        "implementation_sha256": summary["implementation_sha256"],
        "canonical_results_sha256": canonical_results_sha,
        "git_commit": summary["git_commit"],
        "git_dirty": summary["git_dirty"],
        "python_version": summary["python_version"],
        "config_sha256": config_sha,
        "outputs": {
            "summary.json": _sha256(summary_json_bytes),
            "summary.txt": _sha256(summary_txt_bytes),
            "summary.md": _sha256(summary_md_bytes),
            "failures.jsonl": _sha256(failures_bytes),
            "checkpoint.jsonl": _sha256(canonical_checkpoint_bytes),
            "campaign_state.json": _sha256(state_bytes),
        },
        "artifacts": artifact_digests,
    }
    _atomic_write_bytes(output_dir / "manifest.json", serialize(manifest))
    return summary


def verify_campaign_artifacts(output_dir: Path) -> dict[str, Any]:
    """Independently verify SHA-256 integrity of a completed campaign output directory."""
    errors: list[str] = []
    manifest_path = output_dir / "manifest.json"
    if not manifest_path.is_file():
        return {"valid": False, "errors": ["Missing manifest.json"]}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"valid": False, "errors": [f"Invalid manifest.json: {exc}"]}

    for rel, expected_sha in sorted(manifest.get("outputs", {}).items()):
        p = output_dir / rel
        if not p.is_file():
            errors.append(f"Missing output file: {rel}")
            continue
        actual_sha = _sha256(p.read_bytes())
        if actual_sha != expected_sha:
            errors.append(
                f"Output checksum mismatch for {rel}: expected {expected_sha}, got {actual_sha}"
            )

    for rel, expected_sha in sorted(manifest.get("artifacts", {}).items()):
        p = output_dir / rel
        if not p.is_file():
            errors.append(f"Missing deduplicated artifact: {rel}")
            continue
        actual_sha = _sha256(p.read_bytes())
        if actual_sha != expected_sha or p.stem != actual_sha:
            errors.append(f"Artifact integrity mismatch for {rel}")

    ckpt_path = output_dir / "checkpoint.jsonl"
    summary_path = output_dir / "summary.json"
    if ckpt_path.is_file() and summary_path.is_file():
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            rows = [
                json.loads(line)
                for line in ckpt_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            seen_ids: set[str] = set()
            for idx, r in enumerate(rows):
                if r.get("record_sha256") != _checkpoint_record_sha256(r):
                    errors.append(
                        f"checkpoint.jsonl line {idx + 1}: invalid record_sha256"
                    )
                tid = r.get("task_id")
                if tid in seen_ids:
                    errors.append(f"checkpoint.jsonl duplicate task_id: {tid!r}")
                seen_ids.add(str(tid))
            if len(rows) != summary.get("total_tasks"):
                errors.append(
                    f"Task count mismatch: checkpoint has {len(rows)}, summary has {summary.get('total_tasks')}"
                )
            recomputed_sha = _canonical_sha256(
                [_semantic_result_projection(r) for r in rows]
            )
            if recomputed_sha != summary.get("canonical_results_sha256"):
                errors.append(
                    "canonical_results_sha256 does not match checkpoint.jsonl"
                )
            if recomputed_sha != manifest.get("canonical_results_sha256"):
                errors.append("manifest canonical_results_sha256 mismatch")
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"Failed to parse checkpoint/summary: {exc}")

    return {
        "valid": not errors,
        "checked_outputs": len(manifest.get("outputs", {})),
        "checked_artifacts": len(manifest.get("artifacts", {})),
        "errors": errors,
    }


def format_report(data: dict[str, Any], *, fmt: str = "text") -> str:
    """Format a campaign summary, verify report, or comparison report deterministically."""
    if fmt == "html":
        from .html_report import render_html_report

        return render_html_report(data)
    if "campaign_name" in data:
        if fmt == "markdown":
            lines = [
                f"# RIFT-Bench Campaign Report: `{data['campaign_name']}`",
                "",
                f"- **Tool version:** `{data['tool_version']}`",
                f"- **Python:** `{data['python_version']}` (`{data['system']}`)",
                f"- **Seed namespace:** `{data['seed_namespace']}`",
                f"- **Config SHA-256:** `{data['config_sha256']}`",
                f"- **Implementation SHA-256:** `{data.get('implementation_sha256', 'n/a')}`",
                f"- **Canonical results SHA-256:** `{data.get('canonical_results_sha256', 'n/a')}`",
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
            f"Canonical results SHA-256: {data.get('canonical_results_sha256', 'n/a')}",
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
