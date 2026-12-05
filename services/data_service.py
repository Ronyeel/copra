"""Agricultural Data Service — Excel/CSV import validation, metadata, and municipality queries.

Strict research integrity rules:
- Never silently discard invalid records (report exact imported vs. rejected counts).
- Never replace missing values with zero.
- Never fabricate missing observations.
- Keep historical observations strictly separate from simulation-generated outputs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
from io import BytesIO

from core.simulation import SimulationConfig
from data.importer import list_excel_sheets, read_uploaded_table
from data.municipality_data import (
    MUNICIPALITY_REGISTRY,
    MunicipalitySummary,
    apply_municipality_data_to_config,
    compute_map_choropleth,
    get_municipality_summary,
    load_camarines_norte_geojson,
    normalize_municipality_id,
)


@dataclass
class DatasetMetadata:
    """Structured provenance metadata for an imported agricultural dataset."""

    dataset_name: str
    source: str
    geographic_coverage: str
    observation_period: str
    measurement_units: str
    notes: str = ""
    filename: str = ""
    sheet_name: Optional[str] = None


@dataclass
class ImportValidationReport:
    """Detailed validation summary for an uploaded Excel/CSV agricultural dataset."""

    total_rows: int
    valid_rows: int
    rejected_rows: int
    missing_value_counts: Dict[str, int] = field(default_factory=dict)
    invalid_numeric_counts: Dict[str, int] = field(default_factory=dict)
    unmatched_municipalities: List[str] = field(default_factory=list)
    matched_municipalities: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    cleaned_df: Optional[pd.DataFrame] = None

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0 and self.valid_rows > 0


def inspect_uploaded_file(file_bytes: bytes, filename: str) -> Tuple[List[str], Optional[str]]:
    """Return worksheet names (if Excel) and any read error message."""
    try:
        sheets = list_excel_sheets(file_bytes, filename)
        return sheets, None
    except Exception as exc:
        return [], str(exc)


def detect_and_unpivot_wide_year_matrix(df: pd.DataFrame) -> Tuple[pd.DataFrame, bool]:
    """If `df` is a wide Municipality × Year matrix (e.g. Municipality, 2016..2025),
    unpivot it into long format (`Municipality`, `Year`, `Value`) while preserving blanks as NaN.
    Returns `(resulting_df, was_unpivoted)`.
    """
    cols = [str(c).strip() for c in df.columns]
    year_cols = [c for c in cols if c.isdigit() and 1990 <= int(c) <= 2100]
    if len(year_cols) < 2:
        return df, False

    muni_col = auto_detect_column(cols, ("municipality", "muni", "lgu", "psgc", "location"))
    if not muni_col:
        return df, False

    work = df.copy()
    work.columns = cols
    melted = work.melt(
        id_vars=[muni_col],
        value_vars=year_cols,
        var_name="Year",
        value_name="Value",
    )
    melted["Year"] = pd.to_numeric(melted["Year"], errors="coerce").astype("Int64")
    return melted, True


def parse_uploaded_file(
    file_bytes: bytes,
    filename: str,
    sheet_name: Optional[str] = None,
) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """Read an uploaded Excel/CSV file into a DataFrame without altering original values."""
    try:
        df = read_uploaded_table(file_bytes, filename, sheet_name=sheet_name)
        if df.empty:
            return None, "The selected file or worksheet contains no rows."
        return df, None
    except Exception as exc:
        return None, str(exc)


def auto_detect_column(columns: List[str], candidates: Tuple[str, ...]) -> Optional[str]:
    """Guess a likely column name from common agricultural dataset headers."""
    lowered = {c.lower().strip(): c for c in columns}
    for cand in candidates:
        if cand in lowered:
            return lowered[cand]
    for c in columns:
        cl = c.lower()
        for cand in candidates:
            if cand in cl:
                return c
    return None


def validate_agricultural_import(
    df: pd.DataFrame,
    column_mapping: Dict[str, Optional[str]],
    require_municipality: bool = False,
) -> ImportValidationReport:
    """Validate uploaded records, preserving missing values as NaN (never replacing with 0).

    Supported keys in `column_mapping`:
    - `municipality`, `year`, `price`, `yield`, `labor`, `harvesting`,
      `drying`, `transportation`, `other`, `total_cost`, `farm_income`.
    """
    total_rows = int(len(df))
    report = ImportValidationReport(total_rows=total_rows, valid_rows=0, rejected_rows=0)

    if total_rows == 0:
        report.errors.append("Dataset is empty.")
        return report

    numeric_keys = [
        k
        for k in ("price", "yield", "labor", "harvesting", "drying", "transportation", "other", "total_cost", "farm_income")
        if column_mapping.get(k)
    ]
    if not numeric_keys:
        report.errors.append("Map at least one numeric agricultural variable (price, yield, cost, or income).")
        return report

    work = df.copy()
    row_rejected = pd.Series(False, index=work.index)

    # 1. Municipality validation (if mapped)
    muni_col = column_mapping.get("municipality")
    if muni_col and muni_col in work.columns:
        norm_ids = work[muni_col].apply(normalize_municipality_id)
        unmatched_mask = norm_ids.isna() & work[muni_col].notna() & (work[muni_col].astype(str).str.strip() != "")
        missing_muni_mask = work[muni_col].isna() | (work[muni_col].astype(str).str.strip() == "")

        if unmatched_mask.any():
            bad_vals = sorted(set(work.loc[unmatched_mask, muni_col].astype(str).str.strip().tolist()))
            report.unmatched_municipalities = bad_vals
            report.warnings.append(
                f"{int(unmatched_mask.sum())} row(s) contain unrecognized municipality values "
                f"({', '.join(bad_vals[:6])}{'...' if len(bad_vals) > 6 else ''}) and will be excluded from municipal mapping."
            )
            row_rejected = row_rejected | unmatched_mask

        if missing_muni_mask.any():
            report.warnings.append(f"{int(missing_muni_mask.sum())} row(s) have blank municipality values.")
            if require_municipality:
                row_rejected = row_rejected | missing_muni_mask

        matched_ids = sorted(set(norm_ids.dropna().tolist()))
        report.matched_municipalities = [MUNICIPALITY_REGISTRY[m]["name"] for m in matched_ids if m in MUNICIPALITY_REGISTRY]
        if require_municipality and not matched_ids:
            report.errors.append("No rows matched any of the 12 Camarines Norte municipalities.")
    elif require_municipality:
        report.errors.append("A municipality column is required to connect records to the Camarines Norte map.")

    # 2. Year validation (optional)
    year_col = column_mapping.get("year")
    if year_col and year_col in work.columns:
        raw_yr = work[year_col]
        parsed_yr = pd.to_numeric(raw_yr, errors="coerce")
        invalid_yr = raw_yr.notna() & (raw_yr.astype(str).str.strip() != "") & parsed_yr.isna()
        if invalid_yr.any():
            report.warnings.append(f"{int(invalid_yr.sum())} row(s) have non-numeric year values (preserved as missing).")

    # 3. Numeric variable validation (preserve blanks as NaN; never coerce to 0)
    any_valid_num = pd.Series(False, index=work.index)
    for key in numeric_keys:
        col = column_mapping[key]
        if not col or col not in work.columns:
            continue
        raw = work[col]
        is_blank = raw.isna() | (raw.astype(str).str.strip() == "")
        parsed = pd.to_numeric(raw, errors="coerce")
        is_non_numeric = (~is_blank) & parsed.isna()

        # Domain checks: price > 0, yield & costs >= 0 (farm_income may be negative)
        if key == "price":
            is_bad_domain = parsed.notna() & (parsed <= 0)
        elif key != "farm_income":
            is_bad_domain = parsed.notna() & (parsed < 0)
        else:
            is_bad_domain = pd.Series(False, index=work.index)

        invalid_mask = is_non_numeric | is_bad_domain
        missing_cnt = int(is_blank.sum())
        invalid_cnt = int(invalid_mask.sum())

        if missing_cnt > 0:
            report.missing_value_counts[col] = missing_cnt
            report.warnings.append(
                f"Column '{col}': {missing_cnt} blank/missing observation(s) preserved as missing (not replaced with zero)."
            )
        if invalid_cnt > 0:
            report.invalid_numeric_counts[col] = invalid_cnt
            report.warnings.append(
                f"Column '{col}': {invalid_cnt} invalid numeric value(s) detected and excluded from calculations."
            )

        # Store cleaned numeric column (invalid entries become NaN, original blanks remain NaN)
        cleaned_series = parsed.mask(invalid_mask, np.nan)
        work[col] = cleaned_series
        any_valid_num = any_valid_num | cleaned_series.notna()

    # Rows with zero valid numeric observations across all mapped columns are rejected
    no_data_rows = ~any_valid_num
    final_rejected = row_rejected | no_data_rows
    report.rejected_rows = int(final_rejected.sum())
    report.valid_rows = int((~final_rejected).sum())
    report.cleaned_df = work.loc[~final_rejected].copy()

    if report.valid_rows == 0 and not report.errors:
        report.errors.append("No valid numeric observations remain after validation.")

    return report


def commit_imported_dataset(
    session_state: Any,
    report: ImportValidationReport,
    column_mapping: Dict[str, Optional[str]],
    metadata: DatasetMetadata,
) -> Dict[str, Any]:
    """Commit validated historical observations to session state and connect to MapLibre & Inputs."""
    if not report.is_valid or report.cleaned_df is None:
        raise ValueError("Cannot commit an invalid import report.")

    df = report.cleaned_df
    muni_col = column_mapping.get("municipality")
    year_col = column_mapping.get("year")

    muni_tables = session_state.setdefault("muni_tables", {})
    emp_arrays = session_state.setdefault("empirical_arrays", {})
    datasets = session_state.setdefault("datasets", {})

    connected_vars: List[str] = []

    # 1. Populate empirical arrays (historical observations only)
    for var_key in ("price", "yield", "labor", "harvesting", "drying", "transportation", "other", "total_cost", "farm_income"):
        col = column_mapping.get(var_key)
        if col and col in df.columns:
            vals = pd.to_numeric(df[col], errors="coerce").dropna().to_numpy(dtype=float)
            if len(vals) > 0:
                emp_arrays[var_key] = vals
                connected_vars.append(var_key)

    # 2. Connect to MapLibre Municipality Explorer if municipality column was mapped
    if muni_col and muni_col in df.columns and report.matched_municipalities:
        if column_mapping.get("price"):
            muni_tables["price"] = {
                "df": df,
                "muni_col": muni_col,
                "val_col": column_mapping["price"],
                "year_col": year_col,
                "date_col": year_col,
                "source_file": metadata.dataset_name or metadata.filename,
                "units": metadata.measurement_units or "PHP/kg",
            }
        if column_mapping.get("yield"):
            muni_tables["yield"] = {
                "df": df,
                "muni_col": muni_col,
                "val_col": column_mapping["yield"],
                "year_col": year_col,
                "date_col": year_col,
                "source_file": metadata.dataset_name or metadata.filename,
                "units": "kg/cycle",
            }
        cost_map = {
            k: column_mapping[k]
            for k in ("labor", "harvesting", "drying", "transportation", "other", "total_cost")
            if column_mapping.get(k)
        }
        if cost_map:
            muni_tables["cost"] = {
                "df": df,
                "muni_col": muni_col,
                "cost_cols": cost_map,
                "year_col": year_col,
                "date_col": year_col,
                "source_file": metadata.dataset_name or metadata.filename,
                "units": "PHP/cycle",
            }
        session_state["muni_data_version"] = session_state.get("muni_data_version", 0) + 1

    # 3. Record dataset provenance metadata for Export & Audit trail
    record = {
        "dataset_name": metadata.dataset_name or metadata.filename,
        "source": metadata.source or "User Upload",
        "geographic_coverage": metadata.geographic_coverage or "Camarines Norte",
        "observation_period": metadata.observation_period or "Not specified",
        "measurement_units": metadata.measurement_units or "As mapped",
        "notes": metadata.notes,
        "filename": metadata.filename,
        "sheet_name": metadata.sheet_name,
        "total_rows": report.total_rows,
        "imported_rows": report.valid_rows,
        "rejected_rows": report.rejected_rows,
        "variables": connected_vars,
        "municipalities_matched": len(report.matched_municipalities),
        "data_type": "Historical Agricultural Observations",
    }
    datasets[record["dataset_name"]] = record
    session_state.setdefault("import_history", []).append(record)
    return record


def get_available_price_years(muni_tables: Dict[str, Any]) -> List[int]:
    """Return sorted descending list of observation years in the active price table."""
    if "price" in muni_tables and muni_tables["price"].get("year_col"):
        ycol = muni_tables["price"]["year_col"]
        df = muni_tables["price"]["df"]
        if ycol in df.columns:
            yrs = pd.to_numeric(df[ycol], errors="coerce").dropna().astype(int).unique()
            return sorted(yrs.tolist(), reverse=True)
    return []


def get_map_bundle(
    session_state: Any,
    map_mode: str,
    year_filter: Optional[int],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Return cached Camarines Norte GeoJSON and choropleth styling payload."""
    geojson = load_camarines_norte_geojson()
    muni_tables = session_state.get("muni_tables", {})
    sim_by_muni = session_state.get("sim_results_by_muni", {})
    data_ver = session_state.get("muni_data_version", 0)
    choro_key = (map_mode, year_filter, data_ver, len(sim_by_muni))

    if session_state.get("_choro_key") != choro_key:
        choro = compute_map_choropleth(
            map_mode,
            muni_tables=muni_tables,
            sim_results_by_muni=sim_by_muni,
            year_filter=year_filter,
        )
        if year_filter is not None and choro["legend"].get("title"):
            choro["legend"] = dict(choro["legend"], title=f"{choro['legend']['title']} ({year_filter})")
        session_state["_choro_cache"] = choro
        session_state["_choro_key"] = choro_key

    return geojson, session_state["_choro_cache"]


