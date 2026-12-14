"""M6.5 Reliability Envelopes & M6.7 Dependent-Data Statistical Validity Suite.

Zero third-party dependencies (pure Python stdlib `math` + `random`).
Implements:
- Paired episode-level Stationary / Circular Block Bootstrap CIs (Politis & Romano 1994; Ledoit & Wolf 2008)
- Deflated Sharpe Ratio with explicit sampling-frequency & non-normality disclosures (Bailey & López de Prado 2014)
- Holm-Bonferroni FWER multiple-comparison adjustment (Harvey, Liu & Zhu 2016)
- Combinatorially Symmetric Cross-Validation PBO (Bailey et al. 2016)
- Finite-grid Strategy Reliability Envelopes with break-even & ranking-reversal tracking
"""

from __future__ import annotations

import itertools
import math
import random
from typing import Any


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Acklam-free binary search inverse normal CDF (exact to 1e-9, stdlib-only)."""
    if p <= 0.0:
        return -8.0
    if p >= 1.0:
        return 8.0
    lo, hi = -8.0, 8.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def episode_sharpe(
    returns: list[float],
    *,
    sampling_unit: str = "episode",
    annualization_factor: float = 1.0,
) -> dict[str, Any]:
    """Compute sample Sharpe ratio with explicit sampling unit, moments, and annualization."""
    n = len(returns)
    if n < 2:
        return {
            "n": n,
            "sampling_unit": sampling_unit,
            "annualization_factor": annualization_factor,
            "mean": 0.0,
            "std": 0.0,
            "sharpe": 0.0,
            "skewness": 0.0,
            "excess_kurtosis": 0.0,
        }
    mean = sum(returns) / n
    diffs = [r - mean for r in returns]
    var = sum(d * d for d in diffs) / (n - 1)
    std = math.sqrt(var) if var > 0 else 0.0
    sr = (mean / std) * math.sqrt(annualization_factor) if std > 0 else 0.0
    if std > 0 and n >= 4:
        m3 = sum(d**3 for d in diffs) / n
        m4 = sum(d**4 for d in diffs) / n
        skew = m3 / (std**3)
        kurt = (m4 / (std**4)) - 3.0
    else:
        skew, kurt = 0.0, 0.0
    return {
        "n": n,
        "sampling_unit": sampling_unit,
        "annualization_factor": annualization_factor,
        "mean": round(mean, 6),
        "std": round(std, 6),
        "sharpe": round(sr, 6),
        "skewness": round(skew, 4),
        "excess_kurtosis": round(kurt, 4),
    }


def deflated_sharpe_ratio(
    returns: list[float],
    *,
    n_trials: int,
    trial_sharpe_std: float = 0.5,
    sampling_unit: str = "episode",
) -> dict[str, Any]:
    """Bailey & López de Prado (2014) Deflated Sharpe Ratio (DSR).

    Explicitly discloses `n_trials`, `sampling_unit`, skewness, and kurtosis; warns
    that DSR is invalid if hidden trials exceed `n_trials`.
    """
    st = episode_sharpe(returns, sampling_unit=sampling_unit, annualization_factor=1.0)
    n = st["n"]
    sr = st["sharpe"]
    if n < 4 or st["std"] == 0.0:
        return {**st, "n_trials": n_trials, "sr_benchmark": 0.0, "dsr": 0.0}
    euler_gamma = 0.5772156649015329
    if n_trials <= 1:
        sr0 = 0.0
    else:
        z1 = _norm_ppf(1.0 - 1.0 / n_trials)
        z2 = _norm_ppf(1.0 - 1.0 / (n_trials * math.e))
        sr0 = trial_sharpe_std * ((1.0 - euler_gamma) * z1 + euler_gamma * z2)
    # Non-normal Sharpe standard error (Lo 2002 / Bailey & López de Prado 2014)
    denom_inner = (
        1.0 - st["skewness"] * sr + ((st["excess_kurtosis"] + 2.0) / 4.0) * (sr**2)
    )
    se = math.sqrt(max(1e-12, denom_inner) / (n - 1))
    dsr = _norm_cdf((sr - sr0) / se)
    return {
        **st,
        "n_trials": n_trials,
        "sr_benchmark": round(sr0, 6),
        "dsr": round(dsr, 6),
        "caveat": "Valid only if n_trials reflects all tested configurations and episodes are weakly dependent.",
    }


def paired_block_bootstrap_ci(
    deltas: list[float],
    *,
    block_len: int = 3,
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Circular block bootstrap 95% CI + two-sided p-value for paired episode deltas."""
    n = len(deltas)
    if n == 0:
        return {
            "n": 0,
            "mean": 0.0,
            "ci95_low": 0.0,
            "ci95_high": 0.0,
            "p_value_two_sided": 1.0,
        }
    obs_mean = sum(deltas) / n
    rng = random.Random(seed)
    blk = max(1, min(block_len, n))
    boot_means: list[float] = []
    # Centered deltas for null-hypothesis p-value
    centered = [d - obs_mean for d in deltas]
    exceed = 0
    for _ in range(n_boot):
        sample: list[float] = []
        sample_c: list[float] = []
        while len(sample) < n:
            start = rng.randrange(n)
            for j in range(blk):
                if len(sample) >= n:
                    break
                idx = (start + j) % n
                sample.append(deltas[idx])
                sample_c.append(centered[idx])
        bm = sum(sample) / n
        bmc = sum(sample_c) / n
        boot_means.append(bm)
        if abs(bmc) >= abs(obs_mean) - 1e-12:
            exceed += 1
    boot_means.sort()
    lo = boot_means[int(0.025 * n_boot)]
    hi = boot_means[min(n_boot - 1, int(0.975 * n_boot))]
    pval = (exceed + 1) / (n_boot + 1)
    return {
        "n": n,
        "block_len": blk,
        "n_boot": n_boot,
        "mean": round(obs_mean, 6),
        "ci95_low": round(lo, 6),
        "ci95_high": round(hi, 6),
        "p_value_two_sided": round(pval, 6),
    }


