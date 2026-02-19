"""Parameter search utilities for dual-index policy tuning."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product

from .config import GameConfig
from .policies import POLICY_DUAL_INDEX, get_policy
from .simulation import simulate_policy


@dataclass(frozen=True)
class OptimizationResult:
    """Summary of dual-index optimization output and search effort."""

    best_params: dict[str, float]
    best_mean_cost: float
    best_std_cost: float
    stage1_evaluations: int
    stage2_evaluations: int


def _normalize_dual_params(params: dict[str, float]) -> dict[str, float]:
    """Clamp dual-index parameters to nonnegative numeric values."""
    return {
        "S_total": max(0.0, float(params["S_total"])),
        "s_fast": max(0.0, float(params["s_fast"])),
        "s_disrupt": max(0.0, float(params["s_disrupt"])),
    }


def optimize_dual_index(
    config: GameConfig,
    *,
    n_runs: int = 500,
    horizon_weeks: int = 30,
    seed: int = 42,
    base_params: dict[str, float] | None = None,
) -> OptimizationResult:
    """Tune dual-index parameters using a two-stage Monte Carlo grid search."""
    if not (config.enabled_suppliers.use_local and config.enabled_suppliers.use_overseas):
        raise ValueError("Dual-index optimization requires both suppliers to be enabled.")

    policy = get_policy(POLICY_DUAL_INDEX)
    base = _normalize_dual_params(base_params or policy.default_params(config))

    stage1_multipliers = [0.8, 1.0, 1.2]
    best_params = dict(base)
    best_mean_cost = float("inf")
    best_std_cost = 0.0
    stage1_evals = 0

    for mult_s_total, mult_s_fast, mult_s_disrupt in product(
        stage1_multipliers, stage1_multipliers, stage1_multipliers
    ):
        candidate = _normalize_dual_params(
            {
                "S_total": base["S_total"] * mult_s_total,
                "s_fast": base["s_fast"] * mult_s_fast,
                "s_disrupt": base["s_disrupt"] * mult_s_disrupt,
            }
        )
        summary = simulate_policy(
            config,
            policy_name=POLICY_DUAL_INDEX,
            policy_params=candidate,
            n_runs=n_runs,
            horizon_weeks=horizon_weeks,
            seed=seed + stage1_evals,
        )
        stage1_evals += 1
        if summary.mean_total_cost < best_mean_cost:
            best_mean_cost = summary.mean_total_cost
            best_std_cost = summary.std_total_cost
            best_params = candidate

    stage2_deltas = [-0.10, -0.05, 0.0, 0.05, 0.10]
    stage2_evals = 0
    for d_s_total, d_s_fast, d_s_disrupt in product(stage2_deltas, stage2_deltas, stage2_deltas):
        candidate = _normalize_dual_params(
            {
                "S_total": best_params["S_total"] * (1.0 + d_s_total),
                "s_fast": best_params["s_fast"] * (1.0 + d_s_fast),
                "s_disrupt": best_params["s_disrupt"] * (1.0 + d_s_disrupt),
            }
        )
        summary = simulate_policy(
            config,
            policy_name=POLICY_DUAL_INDEX,
            policy_params=candidate,
            n_runs=n_runs,
            horizon_weeks=horizon_weeks,
            seed=seed + 1000 + stage2_evals,
        )
        stage2_evals += 1
        if summary.mean_total_cost < best_mean_cost:
            best_mean_cost = summary.mean_total_cost
            best_std_cost = summary.std_total_cost
            best_params = candidate

    return OptimizationResult(
        best_params=best_params,
        best_mean_cost=best_mean_cost,
        best_std_cost=best_std_cost,
        stage1_evaluations=stage1_evals,
        stage2_evaluations=stage2_evals,
    )