def get_municipality_details(
    session_state: Any,
    muni_id: str,
    year_filter: Optional[int] = None,
) -> MunicipalitySummary:
    """Retrieve cached historical and simulation summaries for a single Camarines Norte municipality."""
    muni_tables = session_state.get("muni_tables", {})
    sim_by_muni = session_state.get("sim_results_by_muni", {})
    data_ver = session_state.get("muni_data_version", 0)
    sim_obj = sim_by_muni.get(muni_id)
    sim_id = sim_obj.simulation_id if sim_obj is not None else None

    cache = session_state.setdefault("_muni_summary_cache", {})
    cache_key = (muni_id, year_filter, data_ver, sim_id)
    if cache_key not in cache:
        cache[cache_key] = get_municipality_summary(
            muni_id,
            muni_tables=muni_tables,
            sim_results_by_muni=sim_by_muni,
            year_filter=year_filter,
        )
    return cache[cache_key]


def transfer_municipality_to_config(
    session_state: Any,
    summary: MunicipalitySummary,
    cfg: SimulationConfig,
) -> List[str]:
    """Explicitly transfer ONLY available municipal observations into SimulationConfig."""
    _, populated = apply_municipality_data_to_config(summary, cfg)
    session_state["active_muni_id"] = summary.muni_id
    return populated


