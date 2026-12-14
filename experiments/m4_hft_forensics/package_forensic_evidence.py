"""M5.11 Packager: assembles and SHA-256 verifies the private M4 HftBacktest forensic evidence package.

Keeps all upstream source, patches, and build artifacts strictly OUTSIDE the canonical
RIFT-Bench Git repository (`D:\\Projetos\\_artifacts\\rift-bench\\forensics\\m4-evidence-package`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FORENSICS_ROOT = Path(r"D:\Projetos\_artifacts\rift-bench\forensics")


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build_package(pkg_dir: Path) -> dict:
    pkg_dir.mkdir(parents=True, exist_ok=True)
    copies: list[tuple[Path, str]] = [
        (FORENSICS_ROOT / "hftbacktest-src/LICENSE", "UPSTREAM_MIT_LICENSE.txt"),
        (
            ROOT / "experiments/m4_hft_forensics/standalone_repro.py",
            "repro/standalone_repro.py",
        ),
        (FORENSICS_ROOT / "m44-phase-a/run1.json", "outputs/phase_a_run1.json"),
        (FORENSICS_ROOT / "m44-phase-a/run2.json", "outputs/phase_a_run2.json"),
        (
            FORENSICS_ROOT / "m44-phase-c/candidate_fix.patch",
            "patch/candidate_fix.patch",
        ),
        (
            FORENSICS_ROOT / "m44-phase-c/m44_forensic_intervention.rs",
            "tests/m44_forensic_intervention.rs",
        ),
        (
            FORENSICS_ROOT / "m44-phase-c/apply_surgical_patch.py",
            "patch/apply_surgical_patch.py",
        ),
        (
            FORENSICS_ROOT / "m44-phase-c/run_interventions.sh",
            "patch/run_interventions.sh",
        ),
        (
            FORENSICS_ROOT / "m44-phase-c/baseline_output.txt",
            "outputs/phase_c_baseline.txt",
        ),
        (
            FORENSICS_ROOT / "m44-phase-c/naive_patch_output.txt",
            "outputs/phase_c_naive_patch.txt",
        ),
        (
            FORENSICS_ROOT / "m44-phase-c/surgical_patch_output.txt",
            "outputs/phase_c_surgical_patch.txt",
        ),
    ]
    for f in sorted((FORENSICS_ROOT / "m44-phase-d").glob("*.json")):
        copies.append((f, f"outputs/phase_d_bisect/{f.name}"))

    missing = [str(src) for src, _ in copies if not src.is_file()]
    if missing:
        raise FileNotFoundError(f"Missing forensic source files: {missing}")

    for src, rel in copies:
        dst = pkg_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    toolchain = {
        "upstream_repo": "https://github.com/nkaz001/hftbacktest",
        "upstream_license": "MIT (preserved verbatim in UPSTREAM_MIT_LICENSE.txt)",
        "upstream_revision": "a244a14",
        "upstream_tags": ["py-v2.4.4", "rust-v0.9.4"],
        "rust_toolchain_used": "rustc 1.100.1 (isolated WSL cargo)",
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "isolated_hftbacktest_version": "2.4.4",
    }
    (pkg_dir / "toolchain.json").write_text(
        json.dumps(toolchain, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    repro_md = """# Private HftBacktest Forensic Evidence Package (M4.4 / M5.11)

**CONFIDENTIAL / PRIVATE RESEARCH ARTIFACT — DO NOT PUBLISH OR OPEN UPSTREAM ISSUES WITHOUT OWNER AUTHORIZATION.**

## Contents

- `UPSTREAM_MIT_LICENSE.txt` — Original MIT license notice from `nkaz001/hftbacktest` (`a244a14`).
- `repro/standalone_repro.py` — Zero-RIFT standalone Python reproducer (3 clean controls + 8 defect probes).
- `tests/m44_forensic_intervention.rs` — 15-case Rust integration test matrix covering `DISC-HFT-01`, `DISC-HFT-02`, `DISC-HFT-03`, and double-counting regression guards.
- `patch/candidate_fix.patch` — Surgical 3-file candidate patch (`local.rs`, `l3_local.rs`, `partialfillexchange.rs`).
- `outputs/phase_a_run{1,2}.json` — Byte-identical cross-process Python standalone reproduction outputs.
- `outputs/phase_c_{baseline,naive_patch,surgical_patch}.txt` — Raw Rust `cargo test` logs (`3/15 -> 7/15 [2 regressions] -> 15/15` + `22/22` upstream tests).
- `outputs/phase_d_bisect/*.json` — 8-release PyPI bisect (`2.0.0` to `2.4.4`).
- `SHA256SUMS.json` — Complete integrity manifest.

## Independent Reproduction Steps

1. **Python standalone reproduction (zero RIFT-Bench imports):**
   ```sh
   python -m venv .venv-hft && .venv-hft/bin/pip install hftbacktest==2.4.4 numpy
   .venv-hft/bin/python repro/standalone_repro.py
   ```
2. **Rust source baseline & patched build (isolated clone at `a244a14`):**
   ```sh
   git clone https://github.com/nkaz001/hftbacktest.git hft-src
   git -C hft-src checkout a244a14
   cp tests/m44_forensic_intervention.rs hft-src/hftbacktest/tests/
   cargo test --manifest-path hft-src/hftbacktest/Cargo.toml --test m44_forensic_intervention
   git -C hft-src apply ../patch/candidate_fix.patch
   cargo test --manifest-path hft-src/hftbacktest/Cargo.toml --lib
   cargo test --manifest-path hft-src/hftbacktest/Cargo.toml --test m44_forensic_intervention
   ```
"""
    (pkg_dir / "REPRODUCE.md").write_text(repro_md, encoding="utf-8")

    files = sorted(
        p for p in pkg_dir.rglob("*") if p.is_file() and p.name != "SHA256SUMS.json"
    )
    manifest = {
        "schema_version": 1,
        "file_count": len(files),
        "files": {p.relative_to(pkg_dir).as_posix(): _sha256(p) for p in files},
    }
    (pkg_dir / "SHA256SUMS.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def verify_package(pkg_dir: Path) -> bool:
    m = json.loads((pkg_dir / "SHA256SUMS.json").read_text(encoding="utf-8"))
    for rel, expected in m["files"].items():
        p = pkg_dir / rel
        if not p.is_file() or _sha256(p) != expected:
            return False
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--output",
        type=Path,
        default=FORENSICS_ROOT / "m4-evidence-package",
    )
    args = ap.parse_args(argv)
    m = build_package(args.output)
    ok = verify_package(args.output)
    print(
        f"M4 Forensic Evidence Package: files={m['file_count']}, verified={ok}, dir={args.output}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
