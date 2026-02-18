from sc_game_copilot.copilot.config import GameConfig
from sc_game_copilot.copilot.policies import POLICY_DUAL_INDEX, PolicyContext, get_policy
from sc_game_copilot.copilot.state import (
    compute_end_state,
    finalize_week,
    initialize_session,
    lock_orders,
    start_week_receipt_and_shift,
)


def _next_week_recommendation(session, cfg, policy, params, *, overseas_available: bool):
    draft = start_week_receipt_and_shift(session)
    ctx = PolicyContext(
        week_index=session.week_index,
        on_hand_start=draft.on_hand_start,
        backorder_start=draft.backorder_start,
        pipeline_local=list(session.pipeline_local),
        pipeline_overseas=list(session.pipeline_overseas),
        overseas_available=overseas_available,
        horizon_weeks=None,
        use_local=cfg.enabled_suppliers.use_local,
        use_overseas=cfg.enabled_suppliers.use_overseas,
    )
    return policy.recommend(ctx, params, cfg)


def _advance_one_week_with_demand(session, cfg, *, demand: int, overseas_available: bool, disruption_remaining_input=None):
    draft = start_week_receipt_and_shift(session)
    lock_orders(
        session,
        cfg,
        on_hand_start=draft.on_hand_start,
        backorder_start=draft.backorder_start,
        overseas_available=overseas_available,
        disruption_remaining_input=disruption_remaining_input,
        orders_recommended={"local": 0, "overseas": 0},
        orders_submitted={"local": 0, "overseas": 0},
    )
    expected_on_hand_end, expected_backorder_end = compute_end_state(
        on_hand_start=draft.on_hand_start,
        backorder_start=draft.backorder_start,
        demand=demand,
    )
    finalize_week(
        session,
        cfg,
        demand_realized=demand,
        reported_on_hand_end=expected_on_hand_end,
        reported_backorder_end=expected_backorder_end,
        trust_mode="trust_copilot",
    )


def test_next_week_recommendation_changes_with_realized_demand():
    cfg = GameConfig.practice_defaults()
    policy = get_policy(POLICY_DUAL_INDEX)
    params = policy.default_params(cfg)

    session_low_demand = initialize_session(cfg, policy_name=POLICY_DUAL_INDEX, policy_params=params)
    session_high_demand = initialize_session(cfg, policy_name=POLICY_DUAL_INDEX, policy_params=params)

    _advance_one_week_with_demand(
        session_low_demand,
        cfg,
        demand=100,
        overseas_available=True,
    )
    _advance_one_week_with_demand(
        session_high_demand,
        cfg,
        demand=1800,
        overseas_available=True,
    )

    rec_low = _next_week_recommendation(
        session_low_demand,
        cfg,
        policy,
        params,
        overseas_available=True,
    )
    rec_high = _next_week_recommendation(
        session_high_demand,
        cfg,
        policy,
        params,
        overseas_available=True,
    )

    assert (rec_high.local + rec_high.overseas) > (rec_low.local + rec_low.overseas)


def test_disruption_status_blocks_overseas_recommendation_next_week():
    cfg = GameConfig.practice_defaults()
    policy = get_policy(POLICY_DUAL_INDEX)
    params = policy.default_params(cfg)

    session = initialize_session(cfg, policy_name=POLICY_DUAL_INDEX, policy_params=params)

    _advance_one_week_with_demand(
        session,
        cfg,
        demand=600,
        overseas_available=False,
        disruption_remaining_input=3,
    )

    # End-of-week update should carry disruption status forward.
    assert session.overseas_disruption_remaining == 2

    rec_blocked = _next_week_recommendation(
        session,
        cfg,
        policy,
        params,
        overseas_available=False,
    )

    # Control case: same state, but if marked available, overseas recommendation should be nonzero.
    rec_if_available = policy.recommend(
        PolicyContext(
            week_index=session.week_index,
            on_hand_start=session.active_week.on_hand_start,
            backorder_start=session.active_week.backorder_start,
            pipeline_local=list(session.pipeline_local),
            pipeline_overseas=list(session.pipeline_overseas),
            overseas_available=True,
            horizon_weeks=None,
            use_local=cfg.enabled_suppliers.use_local,
            use_overseas=cfg.enabled_suppliers.use_overseas,
        ),
        params,
        cfg,
    )

    assert rec_blocked.overseas == 0
    assert rec_if_available.overseas > 0
