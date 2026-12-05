"""High-performance, pre-binned & cached Monte Carlo simulator visualizations using Plotly and SciPy.

Pre-binning histograms in NumPy sends ~55 bin values (~1 KB) over WebSocket instead of
up to 1,000,000 raw floats (~16 MB), keeping browser rendering instantaneous at any N.
"""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
from scipy.stats import gaussian_kde
import streamlit as st

from core.simulation import SimulationResult
from utils.formatting import format_pct, format_php
from ui.theme import (
    AGRI_GOLD,
    CHARCOAL,
    FOREST_GREEN,
    LOSS_RED,
    MUTED_TEXT,
    POSITIVE_GREEN,
    apply_plotly_theme,
)


@st.cache_data(show_spinner=False, max_entries=16)
def _cached_net_income_dist(
    sim_id: str,
    ni_bytes_len: int,
    _ni: np.ndarray,
    mean_v: float,
    median_v: float,
    std_v: float,
    p05: float,
    prob_loss: float,
    prob_pos_be: float,
    height: int,
) -> go.Figure:
    data_min, data_max = float(np.min(_ni)), float(np.max(_ni))
    q75, q25 = np.percentile(_ni, [75, 25])
    iqr = float(q75 - q25)
    if iqr > 0 and len(_ni) > 1:
        fd_w = 2.0 * iqr / (len(_ni) ** (1.0 / 3.0))
        n_bins = int(np.clip(round((data_max - data_min) / max(fd_w, 1e-6)), 26, 36))
    else:
        n_bins = 30
    edges = np.linspace(data_min, max(data_max, data_min + 1.0), n_bins + 1)
    counts, _ = np.histogram(_ni, bins=edges, density=True)
    centers = 0.5 * (edges[:-1] + edges[1:])
    width = (edges[1] - edges[0]) * 0.94

    loss_mask = centers < 0.0
    pos_mask = ~loss_mask

    fig = go.Figure()
    if np.any(loss_mask):
        fig.add_trace(
            go.Bar(
                x=centers[loss_mask],
                y=counts[loss_mask],
                width=width,
                name=f"Loss Region ({format_pct(prob_loss)})",
                marker=dict(color=LOSS_RED, opacity=0.48, line=dict(width=0)),
                hovertemplate="Net Income: ₱%{x:,.0f}<br>Density: %{y:.2e}<extra></extra>",
            )
        )
    if np.any(pos_mask):
        fig.add_trace(
            go.Bar(
                x=centers[pos_mask],
                y=counts[pos_mask],
                width=width,
                name=f"Positive Region ({format_pct(prob_pos_be)})",
                marker=dict(color=FOREST_GREEN, opacity=0.36, line=dict(width=0)),
                hovertemplate="Net Income: ₱%{x:,.0f}<br>Density: %{y:.2e}<extra></extra>",
            )
        )

    kde_max = 0.0
    if std_v > 1e-6 and len(_ni) >= 20:
        sample_for_kde = _ni if len(_ni) <= 25_000 else _ni[np.linspace(0, len(_ni) - 1, 25_000, dtype=int)]
        try:
            kde = gaussian_kde(sample_for_kde, bw_method="scott")
            pad = 0.03 * max(data_max - data_min, 1.0)
            x_grid = np.linspace(data_min - pad, data_max + pad, 360)
            y_kde = kde(x_grid)
            kde_max = float(np.max(y_kde))
            fig.add_trace(
                go.Scatter(
                    x=x_grid,
                    y=y_kde,
                    mode="lines",
                    name="Gaussian KDE",
                    line=dict(color="#12391D", width=2.6, shape="spline", smoothing=0.6),
                    fill="tozeroy",
                    fillcolor="rgba(23, 75, 37, 0.05)",
                )
            )
        except Exception:
            pass

    max_y = max(float(np.max(counts)) if counts.size else 0.0, kde_max)
    fig.add_vline(x=0, line_width=1.4, line_dash="dash", line_color=CHARCOAL, annotation_text="Break-Even (₱0)", annotation_position="top left")
    fig.add_vline(x=mean_v, line_width=1.8, line_color="#C98E10", annotation_text=f"Mean: {format_php(mean_v, 0)}", annotation_position="top right")
    fig.add_vline(x=median_v, line_width=1.5, line_dash="dot", line_color=POSITIVE_GREEN, annotation_text=f"Median: {format_php(median_v, 0)}", annotation_position="bottom right")

    fig.update_layout(bargap=0.04)
    apply_plotly_theme(
        fig,
        "Simulated Net Income Probability Distribution",
        x_title="Net Income (PHP per harvest cycle)",
        y_title="Probability Density",
        height=height,
        show_legend=True,
        currency_x=True,
    )
    fig.update_yaxes(tickformat=".1e", nticks=5, range=[0, max_y * 1.18] if max_y > 0 else None)
    return fig


