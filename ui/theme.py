"""Responsive, lightweight traditional agricultural financial simulator styling."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st


FOREST_GREEN = "#174B25"
DARK_GREEN = "#12391D"
AGRI_GOLD = "#E5AD28"
AGRI_GOLD_HOVER = "#D19A1B"
WARM_CREAM = "#FBF5E9"
PANEL_WHITE = "#FFFDF8"
CHARCOAL = "#252525"
MUTED_TEXT = "#5C5850"
BORDER_COLOR = "#DDD5C5"
GRID_COLOR = "#EAE4D7"
LOSS_RED = "#B84A42"
POSITIVE_GREEN = "#467B4D"

PRIMARY_GREEN = FOREST_GREEN
SECONDARY_GREEN = POSITIVE_GREEN
AMBER = AGRI_GOLD
SLATE = MUTED_TEXT


def inject_custom_css() -> None:
    """Apply fast, responsive CSS across desktop, laptop, tablet, and mobile viewports."""
    st.markdown(
        f"""
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

            html, body, .stApp, [class*="css"] {{
                font-family: "Inter", system-ui, -apple-system, "Segoe UI", sans-serif !important;
            }}

            [data-testid="stSidebar"],
            [data-testid="collapsedControl"],
            header[data-testid="stHeader"],
            [data-testid="stToolbar"] {{
                display: none !important;
            }}

            .stApp {{
                background-color: {WARM_CREAM};
                color: {CHARCOAL};
                overflow-x: hidden;
            }}
            .block-container {{
                padding: 0.9rem 1.5rem 2.2rem 1.5rem;
                max-width: 1140px;
            }}

            /* Top Brand Strip */
            .app-topbar {{
                background-color: {FOREST_GREEN};
                padding: 0.65rem 1.1rem;
                border-radius: 3px 3px 0 0;
                display: flex;
                justify-content: space-between;
                align-items: baseline;
                flex-wrap: wrap;
                gap: 0.4rem;
            }}
            .brand-name {{
                font-family: "Segoe UI", system-ui, sans-serif;
                font-size: 1.08rem;
                font-weight: 700;
                letter-spacing: 0.05em;
                color: #FFFDF8;
            }}
            .brand-sub {{
                font-size: 0.78rem;
                color: #D7E4D9;
            }}

            /* Seamless Responsive Navigation Bar (st.container key="top_nav_bar") */
            .st-key-top_nav_bar {{
                background-color: {DARK_GREEN};
                border-bottom: 3px solid {AGRI_GOLD};
                border-radius: 0 0 3px 3px;
                padding: 0.3rem 0.6rem;
                margin-top: -0.95rem;
                margin-bottom: 1.15rem;
            }}
            .st-key-top_nav_bar [data-testid="stHorizontalBlock"] {{
                display: grid !important;
                grid-template-columns: repeat(5, minmax(0, 1fr)) !important;
                gap: 0.3rem !important;
            }}
            .st-key-top_nav_bar [data-testid="stColumn"] {{
                width: 100% !important;
                min-width: 0 !important;
            }}
            .st-key-top_nav_bar button {{
                background-color: transparent !important;
                border: none !important;
                border-bottom: 2px solid transparent !important;
                border-radius: 2px 2px 0 0 !important;
                padding: 0.4rem 0.3rem !important;
                min-height: 2.2rem !important;
                box-shadow: none !important;
                transition: none !important;
                white-space: nowrap !important;
            }}
            .st-key-top_nav_bar button p,
            .st-key-top_nav_bar button span,
            .st-key-top_nav_bar button div {{
                color: #EAE7DE !important;
                font-size: 0.87rem !important;
                font-weight: 500 !important;
                margin: 0 !important;
            }}
            .st-key-top_nav_bar button:hover {{
                background-color: rgba(255, 255, 255, 0.08) !important;
                border-bottom: 2px solid {AGRI_GOLD} !important;
            }}
            .st-key-top_nav_bar button[kind="primary"],
            .st-key-top_nav_bar button[data-testid="stBaseButton-primary"] {{
                background-color: rgba(255, 255, 255, 0.12) !important;
                border-bottom: 2px solid {AGRI_GOLD} !important;
            }}
            .st-key-top_nav_bar button[kind="primary"] p,
            .st-key-top_nav_bar button[data-testid="stBaseButton-primary"] p,
            .st-key-top_nav_bar button[kind="primary"] span,
            .st-key-top_nav_bar button[data-testid="stBaseButton-primary"] span {{
                color: {AGRI_GOLD} !important;
                font-weight: 700 !important;
            }}

            /* Compact Page Header */
            .page-header {{
                border-bottom: 1px solid {BORDER_COLOR};
                padding-bottom: 0.45rem;
                margin-bottom: 1rem;
            }}
            .page-header-title {{
                font-family: "Segoe UI", system-ui, sans-serif;
                font-size: 1.2rem;
                font-weight: 600;
                color: {FOREST_GREEN};
                margin: 0 0 0.15rem 0;
            }}
            .page-header-desc {{
                font-family: Georgia, "Times New Roman", serif;
                font-size: 0.88rem;
                color: {MUTED_TEXT};
                margin: 0;
            }}

            h2, h3, h4 {{
                font-family: "Segoe UI", system-ui, sans-serif;
                color: {FOREST_GREEN} !important;
                font-weight: 600 !important;
            }}
            h4 {{
                font-size: 0.94rem !important;
                border-bottom: 1px solid {BORDER_COLOR};
                padding-bottom: 0.2rem;
                margin-top: 0.85rem !important;
                margin-bottom: 0.55rem !important;
            }}

            /* Snappy Primary Agricultural Gold buttons (zero transition lag) */
            .stButton > button[kind="primary"],
            .stButton > button[data-testid="stBaseButton-primary"],
            .stDownloadButton > button[kind="primary"],
            .stDownloadButton > button[data-testid="stBaseButton-primary"] {{
                background-color: {AGRI_GOLD} !important;
                color: {DARK_GREEN} !important;
                border: 1px solid #C69217 !important;
                border-radius: 3px !important;
                font-weight: 600 !important;
                box-shadow: none !important;
                transition: none !important;
            }}
            .stButton > button[kind="primary"] p,
            .stButton > button[data-testid="stBaseButton-primary"] p,
            .stDownloadButton > button[kind="primary"] p,
            .stDownloadButton > button[data-testid="stBaseButton-primary"] p {{
                color: {DARK_GREEN} !important;
                font-weight: 600 !important;
            }}
            .stButton > button[kind="primary"]:hover,
            .stButton > button[data-testid="stBaseButton-primary"]:hover,
            .stDownloadButton > button[kind="primary"]:hover,
            .stDownloadButton > button[data-testid="stBaseButton-primary"]:hover {{
                background-color: {AGRI_GOLD_HOVER} !important;
            }}

            /* Secondary restrained buttons */
            .stButton > button[kind="secondary"],
            .stButton > button[data-testid="stBaseButton-secondary"],
            .stDownloadButton > button[kind="secondary"],
            .stDownloadButton > button[data-testid="stBaseButton-secondary"] {{
                background-color: {PANEL_WHITE} !important;
                color: {FOREST_GREEN} !important;
                border: 1px solid {FOREST_GREEN} !important;
                border-radius: 3px !important;
                font-weight: 500 !important;
                box-shadow: none !important;
                transition: none !important;
            }}
            .stButton > button[kind="secondary"]:hover,
            .stButton > button[data-testid="stBaseButton-secondary"]:hover,
            .stDownloadButton > button[kind="secondary"]:hover,
            .stDownloadButton > button[data-testid="stBaseButton-secondary"]:hover {{
                background-color: #F2ECE0 !important;
            }}

            input, textarea, select, [data-baseweb="select"] > div {{
                background-color: {PANEL_WHITE} !important;
                border-radius: 3px !important;
            }}

            /* Flat Financial Summary Tiles */
            .metric-tile {{
                background-color: {PANEL_WHITE};
                border: 1px solid {BORDER_COLOR};
                border-radius: 2px;
                padding: 0.7rem 0.85rem;
                margin-bottom: 0.35rem;
            }}
            .metric-label {{
                font-size: 0.74rem;
                font-weight: 600;
                color: {MUTED_TEXT};
                text-transform: uppercase;
                letter-spacing: 0.03em;
                margin-bottom: 0.2rem;
            }}
            .metric-value {{
                font-size: 1.2rem;
                font-weight: 700;
                color: {CHARCOAL};
                font-variant-numeric: tabular-nums;
                line-height: 1.2;
            }}
            .metric-value.positive {{ color: {POSITIVE_GREEN}; }}
            .metric-value.negative {{ color: {LOSS_RED}; }}
            .metric-note {{
                font-size: 0.74rem;
                color: {MUTED_TEXT};
                margin-top: 0.2rem;
                font-variant-numeric: tabular-nums;
            }}

            .research-note {{
                background-color: {PANEL_WHITE};
                border: 1px solid {BORDER_COLOR};
                border-left: 3px solid {FOREST_GREEN};
                border-radius: 2px;
                padding: 0.65rem 0.9rem;
                font-size: 0.88rem;
                color: {CHARCOAL};
                margin-bottom: 0.9rem;
            }}

            [data-testid="stDataFrame"] {{
                background-color: {PANEL_WHITE};
                border: 1px solid {BORDER_COLOR};
                border-radius: 2px;
            }}

            /* Tablet breakpoint (<= 900px) */
            @media (max-width: 900px) {{
                .block-container {{
                    padding: 0.6rem 0.9rem 1.8rem 0.9rem;
                }}
                .brand-sub {{
                    display: none;
                }}
                [data-testid="stHorizontalBlock"] {{
                    flex-wrap: wrap !important;
                    gap: 0.5rem !important;
                }}
                [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
                    flex: 1 1 220px !important;
                    min-width: 180px !important;
                }}
                .st-key-top_nav_bar [data-testid="stHorizontalBlock"] {{
                    grid-template-columns: repeat(5, minmax(0, 1fr)) !important;
                }}
            }}

            /* Small Tablet & Mobile breakpoint (<= 640px) */
            @media (max-width: 640px) {{
                .block-container {{
                    padding: 0.45rem 0.6rem 1.5rem 0.6rem;
                }}
                .st-key-top_nav_bar [data-testid="stHorizontalBlock"] {{
                    grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
                }}
                .st-key-top_nav_bar button p,
                .st-key-top_nav_bar button span {{
                    font-size: 0.8rem !important;
                }}
                [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
                    flex: 1 1 100% !important;
                    min-width: 100% !important;
                }}
                .metric-value {{
                    font-size: 1.06rem;
                }}
            }}

            /* Extra-small Mobile (<= 400px) */
            @media (max-width: 400px) {{
                .st-key-top_nav_bar [data-testid="stHorizontalBlock"] {{
                    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                }}
            }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_banner(title: str, description: str) -> None:
    """Render a compact page title and 1-line description."""
    st.markdown(
        f'<div class="page-header"><div class="page-header-title">{title}</div>'
        f'<p class="page-header-desc">{description}</p></div>',
        unsafe_allow_html=True,
    )


def render_metric_tile(
    label: str,
    value: str,
    note: str = "",
    tone: str = "neutral",
) -> None:
    """Render a flat, conventional financial summary cell."""
    tone_cls = " positive" if tone == "positive" else (" negative" if tone == "negative" else "")
    note_html = f'<div class="metric-note">{note}</div>' if note else ""
    st.markdown(
        f'<div class="metric-tile"><div class="metric-label">{label}</div>'
        f'<div class="metric-value{tone_cls}">{value}</div>{note_html}</div>',
        unsafe_allow_html=True,
    )


def apply_plotly_theme(
    fig: go.Figure,
    title: str,
    x_title: str = "",
    y_title: str = "",
    height: int = 380,
    show_legend: bool = True,
    currency_x: bool = False,
    currency_y: bool = False,
) -> go.Figure:
    """Apply clean white statistical chart styling with traditional agricultural colors."""
    fig.update_layout(
        title=dict(text=title, font=dict(size=13.5, color=FOREST_GREEN, family="Segoe UI, sans-serif"), x=0.0, xanchor="left"),
        xaxis_title=x_title,
        yaxis_title=y_title,
        height=height,
        autosize=True,
        template="plotly_white",
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(color=CHARCOAL, size=11.5, family="Segoe UI, sans-serif"),
        margin=dict(l=55, r=20, t=50, b=46),
        showlegend=show_legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0, font=dict(size=10.5, color=MUTED_TEXT), bgcolor="rgba(255,255,255,0)"),
    )
    fig.update_xaxes(
        showgrid=False, showline=True, linecolor=BORDER_COLOR,
        tickfont=dict(color=MUTED_TEXT, size=11), title_font=dict(color=CHARCOAL, size=11),
        zeroline=False, tickprefix="₱" if currency_x else "", tickformat=",.0f" if currency_x else None,
    )
    fig.update_yaxes(
        showgrid=True, gridcolor=GRID_COLOR, showline=True, linecolor=BORDER_COLOR,
        tickfont=dict(color=MUTED_TEXT, size=11), title_font=dict(color=CHARCOAL, size=11),
        zeroline=False, tickprefix="₱" if currency_y else "", tickformat=",.0f" if currency_y else None,
    )
    return fig
