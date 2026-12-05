"""Export Service — read-only Excel, CSV, and PDF report generation."""

from __future__ import annotations

from typing import Any

from core.simulation import SimulationResult
from core.validation import UNAVAILABLE_EMPIRICAL_STATEMENT
from exports.csv_exporter import export_raw_csv, export_statistics_csv
from exports.excel_exporter import export_simulation_excel
from exports.pdf_exporter import generate_pdf_report
from services.analysis_service import get_verification_bundle


def build_raw_csv(sim_res: SimulationResult) -> bytes:
    return export_raw_csv(sim_res)


def build_summary_csv(sim_res: SimulationResult) -> bytes:
    return export_statistics_csv(sim_res)


def build_excel_workbook(session_state: Any, sim_res: SimulationResult) -> bytes:
    if (
        session_state.get("excel_report_sim_id") == sim_res.simulation_id
        and "excel_report_bytes" in session_state
    ):
        return session_state["excel_report_bytes"]

    verif = get_verification_bundle(session_state, sim_res)
    empirical_val = session_state.get("empirical_val") or {
        "performed": False,
        "message": UNAVAILABLE_EMPIRICAL_STATEMENT,
    }
    data = export_simulation_excel(
        sim_result=sim_res,
        datasets=session_state.get("datasets", {}),
        scenario_df=session_state.get("scenario_df"),
        oat_df=session_state.get("oat_df"),
        tornado_df=session_state.get("tornado_df"),
        corr_df=session_state.get("corr_df"),
        convergence=session_state.get("convergence_result"),
        math_verif=verif["math_verif"],
        input_val_df=verif["input_val_df"],
        comp_verif_df=verif["comp_verif_df"],
        empirical_val=empirical_val,
    )
    session_state["excel_report_bytes"] = data
    session_state["excel_report_sim_id"] = sim_res.simulation_id
    return data


def build_pdf_report(session_state: Any, sim_res: SimulationResult) -> bytes:
    if (
        session_state.get("pdf_report_sim_id") == sim_res.simulation_id
        and "pdf_report_bytes" in session_state
    ):
        return session_state["pdf_report_bytes"]

    verif = get_verification_bundle(session_state, sim_res)
    data = generate_pdf_report(
        sim_result=sim_res,
        scenario_df=session_state.get("scenario_df"),
        convergence=session_state.get("convergence_result"),
        math_verif=verif["math_verif"],
    )
    session_state["pdf_report_bytes"] = data
    session_state["pdf_report_sim_id"] = sim_res.simulation_id
    return data