def build_net_income_distribution_chart(res: SimulationResult, height: int = 410) -> go.Figure:
    """Pre-binned Histogram + smooth KDE density curve + Break-Even, 5th Pct, Mean, Median markers."""
    ni = res.dataframe["Net Income"].to_numpy()
    s = res.stats
    return _cached_net_income_dist(
        res.simulation_id,
        len(ni),
        ni,
        s.mean,
        s.median,
        s.std,
        s.p05,
        s.prob_loss,
        s.prob_positive + s.prob_breakeven,
        height,
    )


@st.cache_data(show_spinner=False, max_entries=16)
def _cached_running_mean(sim_id: str, n: int, _ni: np.ndarray, final_mean: float, height: int) -> go.Figure:
    idx = np.unique(
        np.concatenate(
            [
                np.arange(20, min(n, 200), 10),
                np.geomspace(min(n, 200), n, num=min(220, max(2, n))).astype(int),
            ]
        )
    )
    idx = idx[(idx >= 10) & (idx <= n)]
    if idx.size == 0 or idx[-1] != n:
        idx = np.append(idx, n)

    cumsum = np.cumsum(_ni)
    cumsum_sq = np.cumsum(_ni ** 2)
    means = cumsum[idx - 1] / idx
    variances = np.maximum(0.0, (cumsum_sq[idx - 1] - idx * (means ** 2)) / np.maximum(idx - 1, 1))
    mcse = np.sqrt(variances / idx)
    upper = means + 1.96 * mcse
    lower = means - 1.96 * mcse

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=np.concatenate([idx, idx[::-1]]),
            y=np.concatenate([upper, lower[::-1]]),
            fill="toself",
            fillcolor="rgba(229, 173, 40, 0.22)",
            line=dict(color="rgba(255,255,255,0)"),
            hoverinfo="skip",
            name="95% MCSE Band (±1.96 MCSE)",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=idx,
            y=means,
            mode="lines",
            name="Running Mean Net Income",
            line=dict(color=FOREST_GREEN, width=2.2),
        )
    )
    fig.add_hline(
        y=final_mean,
        line_width=1.2,
        line_dash="dot",
        line_color=AGRI_GOLD,
        annotation_text=f"Final Mean: {format_php(final_mean)}",
        annotation_position="bottom right",
    )
    apply_plotly_theme(
        fig,
        "Monte Carlo Running Mean Convergence Trace",
        x_title="Simulation Iteration (N)",
        y_title="Estimated Mean Net Income (PHP / cycle)",
        height=height,
        show_legend=True,
        currency_y=True,
    )
    fig.update_xaxes(tickformat=",d")
    return fig


def build_running_mean_convergence_chart(res: SimulationResult, height: int = 350) -> go.Figure:
    """Cached Monte Carlo Running Mean Trace across iterations 1..N with ±1.96 MCSE band."""
    ni = res.dataframe["Net Income"].to_numpy()
    return _cached_running_mean(res.simulation_id, len(ni), ni, res.stats.mean, height)


@st.cache_data(show_spinner=False, max_entries=16)
def _cached_cdf(sim_id: str, n: int, _ni: np.ndarray, prob_loss: float, height: int) -> go.Figure:
    # Fast quantile grid (400 points) instead of full sort + 2000-point slice
    q_grid = np.linspace(0.0, 1.0, 400)
    x_plot = np.quantile(_ni, q_grid)
    y_plot = q_grid * 100.0

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=x_plot,
            y=y_plot,
            mode="lines",
            name="Cumulative Probability",
            line=dict(color=FOREST_GREEN, width=2.2),
            fill="tozeroy",
            fillcolor="rgba(23, 75, 37, 0.08)",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[0.0],
            y=[prob_loss * 100.0],
            mode="markers+text",
            name="Break-Even Point",
            marker=dict(color=LOSS_RED, size=9),
            text=[f"  P(Loss) = {format_pct(prob_loss)}"],
            textposition="middle right",
            textfont=dict(color=LOSS_RED, size=11),
        )
    )
    fig.add_vline(x=0, line_width=1.4, line_dash="dash", line_color=LOSS_RED)
    fig.add_hline(y=5.0, line_width=1.0, line_dash="dot", line_color=MUTED_TEXT, annotation_text="5th Percentile")
    fig.add_hline(y=50.0, line_width=1.0, line_dash="dot", line_color=MUTED_TEXT, annotation_text="Median (50%)")
    fig.add_hline(y=95.0, line_width=1.0, line_dash="dot", line_color=MUTED_TEXT, annotation_text="95th Percentile")

    apply_plotly_theme(
        fig,
        "Cumulative Income Probability (CDF)",
        x_title="Net Income (PHP / cycle)",
        y_title="Cumulative Probability (%)",
        height=height,
        show_legend=False,
        currency_x=True,
    )
    fig.update_yaxes(range=[0, 102], ticksuffix="%")
    return fig


