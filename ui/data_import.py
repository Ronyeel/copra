"""Excel (.xlsx/.xls) and CSV Agricultural Data Import UI.

Presentation-only module: delegates all parsing, validation, municipality
matching, and session-state persistence to `services.data_service`.
"""

from __future__ import annotations

from typing import Dict, Optional
import pandas as pd
import streamlit as st

from services.data_service import (
    DatasetMetadata,
    auto_detect_column,
    commit_imported_dataset,
    detect_and_unpivot_wide_year_matrix,
    inspect_uploaded_file,
    parse_uploaded_file,
    validate_agricultural_import,
)
from ui.theme import render_metric_tile


def render_data_import_section() -> None:
    """Render the complete 10-step Excel/CSV agricultural dataset import workflow."""
    st.markdown("#### Import Agricultural Dataset (Excel `.xlsx` / `.csv`)")
    st.caption(
        "Upload municipal copra price, yield, or production cost records. "
        "Historical observations remain strictly separate from Monte Carlo simulated outputs, "
        "and missing values are never replaced with zero."
    )

    uploaded = st.file_uploader(
        "Select an Excel (.xlsx, .xls) or CSV (.csv) file",
        type=["xlsx", "xls", "csv"],
        key="agri_data_uploader",
    )

    if uploaded is not None:
        file_bytes = uploaded.getvalue()
        sheets, sheet_err = inspect_uploaded_file(file_bytes, uploaded.name)
        if sheet_err:
            st.error(f"Could not inspect file: {sheet_err}")
            return

        selected_sheet: Optional[str] = None
        if sheets:
            default_idx = 0
            for idx_s, sname in enumerate(sheets):
                if "record" in sname.lower() or "data" in sname.lower():
                    default_idx = idx_s
                    break
            selected_sheet = st.selectbox("Select Excel worksheet", options=sheets, index=default_idx, key="agri_import_sheet")

        df, read_err = parse_uploaded_file(file_bytes, uploaded.name, sheet_name=selected_sheet)
        if read_err or df is None:
            st.error(f"Could not read file: {read_err}")
            return

        # Automatically reshape wide Municipality × Year matrices (e.g. 2016..2025 columns) into long format
        unpivoted_df, was_wide = detect_and_unpivot_wide_year_matrix(df)
        if was_wide:
            st.info(
                "Detected a wide **Municipality × Year** matrix worksheet. "
                "Automatically reshaped into long format (`Municipality`, `Year`, `Value`) while preserving all blank cells as missing."
            )
            df = unpivoted_df

        # Step 3: Preview raw uploaded records
        st.markdown("**1. Preview of Uploaded Records**")
        st.caption(f"File: `{uploaded.name}` · {len(df):,} rows × {len(df.columns)} columns")
        st.dataframe(df.head(10), width="stretch", hide_index=True)

        # Step 4-5: Column Mapping (keyed per file+sheet so switching sheets re-detects columns cleanly)
        st.markdown("**2. Map Dataset Columns**")
        cols = list(df.columns)
        opt_cols = ["(Not in file)"] + cols
        sig = f"{uploaded.name}_{selected_sheet or 'csv'}_{len(cols)}"

        def _pick(label: str, candidates: tuple[str, ...], key: str) -> Optional[str]:
            guess = auto_detect_column(cols, candidates)
            idx = opt_cols.index(guess) if guess in opt_cols else 0
            choice = st.selectbox(label, options=opt_cols, index=idx, key=f"{key}_{sig}")
            return None if choice == "(Not in file)" else choice

        m1, m2, m3 = st.columns(3)
        with m1:
            muni_col = _pick("Municipality (name or PSGC)", ("municipality", "muni", "lgu", "psgc", "location"), "map_muni")
            year_col = _pick("Year / Observation Period", ("year", "yr", "date", "period"), "map_year")
            price_col = _pick("Copra Price (PHP/kg)", ("copra_price", "price", "farmgate", "php", "value"), "map_price")
            yield_col = _pick("Copra Yield (kg/cycle)", ("yield", "copra_yield", "kg", "harvest"), "map_yield")
        with m2:
            labor_col = _pick("Labor Cost (PHP)", ("labor", "labour"), "map_labor")
            harv_col = _pick("Harvesting Cost (PHP)", ("harvesting", "harvest_cost"), "map_harv")
            dry_col = _pick("Drying Cost (PHP)", ("drying", "dry_cost"), "map_dry")
            trans_col = _pick("Transportation Cost (PHP)", ("transport", "hauling"), "map_trans")
        with m3:
            other_col = _pick("Other Production Costs (PHP)", ("other", "misc"), "map_other")
            total_cost_col = _pick("Total Production Cost (PHP)", ("total_cost", "total production cost", "cost"), "map_totcost")
            income_col = _pick("Historical Farm Income (optional)", ("net_income", "income", "profit"), "map_income")

        col_mapping: Dict[str, Optional[str]] = {
            "municipality": muni_col,
            "year": year_col,
            "price": price_col,
            "yield": yield_col,
            "labor": labor_col,
            "harvesting": harv_col,
            "drying": dry_col,
            "transportation": trans_col,
            "other": other_col,
            "total_cost": total_cost_col,
            "farm_income": income_col,
        }

        # Step 6-8: Live Validation Report
        st.markdown("**3. Validation Summary**")
        report = validate_agricultural_import(
            df,
            col_mapping,
            require_municipality=bool(muni_col is not None),
        )

        v1, v2, v3, v4 = st.columns(4)
        with v1:
            render_metric_tile("Total Rows", f"{report.total_rows:,}", "In uploaded table")
        with v2:
            render_metric_tile("Valid Records", f"{report.valid_rows:,}", "Ready to import", tone="positive" if report.valid_rows > 0 else "negative")
        with v3:
            render_metric_tile("Rejected Records", f"{report.rejected_rows:,}", "Invalid or empty", tone="negative" if report.rejected_rows > 0 else "neutral")
        with v4:
            render_metric_tile("Municipalities Matched", f"{len(report.matched_municipalities)}", "Of 12 Camarines Norte LGUs")

        for err in report.errors:
            st.error(err)
        for warn in report.warnings:
            st.warning(warn)

        # Data Source Provenance Metadata
        st.markdown("**4. Data Source Information**")
        d1, d2, d3 = st.columns(3)
        with d1:
            ds_name = st.text_input("Dataset name", value=uploaded.name.rsplit(".", 1)[0], key="meta_ds_name")
            ds_source = st.text_input("Source", value="PCA / Local Agricultural Records", key="meta_ds_src")
        with d2:
            ds_geo = st.text_input("Geographic coverage", value="Camarines Norte", key="meta_ds_geo")
            ds_period = st.text_input("Observation period", value="2016–2025", key="meta_ds_period")
        with d3:
            ds_units = st.text_input("Measurement units", value="PHP/kg (Price), kg/cycle (Yield), PHP (Costs)", key="meta_ds_units")
            ds_notes = st.text_input("Additional notes (optional)", value="", key="meta_ds_notes")

        # Step 9-10: Confirm Import
        if st.button(
            "Confirm & Import Dataset",
            type="primary",
            disabled=not report.is_valid,
            key="btn_confirm_agri_import",
        ):
            meta = DatasetMetadata(
                dataset_name=ds_name.strip() or uploaded.name,
                source=ds_source.strip(),
                geographic_coverage=ds_geo.strip(),
                observation_period=ds_period.strip(),
                measurement_units=ds_units.strip(),
                notes=ds_notes.strip(),
                filename=uploaded.name,
                sheet_name=selected_sheet,
            )
            rec = commit_imported_dataset(st.session_state, report, col_mapping, meta)
            st.success(
                f"Imported **{rec['imported_rows']:,}** valid records from **{rec['dataset_name']}** "
                f"({rec['rejected_rows']:,} rejected). Connected variables: {', '.join(rec['variables'])}. "
                + (
                    f"Updated Camarines Norte 3D Map ({rec['municipalities_matched']} municipalities)."
                    if rec["municipalities_matched"] > 0
                    else ""
                )
            )

    # Display active historical datasets preserved in session state
    st.markdown("---")
    st.markdown("#### Active Historical Datasets in Session")
    history = st.session_state.get("import_history", [])
    muni_tables = st.session_state.get("muni_tables", {})
    rows = []
    if "price" in muni_tables and not any(h.get("dataset_name") == muni_tables["price"].get("source_file") for h in history):
        p_df = muni_tables["price"]["df"]
        rows.append(
            {
                "Dataset": muni_tables["price"].get("source_file", "COPRION_Municipal_Copra_Prices_2016_2025.xlsx"),
                "Type": "Historical Municipal Prices (Default)",
                "Source": "Camarines Norte Municipal Copra Price Workbook",
                "Imported Rows": len(p_df),
                "Rejected Rows": 0,
                "Variables": "price",
            }
        )
    for h in history:
        rows.append(
            {
                "Dataset": h["dataset_name"],
                "Type": h["data_type"],
                "Source": h["source"],
                "Imported Rows": h["imported_rows"],
                "Rejected Rows": h["rejected_rows"],
                "Variables": ", ".join(h["variables"]),
            }
        )
    if rows:
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.caption("No historical datasets loaded yet.")
