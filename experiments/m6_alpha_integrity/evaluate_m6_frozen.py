"""M6.10 Frozen Confirmatory Evaluation & M6.11 Static HTML Researcher Report (11M namespace)."""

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

from experiments.m6_alpha_integrity.analysis import (
    build_reliability_envelope,
    deflated_sharpe_ratio,
    holm_bonferroni,
    paired_block_bootstrap_ci,
)
from experiments.m6_alpha_integrity.engine import (
    MS,
    InterventionSpec,
    compare_paired_episodes,
    run_episode,
)
from experiments.m6_alpha_integrity.m69_challenges_and_html import (
    render_m6_static_html,
    run_adversarial_challenges,
)

M66_IMPACT_JSON = Path(
    r"D:\Projetos\_artifacts\rift-bench\m6\m66-native-impact\m66_defect_impact.json"
)


def _run_once() -> dict[str, Any]:
    t0 = time.perf_counter()
    consumed_seeds: list[int] = []
    max_id_err = 0.0

    # G1: Negative & clean controls (11_000_000..11_000_039, N=40)
    nt_invariant = 0
    clean_verified = 0
    for i in range(40):
        s = 11_000_000 + i
        consumed_seeds.append(s)
        n_nt = run_episode("no_trade_control", s, verify_evidence=False)
        p_nt = run_episode(
            "no_trade_control",
            s,
            InterventionSpec(
                label="stress",
                feed_delay_ns=500 * MS,
                taker_fee_bps=25.0,
                spread_mult=3,
            ),
            verify_evidence=False,
        )
        if (
            n_nt["true_metrics"]["net_pnl"] == 0.0
            and p_nt["true_metrics"]["net_pnl"] == 0.0
            and compare_paired_episodes(n_nt, p_nt)["decision_divergence_count"] == 0
        ):
            nt_invariant += 1

        cl = run_episode("inventory_aware_mm", s, verify_evidence=True)
        max_id_err = max(max_id_err, abs(cl["attribution"]["identity_error"]))
        if (
            cl["verdicts"]["capture_v1"] == "PASS"
            and cl["verdicts"]["microtrace"] == "PASS"
        ):
            clean_verified += 1

    # G2: Paired 2x2 interaction decomposition (11_100_000..11_100_039, N=40)
    sp_nom = InterventionSpec(label="nominal")
    sp_a = InterventionSpec(
        label="delay_200ms", category="information", feed_delay_ns=200 * MS
    )
    sp_b = InterventionSpec(label="fee_10bps", category="execution", taker_fee_bps=10.0)
    sp_ab = InterventionSpec(
        label="delay_200ms_and_fee_10bps",
        category="execution",
        feed_delay_ns=200 * MS,
        taker_fee_bps=10.0,
    )

    deltas_a: list[float] = []
    deltas_b: list[float] = []
    deltas_ab: list[float] = []
    interactions: list[float] = []
    nom_pnls: list[float] = []
    sample_eq: dict[str, list[float]] = {}
    sample_inv: dict[str, list[float]] = {}

    for i in range(40):
        s = 11_100_000 + i
        consumed_seeds.append(s)
        r0 = run_episode("latency_fragile_arb", s, sp_nom, verify_evidence=False)
        ra = run_episode("latency_fragile_arb", s, sp_a, verify_evidence=False)
        rb = run_episode("latency_fragile_arb", s, sp_b, verify_evidence=False)
        rab = run_episode("latency_fragile_arb", s, sp_ab, verify_evidence=False)
        for r in (r0, ra, rb, rab):
            max_id_err = max(max_id_err, abs(r["attribution"]["identity_error"]))
        p0 = r0["true_metrics"]["net_pnl"]
        da = ra["true_metrics"]["net_pnl"] - p0
        db = rb["true_metrics"]["net_pnl"] - p0
        dab = rab["true_metrics"]["net_pnl"] - p0
        nom_pnls.append(p0)
        deltas_a.append(da)
        deltas_b.append(db)
        deltas_ab.append(dab)
        interactions.append(dab - da - db)
        if i == 0:
            sample_eq = {
                "nominal": r0["equity_curve"],
                "delay_200ms": ra["equity_curve"],
                "fee_10bps": rb["equity_curve"],
                "joint_both": rab["equity_curve"],
            }
            sample_inv = {
                "nominal": r0["inventory_curve"],
                "delay_200ms": ra["inventory_curve"],
            }

    ci_a = paired_block_bootstrap_ci(
        deltas_a, block_len=4, n_boot=1000, seed=11_100_000
    )
    ci_b = paired_block_bootstrap_ci(
        deltas_b, block_len=4, n_boot=1000, seed=11_100_001
    )
    ci_ab = paired_block_bootstrap_ci(
        deltas_ab, block_len=4, n_boot=1000, seed=11_100_002
    )
    ci_int = paired_block_bootstrap_ci(
        interactions, block_len=4, n_boot=1000, seed=11_100_003
    )
    holm = holm_bonferroni(
        {
            "delay_200ms": ci_a["p_value_two_sided"],
            "fee_10bps": ci_b["p_value_two_sided"],
            "joint_both": ci_ab["p_value_two_sided"],
            "interaction_term": ci_int["p_value_two_sided"],
        }
    )
    dsr_nom = deflated_sharpe_ratio(
        nom_pnls, n_trials=7, trial_sharpe_std=0.5, sampling_unit="120-tick_episode"
    )

    # G3: 2D Reliability Envelope (4 delays x 3 taker fees = 12 points x 20 episodes)
    env_seeds = [11_200_000 + i for i in range(20)]
    consumed_seeds.extend(env_seeds)
    grid_arb: list[dict[str, Any]] = []
    grid_mm: list[dict[str, Any]] = []
    rank_winners: list[str] = []
    for d_ms in (0, 100, 300, 500):
        for fee_bps in (0.0, 5.0, 15.0):
            sp = InterventionSpec(
                label=f"d{d_ms}_f{int(fee_bps)}",
                category="execution",
                feed_delay_ns=d_ms * MS,
                taker_fee_bps=fee_bps,
            )
            a_runs = [
                run_episode("latency_fragile_arb", s, sp, verify_evidence=False)
                for s in env_seeds
            ]
            m_runs = [
                run_episode("inventory_aware_mm", s, sp, verify_evidence=False)
                for s in env_seeds
            ]
            a_pnl = round(
                sum(r["true_metrics"]["net_pnl"] for r in a_runs) / len(a_runs), 4
            )
            a_dd = round(
                sum(r["true_metrics"]["max_drawdown"] for r in a_runs) / len(a_runs), 4
            )
            m_pnl = round(
                sum(r["true_metrics"]["net_pnl"] for r in m_runs) / len(m_runs), 4
            )
            m_dd = round(
                sum(r["true_metrics"]["max_drawdown"] for r in m_runs) / len(m_runs), 4
            )
            grid_arb.append(
                {
                    "feed_delay_ms": d_ms,
                    "taker_fee_bps": fee_bps,
                    "mean_net_pnl": a_pnl,
                    "mean_max_drawdown": a_dd,
                }
            )
            grid_mm.append(
                {
                    "feed_delay_ms": d_ms,
                    "taker_fee_bps": fee_bps,
                    "mean_net_pnl": m_pnl,
                    "mean_max_drawdown": m_dd,
                }
            )
            rank_winners.append(
                "latency_fragile_arb" if a_pnl > m_pnl else "inventory_aware_mm"
            )

    env_arb = build_reliability_envelope(
        grid_arb, min_net_pnl=0.0, max_drawdown_limit=60.0
    )
    env_mm = build_reliability_envelope(
        grid_mm, min_net_pnl=0.0, max_drawdown_limit=60.0
    )

    # G4: All 8 adversarial alpha integrity challenges (11_300_000..)
    challenges = run_adversarial_challenges(seed_base=11_300_000)
    consumed_seeds.extend(11_300_000 + k for k in range(1, 25))

    # G5: Native HftBacktest M6.6 evidence check
    m66_ok = False
    m66_summary: dict[str, Any] = {}
    if M66_IMPACT_JSON.is_file():
        m66 = json.loads(M66_IMPACT_JSON.read_text(encoding="utf-8"))
        rally_bug = m66["disc_hft_01_inventory_feedback_rally_105"]["native_buggy_run"]
        rally_cf = m66["disc_hft_01_inventory_feedback_rally_105"][
            "counterfactual_true_inv_run"
        ]
        d3_rally = m66["disc_hft_03_double_count_rally_105"]
        d3_drop = m66["disc_hft_03_double_count_drop_95"]
        m66_ok = (
            rally_bug["max_pos_limit_5_breached"] is True
            and rally_cf["max_pos_limit_5_breached"] is False
            and rally_bug["post_hoc_reconstructed"]["mtm_net_pnl"]
            != rally_cf["post_hoc_reconstructed"]["mtm_net_pnl"]
            and d3_rally["native_reported"]["position"] == 10.0
            and d3_rally["distortion_direction"] == "INFLATED"
            and d3_drop["distortion_direction"] == "SUPPRESSED"
        )
        m66_summary = {
            "disc_hft_01_rally_native_pnl": rally_bug["native_reported"]["mtm_net_pnl"],
            "disc_hft_01_rally_posthoc_pnl": rally_bug["post_hoc_reconstructed"][
                "mtm_net_pnl"
            ],
            "disc_hft_01_rally_counterfactual_pnl": rally_cf["post_hoc_reconstructed"][
                "mtm_net_pnl"
            ],
            "disc_hft_03_rally_distortion": d3_rally[
                "native_minus_true_pnl_distortion"
            ],
            "disc_hft_03_drop_distortion": d3_drop["native_minus_true_pnl_distortion"],
        }

    sc = Counter(consumed_seeds)
    collisions = sum(1 for c in sc.values() if c > 1)
    escapes = sum(1 for s in consumed_seeds if not (11_000_000 <= s <= 11_999_999))

    canonical_payload = {
        "g1": {
            "nt_invariant": nt_invariant,
            "clean_verified": clean_verified,
            "max_id_err": max_id_err,
        },
        "g2": {
            "ci_a": ci_a,
            "ci_b": ci_b,
            "ci_ab": ci_ab,
            "ci_int": ci_int,
            "holm": holm,
            "dsr_nom": dsr_nom,
        },
        "g3": {"env_arb": env_arb, "env_mm": env_mm, "ranking_winners": rank_winners},
        "g4": challenges,
        "g5_m66": m66_summary,
    }
    canonical_sha = hashlib.sha256(
        json.dumps(canonical_payload, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()

    return {
        "canonical_results_sha256": canonical_sha,
        "g1_controls": {
            "no_trade_invariant": nt_invariant,
            "clean_verified": clean_verified,
            "total": 40,
            "max_identity_error": max_id_err,
        },
        "g2_interaction": {
            "delay_200ms": ci_a,
            "fee_10bps": ci_b,
            "joint_both": ci_ab,
            "interaction": ci_int,
            "holm_bonferroni": holm,
            "dsr_nominal": dsr_nom,
        },
        "g3_envelopes": {
            "latency_fragile_arb": env_arb,
            "inventory_aware_mm": env_mm,
            "unique_rank_winners": sorted(set(rank_winners)),
        },
        "g4_challenges": {
            "detected": sum(1 for c in challenges if c["detected"]),
            "total": len(challenges),
            "items": challenges,
        },
        "g5_native_m66": {"verified": m66_ok, **m66_summary},
        "seed_audit": {
            "total": len(consumed_seeds),
            "unique": len(sc),
            "collisions": collisions,
            "escapes": escapes,
        },
        "sample_equity_curves": sample_eq,
        "sample_inventory_curves": sample_inv,
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--worker-mode", action="store_true")
    args = ap.parse_args(argv)

    if args.worker_mode:
        res = _run_once()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(
            (json.dumps(res, indent=2, sort_keys=True) + "\n").encode("utf-8")
        )
        return 0

    args.output.mkdir(parents=True, exist_ok=True)
    r1_p = args.output / "run1.json"
    r2_p = args.output / "run2.json"
    env = dict(os.environ, PYTHONHASHSEED="0")
    for p in (r1_p, r2_p):
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--worker-mode",
                "--output",
                str(p),
            ],
            cwd=ROOT,
            env=env,
            check=True,
        )

    r1 = json.loads(r1_p.read_text(encoding="utf-8"))
    r2 = json.loads(r2_p.read_text(encoding="utf-8"))
    gates = {
        "G1_controls_and_exact_attribution": (
            r1["g1_controls"]["no_trade_invariant"] == 40
            and r1["g1_controls"]["clean_verified"] == 40
            and r1["g1_controls"]["max_identity_error"] < 1e-12
        ),
        "G2_paired_interaction_and_holm": r1["g2_interaction"]["delay_200ms"]["n"] == 40
        and len(r1["g2_interaction"]["holm_bonferroni"]) == 4,
        "G3_reliability_envelopes": r1["g3_envelopes"]["latency_fragile_arb"][
            "tested_point_count"
        ]
        == 12
        and r1["g3_envelopes"]["inventory_aware_mm"]["tested_point_count"] == 12,
        "G4_adversarial_challenges_8of8": r1["g4_challenges"]["detected"] == 8,
        "G5_native_hftbacktest_m66_impact": r1["g5_native_m66"]["verified"] is True,
        "G6_seed_hygiene": r1["seed_audit"]["collisions"] == 0
        and r1["seed_audit"]["escapes"] == 0,
        "G7_cross_process_determinism": r1["canonical_results_sha256"]
        == r2["canonical_results_sha256"],
    }

    # Generate M6.11 static offline HTML researcher report directly from frozen artifacts
    html_bundle = {
        "sample_equity_curves": r1["sample_equity_curves"],
        "sample_inventory_curves": r1["sample_inventory_curves"],
        "envelope_grid_points": (
            r1["g3_envelopes"]["latency_fragile_arb"]["verified_pass_points"]
            + r1["g3_envelopes"]["latency_fragile_arb"]["verified_fail_points"]
        ),
        "adversarial_challenges": r1["g4_challenges"]["items"],
        "provenance": {
            "protocol": "docs/research/EVALUATION_PROTOCOL_M6.md",
            "canonical_results_sha256": r1["canonical_results_sha256"],
            "seed_audit": r1["seed_audit"],
        },
    }
    html_path = args.output / "m6_researcher_report.html"
    html_text = render_m6_static_html(html_bundle)
    html_path.write_text(html_text, encoding="utf-8")

    bundle = {
        "protocol": "docs/research/EVALUATION_PROTOCOL_M6.md",
        "gates": gates,
        "all_gates_passed": all(gates.values()),
        "run1_canonical_sha256": r1["canonical_results_sha256"],
        "run2_canonical_sha256": r2["canonical_results_sha256"],
        "summary": {
            k: v
            for k, v in r1.items()
            if k not in ("sample_equity_curves", "sample_inventory_curves")
        },
        "html_report": html_path.name,
    }
    raw = (json.dumps(bundle, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (args.output / "m6_frozen_eval_bundle.json").write_bytes(raw)
    (args.output / "manifest.json").write_text(
        json.dumps(
            {
                "m6_frozen_eval_bundle.json": hashlib.sha256(raw).hexdigest(),
                "m6_researcher_report.html": hashlib.sha256(
                    html_text.encode("utf-8")
                ).hexdigest(),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        f"M6.10 Frozen Evaluation: ALL_GATES={bundle['all_gates_passed']} | "
        f"challenges={r1['g4_challenges']['detected']}/8 | "
        f"arb_env_pass={r1['g3_envelopes']['latency_fragile_arb']['verified_pass_count']}/12 | "
        f"mm_env_pass={r1['g3_envelopes']['inventory_aware_mm']['verified_pass_count']}/12 | "
        f"sha={r1['canonical_results_sha256'][:16]}... | elapsed={r1['elapsed_sec']}s"
    )
    return 0 if bundle["all_gates_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
