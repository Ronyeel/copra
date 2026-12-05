"""COPRA RISK ANALYTICS — Traditional Agricultural Financial Risk Simulator.

Run locally with:
    streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

from core.simulation import SimulationConfig
from ui.analysis import render_analysis_page
from ui.export_center import render_export_center_page
from ui.inputs import render_inputs_page
from ui.overview import render_overview_page
from ui.simulation import render_simulation_runner_page
from ui.theme import inject_custom_css


st.set_page_config(
    page_title="Copra Risk Analytics — Camarines Norte",
    layout="wide",
    initial_sidebar_state="collapsed",
)

NAV_SECTIONS = [
    "Overview",
    "Inputs",
    "Simulation",
    "Analysis",
    "Export",
]


def navigate_to(section: str) -> None:
    """Single-rerun navigation callback (eliminates double-rerun lag)."""
    if section in NAV_SECTIONS:
        st.session_state["nav_section"] = section


def _init_session_state() -> None:
    if "sim_config" not in st.session_state:
        st.session_state["sim_config"] = SimulationConfig()
    if "datasets" not in st.session_state:
        st.session_state["datasets"] = {}
    if "nav_section" not in st.session_state:
        st.session_state["nav_section"] = "Overview"


def _render_header_and_nav() -> str:
    """Render responsive forest-green header + 5-item single-rerun navigation bar."""
    st.markdown(
        '<div class="app-topbar">'
        '<span class="brand-name">COPRA RISK ANALYTICS</span>'
        '<span class="brand-sub">Camarines Norte Monte Carlo Income Simulator</span>'
        '</div>',
        unsafe_allow_html=True,
    )

    active = st.session_state["nav_section"]
    # Marker + 5 equal columns styled as a seamless responsive nav strip
    with st.container(key="top_nav_bar"):
        cols = st.columns(5, gap="small")
        for col, name in zip(cols, NAV_SECTIONS):
            with col:
                st.button(
                    name,
                    key=f"topnav_{name}",
                    type="primary" if active == name else "secondary",
                    width="stretch",
                    on_click=navigate_to,
                    args=(name,),
                )

    return st.session_state["nav_section"]


def main() -> None:
    _init_session_state()
    inject_custom_css()

    section = _render_header_and_nav()

    if section == "Overview":
        render_overview_page()
    elif section == "Inputs":
        render_inputs_page()
    elif section == "Simulation":
        render_simulation_runner_page()
    elif section == "Analysis":
        render_analysis_page()
    elif section == "Export":
        render_export_center_page()


if __name__ == "__main__":
    main()
