from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from ..config import GameConfig


def round_half_up(value: float) -> int:
    if value <= 0:
        return 0
    return int(math.floor(value + 0.5))


@dataclass(frozen=True)
class PolicyContext:
    week_index: int
    on_hand_start: int
    backorder_start: int
    pipeline_local: list[int]
    pipeline_overseas: list[int]
    overseas_available: bool
    horizon_weeks: Optional[int]
    use_local: bool
    use_overseas: bool

    @property
    def net_on_hand(self) -> int:
        return self.on_hand_start - self.backorder_start

    @property
    def inventory_position(self) -> int:
        return self.net_on_hand + sum(self.pipeline_local) + sum(self.pipeline_overseas)

    @property
    def expedite_position(self) -> int:
        return self.net_on_hand + sum(self.pipeline_local)


@dataclass(frozen=True)
class OrderRecommendation:
    local: int
    overseas: int
    details: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class PolicyEngine(ABC):
    name: str

    @abstractmethod
    def default_params(self, config: GameConfig) -> dict[str, float]:
        raise NotImplementedError

    @abstractmethod
    def recommend(
        self,
        ctx: PolicyContext,
        params: dict[str, float],
        config: GameConfig,
    ) -> OrderRecommendation:
        raise NotImplementedError
