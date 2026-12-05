"""Structured 8-worksheet Excel workbook exporter for COPRION.

Generates a formatted .xlsx workbook containing:
    1. Simulation Summary
    2. Input Parameters
    3. Raw Simulation Results (applicable cost columns only, frozen headers, AutoFilter, PHP format)
    4. Descriptive Statistics
    5. Financial Risk Metrics
    6. Scenario Analysis
    7. Sensitivity Analysis
    8. Convergence Analysis
"""

from __future__ import annotations

from io import BytesIO
from typing import Any, Dict, Optional, Set
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from core.convergence import ConvergenceAssessment
from core.simulation import SimulationResult
from core.validation import MathematicalVerificationResult


HEADER_FILL = PatternFill(start_color="1B4332", end_color="1B4332", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", size=13, bold=True, color="1B4332")
SUBTITLE_FONT = Font(name="Calibri", size=10, italic=True, color="4B5563")
BODY_FONT = Font(name="Calibri", size=10, color="1F2421")

PHP_FORMAT = '"₱"#,##0.00'
PCT_FORMAT = "0.00%"
INT_FORMAT = "#,##0"
DEC_FORMAT = "#,##0.00"

ITEMIZED_COST_COLS = [
    "Simulated Labor Cost",
    "Simulated Harvesting Cost",
    "Simulated Drying Cost",
    "Simulated Transportation Cost",
    "Simulated Other Costs",
]


def get_exportable_raw_df(sim_result: SimulationResult) -> pd.DataFrame:
    """Return raw simulation DataFrame with only applicable cost columns (no fabricated breakdowns)."""
    df = sim_result.dataframe
    if sim_result.config.cost_mode == "total":
        return df.drop(columns=[c for c in ITEMIZED_COST_COLS if c in df.columns])
    return df


def _write_styled_table(
    ws,
    df: pd.DataFrame,
    start_row: int = 4,
    php_cols: Optional[Set[str]] = None,
    pct_cols: Optional[Set[str]] = None,
    int_cols: Optional[Set[str]] = None,
    dec_cols: Optional[Set[str]] = None,
    enable_autofilter: bool = False,
    freeze_header: bool = True,
) -> int:
    """Write a DataFrame with styled headers, number formats, frozen panes, and auto-width."""
    php_cols = php_cols or set()
    pct_cols = pct_cols or set()
    int_cols = int_cols or set()
    dec_cols = dec_cols or set()

    if df is None or df.empty:
        ws.cell(row=start_row, column=1, value="Not executed for this session.").font = SUBTITLE_FONT
        return start_row + 2

    cols = list(df.columns)
    for c_idx, col_name in enumerate(cols, start=1):
        cell = ws.cell(row=start_row, column=c_idx, value=str(col_name))
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for r_offset, row in enumerate(df.itertuples(index=False), start=1):
        r_idx = start_row + r_offset
        for c_idx, (col_name, val) in enumerate(zip(cols, row), start=1):
            if pd.isna(val):
                val = None
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.font = BODY_FONT
            if isinstance(val, (int, float)) and val is not None:
                if col_name in php_cols:
                    cell.number_format = PHP_FORMAT
                elif col_name in pct_cols:
                    cell.number_format = PCT_FORMAT
                elif col_name in int_cols:
                    cell.number_format = INT_FORMAT
                elif col_name in dec_cols:
                    cell.number_format = DEC_FORMAT

    last_row = start_row + len(df)
    last_col_letter = get_column_letter(len(cols))

    if freeze_header:
        ws.freeze_panes = f"A{start_row + 1}"
    if enable_autofilter and len(df) > 0:
        ws.auto_filter.ref = f"A{start_row}:{last_col_letter}{last_row}"

    sample_end = min(last_row, start_row + 60)
    for c_idx, col_name in enumerate(cols, start=1):
        col_letter = get_column_letter(c_idx)
        max_len = len(str(col_name))
        for r in range(start_row + 1, sample_end + 1):
            v = ws.cell(row=r, column=c_idx).value
            if v is not None:
                max_len = max(max_len, len(str(v)))
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 15), 48)

    return last_row + 2


