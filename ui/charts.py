"""Unified Visualization Layer (Plotly + SciPy) for Copra Risk Analytics.

Strict rules:
- Charts ONLY consume completed SimulationResult / DataFrame objects (never rerun simulations).
- Consistent research palette, typography, currency/percentage formatting, and clean tooltips.
- Optimized for 10,000-100,000 observations using NumPy pre-binning and WebGL Scattergl.
"""

from __future__ import annotations

from typing import Optional
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from scipy.stats import gaussian_kde
import streamlit as st

from core.simulation import SimulationResult
from utils.formatting import format_pct, format_php


# Global Chart Design System Palette
PRIMARY_GREEN = "#245B35"
DARK_GREEN = "#174526"
POSITIVE_GREEN = "#4F8060"
NEGATIVE_RED = "#C56B62"
ACCENT_GOLD = "#D6A83C"
GOLD_TEXT = "#8F6610"
TEXT_CHARCOAL = "#303630"
MUTED_GRAY = "#5E645E"
GRID_COLOR = "#E9E6DE"
BORDER_COLOR = "#D8D3C8"
BG_WHITE = "#FFFFFF"
FONT_FAMILY = '"Segoe UI", system-ui, -apple-system, sans-serif'


def apply_chart_theme(
    fig: go.Figure,
    title: str,
    x_title: str = "",
    y_title: str = "",
    height: int = 360,
    show_legend: bool = True,
    subtitle: str = "",
) -> go.Figure:
    """Apply Copra Risk Analytics unified research typography, colors, and clean layout."""
    full_title = (
        f"{title}<br><sup style='color:{MUTED_GRAY};font-weight:400;'>{subtitle}</sup>"
        if subtitle
        else title
    )
    top_margin = (82 if subtitle else 68) if show_legend else (62 if subtitle else 46)
    fig.update_layout(
        title=dict(
            text=full_title,
            font=dict(size=14, color=DARK_GREEN, family=FONT_FAMILY),
            x=0,
            xanchor="left",
            y=0.97,
        ),
        font=dict(family=FONT_FAMILY, size=11.5, color=TEXT_CHARCOAL),
        paper_bgcolor=BG_WHITE,
        plot_bgcolor=BG_WHITE,
        height=height,
        margin=dict(l=72, r=22, t=top_margin, b=52),
        showlegend=show_legend,
        legend=dict(
            orientation="h",
            y=1.03,
            yanchor="bottom",
            x=0,
            xanchor="left",
            font=dict(size=10.5, color=MUTED_GRAY),
            bgcolor="rgba(255,255,255,0)",
        ),
        hoverlabel=dict(
            bgcolor=BG_WHITE,
            bordercolor=PRIMARY_GREEN,
            font=dict(family=FONT_FAMILY, size=11.5, color=TEXT_CHARCOAL),
            align="left",
        ),
        transition=dict(duration=0),
    )
    fig.update_xaxes(
        title=dict(text=x_title, standoff=10, font=dict(size=11.5, color=TEXT_CHARCOAL)),
        showgrid=False,
        gridcolor=GRID_COLOR,
        showline=True,
        linecolor=BORDER_COLOR,
        zeroline=False,
        tickfont=dict(size=11, color=MUTED_GRAY),
        automargin=True,
    )
    fig.update_yaxes(
        title=dict(text=y_title, standoff=10, font=dict(size=11.5, color=TEXT_CHARCOAL)),
        showgrid=True,
        gridcolor=GRID_COLOR,
        showline=True,
        linecolor=BORDER_COLOR,
        zeroline=False,
        tickfont=dict(size=11, color=MUTED_GRAY),
        automargin=True,
    )
    return fig


def format_php_axis(fig: go.Figure, axis: str = "x", decimals: int = 0) -> go.Figure:
    fmt = f",.{decimals}f"
    if axis == "x":
        fig.update_xaxes(tickprefix="₱", tickformat=fmt, separatethousands=True)
    else:
        fig.update_yaxes(tickprefix="₱", tickformat=fmt, separatethousands=True)
    return fig


