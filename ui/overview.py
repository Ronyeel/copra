"""Overview page — concise status, selected municipality, latest results, and direct workflow actions."""

from __future__ import annotations

import streamlit as st

from data.municipality_data import MUNICIPALITY_REGISTRY
from services.state_service import get_config, get_latest_simulation, navigate_to
from ui.charts import build_net_income_distribution_chart
from ui.theme import render_metric_tile, render_page_banner
from utils.formatting import format_pct, format_php


def render_overview_page() -> None:
    """Render a minimal, uncluttered Overview page."""
    cfg = get_config()
    res = get_latest_simulation()
    sel_muni = st.session_state.get("selected_municipality")
    muni_label = MUNICIPALITY_REGISTRY[sel_muni]["name"] if sel_muni in MUNICIPALITY_REGISTRY else None

    render_page_banner(
        "Overview",
        "Monte Carlo income risk simulator for Camarines Norte copra farming.",
    )

    if res is None:
        muni_txt = f" · Selected municipality: **{muni_label}**" if muni_label else ""
        st.markdown(
            f'<div class="research-note">No simulation completed yet. '
            f"Configured for <strong>{cfg.n_iterations:,} iterations</strong> (seed {cfg.seed}){muni_txt}.</div>",
            unsafe_allow_html=True,
        )
        c1, c2, _ = st.columns([1.0, 1.0, 1.6])
        with c1:
            st.button("Configure Inputs & Data", type="primary", width="stretch", on_click=navigate_to, args=("Inputs",))
        with c2:
            st.button("Go to Simulation", width="stretch", on_click=navigate_to, args=("Simulation",))
        return

    s = res.stats
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        render_metric_tile("Expected Net Income", format_php(s.mean), f"±{format_php(s.mcse)} MCSE", tone="positive" if s.mean >= 0 else "negative")
    with m2:
        render_metric_tile("Median Net Income", format_php(s.median), "50th percentile", tone="positive" if s.median >= 0 else "negative")
    with m3:
        render_metric_tile("Probability of Loss", format_pct(s.prob_loss), "P(NI < ₱0)", tone="negative" if s.prob_loss > 0.05 else "neutral")
    with m4:
        render_metric_tile("Iterations", f"{s.n_iterations:,}", f"Seed {res.config.seed} · {muni_label or res.config.farm.location}")

    st.plotly_chart(build_net_income_distribution_chart(res, height=360), width="stretch")

    c1, _ = st.columns([1.0, 2.4])
    with c1:
        st.button("View Full Results", type="primary", width="stretch", on_click=navigate_to, args=("Results",))
