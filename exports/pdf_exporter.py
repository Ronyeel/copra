"""PDF report generator for Copra Income Risk Simulator."""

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
    math_verif: Optional[Any] = None,
    comp_verif_df: Optional[pd.DataFrame] = None,
    empirical_val: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Generate a concise PDF simulation report and return binary PDF bytes."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
        title="Copra Income Risk Simulator Report",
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
        spaceAfter=2,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=TEXT_MUTED,
        spaceAfter=8,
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

    cfg = sim_result.config
    st = sim_result.stats
    story = []

    story.append(Paragraph("Copra Income Risk Simulator", title_style))
    story.append(
        Paragraph(
            f"Simulation Report &nbsp;|&nbsp; {sim_result.timestamp} &nbsp;|&nbsp; "
            f"N = {cfg.n_iterations:,} &nbsp;|&nbsp; Seed = {cfg.seed}",
            subtitle_style,
        )
    )

    story.append(Paragraph("1. Summary &amp; Risk Metrics", h2_style))
    ci_pct = int(round(st.confidence_level * 100))
    stat_rows = [
        ["Metric", "Value"],
        ["Mean Gross Revenue", f"{format_php_ascii(st.mean_gross_revenue)} / cycle"],
        ["Mean Production Cost", f"{format_php_ascii(st.mean_production_cost)} / cycle"],
        ["Mean Net Income", f"{format_php_ascii(st.mean)} / cycle"],
        ["Median Net Income", f"{format_php_ascii(st.median)} / cycle"],
        ["Standard Deviation", f"{format_php_ascii(st.std)} / cycle"],
        ["Monte Carlo Standard Error (MCSE)", f"{format_php_ascii(st.mcse)} / cycle"],
        [f"{ci_pct}% CI of Mean Net Income", f"[{format_php_ascii(st.ci_lower)}, {format_php_ascii(st.ci_upper)}]"],
        ["Minimum / Maximum Net Income", f"{format_php_ascii(st.min_val)} / {format_php_ascii(st.max_val)}"],
        ["5th / 95th Percentiles (P5 / P95)", f"{format_php_ascii(st.p05)} / {format_php_ascii(st.p95)}"],
        ["Break-Even Selling Price", f"{format_php_ascii(st.breakeven_price)} / kg" if st.breakeven_price > 0 else "N/A"],
        ["Probability of Financial Loss P(NI < 0)", format_pct(st.prob_loss)],
        ["Probability of Positive Income P(NI > 0)", format_pct(st.prob_positive)],
        ["Expected Shortfall (Lower 5% Tail)", f"{format_php_ascii(st.expected_shortfall_5pct)} / cycle"],
    ]
    story.append(_styled_table(stat_rows, col_widths=[3.0 * inch, 4.2 * inch]))

    story.append(Paragraph("2. Simulation Inputs", h2_style))
    story.append(
        Paragraph(
            f"<b>Farm:</b> {cfg.farm.farm_id} &nbsp;|&nbsp; "
            f"<b>Location:</b> {cfg.farm.location} &nbsp;|&nbsp; "
            f"<b>Cycle:</b> {cfg.farm.production_cycle} &nbsp;|&nbsp; "
            f"<b>Cost Mode:</b> {cfg.cost_mode.capitalize()}",
            body_style,
        )
    )
    dist_rows = [["Variable", "Distribution", "Parameters", "Unit"]]
    for spec in cfg.active_distributions():
        s = spec.to_summary_dict()
        unit = s["Unit"] or ("kg/cycle" if "Yield" in s["Variable"] else ("PHP/kg" if "Price" in s["Variable"] else "PHP/cycle"))
        dist_rows.append([s["Variable"], s["Distribution"], s["Parameters"][:55], unit])
    story.append(_styled_table(dist_rows, col_widths=[2.1 * inch, 1.1 * inch, 3.0 * inch, 1.0 * inch]))

    story.append(Paragraph("3. Net Income Distribution", h2_style))
    story.append(_make_distribution_flowable(sim_result))

    sec_num = 4
    if scenario_df is not None and not scenario_df.empty:
        story.append(Paragraph(f"{sec_num}. Scenario Analysis", h2_style))
        sc_rows = [["Scenario", "Mean NI", "Median NI", "Std Dev", "P(Loss)", "P5"]]
        for _, r in scenario_df.iterrows():
            sc_rows.append(
                [
                    str(r["Scenario"]),
                    format_php_ascii(r["Mean Net Income"]),
                    format_php_ascii(r["Median Net Income"]),
                    format_php_ascii(r["Standard Deviation"]),
                    format_pct(r["Probability of Financial Loss"]),
                    format_php_ascii(r["5th Percentile"]),
                ]
            )
        story.append(_styled_table(sc_rows, col_widths=[1.8 * inch, 1.1 * inch, 1.1 * inch, 1.1 * inch, 0.9 * inch, 1.2 * inch]))
        sec_num += 1

    if corr_df is not None and not corr_df.empty:
        story.append(Paragraph(f"{sec_num}. Sensitivity &amp; Correlation", h2_style))
        c_rows = [["Input Variable", "Spearman (rho)", "Pearson (r)", "Approx. Share"]]
        for _, r in corr_df.iterrows():
            c_rows.append(
                [
                    str(r["Input Variable"]),
                    f"{r['Spearman Rank Correlation (rho)']:.4f}",
                    f"{r['Pearson Correlation (r)']:.4f}",
                    f"{r['Squared Rank Correlation (Approx. Share)'] * 100:.1f}%",
                ]
            )
        story.append(_styled_table(c_rows, col_widths=[2.6 * inch, 1.5 * inch, 1.5 * inch, 1.6 * inch]))
        sec_num += 1

    if convergence is not None and not convergence.table.empty:
        story.append(Paragraph(f"{sec_num}. Convergence Checkpoints", h2_style))
        cv_rows = [["Iterations (N)", "Mean NI", "Std Dev", "P(Loss)", "MCSE", "Mean Shift"]]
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
        story.append(_styled_table(cv_rows, col_widths=[1.1 * inch, 1.3 * inch, 1.3 * inch, 0.9 * inch, 1.3 * inch, 1.3 * inch]))

    doc.build(story)
    buf.seek(0)
    return buf.getvalue()