def format_percentage_axis(fig: go.Figure, axis: str = "y", y_range: Optional[list] = None) -> go.Figure:
    if axis == "x":
        fig.update_xaxes(ticksuffix="%")
    else:
        fig.update_yaxes(ticksuffix="%", range=y_range)
    return fig


def add_zero_reference_line(
    fig: go.Figure,
    orientation: str = "y",
    label: Optional[str] = "Break-Even (₱0)",
) -> go.Figure:
    if orientation == "x":
        fig.add_vline(
            x=0,
            line_width=1.4,
            line_dash="dash",
            line_color=TEXT_CHARCOAL,
            annotation_text=label or "",
            annotation_position="top left",
            annotation_font=dict(size=10, color=TEXT_CHARCOAL),
        )
    else:
        fig.add_hline(
            y=0,
            line_width=1.4,
            line_dash="dash",
            line_color=TEXT_CHARCOAL,
            annotation_text=label or "",
            annotation_position="top right",
            annotation_font=dict(size=10, color=TEXT_CHARCOAL),
        )
    return fig


# ----------------------------------------------------------------------
# 1. Net Income Probability Distribution (Histogram + Smooth Gaussian KDE)
# ----------------------------------------------------------------------
@st.cache_data(show_spinner=False, max_entries=16)
def _cached_net_income_dist(
    sim_id: str,
    n_obs: int,
    _ni: np.ndarray,
    mean_v: float,
    median_v: float,
    std_v: float,
    prob_loss: float,
    prob_pos_be: float,
    height: int,
) -> go.Figure:
    data_min, data_max = float(np.min(_ni)), float(np.max(_ni))
    q75, q25 = np.percentile(_ni, [75, 25])
    iqr = float(q75 - q25)
    if iqr > 0 and n_obs > 1:
        fd_w = 2.0 * iqr / (n_obs ** (1.0 / 3.0))
        n_bins = int(np.clip(round((data_max - data_min) / max(fd_w, 1e-6)), 26, 36))
    else:
        n_bins = 30

    edges = np.linspace(data_min, max(data_max, data_min + 1.0), n_bins + 1)
    density, _ = np.histogram(_ni, bins=edges, density=True)
    centers = 0.5 * (edges[:-1] + edges[1:])
    width = (edges[1] - edges[0]) * 0.94

    loss_mask = centers < 0.0
    pos_mask = ~loss_mask

    fig = go.Figure()
    if np.any(loss_mask):
        fig.add_trace(
            go.Bar(
                x=centers[loss_mask],
                y=density[loss_mask],
                width=width,
                name=f"Loss Region ({format_pct(prob_loss)})",
                marker=dict(color=NEGATIVE_RED, opacity=0.48, line=dict(width=0)),
                hovertemplate="Net Income: ₱%{x:,.2f}<br>Probability Density: %{y:.2e}<br>Region: Financial Loss<extra></extra>",
            )
        )
    if np.any(pos_mask):
        fig.add_trace(
            go.Bar(
                x=centers[pos_mask],
                y=density[pos_mask],
                width=width,
                name=f"Positive Region ({format_pct(prob_pos_be)})",
                marker=dict(color=PRIMARY_GREEN, opacity=0.35, line=dict(width=0)),
                hovertemplate="Net Income: ₱%{x:,.2f}<br>Probability Density: %{y:.2e}<br>Region: Positive / Break-Even<extra></extra>",
            )
        )

    kde_max = 0.0
    if std_v > 1e-6 and n_obs >= 20:
        sample = _ni if n_obs <= 25_000 else _ni[np.linspace(0, n_obs - 1, 25_000, dtype=int)]
        try:
            kde = gaussian_kde(sample, bw_method="scott")
            pad = 0.03 * max(data_max - data_min, 1.0)
            x_grid = np.linspace(data_min - pad, data_max + pad, 360)
            y_kde = kde(x_grid)
            kde_max = float(np.max(y_kde))
            fig.add_trace(
                go.Scatter(
                    x=x_grid,
                    y=y_kde,
                    mode="lines",
                    name="Gaussian KDE (Visual Density)",
                    line=dict(color=DARK_GREEN, width=2.5, shape="spline", smoothing=0.6),
                    fill="tozeroy",
                    fillcolor="rgba(36, 91, 53, 0.05)",
                    hovertemplate="Net Income: ₱%{x:,.2f}<br>KDE Density: %{y:.2e}<extra></extra>",
                )
            )
        except Exception:
            pass

    max_y = max(float(np.max(density)) if density.size else 0.0, kde_max)

    apply_chart_theme(
        fig,
        "Net Income Probability Distribution",
        x_title="Net Income (PHP / cycle)",
        y_title="Probability Density",
        height=height,
        show_legend=True,
    )
    format_php_axis(fig, "x", 0)
    fig.update_layout(bargap=0.04)
    fig.update_yaxes(tickformat=".1e", nticks=5, range=[0, max_y * 1.22] if max_y > 0 else None)

    add_zero_reference_line(fig, "x", "Break-Even (₱0)")
    fig.add_shape(type="line", x0=mean_v, x1=mean_v, y0=0, y1=1, yref="paper", line=dict(color=ACCENT_GOLD, width=2.0))
    fig.add_shape(type="line", x0=median_v, x1=median_v, y0=0, y1=1, yref="paper", line=dict(color=POSITIVE_GREEN, width=1.6, dash="dot"))

    mean_right = mean_v >= median_v
    fig.add_annotation(
        x=mean_v,
        y=0.98,
        yref="paper",
        text=f"Mean: {format_php(mean_v, 0)}",
        showarrow=False,
        xanchor="left" if mean_right else "right",
        xshift=6 if mean_right else -6,
        bgcolor="rgba(255,255,255,0.92)",
        font=dict(size=10.5, color=GOLD_TEXT),
    )
    fig.add_annotation(
        x=median_v,
        y=0.88,
        yref="paper",
        text=f"Median: {format_php(median_v, 0)}",
        showarrow=False,
        xanchor="right" if mean_right else "left",
        xshift=-6 if mean_right else 6,
        bgcolor="rgba(255,255,255,0.92)",
        font=dict(size=10, color=POSITIVE_GREEN),
    )
    return fig


