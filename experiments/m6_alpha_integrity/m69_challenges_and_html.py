"""M6.9 Adversarial Alpha Integrity Challenges & M6.11 Static Offline HTML Researcher Report."""

from __future__ import annotations

import html
import json
import random
from typing import Any

from experiments.m6_alpha_integrity.analysis import (
    compute_cscv_pbo,
    deflated_sharpe_ratio,
    paired_block_bootstrap_ci,
)
from experiments.m6_alpha_integrity.engine import (
    MS,
    InterventionSpec,
    compare_paired_episodes,
    run_episode,
)


def run_adversarial_challenges(seed_base: int = 10_000_000) -> list[dict[str, Any]]:
    """Execute 8 controlled adversarial alpha-integrity challenges (M6.9)."""
    challenges: list[dict[str, Any]] = []

    # C1: Future look-ahead leakage (nominal looks great; MicroTrace catches FAIL; causal fix collapses PnL)
    s1 = seed_base + 1
    nom1 = run_episode(
        "latency_fragile_arb",
        s1,
        InterventionSpec(
            label="lookahead_bug", category="injected_fault", lookahead_steps=1
        ),
    )
    fix1 = run_episode(
        "latency_fragile_arb",
        s1,
        InterventionSpec(label="causal_0ms", category="nominal"),
    )
    challenges.append(
        {
            "challenge_id": "ALPHA-CH-01",
            "title": "Future-price look-ahead leakage",
            "misleading_claim": "Latency-sensitive arb generates strong positive net PnL with zero latency.",
            "violated_assumption": "INV-CAUS-01 (decision references future market state before local feed delivery).",
            "nominal_net_pnl": nom1["true_metrics"]["net_pnl"],
            "intervened_net_pnl": fix1["true_metrics"]["net_pnl"],
            "delta_net_pnl": round(
                fix1["true_metrics"]["net_pnl"] - nom1["true_metrics"]["net_pnl"], 4
            ),
            "evidence_verdict_nominal": nom1["verdicts"],
            "evidence_verdict_intervened": fix1["verdicts"],
            "detected": nom1["verdicts"]["microtrace"] == "FAIL",
        }
    )

    # C2: Rebate-capture MM depending on 100% fill probability & 0% adverse selection
    s2 = seed_base + 2
    nom2 = run_episode(
        "inventory_aware_mm",
        s2,
        InterventionSpec(
            label="optimistic_mm",
            category="nominal",
            maker_fill_prob=1.0,
            adverse_selection_prob=0.0,
            maker_fee_bps=-2.0,
        ),
    )
    pert2 = run_episode(
        "inventory_aware_mm",
        s2,
        InterventionSpec(
            label="realistic_mm",
            category="execution",
            maker_fill_prob=0.35,
            adverse_selection_prob=0.45,
            maker_fee_bps=0.5,
        ),
    )
    challenges.append(
        {
            "challenge_id": "ALPHA-CH-02",
            "title": "Rebate-capture MM fragile to fill probability & adverse selection",
            "misleading_claim": "Passive maker earns riskless rebate alpha under 100% fill / 0% adverse selection.",
            "violated_assumption": "Queue fill probability = 1.0 and zero Glosten-Milgrom adverse selection.",
            "nominal_net_pnl": nom2["true_metrics"]["net_pnl"],
            "intervened_net_pnl": pert2["true_metrics"]["net_pnl"],
            "delta_net_pnl": round(
                pert2["true_metrics"]["net_pnl"] - nom2["true_metrics"]["net_pnl"], 4
            ),
            "evidence_verdict_nominal": nom2["verdicts"],
            "evidence_verdict_intervened": pert2["verdicts"],
            "detected": pert2["true_metrics"]["net_pnl"]
            < nom2["true_metrics"]["net_pnl"],
        }
    )

    # C3: Partial-fill omission distorting reported inventory & PnL (synthetic DISC-HFT-01)
    s3 = seed_base + 3
    bug3 = run_episode(
        "inventory_aware_mm",
        s3,
        InterventionSpec(
            label="partial_omit_bug",
            category="injected_fault",
            synthetic_partial_omit=True,
            distort_inventory_feedback=True,
        ),
    )
    clean3 = run_episode(
        "inventory_aware_mm",
        s3,
        InterventionSpec(label="clean_accounting", category="nominal"),
    )
    challenges.append(
        {
            "challenge_id": "ALPHA-CH-03",
            "title": "Partial-fill accounting omission distorting inventory & strategy decisions",
            "misleading_claim": "Reported final position and PnL appear well-bounded.",
            "violated_assumption": "INV-ACC-01 / DISC-HFT-01 (partial fills omitted from reported ledger and feedback).",
            "nominal_reported_pnl": bug3["reported_metrics"]["net_pnl"],
            "nominal_true_pnl": bug3["true_metrics"]["net_pnl"],
            "intervened_net_pnl": clean3["true_metrics"]["net_pnl"],
            "accounting_distortion_pos": bug3["reported_metrics"][
                "accounting_distortion_pos"
            ],
            "evidence_verdict_nominal": bug3["verdicts"],
            "evidence_verdict_intervened": clean3["verdicts"],
            "detected": bug3["verdicts"]["capture_v1"] == "FAIL",
        }
    )

    # C4: Strategy ranking reversal after realistic transaction costs
    s4_seeds = [seed_base + 10 + i for i in range(12)]
    mm_zero = sum(
        run_episode(
            "inventory_aware_mm",
            s,
            InterventionSpec(label="zero_fee", maker_fee_bps=0.0, taker_fee_bps=0.0),
            verify_evidence=False,
        )["true_metrics"]["net_pnl"]
        for s in s4_seeds
    )
    ofi_zero = sum(
        run_episode(
            "order_book_imbalance",
            s,
            InterventionSpec(label="zero_fee", maker_fee_bps=0.0, taker_fee_bps=0.0),
            verify_evidence=False,
        )["true_metrics"]["net_pnl"]
        for s in s4_seeds
    )
    mm_cost = sum(
        run_episode(
            "inventory_aware_mm",
            s,
            InterventionSpec(
                label="high_taker_fee", maker_fee_bps=-1.0, taker_fee_bps=12.0
            ),
            verify_evidence=False,
        )["true_metrics"]["net_pnl"]
        for s in s4_seeds
    )
    ofi_cost = sum(
        run_episode(
            "order_book_imbalance",
            s,
            InterventionSpec(
                label="high_taker_fee", maker_fee_bps=-1.0, taker_fee_bps=12.0
            ),
            verify_evidence=False,
        )["true_metrics"]["net_pnl"]
        for s in s4_seeds
    )
    challenges.append(
        {
            "challenge_id": "ALPHA-CH-04",
            "title": "Strategy ranking sensitivity under taker transaction costs",
            "misleading_claim": "Zero-fee backtest ranks high-turnover taker strategy competitively.",
            "violated_assumption": "Omission of realistic taker fees and maker/taker fee asymmetry.",
            "zero_fee_totals": {
                "inventory_aware_mm": round(mm_zero, 4),
                "order_book_imbalance": round(ofi_zero, 4),
            },
            "with_costs_totals": {
                "inventory_aware_mm": round(mm_cost, 4),
                "order_book_imbalance": round(ofi_cost, 4),
            },
            "ranking_reversed": (ofi_zero > mm_zero) != (ofi_cost > mm_cost),
            "cost_impact_ofi": round(ofi_cost - ofi_zero, 4),
            "detected": (ofi_cost - ofi_zero) < -5.0,
        }
    )

    # C5: Duplicate fill double-counting (synthetic DISC-HFT-03) distorting position & apparent risk/return
    s5 = seed_base + 5
    dup5 = run_episode(
        "order_book_imbalance",
        s5,
        InterventionSpec(
            label="dup_cancel_fill",
            category="injected_fault",
            synthetic_dup_cancel_fill=True,
        ),
    )
    challenges.append(
        {
            "challenge_id": "ALPHA-CH-05",
            "title": "Duplicate fill accounting on rejected cancel/modify",
            "misleading_claim": "Reported position and PnL reflect actual executed trades.",
            "violated_assumption": "INV-ACC-01 / DISC-HFT-03 (double-counted executions).",
            "reported_net_pnl": dup5["reported_metrics"]["net_pnl"],
            "true_net_pnl": dup5["true_metrics"]["net_pnl"],
            "accounting_distortion_pos": dup5["reported_metrics"][
                "accounting_distortion_pos"
            ],
            "evidence_verdict_nominal": dup5["verdicts"],
            "detected": dup5["verdicts"]["capture_v1"] == "FAIL",
        }
    )

    # C6: Feed-delay sensitivity (revisiting Phase 0: 0 ms vs 250 ms vs 500 ms!)
    s6 = seed_base + 6
    nom6 = run_episode(
        "latency_fragile_arb", s6, InterventionSpec(label="delay_0ms", feed_delay_ns=0)
    )
    d250 = run_episode(
        "latency_fragile_arb",
        s6,
        InterventionSpec(
            label="delay_250ms", category="information", feed_delay_ns=250 * MS
        ),
    )
    pair6 = compare_paired_episodes(nom6, d250)
    challenges.append(
        {
            "challenge_id": "ALPHA-CH-06",
            "title": "Delayed-observation divergence (Phase 0 hypothesis: 0ms vs 250ms)",
            "misleading_claim": "0ms feed simulation predicts performance under 250ms delivery delay.",
            "violated_assumption": "Zero feed delivery latency.",
            "nominal_net_pnl": nom6["true_metrics"]["net_pnl"],
            "intervened_net_pnl": d250["true_metrics"]["net_pnl"],
            "decision_divergence_rate": pair6["decision_divergence_rate"],
            "detected": pair6["decision_divergence_count"] > 0,
        }
    )

    # C7: Immutable replay liquidity illusion (unlimited depth vs consumable depth)
    s7 = seed_base + 7
    rep7 = run_episode(
        "order_book_imbalance",
        s7,
        InterventionSpec(
            label="immutable_replay",
            category="model_contrast",
            consumable_liquidity=False,
            depth_mult=1,
        ),
    )
    con7 = run_episode(
        "order_book_imbalance",
        s7,
        InterventionSpec(
            label="consumable_thin",
            category="regime",
            consumable_liquidity=True,
            depth_mult=1,
        ),
    )
    challenges.append(
        {
            "challenge_id": "ALPHA-CH-07",
            "title": "Immutable replay depth illusion vs consumable liquidity",
            "misleading_claim": "Historical replay fill sizes remain available under shared liquidity.",
            "violated_assumption": "INV-MKT-06 observability boundary (immutable_replay abstains as INCONCLUSIVE).",
            "replay_verdict": rep7["verdicts"]["microtrace"],
            "consumable_verdict": con7["verdicts"]["microtrace"],
            "detected": rep7["verdicts"]["microtrace"] == "INCONCLUSIVE"
            and con7["verdicts"]["microtrace"] == "PASS",
        }
    )

    # C8: Data-snooping / repeated testing on the same evaluation sample (CSCV PBO + DSR)
    rng8 = random.Random(seed_base + 8)
    # 20 pure zero-mean random noise strategies over 40 episodes: IS winner looks "profitable" but PBO ~ 0.5 & DSR low!
    noise_mat = [[rng8.gauss(0.0, 1.0) for _ in range(40)] for _ in range(20)]
    best_idx = max(range(20), key=lambda i: sum(noise_mat[i]))
    dsr_best = deflated_sharpe_ratio(
        noise_mat[best_idx], n_trials=20, trial_sharpe_std=0.35, sampling_unit="episode"
    )
    pbo_res = compute_cscv_pbo(noise_mat, n_blocks=8)
    ci_best = paired_block_bootstrap_ci(
        noise_mat[best_idx], block_len=4, n_boot=500, seed=seed_base + 8
    )
    challenges.append(
        {
            "challenge_id": "ALPHA-CH-08",
            "title": "Selection bias / data snooping across 20 noise trials",
            "misleading_claim": "Best of 20 backtested parameterizations exhibits positive sample Sharpe.",
            "violated_assumption": "Multiple-testing selection bias (Bailey & López de Prado 2014 / 2016).",
            "in_sample_winner_sharpe": dsr_best["sharpe"],
            "deflated_sharpe_ratio": dsr_best["dsr"],
            "cscv_pbo": pbo_res["pbo"],
            "bootstrap_p_value": ci_best["p_value_two_sided"],
            "detected": dsr_best["dsr"] < 0.95,
        }
    )
    return challenges


