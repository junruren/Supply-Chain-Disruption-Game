"""Session state transitions for weekly gameplay and reconciliation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional

from .config import GameConfig
from .cost import WeekCostBreakdown, compute_setup_cost, compute_week_cost
from .validation import ConsistencyCheck, reconcile_state, validate_consistency


@dataclass
class WeekDraft:
    """Mutable draft of the currently open week prior to finalization."""

    week: int
    on_hand_start: int
    backorder_start: int
    arrivals: dict[str, int]
    pipeline_before: dict[str, list[int]]
    overseas_available: bool = True
    disruption_remaining_input: Optional[int] = None
    orders_recommended: dict[str, int] = field(
        default_factory=lambda: {"local": 0, "overseas": 0}
    )
    orders_submitted: dict[str, int] = field(
        default_factory=lambda: {"local": 0, "overseas": 0}
    )
    orders_accepted: dict[str, int] = field(
        default_factory=lambda: {"local": 0, "overseas": 0}
    )
    orders_locked: bool = False


@dataclass
class WeekRecord:
    """Immutable historical record for one completed game week."""

    week: int
    orders_recommended: dict[str, int]
    orders_submitted: dict[str, int]
    orders_accepted: dict[str, int]
    on_hand_start: int
    backorder_start: int
    pipeline_before: dict[str, list[int]]
    disruption_status: dict[str, Any]
    demand_realized: int
    on_hand_end: int
    backorder_end: int
    week_cost: float
    cumulative_cost: float
    setup_cost_component: float = 0.0
    discrepancy: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the weekly record into JSON-compatible data."""
        return asdict(self)


@dataclass
class GameSession:
    """Persistent session state tracked across all weeks in one game."""

    week_index: int
    on_hand_start: int
    backorder_start: int
    pipeline_overseas: list[int]
    pipeline_local: list[int]
    overseas_disruption_remaining: int
    history: list[WeekRecord] = field(default_factory=list)
    policy_state: dict[str, Any] = field(default_factory=dict)
    cumulative_cost: float = 0.0
    setup_cost_total: float = 0.0
    active_week: Optional[WeekDraft] = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize full session state, including history and active draft."""
        return {
            "week_index": self.week_index,
            "on_hand_start": self.on_hand_start,
            "backorder_start": self.backorder_start,
            "pipeline_overseas": self.pipeline_overseas,
            "pipeline_local": self.pipeline_local,
            "overseas_disruption_remaining": self.overseas_disruption_remaining,
            "history": [record.to_dict() for record in self.history],
            "policy_state": self.policy_state,
            "cumulative_cost": self.cumulative_cost,
            "setup_cost_total": self.setup_cost_total,
            "active_week": asdict(self.active_week) if self.active_week is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], config: GameConfig) -> "GameSession":
        """Deserialize session state and validate pipeline lengths."""
        history = [WeekRecord(**entry) for entry in data.get("history", [])]
        active_week_data = data.get("active_week")
        active_week = WeekDraft(**active_week_data) if active_week_data is not None else None

        session = cls(
            week_index=int(data.get("week_index", 1)),
            on_hand_start=int(data.get("on_hand_start", config.initial_on_hand)),
            backorder_start=int(data.get("backorder_start", config.initial_backorder)),
            pipeline_overseas=[int(v) for v in data.get("pipeline_overseas", [0] * config.overseas.lead_time_weeks)],
            pipeline_local=[int(v) for v in data.get("pipeline_local", [0] * config.local.lead_time_weeks)],
            overseas_disruption_remaining=int(data.get("overseas_disruption_remaining", 0)),
            history=history,
            policy_state=dict(data.get("policy_state", {})),
            cumulative_cost=float(data.get("cumulative_cost", 0.0)),
            setup_cost_total=float(data.get("setup_cost_total", 0.0)),
            active_week=active_week,
        )
        _validate_pipeline_lengths(session, config)
        return session


def _validate_pipeline_lengths(session: GameSession, config: GameConfig) -> None:
    """Ensure pipeline arrays match configured lead times."""
    if len(session.pipeline_local) != config.local.lead_time_weeks:
        raise ValueError(
            f"Local pipeline length {len(session.pipeline_local)} does not match lead time {config.local.lead_time_weeks}."
        )
    if len(session.pipeline_overseas) != config.overseas.lead_time_weeks:
        raise ValueError(
            "Overseas pipeline length "
            f"{len(session.pipeline_overseas)} does not match lead time {config.overseas.lead_time_weeks}."
        )


def initialize_session(
    config: GameConfig,
    *,
    policy_name: str,
    policy_params: dict[str, float],
) -> GameSession:
    """Create a fresh session at week 1 using validated configuration."""
    config.validate()
    setup_cost = compute_setup_cost(config)
    return GameSession(
        week_index=1,
        on_hand_start=config.initial_on_hand,
        backorder_start=config.initial_backorder,
        pipeline_overseas=[0 for _ in range(config.overseas.lead_time_weeks)],
        pipeline_local=[0 for _ in range(config.local.lead_time_weeks)],
        overseas_disruption_remaining=0,
        history=[],
        policy_state={"name": policy_name, "params": dict(policy_params)},
        cumulative_cost=setup_cost,
        setup_cost_total=setup_cost,
        active_week=None,
    )


def _shift_pipeline(pipeline: list[int]) -> tuple[int, list[int]]:
    """Pop this week's arrival and shift pipeline one week closer to arrival."""
    if not pipeline:
        return 0, []
    arrival = int(pipeline[0])
    shifted = [int(v) for v in pipeline[1:]] + [0]
    return arrival, shifted


