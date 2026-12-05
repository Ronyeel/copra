"""Simulation page — concise configuration review, cached execution, and live output charts."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.simulation import (
    MAX_ITERATIONS,
    MIN_ITERATIONS,
    SimulationConfig,
    SimulationResult,
    run_monte_carlo_simulation,
    validate_simulation_config,
)
from data.municipality_data import normalize_municipality_id
from utils.formatting import format_pct, format_php
from ui.charts import build_net_income_distribution_chart, build_running_mean_convergence_chart
from ui.theme import render_page_banner


def render_simulation_runner_page() -> None:
    """Render the Simulation execution page."""
    render_page_banner("Simulation", "Set iterations and random seed, then run the Monte Carlo model.")

    cfg: SimulationConfig = st.session_state["sim_config"]

    c1, c2 = st.columns(2)
    with c1:
        cfg.farm.farm_id = st.text_input("Reference farm", value=cfg.farm.farm_id)
    with c2:
        cfg.farm.production_cycle = st.text_input("Production cycle", value=cfg.farm.production_cycle)

    dist_rows = [
        {"Variable": s["Variable"], "Distribution": s["Distribution"], "Parameters": s["Parameters"]}
        for s in (spec.to_summary_dict() for spec in cfg.active_distributions())
    ]
    st.dataframe(pd.DataFrame(dist_rows), width="stretch", hide_index=True)

    p1, p2 = st.columns(2)
    with p1:
        cfg.n_iterations = int(
            st.number_input("Iterations", min_value=MIN_ITERATIONS, max_value=MAX_ITERATIONS, value=int(cfg.n_iterations), step=1_000)
        )
    with p2:
        cfg.seed = int(
            st.number_input("Random seed", min_value=0, max_value=2_147_483_647, value=int(cfg.seed), step=1)
        )

    with st.expander("Advanced Settings"):
        a1, a2, a3 = st.columns(3)
        with a1:
            cfg.farm.location = st.text_input("Location", value=cfg.farm.location)
        with a2:
            size_v = st.number_input("Farm size (ha)", min_value=0.0, value=float(cfg.farm.farm_size_ha or 0.0), step=0.25)
            cfg.farm.farm_size_ha = float(size_v) if size_v > 0 else None
        with a3:
            cfg.confidence_level = float(
                st.select_slider("Mean CI level", options=[0.90, 0.95, 0.99], value=cfg.confidence_level if cfg.confidence_level in (0.90, 0.95, 0.99) else 0.95, format_func=lambda x: f"{int(x * 100)}%")
            )
        cfg.use_copula = st.checkbox("Enable Gaussian copula correlation", value=cfg.use_copula)
        if cfg.use_copula:
            curr = cfg.copula_corr or [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
            r1, r2, r3 = st.columns(3)
            with r1:
                r_yp = st.slider("Yield–Price", -0.85, 0.85, float(curr[0][1]), 0.05)
            with r2:
                r_yc = st.slider("Yield–Cost", -0.85, 0.85, float(curr[0][2]), 0.05)
            with r3:
                r_pc = st.slider("Price–Cost", -0.85, 0.85, float(curr[1][2]), 0.05)
            cfg.copula_corr = [[1.0, r_yp, r_yc], [r_yp, 1.0, r_pc], [r_yc, r_pc, 1.0]]
        else:
            cfg.copula_corr = None

    errors = validate_simulation_config(cfg)
    for err in errors:
        st.error(err)

    b1, _ = st.columns([1.0, 2.4])
    with b1:
        run_btn = st.button("Run Monte Carlo Simulation", type="primary", width="stretch", disabled=bool(errors))

    if run_btn:
        fp = cfg.fingerprint()
        cached_fp = st.session_state.get("sim_fingerprint")
        if cached_fp == fp and st.session_state.get("sim_result") is not None:
            res = st.session_state["sim_result"]
        else:
            bar = st.progress(0.0, text="Running simulation...")
            res = run_monte_carlo_simulation(cfg, progress_callback=lambda p: bar.progress(p))
            bar.empty()
            st.session_state["sim_result"] = res
            st.session_state["sim_fingerprint"] = fp
            # Invalidate stale dependent caches when inputs change
            for k in ("excel_report_bytes", "pdf_report_bytes", "excel_report_sim_id", "pdf_report_sim_id", "comp_verif_df"):
                st.session_state.pop(k, None)
        m_id = st.session_state.get("active_muni_id") or normalize_municipality_id(cfg.farm.location)
        if m_id:
            st.session_state.setdefault("sim_results_by_muni", {})[m_id] = res

    res: SimulationResult | None = st.session_state.get("sim_result")
    if res is not None:
        st.success(
            f"Completed {res.stats.n_iterations:,} iterations ({res.runtime_seconds*1000:.1f} ms) — "
            f"Mean: **{format_php(res.stats.mean)}** · Loss risk: **{format_pct(res.stats.prob_loss)}**"
        )
        g1, g2 = st.columns([1.15, 1.0])
        with g1:
            st.plotly_chart(build_net_income_distribution_chart(res, height=340), width="stretch")
        with g2:
            st.plotly_chart(build_running_mean_convergence_chart(res, height=340), width="stretch")

        nav_c1, _ = st.columns([1.0, 2.4])
        with nav_c1:
            st.button(
                "Open Analysis",
                width="stretch",
                on_click=lambda: st.session_state.__setitem__("nav_section", "Analysis"),
            )
