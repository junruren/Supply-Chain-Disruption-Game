from sc_game_copilot.copilot.config import GameConfig
from sc_game_copilot.copilot.policies import get_policy
from sc_game_copilot.copilot.simulation import simulate_policy


def test_simulation_seed_is_deterministic():
    cfg = GameConfig.practice_defaults()
    policy = get_policy("dual_index")
    params = policy.default_params(cfg)

    s1 = simulate_policy(
        cfg,
        policy_name="dual_index",
        policy_params=params,
        n_runs=10,
        horizon_weeks=12,
        seed=123,
    )
    s2 = simulate_policy(
        cfg,
        policy_name="dual_index",
        policy_params=params,
        n_runs=10,
        horizon_weeks=12,
        seed=123,
    )

    assert s1.mean_total_cost == s2.mean_total_cost
    assert s1.std_total_cost == s2.std_total_cost
    assert s1.run_costs == s2.run_costs
