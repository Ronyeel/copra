"""Single-Page Results Dashboard — All 8 Research Sections on One Vertical Page.

Presentation-only module:
- Never reruns Monte Carlo simulations on page open (reuses latest completed SimulationResult).
- Displays ONLY the 5 core research charts (no duplicate or decorative charts).
- Delegates all scenario, sensitivity, and convergence calculations to `services.analysis_service`.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.simulation import SimulationResult
from data.municipality_data import MUNICIPALITY_REGISTRY
from services.analysis_service import (
    run_or_get_convergence,
    run_or_get_scenarios,
    run_or_get_sensitivity,
)
from services.state_service import get_latest_simulation, navigate_to
from ui.charts import (
    build_convergence_chart,
    build_net_income_distribution_chart,
    build_revenue_vs_income_chart,
    build_scenario_comparison_chart,
    build_sensitivity_tornado_chart,
)
from ui.theme import render_metric_tile, render_page_banner
from utils.formatting import format_pct, format_php


def _interpret_distribution(res: SimulationResult) -> str:
    s = res.stats
    skew_desc = (
        "right-skewed (occasional higher-income harvests pull the mean above the median)"
        if s.mean > s.median * 1.03
        else "left-skewed (downside outcomes pull the mean below the median)"
        if s.mean < s.median * 0.97
        else "approximately symmetric around the central return"
    )
    risk_desc = (
        f"An estimated **{format_pct(s.prob_loss)}** of simulated harvest cycles fall below break-even (₱0)."
        if s.prob_loss > 0
        else "No simulated harvest cycles fell below break-even (₱0) under the current assumptions."
    )
    return (
        f"**Interpretation:** Across {s.n_iterations:,} simulated harvest cycles, the net income distribution is "
        f"{skew_desc}. The middle 90% of simulated outcomes span **{format_php(s.p05, 0)}** to "
        f"**{format_php(s.p95, 0)}** per cycle. {risk_desc}"
    )


def render_results_page() -> None:
    """Render the single-page 8-section Monte Carlo Results Dashboard."""
    render_page_banner(
        "Simulation Results",
        "Complete Monte Carlo income risk, scenario, sensitivity, and convergence findings on one page.",
    )

    res: SimulationResult | None = get_latest_simulation()
    if res is None:
        st.markdown(
            '<div class="research-note">No simulation completed yet. Configure your inputs and run a '
            "Monte Carlo simulation to view results.</div>",
            unsafe_allow_html=True,
        )
        c1, _ = st.columns([1.0, 2.4])
        with c1:
            st.button("Go to Simulation", type="primary", width="stretch", on_click=navigate_to, args=("Simulation",))
        return

    s = res.stats
    cfg = res.config
    sel_muni = st.session_state.get("selected_municipality")
    muni_name = MUNICIPALITY_REGISTRY[sel_muni]["name"] if sel_muni in MUNICIPALITY_REGISTRY else cfg.farm.location
    cost_label = "Itemized Costs (L+H+D+T+O)" if cfg.cost_mode == "itemized" else "Total Production Cost"
    status_label = f"Completed ({res.runtime_seconds * 1000:.0f} ms) · {cost_label}"

    # ==================================================================
    # SECTION A — SIMULATION SUMMARY
    # ==================================================================
    st.markdown("### A. Simulation Summary")
    st.caption(
        f"**Municipality:** {muni_name}, Camarines Norte · "
        f"**Iterations:** {s.n_iterations:,} · "
        f"**Random Seed:** {cfg.seed} · "
        f"**Date:** {res.timestamp[:10]} · "
        f"**Status:** {status_label}"
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_metric_tile(
            "Expected Net Income (Mean)",
            format_php(s.mean),
            f"MCSE: ±{format_php(s.mcse)}",
            tone="positive" if s.mean >= 0 else "negative",
        )
    with k2:
        render_metric_tile(
            "Median Net Income",
            format_php(s.median),
            "50th percentile outcome",
            tone="positive" if s.median >= 0 else "negative",
        )
    with k3:
        render_metric_tile(
            "Probability of Financial Loss",
            format_pct(s.prob_loss),
            "Share of cycles with NI < ₱0",
            tone="negative" if s.prob_loss > 0.05 else "neutral",
        )
    with k4:
        render_metric_tile(
            "Standard Deviation",
            format_php(s.std),
            "Cycle-to-cycle income variability",
        )

    st.markdown("---")

    # ==================================================================
    # SECTION B — NET INCOME DISTRIBUTION
    # ==================================================================
    st.markdown("### B. Net Income Distribution")
    st.plotly_chart(build_net_income_distribution_chart(res, height=400), width="stretch")
    st.markdown(_interpret_distribution(res))

    st.markdown("---")

    # ==================================================================
    # SECTION C — FINANCIAL RISK SUMMARY
    # ==================================================================
    st.markdown("### C. Financial Risk Summary")
    risk_rows = [
        {
            "Risk Indicator": "Probability of Financial Loss — P(NI < 0)",
            "Value": format_pct(s.prob_loss),
            "Plain-Language Meaning": "Estimated share of harvest cycles where production costs exceed gross copra revenue.",
        },
        {
            "Risk Indicator": "Probability of Positive Net Income — P(NI > 0)",
            "Value": format_pct(s.prob_positive),
            "Plain-Language Meaning": "Estimated share of harvest cycles generating a positive net return after all costs.",
        },
        {
            "Risk Indicator": "5th Percentile (Downside Return)",
            "Value": format_php(s.p05),
            "Plain-Language Meaning": "Only 5% of simulated harvest cycles fall below this net income level.",
        },
        {
            "Risk Indicator": "95th Percentile (Upside Return)",
            "Value": format_php(s.p95),
            "Plain-Language Meaning": "95% of simulated harvest cycles fall at or below this net income level.",
        },
        {
            "Risk Indicator": "Expected Shortfall (Lowest 5% Tail)",
            "Value": format_php(s.expected_shortfall_5pct),
            "Plain-Language Meaning": "Average net income during the worst 5% of simulated harvest cycles.",
        },
    ]
    st.dataframe(pd.DataFrame(risk_rows), width="stretch", hide_index=True)

    st.markdown("---")

    # ==================================================================
    # SECTION D — GROSS REVENUE VS. NET INCOME
    # ==================================================================
    st.markdown("### D. Gross Revenue vs. Net Income")
    dc1, dc2 = st.columns([1.4, 1.0])
    with dc1:
        scatter_view = st.segmented_control(
            "Display mode",
            options=["Individual Observations", "2D Density View"],
            default="Individual Observations",
            key="res_scatter_view",
            label_visibility="collapsed",
        ) or "Individual Observations"
    with dc2:
        show_trend = st.checkbox("Show descriptive linear reference line", value=True, key="res_scatter_trend")

    mode_key = "density" if scatter_view == "2D Density View" else "scatter"
    st.plotly_chart(
        build_revenue_vs_income_chart(res, view_mode=mode_key, show_trend=show_trend, height=410),
        width="stretch",
    )

    st.markdown("---")

    # ==================================================================
    # SECTION E — SCENARIO ANALYSIS
    # ==================================================================
    st.markdown("### E. Scenario Analysis")
    sc1, sc2 = st.columns([1.1, 2.0])
    with sc1:
        include_all = st.checkbox("Include all 6 stress scenarios", value=False, key="res_scen_all")
    with sc2:
        run_scen = st.button("Calculate Scenarios", type="secondary", key="btn_res_scen")

    expected_scen_tag = f"{res.simulation_id}_{'all' if include_all else 'core'}"
    if run_scen:
        with st.spinner("Running scenario simulations..."):
            run_or_get_scenarios(st.session_state, res, include_all_six=include_all)

    if st.session_state.get("scenario_sim_id") == expected_scen_tag and st.session_state.get("scenario_df") is not None:
        scen_df = st.session_state["scenario_df"]
        st.plotly_chart(build_scenario_comparison_chart(scen_df, height=355), width="stretch")
        disp_scen = pd.DataFrame(
            {
                "Scenario": scen_df["Scenario"],
                "Mean Net Income": scen_df["Mean Net Income"].map(format_php),
                "Median Net Income": scen_df["Median Net Income"].map(format_php),
                "Probability of Loss": scen_df["Probability of Financial Loss"].map(format_pct),
                "5th Percentile": scen_df["5th Percentile"].map(format_php),
            }
        )
        st.dataframe(disp_scen, width="stretch", hide_index=True)
    else:
        st.info(
            "Scenario comparison has not yet been calculated for this simulation run. "
            "Click **Calculate Scenarios** above to compare Baseline, Favorable, and Unfavorable conditions."
        )

    st.markdown("---")

    # ==================================================================
    # SECTION F — SENSITIVITY ANALYSIS
    # ==================================================================
    st.markdown("### F. Sensitivity Analysis")
    sf1, sf2 = st.columns([1.0, 2.2])
    with sf1:
        swing_pct = float(st.number_input("Input swing (±%)", min_value=5.0, max_value=40.0, value=20.0, step=5.0, key="res_sens_swing"))
    with sf2:
        st.write("")
        run_sens = st.button("Calculate Sensitivity", type="secondary", key="btn_res_sens")

    expected_sens_tag = f"{res.simulation_id}_{swing_pct:.1f}"
    if run_sens:
        with st.spinner("Evaluating variable sensitivity..."):
            run_or_get_sensitivity(st.session_state, res, swing_pct=swing_pct)

    if st.session_state.get("sensitivity_sim_id") == expected_sens_tag and st.session_state.get("tornado_df") is not None:
        tor_df = st.session_state["tornado_df"]
        st.plotly_chart(build_sensitivity_tornado_chart(tor_df, swing_pct=swing_pct, height=350), width="stretch")
        st.caption(
            "Note: Sensitivity results describe how simulated net income responds to controlled variations in "
            "copra price, yield, and production costs under the model's assumptions; they do not establish real-world causation."
        )
    else:
        st.info(
            "Sensitivity analysis has not yet been calculated for this simulation run. "
            "Click **Calculate Sensitivity** above to evaluate the relative influence of price, yield, and production costs."
        )

    st.markdown("---")

    # ==================================================================
    # SECTION G — CONVERGENCE ANALYSIS
    # ==================================================================
    st.markdown("### G. Convergence Analysis")
    cg1, cg2, cg3 = st.columns([1.0, 0.9, 1.5])
    with cg1:
        tol_pct = float(st.number_input("Tolerance (% mean change)", min_value=0.05, max_value=5.0, value=0.50, step=0.05, key="res_conv_tol"))
    with cg2:
        st.write("")
        inc_100k = st.checkbox("Include 100,000", value=False, key="res_conv_100k")
    with cg3:
        st.write("")
        run_conv = st.button("Calculate Convergence", type="secondary", key="btn_res_conv")

    expected_conv_tag = f"{res.simulation_id}_{tol_pct:.2f}_{inc_100k}"
    if run_conv:
        with st.spinner("Evaluating convergence checkpoints..."):
            run_or_get_convergence(st.session_state, res, tolerance_pct=tol_pct, include_100k=inc_100k)

    if st.session_state.get("convergence_sim_id") == expected_conv_tag and st.session_state.get("convergence_result") is not None:
        conv = st.session_state["convergence_result"]
        if conv.is_converged:
            st.success(conv.summary_text)
        else:
            st.warning(conv.summary_text)
        st.plotly_chart(build_convergence_chart(conv.table, tolerance_pct=tol_pct, height=340), width="stretch")
        disp_conv = pd.DataFrame(
            {
                "Iterations (N)": conv.table["Iterations (N)"].map(lambda v: f"{int(v):,}"),
                "Mean Net Income": conv.table["Mean Net Income"].map(format_php),
                "Standard Deviation": conv.table["Standard Deviation"].map(format_php),
                "Probability of Loss": conv.table["Probability of Financial Loss"].map(format_pct),
                "MCSE": conv.table["Monte Carlo Standard Error (MCSE)"].map(format_php),
            }
        )
        st.dataframe(disp_conv, width="stretch", hide_index=True)
    else:
        st.info(
            "Numerical convergence has not yet been calculated for this simulation run. "
            "Click **Calculate Convergence** above to verify stability across increasing iteration counts."
        )

    st.markdown("---")

    # ==================================================================
    # SECTION H — STATISTICAL SUMMARY
    # ==================================================================
    st.markdown("### H. Statistical Summary")
    summary_rows = [
        {"Measure": "Number of Iterations (N)", "Simulated Value": f"{s.n_iterations:,}"},
        {"Measure": "Mean Net Income", "Simulated Value": format_php(s.mean)},
        {"Measure": "Median Net Income (50th Percentile)", "Simulated Value": format_php(s.median)},
        {"Measure": "Standard Deviation", "Simulated Value": format_php(s.std)},
        {"Measure": "Minimum Net Income", "Simulated Value": format_php(s.min_val)},
        {"Measure": "Maximum Net Income", "Simulated Value": format_php(s.max_val)},
        {"Measure": "5th Percentile", "Simulated Value": format_php(s.p05)},
        {"Measure": "10th Percentile", "Simulated Value": format_php(s.p10)},
        {"Measure": "25th Percentile (Q1)", "Simulated Value": format_php(s.p25)},
        {"Measure": "75th Percentile (Q3)", "Simulated Value": format_php(s.p75)},
        {"Measure": "90th Percentile", "Simulated Value": format_php(s.p90)},
        {"Measure": "95th Percentile", "Simulated Value": format_php(s.p95)},
        {"Measure": "Probability of Financial Loss P(NI < 0)", "Simulated Value": format_pct(s.prob_loss)},
        {"Measure": "Monte Carlo Standard Error (MCSE)", "Simulated Value": format_php(s.mcse)},
    ]
    st.dataframe(pd.DataFrame(summary_rows), width="stretch", hide_index=True)

    st.caption(
        "Iteration-level observations (Yield, Price, Production Costs, Gross Revenue, and Net Income) are "
        "available via the **Export** page (.xlsx and .csv) to keep this results view fast and uncluttered."
    )
    e1, _ = st.columns([1.0, 2.4])
    with e1:
        st.button("Proceed to Export", type="primary", width="stretch", on_click=navigate_to, args=("Export",))


# Preserve backward-compatible import alias
render_analysis_page = render_results_page