def build_cdf_chart(res: SimulationResult, height: int = 360) -> go.Figure:
    """Cached Empirical Cumulative Distribution Function (CDF)."""
    ni = res.dataframe["Net Income"].to_numpy()
    return _cached_cdf(res.simulation_id, len(ni), ni, res.stats.prob_loss, height)


def build_percentile_profile_chart(res: SimulationResult, height: int = 360) -> go.Figure:
    """Bar chart of Net Income Risk Quantiles (Expected Shortfall 5%, P5 through P95)."""
    s = res.stats
    labels = ["ES (5%)", "5th", "10th", "25th", "Median", "75th", "90th", "95th"]
    values = [s.expected_shortfall_5pct, s.p05, s.p10, s.p25, s.median, s.p75, s.p90, s.p95]
    colors = [LOSS_RED if v < 0 else (AGRI_GOLD if lbl == "Median" else POSITIVE_GREEN) for lbl, v in zip(labels, values)]

    fig = go.Figure(
        go.Bar(
            x=labels,
            y=values,
            marker_color=colors,
            text=[format_php(v, 0) for v in values],
            textposition="outside",
            textfont=dict(size=10.5, color=CHARCOAL),
        )
    )
    fig.add_hline(y=0, line_width=1.4, line_dash="dash", line_color=CHARCOAL)
    apply_plotly_theme(
        fig,
        "Net Income Risk Quantile Profile",
        x_title="Percentile / Tail Risk Measure",
        y_title="Net Income (PHP / cycle)",
        height=height,
        show_legend=False,
        currency_y=True,
    )
    return fig


def build_prebinned_input_histogram(
    values: np.ndarray,
    title: str,
    x_title: str,
    color: str,
    mean_label: str,
    currency_x: bool = False,
    height: int = 300,
) -> go.Figure:
    """Fast pre-binned NumPy histogram for Yield, Price, and Production Cost distributions."""
    arr = np.asarray(values, dtype=float)
    v_min, v_max = float(np.min(arr)), float(np.max(arr))
    if v_max <= v_min + 1e-9:
        fig = go.Figure(go.Bar(x=[v_min], y=[len(arr)], marker_color=color, opacity=0.84))
    else:
        counts, edges = np.histogram(arr, bins=36)
        centers = 0.5 * (edges[:-1] + edges[1:])
        fig = go.Figure(go.Bar(x=centers, y=counts, width=(edges[1] - edges[0]) * 0.9, marker_color=color, opacity=0.84))
    fig.add_vline(x=float(np.mean(arr)), line_width=1.6, line_color=AGRI_GOLD, annotation_text=mean_label)
    apply_plotly_theme(fig, title, x_title=x_title, y_title="Cycles", height=height, show_legend=False, currency_x=currency_x)
    return fig


def build_revenue_vs_income_chart(res: SimulationResult, height: int = 370) -> go.Figure:
    """Gross Revenue vs. Net Income scatter (subsampled to max 4,000 points for instant rendering)."""
    df = res.dataframe
    sample_n = min(len(df), 4_000)
    sc = df.iloc[np.linspace(0, len(df) - 1, sample_n, dtype=int)]
    lm = sc["Net Income"] < 0

    fig = go.Figure()
    if lm.any():
        fig.add_trace(
            go.Scattergl(
                x=sc.loc[lm, "Simulated Gross Revenue"],
                y=sc.loc[lm, "Net Income"],
                mode="markers",
                name="Financial Loss (< ₱0)",
                marker=dict(color=LOSS_RED, size=4.5, opacity=0.6),
            )
        )
    if (~lm).any():
        fig.add_trace(
            go.Scattergl(
                x=sc.loc[~lm, "Simulated Gross Revenue"],
                y=sc.loc[~lm, "Net Income"],
                mode="markers",
                name="Positive Income (≥ ₱0)",
                marker=dict(color=FOREST_GREEN, size=4.5, opacity=0.45),
            )
        )
    fig.add_hline(y=0, line_width=1.4, line_dash="dash", line_color=CHARCOAL, annotation_text="Break-Even (₱0)")
    apply_plotly_theme(
        fig,
        "Gross Revenue vs. Net Income",
        x_title="Simulated Gross Revenue (PHP / cycle)",
        y_title="Simulated Net Income (PHP / cycle)",
        height=height,
        show_legend=True,
        currency_x=True,
        currency_y=True,
    )
    return fig
