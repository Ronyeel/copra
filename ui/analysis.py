"""Analysis page — consolidated 5-tab statistical analysis, scenarios, sensitivity, convergence, and verification."""

from __future__ import annotations

from typing import List
import numpy as np
import plotly.graph_objects as go
import streamlit as st

from core.convergence import run_convergence_analysis
from core.scenarios import ScenarioDefinition, default_scenarios, run_scenario_analysis
from core.sensitivity import (
    compute_correlation_analysis,
    compute_tornado_data,
    run_combined_sensitivity,
    run_oat_sensitivity,
)
from core.simulation import SimulationConfig, SimulationResult
from core.validation import (
    UNAVAILABLE_EMPIRICAL_STATEMENT,
    run_computational_verification,
    run_empirical_validation,
    run_input_validation_checks,
    run_mathematical_verification,
)
from utils.formatting import format_pct, format_php
from ui.charts import (
    build_cdf_chart,
    build_net_income_distribution_chart,
    build_percentile_profile_chart,
    build_prebinned_input_histogram,
    build_revenue_vs_income_chart,
    build_running_mean_convergence_chart,
)
from ui.theme import (
    AMBER,
    CHARCOAL,
    LOSS_RED,
    PRIMARY_GREEN,
    SECONDARY_GREEN,
    SLATE,
    apply_plotly_theme,
    render_metric_tile,
    render_page_banner,
)


def _render_overview_tab(res: SimulationResult) -> None:
    """Tab 1: Core summary metrics, cumulative income probability, loss breakdown, and full statistical table."""
    s = res.stats
    ni = res.dataframe["Net Income"].to_numpy()

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_metric_tile(
            "Expected Net Income",
            format_php(s.mean),
            f"Precision ±{format_php(s.mcse)}",
            tone="positive" if s.mean >= 0 else "negative",
        )
    with k2:
        render_metric_tile(
            "Median Net Income",
            format_php(s.median),
            "50th percentile",
            tone="positive" if s.median >= 0 else "negative",
        )
    with k3:
        render_metric_tile(
            "Income Variability (SD)",
            format_php(s.std),
            f"5th–95th: {format_php(s.p05, 0)} to {format_php(s.p95, 0)}",
        )
    with k4:
        render_metric_tile(
            "Probability of Financial Loss",
            format_pct(s.prob_loss),
            f"Expected shortfall (5%): {format_php(s.expected_shortfall_5pct)}",
            tone="negative" if s.prob_loss > 0.05 else "neutral",
        )

    c_cdf, c_pct = st.columns([1.1, 1.0])
    with c_cdf:
        st.plotly_chart(build_cdf_chart(res, height=360), width="stretch")
    with c_pct:
        st.plotly_chart(build_percentile_profile_chart(res, height=360), width="stretch")

    st.caption(
        f"Standard Deviation ({format_php(s.std)}) reflects cycle-to-cycle income variability; "
        f"Monte Carlo Standard Error ({format_php(s.mcse)} = SD / √N) reflects numerical precision of the estimated mean. "
        "Do not interpret the confidence interval for the mean as a prediction interval for an individual harvest."
    )

    def _format_metric_df(raw_tbl):
        tbl = raw_tbl.copy()
        vals = []
        for _, row in tbl.iterrows():
            u, v = row["Unit"], row["Value"]
            if u == "PHP/cycle" and isinstance(v, (int, float)):
                vals.append(format_php(float(v)))
            elif u == "Probability" and isinstance(v, (int, float)):
                vals.append(format_pct(float(v)))
            elif isinstance(v, float):
                vals.append(f"{v:.4f}")
            else:
                vals.append(str(v))
        tbl["Value"] = vals
        return tbl

    t_col1, t_col2 = st.columns(2)
    with t_col1:
        st.markdown("#### Descriptive Statistics")
        st.dataframe(_format_metric_df(s.to_descriptive_table()), width="stretch", hide_index=True)
    with t_col2:
        st.markdown("#### Financial Risk & Reliability Metrics")
        st.dataframe(_format_metric_df(s.to_risk_table()), width="stretch", hide_index=True)


