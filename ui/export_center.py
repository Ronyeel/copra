"""Export page — read-only on-demand Excel, CSV, and PDF exports via services.export_service."""

from __future__ import annotations

import streamlit as st

from services.export_service import (
    build_excel_workbook,
    build_pdf_report,
    build_raw_csv,
    build_summary_csv,
)
from services.state_service import get_latest_simulation, navigate_to
from ui.theme import render_page_banner
from utils.formatting import format_pct, format_php


@st.cache_data(show_spinner=False, max_entries=8)
def _cached_raw_csv(sim_id: str, _sim_res) -> bytes:
    return build_raw_csv(_sim_res)


@st.cache_data(show_spinner=False, max_entries=8)
def _cached_stats_csv(sim_id: str, _sim_res) -> bytes:
    return build_summary_csv(_sim_res)


def render_export_center_page() -> None:
    """Render the read-only Export page consuming the latest completed SimulationResult."""
    render_page_banner("Export", "Download Excel workbooks, raw CSV iterations, statistical summaries, or PDF reports.")

    sim_res = get_latest_simulation()
    if sim_res is None:
        st.markdown(
            '<div class="research-note">No simulation completed yet. Run a simulation before exporting.</div>',
            unsafe_allow_html=True,
        )
        st.button("Go to Simulation", type="primary", on_click=navigate_to, args=("Simulation",))
        return

    cfg = sim_res.config
    st.caption(
        f"`{sim_res.simulation_id}` · {cfg.n_iterations:,} iterations · Seed {cfg.seed} · "
        f"Mean: {format_php(sim_res.stats.mean)} · Loss risk: {format_pct(sim_res.stats.prob_loss)}"
    )

    # 1. Complete 8-Worksheet Excel Workbook
    st.markdown("#### 1. Complete Research Workbook (Excel .xlsx)")
    st.caption(
        "8 formatted worksheets: Simulation Summary, Input Parameters, Raw Simulation Results "
        "(applicable cost columns only), Descriptive Statistics, Financial Risk Metrics, "
        "Scenario Analysis, Sensitivity Analysis, and Convergence Analysis."
    )
    e1, e2 = st.columns([1.1, 2.2])
    with e1:
        if st.session_state.get("excel_report_sim_id") != sim_res.simulation_id or "excel_report_bytes" not in st.session_state:
            if st.button("Prepare Excel Workbook", type="primary", width="stretch"):
                with st.spinner("Generating 8-worksheet Excel workbook..."):
                    build_excel_workbook(st.session_state, sim_res)
                st.rerun()
        else:
            st.download_button(
                "Download Complete Excel Workbook",
                data=st.session_state["excel_report_bytes"],
                file_name=f"copra_risk_workbook_{sim_res.simulation_id}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                width="stretch",
            )
    with e2:
        st.caption("Includes all analyses completed in this session (scenarios, sensitivity, convergence).")

    st.markdown("---")

    # 2-4. Raw CSV, Summary CSV, and PDF Report
    c_raw, c_stat, c_pdf = st.columns(3, gap="medium")
    with c_raw:
        st.markdown("#### 2. Raw Simulation Observations")
        st.caption("All simulated harvest cycles (Yield, Price, Costs, Gross Revenue, Net Income).")
        st.download_button(
            "Download Raw CSV",
            data=_cached_raw_csv(sim_res.simulation_id, sim_res),
            file_name=f"copra_raw_results_{sim_res.simulation_id}.csv",
            mime="text/csv",
            width="stretch",
        )

    with c_stat:
        st.markdown("#### 3. Statistical Summary")
        st.caption("Aggregated descriptive statistics and financial risk indicators.")
        st.download_button(
            "Download Summary CSV",
            data=_cached_stats_csv(sim_res.simulation_id, sim_res),
            file_name=f"copra_summary_{sim_res.simulation_id}.csv",
            mime="text/csv",
            width="stretch",
        )

    with c_pdf:
        st.markdown("#### 4. PDF Research Report")
        st.caption("Formatted academic summary with embedded net income distribution chart.")
        if st.session_state.get("pdf_report_sim_id") != sim_res.simulation_id or "pdf_report_bytes" not in st.session_state:
            if st.button("Prepare PDF Report", width="stretch"):
                with st.spinner("Generating PDF report..."):
                    build_pdf_report(st.session_state, sim_res)
                st.rerun()
        else:
            st.download_button(
                "Download PDF Report",
                data=st.session_state["pdf_report_bytes"],
                file_name=f"copra_risk_report_{sim_res.simulation_id}.pdf",
                mime="application/pdf",
                width="stretch",
            )