def _write_metric_unit_table(ws, df: pd.DataFrame, start_row: int = 4) -> None:
    """Write a (Metric, Value, Unit) table with PHP and percentage formatting."""
    headers = ["Metric", "Value", "Unit"]
    for c_idx, h in enumerate(headers, start=1):
        c = ws.cell(row=start_row, column=c_idx, value=h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center")
    ws.freeze_panes = f"A{start_row + 1}"

    for r_idx, row in enumerate(df.itertuples(index=False), start=start_row + 1):
        ws.cell(row=r_idx, column=1, value=row.Metric).font = BODY_FONT
        val_cell = ws.cell(row=r_idx, column=2, value=row.Value)
        val_cell.font = BODY_FONT
        if row.Unit == "PHP/cycle" and isinstance(row.Value, (int, float)):
            val_cell.number_format = PHP_FORMAT
        elif row.Unit == "Probability" and isinstance(row.Value, (int, float)):
            val_cell.number_format = PCT_FORMAT
        elif isinstance(row.Value, float):
            val_cell.number_format = "0.0000"
        ws.cell(row=r_idx, column=3, value=row.Unit).font = SUBTITLE_FONT

    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 18


def export_simulation_excel(
    sim_result: SimulationResult,
    datasets: Optional[Dict[str, Any]] = None,
    scenario_df: Optional[pd.DataFrame] = None,
    oat_df: Optional[pd.DataFrame] = None,
    tornado_df: Optional[pd.DataFrame] = None,
    corr_df: Optional[pd.DataFrame] = None,
    convergence: Optional[ConvergenceAssessment] = None,
    math_verif: Optional[MathematicalVerificationResult] = None,
    input_val_df: Optional[pd.DataFrame] = None,
    comp_verif_df: Optional[pd.DataFrame] = None,
    empirical_val: Optional[Dict[str, Any]] = None,
    max_raw_rows: int = 50_000,
) -> bytes:
    """Build the 8-worksheet research Excel workbook corresponding to `sim_result`."""
    wb = Workbook()
    cfg = sim_result.config
    st = sim_result.stats

    # 1. Simulation Summary
    ws_sum = wb.active
    ws_sum.title = "Simulation Summary"
    ws_sum["A1"] = "COPRA RISK ANALYTICS — MONTE CARLO SIMULATION SUMMARY"
    ws_sum["A1"].font = TITLE_FONT
    ws_sum["A2"] = (
        "A Localized Python-Based Monte Carlo Simulation Model for Assessing Copra Farmer "
        "Income Risk and Variability under Price and Yield Uncertainty in Camarines Norte"
    )
    ws_sum["A2"].font = SUBTITLE_FONT

    summary_rows = [
        ("Simulation Identifier", sim_result.simulation_id or f"SIM-S{cfg.seed}-N{cfg.n_iterations}", ""),
        ("Simulation Date", sim_result.timestamp, "YYYY-MM-DD HH:MM:SS"),
        ("Number of Iterations (N)", cfg.n_iterations, "Cycles"),
        ("Random Seed", cfg.seed, "numpy.random.default_rng"),
        ("Reference Farm", cfg.farm.farm_id, ""),
        ("Production Cycle", cfg.farm.production_cycle, ""),
        ("Cost Mode", cfg.cost_mode, ""),
        ("Mean Gross Revenue", st.mean_gross_revenue, "PHP/cycle"),
        ("Mean Production Cost", st.mean_production_cost, "PHP/cycle"),
        ("Mean Net Income", st.mean, "PHP/cycle"),
        ("Median Net Income", st.median, "PHP/cycle"),
        ("Standard Deviation (Outcome Variability)", st.std, "PHP/cycle"),
        ("Monte Carlo Standard Error (MCSE)", st.mcse, "PHP/cycle"),
        ("Probability of Financial Loss P(NI < 0)", st.prob_loss, "Probability"),
        ("Probability of Positive Income P(NI > 0)", st.prob_positive, "Probability"),
        ("Probability of Breaking Even P(NI = 0)", st.prob_breakeven, "Probability"),
        ("5th Percentile", st.p05, "PHP/cycle"),
        ("95th Percentile", st.p95, "PHP/cycle"),
        ("Expected Shortfall (Lower 5% Tail)", st.expected_shortfall_5pct, "PHP/cycle"),
    ]
    for c_idx, h in enumerate(["Field", "Value", "Unit / Format"], start=1):
        cell = ws_sum.cell(row=4, column=c_idx, value=h)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
    ws_sum.freeze_panes = "A5"

    for r_idx, (fld, val, unit) in enumerate(summary_rows, start=5):
        ws_sum.cell(row=r_idx, column=1, value=fld).font = BODY_FONT
        c_val = ws_sum.cell(row=r_idx, column=2, value=val)
        c_val.font = BODY_FONT
        if unit == "PHP/cycle" and isinstance(val, (int, float)):
            c_val.number_format = PHP_FORMAT
        elif unit == "Probability" and isinstance(val, (int, float)):
            c_val.number_format = PCT_FORMAT
        elif unit == "Cycles" and isinstance(val, int):
            c_val.number_format = INT_FORMAT
        ws_sum.cell(row=r_idx, column=3, value=unit).font = SUBTITLE_FONT
    ws_sum.column_dimensions["A"].width = 40
    ws_sum.column_dimensions["B"].width = 36
    ws_sum.column_dimensions["C"].width = 24

    # 2. Input Parameters
    ws_inp = wb.create_sheet("Input Parameters")
    ws_inp["A1"] = "INPUT PROBABILITY DISTRIBUTIONS"
    ws_inp["A1"].font = TITLE_FONT
    ws_inp["A2"] = f"Production cost mode: {cfg.cost_mode}"
    ws_inp["A2"].font = SUBTITLE_FONT
    inp_rows = []
    for spec in cfg.active_distributions():
        s = spec.to_summary_dict()
        inp_rows.append(
            {
                "Variable": s["Variable"],
                "Distribution": s["Distribution"],
                "Parameters": s["Parameters"],
                "Unit": s["Unit"] or ("kg/cycle" if "Yield" in s["Variable"] else ("PHP/kg" if "Price" in s["Variable"] else "PHP/cycle")),
            }
        )
    _write_styled_table(ws_inp, pd.DataFrame(inp_rows), start_row=4)

    # 3. Raw Simulation Results (applicable cost columns only)
    ws_raw = wb.create_sheet("Raw Simulation Results")
    ws_raw["A1"] = f"RAW SIMULATION RESULTS (ID={sim_result.simulation_id}, Seed={cfg.seed}, N={cfg.n_iterations:,})"
    ws_raw["A1"].font = TITLE_FONT
    raw_df = get_exportable_raw_df(sim_result)
    if len(raw_df) > max_raw_rows:
        ws_raw["A2"] = f"Showing first {max_raw_rows:,} of {len(raw_df):,} iterations. Use CSV export for all rows."
        ws_raw["A2"].font = SUBTITLE_FONT
        raw_df = raw_df.head(max_raw_rows)
    else:
        ws_raw["A2"] = "Complete iteration-level simulation outputs."
        ws_raw["A2"].font = SUBTITLE_FONT

    raw_php_cols = {
        "Simulated Selling Price",
        "Simulated Gross Revenue",
        "Simulated Labor Cost",
        "Simulated Harvesting Cost",
        "Simulated Drying Cost",
        "Simulated Transportation Cost",
        "Simulated Other Costs",
        "Total Production Cost",
        "Net Income",
    }
    _write_styled_table(
        ws_raw,
        raw_df,
        start_row=4,
        php_cols=raw_php_cols,
        int_cols={"Iteration Number"},
        dec_cols={"Simulated Yield"},
        enable_autofilter=True,
        freeze_header=True,
    )

    # 4. Descriptive Statistics
    ws_desc = wb.create_sheet("Descriptive Statistics")
    ws_desc["A1"] = "DESCRIPTIVE STATISTICS — SIMULATED NET INCOME"
    ws_desc["A1"].font = TITLE_FONT
    ws_desc["A2"] = "Distribution quantiles and variability across all simulated harvest cycles."
    ws_desc["A2"].font = SUBTITLE_FONT
    _write_metric_unit_table(ws_desc, st.to_descriptive_table(), start_row=4)

    # 5. Financial Risk Metrics
    ws_risk = wb.create_sheet("Financial Risk Metrics")
    ws_risk["A1"] = "FINANCIAL RISK & SIMULATION RELIABILITY METRICS"
    ws_risk["A1"].font = TITLE_FONT
    ws_risk["A2"] = (
        "MCSE = SD / sqrt(N) measures numerical precision of the estimated mean; "
        "do not interpret the Mean CI as a prediction interval for individual farm outcomes."
    )
    ws_risk["A2"].font = SUBTITLE_FONT
    _write_metric_unit_table(ws_risk, st.to_risk_table(), start_row=4)

    # 6. Scenario Analysis
    ws_scen = wb.create_sheet("Scenario Analysis")
    ws_scen["A1"] = "SCENARIO ANALYSIS"
    ws_scen["A1"].font = TITLE_FONT
    _write_styled_table(
        ws_scen,
        scenario_df if scenario_df is not None else pd.DataFrame(),
        start_row=4,
        php_cols={"Mean Net Income", "Median Net Income", "Standard Deviation", "5th Percentile", "95th Percentile"},
        pct_cols={"Probability of Financial Loss"},
    )

    # 7. Sensitivity Analysis
    ws_sens = wb.create_sheet("Sensitivity Analysis")
    ws_sens["A1"] = "SENSITIVITY & CORRELATION ANALYSIS"
    ws_sens["A1"].font = TITLE_FONT
    ws_sens["A2"] = "Correlation measures statistical association in simulated outputs, not proof of causation."
    ws_sens["A2"].font = SUBTITLE_FONT
    next_r = _write_styled_table(
        ws_sens,
        corr_df if corr_df is not None else pd.DataFrame(),
        start_row=4,
        dec_cols={"Spearman Rank Correlation (rho)", "Pearson Correlation (r)"},
        pct_cols={"Squared Rank Correlation (Approx. Share)"},
    )
    if tornado_df is not None and not tornado_df.empty:
        ws_sens.cell(row=next_r, column=1, value="TORNADO SENSITIVITY").font = TITLE_FONT
        next_r = _write_styled_table(
            ws_sens,
            tornado_df,
            start_row=next_r + 1,
            php_cols={"Low Case Mean", "High Case Mean", "Low Delta", "High Delta", "Total Swing"},
            freeze_header=False,
        )
    if oat_df is not None and not oat_df.empty:
        ws_sens.cell(row=next_r, column=1, value="ONE-AT-A-TIME SENSITIVITY").font = TITLE_FONT
        _write_styled_table(
            ws_sens,
            oat_df,
            start_row=next_r + 1,
            php_cols={"Mean Net Income", "Median Net Income", "5th Percentile"},
            pct_cols={"Probability of Loss"},
            freeze_header=False,
        )

    # 8. Convergence Analysis
    ws_conv = wb.create_sheet("Convergence Analysis")
    ws_conv["A1"] = "CONVERGENCE ANALYSIS (NUMERICAL STABILITY)"
    ws_conv["A1"].font = TITLE_FONT
    if convergence is not None:
        ws_conv["A2"] = convergence.summary_text
        ws_conv["A2"].font = BODY_FONT
        ws_conv["A3"] = convergence.methodological_caution
        ws_conv["A3"].font = SUBTITLE_FONT
        _write_styled_table(
            ws_conv,
            convergence.table,
            start_row=5,
            php_cols={"Mean Net Income", "Standard Deviation", "Monte Carlo Standard Error (MCSE)", "Delta Mean (PHP)", "Delta Std Dev (PHP)"},
            pct_cols={"Probability of Financial Loss"},
            int_cols={"Iterations (N)"},
        )
    else:
        ws_conv["A2"] = "Convergence analysis was not executed prior to export."
        ws_conv["A2"].font = SUBTITLE_FONT

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()
