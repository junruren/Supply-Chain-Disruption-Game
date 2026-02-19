"""Streamlit UI for the Supply Chain Disruption Game Copilot."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any, Optional

import pandas as pd
import streamlit as st

from copilot.config import EnabledSuppliers, GameConfig, SCHEMA_VERSION
from copilot.cost import compute_week_cost
from copilot.optimize import optimize_dual_index
from copilot.policies import (
    POLICY_DUAL_INDEX,
    POLICY_SINGLE_BASE_STOCK,
    PolicyContext,
    available_policies,
    get_policy,
)
from copilot.simulation import recommend_supplier_setup
from copilot.state import (
    GameSession,
    compute_end_state,
    finalize_week,
    initialize_session,
    lock_orders,
    start_week_receipt_and_shift,
)
from copilot.validation import compare_pipelines, validate_consistency

SCREENS = ["Setup / Config", "Order Decision", "Week Results", "History & Export"]


def _init_state() -> None:
    """Initialize required Streamlit session keys with safe defaults."""
    if "config" not in st.session_state:
        st.session_state.config = GameConfig.practice_defaults()
    if "policy_name" not in st.session_state:
        st.session_state.policy_name = POLICY_DUAL_INDEX
    if "policy_params" not in st.session_state:
        policy = get_policy(st.session_state.policy_name)
        st.session_state.policy_params = policy.default_params(st.session_state.config)
    if "session" not in st.session_state:
        st.session_state.session = None
    if "rng_seed" not in st.session_state:
        st.session_state.rng_seed = 42
    if "tune_horizon_weeks" not in st.session_state:
        st.session_state.tune_horizon_weeks = 52
    if "active_screen" not in st.session_state:
        st.session_state.active_screen = "Setup / Config"


def _safe_rerun() -> None:
    """Rerun the Streamlit app using available API across versions."""
    if hasattr(st, "rerun"):
        st.rerun()
    st.experimental_rerun()


def _sync_policy_state() -> None:
    """Ensure selected policy is valid for currently enabled suppliers."""
    cfg: GameConfig = st.session_state.config
    allowed = available_policies(
        use_local=cfg.enabled_suppliers.use_local,
        use_overseas=cfg.enabled_suppliers.use_overseas,
    )
    if st.session_state.policy_name not in allowed:
        st.session_state.policy_name = allowed[0]
        st.session_state.policy_params = get_policy(allowed[0]).default_params(cfg)


def _bundle_for_download() -> dict[str, Any]:
    """Build a portable JSON bundle for session export."""
    cfg: GameConfig = st.session_state.config
    session: Optional[GameSession] = st.session_state.session
    return {
        "schema_version": SCHEMA_VERSION,
        "config": cfg.to_dict(),
        "session": session.to_dict() if session is not None else None,
        "policy_name": st.session_state.policy_name,
        "policy_params": st.session_state.policy_params,
        "rng_seed": st.session_state.rng_seed,
        "tune_horizon_weeks": st.session_state.tune_horizon_weeks,
    }


def _load_bundle(bundle: dict[str, Any]) -> None:
    """Restore config/session/policy state from an exported bundle."""
    cfg = GameConfig.from_dict(bundle.get("config", {}))
    policy_name = str(bundle.get("policy_name", POLICY_DUAL_INDEX))
    policy_params = dict(bundle.get("policy_params", {}))
    session_data = bundle.get("session")

    st.session_state.config = cfg
    st.session_state.policy_name = policy_name
    st.session_state.policy_params = policy_params
    st.session_state.rng_seed = int(bundle.get("rng_seed", 42))
    st.session_state.tune_horizon_weeks = int(bundle.get("tune_horizon_weeks", 52) or 52)
    st.session_state.session = (
        None if session_data is None else GameSession.from_dict(session_data, cfg)
    )
    _sync_policy_state()


def _flatten_history(session: GameSession) -> pd.DataFrame:
    """Convert weekly history records into a flat dataframe for display/export."""
    rows: list[dict[str, Any]] = []
    for rec in session.history:
        rows.append(
            {
                "week": rec.week,
                "recommended_local": rec.orders_recommended["local"],
                "recommended_overseas": rec.orders_recommended["overseas"],
                "submitted_local": rec.orders_submitted["local"],
                "submitted_overseas": rec.orders_submitted["overseas"],
                "accepted_local": rec.orders_accepted["local"],
                "accepted_overseas": rec.orders_accepted["overseas"],
                "on_hand_start": rec.on_hand_start,
                "backorder_start": rec.backorder_start,
                "demand_realized": rec.demand_realized,
                "on_hand_end": rec.on_hand_end,
                "backorder_end": rec.backorder_end,
                "week_cost": rec.week_cost,
                "cumulative_cost": rec.cumulative_cost,
                "discrepancy_matches": rec.discrepancy.get("matches", True),
                "discrepancy_messages": " | ".join(rec.discrepancy.get("mismatches", [])),
            }
        )
    return pd.DataFrame(rows)


def _render_sidebar() -> None:
    """Render sidebar controls for load/save, policy selection, and quick state view."""
    st.sidebar.title("Copilot")

    cfg: GameConfig = st.session_state.config
    session: Optional[GameSession] = st.session_state.session

    uploaded_cfg = st.sidebar.file_uploader("Load config JSON", type=["json"], key="cfg_loader")
    if st.sidebar.button("Apply Loaded Config", use_container_width=True):
        if uploaded_cfg is None:
            st.sidebar.warning("Upload a config JSON first.")
        else:
            try:
                data = json.loads(uploaded_cfg.getvalue().decode("utf-8"))
                st.session_state.config = GameConfig.from_dict(data)
                _sync_policy_state()
                st.sidebar.success("Config loaded.")
            except Exception as exc:  # noqa: BLE001
                st.sidebar.error(f"Failed to load config: {exc}")

    config_payload = json.dumps(cfg.to_dict(), indent=2)
    st.sidebar.download_button(
        "Save config JSON",
        data=config_payload,
        file_name="sc_game_config.json",
        mime="application/json",
        use_container_width=True,
    )

    uploaded_session = st.sidebar.file_uploader("Load session JSON", type=["json"], key="session_loader")
    if st.sidebar.button("Apply Loaded Session", use_container_width=True):
        if uploaded_session is None:
            st.sidebar.warning("Upload a session JSON first.")
        else:
            try:
                data = json.loads(uploaded_session.getvalue().decode("utf-8"))
                _load_bundle(data)
                st.sidebar.success("Session loaded.")
            except Exception as exc:  # noqa: BLE001
                st.sidebar.error(f"Failed to load session: {exc}")

    session_payload = json.dumps(_bundle_for_download(), indent=2)
    st.sidebar.download_button(
        "Save session JSON",
        data=session_payload,
        file_name="sc_game_session.json",
        mime="application/json",
        use_container_width=True,
    )

    st.sidebar.divider()
    allowed = available_policies(
        use_local=cfg.enabled_suppliers.use_local,
        use_overseas=cfg.enabled_suppliers.use_overseas,
    )
    current = st.session_state.policy_name
    index = allowed.index(current) if current in allowed else 0
    selected = st.sidebar.selectbox("Policy", allowed, index=index)
    if selected != st.session_state.policy_name:
        st.session_state.policy_name = selected
        st.session_state.policy_params = get_policy(selected).default_params(cfg)

    st.sidebar.divider()
    st.sidebar.subheader("Quick View")
    if session is None:
        st.sidebar.caption("No active session")
    else:
        st.sidebar.write(f"Week: {session.week_index}")
        st.sidebar.write(f"Cumulative cost: {session.cumulative_cost:,.2f}")
        st.sidebar.write(f"Setup cost included: {session.setup_cost_total:,.2f}")
        st.sidebar.write(f"Overseas disruption remaining: {session.overseas_disruption_remaining}")
        st.sidebar.write(f"Pipeline Local: {session.pipeline_local}")
        st.sidebar.write(f"Pipeline Overseas: {session.pipeline_overseas}")


def _render_setup_tab() -> None:
    """Render setup/configuration UI, policy tuning, and session start actions."""
    cfg: GameConfig = st.session_state.config

    st.subheader("Setup / Config")
    with st.form("config_form"):
        c1, c2, c3 = st.columns(3)
        with c1:
            initial_on_hand = st.number_input("Initial on-hand", min_value=0, value=int(cfg.initial_on_hand), step=1)
            initial_backorder = st.number_input(
                "Initial backorder", min_value=0, value=int(cfg.initial_backorder), step=1
            )
            holding_cost = st.number_input(
                "Holding cost/unit/week", min_value=0.0, value=float(cfg.holding_cost_per_unit_week), step=0.1
            )
            backorder_cost = st.number_input(
                "Backorder cost/unit/week", min_value=0.0, value=float(cfg.backorder_cost_per_unit_week), step=0.1
            )
        with c2:
            demand_mean = st.number_input("Demand mean", min_value=0.0, value=float(cfg.demand.mean), step=1.0)
            demand_stdev = st.number_input("Demand stdev", min_value=0.0, value=float(cfg.demand.stdev), step=1.0)
            demand_multiplier = st.number_input(
                "Disruption demand multiplier",
                min_value=0.01,
                value=float(cfg.demand.disruption_mean_multiplier),
                step=0.1,
            )
            truncate_zero = st.checkbox("Truncate simulated demand at zero", value=bool(cfg.demand.truncate_at_zero))
        with c3:
            st.caption("Planning assumption: no fixed game horizon (long-run policy mode).")
            use_overseas = st.checkbox("Enable Overseas supplier", value=bool(cfg.enabled_suppliers.use_overseas))
            use_local = st.checkbox("Enable Local supplier", value=bool(cfg.enabled_suppliers.use_local))

        st.markdown("#### Overseas Supplier")
        o1, o2, o3 = st.columns(3)
        with o1:
            over_setup = st.number_input("Overseas setup cost", min_value=0.0, value=float(cfg.overseas.setup_cost), step=100.0)
            over_lead = st.number_input("Overseas lead time (weeks)", min_value=1, value=int(cfg.overseas.lead_time_weeks), step=1)
        with o2:
            over_unit_cost = st.number_input(
                "Overseas unit cost", min_value=0.0, value=float(cfg.overseas.unit_cost), step=0.1
            )
            over_disrupt_prob = st.number_input(
                "Overseas disruption probability/week",
                min_value=0.0,
                max_value=1.0,
                value=float(cfg.overseas.disruption_prob_per_week or 0.10),
                step=0.01,
            )
        with o3:
            over_disrupt_duration = st.number_input(
                "Overseas disruption duration (weeks)",
                min_value=1,
                value=int(cfg.overseas.disruption_duration_weeks or 3),
                step=1,
            )
            st.caption("Overseas capacity is unlimited in v1.")

        st.markdown("#### Local Supplier")
        l1, l2, l3 = st.columns(3)
        with l1:
            local_setup = st.number_input("Local setup cost", min_value=0.0, value=float(cfg.local.setup_cost), step=100.0)
            local_lead = st.number_input("Local lead time (weeks)", min_value=1, value=int(cfg.local.lead_time_weeks), step=1)
        with l2:
            local_unit_cost = st.number_input(
                "Local unit cost", min_value=0.0, value=float(cfg.local.unit_cost), step=0.1
            )
            local_capacity = st.number_input(
                "Local capacity/week", min_value=0, value=int(cfg.local.capacity_per_week or 0), step=1
            )
        with l3:
            rng_seed = st.number_input("Default RNG seed", min_value=0, value=int(st.session_state.rng_seed), step=1)

        apply_cfg = st.form_submit_button("Apply config changes")

    if apply_cfg:
        try:
            new_cfg = GameConfig(
                review_period_weeks=1,
                initial_on_hand=int(initial_on_hand),
                initial_backorder=int(initial_backorder),
                holding_cost_per_unit_week=float(holding_cost),
                backorder_cost_per_unit_week=float(backorder_cost),
                demand=replace(
                    cfg.demand,
                    mean=float(demand_mean),
                    stdev=float(demand_stdev),
                    disruption_mean_multiplier=float(demand_multiplier),
                    truncate_at_zero=bool(truncate_zero),
                ),
                overseas=replace(
                    cfg.overseas,
                    setup_cost=float(over_setup),
                    lead_time_weeks=int(over_lead),
                    unit_cost=float(over_unit_cost),
                    disruption_prob_per_week=float(over_disrupt_prob),
                    disruption_duration_weeks=int(over_disrupt_duration),
                ),
                local=replace(
                    cfg.local,
                    setup_cost=float(local_setup),
                    lead_time_weeks=int(local_lead),
                    unit_cost=float(local_unit_cost),
                    capacity_per_week=int(local_capacity),
                ),
                horizon_weeks=None,
                enabled_suppliers=EnabledSuppliers(
                    use_overseas=bool(use_overseas),
                    use_local=bool(use_local),
                ),
                schema_version=SCHEMA_VERSION,
            )
            new_cfg.validate()
            st.session_state.config = new_cfg
            st.session_state.rng_seed = int(rng_seed)
            _sync_policy_state()
            st.success("Config updated.")
        except Exception as exc:  # noqa: BLE001
            st.error(f"Invalid config: {exc}")

    cfg = st.session_state.config

    st.markdown("#### Policy Parameters")
    policy = get_policy(st.session_state.policy_name)
    if st.button("Reset policy params to defaults", use_container_width=False):
        st.session_state.policy_params = policy.default_params(cfg)

    params = dict(st.session_state.policy_params)
    if st.session_state.policy_name == POLICY_DUAL_INDEX:
        p1, p2, p3 = st.columns(3)
        params["S_total"] = p1.number_input("S_total", min_value=0.0, value=float(params.get("S_total", 0.0)), step=1.0)
        params["s_fast"] = p2.number_input("s_fast", min_value=0.0, value=float(params.get("s_fast", 0.0)), step=1.0)
        params["s_disrupt"] = p3.number_input(
            "s_disrupt", min_value=0.0, value=float(params.get("s_disrupt", 0.0)), step=1.0
        )
    else:
        params["B"] = st.number_input("B", min_value=0.0, value=float(params.get("B", 0.0)), step=1.0)

    if st.button("Update policy params", use_container_width=False):
        st.session_state.policy_params = params
        st.success("Policy parameters updated.")

    st.markdown("#### Optimization and Recommendation")
    o1, o2, o3 = st.columns(3)
    with o1:
        tune_runs = st.number_input("Tune runs (N)", min_value=50, value=500, step=50)
    with o2:
        tune_horizon = st.number_input(
            "Simulation window for long-run proxy (H weeks)",
            min_value=5,
            key="tune_horizon_weeks",
            step=1,
        )
    with o3:
        tune_seed = st.number_input("Tune seed", min_value=0, value=int(st.session_state.rng_seed), step=1)

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("Optimize parameters", use_container_width=True):
            if st.session_state.policy_name != POLICY_DUAL_INDEX:
                st.warning("Optimizer is implemented for dual-index policy in v1.")
            elif not (cfg.enabled_suppliers.use_local and cfg.enabled_suppliers.use_overseas):
                st.warning("Dual-index optimization requires both suppliers enabled.")
            else:
                with st.spinner("Optimizing dual-index parameters..."):
                    result = optimize_dual_index(
                        cfg,
                        n_runs=int(tune_runs),
                        horizon_weeks=int(tune_horizon),
                        seed=int(tune_seed),
                        base_params=dict(st.session_state.policy_params),
                    )
                st.session_state.policy_params = dict(result.best_params)
                st.success(
                    "Optimization done. "
                    f"Best mean cost={result.best_mean_cost:,.2f}, std={result.best_std_cost:,.2f}."
                )

    with col_b:
        if st.button("Recommend supplier setup", use_container_width=True):
            with st.spinner("Evaluating supplier setups..."):
                reco = recommend_supplier_setup(
                    cfg,
                    n_runs=int(tune_runs),
                    horizon_weeks=int(tune_horizon),
                    seed=int(tune_seed),
                )
            st.session_state["supplier_reco"] = reco

    reco = st.session_state.get("supplier_reco")
    if reco is not None:
        st.info(
            "Recommended setup: "
            f"overseas={reco.use_overseas}, local={reco.use_local}, "
            f"policy={reco.policy_name}, expected mean cost={reco.estimated_mean_cost:,.2f}."
        )
        if st.button("Apply recommended supplier setup"):
            new_cfg = replace(
                cfg,
                enabled_suppliers=EnabledSuppliers(
                    use_overseas=reco.use_overseas,
                    use_local=reco.use_local,
                ),
            )
            new_cfg.validate()
            st.session_state.config = new_cfg
            st.session_state.policy_name = reco.policy_name
            st.session_state.policy_params = dict(reco.policy_params)
            _sync_policy_state()
            st.success("Applied recommended setup.")

    st.markdown("#### Session")
    if st.button("Start new session", use_container_width=True):
        try:
            session = initialize_session(
                cfg,
                policy_name=st.session_state.policy_name,
                policy_params=dict(st.session_state.policy_params),
            )
            st.session_state.session = session
            st.session_state.active_screen = "Order Decision"
            st.success("Session started.")
            _safe_rerun()
        except Exception as exc:  # noqa: BLE001
            st.error(f"Failed to start session: {exc}")


def _render_order_tab() -> None:
    """Render weekly order decision inputs, recommendations, and lock action."""
    st.subheader("Order Decision")
    session: Optional[GameSession] = st.session_state.session
    cfg: GameConfig = st.session_state.config

    if session is None:
        st.info("Start a session in Setup / Config first.")
        return

    draft = start_week_receipt_and_shift(session)

    st.caption(
        f"Week {draft.week}. Arrivals this week: Local={draft.arrivals['local']}, Overseas={draft.arrivals['overseas']}."
    )

    c1, c2 = st.columns(2)
    with c1:
        on_hand_input = st.number_input(
            "On-hand inventory at week start",
            min_value=0,
            value=int(draft.on_hand_start),
            step=1,
            key=f"on_hand_start_week_{draft.week}",
        )
    with c2:
        backorder_input = st.number_input(
            "Backorders at week start",
            min_value=0,
            value=int(draft.backorder_start),
            step=1,
            key=f"backorder_start_week_{draft.week}",
        )

    overseas_available = True
    disruption_remaining_input: Optional[int] = None
    if cfg.enabled_suppliers.use_overseas:
        default_disrupted = (not draft.overseas_available) or (session.overseas_disruption_remaining > 0)
        disrupted_this_week = st.checkbox(
            "Overseas supplier disrupted this week (as shown on game screen)",
            value=default_disrupted,
            key=f"overseas_disrupted_week_{draft.week}",
        )
        overseas_available = not disrupted_this_week
        if disrupted_this_week:
            st.error("Overseas disruption active: overseas order is blocked this week.")
            default_remaining = (
                int(session.overseas_disruption_remaining)
                if session.overseas_disruption_remaining > 0
                else int(cfg.overseas.disruption_duration_weeks or 1)
            )
            disruption_remaining_input = st.number_input(
                "Disruption weeks remaining (including this week)",
                min_value=1,
                value=max(1, default_remaining),
                step=1,
                key=f"disruption_remaining_week_{draft.week}",
            )
        else:
            st.success("Overseas supplier available this week.")

    with st.expander("Optional pipeline reconciliation"):
        local_reported = []
        for idx, value in enumerate(session.pipeline_local, start=1):
            local_reported.append(
                st.number_input(
                    f"Local pipeline t+{idx}",
                    min_value=0,
                    value=int(value),
                    step=1,
                    key=f"pipeline_local_week_{draft.week}_{idx}",
                )
            )

        overseas_reported = []
        for idx, value in enumerate(session.pipeline_overseas, start=1):
            overseas_reported.append(
                st.number_input(
                    f"Overseas pipeline t+{idx}",
                    min_value=0,
                    value=int(value),
                    step=1,
                    key=f"pipeline_overseas_week_{draft.week}_{idx}",
                )
            )

        check_local = compare_pipelines(session.pipeline_local, [int(v) for v in local_reported])
        check_overseas = compare_pipelines(session.pipeline_overseas, [int(v) for v in overseas_reported])
        if not check_local.matches or not check_overseas.matches:
            st.warning("Entered pipeline values differ from internal state.")
            if st.button("Update pipeline to match game"):
                session.pipeline_local = [int(v) for v in local_reported]
                session.pipeline_overseas = [int(v) for v in overseas_reported]
                draft.pipeline_before = {
                    "local": list(session.pipeline_local),
                    "overseas": list(session.pipeline_overseas),
                }
                st.success("Pipeline state updated from entered values.")

    ctx = PolicyContext(
        week_index=session.week_index,
        on_hand_start=int(on_hand_input),
        backorder_start=int(backorder_input),
        pipeline_local=list(session.pipeline_local),
        pipeline_overseas=list(session.pipeline_overseas),
        overseas_available=overseas_available,
        # Do not enforce horizon cutoff during live play; class games may continue past any estimate.
        horizon_weeks=None,
        use_local=cfg.enabled_suppliers.use_local,
        use_overseas=cfg.enabled_suppliers.use_overseas,
    )
    policy = get_policy(st.session_state.policy_name)
    rec = policy.recommend(ctx, st.session_state.policy_params, cfg)

    st.markdown("#### Recommended Orders")
    if cfg.enabled_suppliers.use_overseas and overseas_available:
        m1, m2 = st.columns(2)
        m1.metric("Overseas", rec.overseas)
        m2.metric("Local", rec.local)
    else:
        if cfg.enabled_suppliers.use_local:
            st.metric("Local", rec.local)
        if cfg.enabled_suppliers.use_overseas:
            st.caption("Overseas recommendation forced to 0 while disrupted.")

    why_lines = [f"IP={rec.details.get('IP')}", f"EP={rec.details.get('EP')}"]
    why_lines.extend(rec.warnings)
    st.caption(" | ".join([str(x) for x in why_lines if x is not None]))

    local_key = f"submitted_local_week_{draft.week}"
    overseas_key = f"submitted_overseas_week_{draft.week}"
    if local_key not in st.session_state:
        st.session_state[local_key] = int(rec.local)
    if overseas_key not in st.session_state:
        st.session_state[overseas_key] = int(rec.overseas)

    if st.button("Use recommended orders"):
        st.session_state[local_key] = int(rec.local)
        st.session_state[overseas_key] = int(rec.overseas)

    submitted_local = int(st.session_state[local_key])
    submitted_overseas = int(st.session_state[overseas_key])

    show_overseas_input = cfg.enabled_suppliers.use_overseas and overseas_available
    show_local_input = cfg.enabled_suppliers.use_local

    if show_overseas_input and show_local_input:
        s1, s2 = st.columns(2)
        with s1:
            submitted_overseas = st.number_input(
                "Submitted Overseas order",
                min_value=0,
                value=int(st.session_state[overseas_key]),
                step=1,
                key=overseas_key,
            )
        with s2:
            submitted_local = st.number_input(
                "Submitted Local order",
                min_value=0,
                value=int(st.session_state[local_key]),
                step=1,
                key=local_key,
            )
    elif show_overseas_input:
        submitted_overseas = st.number_input(
            "Submitted Overseas order",
            min_value=0,
            value=int(st.session_state[overseas_key]),
            step=1,
            key=overseas_key,
        )
        submitted_local = 0
        st.session_state[local_key] = 0
    elif show_local_input:
        submitted_local = st.number_input(
            "Submitted Local order",
            min_value=0,
            value=int(st.session_state[local_key]),
            step=1,
            key=local_key,
        )
        submitted_overseas = 0
        st.session_state[overseas_key] = 0
        if cfg.enabled_suppliers.use_overseas and not overseas_available:
            st.caption("Overseas input hidden because disruption is active.")
    else:
        submitted_local = 0
        submitted_overseas = 0

    if st.button("Lock Orders", type="primary"):
        warnings = lock_orders(
            session,
            cfg,
            on_hand_start=int(on_hand_input),
            backorder_start=int(backorder_input),
            overseas_available=overseas_available,
            disruption_remaining_input=(
                None if disruption_remaining_input is None else int(disruption_remaining_input)
            ),
            orders_recommended={"local": int(rec.local), "overseas": int(rec.overseas)},
            orders_submitted={
                "local": int(submitted_local),
                "overseas": int(submitted_overseas),
            },
        )
        if warnings:
            for warning in warnings:
                st.warning(warning)
        st.success("Orders locked for this week.")
        st.session_state.active_screen = "Week Results"
        _safe_rerun()

    if session.active_week is not None and session.active_week.orders_locked:
        st.info(
            "Locked accepted orders: "
            f"Local={session.active_week.orders_accepted['local']}, "
            f"Overseas={session.active_week.orders_accepted['overseas']}"
        )


def _render_results_tab() -> None:
    """Render realized-demand entry, reconciliation options, and week finalization."""
    st.subheader("Week Results")
    session: Optional[GameSession] = st.session_state.session
    cfg: GameConfig = st.session_state.config

    if session is None:
        st.info("Start a session in Setup / Config first.")
        return
    if session.active_week is None or not session.active_week.orders_locked:
        st.info("Lock orders in the Order Decision tab before entering results.")
        return

    draft = session.active_week
    assert draft is not None

    demand_default = int(
        cfg.demand.mean
        * (cfg.demand.disruption_mean_multiplier if not draft.overseas_available else 1.0)
    )
    demand_realized = st.number_input(
        "Demand realized",
        min_value=0,
        value=demand_default,
        step=1,
        key=f"demand_week_{draft.week}",
    )

    expected_on_hand_end, expected_backorder_end = compute_end_state(
        on_hand_start=draft.on_hand_start,
        backorder_start=draft.backorder_start,
        demand=int(demand_realized),
    )

    st.caption(
        "Default mode uses realized demand + locked accepted orders to compute end inventory automatically."
    )
    e1, e2 = st.columns(2)
    e1.metric("Computed end-of-week on-hand", int(expected_on_hand_end))
    e2.metric("Computed end-of-week backorders", int(expected_backorder_end))
    st.caption(
        "Locked accepted orders: "
        f"Local={int(draft.orders_accepted['local'])}, "
        f"Overseas={int(draft.orders_accepted['overseas'])}"
    )

    use_game_override = st.checkbox(
        "Override with game-reported accepted/end values (advanced)",
        value=False,
        key=f"use_game_override_week_{draft.week}",
    )

    if use_game_override:
        r1, r2 = st.columns(2)
        with r1:
            accepted_local_reported = st.number_input(
                "Accepted by Local (reported)",
                min_value=0,
                value=int(draft.orders_accepted["local"]),
                step=1,
                key=f"accepted_local_week_{draft.week}",
            )
        with r2:
            accepted_overseas_reported = st.number_input(
                "Accepted by Overseas (reported)",
                min_value=0,
                value=int(draft.orders_accepted["overseas"]),
                step=1,
                key=f"accepted_overseas_week_{draft.week}",
            )

        o1, o2 = st.columns(2)
        with o1:
            on_hand_end_reported = st.number_input(
                "End-of-week on-hand (reported)",
                min_value=0,
                value=int(expected_on_hand_end),
                step=1,
                key=f"on_hand_end_week_{draft.week}",
            )
        with o2:
            backorder_end_reported = st.number_input(
                "End-of-week backorders (reported)",
                min_value=0,
                value=int(expected_backorder_end),
                step=1,
                key=f"backorder_end_week_{draft.week}",
            )

        trust_mode = st.radio(
            "Reconciliation mode",
            options=["trust_game", "trust_copilot"],
            captions=[
                "Use entered game values as source of truth",
                "Keep internal computed state",
            ],
            horizontal=True,
            index=0,
            key=f"trust_mode_week_{draft.week}",
        )

        include_reported_week_cost = st.checkbox(
            "Enter reported week cost",
            key=f"incl_week_cost_{draft.week}",
        )
        reported_week_cost = None
        if include_reported_week_cost:
            reported_week_cost = st.number_input(
                "Reported week cost",
                min_value=0.0,
                value=float(
                    compute_week_cost(
                        cfg,
                        accepted_local=int(accepted_local_reported),
                        accepted_overseas=int(accepted_overseas_reported),
                        demand=int(demand_realized),
                        on_hand_start=draft.on_hand_start,
                        backorder_start=draft.backorder_start,
                    ).total
                ),
                step=1.0,
                key=f"reported_week_cost_{draft.week}",
            )

        include_reported_cum_cost = st.checkbox(
            "Enter reported cumulative cost",
            key=f"incl_cum_cost_{draft.week}",
        )
        reported_cum_cost = None
        if include_reported_cum_cost:
            reported_cum_cost = st.number_input(
                "Reported cumulative cost",
                min_value=0.0,
                value=float(session.cumulative_cost),
                step=1.0,
                key=f"reported_cum_cost_{draft.week}",
            )

        check = validate_consistency(
            expected_on_hand_end=int(expected_on_hand_end),
            expected_backorder_end=int(expected_backorder_end),
            reported_on_hand_end=int(on_hand_end_reported),
            reported_backorder_end=int(backorder_end_reported),
            expected_accepted_local=int(draft.orders_accepted["local"]),
            expected_accepted_overseas=int(draft.orders_accepted["overseas"]),
            reported_accepted_local=int(accepted_local_reported),
            reported_accepted_overseas=int(accepted_overseas_reported),
        )

        if check.matches:
            st.success("Consistency check passed.")
        else:
            for msg in check.mismatches:
                st.warning(msg)
    else:
        accepted_local_reported = int(draft.orders_accepted["local"])
        accepted_overseas_reported = int(draft.orders_accepted["overseas"])
        on_hand_end_reported = int(expected_on_hand_end)
        backorder_end_reported = int(expected_backorder_end)
        trust_mode = "trust_copilot"
        reported_week_cost = None
        reported_cum_cost = None

    if st.button("Advance to next week", type="primary"):
        record, final_check, breakdown = finalize_week(
            session,
            cfg,
            demand_realized=int(demand_realized),
            reported_on_hand_end=int(on_hand_end_reported),
            reported_backorder_end=int(backorder_end_reported),
            reported_accepted_local=int(accepted_local_reported),
            reported_accepted_overseas=int(accepted_overseas_reported),
            trust_mode=str(trust_mode),
            reported_week_cost=(None if reported_week_cost is None else float(reported_week_cost)),
            reported_cumulative_cost=(
                None if reported_cum_cost is None else float(reported_cum_cost)
            ),
        )
        if final_check.matches:
            st.success(
                "Week finalized. "
                f"Week cost={record.week_cost:,.2f}; cumulative={record.cumulative_cost:,.2f}."
            )
        else:
            st.warning("Week finalized with mismatches logged in history.")
        st.caption(
            "Computed cost breakdown: "
            f"purchase={breakdown.purchase_cost:,.2f}, "
            f"holding={breakdown.holding_cost:,.2f}, "
            f"backorder={breakdown.backorder_cost:,.2f}."
        )
        st.session_state.active_screen = "Order Decision"
        _safe_rerun()


def _render_history_tab() -> None:
    """Render historical table/charts and CSV export controls."""
    st.subheader("History & Export")
    session: Optional[GameSession] = st.session_state.session

    if session is None:
        st.info("No active session.")
        return

    if not session.history:
        st.info("No completed weeks yet.")
        return

    df = _flatten_history(session)
    st.dataframe(df, use_container_width=True)

    chart_df = df[["week", "on_hand_end", "backorder_end", "week_cost"]].set_index("week")
    st.line_chart(chart_df)

    csv_data = df.to_csv(index=False)
    st.download_button(
        "Export history CSV",
        data=csv_data,
        file_name="sc_game_history.csv",
        mime="text/csv",
        use_container_width=False,
    )


def main() -> None:
    """App entrypoint used by Streamlit runtime."""
    st.set_page_config(page_title="Supply Chain Disruption Game Copilot", layout="wide")
    _init_state()
    _sync_policy_state()

    st.title("Supply Chain Disruption Game Copilot")
    st.caption("Local/offline decision-support tool for the weekly game loop.")

    _render_sidebar()

    active_index = SCREENS.index(st.session_state.active_screen)
    active_screen = st.radio(
        "Screen",
        options=SCREENS,
        horizontal=True,
        index=active_index,
    )
    st.session_state.active_screen = active_screen

    if active_screen == "Setup / Config":
        _render_setup_tab()
    elif active_screen == "Order Decision":
        _render_order_tab()
    elif active_screen == "Week Results":
        _render_results_tab()
    else:
        _render_history_tab()


if __name__ == "__main__":
    main()