def _render_distribution_tab(res: SimulationResult) -> None:
    """Tab 2: Net Income Histogram + KDE, Running Mean Trace, Input Distributions, and Revenue vs. Income."""
    df = res.dataframe

    st.plotly_chart(build_net_income_distribution_chart(res, height=410), width="stretch")
    st.plotly_chart(build_running_mean_convergence_chart(res, height=340), width="stretch")

    c_y, c_p, c_c = st.columns(3)
    with c_y:
        y_vals = df["Simulated Yield"].to_numpy()
        st.plotly_chart(
            build_prebinned_input_histogram(y_vals, "Copra Yield Distribution", "Yield (kg / cycle)", SECONDARY_GREEN, f"Mean: {y_vals.mean():,.1f}", currency_x=False),
            width="stretch",
        )
    with c_p:
        p_vals = df["Simulated Selling Price"].to_numpy()
        st.plotly_chart(
            build_prebinned_input_histogram(p_vals, "Farmgate Price Distribution", "Price (PHP / kg)", PRIMARY_GREEN, f"Mean: ₱{p_vals.mean():,.2f}", currency_x=True),
            width="stretch",
        )
    with c_c:
        c_vals = df["Total Production Cost"].to_numpy()
        st.plotly_chart(
            build_prebinned_input_histogram(c_vals, "Production Cost Distribution", "Total Cost (PHP / cycle)", SLATE, f"Mean: ₱{c_vals.mean():,.0f}", currency_x=True),
            width="stretch",
        )

    st.plotly_chart(build_revenue_vs_income_chart(res, height=370), width="stretch")


def _render_scenarios_tab(cfg: SimulationConfig) -> None:
    """Tab 3: Six configurable scenarios."""
    if "scenario_defs" not in st.session_state:
        st.session_state["scenario_defs"] = default_scenarios()
    scenarios: List[ScenarioDefinition] = st.session_state["scenario_defs"]

    with st.expander("Customize scenario factors"):
        updated: List[ScenarioDefinition] = []
        for idx, sc in enumerate(scenarios):
            st.markdown(f"**{sc.name}** — {sc.description}")
            c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1, 1.1])
            with c1:
                ym = st.number_input("Yield", 0.10, 3.00, float(sc.yield_multiplier), 0.05, key=f"an_sy_{idx}")
            with c2:
                pm = st.number_input("Price", 0.10, 3.00, float(sc.price_multiplier), 0.05, key=f"an_sp_{idx}")
            with c3:
                cm = st.number_input("Cost", 0.10, 3.00, float(sc.cost_multiplier), 0.05, key=f"an_sc_{idx}")
            with c4:
                dm = st.number_input("Spread", 0.50, 2.50, float(sc.dispersion_multiplier), 0.05, key=f"an_sd_{idx}")
            with c5:
                ill = st.checkbox("Illustrative", bool(sc.is_illustrative), key=f"an_si_{idx}")
            updated.append(ScenarioDefinition(sc.name, sc.description, float(ym), float(pm), float(cm), float(dm), bool(ill)))
        st.session_state["scenario_defs"] = updated
        scenarios = updated

    if st.button("Run Scenario Comparison", type="primary"):
        with st.spinner(f"Simulating 6 scenarios ({cfg.n_iterations:,} iterations each)..."):
            comp_df, scen_results = run_scenario_analysis(cfg, scenarios)
            st.session_state["scenario_df"] = comp_df
            st.session_state["scenario_results"] = scen_results

    comp_df = st.session_state.get("scenario_df")
    if comp_df is None or comp_df.empty:
        st.caption("Click **Run Scenario Comparison** to evaluate Typical, Favorable, Unfavorable, Price Sensitivity, Yield Sensitivity, and Combined Uncertainty scenarios.")
        return

    c1, c2 = st.columns(2)
    with c1:
        fig_bar = go.Figure()
        fig_bar.add_trace(go.Bar(name="Mean Net Income", x=comp_df["Scenario"], y=comp_df["Mean Net Income"], marker_color=PRIMARY_GREEN))
        fig_bar.add_trace(go.Scatter(name="5th Percentile", x=comp_df["Scenario"], y=comp_df["5th Percentile"], mode="markers+lines", marker=dict(color=LOSS_RED, size=7), line=dict(color=LOSS_RED, dash="dot")))
        fig_bar.add_trace(go.Scatter(name="95th Percentile", x=comp_df["Scenario"], y=comp_df["95th Percentile"], mode="markers+lines", marker=dict(color=AMBER, size=7), line=dict(color=AMBER, dash="dot")))
        fig_bar.add_hline(y=0, line_width=1.2, line_dash="dash", line_color=CHARCOAL)
        apply_plotly_theme(fig_bar, "Net Income Across Scenarios", y_title="Net Income (PHP / cycle)", height=370, currency_y=True)
        fig_bar.update_xaxes(tickangle=-18)
        st.plotly_chart(fig_bar, width="stretch")

    with c2:
        fig_loss = go.Figure(
            go.Bar(
                x=comp_df["Scenario"],
                y=comp_df["Probability of Financial Loss"] * 100.0,
                marker_color=LOSS_RED,
                text=[f"{v*100:.1f}%" for v in comp_df["Probability of Financial Loss"]],
                textposition="outside",
            )
        )
        apply_plotly_theme(fig_loss, "Financial Loss Probability by Scenario", y_title="Loss Probability (%)", height=370, show_legend=False)
        fig_loss.update_xaxes(tickangle=-18)
        st.plotly_chart(fig_loss, width="stretch")

    disp = comp_df[
        ["Scenario", "Classification", "Mean Net Income", "Median Net Income", "Standard Deviation", "Probability of Financial Loss", "5th Percentile", "95th Percentile"]
    ].copy()
    for col in ["Mean Net Income", "Median Net Income", "Standard Deviation", "5th Percentile", "95th Percentile"]:
        disp[col] = disp[col].apply(format_php)
    disp["Probability of Financial Loss"] = disp["Probability of Financial Loss"].apply(format_pct)
    st.dataframe(disp, width="stretch", hide_index=True)