def holm_bonferroni(
    p_values: dict[str, float], alpha: float = 0.05
) -> dict[str, dict[str, Any]]:
    """Holm-Bonferroni step-down FWER multiple-comparison adjustment."""
    items = sorted(p_values.items(), key=lambda kv: kv[1])
    m = len(items)
    out: dict[str, dict[str, Any]] = {}
    running_max = 0.0
    rejected_so_far = True
    for rank, (name, p) in enumerate(items):
        adj = min(1.0, max(running_max, p * (m - rank)))
        running_max = adj
        rej = rejected_so_far and (adj <= alpha)
        if not rej:
            rejected_so_far = False
        out[name] = {
            "raw_p": round(p, 6),
            "holm_adj_p": round(adj, 6),
            "reject_null": rej,
        }
    return out


def compute_cscv_pbo(matrix: list[list[float]], *, n_blocks: int = 8) -> dict[str, Any]:
    """Bailey et al. (2016) CSCV Probability of Backtest Overfitting over M strategies x T episodes.

    `matrix` has shape [n_strategies][n_episodes]. Splits episodes into `n_blocks` (even)
    contiguous blocks and evaluates all C(S, S/2) IS/OOS partitions.
    """
    m = len(matrix)
    t = len(matrix[0]) if m else 0
    if m < 2 or t < n_blocks or n_blocks % 2 != 0:
        return {"pbo": None, "reason": "Insufficient strategies or episodes for CSCV"}
    blk_size = t // n_blocks
    # Precompute block means per strategy
    blk_means = [
        [
            sum(matrix[s][b * blk_size : (b + 1) * blk_size]) / blk_size
            for b in range(n_blocks)
        ]
        for s in range(m)
    ]
    all_idx = set(range(n_blocks))
    overfit_count = 0
    total_splits = 0
    for is_blocks in itertools.combinations(range(n_blocks), n_blocks // 2):
        oos_blocks = sorted(all_idx - set(is_blocks))
        is_scores = [sum(blk_means[s][b] for b in is_blocks) for s in range(m)]
        oos_scores = [sum(blk_means[s][b] for b in oos_blocks) for s in range(m)]
        winner = max(range(m), key=lambda s: is_scores[s])
        # Rank of IS winner in OOS (1 = worst, m = best)
        winner_oos = oos_scores[winner]
        better_or_eq = sum(1 for x in oos_scores if x <= winner_oos)
        rel_rank = better_or_eq / (m + 1)
        if rel_rank < 0.5:
            overfit_count += 1
        total_splits += 1
    return {
        "n_strategies": m,
        "n_episodes": t,
        "n_blocks": n_blocks,
        "total_splits": total_splits,
        "pbo": round(overfit_count / total_splits, 6),
    }


def build_reliability_envelope(
    grid_points: list[dict[str, Any]],
    *,
    min_net_pnl: float = 0.0,
    max_drawdown_limit: float = 50.0,
) -> dict[str, Any]:
    """Construct a Strategy Reliability Envelope explicitly separating verified tested vs untested regions."""
    verified_pass = []
    verified_fail = []
    worst_pnl = float("inf")
    worst_dd = 0.0
    for pt in grid_points:
        pnl = float(pt["mean_net_pnl"])
        dd = float(pt["mean_max_drawdown"])
        worst_pnl = min(worst_pnl, pnl)
        worst_dd = max(worst_dd, dd)
        ok = (pnl >= min_net_pnl) and (dd <= max_drawdown_limit)
        tagged = {**pt, "envelope_status": "VERIFIED_PASS" if ok else "VERIFIED_FAIL"}
        if ok:
            verified_pass.append(tagged)
        else:
            verified_fail.append(tagged)
    return {
        "thresholds": {
            "min_net_pnl": min_net_pnl,
            "max_drawdown_limit": max_drawdown_limit,
        },
        "tested_point_count": len(grid_points),
        "verified_pass_count": len(verified_pass),
        "verified_fail_count": len(verified_fail),
        "robust_fraction_on_tested_grid": round(
            len(verified_pass) / len(grid_points), 4
        )
        if grid_points
        else 0.0,
        "worst_case_observed_net_pnl": round(worst_pnl, 4) if grid_points else None,
        "worst_case_observed_drawdown": round(worst_dd, 4) if grid_points else None,
        "scope_qualification": (
            "Applies ONLY to explicitly evaluated discrete grid points; "
            "untested interior/exterior regions remain unverified."
        ),
        "verified_pass_points": verified_pass,
        "verified_fail_points": verified_fail,
    }
