"""Single-channel base-stock policy used as a simpler fallback mode."""

from __future__ import annotations

import math
from statistics import NormalDist

from ..config import GameConfig
from .base import OrderRecommendation, PolicyContext, PolicyEngine, round_half_up


class SingleBaseStockPolicy(PolicyEngine):
    """Order-up-to policy for sessions using exactly one supplier channel."""

    name = "single_base_stock"

    def default_params(self, config: GameConfig) -> dict[str, float]:
        """Initialize base-stock level from periodic-review approximation."""
        b = config.backorder_cost_per_unit_week
        h = config.holding_cost_per_unit_week
        alpha = b / (b + h) if (b + h) > 0 else 0.5
        z = NormalDist().inv_cdf(min(max(alpha, 1e-6), 1 - 1e-6))

        if config.enabled_suppliers.use_local and not config.enabled_suppliers.use_overseas:
            lead_time = config.local.lead_time_weeks
        else:
            lead_time = config.overseas.lead_time_weeks

        mu = config.demand.mean
        sigma = config.demand.stdev
        b_init = (1 + lead_time) * mu + z * sigma * math.sqrt(1 + lead_time)
        return {"B": float(max(0.0, b_init))}

    def recommend(
        self,
        ctx: PolicyContext,
        params: dict[str, float],
        config: GameConfig,
    ) -> OrderRecommendation:
        """Recommend a single-channel replenishment quantity for the week."""
        warnings: list[str] = []
        b_target = float(params.get("B", 0.0))

        ip = ctx.inventory_position
        q_raw = max(0.0, b_target - ip)
        q = round_half_up(q_raw)

        q_local = 0
        q_overseas = 0

        if ctx.use_local and not ctx.use_overseas:
            q_local = q
            if config.local.capacity_per_week is not None and q_local > config.local.capacity_per_week:
                warnings.append(
                    f"Local order capped at capacity {config.local.capacity_per_week}."
                )
                q_local = int(config.local.capacity_per_week)
        elif ctx.use_overseas and not ctx.use_local:
            if not ctx.overseas_available:
                warnings.append("Overseas supplier disrupted/unavailable; overseas order forced to 0.")
            else:
                q_overseas = q
        else:
            # Defensive fallback for invalid use with two enabled suppliers.
            warnings.append("Single base-stock is intended for one enabled supplier; no order suggested.")

        details = {"IP": ip, "B": b_target, "q_raw": q_raw}
        return OrderRecommendation(local=q_local, overseas=q_overseas, details=details, warnings=warnings)
