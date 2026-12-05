"""Interactive Camarines Norte MapLibre GL JS Explorer and Municipality Details Panel.

Presentation-only module: all data retrieval, choropleth computation, and config
transfers are delegated to `services.data_service` and `ui.charts`.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from components.maplibre_cn import render_camarines_norte_map
from data.municipality_data import MUNICIPALITY_REGISTRY
from services.data_service import (
    get_available_price_years,
    get_map_bundle,
    get_municipality_details,
    transfer_municipality_to_config,
)
from services.state_service import get_config
from ui.charts import build_municipal_price_trend_chart
from ui.theme import render_metric_tile
from utils.formatting import format_pct, format_php


MAP_MODES = ["Default", "Copra Price", "Copra Yield", "Production Cost", "Income Risk"]

COST_LABELS = {
    "labor": "Labor Cost",
    "harvesting": "Harvesting Cost",
    "drying": "Drying Cost",
    "transportation": "Transportation Cost",
    "other": "Other Production Costs",
    "total_cost": "Total Production Cost",
}


def _on_dropdown_change() -> None:
    chosen = st.session_state.get("cn_muni_dropdown")
    if chosen in MUNICIPALITY_REGISTRY:
        st.session_state["selected_municipality"] = chosen


@st.fragment
def render_municipality_map_section() -> None:
    """Render the Camarines Norte MapLibre 3D map and municipality historical panel (isolated fragment)."""
    muni_tables = st.session_state.get("muni_tables", {})
    available_years = get_available_price_years(muni_tables)

    # Sync any new click emitted by the MapLibre component BEFORE rendering the dropdown
    # so both map, dropdown, and right-hand trend chart update in ONE single pass (no st.rerun!).
    raw_click = st.session_state.get("cn_maplibre_widget")
    if (
        raw_click in MUNICIPALITY_REGISTRY
        and raw_click != st.session_state.get("_last_map_click")
    ):
        st.session_state["_last_map_click"] = raw_click
        st.session_state["selected_municipality"] = raw_click
        st.session_state["cn_muni_dropdown"] = raw_click

    c_mode, c_year, c_sel = st.columns([1.2, 1.0, 1.1])
    with c_mode:
        default_mode_idx = 1 if "price" in muni_tables else 0
        map_mode = st.selectbox(
            "Map visualization layer",
            options=MAP_MODES,
            index=default_mode_idx,
            key="cn_map_mode",
            help="Colors and extrudes 3D municipality polygons from imported Excel/CSV records. No-data municipalities appear in neutral gray.",
        )
    with c_year:
        year_opts = ["All Years (Average)"] + [str(y) for y in available_years]
        chosen_yr_str = st.selectbox(
            "Observation year",
            options=year_opts,
            index=0,
            key="cn_map_year",
            disabled=(len(available_years) == 0),
        )
        year_filter = None if chosen_yr_str == "All Years (Average)" else int(chosen_yr_str)
    with c_sel:
        muni_ids = list(MUNICIPALITY_REGISTRY.keys())
        curr_mid = st.session_state.get("selected_municipality", "daet")
        if st.session_state.get("cn_muni_dropdown") not in MUNICIPALITY_REGISTRY:
            st.session_state["cn_muni_dropdown"] = curr_mid
        st.selectbox(
            "Selected municipality",
            options=muni_ids,
            format_func=lambda m: MUNICIPALITY_REGISTRY[m]["name"],
            key="cn_muni_dropdown",
            on_change=_on_dropdown_change,
        )

    geojson, choro = get_map_bundle(st.session_state, map_mode, year_filter)
    active_mid = st.session_state.get("selected_municipality", "daet")

    col_map, col_panel = st.columns([1.35, 1.0], gap="large")
    with col_map:
        render_camarines_norte_map(
            geojson=geojson,
            colors=choro["colors"],
            heights=choro["heights"],
            tooltips=choro["tooltips"],
            selected_id=active_mid,
            legend=choro["legend"],
            height=480,
            key="cn_maplibre_widget",
        )

    summary = get_municipality_details(st.session_state, active_mid, year_filter=year_filter)

    with col_panel:
        yr_badge = f" — {year_filter}" if year_filter is not None else ""
        st.markdown(f"#### {summary.name}{yr_badge}")

        if not summary.has_any_data and summary.sim_loss_prob is None:
            st.markdown(
                f'<div class="research-note"><strong>No data available for {summary.name}{yr_badge}.</strong> '
                'Select another year or import a municipality-tagged dataset in <strong>Import Data</strong>.</div>',
                unsafe_allow_html=True,
            )

        # 1. Historical Copra Price Information
        st.markdown("**Historical Copra Price Observations**")
        if summary.price is not None:
            p = summary.price
            p1, p2 = st.columns(2)
            with p1:
                if year_filter is not None and p.count == 1:
                    render_metric_tile(f"{year_filter} Price", format_php(p.mean, 2), "Annual observation")
                else:
                    render_metric_tile("Average Price", format_php(p.mean, 2), f"Median: {format_php(p.median, 2)}")
            with p2:
                render_metric_tile("Observed Range", f"{format_php(p.min_val, 2)} – {format_php(p.max_val, 2)}", f"n = {p.count} available")
            if summary.annual_prices is not None and len(summary.annual_prices) >= 2:
                st.plotly_chart(
                    build_municipal_price_trend_chart(summary.name, summary.annual_prices, height=225),
                    width="stretch",
                    key="muni_trend_chart",
                )
                if summary.missing_years:
                    st.caption(f"Missing years (preserved as blank): {', '.join(str(y) for y in summary.missing_years)}")
        else:
            st.caption("No price observations available.")

        # 2. Historical Copra Yield Information
        st.markdown("**Historical Copra Yield Observations**")
        if summary.yield_kg is not None:
            y = summary.yield_kg
            y1, y2 = st.columns(2)
            with y1:
                render_metric_tile("Average Yield", f"{y.mean:,.1f} kg", f"Median: {y.median:,.1f} kg/cycle")
            with y2:
                render_metric_tile("Observed Range", f"{y.min_val:,.1f} – {y.max_val:,.1f} kg", f"n = {y.count} observations")
        else:
            st.caption("No yield observations imported (simulation uses configured yield assumptions).")

        # 3. Historical Production Cost Information
        st.markdown("**Historical Production Cost Observations**")
        if summary.costs:
            cost_rows = [
                {
                    "Cost Category": COST_LABELS.get(k, k.title()),
                    "Average": format_php(st_c.mean),
                    "Min – Max": f"{format_php(st_c.min_val)} – {format_php(st_c.max_val)}",
                    "n": st_c.count,
                }
                for k, st_c in summary.costs.items()
            ]
            st.dataframe(pd.DataFrame(cost_rows), width="stretch", hide_index=True)
        else:
            st.caption("No cost observations imported (simulation uses configured cost assumptions).")

        # 4. Municipality Simulation Summary (if run for this municipality)
        if summary.sim_loss_prob is not None:
            st.markdown("**Latest Simulation for Municipality**")
            render_metric_tile(
                "Simulated Loss Risk",
                format_pct(summary.sim_loss_prob),
                f"Expected Net Income: {format_php(summary.sim_mean_income)}",
                tone="negative" if summary.sim_loss_prob > 0.05 else "positive",
            )

        # 5. Provenance & Explicit Transfer to Simulation Config
        src_file = muni_tables.get("price", {}).get("source_file", "Imported dataset")
        st.caption(
            f"Source: **{src_file}** · Records: **{summary.total_records}** · "
            f"Period: **{summary.observation_period}**"
        )
        st.markdown("---")
        confirm_transfer = st.checkbox(
            f"Confirm using available {summary.name} data to configure simulation inputs",
            key=f"confirm_use_{summary.muni_id}",
            disabled=not summary.has_any_data,
        )
        if st.button(
            "Use Available Data for Simulation",
            type="primary",
            width="stretch",
            disabled=(not summary.has_any_data or not confirm_transfer),
        ):
            populated = transfer_municipality_to_config(st.session_state, summary, get_config())
            st.success(
                f"Transferred available {summary.name} inputs ({', '.join(populated)}). "
                "Unimported variables retain their configured assumptions."
            )
