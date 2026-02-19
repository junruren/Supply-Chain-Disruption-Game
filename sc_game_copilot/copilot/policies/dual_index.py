"""Dual-index base-stock policy for two-supplier weekly ordering."""

from __future__ import annotations

import math
from statistics import NormalDist

from ..config import GameConfig
from .base import OrderRecommendation, PolicyContext, PolicyEngine, round_half_up


class DualIndexPolicy(PolicyEngine):
    """Two-index policy balancing near-term responsiveness and total stock level."""

    name = "dual_index"

    def default_params(self, config: GameConfig) -> dict[str, float]:
        """Initialize dual-index targets from newsvendor/base-stock approximations."""
        b = config.backorder_cost_per_unit_week
        h = config.holding_cost_per_unit_week
        mu = config.demand.mean
        sigma = config.demand.stdev
        l_o = config.overseas.lead_time_weeks
        l_l = config.local.lead_time_weeks
        m = config.demand.disruption_mean_multiplier

        alpha_total = b / (b + h) if (b + h) > 0 else 0.5
        z = NormalDist().inv_cdf(min(max(alpha_total, 1e-6), 1 - 1e-6))

        s_total_init = (1 + l_o) * mu + z * sigma * math.sqrt(1 + l_o)

        delta_c = max(0.0, config.local.unit_cost - config.overseas.unit_cost)
        co_fast = h + delta_c
        alpha_fast = b / (b + co_fast) if (b + co_fast) > 0 else 0.5
        z_fast = NormalDist().inv_cdf(min(max(alpha_fast, 1e-6), 1 - 1e-6))
        s_fast_init = (1 + l_l) * mu + z_fast * sigma * math.sqrt(1 + l_l)

        mu_disrupt = mu * m
        s_disrupt_init = (1 + l_l) * mu_disrupt + z * sigma * math.sqrt(1 + l_l)

        return {
            "S_total": float(max(0.0, s_total_init)),
            "s_fast": float(max(0.0, s_fast_init)),
            "s_disrupt": float(max(0.0, s_disrupt_init)),
        }

    def recommend(
        self,
        ctx: PolicyContext,
        params: dict[str, float],
        config: GameConfig,
    ) -> OrderRecommendation:
        """Recommend local and overseas orders for the current week."""
        warnings: list[str] = []

        s_total = float(params.get("S_total", 0.0))
        s_fast = float(params.get("s_fast", 0.0))
        s_disrupt = float(params.get("s_disrupt", s_fast))

        ip = ctx.inventory_position
        ep = ctx.expedite_position

        local_target = s_disrupt if not ctx.overseas_available else s_fast
        q_local = 0
        q_local_raw = max(0.0, local_target - ep)
        if ctx.use_local:
            q_local = round_half_up(q_local_raw)
            if config.local.capacity_per_week is not None and q_local > config.local.capacity_per_week:
                warnings.append(
                    f"Local order capped at capacity {config.local.capacity_per_week}."
                )
                q_local = int(config.local.capacity_per_week)
        else:
            q_local = 0

        q_overseas = 0
        q_overseas_raw = 0.0
        if not ctx.use_overseas:
            q_overseas = 0
        elif not ctx.overseas_available:
            warnings.append("Overseas supplier disrupted/unavailable; overseas order forced to 0.")
            q_overseas = 0
        else:
            q_overseas_raw = max(0.0, s_total - (ip + q_local))
            q_overseas = round_half_up(q_overseas_raw)

        details = {
            "IP": ip,
            "EP": ep,
            "target_local": local_target,
            "S_total": s_total,
            "q_local_raw": q_local_raw,
            "q_overseas_raw": q_overseas_raw,
        }
        return OrderRecommendation(local=q_local, overseas=q_overseas, details=details, warnings=warnings)