def start_week_receipt_and_shift(session: GameSession) -> WeekDraft:
    """Idempotent week opener to avoid duplicate shifts from Streamlit reruns."""
    if session.active_week is not None:
        return session.active_week

    arrive_local, shifted_local = _shift_pipeline(session.pipeline_local)
    arrive_overseas, shifted_overseas = _shift_pipeline(session.pipeline_overseas)

    session.pipeline_local = shifted_local
    session.pipeline_overseas = shifted_overseas
    session.on_hand_start += arrive_local + arrive_overseas

    draft = WeekDraft(
        week=session.week_index,
        on_hand_start=session.on_hand_start,
        backorder_start=session.backorder_start,
        arrivals={"local": arrive_local, "overseas": arrive_overseas},
        pipeline_before={
            "local": list(session.pipeline_local),
            "overseas": list(session.pipeline_overseas),
        },
    )
    session.active_week = draft
    return draft


def update_active_week_inputs(
    session: GameSession,
    *,
    on_hand_start: int,
    backorder_start: int,
    overseas_available: bool,
    disruption_remaining_input: Optional[int],
) -> None:
    """Apply user-entered week-start values to the active week draft."""
    if session.active_week is None:
        raise ValueError("No active week is open. Call start_week_receipt_and_shift first.")

    session.active_week.on_hand_start = int(on_hand_start)
    session.active_week.backorder_start = int(backorder_start)
    session.active_week.overseas_available = bool(overseas_available)
    session.active_week.disruption_remaining_input = (
        None if disruption_remaining_input is None else int(disruption_remaining_input)
    )


def apply_orders_to_pipeline(
    *,
    pipeline_local: list[int],
    pipeline_overseas: list[int],
    order_local: int,
    order_overseas: int,
    config: GameConfig,
    overseas_available: bool,
    use_local: bool,
    use_overseas: bool,
) -> tuple[int, int, list[int], list[int], list[str]]:
    """Apply order constraints and write accepted quantities into pipeline tails."""
    warnings: list[str] = []

    local_order = max(0, int(order_local))
    overseas_order = max(0, int(order_overseas))

    if not use_local:
        accepted_local = 0
    else:
        accepted_local = local_order
        if config.local.capacity_per_week is not None and accepted_local > config.local.capacity_per_week:
            warnings.append(
                f"Local submitted order exceeded capacity and was capped to {config.local.capacity_per_week}."
            )
            accepted_local = int(config.local.capacity_per_week)

    if not use_overseas:
        accepted_overseas = 0
    elif not overseas_available:
        accepted_overseas = 0
        if overseas_order > 0:
            warnings.append("Overseas submitted order rejected because supplier is disrupted/unavailable.")
    else:
        accepted_overseas = overseas_order

    new_local = list(pipeline_local)
    new_overseas = list(pipeline_overseas)
    if new_local:
        new_local[-1] = int(accepted_local)
    if new_overseas:
        new_overseas[-1] = int(accepted_overseas)

    return int(accepted_local), int(accepted_overseas), new_local, new_overseas, warnings


