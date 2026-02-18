from __future__ import annotations

from dataclasses import dataclass

from .config import GameConfig


@dataclass(frozen=True)
class WeekCostBreakdown:
    purchase_cost: float
    backorder_cost: float
    holding_cost: float

    @property
    def total(self) -> float:
        return self.purchase_cost + self.backorder_cost + self.holding_cost


def compute_week_cost(
    config: GameConfig,
    accepted_local: int,
    accepted_overseas: int,
    demand: int,
    on_hand_start: int,
    backorder_start: int,
) -> WeekCostBreakdown:
    """Compute weekly cost exactly as stated in the class handout."""
    purchase = (
        accepted_overseas * config.overseas.unit_cost
        + accepted_local * config.local.unit_cost
    )
    backorder = max(0, demand + backorder_start - on_hand_start) * config.backorder_cost_per_unit_week
    holding = max(0, on_hand_start - demand - backorder_start) * config.holding_cost_per_unit_week
    return WeekCostBreakdown(
        purchase_cost=float(purchase),
        backorder_cost=float(backorder),
        holding_cost=float(holding),
    )


def compute_setup_cost(config: GameConfig) -> float:
    setup = 0.0
    if config.enabled_suppliers.use_overseas:
        setup += float(config.overseas.setup_cost)
    if config.enabled_suppliers.use_local:
        setup += float(config.local.setup_cost)
    return setup
