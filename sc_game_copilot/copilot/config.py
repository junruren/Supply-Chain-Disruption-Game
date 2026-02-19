"""Configuration models and validation for the Supply Chain Copilot."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional

SCHEMA_VERSION = 1


@dataclass
class DemandConfig:
    """Demand distribution settings used by live play and simulation."""

    distribution: str = "normal"
    mean: float = 600.0
    stdev: float = 250.0
    disruption_mean_multiplier: float = 2.0
    truncate_at_zero: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DemandConfig":
        """Deserialize demand settings from a JSON-compatible dictionary."""
        return cls(
            distribution=str(data.get("distribution", "normal")),
            mean=float(data.get("mean", 600.0)),
            stdev=float(data.get("stdev", 250.0)),
            disruption_mean_multiplier=float(data.get("disruption_mean_multiplier", 2.0)),
            truncate_at_zero=bool(data.get("truncate_at_zero", True)),
        )

    def validate(self) -> None:
        """Validate demand configuration values."""
        if self.distribution.lower() != "normal":
            raise ValueError("Only normal demand distribution is supported in v1.")
        if self.mean < 0:
            raise ValueError("Demand mean must be >= 0.")
        if self.stdev < 0:
            raise ValueError("Demand stdev must be >= 0.")
        if self.disruption_mean_multiplier <= 0:
            raise ValueError("Disruption mean multiplier must be > 0.")


@dataclass
class SupplierConfig:
    """Supplier parameters shared by local and overseas channels."""

    setup_cost: float
    lead_time_weeks: int
    unit_cost: float
    capacity_per_week: Optional[int] = None
    disruption_prob_per_week: Optional[float] = None
    disruption_duration_weeks: Optional[int] = None

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, is_overseas: bool) -> "SupplierConfig":
        """Deserialize a supplier definition with channel-specific defaults."""
        return cls(
            setup_cost=float(data.get("setup_cost", 3000.0)),
            lead_time_weeks=int(data.get("lead_time_weeks", 3 if is_overseas else 1)),
            unit_cost=float(data.get("unit_cost", 5.0 if is_overseas else 6.5)),
            capacity_per_week=(
                None
                if data.get("capacity_per_week", None) is None
                else int(data.get("capacity_per_week"))
            ),
            disruption_prob_per_week=(
                float(data["disruption_prob_per_week"])
                if is_overseas and data.get("disruption_prob_per_week") is not None
                else (0.10 if is_overseas else None)
            ),
            disruption_duration_weeks=(
                int(data["disruption_duration_weeks"])
                if is_overseas and data.get("disruption_duration_weeks") is not None
                else (3 if is_overseas else None)
            ),
        )

    def validate(self, *, is_overseas: bool) -> None:
        """Validate supplier parameters, including disruption fields for overseas."""
        if self.setup_cost < 0:
            raise ValueError("Supplier setup cost must be >= 0.")
        if self.lead_time_weeks < 1:
            raise ValueError("Supplier lead time must be >= 1 week.")
        if self.unit_cost < 0:
            raise ValueError("Supplier unit cost must be >= 0.")
        if self.capacity_per_week is not None and self.capacity_per_week < 0:
            raise ValueError("Supplier capacity must be >= 0 when provided.")
        if is_overseas:
            prob = self.disruption_prob_per_week
            duration = self.disruption_duration_weeks
            if prob is None or prob < 0 or prob > 1:
                raise ValueError("Overseas disruption probability must be in [0, 1].")
            if duration is None or duration < 1:
                raise ValueError("Overseas disruption duration must be >= 1.")


@dataclass
class EnabledSuppliers:
    """Flags indicating which supplier channels are available to the player."""

    use_overseas: bool = True
    use_local: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EnabledSuppliers":
        """Deserialize enabled supplier flags from dictionary data."""
        return cls(
            use_overseas=bool(data.get("use_overseas", True)),
            use_local=bool(data.get("use_local", True)),
        )

    def validate(self) -> None:
        """Ensure that at least one supplier is enabled."""
        if not self.use_overseas and not self.use_local:
            raise ValueError("At least one supplier must be enabled.")


@dataclass
class GameConfig:
    """Top-level game configuration used to initialize a planning session."""

    review_period_weeks: int = 1
    initial_on_hand: int = 2000
    initial_backorder: int = 0
    holding_cost_per_unit_week: float = 1.0
    backorder_cost_per_unit_week: float = 2.5
    demand: DemandConfig = field(default_factory=DemandConfig)
    overseas: SupplierConfig = field(
        default_factory=lambda: SupplierConfig(
            setup_cost=3000.0,
            lead_time_weeks=3,
            unit_cost=5.0,
            capacity_per_week=None,
            disruption_prob_per_week=0.10,
            disruption_duration_weeks=3,
        )
    )
    local: SupplierConfig = field(
        default_factory=lambda: SupplierConfig(
            setup_cost=3000.0,
            lead_time_weeks=1,
            unit_cost=6.5,
            capacity_per_week=500,
            disruption_prob_per_week=None,
            disruption_duration_weeks=None,
        )
    )
    horizon_weeks: Optional[int] = None
    enabled_suppliers: EnabledSuppliers = field(default_factory=EnabledSuppliers)
    schema_version: int = SCHEMA_VERSION

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GameConfig":
        """Deserialize and validate a full game configuration."""
        cfg = cls(
            review_period_weeks=int(data.get("review_period_weeks", 1)),
            initial_on_hand=int(data.get("initial_on_hand", 2000)),
            initial_backorder=int(data.get("initial_backorder", 0)),
            holding_cost_per_unit_week=float(data.get("holding_cost_per_unit_week", 1.0)),
            backorder_cost_per_unit_week=float(data.get("backorder_cost_per_unit_week", 2.5)),
            demand=DemandConfig.from_dict(data.get("demand", {})),
            overseas=SupplierConfig.from_dict(data.get("overseas", {}), is_overseas=True),
            local=SupplierConfig.from_dict(data.get("local", {}), is_overseas=False),
            horizon_weeks=(
                None if data.get("horizon_weeks", None) is None else int(data.get("horizon_weeks"))
            ),
            enabled_suppliers=EnabledSuppliers.from_dict(data.get("enabled_suppliers", {})),
            schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
        )
        cfg.validate()
        return cfg

    @classmethod
    def practice_defaults(cls) -> "GameConfig":
        """Return a validated default configuration matching practice settings."""
        cfg = cls()
        cfg.validate()
        return cfg

    def to_dict(self) -> dict[str, Any]:
        """Serialize the configuration into a JSON-compatible dictionary."""
        return asdict(self)

    def validate(self) -> None:
        """Validate all top-level and nested configuration constraints."""
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported config schema_version={self.schema_version}. Expected {SCHEMA_VERSION}."
            )
        if self.review_period_weeks != 1:
            raise ValueError("v1 supports weekly review only (review_period_weeks must be 1).")
        if self.initial_on_hand < 0 or self.initial_backorder < 0:
            raise ValueError("Initial on-hand and backorder values must be >= 0.")
        if self.holding_cost_per_unit_week < 0 or self.backorder_cost_per_unit_week < 0:
            raise ValueError("Holding/backorder costs must be >= 0.")
        if self.horizon_weeks is not None and self.horizon_weeks < 1:
            raise ValueError("horizon_weeks must be >= 1 when provided.")
        self.enabled_suppliers.validate()
        self.demand.validate()
        self.overseas.validate(is_overseas=True)
        self.local.validate(is_overseas=False)


def config_from_json_dict(data: dict[str, Any]) -> GameConfig:
    """Backward-compatible helper for loading a ``GameConfig`` from JSON data."""
    return GameConfig.from_dict(data)
