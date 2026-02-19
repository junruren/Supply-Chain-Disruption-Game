"""Monte Carlo simulation utilities for policy evaluation and setup guidance."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional

import numpy as np

from .config import EnabledSuppliers, GameConfig
from .cost import compute_setup_cost, compute_week_cost
from .policies import (
    POLICY_DUAL_INDEX,
    POLICY_SINGLE_BASE_STOCK,
    PolicyContext,
    get_policy,
)
from .policies.base import round_half_up
from .state import apply_orders_to_pipeline, compute_end_state


@dataclass(frozen=True)
class SimulationSummary:
    """Aggregate statistics from repeated policy simulation runs."""

    mean_total_cost: float
    std_total_cost: float
    run_costs: list[float]


@dataclass(frozen=True)
class SupplierRecommendation:
    """Best simulated supplier setup recommendation and associated metrics."""

    use_overseas: bool
    use_local: bool
    policy_name: str
    policy_params: dict[str, float]
    estimated_mean_cost: float
    estimated_std_cost: float


def _sample_demand(
    rng: np.random.Generator,
    config: GameConfig,
    *,
    disrupted: bool,
) -> int:
    """Sample integer demand from configured normal distribution for one week."""
    mean = config.demand.mean * (config.demand.disruption_mean_multiplier if disrupted else 1.0)
    draw = float(rng.normal(mean, config.demand.stdev))
    if config.demand.truncate_at_zero:
        draw = max(0.0, draw)
    return int(round_half_up(draw))


def _simulate_single_run(
    config: GameConfig,
    *,
    policy_name: str,
    policy_params: dict[str, float],
    horizon_weeks: int,
    rng: np.random.Generator,
) -> float:
    """Run one stochastic trajectory and return total cost over the horizon."""
    policy = get_policy(policy_name)

    on_hand = int(config.initial_on_hand)
    backorder = int(config.initial_backorder)
    pipeline_local = [0 for _ in range(config.local.lead_time_weeks)]
    pipeline_overseas = [0 for _ in range(config.overseas.lead_time_weeks)]
    disruption_remaining = 0

    total_cost = compute_setup_cost(config)

    for week in range(1, horizon_weeks + 1):
        if disruption_remaining == 0:
            if rng.random() < float(config.overseas.disruption_prob_per_week or 0.0):
                disruption_remaining = int(config.overseas.disruption_duration_weeks or 0)

        disrupted = disruption_remaining > 0

        arrive_local = pipeline_local[0] if pipeline_local else 0
        arrive_overseas = pipeline_overseas[0] if pipeline_overseas else 0
        on_hand += int(arrive_local + arrive_overseas)

        if pipeline_local:
            pipeline_local = pipeline_local[1:] + [0]
        if pipeline_overseas:
            pipeline_overseas = pipeline_overseas[1:] + [0]

        ctx = PolicyContext(
            week_index=week,
            on_hand_start=on_hand,
            backorder_start=backorder,
            pipeline_local=list(pipeline_local),
            pipeline_overseas=list(pipeline_overseas),
            overseas_available=(config.enabled_suppliers.use_overseas and not disrupted),
            horizon_weeks=horizon_weeks,
            use_local=config.enabled_suppliers.use_local,
            use_overseas=config.enabled_suppliers.use_overseas,
        )
        rec = policy.recommend(ctx, policy_params, config)

        accepted_local, accepted_overseas, pipeline_local, pipeline_overseas, _ = apply_orders_to_pipeline(
            pipeline_local=pipeline_local,
            pipeline_overseas=pipeline_overseas,
            order_local=rec.local,
            order_overseas=rec.overseas,
            config=config,
            overseas_available=(not disrupted),
            use_local=config.enabled_suppliers.use_local,
            use_overseas=config.enabled_suppliers.use_overseas,
        )

        demand = _sample_demand(rng, config, disrupted=disrupted)
        cost_breakdown = compute_week_cost(
            config,
            accepted_local=accepted_local,
            accepted_overseas=accepted_overseas,
            demand=demand,
            on_hand_start=on_hand,
            backorder_start=backorder,
        )
        total_cost += cost_breakdown.total

        on_hand, backorder = compute_end_state(
            on_hand_start=on_hand,
            backorder_start=backorder,
            demand=demand,
        )

        if disruption_remaining > 0:
            disruption_remaining -= 1

    return float(total_cost)


def simulate_policy(
    config: GameConfig,
    *,
    policy_name: str,
    policy_params: dict[str, float],
    n_runs: int,
    horizon_weeks: int,
    seed: int = 42,
) -> SimulationSummary:
    """Estimate policy performance over multiple Monte Carlo runs."""
    if n_runs < 1:
        raise ValueError("n_runs must be >= 1")
    if horizon_weeks < 1:
        raise ValueError("horizon_weeks must be >= 1")

    run_costs: list[float] = []
    for run_idx in range(n_runs):
        rng = np.random.default_rng(seed + run_idx)
        cost = _simulate_single_run(
            config,
            policy_name=policy_name,
            policy_params=policy_params,
            horizon_weeks=horizon_weeks,
            rng=rng,
        )
        run_costs.append(cost)

    mean_cost = float(np.mean(run_costs))
    std_cost = float(np.std(run_costs, ddof=0))
    return SimulationSummary(mean_total_cost=mean_cost, std_total_cost=std_cost, run_costs=run_costs)


def recommend_supplier_setup(
    config: GameConfig,
    *,
    n_runs: int,
    horizon_weeks: int,
    seed: int = 42,
) -> SupplierRecommendation:
    """Select the lowest expected-cost supplier setup via simulation."""
    candidates = [
        EnabledSuppliers(use_overseas=True, use_local=False),
        EnabledSuppliers(use_overseas=False, use_local=True),
        EnabledSuppliers(use_overseas=True, use_local=True),
    ]

    best: Optional[SupplierRecommendation] = None
    for idx, enabled in enumerate(candidates):
        cfg = replace(config, enabled_suppliers=enabled)
        cfg.validate()

        if enabled.use_local and enabled.use_overseas:
            policy_name = POLICY_DUAL_INDEX
        else:
            policy_name = POLICY_SINGLE_BASE_STOCK

        policy = get_policy(policy_name)
        params = policy.default_params(cfg)
        summary = simulate_policy(
            cfg,
            policy_name=policy_name,
            policy_params=params,
            n_runs=n_runs,
            horizon_weeks=horizon_weeks,
            seed=seed + 10_000 * idx,
        )

        candidate = SupplierRecommendation(
            use_overseas=enabled.use_overseas,
            use_local=enabled.use_local,
            policy_name=policy_name,
            policy_params=params,
            estimated_mean_cost=summary.mean_total_cost,
            estimated_std_cost=summary.std_total_cost,
        )
        if best is None or candidate.estimated_mean_cost < best.estimated_mean_cost:
            best = candidate

    assert best is not None
    return best
