# Campaign Integrity & Crash-Consistent Execution Specification (M4.1)

**Applies to:** `src/rift/campaign.py` (`CHECKPOINT_FORMAT_VERSION = 2`, `CAMPAIGN_SCHEMA_VERSION = 1`)  
**Remediates:** `M4-AUD-01`, `M4-AUD-02`, `M4-AUD-05`, `M4-AUD-06`

---

## 1. Threat Model & Scientific Failure Modes

An offline verification campaign runner is a scientific measurement instrument. Its results lose validity if any of the following occur:

1. **Silent stale checkpoint reuse:** Resuming a directory after changing scenario config, expected verdicts, input capture bytes, verifier/generator/mutation source code, or Python version silently copies outdated results into a new summary.
2. **Crash corruption:** A power loss, `KeyboardInterrupt`, or killed process leaves truncated JSONL records, half-written JSON summaries, or torn deduplicated artifact files.
3. **Concurrency non-determinism:** Running with `--workers 4` alters artifact deduplication, task ordering, or canonical result digests relative to `--workers 1`.
4. **Silent denominator distortion:** Duplicate `task_id` entries, skipped preconditions, timeouts, or unhandled task exceptions silently overwrite entries or masquerade as conclusive `PASS`/`FAIL` verdicts.
5. **Seed partition escape:** Mutation precondition retries silently advance past a cohort's declared seed partition into adjacent cohorts.

---

## 2. Cryptographic Identity Model

### 2.1 Code & Runtime Identity (`compute_code_identity`)

Package version strings (e.g. `0.1.0a1`) are **never** trusted alone because distinct commits or uncommitted edits share the same version string. Every campaign hashes the actual Python source bytes of the installed `rift` package:

- `implementation_sha256`: SHA-256 over all sorted relative `.py` paths and file bytes under `src/rift/`.
- Subsystem digests: `verifier_sha256` (`conformance/*.py`), `scenarios_sha256`, `mutations_sha256`, `minimizer_sha256`, `campaign_sha256`, `adapters_sha256`.
- Runtime metadata: `python_version`, `python_implementation`, `platform_system`, `platform_machine`, `git_commit`, `git_dirty`.

### 2.2 Semantic Task Identity (`task_fingerprint`)

Every task computes a SHA-256 `task_fingerprint` over canonical JSON containing:

- `checkpoint_format`, `task_id`, `cohort`, `type`, `expected_status`
- `tool_version`, `python_version`, `verifier_sha256`
- For `generated_clean`: `seed`, `scenario_config`, `scenarios_sha256`
- For `generated_mutated`: `seed`, `seed_bound_max`, `retry_stride`, `max_retries`, `mutation_id`, `mutation_expected_verdict`, `mutation_expected_invariant`, `scenario_config`, `minimize`, `scenarios_sha256`, `mutations_sha256`, and `minimizer_sha256` (when `minimize=True`)
- For `generated_metamorphic`: `seed`, `seed_bound_max`, `relation`, `scenario_config`, `scenarios_sha256`, `campaign_sha256`
- For `capture_file`: `scenario`, actual file bytes `input_sha256`, `minimize`, and `minimizer_sha256` (when `minimize=True`)
- For `differential_pair`: `scenario`, actual `left_sha256`, `right_sha256`, `expected_input_sha256`

Additionally, every generated task records its actual `used_seed` and `generated_input_sha256`, and every task records a `diagnostic` summary (`reason`, `finding_count`, `first_finding`, `record_kind`, `record_order`, `unavailable`).

### 2.3 Semantic vs. Operational Run Identity

- **Semantic outputs** (`canonical_results_sha256`): SHA-256 over canonical-order per-task results after projecting out strictly operational fields (`elapsed_ms`, `dedup_hit`, `record_sha256`, `run_id`). Must be byte-identical across `--workers 1..4`, across fresh processes, and across interrupted-then-resumed executions.
- **Operational metadata** (`campaign_state.json` `runs[]`, `summary.json` `runtime_metrics`): Records per-invocation `run_id`, `workers`, `resumed_tasks`, `executed_this_run`, `recovered_truncated_lines`, `deduplicated_checkpoint_lines`, `elapsed_sec`, and `peak_traced_memory_mib`.

---

## 3. Crash-Consistency & Resume Validation Rules

1. **Atomic file writes (`_atomic_write_bytes`):** All outputs (`summary.json`, `summary.txt`, `summary.md`, `failures.jsonl`, `campaign_state.json`, `manifest.json`, canonicalized `checkpoint.jsonl`, and deduplicated `artifacts/<prefix>/<sha256>.json`) are written to a unique sibling temporary file, flushed with `os.fsync`, and installed via `os.replace`.
2. **Per-record checkpoint checksums:** Every line appended to `checkpoint.jsonl` carries `record_sha256` over the canonical JSON of all other keys and is immediately flushed and `fsync`ed.
3. **Strict resume compatibility (`--resume`):**
   - `campaign_state.json` must match current `config_sha256`, `implementation_sha256`, `python_version`, and `campaign_fingerprint`; mismatches raise `CampaignResumeError`.
   - Every checkpoint record must carry a valid `record_sha256`, exist in the current task list, and match the current `task_fingerprint` (catching modified input capture files even when `config.json` is unchanged); any mismatch raises `CampaignResumeError` or `CampaignIntegrityError`.
   - Legacy unauthenticated checkpoints lacking `record_sha256` or `task_fingerprint` are rejected.
4. **Truncated tail recovery:** A torn/truncated **final** JSONL line in `checkpoint.jsonl` (mid-write crash) is safely discarded via atomic rewrite, counted in `recovered_truncated_lines`, and its task is re-executed cleanly. Corruption on any **non-final** line raises `CampaignIntegrityError`.
5. **Duplicate detection:**
   - Duplicate `task_id` entries in the campaign config raise `CampaignIntegrityError` immediately before execution.
   - Identical duplicate lines in `checkpoint.jsonl` (crash between write and progress tracking) are deduplicated safely; conflicting semantic results for the same `task_id` raise `CampaignIntegrityError`.

---

## 4. Concurrency, Timeouts & Artifact Verification

- **Bounded scheduling:** Multi-worker runs (`workers` clamped to `1..4`) use a sliding window (`max_in_flight = workers * 4`) so large campaigns (e.g., 100,000 tasks) do not materialize unbounded future queues in RAM.
- **Worker-safe deduplication:** `_store_dedup_artifact` uses atomic temp-file + `os.replace` and verifies existing file SHA-256 on hit, preventing concurrent write tearing and silent artifact corruption.
- **Timeouts & operational failures:** Optional `task_timeout_sec` (`--task-timeout`) is checked cooperatively and enforced against worker wall-clock elapsed time. Timeouts record `observed_status: "TIMEOUT"` and unexpected exceptions record `observed_status: "ERROR"`; neither is counted as an incorrect conclusive `PASS`/`FAIL` verdict.
- **Independent artifact verification:** `verify_campaign_artifacts(output_dir)` (`rift verify-artifacts --dir <path>`) checks every SHA-256 in `manifest.json` (including `checkpoint.jsonl`, `campaign_state.json`, and all deduplicated files under `artifacts/`), verifies every line's `record_sha256`, and confirms `canonical_results_sha256` and task denominators match `summary.json`.