def lock_orders(
    session: GameSession,
    config: GameConfig,
    *,
    on_hand_start: int,
    backorder_start: int,
    overseas_available: bool,
    disruption_remaining_input: Optional[int],
    orders_recommended: dict[str, int],
    orders_submitted: dict[str, int],
) -> list[str]:
    """Lock submitted orders for the active week and update pipeline state."""
    if session.active_week is None:
        start_week_receipt_and_shift(session)

    update_active_week_inputs(
        session,
        on_hand_start=on_hand_start,
        backorder_start=backorder_start,
        overseas_available=overseas_available,
        disruption_remaining_input=disruption_remaining_input,
    )
    assert session.active_week is not None

    accepted_local, accepted_overseas, new_local, new_overseas, warnings = apply_orders_to_pipeline(
        pipeline_local=session.pipeline_local,
        pipeline_overseas=session.pipeline_overseas,
        order_local=int(orders_submitted.get("local", 0)),
        order_overseas=int(orders_submitted.get("overseas", 0)),
        config=config,
        overseas_available=overseas_available,
        use_local=config.enabled_suppliers.use_local,
        use_overseas=config.enabled_suppliers.use_overseas,
    )

    session.pipeline_local = new_local
    session.pipeline_overseas = new_overseas

    session.active_week.orders_recommended = {
        "local": int(orders_recommended.get("local", 0)),
        "overseas": int(orders_recommended.get("overseas", 0)),
    }
    session.active_week.orders_submitted = {
        "local": int(orders_submitted.get("local", 0)),
        "overseas": int(orders_submitted.get("overseas", 0)),
    }
    session.active_week.orders_accepted = {
        "local": int(accepted_local),
        "overseas": int(accepted_overseas),
    }
    session.active_week.orders_locked = True

    return warnings


def compute_end_state(
    *,
    on_hand_start: int,
    backorder_start: int,
    demand: int,
) -> tuple[int, int]:
    """Compute end-of-week on-hand and backorder values from realized demand."""
    on_hand_end = max(0, int(on_hand_start) - (int(demand) + int(backorder_start)))
    backorder_end = max(0, (int(demand) + int(backorder_start)) - int(on_hand_start))
    return on_hand_end, backorder_end


def _advance_disruption_state(session: GameSession, config: GameConfig, draft: WeekDraft) -> None:
    """Update disruption countdown after week finalization."""
    if draft.disruption_remaining_input is not None:
        if draft.overseas_available:
            session.overseas_disruption_remaining = 0
        else:
            session.overseas_disruption_remaining = max(0, int(draft.disruption_remaining_input) - 1)
        return

    if draft.overseas_available:
        session.overseas_disruption_remaining = 0
        return

    if session.overseas_disruption_remaining > 0:
        session.overseas_disruption_remaining -= 1
    else:
        # If user marks disrupted but no remaining was provided, assume this is week 1 of a disruption.
        duration = int(config.overseas.disruption_duration_weeks or 1)
        session.overseas_disruption_remaining = max(0, duration - 1)


