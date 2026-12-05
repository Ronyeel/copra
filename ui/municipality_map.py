"""Interactive Camarines Norte MapLibre GL JS view and Municipality Details Panel."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components.maplibre_cn import render_camarines_norte_map
from core.simulation import SimulationConfig
from data.importer import list_excel_sheets, read_uploaded_table
from data.municipality_data import (
    MUNICIPALITY_REGISTRY,
    apply_municipality_data_to_config,
    compute_map_choropleth,
    get_municipality_summary,
    load_camarines_norte_geojson,
    load_default_municipal_price_table,
    normalize_municipality_id,
)
from utils.formatting import format_pct, format_php
from ui.theme import AGRI_GOLD, FOREST_GREEN, POSITIVE_GREEN, apply_plotly_theme, render_metric_tile


MAP_MODES = ["Default", "Copra Price", "Copra Yield", "Production Cost", "Income Risk"]

COST_LABELS = {
    "labor": "Labor Cost",
    "harvesting": "Harvesting Cost",
    "drying": "Drying Cost",
    "transportation": "Transportation Cost",
    "other": "Other Production Costs",
    "total_cost": "Total Production Cost",
}


def render_municipality_map_section() -> None:
    """Render the data-driven Camarines Norte MapLibre map and municipality details panel."""
    muni_tables = st.session_state.setdefault("muni_tables", {})
    sim_by_muni = st.session_state.setdefault("sim_results_by_muni", {})

    # Auto-load the project's Camarines Norte 2016-2025 municipal price Excel workbook
    if "price" not in muni_tables:
        default_tbl = load_default_municipal_price_table()
        if default_tbl is not None:
            muni_tables["price"] = default_tbl

    if "selected_municipality" not in st.session_state:
        st.session_state["selected_municipality"] = "daet"

    # Extract available years from loaded price dataset if present
    available_years: list[int] = []
    if "price" in muni_tables and muni_tables["price"].get("year_col"):
        ycol = muni_tables["price"]["year_col"]
        yrs = pd.to_numeric(muni_tables["price"]["df"][ycol], errors="coerce").dropna().astype(int).unique()
        available_years = sorted(yrs.tolist(), reverse=True)

    c_mode, c_year, c_sel = st.columns([1.2, 1.0, 1.1])
    with c_mode:
        default_mode_idx = 1 if "price" in muni_tables else 0
        map_mode = st.selectbox(
            "Map visualization layer",
            options=MAP_MODES,
            index=default_mode_idx,
            key="cn_map_mode",
            help="Colors and extrudes 3D municipality polygons from actual Excel/CSV records. No-data municipalities appear in neutral gray.",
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
        curr_mid = st.session_state["selected_municipality"]
        idx = muni_ids.index(curr_mid) if curr_mid in muni_ids else 0
        chosen_mid = st.selectbox(
            "Selected municipality",
            options=muni_ids,
            index=idx,
            format_func=lambda m: MUNICIPALITY_REGISTRY[m]["name"],
            key="cn_muni_dropdown",
        )
        if chosen_mid != curr_mid:
            st.session_state["selected_municipality"] = chosen_mid

    geojson = load_camarines_norte_geojson()

    # Cache 12-municipality choropleth across clicks so municipality selection stays < 3 ms
    data_ver = st.session_state.get("muni_data_version", 0)
    sim_ver = len(sim_by_muni)
    choro_key = (map_mode, year_filter, data_ver, sim_ver)
    if st.session_state.get("_choro_key") != choro_key:
        st.session_state["_choro_cache"] = compute_map_choropleth(
            map_mode,
            muni_tables=muni_tables,
            sim_results_by_muni=sim_by_muni,
            year_filter=year_filter,
        )
        st.session_state["_choro_key"] = choro_key
    choro = st.session_state["_choro_cache"]
    if year_filter is not None and choro["legend"].get("title") and f"({year_filter})" not in choro["legend"]["title"]:
        choro["legend"] = dict(choro["legend"], title=f"{choro['legend']['title']} ({year_filter})")

    col_map, col_panel = st.columns([1.35, 1.0], gap="large")

    with col_map:
        clicked_id = render_camarines_norte_map(
            geojson=geojson,
            colors=choro["colors"],
            heights=choro["heights"],
            tooltips=choro["tooltips"],
            selected_id=st.session_state["selected_municipality"],
            legend=choro["legend"],
            height=480,
            key="cn_maplibre_widget",
        )
        if clicked_id and clicked_id in MUNICIPALITY_REGISTRY and clicked_id != st.session_state["selected_municipality"]:
            st.session_state["selected_municipality"] = clicked_id
            st.rerun()

    # Right Panel: Municipality Information Panel
    active_mid = st.session_state["selected_municipality"]
    summary = get_municipality_summary(
        active_mid,
        muni_tables=muni_tables,
        sim_results_by_muni=sim_by_muni,
        year_filter=year_filter,
    )

    with col_panel:
        yr_badge = f" — {year_filter}" if year_filter is not None else ""
        st.markdown(f"#### {summary.name}{yr_badge}")

        if not summary.has_any_data and summary.sim_loss_prob is None:
            st.markdown(
                f'<div class="research-note"><strong>No data available for {summary.name}{yr_badge}.</strong> '
                'Select another year or upload a municipality-tagged Excel/CSV dataset below.</div>',
                unsafe_allow_html=True,
            )

        # 1. Copra Price Information
        st.markdown("**Copra Price Information**")
        if summary.price is not None:
            p = summary.price
            p1, p2 = st.columns(2)
            with p1:
                if year_filter is not None and p.count == 1:
                    render_metric_tile(f"{year_filter} Price", f"{p.mean:,.2f}", "Annual municipal observation")
                else:
                    render_metric_tile("Average Price", f"{p.mean:,.2f}", f"Median: {p.median:,.2f}")
            with p2:
                render_metric_tile("Observed Range", f"{p.min_val:,.2f} – {p.max_val:,.2f}", f"n = {p.count} available")
            if summary.annual_prices is not None and len(summary.annual_prices) >= 2:
                ap = summary.annual_prices
                fig_trend = go.Figure(
                    go.Scatter(
                        x=ap["year"],
                        y=ap["copra_price"],
                        mode="lines+markers",
                        connectgaps=False,
                        line=dict(color=FOREST_GREEN, width=2.2),
                        marker=dict(color=AGRI_GOLD, size=6.5, line=dict(color=FOREST_GREEN, width=1)),
                        hovertemplate="Year: %{x}<br>Price: %{y:.2f}<extra></extra>",
                    )
                )
                apply_plotly_theme(
                    fig_trend,
                    f"{summary.name} — Annual Copra Price Trend",
                    x_title="Year",
                    y_title="Copra Price",
                    height=220,
                    show_legend=False,
                )
                fig_trend.update_xaxes(dtick=1, tickformat="d")
                st.plotly_chart(fig_trend, width="stretch")
                if summary.missing_years:
                    st.caption(f"Missing years (left blank): {', '.join(str(y) for y in summary.missing_years)}")
            elif p.count >= 2:
                fig_p = go.Figure(go.Histogram(x=p.values, nbinsx=min(20, max(5, p.count)), marker_color=FOREST_GREEN, opacity=0.85))
                fig_p.add_vline(x=p.mean, line_width=1.6, line_color=AGRI_GOLD)
                apply_plotly_theme(fig_p, f"{summary.name} — Price Distribution", x_title="Copra Price", y_title="Count", height=200, show_legend=False)
                st.plotly_chart(fig_p, width="stretch")
        else:
            st.caption("No data available")

        # 2. Copra Yield Information
        st.markdown("**Copra Yield Information**")
        if summary.yield_kg is not None:
            y = summary.yield_kg
            y1, y2 = st.columns(2)
            with y1:
                render_metric_tile("Average Yield", f"{y.mean:,.1f} kg", f"Median: {y.median:,.1f} kg/cycle")
            with y2:
                render_metric_tile("Observed Range", f"{y.min_val:,.1f} – {y.max_val:,.1f} kg", f"n = {y.count} observations")
            if y.count >= 2:
                fig_y = go.Figure(go.Histogram(x=y.values, nbinsx=min(20, max(5, y.count)), marker_color=POSITIVE_GREEN, opacity=0.85))
                fig_y.add_vline(x=y.mean, line_width=1.6, line_color=AGRI_GOLD)
                apply_plotly_theme(fig_y, f"{summary.name} — Yield Distribution", x_title="kg / cycle", y_title="Count", height=200, show_legend=False)
                st.plotly_chart(fig_y, width="stretch")
        else:
            st.caption("No data available")

        # 3. Production Cost Information (ONLY categories actually present in dataset)
        st.markdown("**Production Cost Information**")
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
            st.caption("No data available")

        # 4. Municipality-Specific Simulation Result (if executed for this municipality)
        if summary.sim_loss_prob is not None:
            st.markdown("**Municipality Simulation Result**")
            render_metric_tile(
                "Simulated Loss Risk",
                format_pct(summary.sim_loss_prob),
                f"Expected Net Income: {format_php(summary.sim_mean_income)}",
                tone="negative" if summary.sim_loss_prob > 0.05 else "positive",
            )

        # 5. Data Availability Summary
        st.markdown("**Data Availability**")
        src_file = muni_tables.get("price", {}).get("source_file", "Uploaded dataset")
        st.caption(
            f"Source: **{src_file}** · Records: **{summary.total_records}** · "
            f"Coverage: **{summary.name}, Camarines Norte** · Period: **{summary.observation_period}**"
        )
        if summary.missing_variables:
            st.caption(f"Missing variables: {', '.join(summary.missing_variables)}")
        if summary.units_summary:
            units_str = ", ".join(f"{k}: {v}" for k, v in summary.units_summary.items())
            st.caption(f"Units: {units_str}")

        # 6. Connect Municipality to Monte Carlo Simulation (requires explicit confirmation)
        st.markdown("---")
        confirm_transfer = st.checkbox(
            f"Confirm replacing current simulation inputs with available {summary.name} data",
            key=f"confirm_use_{summary.muni_id}",
            disabled=not summary.has_any_data,
        )
        if st.button(
            "Use Data for Simulation",
            type="primary",
            width="stretch",
            disabled=(not summary.has_any_data or not confirm_transfer),
        ):
            cfg: SimulationConfig = st.session_state["sim_config"]
            _, populated = apply_municipality_data_to_config(summary, cfg)
            st.session_state["active_muni_id"] = summary.muni_id
            st.success(
                f"Transferred {summary.name} inputs ({', '.join(populated)}). "
                "Review parameters in **Configure Parameters** or execute in **Simulation**."
            )

    # Dataset loader for municipality-tagged Excel/CSV files
    with st.expander("Upload Municipality-Tagged Agricultural Dataset (.csv / .xlsx)", expanded=False):
        st.caption(
            "Upload an Excel or CSV file containing a municipality column (name or PSGC code) along with "
            "any available price, yield, or production cost columns. Provincial-level rows are never "
            "assigned to individual municipalities."
        )
        up = st.file_uploader("Upload municipal dataset", type=["csv", "xlsx", "xls"], key="muni_map_uploader")
        if up is not None:
            fb = up.getvalue()
            try:
                sheets = list_excel_sheets(fb, up.name)
                sh = st.selectbox("Worksheet", sheets, key="muni_map_sheet") if sheets else None
                mdf = read_uploaded_table(fb, up.name, sheet_name=sh)
            except Exception as exc:
                st.error(f"Could not read file: {exc}")
                mdf = None

            if mdf is not None and not mdf.empty:
                st.dataframe(mdf.head(6), width="stretch", hide_index=True)
                cols = list(mdf.columns)
                opt_cols = ["(None)"] + cols

                mc1, mc2 = st.columns(2)
                with mc1:
                    muni_col = st.selectbox("Municipality column *", cols, key="m_col_muni")
                    date_col = st.selectbox("Date / Period column (optional)", opt_cols, key="m_col_date")
                    price_col = st.selectbox("Copra Price column (PHP/kg)", opt_cols, key="m_col_price")
                    yield_col = st.selectbox("Copra Yield column (kg/cycle)", opt_cols, key="m_col_yield")
                with mc2:
                    labor_col = st.selectbox("Labor Cost column (PHP/cycle)", opt_cols, key="m_col_labor")
                    harv_col = st.selectbox("Harvesting Cost column (PHP/cycle)", opt_cols, key="m_col_harv")
                    dry_col = st.selectbox("Drying Cost column (PHP/cycle)", opt_cols, key="m_col_dry")
                    trans_col = st.selectbox("Transportation Cost column (PHP/cycle)", opt_cols, key="m_col_trans")
                    other_col = st.selectbox("Other Costs column (PHP/cycle)", opt_cols, key="m_col_other")
                    tot_col = st.selectbox("Total Production Cost column (PHP/cycle)", opt_cols, key="m_col_tot")

                if st.button("Load Municipal Dataset to Map", type="primary"):
                    d_col = None if date_col == "(None)" else date_col
                    matched_cnt = int(mdf[muni_col].apply(normalize_municipality_id).notna().sum())
                    if matched_cnt == 0:
                        st.error("No rows matched any of the 12 Camarines Norte municipalities.")
                    else:
                        if price_col != "(None)":
                            muni_tables["price"] = {"df": mdf, "muni_col": muni_col, "val_col": price_col, "date_col": d_col}
                        if yield_col != "(None)":
                            muni_tables["yield"] = {"df": mdf, "muni_col": muni_col, "val_col": yield_col, "date_col": d_col}
                        cost_map = {
                            k: c
                            for k, c in [
                                ("labor", labor_col),
                                ("harvesting", harv_col),
                                ("drying", dry_col),
                                ("transportation", trans_col),
                                ("other", other_col),
                                ("total_cost", tot_col),
                            ]
                            if c != "(None)"
                        }
                        if cost_map:
                            muni_tables["cost"] = {"df": mdf, "muni_col": muni_col, "cost_cols": cost_map, "date_col": d_col}
                        st.session_state["muni_data_version"] = st.session_state.get("muni_data_version", 0) + 1
                        st.success(f"Loaded {matched_cnt} municipality records.")
                        st.rerun()