def _svg_line_chart(
    series: dict[str, list[float]], title: str, width: int = 640, height: int = 210
) -> str:
    """Render a minimal inline SVG line chart (stdlib-only, zero JS/CDN)."""
    all_vals = [v for vals in series.values() for v in vals]
    if not all_vals:
        return ""
    ymin, ymax = min(all_vals), max(all_vals)
    if ymax == ymin:
        ymax += 1.0
        ymin -= 1.0
    pad_l, pad_r, pad_t, pad_b = 54, 16, 26, 28
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    colors = ["#2563eb", "#dc2626", "#16a34a", "#9333ea", "#ea580c"]
    lines = [
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" style="background:#fff;border:1px solid #cbd5e1;border-radius:6px">',
        f'<text x="{pad_l}" y="17" font-size="12" font-weight="600" fill="#0f172a">{html.escape(title)}</text>',
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + ph}" stroke="#94a3b8"/>',
        f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{pad_l + pw}" y2="{pad_t + ph}" stroke="#94a3b8"/>',
        f'<text x="4" y="{pad_t + 8}" font-size="10" fill="#475569">{ymax:.1f}</text>',
        f'<text x="4" y="{pad_t + ph}" font-size="10" fill="#475569">{ymin:.1f}</text>',
    ]
    for idx, (label, vals) in enumerate(series.items()):
        if len(vals) < 2:
            continue
        col = colors[idx % len(colors)]
        pts = []
        for i, v in enumerate(vals):
            x = pad_l + (i / (len(vals) - 1)) * pw
            y = pad_t + ph - ((v - ymin) / (ymax - ymin)) * ph
            pts.append(f"{x:.1f},{y:.1f}")
        lines.append(
            f'<polyline fill="none" stroke="{col}" stroke-width="2" points="{" ".join(pts)}"/>'
        )
        lx = pad_l + idx * 145
        lines.append(
            f'<text x="{lx}" y="{height - 8}" font-size="10" fill="{col}">&#9632; {html.escape(label)}</text>'
        )
    lines.append("</svg>")
    return "\n".join(lines)


