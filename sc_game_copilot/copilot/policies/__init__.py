"""Policy registry and selection utilities."""

from __future__ import annotations

from .base import OrderRecommendation, PolicyContext, PolicyEngine
from .dual_index import DualIndexPolicy
from .single_base_stock import SingleBaseStockPolicy

POLICY_DUAL_INDEX = "dual_index"
POLICY_SINGLE_BASE_STOCK = "single_base_stock"

_POLICY_REGISTRY: dict[str, PolicyEngine] = {
    POLICY_DUAL_INDEX: DualIndexPolicy(),
    POLICY_SINGLE_BASE_STOCK: SingleBaseStockPolicy(),
}


def get_policy(name: str) -> PolicyEngine:
    """Return a policy engine instance by registry name."""
    if name not in _POLICY_REGISTRY:
        raise ValueError(f"Unknown policy engine: {name}")
    return _POLICY_REGISTRY[name]


def available_policies(use_local: bool, use_overseas: bool) -> list[str]:
    """List policy names valid for the current supplier enablement."""
    if use_local and use_overseas:
        return [POLICY_DUAL_INDEX]
    return [POLICY_DUAL_INDEX, POLICY_SINGLE_BASE_STOCK]


__all__ = [
    "OrderRecommendation",
    "PolicyContext",
    "PolicyEngine",
    "POLICY_DUAL_INDEX",
    "POLICY_SINGLE_BASE_STOCK",
    "available_policies",
    "get_policy",
]
