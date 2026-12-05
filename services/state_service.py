"""Centralized Streamlit session-state initialization and cache invalidation."""

from __future__ import annotations

from typing import Any, Dict, Optional
import streamlit as st

from core.simulation import SimulationConfig, SimulationResult
from data.municipality_data import load_default_municipal_price_table


NAV_SECTIONS = [
    "Overview",
    "Inputs",
    "Simulation",
    "Results",
    "Export",
]

DEPENDENT_CACHE_KEYS = (
    "scenario_df",
    "scenario_sim_id",
    "oat_df",
    "tornado_df",
    "tornado_base_mean",
    "tornado_swing_pct",
    "corr_df",
    "sensitivity_sim_id",
    "convergence_result",
    "convergence_tol_pct",
    "convergence_sim_id",
    "excel_report_bytes",
    "excel_report_sim_id",
    "pdf_report_bytes",
    "pdf_report_sim_id",
    "comp_verif_df",
)


def init_app_state() -> None:
    """Initialize all persistent session-state slots once per browser session."""
    if "sim_config" not in st.session_state:
        st.session_state["sim_config"] = SimulationConfig()
    if "nav_section" not in st.session_state:
        st.session_state["nav_section"] = "Overview"
    if "selected_municipality" not in st.session_state:
        st.session_state["selected_municipality"] = "daet"
    if "datasets" not in st.session_state:
        st.session_state["datasets"] = {}
    if "empirical_arrays" not in st.session_state:
        st.session_state["empirical_arrays"] = {}
    if "sim_results_by_muni" not in st.session_state:
        st.session_state["sim_results_by_muni"] = {}
    if "muni_tables" not in st.session_state:
        st.session_state["muni_tables"] = {}
    if "muni_data_version" not in st.session_state:
        st.session_state["muni_data_version"] = 0
    if "import_history" not in st.session_state:
        st.session_state["import_history"] = []

    # Auto-load Camarines Norte 2016-2025 municipal copra price workbook once
    if "price" not in st.session_state["muni_tables"]:
        default_tbl = load_default_municipal_price_table()
        if default_tbl is not None:
            st.session_state["muni_tables"]["price"] = default_tbl


def navigate_to(section: str) -> None:
    """Single-rerun navigation callback."""
    if section in NAV_SECTIONS:
        st.session_state["nav_section"] = section


def get_config() -> SimulationConfig:
    init_app_state()
    return st.session_state["sim_config"]


def get_latest_simulation() -> Optional[SimulationResult]:
    return st.session_state.get("sim_result")


def invalidate_dependent_caches() -> None:
    """Clear derived analysis and export caches when a new simulation is executed."""
    for key in DEPENDENT_CACHE_KEYS:
        st.session_state.pop(key, None)


def get_session_datasets() -> Dict[str, Any]:
    init_app_state()
    return st.session_state["datasets"]