def finalize_week(
    session: GameSession,
    config: GameConfig,
    *,
    demand_realized: int,
    reported_on_hand_end: int,
    reported_backorder_end: int,
    reported_accepted_local: Optional[int] = None,
    reported_accepted_overseas: Optional[int] = None,
    trust_mode: str = "trust_game",
    reported_week_cost: Optional[float] = None,
    reported_cumulative_cost: Optional[float] = None,
) -> tuple[WeekRecord, ConsistencyCheck, WeekCostBreakdown]:
    """Finalize active week, reconcile values, and advance session to next week."""
    if session.active_week is None:
        raise ValueError("No active week to finalize.")
    if not session.active_week.orders_locked:
        raise ValueError("Orders must be locked before finalizing a week.")

    draft = session.active_week
    expected_on_hand_end, expected_backorder_end = compute_end_state(
        on_hand_start=draft.on_hand_start,
        backorder_start=draft.backorder_start,
        demand=int(demand_realized),
    )

    expected_accepted_local = int(draft.orders_accepted["local"])
    expected_accepted_overseas = int(draft.orders_accepted["overseas"])

    check = validate_consistency(
        expected_on_hand_end=expected_on_hand_end,
        expected_backorder_end=expected_backorder_end,
        reported_on_hand_end=int(reported_on_hand_end),
        reported_backorder_end=int(reported_backorder_end),
        expected_accepted_local=expected_accepted_local,
        expected_accepted_overseas=expected_accepted_overseas,
        reported_accepted_local=reported_accepted_local,
        reported_accepted_overseas=reported_accepted_overseas,
    )

    accepted_local_final = (
        expected_accepted_local
        if (reported_accepted_local is None or trust_mode == "trust_copilot")
        else int(reported_accepted_local)
    )
    accepted_overseas_final = (
        expected_accepted_overseas
        if (reported_accepted_overseas is None or trust_mode == "trust_copilot")
        else int(reported_accepted_overseas)
    )

    if trust_mode == "trust_game":
        if session.pipeline_local:
            session.pipeline_local[-1] = int(accepted_local_final)
        if session.pipeline_overseas:
            session.pipeline_overseas[-1] = int(accepted_overseas_final)

    final_on_hand_end, final_backorder_end = reconcile_state(
        expected_on_hand_end=expected_on_hand_end,
        expected_backorder_end=expected_backorder_end,
        reported_on_hand_end=int(reported_on_hand_end),
        reported_backorder_end=int(reported_backorder_end),
        trust_mode=trust_mode,
    )

    breakdown = compute_week_cost(
        config,
        accepted_local=accepted_local_final,
        accepted_overseas=accepted_overseas_final,
        demand=int(demand_realized),
        on_hand_start=draft.on_hand_start,
        backorder_start=draft.backorder_start,
    )

    week_cost = (
        float(reported_week_cost)
        if (reported_week_cost is not None and trust_mode == "trust_game")
        else float(breakdown.total)
    )

    if reported_cumulative_cost is not None and trust_mode == "trust_game":
        cumulative_cost = float(reported_cumulative_cost)
    else:
        cumulative_cost = float(session.cumulative_cost + week_cost)

    record = WeekRecord(
        week=draft.week,
        orders_recommended=dict(draft.orders_recommended),
        orders_submitted=dict(draft.orders_submitted),
        orders_accepted={"local": accepted_local_final, "overseas": accepted_overseas_final},
        on_hand_start=draft.on_hand_start,
        backorder_start=draft.backorder_start,
        pipeline_before={
            "local": list(draft.pipeline_before["local"]),
            "overseas": list(draft.pipeline_before["overseas"]),
        },
        disruption_status={
            "overseas_available": draft.overseas_available,
            "overseas_disruption_remaining_input": draft.disruption_remaining_input,
        },
        demand_realized=int(demand_realized),
        on_hand_end=final_on_hand_end,
        backorder_end=final_backorder_end,
        week_cost=week_cost,
        cumulative_cost=cumulative_cost,
        setup_cost_component=0.0,
        discrepancy={"matches": check.matches, "mismatches": list(check.mismatches)},
    )

    session.history.append(record)
    session.on_hand_start = int(final_on_hand_end)
    session.backorder_start = int(final_backorder_end)
    session.cumulative_cost = float(cumulative_cost)
    _advance_disruption_state(session, config, draft)
    session.week_index += 1
    session.active_week = None

    return record, check, breakdown
