"""Scenario Analysis module for Copra Income Risk Simulator.

Implements six configurable scenarios:
    1. Typical Scenario (Baseline)
    2. Favorable Scenario (Higher yield, higher price, lower costs)
    3. Unfavorable Scenario (Lower yield, lower price, higher costs)
    4. Price Sensitivity Scenario (Price shifted, other inputs at baseline)
    5. Yield Sensitivity Scenario (Yield shifted, other inputs at baseline)
    6. Combined Uncertainty Scenario (Simultaneous shifts with widened price and cost dispersion)

All scenario multipliers are configurable by the researcher and explicitly labeled
as illustrative when not derived from empirical data.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Dict, List, Tuple
import numpy as np
import pandas as pd

from core.distributions import DistributionSpec
from core.simulation import SimulationConfig, SimulationResult, run_monte_carlo_simulation

@dataclass
class ScenarioDefinition:
    """Configuration for a single stress or policy scenario."""

    name: str
    description: str
    yield_multiplier: float = 1.0
    price_multiplier: float = 1.0
    cost_multiplier: float = 1.0
    dispersion_multiplier: float = 1.0
    is_illustrative: bool = True

def default_scenarios() -> List[ScenarioDefinition]:
    """Return the six standard research scenarios with editable illustrative defaults."""
    return [
        ScenarioDefinition(
            name="Typical Scenario",
            description="Baseline yield, baseline farmgate selling price, and baseline production costs.",
            yield_multiplier=1.00,
            price_multiplier=1.00,
            cost_multiplier=1.00,
            dispersion_multiplier=1.00,
            is_illustrative=False,
        ),
        ScenarioDefinition(
            name="Favorable Scenario",
            description="Higher marketable copra yield (+15%), higher selling price (+15%), lower production costs (-10%).",
            yield_multiplier=1.15,
            price_multiplier=1.15,
            cost_multiplier=0.90,
            dispersion_multiplier=1.00,
            is_illustrative=True,
        ),
        ScenarioDefinition(
            name="Unfavorable Scenario",
            description="Lower marketable copra yield (-20%), lower selling price (-20%), higher production costs (+15%).",
            yield_multiplier=0.80,
            price_multiplier=0.80,
            cost_multiplier=1.15,
            dispersion_multiplier=1.00,
            is_illustrative=True,
        ),
        ScenarioDefinition(
            name="Price Sensitivity Scenario",
            description="Farmgate selling price reduced by 20% while yield and production costs remain at baseline.",
            yield_multiplier=1.00,
            price_multiplier=0.80,
            cost_multiplier=1.00,
            dispersion_multiplier=1.00,
            is_illustrative=True,
        ),
        ScenarioDefinition(
            name="Yield Sensitivity Scenario",
            description="Marketable copra yield reduced by 20% while selling price and production costs remain at baseline.",
            yield_multiplier=0.80,
            price_multiplier=1.00,
            cost_multiplier=1.00,
            dispersion_multiplier=1.00,
            is_illustrative=True,
        ),
        ScenarioDefinition(
            name="Combined Uncertainty Scenario",
            description="Simultaneous adverse shift (yield -10%, price -10%, cost +10%) with 25% wider price and cost dispersion; yield remains scenario-fixed.",
            yield_multiplier=0.90,
            price_multiplier=0.90,
            cost_multiplier=1.10,
            dispersion_multiplier=1.25,
            is_illustrative=True,
        ),
    ]

def scale_distribution_spec(
    spec: DistributionSpec,
    scale_factor: float,
    dispersion_factor: float = 1.0,
    mark_scenario: bool = True,
) -> DistributionSpec:
    """Return a scaled copy of a DistributionSpec while preserving domain bounds."""
    new_spec = deepcopy(spec)
    if mark_scenario:
        new_spec.basis = "scenario"
    p = new_spec.params
    d = new_spec.dist_type
    lb = 1e-4 if new_spec.enforce_positive else 0.0

    if d == "fixed":
        p["value"] = max(lb, float(p["value"]) * scale_factor)

    elif d == "triangular":
        mn, md, mx = float(p["min"]) * scale_factor, float(p["mode"]) * scale_factor, float(p["max"]) * scale_factor
        if dispersion_factor != 1.0:
            mn = max(lb, md - (md - mn) * dispersion_factor)
            mx = max(md, md + (mx - md) * dispersion_factor)
        p["min"], p["mode"], p["max"] = max(lb, mn), max(lb, md), max(lb, mx)
        p["mode"] = min(max(p["mode"], p["min"]), p["max"])

    elif d == "uniform":
        mn, mx = float(p["min"]) * scale_factor, float(p["max"]) * scale_factor
        mid = 0.5 * (mn + mx)
        half = 0.5 * (mx - mn) * dispersion_factor
        p["min"] = max(lb, mid - half)
        p["max"] = max(p["min"], mid + half)

    elif d == "normal":
        p["mean"] = max(lb, float(p["mean"]) * scale_factor)
        p["std"] = max(0.0, float(p["std"]) * scale_factor * dispersion_factor)

    elif d == "lognormal":
        if p.get("param_mode", "log_params") == "arithmetic":
            p["mean"] = max(lb, float(p["mean"]) * scale_factor)
            p["std"] = max(1e-6, float(p["std"]) * scale_factor * dispersion_factor)
        else:
            p["mu_log"] = float(p["mu_log"]) + float(np.log(max(scale_factor, 1e-6)))
            p["sigma_log"] = max(1e-6, float(p["sigma_log"]) * dispersion_factor)

    elif d == "empirical":
        arr = np.asarray(p["data"], dtype=float) * scale_factor
        if dispersion_factor != 1.0 and arr.size > 1:
            mean_val = float(np.mean(arr))
            arr = mean_val + (arr - mean_val) * dispersion_factor
        p["data"] = np.clip(arr, lb, None).tolist()

    return new_spec

def build_scenario_config(
    base_config: SimulationConfig,
    scenario: ScenarioDefinition,
) -> SimulationConfig:
    """Create a SimulationConfig modified according to a ScenarioDefinition."""
    cfg = deepcopy(base_config)
    mark = scenario.is_illustrative
    cfg.yield_dist = scale_distribution_spec(
        cfg.yield_dist, scenario.yield_multiplier, scenario.dispersion_multiplier, mark_scenario=mark
    )
    cfg.price_dist = scale_distribution_spec(
        cfg.price_dist, scenario.price_multiplier, scenario.dispersion_multiplier, mark_scenario=mark
    )
    if cfg.cost_mode == "itemized":
        cfg.labor_dist = scale_distribution_spec(
            cfg.labor_dist, scenario.cost_multiplier, scenario.dispersion_multiplier, mark_scenario=mark
        )
        cfg.harvesting_dist = scale_distribution_spec(
            cfg.harvesting_dist, scenario.cost_multiplier, scenario.dispersion_multiplier, mark_scenario=mark
        )
        cfg.drying_dist = scale_distribution_spec(
            cfg.drying_dist, scenario.cost_multiplier, scenario.dispersion_multiplier, mark_scenario=mark
        )
        cfg.transportation_dist = scale_distribution_spec(
            cfg.transportation_dist, scenario.cost_multiplier, scenario.dispersion_multiplier, mark_scenario=mark
        )
        cfg.other_dist = scale_distribution_spec(
            cfg.other_dist, scenario.cost_multiplier, scenario.dispersion_multiplier, mark_scenario=mark
        )
    else:
        cfg.total_cost_dist = scale_distribution_spec(
            cfg.total_cost_dist, scenario.cost_multiplier, scenario.dispersion_multiplier, mark_scenario=mark
        )
    return cfg

def run_scenario_analysis(
    base_config: SimulationConfig,
    scenarios: List[ScenarioDefinition],
) -> Tuple[pd.DataFrame, Dict[str, SimulationResult]]:
    """Run all configured scenarios with a common random seed and return comparison table and results."""
    rows = []
    results: Dict[str, SimulationResult] = {}

    for scen in scenarios:
        scen_cfg = build_scenario_config(base_config, scen)
        res = run_monte_carlo_simulation(scen_cfg)
        results[scen.name] = res
        st = res.stats
        rows.append(
            {
                "Scenario": scen.name,
                "Classification": "Illustrative Scenario" if scen.is_illustrative else "Baseline Configuration",
                "Mean Net Income": st.mean,
                "Median Net Income": st.median,
                "Standard Deviation": st.std,
                "Probability of Financial Loss": st.prob_loss,
                "5th Percentile": st.p05,
                "95th Percentile": st.p95,
                "Yield Factor": scen.yield_multiplier,
                "Price Factor": scen.price_multiplier,
                "Cost Factor": scen.cost_multiplier,
            }
        )

    return pd.DataFrame(rows), results

def run_yield_cost_benchmarks(
    price_pool: np.ndarray,
    yields: Tuple[float, ...] = (700.0,),
    costs: Tuple[float, ...] = (16_000.0, 20_000.0, 24_000.0),
    n_iterations: int = 10_000,
    seed: int = 42,
) -> pd.DataFrame:
    """Run Paper Table III yield x cost empirical benchmarks with common price draws."""
    prices = np.asarray(price_pool, dtype=float)
    prices = prices[np.isfinite(prices) & (prices > 0)]
    if prices.size == 0:
        raise ValueError("Empirical price pool must contain at least one positive price.")

    rows = []
    for y_val in yields:
        for c_val in costs:
            cfg = SimulationConfig(
                n_iterations=n_iterations,
                seed=seed,
                yield_dist=DistributionSpec(
                    variable_name="Marketable Copra Yield (kg/cycle)",
                    dist_type="fixed",
                    params={"value": float(y_val)},
                    basis="scenario",
                ),
                price_dist=DistributionSpec(
                    variable_name="Farmgate Selling Price (PHP/kg)",
                    dist_type="empirical",
                    params={"data": prices.tolist()},
                    basis="historical",
                    enforce_positive=True,
                ),
                cost_mode="total",
                total_cost_dist=DistributionSpec(
                    variable_name="Total Production Cost (PHP/cycle)",
                    dist_type="fixed",
                    params={"value": float(c_val)},
                    basis="scenario",
                ),
            )
            res = run_monte_carlo_simulation(cfg)
            st = res.stats
            be_price = float(c_val / y_val)
            exact_ni = y_val * prices - c_val
            exact_loss = float(np.mean(exact_ni < 0.0))
            exact_mean = float(np.mean(exact_ni))
            rows.append(
                {
                    "Yield (kg/cycle)": float(y_val),
                    "Cost (PHP)": float(c_val),
                    "Break-Even (PHP/kg)": be_price,
                    "Mean NI (PHP)": st.mean,
                    "Exact Mean NI (PHP)": exact_mean,
                    "P5 (PHP)": st.p05,
                    "P95 (PHP)": st.p95,
                    "MC Loss (%)": st.prob_loss * 100.0,
                    "Exact Loss (%)": exact_loss * 100.0,
                }
            )
    return pd.DataFrame(rows)

def run_pool_sensitivity(
    price_df: pd.DataFrame,
    muni_col: str = "municipality",
    year_col: str = "year",
    price_col: str = "copra_price",
    yield_kg: float = 700.0,
    n_iterations: int = 10_000,
    seed: int = 42,
) -> pd.DataFrame:
    """Run Paper Table IV sensitivity checks across empirical municipal price pools."""
    df = price_df.copy()
    df[price_col] = pd.to_numeric(df[price_col], errors="coerce")
    df[year_col] = pd.to_numeric(df[year_col], errors="coerce")
    df = df.dropna(subset=[price_col])
    df = df[df[price_col] > 0]

    sv_mask = df[muni_col].astype(str).str.lower().str.contains("san vicente") & (df[year_col] == 2021)
    pools = [
        ("Full 2016–2025", df[price_col].to_numpy(dtype=float), 20_000.0),
        ("Excl. San Vicente 2021 Outlier", df.loc[~sv_mask, price_col].to_numpy(dtype=float), 20_000.0),
        ("Pre-2025 (2016–2024)", df.loc[df[year_col] <= 2024, price_col].to_numpy(dtype=float), 20_000.0),
        ("Recent Window (2021–2025)", df.loc[df[year_col] >= 2021, price_col].to_numpy(dtype=float), 20_000.0),
        ("Pre-2025 (2016–2024)", df.loc[df[year_col] <= 2024, price_col].to_numpy(dtype=float), 24_000.0),
        ("Recent Window (2021–2025)", df.loc[df[year_col] >= 2021, price_col].to_numpy(dtype=float), 24_000.0),
    ]

    rows = []
    for label, arr, cost_val in pools:
        if arr.size == 0:
            continue
        cfg = SimulationConfig(
            n_iterations=n_iterations,
            seed=seed,
            yield_dist=DistributionSpec(
                variable_name="Marketable Copra Yield (kg/cycle)",
                dist_type="fixed",
                params={"value": float(yield_kg)},
                basis="scenario",
            ),
            price_dist=DistributionSpec(
                variable_name="Farmgate Selling Price (PHP/kg)",
                dist_type="empirical",
                params={"data": arr.tolist()},
                basis="historical",
                enforce_positive=True,
            ),
            cost_mode="total",
            total_cost_dist=DistributionSpec(
                variable_name="Total Production Cost (PHP/cycle)",
                dist_type="fixed",
                params={"value": float(cost_val)},
                basis="scenario",
            ),
        )
        res = run_monte_carlo_simulation(cfg)
        st = res.stats
        exact_loss = float(np.mean((yield_kg * arr - cost_val) < 0.0))
        rows.append(
            {
                "Price Pool": f"{label} (n={arr.size})",
                "Observations (n)": int(arr.size),
                "Cost (PHP)": float(cost_val),
                "Mean NI (PHP)": st.mean,
                "Std Dev (PHP)": st.std,
                "MC Loss (%)": st.prob_loss * 100.0,
                "Exact Loss (%)": exact_loss * 100.0,
            }
        )
    return pd.DataFrame(rows)
