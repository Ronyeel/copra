"""Municipality-level data normalization, filtering, statistics, choropleth styling, and simulation transfer.

Connects authentic Camarines Norte GeoJSON features to the Python agricultural data layer.
Never fabricates missing municipality statistics and never presents provincial aggregates
as municipality-level values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import json
import re
import numpy as np
import pandas as pd

from core.distributions import DistributionSpec
from core.simulation import SimulationConfig, SimulationResult

GEOJSON_PATH = Path(__file__).resolve().parent / "camarines_norte_municipalities.geojson"
DEFAULT_PRICE_WORKBOOK = Path(__file__).resolve().parent.parent / "Municipal_Copra_Prices_2016_2025.xlsx"

@lru_cache(maxsize=1)
def load_default_municipal_price_table() -> Optional[Dict[str, Any]]:
    """Load the selected 120-value wide sheet from the bundled PCA workbook."""
    if not DEFAULT_PRICE_WORKBOOK.exists():
        return None
    wide = pd.read_excel(DEFAULT_PRICE_WORKBOOK, sheet_name="Municipality Prices", engine="openpyxl")
    municipality_col = next((c for c in wide.columns if str(c).strip().lower() == "municipality"), None)
    if municipality_col is None:
        raise ValueError("Municipality Prices sheet must contain a Municipality column")
    year_cols = [c for c in wide.columns if str(c).strip().isdigit()]
    if not year_cols:
        raise ValueError("Municipality Prices sheet must contain year columns")
    df = wide.melt(id_vars=[municipality_col], value_vars=year_cols,
                   var_name="year", value_name="copra_price")
    df = df.rename(columns={municipality_col: "municipality"})
    df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
    df["copra_price"] = pd.to_numeric(df["copra_price"], errors="coerce")
    return {
        "df": df,
        "muni_col": "municipality",
        "val_col": "copra_price",
        "year_col": "year",
        "date_col": None,
        "source_file": DEFAULT_PRICE_WORKBOOK.name,
        "source_sheet": "Municipality Prices",
    }

MUNICIPALITY_REGISTRY: Dict[str, Dict[str, str]] = {
    "basud": {"name": "Basud", "psgc": "0501601000"},
    "capalonga": {"name": "Capalonga", "psgc": "0501602000"},
    "daet": {"name": "Daet", "psgc": "0501603000"},
    "jose_panganiban": {"name": "Jose Panganiban", "psgc": "0501605000"},
    "labo": {"name": "Labo", "psgc": "0501606000"},
    "mercedes": {"name": "Mercedes", "psgc": "0501607000"},
    "paracale": {"name": "Paracale", "psgc": "0501608000"},
    "san_lorenzo_ruiz": {"name": "San Lorenzo Ruiz", "psgc": "0501604000"},
    "san_vicente": {"name": "San Vicente", "psgc": "0501609000"},
    "santa_elena": {"name": "Santa Elena", "psgc": "0501610000"},
    "talisay": {"name": "Talisay", "psgc": "0501611000"},
    "vinzons": {"name": "Vinzons", "psgc": "0501612000"},
}

_ALIASES: Dict[str, str] = {
    "basud": "basud",
    "capalonga": "capalonga",
    "daet": "daet",
    "jose panganiban": "jose_panganiban",
    "jose_panganiban": "jose_panganiban",
    "j panganiban": "jose_panganiban",
    "j. panganiban": "jose_panganiban",
    "labo": "labo",
    "mercedes": "mercedes",
    "paracale": "paracale",
    "san lorenzo ruiz": "san_lorenzo_ruiz",
    "san_lorenzo_ruiz": "san_lorenzo_ruiz",
    "san lorenzo": "san_lorenzo_ruiz",
    "slr": "san_lorenzo_ruiz",
    "san vicente": "san_vicente",
    "san_vicente": "san_vicente",
    "santa elena": "santa_elena",
    "santa_elena": "santa_elena",
    "sta elena": "santa_elena",
    "sta. elena": "santa_elena",
    "talisay": "talisay",
    "vinzons": "vinzons",
}
for _mid, _meta in MUNICIPALITY_REGISTRY.items():
    _ALIASES[_meta["psgc"]] = _mid
    _ALIASES[_meta["psgc"].lstrip("0")] = _mid

def normalize_municipality_id(raw_value: Any) -> Optional[str]:
    """Normalize municipality names, abbreviations, or PSGC codes to a canonical muni_id.

    Returns None for provincial-level labels (e.g., 'Camarines Norte') or unrecognized locations,
    ensuring provincial aggregates are never misattributed to an individual municipality.
    """
    if raw_value is None or (isinstance(raw_value, float) and np.isnan(raw_value)):
        return None
    text = str(raw_value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(\.0+)?", text):
        digits = text.split(".")[0].zfill(10)
        return _ALIASES.get(digits)
    cleaned = re.sub(r"\s+", " ", text.lower()).strip()
    cleaned = re.sub(r",?\s*camarines norte$", "", cleaned).strip()
    cleaned = re.sub(r"^municipality of\s+", "", cleaned).strip()
    if cleaned in _ALIASES:
        return _ALIASES[cleaned]
    slug = re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")
    return _ALIASES.get(slug)

def normalize_location_key(raw_value: Any) -> Optional[str]:
    """Normalize any imported place label, retaining support for non-Camarines Norte locations."""
    if raw_value is None or pd.isna(raw_value):
        return None
    text = re.sub(r"\s+", " ", str(raw_value)).strip()
    if not text:
        return None
    return normalize_municipality_id(text) or re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or None

@lru_cache(maxsize=1)
def load_camarines_norte_geojson() -> Dict[str, Any]:
    """Load the authentic Camarines Norte 12-municipality GeoJSON FeatureCollection once."""
    with open(GEOJSON_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

@dataclass
class VariableStats:
    """Descriptive statistics computed from actual observations for one municipality variable."""

    count: int
    mean: float
    min_val: float
    max_val: float
    median: float
    std: float
    values: np.ndarray
    unit: str

@dataclass
class MunicipalitySummary:
    """Complete agricultural data summary for a single Camarines Norte municipality."""

    muni_id: str
    name: str
    psgc: str
    price: Optional[VariableStats] = None
    yield_kg: Optional[VariableStats] = None
    costs: Dict[str, VariableStats] = field(default_factory=dict)
    total_records: int = 0
    observation_period: str = "No data available"
    missing_variables: List[str] = field(default_factory=list)
    units_summary: Dict[str, str] = field(default_factory=dict)
    sim_loss_prob: Optional[float] = None
    sim_mean_income: Optional[float] = None
    annual_prices: Optional[pd.DataFrame] = None
    missing_years: List[int] = field(default_factory=list)

    @property
    def has_any_data(self) -> bool:
        return self.price is not None or self.yield_kg is not None or len(self.costs) > 0

def _calc_var_stats(values: np.ndarray, unit: str) -> Optional[VariableStats]:
    arr = np.asarray(values, dtype=float)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return None
    return VariableStats(
        count=int(arr.size),
        mean=float(np.mean(arr)),
        min_val=float(np.min(arr)),
        max_val=float(np.max(arr)),
        median=float(np.median(arr)),
        std=float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0,
        values=arr,
        unit=unit,
    )

def extract_municipality_records(
    df: pd.DataFrame,
    muni_col: str,
    muni_id: str,
) -> pd.DataFrame:
    """Filter a DataFrame to one normalized imported location (caches its normalized index)."""
    if df is None or df.empty or muni_col not in df.columns:
        return pd.DataFrame()
    cache_col = f"__norm_{muni_col}"
    if cache_col not in df.columns:
        df[cache_col] = df[muni_col].map(normalize_location_key)
    return df.loc[df[cache_col] == muni_id]

def get_municipality_summary(
    muni_id: str,
    muni_tables: Optional[Dict[str, Dict[str, Any]]] = None,
    sim_results_by_muni: Optional[Dict[str, SimulationResult]] = None,
    year_filter: Optional[int] = None,
) -> MunicipalitySummary:
    """Compute descriptive statistics for one location from uploaded/entered records.

    Parameters
    ----------
    muni_id : str
        Canonical or normalized location identifier (e.g. 'daet', 'naga_camarines_sur').
    muni_tables : dict, optional
        Dictionary of municipality-tagged tables stored in session state.
        Format:
            {
                "price": {"df": DataFrame, "muni_col": str, "val_col": str, "date_col": Optional[str]},
                "yield": {"df": DataFrame, "muni_col": str, "val_col": str, "date_col": Optional[str]},
                "cost":  {"df": DataFrame, "muni_col": str, "cost_cols": Dict[str, str], "date_col": Optional[str]},
            }
    sim_results_by_muni : dict, optional
        Municipality-specific SimulationResults keyed by canonical `muni_id`.
    """
    cid = normalize_location_key(muni_id) or str(muni_id)
    meta = MUNICIPALITY_REGISTRY.get(cid, {"name": str(muni_id).replace("_", " ").title(), "psgc": ""})
    muni_tables = muni_tables or {}
    sim_results_by_muni = sim_results_by_muni or {}

    for table in muni_tables.values():
        mcol = table.get("muni_col")
        df = table.get("df")
        if mcol and isinstance(df, pd.DataFrame) and mcol in df.columns:
            matches = df.loc[df[mcol].map(normalize_location_key) == cid, mcol].dropna()
            if not matches.empty:
                meta = {"name": str(matches.iloc[0]).strip(), "psgc": ""}
                break

    price_stats: Optional[VariableStats] = None
    yield_stats: Optional[VariableStats] = None
    costs_dict: Dict[str, VariableStats] = {}
    dates_found: List[pd.Timestamp] = []
    years_found: List[int] = []
    annual_prices_df: Optional[pd.DataFrame] = None
    missing_years: List[int] = []
    total_rows = 0

    def _collect_dates(sub_df: pd.DataFrame, dcol: Optional[str], ycol: Optional[str] = None) -> None:
        if ycol and ycol in sub_df.columns:
            yrs = pd.to_numeric(sub_df[ycol], errors="coerce").dropna().astype(int).tolist()
            years_found.extend(yrs)
        if dcol and dcol in sub_df.columns:
            parsed = pd.to_datetime(sub_df[dcol], errors="coerce").dropna()
            dates_found.extend(parsed.tolist())

    if "price" in muni_tables:
        cfg_p = muni_tables["price"]
        sub_all = extract_municipality_records(cfg_p["df"], cfg_p["muni_col"], cid)
        ycol = cfg_p.get("year_col")
        if not sub_all.empty and cfg_p["val_col"] in sub_all.columns:
            if ycol and ycol in sub_all.columns:
                ap = sub_all[[ycol, cfg_p["val_col"]]].copy()
                ap[ycol] = pd.to_numeric(ap[ycol], errors="coerce")
                ap[cfg_p["val_col"]] = pd.to_numeric(ap[cfg_p["val_col"]], errors="coerce")
                ap = ap.dropna(subset=[ycol]).sort_values(ycol)
                ap[ycol] = ap[ycol].astype(int)
                annual_prices_df = ap.rename(columns={ycol: "year", cfg_p["val_col"]: "copra_price"}).reset_index(drop=True)
                missing_years = annual_prices_df.loc[annual_prices_df["copra_price"].isna(), "year"].tolist()

            sub = sub_all
            if year_filter is not None and ycol and ycol in sub_all.columns:
                sub = sub_all[pd.to_numeric(sub_all[ycol], errors="coerce") == int(year_filter)]

            vals = pd.to_numeric(sub[cfg_p["val_col"]], errors="coerce")
            vals = vals[vals.notna() & (vals > 0)].to_numpy(dtype=float)
            price_stats = _calc_var_stats(vals, "PHP/kg")
            if price_stats:
                total_rows += price_stats.count
                _collect_dates(sub, cfg_p.get("date_col"), ycol)

    if "yield" in muni_tables:
        cfg_y = muni_tables["yield"]
        sub = extract_municipality_records(cfg_y["df"], cfg_y["muni_col"], cid)
        ycol_y = cfg_y.get("year_col")
        if year_filter is not None and ycol_y and ycol_y in sub.columns:
            sub = sub[pd.to_numeric(sub[ycol_y], errors="coerce") == int(year_filter)]
        if not sub.empty and cfg_y["val_col"] in sub.columns:
            vals = pd.to_numeric(sub[cfg_y["val_col"]], errors="coerce")
            vals = vals[vals.notna() & (vals >= 0)].to_numpy(dtype=float)
            yield_stats = _calc_var_stats(vals, "kg/cycle")
            if yield_stats:
                total_rows += yield_stats.count
                _collect_dates(sub, cfg_y.get("date_col"), ycol_y)

    if "cost" in muni_tables:
        cfg_c = muni_tables["cost"]
        sub = extract_municipality_records(cfg_c["df"], cfg_c["muni_col"], cid)
        ycol_c = cfg_c.get("year_col")
        if year_filter is not None and ycol_c and ycol_c in sub.columns:
            sub = sub[pd.to_numeric(sub[ycol_c], errors="coerce") == int(year_filter)]
        if not sub.empty:
            _collect_dates(sub, cfg_c.get("date_col"), ycol_c)
            cost_cols: Dict[str, str] = cfg_c.get("cost_cols", {})
            max_cost_rows = 0
            for cat_key, col_name in cost_cols.items():
                if col_name and col_name in sub.columns:
                    vals = pd.to_numeric(sub[col_name], errors="coerce")
                    vals = vals[vals.notna() & (vals >= 0)].to_numpy(dtype=float)
                    st_c = _calc_var_stats(vals, "PHP/cycle")
                    if st_c:
                        costs_dict[cat_key] = st_c
                        max_cost_rows = max(max_cost_rows, st_c.count)
            total_rows += max_cost_rows

    if years_found:
        y_min, y_max = min(years_found), max(years_found)
        obs_period = f"{y_min}" if y_min == y_max else f"{y_min}–{y_max}"
    elif dates_found:
        d_min, d_max = min(dates_found), max(dates_found)
        obs_period = f"{d_min.strftime('%Y-%m-%d')} to {d_max.strftime('%Y-%m-%d')}"
    elif total_rows > 0:
        obs_period = "Not specified in uploaded records"
    else:
        obs_period = "No data available"

    missing_vars = []
    if price_stats is None:
        missing_vars.append("Copra Price (PHP/kg)")
    if yield_stats is None:
        missing_vars.append("Copra Yield (kg/cycle)")
    if not costs_dict:
        missing_vars.append("Production Costs (PHP/cycle)")

    units_summary = {}
    if price_stats:
        units_summary["Copra Price"] = "PHP/kg"
    if yield_stats:
        units_summary["Copra Yield"] = "kg/cycle"
    if costs_dict:
        units_summary["Production Costs"] = "PHP/cycle"

    sim_loss_prob = None
    sim_mean_income = None
    if cid in sim_results_by_muni:
        sres = sim_results_by_muni[cid]
        sim_loss_prob = sres.stats.prob_loss
        sim_mean_income = sres.stats.mean

    return MunicipalitySummary(
        muni_id=cid,
        name=meta["name"],
        psgc=meta["psgc"],
        price=price_stats,
        yield_kg=yield_stats,
        costs=costs_dict,
        total_records=total_rows,
        observation_period=obs_period,
        missing_variables=missing_vars,
        units_summary=units_summary,
        sim_loss_prob=sim_loss_prob,
        sim_mean_income=sim_mean_income,
        annual_prices=annual_prices_df,
        missing_years=missing_years,
    )

def _interpolate_hex(c1: str, c2: str, t: float) -> str:
    """Linearly interpolate between two hex colors for t in [0, 1]."""
    t = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = int(round(r1 + (r2 - r1) * t))
    g = int(round(g1 + (g2 - g1) * t))
    b = int(round(b1 + (b2 - b1) * t))
    return f"#{r:02X}{g:02X}{b:02X}"

NO_DATA_COLOR = "#C8C4B8"
DEFAULT_MUNI_COLOR = "#2B5B38"

TIER_GREEN = "#1F6E43"
TIER_AMBER = "#D89B28"
TIER_RED = "#C0564B"

def _format_map_val(val: float, unit: str) -> str:
    if unit == "% Loss Risk":
        return f"{val:.1f}%"
    if "PHP" in unit:
        return f"₱{val:,.2f}"
    return f"{val:,.1f} {unit}".strip()

def compute_map_choropleth(
    mode: str,
    muni_tables: Optional[Dict[str, Dict[str, Any]]] = None,
    sim_results_by_muni: Optional[Dict[str, SimulationResult]] = None,
    year_filter: Optional[int] = None,
) -> Dict[str, Any]:
    """Compute per-municipality Low/Medium/High tier colors, 3D heights, ranks, and legend metadata."""
    summaries = {
        mid: get_municipality_summary(
            mid,
            muni_tables=muni_tables,
            sim_results_by_muni=sim_results_by_muni,
            year_filter=year_filter,
        )
        for mid in MUNICIPALITY_REGISTRY
    }

    raw_values: Dict[str, Optional[float]] = {}
    unit = ""
    higher_is_better = True
    low_color, mid_color, high_color = TIER_RED, TIER_AMBER, TIER_GREEN

    if mode == "Default":
        colors = {mid: DEFAULT_MUNI_COLOR for mid in MUNICIPALITY_REGISTRY}
        heights = {mid: 600 for mid in MUNICIPALITY_REGISTRY}
        labels = {mid: "Click to inspect" for mid in MUNICIPALITY_REGISTRY}
        return {
            "colors": colors,
            "heights": heights,
            "values": {mid: None for mid in MUNICIPALITY_REGISTRY},
            "tiers": {mid: None for mid in MUNICIPALITY_REGISTRY},
            "ranks": {mid: None for mid in MUNICIPALITY_REGISTRY},
            "tooltips": labels,
            "provincial_stats": {
                "count": 0,
                "total": len(MUNICIPALITY_REGISTRY),
                "mean": None,
                "min": None,
                "max": None,
                "highest_name": None,
                "lowest_name": None,
                "unit": "",
            },
            "legend": {
                "title": "Camarines Norte Municipalities",
                "unit": "",
                "min": None,
                "max": None,
                "low_color": DEFAULT_MUNI_COLOR,
                "high_color": DEFAULT_MUNI_COLOR,
                "tiers": [],
            },
            "summaries": summaries,
        }

    for mid, s in summaries.items():
        if mode == "Copra Price":
            raw_values[mid] = s.price.mean if s.price else None
            unit = "PHP/kg"
            higher_is_better = True
        elif mode == "Copra Yield":
            raw_values[mid] = s.yield_kg.mean if s.yield_kg else None
            unit = "kg/cycle"
            higher_is_better = True
        elif mode == "Production Cost":
            if "total_cost" in s.costs:
                raw_values[mid] = s.costs["total_cost"].mean
            elif s.costs:
                raw_values[mid] = float(sum(v.mean for v in s.costs.values()))
            else:
                raw_values[mid] = None
            unit = "PHP/cycle"
            higher_is_better = False
        elif mode == "Income Risk":
            raw_values[mid] = (s.sim_loss_prob * 100.0) if s.sim_loss_prob is not None else None
            unit = "% Loss Risk"
            higher_is_better = False
        else:
            raw_values[mid] = None

    if higher_is_better:
        low_color, mid_color, high_color = TIER_RED, TIER_AMBER, TIER_GREEN
    else:
        low_color, mid_color, high_color = TIER_GREEN, TIER_AMBER, TIER_RED

    valid_items = [(mid, v) for mid, v in raw_values.items() if v is not None]
    valid_vals = [v for _, v in valid_items]
    v_min = min(valid_vals) if valid_vals else None
    v_max = max(valid_vals) if valid_vals else None
    v_mean = float(np.mean(valid_vals)) if valid_vals else None

    q33 = float(np.percentile(valid_vals, 33.333)) if len(valid_vals) >= 3 else (v_min if v_min is not None else None)
    q67 = float(np.percentile(valid_vals, 66.667)) if len(valid_vals) >= 3 else (v_max if v_max is not None else None)

    sorted_desc = sorted(valid_items, key=lambda kv: kv[1], reverse=True)
    ranks: Dict[str, Optional[int]] = {mid: None for mid in MUNICIPALITY_REGISTRY}
    for idx_r, (mid, _) in enumerate(sorted_desc, start=1):
        ranks[mid] = idx_r

    highest_name = summaries[sorted_desc[0][0]].name if sorted_desc else None
    lowest_name = summaries[sorted_desc[-1][0]].name if sorted_desc else None

    colors: Dict[str, str] = {}
    heights: Dict[str, int] = {}
    tooltips: Dict[str, str] = {}
    tiers: Dict[str, Optional[str]] = {}
    tier_buckets: Dict[str, List[float]] = {"High": [], "Medium": [], "Low": []}

    for mid, val in raw_values.items():
        if val is None or v_min is None or v_max is None:
            colors[mid] = NO_DATA_COLOR
            heights[mid] = 250
            tooltips[mid] = "No data available"
            tiers[mid] = None
        else:
            t = 0.5 if v_max == v_min else (val - v_min) / (v_max - v_min)
            if v_max == v_min or len(valid_vals) < 3:
                tier_label = "Medium"
                color_hex = mid_color
                h_val = 1150
            elif val >= q67:
                tier_label = "High"
                color_hex = high_color
                h_val = int(round(1550 + t * 750))
            elif val <= q33:
                tier_label = "Low"
                color_hex = low_color
                h_val = int(round(480 + t * 420))
            else:
                tier_label = "Medium"
                color_hex = mid_color
                h_val = int(round(920 + t * 550))

            tiers[mid] = tier_label
            tier_buckets[tier_label].append(val)
            colors[mid] = color_hex
            heights[mid] = h_val

            val_str = _format_map_val(val, unit)
            if unit == "% Loss Risk":
                tooltips[mid] = f"{val_str} loss risk · {tier_label}"
            elif "PHP" in unit:
                tooltips[mid] = f"{val_str} ({unit}) · {tier_label}"
            else:
                tooltips[mid] = f"{val_str} · {tier_label}"

    legend_tiers = []
    if valid_vals:
        for label, col in [("High", high_color), ("Medium", mid_color), ("Low", low_color)]:
            vals_in = tier_buckets[label]
            if vals_in:
                b_min, b_max = min(vals_in), max(vals_in)
                range_txt = (
                    _format_map_val(b_min, unit)
                    if abs(b_max - b_min) < 1e-6
                    else f"{_format_map_val(b_min, unit)} – {_format_map_val(b_max, unit)}"
                )
                legend_tiers.append(
                    {
                        "label": label,
                        "color": col,
                        "range": range_txt,
                        "count": len(vals_in),
                    }
                )

    return {
        "colors": colors,
        "heights": heights,
        "values": raw_values,
        "tiers": tiers,
        "ranks": ranks,
        "tooltips": tooltips,
        "provincial_stats": {
            "count": len(valid_vals),
            "total": len(MUNICIPALITY_REGISTRY),
            "mean": v_mean,
            "min": v_min,
            "max": v_max,
            "highest_name": highest_name,
            "lowest_name": lowest_name,
            "unit": unit,
        },
        "legend": {
            "title": mode,
            "unit": unit,
            "min": v_min,
            "max": v_max,
            "low_color": low_color,
            "mid_color": mid_color,
            "high_color": high_color,
            "higher_is_better": higher_is_better,
            "tiers": legend_tiers,
        },
        "summaries": summaries,
    }

def apply_municipality_data_to_config(
    summary: MunicipalitySummary,
    config: SimulationConfig,
) -> Tuple[SimulationConfig, List[str]]:
    """Transfer only variables available for the selected imported location to config.

    Returns (updated_config, list_of_populated_fields).
    """
    populated: List[str] = []
    config.farm.location = summary.name
    config.farm.farm_id = f"Reference Farm — {summary.name}"

    if summary.yield_kg is not None:
        y = summary.yield_kg
        if y.count >= 5:
            config.yield_dist = DistributionSpec(
                variable_name="Marketable Copra Yield (kg/cycle)",
                dist_type="empirical",
                params={"data": y.values.tolist()},
                basis="historical",
                notes=f"{summary.name} observed yield (n={y.count}).",
                enforce_positive=False,
                unit="kg",
                source=f"{summary.name} Dataset",
            )
        else:
            config.yield_dist = DistributionSpec(
                variable_name="Marketable Copra Yield (kg/cycle)",
                dist_type="triangular",
                params={"min": y.min_val, "mode": y.median, "max": y.max_val},
                basis="historical",
                notes=f"{summary.name} yield range (n={y.count}).",
                enforce_positive=False,
                unit="kg",
                source=f"{summary.name} Dataset",
            )
        populated.append(f"Copra Yield (n={y.count}, mean={y.mean:,.1f} kg)")

    if summary.price is not None:
        p = summary.price
        if p.count >= 5:
            config.price_dist = DistributionSpec(
                variable_name="Farmgate Selling Price (PHP/kg)",
                dist_type="empirical",
                params={"data": p.values.tolist(), "pool": f"muni:{summary.muni_id}"},
                basis="historical",
                notes=f"{summary.name} observed price (n={p.count}).",
                enforce_positive=True,
                unit="PHP/kg",
                source=f"{summary.name} Dataset",
            )
        elif p.count == 1 or p.min_val == p.max_val:
            config.price_dist = DistributionSpec(
                variable_name="Farmgate Selling Price (PHP/kg)",
                dist_type="fixed",
                params={"value": p.mean},
                basis="historical",
                notes=f"{summary.name} observed price (n={p.count}).",
                enforce_positive=True,
                unit="PHP/kg",
                source=f"{summary.name} Dataset",
            )
        else:
            config.price_dist = DistributionSpec(
                variable_name="Farmgate Selling Price (PHP/kg)",
                dist_type="triangular",
                params={"min": p.min_val, "mode": p.median, "max": p.max_val},
                basis="historical",
                notes=f"{summary.name} price range (n={p.count}).",
                enforce_positive=True,
                unit="PHP/kg",
                source=f"{summary.name} Dataset",
            )
        populated.append(f"Farmgate Price (n={p.count}, mean=₱{p.mean:,.2f}/kg)")

    if summary.costs:
        comp_keys = ["labor", "harvesting", "drying", "transportation", "other"]
        has_components = any(k in summary.costs for k in comp_keys)
        if has_components:
            config.cost_mode = "itemized"
            attr_map = {
                "labor": ("labor_dist", "Labor Cost"),
                "harvesting": ("harvesting_dist", "Harvesting Cost"),
                "drying": ("drying_dist", "Drying Cost"),
                "transportation": ("transportation_dist", "Transportation Cost"),
                "other": ("other_dist", "Other Production Costs"),
            }
            for k in comp_keys:
                if k in summary.costs:
                    c_st = summary.costs[k]
                    attr, label = attr_map[k]
                    spec = (
                        DistributionSpec(label, "empirical", {"data": c_st.values.tolist()}, basis="historical", unit="PHP/cycle", source=f"{summary.name} Dataset")
                        if c_st.count >= 5
                        else DistributionSpec(label, "triangular", {"min": c_st.min_val, "mode": c_st.median, "max": c_st.max_val}, basis="historical", unit="PHP/cycle", source=f"{summary.name} Dataset")
                    )
                    setattr(config, attr, spec)
                    populated.append(f"{label} (n={c_st.count}, mean=₱{c_st.mean:,.2f})")
        elif "total_cost" in summary.costs:
            c_st = summary.costs["total_cost"]
            config.cost_mode = "total"
            config.total_cost_dist = (
                DistributionSpec("Total Production Cost", "empirical", {"data": c_st.values.tolist()}, basis="historical", unit="PHP/cycle", source=f"{summary.name} Dataset")
                if c_st.count >= 5
                else DistributionSpec("Total Production Cost", "triangular", {"min": c_st.min_val, "mode": c_st.median, "max": c_st.max_val}, basis="historical", unit="PHP/cycle", source=f"{summary.name} Dataset")
            )
            populated.append(f"Total Production Cost (n={c_st.count}, mean=₱{c_st.mean:,.2f})")

    return config, populated

def get_price_pool(
    muni_tables: Optional[Dict[str, Dict[str, Any]]],
    pool_key: str = "all",
) -> Tuple[np.ndarray, str, str]:
    """Extract an empirical price array, human-readable label, and source label for a requested pool."""
    muni_tables = muni_tables or {}
    cfg_p = muni_tables.get("price")
    if not cfg_p:
        return np.array([], dtype=float), "Unavailable", "No dataset loaded"

    df = cfg_p["df"].copy()
    val_col = cfg_p["val_col"]
    muni_col = cfg_p["muni_col"]
    year_col = cfg_p.get("year_col")
    source_file = cfg_p.get("source_file", "Municipal Price Dataset")

    df[val_col] = pd.to_numeric(df[val_col], errors="coerce")
    df = df[df[val_col].notna() & (df[val_col] > 0)]

    key = str(pool_key or "all").strip()
    label = "Full Municipal Pool (All Available Years)"
    if key == "recent_2021_2025" and year_col and year_col in df.columns:
        yrs = pd.to_numeric(df[year_col], errors="coerce")
        df = df[yrs >= 2021]
        label = "Recent Window (2021–2025)"
    elif key == "pre_2025" and year_col and year_col in df.columns:
        yrs = pd.to_numeric(df[year_col], errors="coerce")
        df = df[yrs <= 2024]
        label = "Pre-2025 Window (2016–2024)"
    elif key == "excl_sv_2021" and year_col and year_col in df.columns and muni_col in df.columns:
        yrs = pd.to_numeric(df[year_col], errors="coerce")
        is_sv21 = df[muni_col].map(normalize_municipality_id).eq("san_vicente") & yrs.eq(2021)
        df = df[~is_sv21]
        label = "Excluding San Vicente 2021 Outlier"
    elif key.startswith(("muni:", "location:")) and muni_col in df.columns:
        m_id = normalize_location_key(key.split(":", 1)[1]) or key.split(":", 1)[1]
        df = extract_municipality_records(df, muni_col, m_id)
        m_name = MUNICIPALITY_REGISTRY.get(m_id, {}).get("name", str(key.split(":", 1)[1]).replace("_", " ").title())
        label = f"{m_name} Observed Prices"

    arr = df[val_col].to_numpy(dtype=float)
    return arr, label, source_file