def _render_sensitivity_tab(cfg: SimulationConfig, res: SimulationResult) -> None:
    """Tab 4: Tornado, OAT, Combined Yield x Price, and Rank Correlation."""
    dep_txt = "Correlated inputs (Gaussian copula)" if cfg.use_copula else "Independent inputs (default)"
    st.caption(f"Dependence assumption: **{dep_txt}**.")

    s1, s2 = st.columns([1.4, 1.0])
    with s1:
        swing_pct = st.slider("Sensitivity test swing (+/- %)", 5, 40, 20, 5, key="an_swing") / 100.0
    with s2:
        st.write("")
        run_s = st.button("Run Sensitivity Analysis", type="primary", width="stretch")

    if run_s:
        n_s = min(cfg.n_iterations, 10_000)
        with st.spinner("Computing Tornado, single-factor, combined, and rank correlation analyses..."):
            st.session_state["oat_df"] = run_oat_sensitivity(cfg, n_iterations_override=n_s)
            base_m, tor_df = compute_tornado_data(cfg, swing_pct=swing_pct, n_iterations_override=n_s)
            st.session_state["tornado_base"] = base_m
            st.session_state["tornado_df"] = tor_df
            mg, lg = run_combined_sensitivity(cfg, n_iterations_override=n_s)
            st.session_state["combined_mean_grid"] = mg
            st.session_state["combined_loss_grid"] = lg
            st.session_state["corr_df"] = compute_correlation_analysis(res)

    tor_df = st.session_state.get("tornado_df")
    oat_df = st.session_state.get("oat_df")
    corr_df = st.session_state.get("corr_df")

    if tor_df is None or oat_df is None:
        st.caption("Click **Run Sensitivity Analysis** to rank how strongly yield, selling price, and costs affect net income.")
        return

    base_m = st.session_state["tornado_base"]
    fig_tor = go.Figure()
    fig_tor.add_trace(go.Bar(y=tor_df["Input Variable"], x=tor_df["Low Delta"], orientation="h", name=f"-{int(swing_pct*100)}%", marker_color=LOSS_RED))
    fig_tor.add_trace(go.Bar(y=tor_df["Input Variable"], x=tor_df["High Delta"], orientation="h", name=f"+{int(swing_pct*100)}%", marker_color=PRIMARY_GREEN))
    fig_tor.update_layout(barmode="overlay")
    fig_tor.add_vline(x=0, line_width=1.3, line_color=CHARCOAL)
    apply_plotly_theme(fig_tor, f"Key Drivers of Net Income (Baseline: {format_php(base_m)})", x_title="Change from Baseline (PHP / cycle)", height=360, currency_x=True)
    st.plotly_chart(fig_tor, width="stretch")

    with st.expander("Single-Factor Impact & Combined Yield × Price Heatmap"):
        c_m, c_h = st.columns(2)
        cmap = {"Copra Yield": PRIMARY_GREEN, "Farmgate Selling Price": AMBER, "Total Production Cost": LOSS_RED}
        with c_m:
            fig_oat = go.Figure()
            for vname, grp in oat_df.groupby("Input Variable"):
                fig_oat.add_trace(go.Scatter(x=grp["Change (%)"], y=grp["Mean Net Income"], mode="lines+markers", name=str(vname), line=dict(color=cmap.get(str(vname), SLATE), width=2.0)))
            fig_oat.add_hline(y=0, line_width=1.2, line_dash="dash", line_color=CHARCOAL)
            apply_plotly_theme(fig_oat, "Single-Factor Impact on Mean Net Income", x_title="Input Change (%)", y_title="Mean Net Income (PHP)", height=350, currency_y=True)
            st.plotly_chart(fig_oat, width="stretch")
        with c_h:
            mg = st.session_state["combined_mean_grid"]
            fig_hm = go.Figure(
                data=go.Heatmap(
                    z=mg.values,
                    x=list(mg.columns),
                    y=list(mg.index),
                    colorscale=[[0.0, "#C96A6A"], [0.5, "#F7F7F5"], [1.0, "#2E6B47"]],
                    zmid=0,
                    text=[[format_php(v, 0) for v in row] for row in mg.values],
                    texttemplate="%{text}",
                    textfont={"size": 10},
                    showscale=False,
                )
            )
            apply_plotly_theme(fig_hm, "Combined Yield × Price Mean Net Income", height=350, show_legend=False)
            st.plotly_chart(fig_hm, width="stretch")

    with st.expander("Rank & Linear Correlation Table"):
        st.caption("Correlation reflects statistical association in simulated draws and does not imply causation.")
        st.dataframe(corr_df, width="stretch", hide_index=True)


