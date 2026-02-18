from sc_game_copilot.copilot.config import GameConfig
from sc_game_copilot.copilot.state import (
    finalize_week,
    initialize_session,
    lock_orders,
    start_week_receipt_and_shift,
)


def _prepare_locked_week():
    cfg = GameConfig.practice_defaults()
    session = initialize_session(
        cfg,
        policy_name="dual_index",
        policy_params={"S_total": 1, "s_fast": 1, "s_disrupt": 1},
    )
    start_week_receipt_and_shift(session)
    lock_orders(
        session,
        cfg,
        on_hand_start=100,
        backorder_start=0,
        overseas_available=True,
        disruption_remaining_input=None,
        orders_recommended={"local": 0, "overseas": 0},
        orders_submitted={"local": 0, "overseas": 0},
    )
    return cfg, session


def test_trust_game_overwrites_end_state():
    cfg, session = _prepare_locked_week()
    record, check, _ = finalize_week(
        session,
        cfg,
        demand_realized=10,
        reported_on_hand_end=55,
        reported_backorder_end=3,
        trust_mode="trust_game",
    )

    assert not check.matches
    assert record.on_hand_end == 55
    assert record.backorder_end == 3


def test_trust_copilot_keeps_expected_end_state():
    cfg, session = _prepare_locked_week()
    record, check, _ = finalize_week(
        session,
        cfg,
        demand_realized=10,
        reported_on_hand_end=55,
        reported_backorder_end=3,
        trust_mode="trust_copilot",
    )

    assert not check.matches
    assert record.on_hand_end == 90
    assert record.backorder_end == 0


def test_trust_game_resyncs_pipeline_with_reported_accepted():
    cfg, session = _prepare_locked_week()
    _, _, _ = finalize_week(
        session,
        cfg,
        demand_realized=10,
        reported_on_hand_end=90,
        reported_backorder_end=0,
        reported_accepted_local=12,
        reported_accepted_overseas=34,
        trust_mode="trust_game",
    )

    assert session.pipeline_local[-1] == 12
    assert session.pipeline_overseas[-1] == 34