def build_net_income_distribution_chart(res: SimulationResult, height: int = 390) -> go.Figure:
    ni = res.dataframe["Net Income"].to_numpy()
    s = res.stats
    return _cached_net_income_dist(
        res.simulation_id,
        len(ni),
        ni,
        s.mean,
        s.median,
        s.std,
        s.prob_loss,
        s.prob_positive + s.prob_breakeven,
        height,
    )


# ----------------------------------------------------------------------
# 2. Gross Revenue vs. Net Income (WebGL Scatter + 2D Density View)
# ----------------------------------------------------------------------
@st.cache_data(show_spinner=False, max_entries=16)
def _cached_revenue_vs_income(
    sim_id: str,
    n_obs: int,
    _gr: np.ndarray,
    _ni: np.ndarray,
    _cost: np.ndarray,
    view_mode: str,
    show_trend: bool,
    height: int,
) -> go.Figure:
    gr_min, gr_max = float(np.min(_gr)), float(np.max(_gr))
    ni_min, ni_max = float(np.min(_ni)), float(np.max(_ni))
    gr_span = max(gr_max - gr_min, 1.0)
    ni_span = max(ni_max - ni_min, 1.0)
    x_range = [max(0.0, gr_min - 0.03 * gr_span), gr_max + 0.03 * gr_span]
    y_range = [min(ni_min, 0.0) - 0.05 * ni_span, ni_max + 0.05 * ni_span]

    fig = go.Figure()
    if view_mode == "density":
        subtitle = f"2D Density Aggregation (All {n_obs:,} Simulated Cycles — Display Technique)"
        h2, x_edg, y_edg = np.histogram2d(
            _gr,
            _ni,
            bins=[
                np.linspace(gr_min, max(gr_max, gr_min + 1.0), 45),
                np.linspace(ni_min, max(ni_max, ni_min + 1.0), 41),
            ],
        )
        xc = 0.5 * (x_edg[:-1] + x_edg[1:])
        yc = 0.5 * (y_edg[:-1] + y_edg[1:])
        z_masked = np.where(h2.T > 0, h2.T, np.nan)
        fig.add_trace(
            go.Heatmap(
                x=xc,
                y=yc,
                z=z_masked,
                colorscale=[
                    [0.0, "#EDF3EE"],
                    [0.25, "#A8C6B1"],
                    [0.55, POSITIVE_GREEN],
                    [0.82, PRIMARY_GREEN],
                    [1.0, DARK_GREEN],
                ],
                colorbar=dict(title="Cycles", thickness=12, len=0.78),
                hoverongaps=False,
                hovertemplate="Gross Revenue (bin): ₱%{x:,.0f}<br>Net Income (bin): ₱%{y:,.0f}<br>Simulated Cycles: %{z:,}<extra></extra>",
            )
        )
    else:
        max_pts = 25_000
        if n_obs <= max_pts:
            idx = np.arange(n_obs, dtype=int)
            subtitle = f"All {n_obs:,} Simulated Observations (WebGL Accelerated)"
        else:
            neg_idx = np.flatnonzero(_ni < 0)
            pos_idx = np.flatnonzero(_ni >= 0)
            if len(neg_idx) >= max_pts:
                idx = neg_idx[np.linspace(0, len(neg_idx) - 1, max_pts, dtype=int)]
            else:
                rem = max_pts - len(neg_idx)
                pos_pick = pos_idx[np.linspace(0, len(pos_idx) - 1, min(rem, len(pos_idx)), dtype=int)]
                idx = np.sort(np.concatenate([neg_idx, pos_pick]))
            subtitle = f"Showing {len(idx):,} of {n_obs:,} simulated cycles (all loss cycles preserved)"

        gr_s, ni_s, cost_s = _gr[idx], _ni[idx], _cost[idx]
        pos_m = ni_s >= 0
        neg_m = ~pos_m
        pt_size = 3.0 if len(idx) >= 15_000 else (3.6 if len(idx) >= 6_000 else 4.4)
        pt_op = 0.36 if len(idx) >= 15_000 else (0.44 if len(idx) >= 6_000 else 0.54)

        if np.any(pos_m):
            fig.add_trace(
                go.Scattergl(
                    x=gr_s[pos_m],
                    y=ni_s[pos_m],
                    customdata=cost_s[pos_m],
                    mode="markers",
                    name=f"Positive / Break-Even ({int(np.sum(pos_m)):,})",
                    marker=dict(color=PRIMARY_GREEN, size=pt_size, opacity=pt_op, line=dict(width=0)),
                    hovertemplate=(
                        "Gross Revenue: ₱%{x:,.2f}<br>"
                        "Production Cost: ₱%{customdata:,.2f}<br>"
                        "Net Income: ₱%{y:,.2f}<extra></extra>"
                    ),
                )
            )
        if np.any(neg_m):
            fig.add_trace(
                go.Scattergl(
                    x=gr_s[neg_m],
                    y=ni_s[neg_m],
                    customdata=cost_s[neg_m],
                    mode="markers",
                    name=f"Financial Loss ({int(np.sum(neg_m)):,})",
                    marker=dict(color=NEGATIVE_RED, size=min(pt_size + 0.8, 5.0), opacity=min(pt_op + 0.25, 0.8), line=dict(width=0)),
                    hovertemplate=(
                        "Gross Revenue: ₱%{x:,.2f}<br>"
                        "Production Cost: ₱%{customdata:,.2f}<br>"
                        "Net Income: ₱%{y:,.2f}<extra></extra>"
                    ),
                )
            )

    if show_trend and n_obs >= 2 and float(np.std(_gr)) > 1e-6:
        slope, intercept = np.polyfit(_gr, _ni, 1)
        r_val = float(np.corrcoef(_gr, _ni)[0, 1]) if float(np.std(_ni)) > 1e-6 else 0.0
        fig.add_trace(
            go.Scatter(
                x=[gr_min, gr_max],
                y=[slope * gr_min + intercept, slope * gr_max + intercept],
                mode="lines",
                name=f"Linear Reference (r = {r_val:.2f}, Descriptive)",
                line=dict(color=ACCENT_GOLD, width=2.0),
                hovertemplate="Descriptive Linear Reference (Non-Causal)<br>Gross Revenue: ₱%{x:,.2f}<br>Reference Net Income: ₱%{y:,.2f}<extra></extra>",
            )
        )

    apply_chart_theme(
        fig,
        "Gross Revenue vs. Net Income",
        x_title="Gross Revenue (PHP)",
        y_title="Net Income (PHP)",
        height=height,
        show_legend=True,
        subtitle=subtitle,
    )
    format_php_axis(fig, "x", 0)
    format_php_axis(fig, "y", 0)
    fig.update_xaxes(showgrid=True, range=x_range)
    fig.update_yaxes(showgrid=True, range=y_range)
    add_zero_reference_line(fig, "y", "Break-Even (₱0 Net Income)")
    return fig


