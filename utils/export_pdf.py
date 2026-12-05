"""PDF Research Report generator using ReportLab and Matplotlib.

Produces a structured academic report containing all 13 required sections:
    1.  Study Title
    2.  Simulation Configuration
    3.  Data Sources and Assumptions
    4.  Probability Distribution Parameters
    5.  Mathematical Model
    6.  Simulation Results (with embedded distribution plot)
    7.  Descriptive Statistics
    8.  Financial Loss Probability
    9.  Scenario Analysis
    10. Sensitivity Analysis
    11. Convergence Analysis
    12. Verification Results
    13. Limitations and Interpretation
"""

from __future__ import annotations

from io import BytesIO
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _HAS_MATPLOTLIB = True
except ImportError:
    _HAS_MATPLOTLIB = False

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from core.convergence import ConvergenceAssessment
from core.simulation import SimulationResult
from core.validation import MathematicalVerificationResult, UNAVAILABLE_EMPIRICAL_STATEMENT
from utils.formatting import format_pct, format_php_ascii


DARK_GREEN = colors.HexColor("#1B4332")
MID_GREEN = colors.HexColor("#2D6A4F")
LIGHT_BG = colors.HexColor("#F3F6F4")
BORDER_GRAY = colors.HexColor("#CBD5E1")
TEXT_DARK = colors.HexColor("#1F2937")
TEXT_MUTED = colors.HexColor("#4B5563")


def _make_distribution_flowable(sim_result: SimulationResult):
    """Return a Matplotlib PNG Image if available, or a lightweight ReportLab vector histogram."""
    ni = sim_result.dataframe["Net Income"].to_numpy()
    if _HAS_MATPLOTLIB:
        return Image(_make_distribution_figure(sim_result), width=7.1 * inch, height=2.68 * inch)

    counts, edges = np.histogram(ni, bins=24)
    d = Drawing(510, 175)
    d.add(String(10, 160, "Simulated Net Income Distribution (Frequency)", fontName="Helvetica-Bold", fontSize=9.5, fillColor=DARK_GREEN))
    bc = VerticalBarChart()
    bc.x = 45
    bc.y = 25
    bc.height = 125
    bc.width = 450
    bc.data = [counts.tolist()]
    bc.bars[0].fillColor = DARK_GREEN
    bc.valueAxis.valueMin = 0
    bc.categoryAxis.categoryNames = [f"{int(e/1000)}k" if i % 4 == 0 else "" for i, e in enumerate(edges[:-1])]
    bc.categoryAxis.labels.fontSize = 7
    bc.valueAxis.labels.fontSize = 7
    d.add(bc)
    return d


