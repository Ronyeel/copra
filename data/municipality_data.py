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
DEFAULT_PRICE_WORKBOOK = Path(__file__).resolve().parent.parent / "COPRION_Municipal_Copra_Prices_2016_2025.xlsx"


@lru_cache(maxsize=1)
def load_default_municipal_price_table() -> Optional[Dict[str, Any]]:
    """Load the bundled Camarines Norte 2016-2025 municipal copra price Excel workbook if present."""
    if not DEFAULT_PRICE_WORKBOOK.exists():
        return None
    df = pd.read_excel(DEFAULT_PRICE_WORKBOOK, sheet_name="Price Records", engine="openpyxl")
    return {
        "df": df,
        "muni_col": "municipality",
        "val_col": "copra_price",
        "year_col": "year",
        "date_col": None,
        "source_file": DEFAULT_PRICE_WORKBOOK.name,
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

# Common spelling, abbreviation, and PSGC aliases -> canonical muni_id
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
    # Handle numeric PSGC stored as float (e.g., 501601000.0)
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
    costs: Dict[str, VariableStats] = field(default_factory=dict)  # only populated cost categories
    total_records: int = 0
    observation_period: str = "No data available"
    missing_variables: List[str] = field(default_factory=list)
    units_summary: Dict[str, str] = field(default_factory=dict)
    sim_loss_prob: Optional[float] = None
    sim_mean_income: Optional[float] = None
    annual_prices: Optional[pd.DataFrame] = None  # columns: year, copra_price (preserving NaNs)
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
    """Filter a DataFrame strictly to rows matching the canonical `muni_id` (caches normalized index)."""
    if df is None or df.empty or muni_col not in df.columns:
        return pd.DataFrame()
    cache_col = f"__norm_{muni_col}"
    if cache_col not in df.columns:
        df[cache_col] = df[muni_col].map(normalize_municipality_id)
    return df.loc[df[cache_col] == muni_id]


def get_municipality_summary(
    muni_id: str,
    muni_tables: Optional[Dict[str, Dict[str, Any]]] = None,
    sim_results_by_muni: Optional[Dict[str, SimulationResult]] = None,
    year_filter: Optional[int] = None,
) -> MunicipalitySummary:
    """Compute actual descriptive statistics for a single municipality from uploaded/entered records.

    Parameters
    ----------
    muni_id : str
        Canonical municipality identifier (e.g. 'basud', 'daet').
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
    cid = normalize_municipality_id(muni_id) or muni_id
    meta = MUNICIPALITY_REGISTRY.get(cid, {"name": cid.title(), "psgc": ""})
    muni_tables = muni_tables or {}
    sim_results_by_muni = sim_results_by_muni or {}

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

    # 1. Price records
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

    # 2. Yield records
    if "yield" in muni_tables:
        cfg_y = muni_tables["yield"]
        sub = extract_municipality_records(cfg_y["df"], cfg_y["muni_col"], cid)
        if not sub.empty and cfg_y["val_col"] in sub.columns:
            vals = pd.to_numeric(sub[cfg_y["val_col"]], errors="coerce")
            vals = vals[vals.notna() & (vals >= 0)].to_numpy(dtype=float)
            yield_stats = _calc_var_stats(vals, "kg/cycle")
            if yield_stats:
                total_rows += yield_stats.count
                _collect_dates(sub, cfg_y.get("date_col"))

    # 3. Production cost records (only populate cost categories actually present)
    if "cost" in muni_tables:
        cfg_c = muni_tables["cost"]
        sub = extract_municipality_records(cfg_c["df"], cfg_c["muni_col"], cid)
        if not sub.empty:
            _collect_dates(sub, cfg_c.get("date_col"))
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

    # Observation period string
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


def compute_map_choropleth(
    mode: str,
    muni_tables: Optional[Dict[str, Dict[str, Any]]] = None,
    sim_results_by_muni: Optional[Dict[str, SimulationResult]] = None,
    year_filter: Optional[int] = None,
) -> Dict[str, Any]:
    """Compute per-municipality fill colors, subtle 3D extrusion heights, and legend metadata."""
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
    low_color, high_color = "#74A57F", "#174B25"

    if mode == "Default":
        colors = {mid: DEFAULT_MUNI_COLOR for mid in MUNICIPALITY_REGISTRY}
        heights = {mid: 600 for mid in MUNICIPALITY_REGISTRY}
        labels = {mid: "Click to inspect" for mid in MUNICIPALITY_REGISTRY}
        return {
            "colors": colors,
            "heights": heights,
            "values": {mid: None for mid in MUNICIPALITY_REGISTRY},
            "tooltips": labels,
            "legend": {"title": "Camarines Norte Municipalities", "unit": "", "min": None, "max": None, "low_color": DEFAULT_MUNI_COLOR, "high_color": DEFAULT_MUNI_COLOR},
            "summaries": summaries,
        }

    for mid, s in summaries.items():
        if mode == "Copra Price":
            raw_values[mid] = s.price.mean if s.price else None
            unit = "PHP/kg"
            low_color, high_color = "#9EC09E", "#D19A1B"
        elif mode == "Copra Yield":
            raw_values[mid] = s.yield_kg.mean if s.yield_kg else None
            unit = "kg/cycle"
            low_color, high_color = "#9DC3A4", "#174B25"
        elif mode == "Production Cost":
            if "total_cost" in s.costs:
                raw_values[mid] = s.costs["total_cost"].mean
            elif s.costs:
                raw_values[mid] = float(sum(v.mean for v in s.costs.values()))
            else:
                raw_values[mid] = None
            unit = "PHP/cycle"
            low_color, high_color = "#E5D3B3", "#B84A42"
        elif mode == "Income Risk":
            raw_values[mid] = (s.sim_loss_prob * 100.0) if s.sim_loss_prob is not None else None
            unit = "% Loss Risk"
            low_color, high_color = "#467B4D", "#B84A42"
        else:
            raw_values[mid] = None

    valid_vals = [v for v in raw_values.values() if v is not None]
    v_min = min(valid_vals) if valid_vals else None
    v_max = max(valid_vals) if valid_vals else None

    colors: Dict[str, str] = {}
    heights: Dict[str, int] = {}
    tooltips: Dict[str, str] = {}

    for mid, val in raw_values.items():
        if val is None or v_min is None or v_max is None:
            colors[mid] = NO_DATA_COLOR
            heights[mid] = 250
            tooltips[mid] = "No data available"
        else:
            t = 0.5 if v_max == v_min else (val - v_min) / (v_max - v_min)
            colors[mid] = _interpolate_hex(low_color, high_color, t)
            heights[mid] = int(round(500 + t * 1800))  # Subtle, restrained 3D relief
            if unit == "% Loss Risk":
                tooltips[mid] = f"{val:.1f}% loss risk"
            elif "PHP" in unit:
                tooltips[mid] = f"₱{val:,.2f} ({unit})"
            else:
                tooltips[mid] = f"{val:,.1f} {unit}"

    return {
        "colors": colors,
        "heights": heights,
        "values": raw_values,
        "tooltips": tooltips,
        "legend": {
            "title": mode,
            "unit": unit,
            "min": v_min,
            "max": v_max,
            "low_color": low_color,
            "high_color": high_color,
        },
        "summaries": summaries,
    }


def apply_municipality_data_to_config(
    summary: MunicipalitySummary,
    config: SimulationConfig,
) -> Tuple[SimulationConfig, List[str]]:
    """Transfer ONLY available municipality variables to `config` without running the simulation.

    Returns (updated_config, list_of_populated_fields).
    """
    populated: List[str] = []
    config.farm.location = f"{summary.name}, Camarines Norte"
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
                params={"data": p.values.tolist()},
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
