"""Unit tests for M6 alpha integrity engine, attribution, statistics, envelopes & challenges."""

from __future__ import annotations

from experiments.m6_alpha_integrity.analysis import (
    build_reliability_envelope,
    compute_cscv_pbo,
    deflated_sharpe_ratio,
    holm_bonferroni,
    paired_block_bootstrap_ci,
)
from experiments.m6_alpha_integrity.engine import (
    MS,
    POLICIES,
    InterventionSpec,
    compare_paired_episodes,
    run_episode,
)
from experiments.m6_alpha_integrity.m69_challenges_and_html import (
    render_m6_static_html,
    run_adversarial_challenges,
)


def test_no_trade_negative_control_is_invariant_to_interventions():
    nom = run_episode("no_trade_control", 10_500_001)
    pert = run_episode(
        "no_trade_control",
        10_500_001,
        InterventionSpec(
            label="heavy_stress",
            feed_delay_ns=500 * MS,
            taker_fee_bps=25.0,
            spread_mult=3,
        ),
    )
    assert nom["true_metrics"]["net_pnl"] == 0.0
    assert pert["true_metrics"]["net_pnl"] == 0.0
    assert compare_paired_episodes(nom, pert)["decision_divergence_count"] == 0


def test_all_seven_policies_run_cleanly_with_exact_attribution_identity():
    for idx, pol in enumerate(POLICIES):
        ep = run_episode(pol, 10_500_010 + idx)
        assert abs(ep["attribution"]["identity_error"]) < 1e-12
        if ep["true_metrics"]["orders_filled"] > 0:
            assert ep["verdicts"]["capture_v1"] == "PASS"
            assert ep["verdicts"]["microtrace"] == "PASS"


def test_statistical_suite_analytical_controls_and_envelopes():
    # Analytical shifted-mean control: deltas all +2.0 -> CI=[2.0, 2.0], p < 0.05
    ci_pos = paired_block_bootstrap_ci([2.0] * 20, block_len=3, n_boot=300, seed=7)
    assert ci_pos["ci95_low"] == 2.0 and ci_pos["ci95_high"] == 2.0
    assert ci_pos["p_value_two_sided"] < 0.05

    # Holm-Bonferroni controls FWER
    adj = holm_bonferroni({"h1": 0.005, "h2": 0.03, "h3": 0.40}, alpha=0.05)
    assert adj["h1"]["reject_null"] is True
    assert adj["h2"]["reject_null"] is False
    assert adj["h3"]["reject_null"] is False

    # DSR & CSCV PBO
    dsr = deflated_sharpe_ratio([0.1, 0.2, -0.1, 0.3, 0.2, 0.1, 0.0, 0.2], n_trials=5)
    assert 0.0 <= dsr["dsr"] <= 1.0
    pbo = compute_cscv_pbo([[1.0, -1.0] * 8, [-1.0, 1.0] * 8], n_blocks=8)
    assert 0.0 <= pbo["pbo"] <= 1.0

    # Reliability envelope
    env = build_reliability_envelope(
        [
            {
                "feed_delay_ms": 0,
                "taker_fee_bps": 2,
                "mean_net_pnl": 5.0,
                "mean_max_drawdown": 10.0,
            },
            {
                "feed_delay_ms": 500,
                "taker_fee_bps": 10,
                "mean_net_pnl": -3.0,
                "mean_max_drawdown": 25.0,
            },
        ],
        min_net_pnl=0.0,
        max_drawdown_limit=50.0,
    )
    assert env["verified_pass_count"] == 1 and env["verified_fail_count"] == 1


def test_all_eight_adversarial_alpha_challenges_and_offline_html():
    ch = run_adversarial_challenges(seed_base=10_501_000)
    assert len(ch) == 8
    assert all(c["detected"] for c in ch), [
        c["challenge_id"] for c in ch if not c["detected"]
    ]
    html_out = render_m6_static_html(
        {
            "sample_equity_curves": {
                "nominal": [0.0, 1.0, 2.0],
                "delayed": [0.0, -1.0, -0.5],
            },
            "sample_inventory_curves": {"nominal": [0.0, 2.0, 0.0]},
            "envelope_grid_points": [],
            "adversarial_challenges": ch,
            "provenance": {"seed_base": 10_501_000},
        }
    )
    assert "<!DOCTYPE html>" in html_out
    assert "<svg" in html_out
    assert "http://" not in html_out and "https://" not in html_out