def build_revenue_vs_income_chart(
    res: SimulationResult,
    view_mode: str = "scatter",
    show_trend: bool = True,
    height: int = 400,
) -> go.Figure:
    df = res.dataframe
    return _cached_revenue_vs_income(
        res.simulation_id,
        len(df),
        df["Simulated Gross Revenue"].to_numpy(),
        df["Net Income"].to_numpy(),
        df["Total Production Cost"].to_numpy(),
        view_mode,
        show_trend,
        height,
    )


# ----------------------------------------------------------------------
# 3. Scenario Comparison Chart (Single Clear Chart)
# ----------------------------------------------------------------------
def _scenario_color(name: str) -> str:
    low = name.lower()
    if "base" in low:
        return PRIMARY_GREEN
    if "favor" in low or "high" in low or "best" in low:
        return POSITIVE_GREEN
    if "unfavor" in low or "adverse" in low or "drop" in low or "shock" in low or "surge" in low:
        return NEGATIVE_RED
    return ACCENT_GOLD


def build_scenario_comparison_chart(scenario_df: pd.DataFrame, height: int = 360) -> go.Figure:
    names = scenario_df["Scenario"].tolist()
    means = scenario_df["Mean Net Income"].tolist()
    medians = scenario_df["Median Net Income"].tolist()
    p05s = scenario_df["5th Percentile"].tolist()
    colors = [_scenario_color(n) for n in names]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Mean Net Income",
            x=names,
            y=means,
            marker=dict(color=colors, opacity=0.92),
            hovertemplate="Scenario: %{x}<br>Mean Net Income: ₱%{y:,.2f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            name="Median Net Income",
            x=names,
            y=medians,
            marker=dict(color=ACCENT_GOLD, opacity=0.78),
            hovertemplate="Scenario: %{x}<br>Median Net Income: ₱%{y:,.2f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="5th Percentile (Downside)",
            x=names,
            y=p05s,
            mode="lines+markers",
            line=dict(color=NEGATIVE_RED, width=2.0, dash="dot"),
            marker=dict(color=NEGATIVE_RED, size=7),
            hovertemplate="Scenario: %{x}<br>5th Percentile: ₱%{y:,.2f}<extra></extra>",
        )
    )

    apply_chart_theme(
        fig,
        "Scenario Net Income Comparison",
        x_title="Production & Market Scenario",
        y_title="Net Income (PHP / cycle)",
        height=height,
        show_legend=True,
    )
    format_php_axis(fig, "y", 0)
    fig.update_layout(barmode="group")
    add_zero_reference_line(fig, "y", None)
    return fig


