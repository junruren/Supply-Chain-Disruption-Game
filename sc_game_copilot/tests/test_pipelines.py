from sc_game_copilot.copilot.config import GameConfig
from sc_game_copilot.copilot.state import (
    initialize_session,
    start_week_receipt_and_shift,
)


def test_pipeline_shift_and_arrival_l1_l3():
    cfg = GameConfig.practice_defaults()
    session = initialize_session(cfg, policy_name="dual_index", policy_params={"S_total": 1, "s_fast": 1, "s_disrupt": 1})

    session.on_hand_start = 100
    session.pipeline_local = [7]
    session.pipeline_overseas = [10, 20, 30]

    draft = start_week_receipt_and_shift(session)

    assert draft.arrivals["local"] == 7
    assert draft.arrivals["overseas"] == 10
    assert session.on_hand_start == 117
    assert session.pipeline_local == [0]
    assert session.pipeline_overseas == [20, 30, 0]


def test_start_week_is_idempotent_with_active_draft():
    cfg = GameConfig.practice_defaults()
    session = initialize_session(cfg, policy_name="dual_index", policy_params={"S_total": 1, "s_fast": 1, "s_disrupt": 1})

    session.on_hand_start = 50
    session.pipeline_local = [5]
    session.pipeline_overseas = [6, 7, 8]

    first = start_week_receipt_and_shift(session)
    second = start_week_receipt_and_shift(session)

    assert first is second
    assert session.on_hand_start == 61
    assert session.pipeline_local == [0]
    assert session.pipeline_overseas == [7, 8, 0]
