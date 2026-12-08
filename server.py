"""Lightweight Python ASGI Web Server for Copra Income Risk Simulator (localhost:3000).

Uses Starlette + Uvicorn (pure Python backend) directly connected to core/, data/, and exports/.
Run with:
    python server.py
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
import base64
import asyncio
import math
import json
import os
import numpy as np
import pandas as pd
from scipy.stats import gaussian_kde
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
import uvicorn

from core.convergence import run_convergence_analysis
from core.distributions import DistributionSpec, fit_candidate_distributions
from core.scenarios import (
    default_scenarios,
    run_pool_sensitivity,
    run_scenario_analysis,
    run_yield_cost_benchmarks,
)
from core.sensitivity import (
    compute_correlation_analysis,
    compute_tornado_data,
    run_combined_sensitivity,
    run_oat_sensitivity,
)
from core.simulation import (
    SimulationConfig,
    SimulationResult,
    run_monte_carlo_simulation,
    validate_simulation_config,
)
from core.validation import (
    run_computational_verification,
    run_empirical_validation,
    run_input_validation_checks,
    run_mathematical_verification,
)
from data.municipality_data import (
    MUNICIPALITY_REGISTRY,
    apply_municipality_data_to_config,
    compute_map_choropleth,
    get_municipality_summary,
    get_price_pool,
    load_camarines_norte_geojson,
    load_default_municipal_price_table,
    normalize_municipality_id,
)
from exports.csv_exporter import export_raw_csv, export_statistics_csv
from exports.excel_exporter import export_simulation_excel
from exports.pdf_exporter import generate_pdf_report
from services.data_service import (
    DatasetMetadata,
    auto_detect_column,
    commit_imported_dataset,
    detect_and_unpivot_wide_year_matrix,
    inspect_uploaded_file,
    parse_uploaded_file,
    validate_agricultural_import,
)
from utils.formatting import format_php

ROOT_DIR = Path(__file__).resolve().parent
WEB_DIR = ROOT_DIR / "web"
MANUAL_PRICE_FILE = ROOT_DIR / "data" / "farmgate_price_records.json"

@dataclass
class AppState:
    config: SimulationConfig = field(default_factory=SimulationConfig)
    sim_result: Optional[SimulationResult] = None
    sim_fingerprint: Optional[str] = None
    chart_payload_cache: Optional[Dict[str, Any]] = None
    chart_cache_fp: Optional[str] = None
    scenario_df: Optional[pd.DataFrame] = None
    oat_df: Optional[pd.DataFrame] = None
    tornado_df: Optional[pd.DataFrame] = None
    corr_df: Optional[pd.DataFrame] = None
    convergence: Any = None
    muni_tables: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    sim_results_by_muni: Dict[str, SimulationResult] = field(default_factory=dict)
    datasets: Dict[str, Any] = field(default_factory=dict)
    empirical_arrays: Dict[str, np.ndarray] = field(default_factory=dict)
    fit_cache: Dict[str, Any] = field(default_factory=dict)
    muni_data_version: int = 0
    selected_muni: str = "daet"

    def ensure_default_prices(self) -> None:
        if "price" not in self.muni_tables:
            tbl = load_default_municipal_price_table()
            if tbl is not None:
                self.muni_tables["price"] = tbl
        if MANUAL_PRICE_FILE.exists():
            try:
                records = json.loads(MANUAL_PRICE_FILE.read_text(encoding="utf-8"))
                df = pd.DataFrame(records, columns=["municipality", "year", "copra_price", "source"])
                df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
                df["copra_price"] = pd.to_numeric(df["copra_price"], errors="coerce")
                if not df.empty:
                    self.muni_tables["price"] = {
                        "df": df, "muni_col": "municipality", "val_col": "copra_price",
                        "year_col": "year", "date_col": "year", "source_file": "Saved Farmgate Price Records",
                        "units": "PHP/kg",
                    }
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                # Keep the bundled/imported source active if the local edit file is unreadable.
                pass

STATE = AppState()
STATE.ensure_default_prices()

def _clean_json(obj: Any) -> Any:
    """Convert NumPy/NaN values into strict JSON-safe Python primitives."""
    if isinstance(obj, dict):
        return {str(k): _clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean_json(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        val = float(obj)
        return None if (math.isnan(val) or math.isinf(val)) else val
    if isinstance(obj, np.ndarray):
        return _clean_json(obj.tolist())
    return obj

def _parse_dist_spec(
    raw: Dict[str, Any],
    var_name: str,
    unit: str,
    enforce_positive: bool = False,
) -> DistributionSpec:
    dtype = str(raw.get("dist_type", "triangular")).lower()
    params = dict(raw.get("params", {}))
    basis = "assumption"
    source = "User Configuration"

    if dtype == "empirical":
        pool_key = params.get("pool")
        if pool_key and str(pool_key) != "custom" and enforce_positive:
            arr, pool_label, src_file = get_price_pool(STATE.muni_tables, str(pool_key))
            if arr.size == 0:
                raise ValueError(f"No valid observations found for empirical price pool '{pool_key}'.")
            params = {"data": arr.tolist(), "pool": str(pool_key)}
            basis = "historical"
            source = f"{pool_label} ({src_file})"
        elif "data" in params and isinstance(params["data"], (list, tuple)):
            params["data"] = [float(x) for x in params["data"]]
            basis = "historical"
        else:
            raise ValueError(f"{var_name}: Empirical distribution requires a valid data pool or array.")
    else:
        for k in list(params.keys()):
            if k not in ("param_mode", "data", "pool") and params[k] is not None:
                params[k] = float(params[k])

    return DistributionSpec(
        variable_name=var_name,
        dist_type=dtype,
        params=params,
        basis=basis,
        enforce_positive=enforce_positive,
        unit=unit,
        source=source,
    )

def _config_from_payload(payload: Dict[str, Any]) -> SimulationConfig:
    cfg = SimulationConfig()
    cfg.farm.farm_id = str(payload.get("farm_id", cfg.farm.farm_id)).strip() or "Reference Farm"
    cfg.farm.production_cycle = str(payload.get("production_cycle", cfg.farm.production_cycle)).strip() or "Per Harvest Cycle"
    cfg.farm.location = str(payload.get("location", cfg.farm.location)).strip() or "Camarines Norte"
    fsize = payload.get("farm_size_ha", cfg.farm.farm_size_ha)
    cfg.farm.farm_size_ha = float(fsize) if fsize not in (None, "", 0, 0.0) else None

    cfg.n_iterations = int(payload.get("n_iterations", 10_000))
    cfg.seed = int(payload.get("seed", 42))
    cfg.confidence_level = float(payload.get("confidence_level", 0.95))
    cfg.cost_mode = "total" if payload.get("cost_mode") == "total" else "itemized"

    if "yield_dist" in payload:
        cfg.yield_dist = _parse_dist_spec(payload["yield_dist"], "Marketable Copra Yield (kg/cycle)", "kg", False)
    if "price_dist" in payload:
        cfg.price_dist = _parse_dist_spec(payload["price_dist"], "Farmgate Selling Price (PHP/kg)", "PHP/kg", True)

    if cfg.cost_mode == "itemized":
        for attr, key, label in [
            ("labor_dist", "labor_dist", "Labor Cost (PHP/cycle)"),
            ("harvesting_dist", "harvesting_dist", "Harvesting Cost (PHP/cycle)"),
            ("drying_dist", "drying_dist", "Drying Cost (PHP/cycle)"),
            ("transportation_dist", "transportation_dist", "Transportation Cost (PHP/cycle)"),
            ("other_dist", "other_dist", "Other Production Costs (PHP/cycle)"),
        ]:
            if key in payload:
                setattr(cfg, attr, _parse_dist_spec(payload[key], label, "PHP/cycle", False))
    else:
        if "total_cost_dist" in payload:
            cfg.total_cost_dist = _parse_dist_spec(payload["total_cost_dist"], "Total Production Cost (PHP/cycle)", "PHP/cycle", False)

    cfg.use_copula = bool(payload.get("use_copula", False))
    if cfg.use_copula:
        r_yp = float(payload.get("corr_yp", 0.0))
        r_yc = float(payload.get("corr_yc", 0.0))
        r_pc = float(payload.get("corr_pc", 0.0))
        cfg.copula_corr = [[1.0, r_yp, r_yc], [r_yp, 1.0, r_pc], [r_yc, r_pc, 1.0]]
    else:
        cfg.copula_corr = None

    return cfg

def _serialize_dist_spec(spec: DistributionSpec) -> Dict[str, Any]:
    if spec.dist_type == "empirical":
        arr = np.asarray(spec.params.get("data", []), dtype=float)
        arr = arr[np.isfinite(arr)]
        return {
            "dist_type": "empirical",
            "params": {
                "pool": spec.params.get("pool", "custom"),
                "n_obs": int(arr.size),
                "mean": float(np.mean(arr)) if arr.size else None,
                "std": float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0,
                "data": arr.tolist() if arr.size <= 500 else arr[:500].tolist(),
            },
            "source": spec.source,
        }
    return {"dist_type": spec.dist_type, "params": spec.params, "source": spec.source}

def _config_to_dict(cfg: SimulationConfig) -> Dict[str, Any]:
    return {
        "farm_id": cfg.farm.farm_id,
        "production_cycle": cfg.farm.production_cycle,
        "location": cfg.farm.location,
        "farm_size_ha": cfg.farm.farm_size_ha,
        "n_iterations": cfg.n_iterations,
        "seed": cfg.seed,
        "confidence_level": cfg.confidence_level,
        "cost_mode": cfg.cost_mode,
        "use_copula": cfg.use_copula,
        "yield_dist": _serialize_dist_spec(cfg.yield_dist),
        "price_dist": _serialize_dist_spec(cfg.price_dist),
        "labor_dist": _serialize_dist_spec(cfg.labor_dist),
        "harvesting_dist": _serialize_dist_spec(cfg.harvesting_dist),
        "drying_dist": _serialize_dist_spec(cfg.drying_dist),
        "transportation_dist": _serialize_dist_spec(cfg.transportation_dist),
        "other_dist": _serialize_dist_spec(cfg.other_dist),
        "total_cost_dist": _serialize_dist_spec(cfg.total_cost_dist),
    }

def _build_chart_payload(res: SimulationResult, kde_bw: Any = "scott") -> Dict[str, Any]:
    """Compute pre-binned chart arrays and smooth Gaussian KDE in Python (~18 KB JSON)."""
    df = res.dataframe
    ni = df["Net Income"].to_numpy()
    n = len(ni)
    s = res.stats

    d_min, d_max = float(np.min(ni)), float(np.max(ni))
    iqr = float(s.p75 - s.p25)
    if iqr > 0 and n > 1:
        fd_width = 2.0 * iqr / (n ** (1.0 / 3.0))
        n_bins = int(np.clip(round((d_max - d_min) / max(fd_width, 1e-6)), 26, 36))
    else:
        n_bins = 30
    edges = np.linspace(d_min, max(d_max, d_min + 1.0), n_bins + 1)
    bin_w = float(edges[1] - edges[0])
    counts, _ = np.histogram(ni, bins=edges)
    density, _ = np.histogram(ni, bins=edges, density=True)
    pct = (counts / max(n, 1) * 100.0)
    centers = 0.5 * (edges[:-1] + edges[1:])
    kde_x, kde_y, kde_pct = [], [], []
    if s.std > 1e-6 and n >= 20:
        sample = ni if n <= 25_000 else ni[np.linspace(0, n - 1, 25_000, dtype=int)]
        try:
            kde = gaussian_kde(sample, bw_method=kde_bw)
            pad = 0.03 * max(d_max - d_min, 1.0)
            grid = np.linspace(d_min - pad, d_max + pad, 360)
            kde_vals = kde(grid)
            kde_x = grid.tolist()
            kde_y = kde_vals.tolist()
            kde_pct = (kde_vals * bin_w * 100.0).tolist()
        except Exception:
            pass
    max_density = float(max(np.max(density) if density.size else 0.0, max(kde_y) if kde_y else 0.0))
    max_pct = float(max(np.max(pct) if pct.size else 0.0, max(kde_pct) if kde_pct else 0.0))

    idx = np.unique(np.concatenate([np.arange(20, min(n, 200), 10), np.geomspace(min(n, 200), n, num=min(180, max(2, n))).astype(int)]))
    idx = idx[(idx >= 10) & (idx <= n)]
    if idx.size == 0 or idx[-1] != n:
        idx = np.append(idx, n)
    cs = np.cumsum(ni)
    cs2 = np.cumsum(ni ** 2)
    r_means = cs[idx - 1] / idx
    r_vars = np.maximum(0.0, (cs2[idx - 1] - idx * (r_means ** 2)) / np.maximum(idx - 1, 1))
    r_mcse = np.sqrt(r_vars / idx)

    q_grid = np.linspace(0.0, 1.0, 250)
    cdf_x = np.quantile(ni, q_grid)

    def _prebin_with_kde(arr: np.ndarray) -> Dict[str, Any]:
        vmin, vmax = float(np.min(arr)), float(np.max(arr))
        mean_v = float(np.mean(arr))
        med_v = float(np.median(arr))
        std_v = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
        if vmax <= vmin + 1e-9:
            return {
                "x": [vmin],
                "counts": [int(len(arr))],
                "pct": [100.0],
                "density": [1.0],
                "width": 1.0,
                "kde_x": [],
                "kde_y": [],
                "kde_pct": [],
                "mean": mean_v,
                "median": med_v,
                "std": std_v,
                "min": vmin,
                "max": vmax,
            }
        q25, q75 = float(np.percentile(arr, 25)), float(np.percentile(arr, 75))
        iqr_v = q75 - q25
        if iqr_v > 0 and len(arr) > 1:
            bw = 2.0 * iqr_v / (len(arr) ** (1.0 / 3.0))
            nb = int(np.clip(round((vmax - vmin) / max(bw, 1e-6)), 20, 30))
        else:
            nb = 24
        edg = np.linspace(vmin, vmax, nb + 1)
        bw_in = float(edg[1] - edg[0])
        cnts, _ = np.histogram(arr, bins=edg)
        dens, _ = np.histogram(arr, bins=edg, density=True)
        pct_in = cnts / max(len(arr), 1) * 100.0
        ctrs = 0.5 * (edg[:-1] + edg[1:])
        k_x, k_y, k_pct = [], [], []
        if std_v > 1e-6 and len(arr) >= 20:
            samp = arr if len(arr) <= 20_000 else arr[np.linspace(0, len(arr) - 1, 20_000, dtype=int)]
            try:
                kde_in = gaussian_kde(samp, bw_method="scott")
                pad_v = 0.02 * (vmax - vmin)
                g_in = np.linspace(vmin - pad_v, vmax + pad_v, 200)
                kv = kde_in(g_in)
                k_x = np.round(g_in, 4).tolist()
                k_y = kv.tolist()
                k_pct = (kv * bw_in * 100.0).tolist()
            except Exception:
                pass
        return {
            "x": np.round(ctrs, 4).tolist(),
            "counts": cnts.tolist(),
            "pct": pct_in.tolist(),
            "density": dens.tolist(),
            "width": float((edg[1] - edg[0]) * 0.92),
            "kde_x": k_x,
            "kde_y": k_y,
            "kde_pct": k_pct,
            "mean": mean_v,
            "median": med_v,
            "std": std_v,
            "min": vmin,
            "max": vmax,
        }

    gr_all = df["Simulated Gross Revenue"].to_numpy()
    cost_all = df["Total Production Cost"].to_numpy()
    max_scatter = 25_000
    if n <= max_scatter:
        sc_idx = np.arange(n, dtype=int)
    else:
        neg_idx = np.flatnonzero(ni < 0)
        pos_idx = np.flatnonzero(ni >= 0)
        if len(neg_idx) >= max_scatter:
            sc_idx = neg_idx[np.linspace(0, len(neg_idx) - 1, max_scatter, dtype=int)]
        else:
            rem = max_scatter - len(neg_idx)
            pos_pick = pos_idx[np.linspace(0, len(pos_idx) - 1, min(rem, len(pos_idx)), dtype=int)]
            sc_idx = np.sort(np.concatenate([neg_idx, pos_pick]))

    gr_sc = np.round(gr_all[sc_idx], 2)
    ni_sc = np.round(ni[sc_idx], 2)
    cost_sc = np.round(cost_all[sc_idx], 2)

    gr_min, gr_max = float(np.min(gr_all)), float(np.max(gr_all))
    ni_min, ni_max = float(np.min(ni)), float(np.max(ni))
    h2_counts, h2_xedges, h2_yedges = np.histogram2d(
        gr_all,
        ni,
        bins=[
            np.linspace(gr_min, max(gr_max, gr_min + 1.0), 45),
            np.linspace(ni_min, max(ni_max, ni_min + 1.0), 41),
        ],
    )
    h2_xc = 0.5 * (h2_xedges[:-1] + h2_xedges[1:])
    h2_yc = 0.5 * (h2_yedges[:-1] + h2_yedges[1:])

    ols_line: Optional[Dict[str, float]] = None
    if n >= 2 and float(np.std(gr_all)) > 1e-6:
        slope, intercept = np.polyfit(gr_all, ni, 1)
        r_val = float(np.corrcoef(gr_all, ni)[0, 1]) if float(np.std(ni)) > 1e-6 else 0.0
        ols_line = {
            "x0": gr_min,
            "x1": gr_max,
            "y0": float(slope * gr_min + intercept),
            "y1": float(slope * gr_max + intercept),
            "slope": float(slope),
            "intercept": float(intercept),
            "r": r_val,
        }

    return {
        "histogram": {
            "centers": centers.tolist(),
            "density": density.tolist(),
            "pct": pct.tolist(),
            "width": float((edges[1] - edges[0]) * 0.94),
            "kde_x": kde_x,
            "kde_y": kde_y,
            "kde_pct": kde_pct,
            "max_density": max_density,
            "max_pct": max_pct,
        },
        "running_mean": {
            "x": idx.tolist(),
            "mean": r_means.tolist(),
            "upper": (r_means + 1.96 * r_mcse).tolist(),
            "lower": (r_means - 1.96 * r_mcse).tolist(),
        },
        "cdf": {
            "x": cdf_x.tolist(),
            "y": (q_grid * 100.0).tolist(),
        },
        "quantiles": {
            "labels": ["Worst 5% Avg", "Bottom 5%", "Bottom 10%", "Bottom 25%", "Median (50%)", "Top 25%", "Top 10%", "Top 5%"],
            "values": [s.expected_shortfall_5pct, s.p05, s.p10, s.p25, s.median, s.p75, s.p90, s.p95],
        },
        "inputs": {
            "yield": _prebin_with_kde(df["Simulated Yield"].to_numpy()),
            "price": _prebin_with_kde(df["Simulated Selling Price"].to_numpy()),
            "cost": _prebin_with_kde(cost_all),
        },
        "scatter": {
            "gr": gr_sc.tolist(),
            "ni": ni_sc.tolist(),
            "cost": cost_sc.tolist(),
            "total_n": int(n),
            "displayed_n": int(len(sc_idx)),
            "gr_min": gr_min,
            "gr_max": gr_max,
            "ni_min": ni_min,
            "ni_max": ni_max,
            "ols": ols_line,
            "density2d": {
                "x": np.round(h2_xc, 2).tolist(),
                "y": np.round(h2_yc, 2).tolist(),
                "z": h2_counts.T.astype(int).tolist(),
            },
        },
    }

def _sim_response_payload(res: SimulationResult) -> Dict[str, Any]:
    s = res.stats
    cfg = res.config
    exact_emp_loss = None
    exact_emp_mean = None
    if (
        cfg.price_dist.dist_type == "empirical"
        and cfg.yield_dist.dist_type == "fixed"
        and cfg.cost_mode == "total"
        and cfg.total_cost_dist.dist_type == "fixed"
    ):
        p_arr = np.asarray(cfg.price_dist.params.get("data", []), dtype=float)
        p_arr = p_arr[np.isfinite(p_arr) & (p_arr > 0)]
        if p_arr.size > 0:
            y_v = float(cfg.yield_dist.params["value"])
            c_v = float(cfg.total_cost_dist.params["value"])
            ni_emp = y_v * p_arr - c_v
            exact_emp_loss = float(np.mean(ni_emp < 0.0))
            exact_emp_mean = float(np.mean(ni_emp))

    be_str = f"{format_php(s.breakeven_price)}/kg" if s.breakeven_price > 0 else "N/A"
    concise_results = [
        {"Measure": "Expected Net Income (Average)", "Value": format_php(s.mean), "Ref": "Average across all simulated harvests"},
        {"Measure": "Typical Net Income (Median)", "Value": format_php(s.median), "Ref": "Middle outcome (50th percentile)"},
        {"Measure": "Income Variability (Std. Dev.)", "Value": format_php(s.std), "Ref": "How widely harvest income varies"},
        {"Measure": "Break-Even Farmgate Price", "Value": be_str, "Ref": "Minimum price needed to cover costs"},
        {"Measure": "Chance of Financial Loss", "Value": f"{s.prob_loss * 100:.2f}%", "Ref": "Share of runs with Net Income < ₱0"},
        {"Measure": "Chance of Profit", "Value": f"{s.prob_positive * 100:.2f}%", "Ref": "Share of runs with Net Income > ₱0"},
        {"Measure": "Likely Range (5th – 95th Percentile)", "Value": f"{format_php(s.p05)} to {format_php(s.p95)}", "Ref": "Covers 90% of simulated outcomes"},
        {"Measure": "Middle Half (25th – 75th Percentile)", "Value": f"{format_php(s.p25)} to {format_php(s.p75)}", "Ref": "Covers the middle 50% of outcomes"},
        {"Measure": "Worst 5% Average Outcome", "Value": format_php(s.expected_shortfall_5pct), "Ref": "Average net income in worst-case harvests"},
        {"Measure": "Full Simulated Range (Min – Max)", "Value": f"{format_php(s.min_val)} to {format_php(s.max_val)}", "Ref": "Lowest to highest simulated harvest"},
        {"Measure": f"{int(round(s.confidence_level * 100))}% Margin on Average", "Value": f"{format_php(s.ci_lower)} to {format_php(s.ci_upper)}", "Ref": f"Sampling precision (±{format_php(s.mcse)})"},
    ]

    if s.prob_loss >= 0.50:
        risk_tier = "high risk of financial loss"
    elif s.prob_loss >= 0.20:
        risk_tier = "moderate financial loss risk"
    elif s.prob_loss > 0.0:
        risk_tier = "low financial loss risk"
    else:
        risk_tier = "zero simulated financial loss"

    plain_summary = (
        f"For {cfg.farm.farm_id} ({cfg.farm.location}), the expected net income is {format_php(s.mean)} per cycle "
        f"(median {format_php(s.median)}), with a {s.prob_loss * 100:.2f}% probability of losing money ({risk_tier}). "
        f"To break even on average costs ({format_php(s.mean_production_cost)}), copra must sell for at least {be_str}."
    )

    return _clean_json(
        {
            "simulation_id": res.simulation_id,
            "timestamp": res.timestamp,
            "runtime_ms": round(res.runtime_seconds * 1000.0, 2),
            "config": _config_to_dict(res.config),
            "plain_summary": plain_summary,
            "exact_empirical_loss": exact_emp_loss,
            "exact_empirical_mean": exact_emp_mean,
            "stats": {
                "n_iterations": s.n_iterations,
                "mean": s.mean,
                "median": s.median,
                "std": s.std,
                "min_val": s.min_val,
                "max_val": s.max_val,
                "p05": s.p05,
                "p10": s.p10,
                "p25": s.p25,
                "p75": s.p75,
                "p90": s.p90,
                "p95": s.p95,
                "prob_loss": s.prob_loss,
                "prob_positive": s.prob_positive,
                "prob_breakeven": s.prob_breakeven,
                "mcse": s.mcse,
                "confidence_level": s.confidence_level,
                "ci_lower": s.ci_lower,
                "ci_upper": s.ci_upper,
                "expected_shortfall_5pct": s.expected_shortfall_5pct,
                "mean_gross_revenue": s.mean_gross_revenue,
                "mean_production_cost": s.mean_production_cost,
                "breakeven_price": s.breakeven_price,
            },
            "concise_results": concise_results,
            "descriptive_table": s.to_descriptive_table().to_dict(orient="records"),
            "risk_table": s.to_risk_table().to_dict(orient="records"),
            "charts": _get_cached_chart_payload(res),
        }
    )

def _get_cached_chart_payload(res: SimulationResult) -> Dict[str, Any]:
    fp = res.config.fingerprint()
    if STATE.chart_cache_fp == fp and STATE.chart_payload_cache is not None:
        return STATE.chart_payload_cache
    payload = _build_chart_payload(res)
    STATE.chart_cache_fp = fp
    STATE.chart_payload_cache = payload
    return payload

async def index(_: Request) -> Response:
    # The UI changes during development; prevent browsers or proxies from
    # reusing an older HTML document that points at stale frontend assets.
    return FileResponse(
        WEB_DIR / "index.html",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )

async def api_state(_: Request) -> JSONResponse:
    years: List[int] = []
    if "price" in STATE.muni_tables and STATE.muni_tables["price"].get("year_col"):
        ycol = STATE.muni_tables["price"]["year_col"]
        yrs = pd.to_numeric(STATE.muni_tables["price"]["df"][ycol], errors="coerce").dropna().astype(int).unique()
        years = sorted(yrs.tolist(), reverse=True)

    pool_counts: Dict[str, int] = {}
    for pk in ("all", "recent_2021_2025", "pre_2025", "excl_sv_2021"):
        arr, _, _ = get_price_pool(STATE.muni_tables, pk)
        pool_counts[pk] = int(arr.size)

    return JSONResponse(
        _clean_json(
            {
                "config": _config_to_dict(STATE.config),
                "selected_muni": STATE.selected_muni,
                "available_years": years,
                "price_pool_counts": pool_counts,
                "has_price_pool": pool_counts.get("all", 0) > 0,
                "has_yield_data": "yield" in STATE.muni_tables,
                "has_cost_data": "cost" in STATE.muni_tables,
                "municipalities": [
                    {"muni_id": k, "name": v["name"], "psgc": v["psgc"]}
                    for k, v in MUNICIPALITY_REGISTRY.items()
                ],
                "has_simulation": STATE.sim_result is not None,
                "simulation": _sim_response_payload(STATE.sim_result) if STATE.sim_result else None,
            }
        )
    )

async def api_simulate(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
        cfg = _config_from_payload(payload)
        errs = validate_simulation_config(cfg)
        if errs:
            return JSONResponse({"error": " | ".join(errs)}, status_code=400)

        STATE.config = cfg
        fp = cfg.fingerprint()
        if STATE.sim_fingerprint == fp and STATE.sim_result is not None:
            res = STATE.sim_result
        else:
            res = run_monte_carlo_simulation(cfg)
            STATE.sim_result = res
            STATE.sim_fingerprint = fp
            STATE.scenario_df = None
            STATE.oat_df = None
            STATE.tornado_df = None
            STATE.corr_df = None
            STATE.convergence = None

        m_id = normalize_municipality_id(cfg.farm.location)
        if m_id:
            STATE.sim_results_by_muni[m_id] = res

        return JSONResponse(_sim_response_payload(res))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

async def api_scenarios(_: Request) -> JSONResponse:
    if STATE.sim_result is None:
        return JSONResponse({"error": "Run a simulation first."}, status_code=400)
    comp_df, _ = run_scenario_analysis(STATE.config, default_scenarios())
    STATE.scenario_df = comp_df
    return JSONResponse(_clean_json({"rows": comp_df.to_dict(orient="records")}))

async def api_sensitivity(request: Request) -> JSONResponse:
    if STATE.sim_result is None:
        return JSONResponse({"error": "Run a simulation first."}, status_code=400)
    body = await request.json() if await request.body() else {}
    swing = float(body.get("swing_pct", 20)) / 100.0
    n_s = min(STATE.config.n_iterations, 50_000)

    oat_df = run_oat_sensitivity(STATE.config, n_iterations_override=n_s)
    base_mean, tor_df = compute_tornado_data(STATE.config, swing_pct=swing, n_iterations_override=n_s)
    mean_grid, loss_grid = run_combined_sensitivity(STATE.config, n_iterations_override=n_s)
    corr_df = compute_correlation_analysis(STATE.sim_result)

    STATE.oat_df = oat_df
    STATE.tornado_df = tor_df
    STATE.corr_df = corr_df

    return JSONResponse(
        _clean_json(
            {
                "base_mean": base_mean,
                "sensitivity_iterations": n_s,
                "base_iterations": STATE.config.n_iterations,
                "tornado": tor_df.to_dict(orient="records"),
                "oat": oat_df.to_dict(orient="records"),
                "correlation": corr_df.to_dict(orient="records"),
                "heatmap": {
                    "x": list(mean_grid.columns),
                    "y": list(mean_grid.index),
                    "z_mean": mean_grid.values.tolist(),
                    "z_loss": (loss_grid.values * 100.0).tolist(),
                },
            }
        )
    )

async def api_study_benchmarks(_: Request) -> JSONResponse:
    arr, label, src = get_price_pool(STATE.muni_tables, "all")
    if arr.size == 0:
        return JSONResponse({"error": "No municipal price dataset available for empirical benchmarks."}, status_code=400)
    n_it = STATE.config.n_iterations
    seed = STATE.config.seed
    bench_df = run_yield_cost_benchmarks(arr, yields=(700.0,), n_iterations=n_it, seed=seed)

    cfg_p = STATE.muni_tables["price"]
    pool_df = run_pool_sensitivity(
        cfg_p["df"],
        muni_col=cfg_p["muni_col"],
        year_col=cfg_p.get("year_col") or "year",
        price_col=cfg_p["val_col"],
        yield_kg=700.0,
        n_iterations=n_it,
        seed=seed,
    )
    return JSONResponse(
        _clean_json(
            {
                "source": src,
                "pool_label": label,
                "n_obs": int(arr.size),
                "yield_cost_table": bench_df.to_dict(orient="records"),
                "pool_sensitivity_table": pool_df.to_dict(orient="records"),
            }
        )
    )

async def api_fit_price(request: Request) -> JSONResponse:
    try:
        body = await request.json() if await request.body() else {}
        pool_key = str(body.get("pool", "all"))
        cache_key = f"{pool_key}:{STATE.muni_data_version}"
        if cache_key in STATE.fit_cache:
            return JSONResponse(STATE.fit_cache[cache_key])

        arr, label, src = get_price_pool(STATE.muni_tables, pool_key)
        if arr.size == 0:
            return JSONResponse({"error": f"No valid price observations in pool '{pool_key}'."}, status_code=400)

        fit = await asyncio.to_thread(
            fit_candidate_distributions,
            arr,
            variable_type="price",
            n_bootstrap=2_000,
            seed=42,
        )
        summary = {
            "n": int(arr.size),
            "mean": float(np.mean(arr)),
            "std": float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0,
            "median": float(np.median(arr)),
            "min": float(np.min(arr)),
            "max": float(np.max(arr)),
        }
        payload = _clean_json(
            {
                "pool": pool_key,
                "pool_label": label,
                "source": src,
                "summary": summary,
                "sufficient_data": fit["sufficient_data"],
                "warning": fit["warning"],
                "candidates": fit["results_df"].to_dict(orient="records") if not fit["results_df"].empty else [],
            }
        )
        STATE.fit_cache[cache_key] = payload
        return JSONResponse(payload)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

async def api_convergence(request: Request) -> JSONResponse:
    body = await request.json() if await request.body() else {}
    tol = float(body.get("tolerance_pct", 0.50))
    inc_100k = bool(body.get("include_100k", False))

    conv = run_convergence_analysis(STATE.config, tolerance_pct=tol, include_100k=inc_100k)
    STATE.convergence = conv
    math_v = run_mathematical_verification()
    in_df = run_input_validation_checks(STATE.config)
    comp_df = run_computational_verification(STATE.config)

    sim_for_val = STATE.sim_result or run_monte_carlo_simulation(STATE.config)
    emp_income = STATE.empirical_arrays.get("farm_income")
    emp_res = run_empirical_validation(sim_for_val, emp_income)
    emp_payload = {
        "performed": emp_res["performed"],
        "message": emp_res["message"],
        "ks_stat": emp_res["ks_stat"],
        "ks_pvalue": emp_res["ks_pvalue"],
        "mw_pvalue": emp_res["mw_pvalue"],
        "comparison": emp_res["comparison_df"].to_dict(orient="records") if not emp_res["comparison_df"].empty else [],
    }

    return JSONResponse(
        _clean_json(
            {
                "is_converged": conv.is_converged,
                "tolerance_pct": tol,
                "summary": conv.summary_text,
                "caution": conv.methodological_caution,
                "table": conv.table.to_dict(orient="records"),
                "math_verification": {
                    "passed": math_v.passed,
                    "message": math_v.message,
                    "computed_gr": math_v.computed_gross_revenue,
                    "computed_ni": math_v.computed_net_income,
                },
                "input_checks": in_df.to_dict(orient="records"),
                "comp_checks": comp_df.to_dict(orient="records"),
                "empirical_note": emp_res["message"],
                "empirical_validation": emp_payload,
            }
        )
    )

async def api_map_geojson(_: Request) -> JSONResponse:
    return JSONResponse(load_camarines_norte_geojson())

async def api_map_data(request: Request) -> JSONResponse:
    mode = request.query_params.get("mode", "Copra Price")
    yr_raw = request.query_params.get("year", "")
    year_filter = int(yr_raw) if yr_raw.isdigit() else None
    choro = compute_map_choropleth(
        mode,
        muni_tables=STATE.muni_tables,
        sim_results_by_muni=STATE.sim_results_by_muni,
        year_filter=year_filter,
    )
    if year_filter is not None and choro["legend"].get("title"):
        choro["legend"] = dict(choro["legend"], title=f"{choro['legend']['title']} ({year_filter})")
    return JSONResponse(
        _clean_json(
            {
                "colors": choro["colors"],
                "heights": choro["heights"],
                "values": choro.get("values", {}),
                "tiers": choro.get("tiers", {}),
                "ranks": choro.get("ranks", {}),
                "tooltips": choro["tooltips"],
                "provincial_stats": choro.get("provincial_stats", {}),
                "legend": choro["legend"],
            }
        )
    )

async def api_map_municipality(request: Request) -> JSONResponse:
    muni_id = request.path_params["muni_id"]
    yr_raw = request.query_params.get("year", "")
    year_filter = int(yr_raw) if yr_raw.isdigit() else None
    STATE.selected_muni = normalize_municipality_id(muni_id) or muni_id

    s = get_municipality_summary(
        STATE.selected_muni,
        muni_tables=STATE.muni_tables,
        sim_results_by_muni=STATE.sim_results_by_muni,
        year_filter=year_filter,
    )
    annual = None
    if s.annual_prices is not None and not s.annual_prices.empty:
        annual = {
            "years": s.annual_prices["year"].tolist(),
            "prices": [None if pd.isna(v) else float(v) for v in s.annual_prices["copra_price"].tolist()],
        }

    return JSONResponse(
        _clean_json(
            {
                "muni_id": s.muni_id,
                "name": s.name,
                "psgc": s.psgc,
                "has_any_data": s.has_any_data,
                "total_records": s.total_records,
                "observation_period": s.observation_period,
                "missing_variables": s.missing_variables,
                "missing_years": s.missing_years,
                "price": None if s.price is None else {
                    "count": s.price.count, "mean": s.price.mean, "median": s.price.median,
                    "min": s.price.min_val, "max": s.price.max_val,
                },
                "yield_kg": None if s.yield_kg is None else {
                    "count": s.yield_kg.count, "mean": s.yield_kg.mean, "median": s.yield_kg.median,
                    "min": s.yield_kg.min_val, "max": s.yield_kg.max_val,
                },
                "costs": {
                    k: {"count": v.count, "mean": v.mean, "min": v.min_val, "max": v.max_val}
                    for k, v in s.costs.items()
                },
                "annual_prices": annual,
                "sim_loss_prob": s.sim_loss_prob,
                "sim_mean_income": s.sim_mean_income,
                "source_file": STATE.muni_tables.get("price", {}).get("source_file", "Bundled dataset"),
            }
        )
    )

async def api_map_use_for_sim(request: Request) -> JSONResponse:
    body = await request.json()
    muni_id = body.get("muni_id", STATE.selected_muni)
    yr_raw = body.get("year")
    year_filter = int(yr_raw) if yr_raw not in (None, "", "all") else None
    s = get_municipality_summary(muni_id, muni_tables=STATE.muni_tables, year_filter=year_filter)
    if not s.has_any_data:
        return JSONResponse({"error": f"No available data for {s.name}."}, status_code=400)
    _, populated = apply_municipality_data_to_config(s, STATE.config)
    if year_filter is not None and STATE.config.price_dist.dist_type == "empirical":
        STATE.config.price_dist.params["pool"] = "custom"
    return JSONResponse(
        _clean_json(
            {
                "config": _config_to_dict(STATE.config),
                "populated": populated,
                "municipality": s.name,
            }
        )
    )

def _export_filename(kind: str, ext: str, sim_result: SimulationResult) -> str:
    stamp = sim_result.timestamp.replace("-", "").replace(":", "").replace(" ", "-")[:13]
    return f"copra-income-{kind}-{stamp}.{ext}"

async def api_export_excel(_: Request) -> Response:
    if STATE.sim_result is None:
        return JSONResponse({"error": "Run a simulation first."}, status_code=400)
    emp_res = run_empirical_validation(STATE.sim_result, STATE.empirical_arrays.get("farm_income"))
    data = export_simulation_excel(
        sim_result=STATE.sim_result,
        datasets=STATE.datasets,
        scenario_df=STATE.scenario_df,
        oat_df=STATE.oat_df,
        tornado_df=STATE.tornado_df,
        corr_df=STATE.corr_df,
        convergence=STATE.convergence,
        math_verif=run_mathematical_verification(),
        input_val_df=run_input_validation_checks(STATE.config),
        comp_verif_df=run_computational_verification(STATE.config),
        empirical_val=emp_res,
    )
    fname = _export_filename("simulation", "xlsx", STATE.sim_result)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )

async def api_export_csv(_: Request) -> Response:
    if STATE.sim_result is None:
        return JSONResponse({"error": "Run a simulation first."}, status_code=400)
    fname = _export_filename("runs", "csv", STATE.sim_result)
    return Response(
        content=export_raw_csv(STATE.sim_result),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )

async def api_export_summary_csv(_: Request) -> Response:
    if STATE.sim_result is None:
        return JSONResponse({"error": "Run a simulation first."}, status_code=400)
    fname = _export_filename("summary", "csv", STATE.sim_result)
    return Response(
        content=export_statistics_csv(STATE.sim_result),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )

async def api_export_pdf(_: Request) -> Response:
    if STATE.sim_result is None:
        return JSONResponse({"error": "Run a simulation first."}, status_code=400)
    emp_res = run_empirical_validation(STATE.sim_result, STATE.empirical_arrays.get("farm_income"))
    data = generate_pdf_report(
        sim_result=STATE.sim_result,
        datasets=STATE.datasets,
        scenario_df=STATE.scenario_df,
        corr_df=STATE.corr_df,
        convergence=STATE.convergence,
        math_verif=run_mathematical_verification(),
        comp_verif_df=run_computational_verification(STATE.config),
        empirical_val=emp_res,
    )
    fname = _export_filename("report", "pdf", STATE.sim_result)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )

def _current_price_records() -> List[Dict[str, Any]]:
    cfg = STATE.muni_tables.get("price")
    if not cfg:
        return []
    df = cfg["df"]
    muni_col, year_col, val_col = cfg.get("muni_col"), cfg.get("year_col"), cfg.get("val_col")
    if not muni_col or not year_col or not val_col:
        return []
    records = []
    for _, row in df.iterrows():
        price = pd.to_numeric(pd.Series([row.get(val_col)]), errors="coerce").iloc[0]
        year = pd.to_numeric(pd.Series([row.get(year_col)]), errors="coerce").iloc[0]
        if pd.isna(price) or pd.isna(year):
            continue
        records.append({
            "municipality": str(row.get(muni_col, "")).strip(),
            "year": int(year),
            "price": float(price),
            "source": str(row.get("source", cfg.get("source_file", "")) or ""),
        })
    return records

async def api_farmgate_records(_: Request) -> JSONResponse:
    return JSONResponse(_clean_json({"records": _current_price_records()}))

async def api_save_farmgate_records(request: Request) -> JSONResponse:
    try:
        body = await request.json()
        raw_records = body.get("records")
        if not isinstance(raw_records, list):
            return JSONResponse({"error": "Price records must be supplied as a list."}, status_code=400)
        if not raw_records:
            return JSONResponse({"error": "Keep at least one price record. Remove unwanted rows individually, then save the remaining records."}, status_code=400)
        records: List[Dict[str, Any]] = []
        for index, row in enumerate(raw_records, start=1):
            if not isinstance(row, dict):
                return JSONResponse({"error": f"Record {index} is invalid."}, status_code=400)
            location = str(row.get("municipality", "")).strip()
            if not location:
                return JSONResponse({"error": f"Record {index}: enter a municipality or location."}, status_code=400)
            try:
                year_value = float(row.get("year"))
                if not math.isfinite(year_value) or not year_value.is_integer():
                    raise ValueError("year must be a whole number")
                year = int(year_value)
                price = float(row.get("price"))
            except (TypeError, ValueError):
                return JSONResponse({"error": f"Record {index}: year and price must be numeric."}, status_code=400)
            if year < 1900 or year > 2100:
                return JSONResponse({"error": f"Record {index}: enter a year from 1900 to 2100."}, status_code=400)
            if not math.isfinite(price) or price <= 0:
                return JSONResponse({"error": f"Record {index}: price must be a positive finite value in PHP/kg."}, status_code=400)
            records.append({
                "municipality": location,
                "year": year,
                "copra_price": price,
                "source": str(row.get("source", "")).strip(),
            })
        MANUAL_PRICE_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp_path = MANUAL_PRICE_FILE.with_suffix(".json.tmp")
        temp_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp_path, MANUAL_PRICE_FILE)
        df = pd.DataFrame(records, columns=["municipality", "year", "copra_price", "source"])
        if not df.empty:
            df["year"] = pd.to_numeric(df["year"], errors="raise").astype("Int64")
            df["copra_price"] = pd.to_numeric(df["copra_price"], errors="raise")
            STATE.muni_tables["price"] = {
                "df": df, "muni_col": "municipality", "val_col": "copra_price",
                "year_col": "year", "date_col": "year", "source_file": "Saved Farmgate Price Records",
                "units": "PHP/kg",
            }
        else:
            STATE.muni_tables.pop("price", None)
        STATE.muni_data_version += 1
        STATE.fit_cache.clear()
        STATE.sim_result = None
        STATE.sim_fingerprint = None
        STATE.chart_payload_cache = None
        STATE.chart_cache_fp = None
        STATE.scenario_df = STATE.oat_df = STATE.tornado_df = STATE.corr_df = None
        STATE.convergence = None
        years = sorted({r["year"] for r in records}, reverse=True)
        counts = {key: int(get_price_pool(STATE.muni_tables, key)[0].size) for key in ("all", "recent_2021_2025", "pre_2025", "excl_sv_2021")}
        return JSONResponse(_clean_json({"saved": len(records), "available_years": years, "price_pool_counts": counts}))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

async def api_import_preview(request: Request) -> JSONResponse:
    """Parse an uploaded .xlsx/.xls/.csv (base64), auto-unpivot wide matrices, and return preview + validation."""
    try:
        body = await request.json()
        filename = str(body.get("filename", "")).strip()
        b64 = str(body.get("content_base64", ""))
        sheet_name = body.get("sheet_name")
        custom_map = body.get("column_mapping")

        if not filename or not b64:
            return JSONResponse({"error": "No file content provided."}, status_code=400)

        file_bytes = base64.b64decode(b64)
        sheets, s_err = inspect_uploaded_file(file_bytes, filename)
        if s_err:
            return JSONResponse({"error": s_err}, status_code=400)

        if sheets and (not sheet_name or sheet_name not in sheets):
            sheet_name = sheets[0]

        df, r_err = parse_uploaded_file(file_bytes, filename, sheet_name=sheet_name)
        if r_err or df is None:
            return JSONResponse({"error": r_err or "Could not parse file."}, status_code=400)

        df_unp, was_wide = detect_and_unpivot_wide_year_matrix(df)
        if was_wide:
            df = df_unp

        cols = list(df.columns)
        if isinstance(custom_map, dict) and custom_map:
            col_map = {k: (v if v in cols else None) for k, v in custom_map.items()}
        else:
            col_map = {
                "municipality": auto_detect_column(cols, ("municipality", "muni", "lgu", "psgc", "location")),
                "year": auto_detect_column(cols, ("year", "yr", "date", "period")),
                "price": auto_detect_column(cols, ("copra_price", "price", "farmgate", "php", "value")),
                "yield": auto_detect_column(cols, ("yield", "copra_yield", "kg", "harvest")),
                "total_cost": auto_detect_column(cols, ("total_cost", "total production cost", "cost")),
                "farm_income": auto_detect_column(cols, ("farm_income", "net_income", "net income", "income")),
            }

        report = validate_agricultural_import(df, col_map, require_municipality=bool(col_map.get("municipality")))
        preview_rows = df.head(10).where(pd.notna(df.head(10)), None).to_dict(orient="records")

        valid_columns: List[Dict[str, str]] = []
        valid_preview: List[Dict[str, Any]] = []
        muni_summary: List[Dict[str, Any]] = []
        detected_period = "Not specified"

        key_labels = [
            ("municipality", "Municipality"),
            ("year", "Year"),
            ("price", "Farmgate Price (₱/kg)"),
            ("yield", "Copra Yield (kg/cycle)"),
            ("total_cost", "Production Cost (₱/cycle)"),
            ("farm_income", "Observed Net Income (₱)"),
        ]

        if report.cleaned_df is not None and not report.cleaned_df.empty:
            cdf = report.cleaned_df.copy()
            mcol = col_map.get("municipality")
            ycol = col_map.get("year")
            if mcol and mcol in cdf.columns:
                cdf["_muni_name"] = cdf[mcol].map(
                    lambda v: MUNICIPALITY_REGISTRY.get(normalize_municipality_id(v) or "", {}).get("name", str(v))
                )
            if ycol and ycol in cdf.columns:
                yrs = pd.to_numeric(cdf[ycol], errors="coerce").dropna().astype(int)
                if not yrs.empty:
                    y_min, y_max = int(yrs.min()), int(yrs.max())
                    detected_period = f"{y_min}" if y_min == y_max else f"{y_min}–{y_max}"
                cdf["_yr_sort"] = pd.to_numeric(cdf[ycol], errors="coerce")

            sort_cols = [c for c in ("_muni_name", "_yr_sort") if c in cdf.columns]
            if sort_cols:
                cdf = cdf.sort_values(sort_cols, kind="mergesort")

            active_pairs = [(k, lbl) for k, lbl in key_labels if col_map.get(k) and col_map[k] in cdf.columns]
            valid_columns = [{"key": k, "label": lbl} for k, lbl in active_pairs]

            for _, row in cdf.head(500).iterrows():
                rec_row: Dict[str, Any] = {}
                for k, _ in active_pairs:
                    if k == "municipality" and "_muni_name" in cdf.columns:
                        rec_row[k] = row["_muni_name"]
                    elif k == "year":
                        yv = pd.to_numeric(row[col_map[k]], errors="coerce")
                        rec_row[k] = int(yv) if pd.notna(yv) else None
                    else:
                        nv = pd.to_numeric(row[col_map[k]], errors="coerce")
                        rec_row[k] = round(float(nv), 2) if pd.notna(nv) else None
                valid_preview.append(rec_row)

            primary_num_key = next((k for k in ("price", "yield", "total_cost", "farm_income") if col_map.get(k)), None)
            if mcol and mcol in df.columns and primary_num_key:
                pcol = col_map[primary_num_key]
                raw_m = df.copy()
                raw_m["_mid"] = raw_m[mcol].map(normalize_municipality_id)
                raw_m["_val"] = pd.to_numeric(raw_m[pcol], errors="coerce")
                for mid, meta in MUNICIPALITY_REGISTRY.items():
                    sub_raw = raw_m[raw_m["_mid"] == mid]
                    if sub_raw.empty:
                        continue
                    valid_vals = sub_raw["_val"].dropna()
                    if primary_num_key == "price":
                        valid_vals = valid_vals[valid_vals > 0]
                    else:
                        valid_vals = valid_vals[valid_vals >= 0]
                    blank_cnt = int(len(sub_raw) - len(valid_vals))
                    muni_summary.append(
                        {
                            "municipality": meta["name"],
                            "valid_count": int(len(valid_vals)),
                            "missing_count": blank_cnt,
                            "mean": float(valid_vals.mean()) if len(valid_vals) > 0 else None,
                            "min": float(valid_vals.min()) if len(valid_vals) > 0 else None,
                            "max": float(valid_vals.max()) if len(valid_vals) > 0 else None,
                            "metric_key": primary_num_key,
                        }
                    )

        return JSONResponse(
            _clean_json(
                {
                    "filename": filename,
                    "sheets": sheets,
                    "selected_sheet": sheet_name,
                    "was_wide_matrix": was_wide,
                    "detected_period": detected_period,
                    "columns": cols,
                    "column_mapping": col_map,
                    "preview": preview_rows,
                    "valid_columns": valid_columns,
                    "valid_preview": valid_preview,
                    "muni_summary": muni_summary,
                    "validation": {
                        "is_valid": report.is_valid,
                        "total_rows": report.total_rows,
                        "valid_rows": report.valid_rows,
                        "rejected_rows": report.rejected_rows,
                        "matched_municipalities": report.matched_municipalities,
                        "warnings": report.warnings,
                        "errors": report.errors,
                    },
                }
            )
        )
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

async def api_import_commit(request: Request) -> JSONResponse:
    """Validate and commit an uploaded .xlsx/.xls/.csv into active server state & 3D MapLibre map."""
    try:
        body = await request.json()
        filename = str(body.get("filename", "")).strip()
        b64 = str(body.get("content_base64", ""))
        sheet_name = body.get("sheet_name")
        col_map = body.get("column_mapping") or {}
        meta_raw = body.get("metadata") or {}

        file_bytes = base64.b64decode(b64)
        df, r_err = parse_uploaded_file(file_bytes, filename, sheet_name=sheet_name)
        if r_err or df is None:
            return JSONResponse({"error": r_err or "Could not parse file."}, status_code=400)
        df_unp, was_wide = detect_and_unpivot_wide_year_matrix(df)
        if was_wide:
            df = df_unp

        report = validate_agricultural_import(df, col_map, require_municipality=bool(col_map.get("municipality")))
        if not report.is_valid:
            return JSONResponse({"error": " | ".join(report.errors) or "Validation failed."}, status_code=400)

        meta = DatasetMetadata(
            dataset_name=str(meta_raw.get("dataset_name") or filename.rsplit(".", 1)[0]),
            source=str(meta_raw.get("source") or "User Upload"),
            geographic_coverage=str(meta_raw.get("geographic_coverage") or "Camarines Norte"),
            observation_period=str(meta_raw.get("observation_period") or "Not specified"),
            measurement_units=str(meta_raw.get("measurement_units") or "PHP/kg"),
            notes=str(meta_raw.get("notes") or ""),
            filename=filename,
            sheet_name=sheet_name,
        )
        session_proxy: Dict[str, Any] = {
            "muni_tables": STATE.muni_tables,
            "empirical_arrays": STATE.empirical_arrays,
            "datasets": STATE.datasets,
            "import_history": [],
            "muni_data_version": STATE.muni_data_version,
        }
        rec = commit_imported_dataset(session_proxy, report, col_map, meta)
        STATE.muni_data_version = session_proxy.get("muni_data_version", STATE.muni_data_version + 1)
        STATE.fit_cache.clear()
        years: List[int] = []
        if "price" in STATE.muni_tables and STATE.muni_tables["price"].get("year_col"):
            ycol = STATE.muni_tables["price"]["year_col"]
            yrs = pd.to_numeric(STATE.muni_tables["price"]["df"][ycol], errors="coerce").dropna().astype(int).unique()
            years = sorted(yrs.tolist(), reverse=True)
        pool_counts = {pk: int(get_price_pool(STATE.muni_tables, pk)[0].size) for pk in ("all", "recent_2021_2025", "pre_2025", "excl_sv_2021")}
        return JSONResponse(_clean_json({
            "record": rec,
            "available_years": years,
            "price_pool_counts": pool_counts,
            "has_yield_data": "yield" in STATE.muni_tables,
            "has_cost_data": "cost" in STATE.muni_tables,
        }))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

app = Starlette(
    routes=[
        Route("/", index),
        Route("/api/state", api_state, methods=["GET"]),
        Route("/api/simulate", api_simulate, methods=["POST"]),
        Route("/api/scenarios", api_scenarios, methods=["POST"]),
        Route("/api/study-benchmarks", api_study_benchmarks, methods=["POST"]),
        Route("/api/fit-price", api_fit_price, methods=["POST"]),
        Route("/api/sensitivity", api_sensitivity, methods=["POST"]),
        Route("/api/convergence", api_convergence, methods=["POST"]),
        Route("/api/map/geojson", api_map_geojson, methods=["GET"]),
        Route("/api/map/data", api_map_data, methods=["GET"]),
        Route("/api/map/municipality/{muni_id}", api_map_municipality, methods=["GET"]),
        Route("/api/map/use-for-sim", api_map_use_for_sim, methods=["POST"]),
        Route("/api/farmgate-records", api_farmgate_records, methods=["GET"]),
        Route("/api/farmgate-records", api_save_farmgate_records, methods=["PUT"]),
        Route("/api/import/preview", api_import_preview, methods=["POST"]),
        Route("/api/import/commit", api_import_commit, methods=["POST"]),
        Route("/api/export/excel", api_export_excel, methods=["GET"]),
        Route("/api/export/csv", api_export_csv, methods=["GET"]),
        Route("/api/export/summary-csv", api_export_summary_csv, methods=["GET"]),
        Route("/api/export/pdf", api_export_pdf, methods=["GET"]),
        Mount("/static", app=StaticFiles(directory=str(WEB_DIR)), name="static"),
    ]
)

if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", "3000"))
    print(f"Serving Copra simulator from: {ROOT_DIR}", flush=True)
    print(f"Frontend files: {WEB_DIR}", flush=True)
    print(f"Open http://127.0.0.1:{port} (Ctrl+F5 to refresh cached pages)", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