# ----------------------------------------------------------------------
# 4. Sensitivity Tornado Chart (Sorted by Impact Magnitude)
# ----------------------------------------------------------------------
def build_sensitivity_tornado_chart(
    tornado_df: pd.DataFrame,
    swing_pct: float = 20.0,
    height: int = 350,
) -> go.Figure:
    df = tornado_df.copy()
    df["_span"] = (df["High Delta"] - df["Low Delta"]).abs()
    df = df.sort_values("_span", ascending=True)

    y_labels = df["Input Variable"].tolist()
    neg_x = [min(float(r["Low Delta"]), float(r["High Delta"]), 0.0) for _, r in df.iterrows()]
    pos_x = [max(float(r["Low Delta"]), float(r["High Delta"]), 0.0) for _, r in df.iterrows()]
    max_abs = max([abs(v) for v in neg_x + pos_x] + [1000.0])

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            orientation="h",
            name="Unfavorable Impact (Income Decrease)",
            y=y_labels,
            x=neg_x,
            marker=dict(color=NEGATIVE_RED, opacity=0.9),
            text=[format_php(v, 0) if v < -1 else "" for v in neg_x],
            textposition="outside",
            textfont=dict(size=10, color=NEGATIVE_RED),
            cliponaxis=False,
            hovertemplate="Variable: %{y}<br>Change vs. Baseline: ₱%{x:,.2f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            orientation="h",
            name="Favorable Impact (Income Increase)",
            y=y_labels,
            x=pos_x,
            marker=dict(color=POSITIVE_GREEN, opacity=0.9),
            text=[f"+{format_php(v, 0)}" if v > 1 else "" for v in pos_x],
            textposition="outside",
            textfont=dict(size=10, color=PRIMARY_GREEN),
            cliponaxis=False,
            hovertemplate="Variable: %{y}<br>Change vs. Baseline: +₱%{x:,.2f}<extra></extra>",
        )
    )

    apply_chart_theme(
        fig,
        f"Sensitivity Tornado Chart (±{swing_pct:.0f}% Input Swing)",
        x_title="Change in Mean Net Income vs. Baseline (PHP)",
        y_title="",
        height=height,
        show_legend=True,
    )
    format_php_axis(fig, "x", 0)
    fig.update_layout(barmode="overlay", margin=dict(l=155, r=48, t=72, b=52))
    fig.update_xaxes(showgrid=True, range=[-max_abs * 1.28, max_abs * 1.28])
    fig.update_yaxes(showgrid=False)
    add_zero_reference_line(fig, "x", None)
    return fig