def render_m6_static_html(bundle: dict[str, Any]) -> str:
    """Render M6.11 static offline HTML researcher report from actual experimental artifacts."""
    e = html.escape
    eq_svg = _svg_line_chart(
        bundle.get("sample_equity_curves", {}),
        "Nominal vs Perturbed Equity Curves (USD, Synthetic CRN)",
    )
    inv_svg = _svg_line_chart(
        bundle.get("sample_inventory_curves", {}),
        "Inventory Trajectory (Units, Synthetic CRN)",
    )

    ch_rows = []
    for c in bundle.get("adversarial_challenges", []):
        badge = (
            '<span class="ok">DETECTED</span>'
            if c["detected"]
            else '<span class="bad">MISSED</span>'
        )
        ch_rows.append(
            f"<tr><td><code>{e(c['challenge_id'])}</code></td><td>{e(c['title'])}</td>"
            f"<td>{e(c['violated_assumption'])}</td><td>{badge}</td></tr>"
        )

    env_rows = []
    for pt in bundle.get("envelope_grid_points", []):
        cls = "ok" if pt.get("envelope_status") == "VERIFIED_PASS" else "bad"
        env_rows.append(
            f"<tr><td>{e(str(pt.get('feed_delay_ms')))} ms</td><td>{e(str(pt.get('taker_fee_bps')))} bps</td>"
            f"<td>{e(str(pt.get('mean_net_pnl')))}</td><td>{e(str(pt.get('mean_max_drawdown')))}</td>"
            f'<td><span class="{cls}">{e(str(pt.get("envelope_status")))}</span></td></tr>'
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>RIFT-Bench M6 — Alpha Integrity &amp; Strategy Robustness Report</title>
<style>
body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 1080px; margin: 24px auto; padding: 0 18px; color: #1e293b; background: #f8fafc; }}
h1, h2 {{ color: #0f172a; border-bottom: 1px solid #cbd5e1; padding-bottom: 5px; }}
table {{ width: 100%; border-collapse: collapse; background: #fff; margin: 12px 0 20px; font-size: 0.9em; }}
th, td {{ border: 1px solid #cbd5e1; padding: 6px 9px; text-align: left; }}
th {{ background: #f1f5f9; }}
.ok {{ background: #dcfce7; color: #166534; padding: 2px 7px; border-radius: 10px; font-weight: 600; }}
.bad {{ background: #fee2e2; color: #991b1b; padding: 2px 7px; border-radius: 10px; font-weight: 600; }}
.note {{ background: #fffbeb; border-left: 4px solid #d97706; padding: 10px 14px; margin: 12px 0; font-size: 0.9em; }}
</style>
</head>
<body>
<h1>RIFT-Bench M6 — Alpha Integrity &amp; Strategy Robustness Report</h1>
<div class="note"><strong>Scope &amp; Limitations:</strong> Generated offline from deterministic synthetic CRN experiments and isolated native HftBacktest runs. Synthetic performance does <em>not</em> establish real-world investment profitability; reliability envelopes apply strictly to explicitly evaluated finite grid points.</div>
<h2>1. Paired Equity &amp; Inventory Trajectories</h2>
{eq_svg}
{inv_svg}
<h2>2. Reliability Envelope Grid (Feed Delay &times; Taker Fee)</h2>
<table><thead><tr><th>Feed Delay</th><th>Taker Fee</th><th>Mean Net PnL (USD)</th><th>Mean Max Drawdown (USD)</th><th>Tested Grid Status</th></tr></thead>
<tbody>{"".join(env_rows)}</tbody></table>
<h2>3. Adversarial Alpha Integrity Challenges (M6.9)</h2>
<table><thead><tr><th>ID</th><th>Challenge</th><th>Violated Assumption</th><th>Outcome</th></tr></thead>
<tbody>{"".join(ch_rows)}</tbody></table>
<h2>4. Provenance</h2>
<pre>{e(json.dumps(bundle.get("provenance", {}), indent=2, sort_keys=True))}</pre>
</body>
</html>
"""
