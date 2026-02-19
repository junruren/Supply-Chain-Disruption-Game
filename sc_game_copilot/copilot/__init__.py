"""Public package exports for the Copilot core engine."""

from .config import GameConfig
from .optimize import OptimizationResult, optimize_dual_index
from .simulation import SupplierRecommendation, recommend_supplier_setup, simulate_policy
from .state import GameSession, WeekRecord, finalize_week, initialize_session, lock_orders, start_week_receipt_and_shift

__all__ = [
    "GameConfig",
    "GameSession",
    "WeekRecord",
    "initialize_session",
    "start_week_receipt_and_shift",
    "lock_orders",
    "finalize_week",
    "simulate_policy",
    "recommend_supplier_setup",
    "SupplierRecommendation",
    "optimize_dual_index",
    "OptimizationResult",
]