# ----------------------------------------------------------------------
# 5. Convergence Analysis Chart (Log-Scale Iterations + Tolerance Band)
# ----------------------------------------------------------------------
def build_convergence_chart(
    conv_df: pd.DataFrame,
    tolerance_pct: float = 0.50,
    height: int = 340,
) -> go.Figure:
    ns = conv_df["Iterations (N)"].tolist()
    means = conv_df["Mean Net Income"].tolist()
    mcses = conv_df["Monte Carlo Standard Error (MCSE)"].tolist()
    final_mean = means[-1]
    tol_band = abs(final_mean) * (tolerance_pct / 100.0)

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=[ns[0], ns[-1], ns[-1], ns[0]],
            y=[final_mean + tol_band, final_mean + tol_band, final_mean - tol_band, final_mean - tol_band],
            fill="toself",
            fillcolor="rgba(79, 128, 96, 0.14)",
            line=dict(color="rgba(0,0,0,0)"),
            hoverinfo="skip",
            name=f"±{tolerance_pct:.2f}% Tolerance Band",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=ns,
            y=means,
            customdata=mcses,
            mode="lines+markers",
            name="Estimated Mean (±1.96 MCSE)",
            error_y=dict(type="data", array=[1.96 * m for m in mcses], visible=True, color=ACCENT_GOLD, thickness=1.6, width=4),
            line=dict(color=PRIMARY_GREEN, width=2.2),
            marker=dict(color=DARK_GREEN, size=7),
            hovertemplate="Iterations (N): %{x:,}<br>Mean Net Income: ₱%{y:,.2f}<br>MCSE: ±₱%{customdata:,.2f}<extra></extra>",
        )
    )

    apply_chart_theme(
        fig,
        "Mean Net Income Convergence Across Iteration Sizes",
        x_title="Simulation Iterations (N, log scale)",
        y_title="Mean Net Income (PHP)",
        height=height,
        show_legend=True,
    )
    format_php_axis(fig, "y", 0)
    fig.update_xaxes(type="log", tickvals=ns, ticktext=[f"{int(n):,}" for n in ns])
    return fig


