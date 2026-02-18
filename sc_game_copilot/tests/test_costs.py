from sc_game_copilot.copilot.config import GameConfig
from sc_game_copilot.copilot.cost import compute_week_cost
from sc_game_copilot.copilot.state import (
    finalize_week,
    initialize_session,
    lock_orders,
    start_week_receipt_and_shift,
)


def test_week_cost_matches_handout_formula():
    cfg = GameConfig.practice_defaults()

    breakdown = compute_week_cost(
        cfg,
        accepted_local=100,
        accepted_overseas=200,
        demand=700,
        on_hand_start=800,
        backorder_start=50,
    )

    expected_purchase = 100 * 6.5 + 200 * 5.0
    expected_backorder = max(0, 700 + 50 - 800) * 2.5
    expected_holding = max(0, 800 - 700 - 50) * 1.0
    expected_total = expected_purchase + expected_backorder + expected_holding

    assert breakdown.purchase_cost == expected_purchase
    assert breakdown.backorder_cost == expected_backorder
    assert breakdown.holding_cost == expected_holding
    assert breakdown.total == expected_total


def test_setup_cost_included_once_on_session_start():
    cfg = GameConfig.practice_defaults()
    session = initialize_session(
        cfg,
        policy_name="dual_index",
        policy_params={"S_total": 1, "s_fast": 1, "s_disrupt": 1},
    )

    initial_cumulative = session.cumulative_cost
    assert initial_cumulative == cfg.overseas.setup_cost + cfg.local.setup_cost

    start_week_receipt_and_shift(session)
    lock_orders(
        session,
        cfg,
        on_hand_start=session.active_week.on_hand_start,
        backorder_start=session.active_week.backorder_start,
        overseas_available=True,
        disruption_remaining_input=None,
        orders_recommended={"local": 10, "overseas": 20},
        orders_submitted={"local": 10, "overseas": 20},
    )

    record, _, _ = finalize_week(
        session,
        cfg,
        demand_realized=500,
        reported_on_hand_end=0,
        reported_backorder_end=0,
        trust_mode="trust_copilot",
    )

    assert record.setup_cost_component == 0.0
    assert session.cumulative_cost > initial_cumulative
