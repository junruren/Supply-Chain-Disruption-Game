from sc_game_copilot.copilot.config import GameConfig
from sc_game_copilot.copilot.policies import (
    POLICY_DUAL_INDEX,
    POLICY_SINGLE_BASE_STOCK,
    PolicyContext,
    get_policy,
)


def _base_context(cfg: GameConfig, overseas_available: bool = True) -> PolicyContext:
    return PolicyContext(
        week_index=1,
        on_hand_start=500,
        backorder_start=100,
        pipeline_local=[0] * cfg.local.lead_time_weeks,
        pipeline_overseas=[0] * cfg.overseas.lead_time_weeks,
        overseas_available=overseas_available,
        horizon_weeks=None,
        use_local=cfg.enabled_suppliers.use_local,
        use_overseas=cfg.enabled_suppliers.use_overseas,
    )


def test_dual_index_forces_overseas_zero_when_disrupted():
    cfg = GameConfig.practice_defaults()
    policy = get_policy(POLICY_DUAL_INDEX)
    params = policy.default_params(cfg)

    rec = policy.recommend(_base_context(cfg, overseas_available=False), params, cfg)
    assert rec.overseas == 0


def test_dual_index_respects_local_capacity_cap():
    cfg = GameConfig.practice_defaults()
    policy = get_policy(POLICY_DUAL_INDEX)

    rec = policy.recommend(
        _base_context(cfg, overseas_available=True),
        params={"S_total": 5000, "s_fast": 10000, "s_disrupt": 10000},
        config=cfg,
    )

    assert rec.local == cfg.local.capacity_per_week


def test_single_base_stock_constrained_by_availability():
    cfg = GameConfig.practice_defaults()
    cfg.enabled_suppliers.use_local = False
    cfg.enabled_suppliers.use_overseas = True

    policy = get_policy(POLICY_SINGLE_BASE_STOCK)
    rec = policy.recommend(_base_context(cfg, overseas_available=False), {"B": 5000}, cfg)

    assert rec.overseas == 0
    assert rec.local == 0


def test_dual_index_does_not_block_overseas_for_horizon_value():
    cfg = GameConfig.practice_defaults()
    policy = get_policy(POLICY_DUAL_INDEX)
    params = {"S_total": 5000, "s_fast": 1000, "s_disrupt": 1200}

    ctx = PolicyContext(
        week_index=99,
        on_hand_start=100,
        backorder_start=0,
        pipeline_local=[0] * cfg.local.lead_time_weeks,
        pipeline_overseas=[0] * cfg.overseas.lead_time_weeks,
        overseas_available=True,
        horizon_weeks=1,  # legacy value should be ignored in recommendation logic
        use_local=cfg.enabled_suppliers.use_local,
        use_overseas=cfg.enabled_suppliers.use_overseas,
    )

    rec = policy.recommend(ctx, params, cfg)
    assert rec.overseas > 0
    assert all("horizon" not in warning.lower() for warning in rec.warnings)


def test_single_base_stock_does_not_block_overseas_for_horizon_value():
    cfg = GameConfig.practice_defaults()
    cfg.enabled_suppliers.use_local = False
    cfg.enabled_suppliers.use_overseas = True

    policy = get_policy(POLICY_SINGLE_BASE_STOCK)
    ctx = PolicyContext(
        week_index=99,
        on_hand_start=100,
        backorder_start=0,
        pipeline_local=[0] * cfg.local.lead_time_weeks,
        pipeline_overseas=[0] * cfg.overseas.lead_time_weeks,
        overseas_available=True,
        horizon_weeks=1,  # legacy value should be ignored in recommendation logic
        use_local=cfg.enabled_suppliers.use_local,
        use_overseas=cfg.enabled_suppliers.use_overseas,
    )

    rec = policy.recommend(ctx, {"B": 5000}, cfg)
    assert rec.overseas > 0
    assert all("horizon" not in warning.lower() for warning in rec.warnings)
