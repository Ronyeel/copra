"""Scenario Analysis module for Copra Risk Analytics.

Implements six configurable scenarios:
    1. Typical Scenario (Baseline)
    2. Favorable Scenario (Higher yield, higher price, lower costs)
    3. Unfavorable Scenario (Lower yield, lower price, higher costs)
    4. Price Sensitivity Scenario (Price shifted, other inputs at baseline)
    5. Yield Sensitivity Scenario (Yield shifted, other inputs at baseline)
    6. Combined Uncertainty Scenario (Simultaneous shift/dispersion in yield, price, costs)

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
            description="Simultaneous adverse shift (yield -10%, price -10%, cost +10%) with widened variability (+25% dispersion).",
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