def _render_convergence_verification_tab(cfg: SimulationConfig, res: SimulationResult) -> None:
    """Tab 5: Simulation Stability (Convergence), Analytical Verification, and Empirical Validation."""
    st.markdown("#### Simulation Stability (Convergence)")
    st.caption(
        "Evaluates whether simulated estimates stabilize as iteration count increases. "
        "Numerical stability does not prove empirical accuracy of input assumptions."
    )
    c1, c2, c3 = st.columns([1.2, 1.0, 1.0])
    with c1:
        tol = st.number_input("Stability tolerance (% mean change)", 0.05, 5.0, 0.50, 0.05, key="an_tol")
    with c2:
        inc_100k = st.checkbox("Include 100,000 checkpoint", value=False, key="an_100k")
    with c3:
        st.write("")
        run_cv = st.button("Test Simulation Stability", type="primary", width="stretch")

    if run_cv:
        with st.spinner("Evaluating stability across iteration checkpoints..."):
            st.session_state["convergence_result"] = run_convergence_analysis(cfg, tolerance_pct=float(tol), include_100k=inc_100k)

    conv = st.session_state.get("convergence_result")
    if conv is not None:
        if conv.is_converged:
            st.success(conv.summary_text)
        else:
            st.warning(conv.summary_text)

        tbl = conv.table
        p1, p2 = st.columns(2)
        with p1:
            fig_m = go.Figure(
                go.Scatter(
                    x=tbl["Iterations (N)"],
                    y=tbl["Mean Net Income"],
                    mode="lines+markers",
                    line=dict(color=PRIMARY_GREEN, width=2.1),
                    error_y=dict(type="data", array=1.96 * tbl["Monte Carlo Standard Error (MCSE)"], visible=True, color=AMBER),
                )
            )
            apply_plotly_theme(fig_m, "Mean Net Income Stability (±95% MCSE)", x_title="Iterations (log scale)", y_title="Mean Net Income (PHP)", height=320, show_legend=False, currency_y=True)
            fig_m.update_xaxes(type="log")
            st.plotly_chart(fig_m, width="stretch")
        with p2:
            fig_e = go.Figure(go.Scatter(x=tbl["Iterations (N)"], y=tbl["Monte Carlo Standard Error (MCSE)"], mode="lines+markers", line=dict(color=LOSS_RED, width=2.1)))
            apply_plotly_theme(fig_e, "Monte Carlo Standard Error Decay", x_title="Iterations (log scale)", y_title="MCSE (PHP)", height=320, show_legend=False, currency_y=True)
            fig_e.update_xaxes(type="log")
            st.plotly_chart(fig_e, width="stretch")

        st.dataframe(tbl, width="stretch", hide_index=True)

    st.markdown("---")
    st.markdown("#### Mathematical & Computational Verification")
    math_res = run_mathematical_verification()
    st.session_state["math_verif"] = math_res
    if math_res.passed:
        st.success(math_res.message)
    else:
        st.error(math_res.message)

    with st.expander("View Input & Computational Verification Checks"):
        in_df = run_input_validation_checks(cfg)
        comp_df = st.session_state.get("comp_verif_df")
        if comp_df is None:
            comp_df = run_computational_verification(cfg)
            st.session_state["comp_verif_df"] = comp_df
        st.session_state["input_val_df"] = in_df
        vc1, vc2 = st.columns(2)
        with vc1:
            st.dataframe(in_df, width="stretch", hide_index=True)
        with vc2:
            st.dataframe(comp_df, width="stretch", hide_index=True)

    st.markdown("#### Empirical Validation")
    datasets = st.session_state.get("datasets", {})
    emp_arrays = st.session_state.get("empirical_arrays", {})
    obs_arr = None
    if "farm_income" in emp_arrays and len(emp_arrays["farm_income"]) > 0:
        obs_arr = np.asarray(emp_arrays["farm_income"], dtype=float)
    elif "income" in datasets:
        obs_arr = datasets["income"].cleaned_series.to_numpy(dtype=float)

    if obs_arr is not None:
        emp = run_empirical_validation(res, obs_arr)
        st.session_state["empirical_val"] = emp
        if emp["performed"]:
            st.info(emp["message"])
            st.dataframe(emp["comparison_df"], width="stretch", hide_index=True)
        else:
            st.warning(emp["message"])
    else:
        st.session_state["empirical_val"] = {"performed": False, "message": UNAVAILABLE_EMPIRICAL_STATEMENT}
        st.warning(UNAVAILABLE_EMPIRICAL_STATEMENT)