def _make_distribution_figure(sim_result: SimulationResult) -> BytesIO:
    """Create a clean Matplotlib histogram + ECDF figure for embedding in the PDF report."""
    ni = sim_result.dataframe["Net Income"].to_numpy()
    st = sim_result.stats

    fig, axes = plt.subplots(1, 2, figsize=(8.2, 3.1), dpi=160)
    fig.patch.set_facecolor("white")

    # Left: Net Income Histogram
    ax1 = axes[0]
    neg = ni[ni < 0]
    pos = ni[ni >= 0]
    bins = np.linspace(np.min(ni), np.max(ni), 45)
    if neg.size > 0:
        ax1.hist(neg, bins=bins, color="#DC2626", alpha=0.72, label="Loss (NI < 0)")
    if pos.size > 0:
        ax1.hist(pos, bins=bins, color="#1B4332", alpha=0.78, label="Positive (NI >= 0)")
    ax1.axvline(0, color="#111827", linestyle="--", linewidth=1.1, label="Zero Line")
    ax1.axvline(st.mean, color="#D97706", linestyle="-", linewidth=1.4, label="Mean")
    ax1.axvline(st.median, color="#2563EB", linestyle=":", linewidth=1.4, label="Median")
    ax1.set_title("Simulated Net Income Distribution", fontsize=9.5, fontweight="bold", color="#1B4332")
    ax1.set_xlabel("Net Income (PHP / cycle)", fontsize=8)
    ax1.set_ylabel("Frequency", fontsize=8)
    ax1.tick_params(labelsize=7.5)
    ax1.legend(fontsize=6.5, frameon=False)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)

    # Right: Empirical CDF
    ax2 = axes[1]
    sorted_ni = np.sort(ni)
    cdf = np.arange(1, len(sorted_ni) + 1) / len(sorted_ni)
    step = max(1, len(sorted_ni) // 1500)
    ax2.plot(sorted_ni[::step], cdf[::step], color="#1B4332", linewidth=1.5)
    ax2.axvline(0, color="#DC2626", linestyle="--", linewidth=1.0, label=f"P(NI<0) = {st.prob_loss*100:.1f}%")
    ax2.axhline(0.05, color="#6B7280", linestyle=":", linewidth=0.9)
    ax2.set_title("Cumulative Probability Distribution (CDF)", fontsize=9.5, fontweight="bold", color="#1B4332")
    ax2.set_xlabel("Net Income (PHP / cycle)", fontsize=8)
    ax2.set_ylabel("Cumulative Probability", fontsize=8)
    ax2.tick_params(labelsize=7.5)
    ax2.legend(fontsize=7, frameon=False)
    ax2.grid(True, linestyle="--", alpha=0.35)

    plt.tight_layout()
    img_buf = BytesIO()
    fig.savefig(img_buf, format="png", dpi=160)
    plt.close(fig)
    img_buf.seek(0)
    return img_buf


def _styled_table(data: List[List[str]], col_widths: Optional[List[float]] = None) -> Table:
    """Create a consistently styled ReportLab table."""
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), DARK_GREEN),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("TEXTCOLOR", (0, 1), (-1, -1), TEXT_DARK),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                ("GRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tbl


def generate_pdf_report(
    sim_result: SimulationResult,
    datasets: Optional[Dict[str, Any]] = None,
    scenario_df: Optional[pd.DataFrame] = None,
    corr_df: Optional[pd.DataFrame] = None,
    convergence: Optional[ConvergenceAssessment] = None,
    math_verif: Optional[MathematicalVerificationResult] = None,
    comp_verif_df: Optional[pd.DataFrame] = None,
    empirical_val: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Generate the 13-section PDF research report and return binary PDF bytes."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
        title="Copra Risk Analytics Research Report",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=15,
        leading=19,
        textColor=DARK_GREEN,
        alignment=0,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=9.5,
        leading=13,
        textColor=TEXT_MUTED,
        spaceAfter=10,
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        textColor=DARK_GREEN,
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.8,
        leading=12.5,
        textColor=TEXT_DARK,
        spaceAfter=5,
    )
    note_style = ParagraphStyle(
        "Note",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.2,
        leading=11.5,
        textColor=TEXT_MUTED,
        spaceAfter=6,
    )

    cfg = sim_result.config
    st = sim_result.stats
    story = []

    # 1. Study Title
    story.append(Paragraph("COPRA RISK ANALYTICS — RESEARCH SIMULATION REPORT", title_style))
    story.append(
        Paragraph(
            "A Localized Python-Based Monte Carlo Simulation Model for Assessing Copra Farmer Income Risk "
            "and Variability under Price and Yield Uncertainty in Camarines Norte<br/>"
            "J. R. Pineda, L. J. B. Rada, E. Reyes, and R. S. Victa — College of Computing and Multimedia Studies, "
            "University of Camarines Norte, Daet, Philippines",
            subtitle_style,
        )
    )
    story.append(
        Paragraph(
            f"<b>Simulation Date:</b> {sim_result.timestamp} &nbsp;|&nbsp; "
            f"<b>Iterations (N):</b> {cfg.n_iterations:,} &nbsp;|&nbsp; "
            f"<b>Random Seed:</b> {cfg.seed}",
            body_style,
        )
    )
    story.append(Spacer(1, 4))

    # 2. Simulation Configuration
    story.append(Paragraph("1. Simulation Configuration", h2_style))
    cfg_table = [
        ["Configuration Field", "Setting"],
        ["Reference Farm Identifier", cfg.farm.farm_id],
        ["Location", cfg.farm.location],
        ["Farm Size (Descriptive)", f"{cfg.farm.farm_size_ha} ha" if cfg.farm.farm_size_ha else "Not specified"],
        ["Production Cycle", cfg.farm.production_cycle],
        ["Iterations (N)", f"{cfg.n_iterations:,}"],
        ["Random Number Generator", f"NumPy default_rng(seed={cfg.seed})"],
        ["Cost Accounting Mode", f"{cfg.cost_mode.capitalize()} (prevents cost double-counting)"],
        ["Dependence Modeling", sim_result.dependence_note],
    ]
    story.append(_styled_table(cfg_table, col_widths=[2.2 * inch, 5.0 * inch]))

    # 3. Data Sources and Assumptions
    story.append(Paragraph("2. Data Sources and Assumptions", h2_style))
    if datasets:
        ds_rows = [["Dataset", "Source", "Period", "Usable n", "Coverage / Notes"]]
        for key, rec in datasets.items():
            if isinstance(rec, dict):
                ds_rows.append(
                    [
                        str(rec.get("dataset_name", key))[:28],
                        str(rec.get("source") or "Unspecified")[:28],
                        str(rec.get("observation_period") or "Unspecified"),
                        str(rec.get("imported_rows", "—")),
                        str(rec.get("geographic_coverage") or "Camarines Norte"),
                    ]
                )
            else:
                ds_rows.append(
                    [
                        str(key).capitalize(),
                        getattr(rec, "source", None) or "Unspecified",
                        getattr(rec, "observation_period", None) or "Unspecified",
                        str(len(getattr(rec, "cleaned_series", []))),
                        "Provincial aggregate" if getattr(rec, "is_provincial_aggregate", False) else "Farm-level / series",
                    ]
                )
        story.append(_styled_table(ds_rows, col_widths=[1.5 * inch, 1.8 * inch, 1.1 * inch, 0.8 * inch, 2.0 * inch]))
    else:
        story.append(
            Paragraph(
                "Using bundled Camarines Norte 2016–2025 municipal copra price records and/or "
                "documented consultation-informed assumptions. No custom dataset was uploaded in this session.",
                body_style,
            )
        )

    # 4. Probability Distribution Parameters
    story.append(Paragraph("3. Probability Distribution Parameters", h2_style))
    dist_rows = [["Variable", "Distribution", "Parameters", "Basis"]]
    for spec in cfg.active_distributions():
        s = spec.to_summary_dict()
        dist_rows.append([s["Variable"], s["Distribution"], s["Parameters"][:55], s["Basis"]])
    story.append(_styled_table(dist_rows, col_widths=[1.8 * inch, 1.0 * inch, 2.5 * inch, 1.9 * inch]))

    # 5. Mathematical Model
    story.append(Paragraph("4. Mathematical Model", h2_style))
    story.append(
        Paragraph(
            "All iterations evaluate the same reference farm and production cycle using consistent units "
            "(kg/cycle, PHP/kg, PHP/cycle):<br/>"
            "&nbsp;&nbsp;&bull; Gross Revenue: <b>GR = Y &times; P</b><br/>"
            "&nbsp;&nbsp;&bull; Total Production Cost: <b>C = L + H + D + T + O</b> (or documented total cost without double-counting)<br/>"
            "&nbsp;&nbsp;&bull; Net Income per Iteration: <b>NI<sub>i</sub> = Y<sub>i</sub> &times; P<sub>i</sub> &minus; C<sub>i</sub></b><br/>"
            "&nbsp;&nbsp;&bull; Probability of Financial Loss: <b>P(NI &lt; 0) = Count(NI<sub>i</sub> &lt; 0) / N</b><br/>"
            "&nbsp;&nbsp;&bull; Monte Carlo Standard Error: <b>MCSE = SD(NI) / &radic;N</b>",
            body_style,
        )
    )

    # 6. Simulation Results (Plot)
    story.append(Paragraph("5. Simulation Results Visualization", h2_style))
    story.append(_make_distribution_flowable(sim_result))
    story.append(
        Paragraph(
            "Figure 1. Simulated Net Income distribution (left) highlighting financial loss region (NI < 0) "
            "and positive income region (NI >= 0), and Empirical Cumulative Distribution Function (right).",
            note_style,
        )
    )

    # 7. Descriptive Statistics & 8. Financial Loss Probability
    story.append(Paragraph("6. Descriptive Statistics and Financial Loss Risk", h2_style))
    ci_pct = int(round(st.confidence_level * 100))
    stat_rows = [
        ["Statistical Measure", "Value", "Interpretation / Distinction"],
        ["Mean Net Income", format_php_ascii(st.mean), "Expected net income per cycle under configured assumptions"],
        ["Median Net Income", format_php_ascii(st.median), "50th percentile outcome"],
        ["Standard Deviation (SD)", format_php_ascii(st.std), "Outcome variability / income risk across harvest cycles"],
        ["Monte Carlo Standard Error (MCSE)", format_php_ascii(st.mcse), "Numerical precision of estimated mean (SD / sqrt(N))"],
        [f"{ci_pct}% CI of Mean Net Income", f"[{format_php_ascii(st.ci_lower)}, {format_php_ascii(st.ci_upper)}]", "Monte Carlo sampling interval for expected value"],
        ["Minimum / Maximum Net Income", f"{format_php_ascii(st.min_val)} / {format_php_ascii(st.max_val)}", "Simulated range across N iterations"],
        ["5th / 10th / 25th Percentiles", f"{format_php_ascii(st.p05)} / {format_php_ascii(st.p10)} / {format_php_ascii(st.p25)}", "Downside income distribution quantiles"],
        ["75th / 90th / 95th Percentiles", f"{format_php_ascii(st.p75)} / {format_php_ascii(st.p90)} / {format_php_ascii(st.p95)}", "Upside income distribution quantiles"],
        ["Break-Even Selling Price", format_php_ascii(st.breakeven_price) + "/kg" if st.breakeven_price > 0 else "N/A", "Mean Cost / Mean Yield threshold to avoid financial loss"],
        ["Probability of Financial Loss P(NI < 0)", format_pct(st.prob_loss), "Share of simulated cycles resulting in negative net income"],
        ["Probability of Positive Income P(NI > 0)", format_pct(st.prob_positive), "Share of simulated cycles yielding positive net income"],
        ["Expected Shortfall (Lower 5% Tail)", format_php_ascii(st.expected_shortfall_5pct), "Average net income within the worst 5% of outcomes"],
    ]
    story.append(_styled_table(stat_rows, col_widths=[2.1 * inch, 2.2 * inch, 2.9 * inch]))

    # 9. Scenario Analysis
    story.append(Paragraph("7. Scenario Analysis", h2_style))
    if scenario_df is not None and not scenario_df.empty:
        sc_rows = [["Scenario", "Type", "Mean NI", "Median NI", "Std Dev", "P(Loss)", "5th Pct"]]
        for _, r in scenario_df.iterrows():
            sc_rows.append(
                [
                    str(r["Scenario"]),
                    "Illustrative" if "Illustrative" in str(r["Classification"]) else "Baseline",
                    format_php_ascii(r["Mean Net Income"]),
                    format_php_ascii(r["Median Net Income"]),
                    format_php_ascii(r["Standard Deviation"]),
                    format_pct(r["Probability of Financial Loss"]),
                    format_php_ascii(r["5th Percentile"]),
                ]
            )
        story.append(_styled_table(sc_rows, col_widths=[1.45 * inch, 0.85 * inch, 1.0 * inch, 1.0 * inch, 0.95 * inch, 0.75 * inch, 1.2 * inch]))
    else:
        story.append(Paragraph("Scenario analysis was not run prior to report export.", note_style))

    # 10. Sensitivity Analysis
    story.append(Paragraph("8. Sensitivity Analysis", h2_style))
    if corr_df is not None and not corr_df.empty:
        c_rows = [["Input Variable", "Spearman Rank (rho)", "Pearson (r)", "Approx. Variance Share (rho^2)"]]
        for _, r in corr_df.iterrows():
            c_rows.append(
                [
                    str(r["Input Variable"]),
                    f"{r['Spearman Rank Correlation (rho)']:.4f}",
                    f"{r['Pearson Correlation (r)']:.4f}",
                    f"{r['Squared Rank Correlation (Approx. Share)'] * 100:.1f}%",
                ]
            )
        story.append(_styled_table(c_rows, col_widths=[2.4 * inch, 1.5 * inch, 1.3 * inch, 2.0 * inch]))
        story.append(
            Paragraph(
                "Note: Correlation measures statistical association within simulated outcomes and does not "
                "by itself imply real-world causation.",
                note_style,
            )
        )
    else:
        story.append(Paragraph("Sensitivity correlation table not available.", note_style))

    # 11. Convergence Analysis
    story.append(Paragraph("9. Convergence Analysis", h2_style))
    if convergence is not None and not convergence.table.empty:
        story.append(Paragraph(convergence.summary_text, body_style))
        cv_rows = [["Iterations (N)", "Mean NI", "Std Dev", "P(Loss)", "MCSE", "Rel. Mean Delta (%)"]]
        for _, r in convergence.table.iterrows():
            rel = "—" if pd.isna(r["Relative Mean Change (%)"]) else f"{r['Relative Mean Change (%)']:.3f}%"
            cv_rows.append(
                [
                    f"{int(r['Iterations (N)']):,}",
                    format_php_ascii(r["Mean Net Income"]),
                    format_php_ascii(r["Standard Deviation"]),
                    format_pct(r["Probability of Financial Loss"]),
                    format_php_ascii(r["Monte Carlo Standard Error (MCSE)"]),
                    rel,
                ]
            )
        story.append(_styled_table(cv_rows, col_widths=[1.0 * inch, 1.3 * inch, 1.25 * inch, 0.9 * inch, 1.25 * inch, 1.5 * inch]))
        story.append(Paragraph(convergence.methodological_caution, note_style))
    else:
        story.append(Paragraph("Convergence analysis was not executed prior to report export.", note_style))

    # 12. Verification Results
    story.append(Paragraph("10. Model Verification and Validation", h2_style))
    if math_verif is not None:
        story.append(
            Paragraph(
                f"<b>Mathematical Verification (Known Test Case):</b> {math_verif.message}",
                body_style,
            )
        )
    if comp_verif_df is not None and not comp_verif_df.empty:
        passed_cnt = int((comp_verif_df["Status"] == "PASS").sum())
        story.append(
            Paragraph(
                f"<b>Computational Verification:</b> {passed_cnt}/{len(comp_verif_df)} automated checks passed "
                "(seed reproducibility, dimensions, domain constraints, formula identity, MCSE).",
                body_style,
            )
        )
    emp_msg = empirical_val["message"] if empirical_val else UNAVAILABLE_EMPIRICAL_STATEMENT
    story.append(Paragraph(f"<b>Empirical Validation:</b> {emp_msg}", body_style))

    # 13. Limitations and Interpretation
    story.append(Paragraph("11. Limitations and Research Interpretation", h2_style))
    story.append(
        Paragraph(
            "1. Monte Carlo simulation outputs represent conditional distributions of net income for the "
            "configured reference farm under explicit assumptions — they are NOT exact predictions of "
            "individual Camarines Norte farmers' future earnings.<br/>"
            "2. Larger iteration counts reduce Monte Carlo Standard Error (numerical sampling noise) "
            "but do NOT improve empirical accuracy if input distributions are misspecified.<br/>"
            "3. Unless empirical data support dependence modeling via the optional Gaussian copula, "
            "yield, selling price, and production costs are sampled independently.<br/>"
            "4. Illustrative scenarios and provisional assumption-based distributions are clearly distinguished "
            "from uploaded empirical records.",
            body_style,
        )
    )

    doc.build(story)
    buf.seek(0)
    return buf.getvalue()