def summarize_exported_simulation_excel(file_bytes: bytes, filename: str) -> Optional[Dict[str, Any]]:
    """Detect and summarize a workbook created by `export_simulation_excel`.

    The parser uses the exported raw simulation worksheet as the source of truth for
    mean/std inputs. It also reads the summary worksheet for iterations and seed.
    """
    if not str(filename).lower().endswith((".xlsx", ".xls")):
        return None

    try:
        xl = pd.ExcelFile(BytesIO(file_bytes), engine="openpyxl" if str(filename).lower().endswith(".xlsx") else None)
        sheets = list(xl.sheet_names)
        if "Raw Simulation Results" not in sheets:
            return None

        raw = pd.read_excel(xl, sheet_name="Raw Simulation Results", header=3)
        if raw.empty:
            return None

        def stats_for(column: str) -> Optional[Dict[str, float]]:
            if column not in raw.columns:
                return None
            values = pd.to_numeric(raw[column], errors="coerce").dropna()
            if values.empty:
                return None
            mean = float(values.mean())
            std = float(values.std(ddof=0))
            if not np.isfinite(mean) or not np.isfinite(std):
                return None
            return {"mean": mean, "std": max(std, 0.0), "min": float(values.min()), "max": float(values.max())}

        yield_stats = stats_for("Simulated Yield")
        price_stats = stats_for("Simulated Selling Price")
        if yield_stats is None or price_stats is None:
            return None

        cost_columns = {
            "labor": "Simulated Labor Cost",
            "harvesting": "Simulated Harvesting Cost",
            "drying": "Simulated Drying Cost",
            "transportation": "Simulated Transportation Cost",
            "other": "Simulated Other Costs",
        }
        itemized = {key: stats_for(col) for key, col in cost_columns.items()}
        itemized = {key: value for key, value in itemized.items() if value is not None}

        if itemized:
            cost_mode = "itemized"
            total_stats = None
        else:
            cost_mode = "total"
            total_stats = stats_for("Total Production Cost")

        n_iterations = int(len(raw))
        seed = 42
        if "Simulation Summary" in sheets:
            summary = pd.read_excel(xl, sheet_name="Simulation Summary", header=3)
            for row in summary.iloc[:, :2].itertuples(index=False, name=None):
                if len(row) >= 2:
                    label = str(row[0]).strip()
                    if label == "Number of Iterations (N)":
                        try:
                            n_iterations = int(float(row[1]))
                        except (TypeError, ValueError):
                            pass
                    if label == "Random Seed":
                        try:
                            seed = int(float(row[1]))
                        except (TypeError, ValueError):
                            pass

        net_income_stats = stats_for("Net Income")
        return {
            "cost_mode": cost_mode,
            "n_iterations": max(1000, min(n_iterations, 1_000_000)),
            "seed": seed,
            "yield": yield_stats,
            "price": price_stats,
            "itemized": itemized,
            "total_cost": total_stats,
            "net_income": net_income_stats,
            "raw_rows": int(len(raw)),
        }
    except Exception:
        return None