# ----------------------------------------------------------------------
# Supporting Charts (Simulation Runner Preview & Municipality Explorer)
# ----------------------------------------------------------------------
@st.cache_data(show_spinner=False, max_entries=16)
def _cached_running_mean(sim_id: str, n: int, _ni: np.ndarray, height: int) -> go.Figure:
    idx = np.unique(
        np.concatenate(
            [
                np.arange(20, min(n, 200), 10),
                np.geomspace(min(n, 200), n, num=min(200, max(2, n))).astype(int),
            ]
        )
    )
    idx = idx[(idx >= 10) & (idx <= n)]
    if idx.size == 0 or idx[-1] != n:
        idx = np.append(idx, n)
    cs = np.cumsum(_ni)
    cs2 = np.cumsum(_ni ** 2)
    r_means = cs[idx - 1] / idx
    r_vars = np.maximum(0.0, (cs2[idx - 1] - idx * (r_means ** 2)) / np.maximum(idx - 1, 1))
    r_mcse = np.sqrt(r_vars / idx)

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=np.concatenate([idx, idx[::-1]]),
            y=np.concatenate([r_means + 1.96 * r_mcse, (r_means - 1.96 * r_mcse)[::-1]]),
            fill="toself",
            fillcolor="rgba(214, 168, 60, 0.22)",
            line=dict(color="rgba(0,0,0,0)"),
            hoverinfo="skip",
            name="95% MCSE Band",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=idx,
            y=r_means,
            mode="lines",
            name="Running Mean",
            line=dict(color=PRIMARY_GREEN, width=2.2),
            hovertemplate="Iteration: %{x:,}<br>Running Mean: ₱%{y:,.2f}<extra></extra>",
        )
    )
    apply_chart_theme(
        fig,
        "Monte Carlo Running Mean Trace",
        x_title="Iteration (N)",
        y_title="Mean Net Income (PHP)",
        height=height,
        show_legend=True,
    )
    format_php_axis(fig, "y", 0)
    fig.update_xaxes(tickformat=",")
    return fig


def build_running_mean_convergence_chart(res: SimulationResult, height: int = 340) -> go.Figure:
    ni = res.dataframe["Net Income"].to_numpy()
    return _cached_running_mean(res.simulation_id, len(ni), ni, height)


@st.cache_data(show_spinner=False, max_entries=64)
def _cached_municipal_price_trend(
    muni_name: str,
    years: tuple,
    prices: tuple,
    height: int,
) -> go.Figure:
    fig = go.Figure(
        go.Scatter(
            x=list(years),
            y=[None if (v is None or (isinstance(v, float) and np.isnan(v))) else float(v) for v in prices],
            mode="lines+markers",
            connectgaps=False,
            line=dict(color=PRIMARY_GREEN, width=2.2),
            marker=dict(color=ACCENT_GOLD, size=6.5, line=dict(color=DARK_GREEN, width=1)),
            hovertemplate=f"Municipality: {muni_name}<br>Year: %{{x}}<br>Price: ₱%{{y:,.2f}}/kg<extra></extra>",
        )
    )
    valid = [float(v) for v in prices if v is not None and not (isinstance(v, float) and np.isnan(v))]
    if valid:
        fig.add_hline(y=float(np.mean(valid)), line_width=1.4, line_dash="dot", line_color=ACCENT_GOLD)
    apply_chart_theme(
        fig,
        f"{muni_name} — Annual Copra Price History",
        x_title="Year",
        y_title="Price (PHP / kg)",
        height=height,
        show_legend=False,
    )
    format_php_axis(fig, "y", 2)
    fig.update_xaxes(dtick=1, tickformat="d")
    return fig


def build_municipal_price_trend_chart(
    muni_name: str,
    annual_prices: pd.DataFrame,
    height: int = 230,
) -> go.Figure:
    years = tuple(int(y) for y in annual_prices["year"].tolist())
    prices = tuple(None if pd.isna(v) else float(v) for v in annual_prices["copra_price"].tolist())
    return _cached_municipal_price_trend(muni_name, years, prices, height)
