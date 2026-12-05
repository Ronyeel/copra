"""Export page — fast, on-demand retrieval of Excel workbook, raw CSV, statistical summary, and PDF report."""

from __future__ import annotations

import streamlit as st

from core.simulation import SimulationConfig, SimulationResult
from core.validation import (
    UNAVAILABLE_EMPIRICAL_STATEMENT,
    run_computational_verification,
    run_input_validation_checks,
    run_mathematical_verification,
)
from exports.csv_exporter import export_raw_csv, export_statistics_csv
from exports.excel_exporter import export_simulation_excel
from exports.pdf_exporter import generate_pdf_report
from utils.formatting import format_pct, format_php
from ui.theme import render_page_banner


@st.cache_data(show_spinner=False, max_entries=8)
def _cached_raw_csv(sim_id: str, _sim_res: SimulationResult) -> bytes:
    return export_raw_csv(_sim_res)


@st.cache_data(show_spinner=False, max_entries=8)
def _cached_stats_csv(sim_id: str, _sim_res: SimulationResult) -> bytes:
    return export_statistics_csv(_sim_res)


def render_export_center_page() -> None:
    """Render the fast, on-demand Export page."""
    render_page_banner("Export", "Download Excel workbooks, raw CSV iterations, statistical summaries, or PDF reports.")

    cfg: SimulationConfig = st.session_state["sim_config"]
    sim_res: SimulationResult | None = st.session_state.get("sim_result")

    if sim_res is None:
        st.markdown(
            '<div class="research-note">No simulation completed yet. Run a simulation before exporting.</div>',
            unsafe_allow_html=True,
        )
        st.button(
            "Go to Simulation",
            type="primary",
            on_click=lambda: st.session_state.__setitem__("nav_section", "Simulation"),
        )
        return

    st.caption(
        f"`{sim_res.simulation_id}` · {cfg.n_iterations:,} iterations · Seed {cfg.seed} · "
        f"Mean: {format_php(sim_res.stats.mean)} · Loss risk: {format_pct(sim_res.stats.prob_loss)}"
    )

    datasets = st.session_state.get("datasets", {})
    scenario_df = st.session_state.get("scenario_df")
    oat_df = st.session_state.get("oat_df")
    tornado_df = st.session_state.get("tornado_df")
    corr_df = st.session_state.get("corr_df")
    convergence = st.session_state.get("convergence_result")
    empirical_val = st.session_state.get("empirical_val") or {
        "performed": False,
        "message": UNAVAILABLE_EMPIRICAL_STATEMENT,
    }

    # Primary Export: Complete 8-Worksheet Excel Workbook (on-demand to keep page load instant)
    st.markdown("#### 1. Complete Research Workbook (Excel .xlsx)")
    st.caption(
        "Contains 8 formatted worksheets: Simulation Summary, Input Parameters, Raw Simulation Results "
        "(applicable cost columns only, frozen headers, AutoFilter, ₱ formatting), Descriptive Statistics, "
        "Financial Risk Metrics, Scenario Analysis, Sensitivity Analysis, and Convergence Analysis."
    )
    excel_cache_id = st.session_state.get("excel_report_sim_id")
    e1, e2 = st.columns([1.1, 2.2])
    with e1:
        if excel_cache_id != sim_res.simulation_id or "excel_report_bytes" not in st.session_state:
            if st.button("Prepare Excel Workbook", type="primary", width="stretch"):
                with st.spinner("Generating 8-worksheet Excel workbook..."):
                    math_verif = st.session_state.get("math_verif") or run_mathematical_verification()
                    input_val_df = st.session_state.get("input_val_df")
                    if input_val_df is None:
                        input_val_df = run_input_validation_checks(cfg)
                    comp_verif_df = st.session_state.get("comp_verif_df")
                    if comp_verif_df is None:
                        comp_verif_df = run_computational_verification(cfg)
                    st.session_state["excel_report_bytes"] = export_simulation_excel(
                        sim_result=sim_res,
                        datasets=datasets,
                        scenario_df=scenario_df,
                        oat_df=oat_df,
                        tornado_df=tornado_df,
                        corr_df=corr_df,
                        convergence=convergence,
                        math_verif=math_verif,
                        input_val_df=input_val_df,
                        comp_verif_df=comp_verif_df,
                        empirical_val=empirical_val,
                    )
                    st.session_state["excel_report_sim_id"] = sim_res.simulation_id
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

    # Secondary Exports: Cached CSVs & on-demand PDF
    c_raw, c_stat, c_pdf = st.columns(3, gap="medium")

    with c_raw:
        st.markdown("#### 2. Raw Simulation Observations")
        st.caption(
            f"All {cfg.n_iterations:,} individual simulated harvest cycles in UTF-8 CSV format."
        )
        st.download_button(
            "Download Raw Simulation CSV",
            data=_cached_raw_csv(sim_res.simulation_id, sim_res),
            file_name=f"copra_risk_raw_{sim_res.simulation_id}.csv",
            mime="text/csv",
            width="stretch",
        )

    with c_stat:
        st.markdown("#### 3. Statistical Summary")
        st.caption(
            "Aggregated descriptive & financial risk measures in CSV format."
        )
        st.download_button(
            "Download Statistical Summary",
            data=_cached_stats_csv(sim_res.simulation_id, sim_res),
            file_name=f"copra_risk_summary_{sim_res.simulation_id}.csv",
            mime="text/csv",
            width="stretch",
        )

    with c_pdf:
        st.markdown("#### 4. PDF Research Report")
        st.caption(
            "Formatted academic report with embedded Net Income Histogram & CDF plots."
        )
        pdf_cache_id = st.session_state.get("pdf_report_sim_id")
        if pdf_cache_id != sim_res.simulation_id or "pdf_report_bytes" not in st.session_state:
            if st.button("Prepare PDF Report", width="stretch"):
                with st.spinner("Rendering PDF report..."):
                    math_verif = st.session_state.get("math_verif") or run_mathematical_verification()
                    comp_verif_df = st.session_state.get("comp_verif_df")
                    if comp_verif_df is None:
                        comp_verif_df = run_computational_verification(cfg)
                    st.session_state["pdf_report_bytes"] = generate_pdf_report(
                        sim_result=sim_res,
                        datasets=datasets,
                        scenario_df=scenario_df,
                        corr_df=corr_df,
                        convergence=convergence,
                        math_verif=math_verif,
                        comp_verif_df=comp_verif_df,
                        empirical_val=empirical_val,
                    )
                    st.session_state["pdf_report_sim_id"] = sim_res.simulation_id
                    st.rerun()
        else:
            st.download_button(
                "Download PDF Research Report",
                data=st.session_state["pdf_report_bytes"],
                file_name=f"copra_risk_report_{sim_res.simulation_id}.pdf",
                mime="application/pdf",
                width="stretch",
            )