def render_analysis_page() -> None:
    """Render Analysis with lazy single-tab execution (only the active section computes & renders)."""
    render_page_banner("Analysis", "Statistical results, income distribution, scenarios, sensitivity, and convergence.")

    cfg: SimulationConfig = st.session_state["sim_config"]
    res: SimulationResult | None = st.session_state.get("sim_result")

    if res is None:
        st.markdown(
            '<div class="research-note">No simulation results yet. Run a Monte Carlo simulation first.</div>',
            unsafe_allow_html=True,
        )
        st.button(
            "Go to Simulation",
            type="primary",
            on_click=lambda: st.session_state.__setitem__("nav_section", "Simulation"),
        )
        return

    active_tab = st.segmented_control(
        "Analysis view",
        options=["Results Overview", "Income Distribution", "Scenarios", "Sensitivity", "Convergence"],
        default="Results Overview",
        key="analysis_active_tab",
        label_visibility="collapsed",
    ) or "Results Overview"

    if active_tab == "Results Overview":
        _render_overview_tab(res)
    elif active_tab == "Income Distribution":
        _render_distribution_tab(res)
    elif active_tab == "Scenarios":
        _render_scenarios_tab(cfg)
    elif active_tab == "Sensitivity":
        _render_sensitivity_tab(cfg, res)
    elif active_tab == "Convergence":
        _render_convergence_verification_tab(cfg, res)
