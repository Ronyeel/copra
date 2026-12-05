"""Sensitivity Analysis module for Copra Risk Analytics.

Implements:
    A. One-at-a-time (OAT) sensitivity analysis across Copra Yield, Selling Price, and Production Costs.
    B. Combined (two-way) sensitivity analysis varying two inputs simultaneously.
    C. Tornado chart computation quantifying net income swing from low to high input perturbations.
    D. Correlation analysis (Spearman rank correlation and Pearson correlation) between
       simulated inputs and Net Income.

Important methodological notes:
    - Correlation is not necessarily causation.
    - Independent sampling is the default unless the researcher explicitly enables
      Gaussian copula dependence supported by empirical data.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Dict, List, Tuple
import numpy as np
import pandas as pd
from scipy import stats

from core.scenarios import scale_distribution_spec
from core.simulation import SimulationConfig, SimulationResult, run_monte_carlo_simulation


def run_oat_sensitivity(
    base_config: SimulationConfig,
    pct_changes: List[float] = (-0.30, -0.20, -0.10, 0.0, 0.10, 0.20, 0.30),
    n_iterations_override: int | None = None,
) -> pd.DataFrame:
    """One-at-a-time sensitivity analysis changing one variable while holding others at baseline."""
    cfg_template = deepcopy(base_config)
    if n_iterations_override is not None:
        cfg_template.n_iterations = n_iterations_override

    rows = []
    for var_key, var_label in [
        ("yield", "Copra Yield"),
        ("price", "Farmgate Selling Price"),
        ("cost", "Total Production Cost"),
    ]:
        for pct in pct_changes:
            factor = 1.0 + pct
            if factor <= 0:
                continue
            cfg = deepcopy(cfg_template)
            if var_key == "yield":
                cfg.yield_dist = scale_distribution_spec(cfg.yield_dist, factor)
            elif var_key == "price":
                cfg.price_dist = scale_distribution_spec(cfg.price_dist, factor)
            elif var_key == "cost":
                if cfg.cost_mode == "itemized":
                    cfg.labor_dist = scale_distribution_spec(cfg.labor_dist, factor)
                    cfg.harvesting_dist = scale_distribution_spec(cfg.harvesting_dist, factor)
                    cfg.drying_dist = scale_distribution_spec(cfg.drying_dist, factor)
                    cfg.transportation_dist = scale_distribution_spec(cfg.transportation_dist, factor)
                    cfg.other_dist = scale_distribution_spec(cfg.other_dist, factor)
                else:
                    cfg.total_cost_dist = scale_distribution_spec(cfg.total_cost_dist, factor)

            res = run_monte_carlo_simulation(cfg)
            rows.append(
                {
                    "Input Variable": var_label,
                    "Change (%)": round(pct * 100, 1),
                    "Multiplier": factor,
                    "Mean Net Income": res.stats.mean,
                    "Median Net Income": res.stats.median,
                    "Probability of Loss": res.stats.prob_loss,
                    "5th Percentile": res.stats.p05,
                }
            )
    return pd.DataFrame(rows)


def compute_tornado_data(
    base_config: SimulationConfig,
    swing_pct: float = 0.20,
    n_iterations_override: int | None = None,
) -> Tuple[float, pd.DataFrame]:
    """Compute Tornado chart swing data (+/- swing_pct around baseline) for each input variable."""
    cfg_template = deepcopy(base_config)
    if n_iterations_override is not None:
        cfg_template.n_iterations = n_iterations_override

    base_res = run_monte_carlo_simulation(cfg_template)
    base_mean = base_res.stats.mean

    variables: List[Tuple[str, str]] = [
        ("yield", "Marketable Copra Yield"),
        ("price", "Farmgate Selling Price"),
    ]
    if cfg_template.cost_mode == "itemized":
        variables.extend(
            [
                ("labor", "Labor Cost"),
                ("harvesting", "Harvesting Cost"),
                ("drying", "Drying Cost"),
                ("transportation", "Transportation Cost"),
                ("other", "Other Production Costs"),
            ]
        )
    else:
        variables.append(("total_cost", "Total Production Cost"))

    low_factor = max(0.05, 1.0 - swing_pct)
    high_factor = 1.0 + swing_pct

    rows = []
    for key, label in variables:
        def _run_with_factor(factor: float) -> float:
            cfg = deepcopy(cfg_template)
            attr_map = {
                "yield": "yield_dist",
                "price": "price_dist",
                "labor": "labor_dist",
                "harvesting": "harvesting_dist",
                "drying": "drying_dist",
                "transportation": "transportation_dist",
                "other": "other_dist",
                "total_cost": "total_cost_dist",
            }
            attr = attr_map[key]
            setattr(cfg, attr, scale_distribution_spec(getattr(cfg, attr), factor))
            return run_monte_carlo_simulation(cfg).stats.mean

        low_mean = _run_with_factor(low_factor)
        high_mean = _run_with_factor(high_factor)
        rows.append(
            {
                "Input Variable": label,
                "Low Case Mean": low_mean,
                "High Case Mean": high_mean,
                "Low Delta": low_mean - base_mean,
                "High Delta": high_mean - base_mean,
                "Total Swing": abs(high_mean - low_mean),
            }
        )

    df = pd.DataFrame(rows).sort_values("Total Swing", ascending=True).reset_index(drop=True)
    return base_mean, df


def run_combined_sensitivity(
    base_config: SimulationConfig,
    yield_changes: List[float] = (-0.20, -0.10, 0.0, 0.10, 0.20),
    price_changes: List[float] = (-0.20, -0.10, 0.0, 0.10, 0.20),
    cost_change: float = 0.0,
    n_iterations_override: int | None = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Two-way combined sensitivity analysis varying Yield and Price simultaneously (at fixed cost shift).

    Returns (mean_income_pivot, prob_loss_pivot).
    """
    cfg_template = deepcopy(base_config)
    if n_iterations_override is not None:
        cfg_template.n_iterations = n_iterations_override

    cost_factor = 1.0 + cost_change
    mean_grid = np.zeros((len(yield_changes), len(price_changes)), dtype=float)
    loss_grid = np.zeros((len(yield_changes), len(price_changes)), dtype=float)

    for i, y_pct in enumerate(yield_changes):
        for j, p_pct in enumerate(price_changes):
            cfg = deepcopy(cfg_template)
            cfg.yield_dist = scale_distribution_spec(cfg.yield_dist, 1.0 + y_pct)
            cfg.price_dist = scale_distribution_spec(cfg.price_dist, 1.0 + p_pct)
            if cost_change != 0.0:
                if cfg.cost_mode == "itemized":
                    cfg.labor_dist = scale_distribution_spec(cfg.labor_dist, cost_factor)
                    cfg.harvesting_dist = scale_distribution_spec(cfg.harvesting_dist, cost_factor)
                    cfg.drying_dist = scale_distribution_spec(cfg.drying_dist, cost_factor)
                    cfg.transportation_dist = scale_distribution_spec(cfg.transportation_dist, cost_factor)
                    cfg.other_dist = scale_distribution_spec(cfg.other_dist, cost_factor)
                else:
                    cfg.total_cost_dist = scale_distribution_spec(cfg.total_cost_dist, cost_factor)
            res = run_monte_carlo_simulation(cfg)
            mean_grid[i, j] = res.stats.mean
            loss_grid[i, j] = res.stats.prob_loss

    y_labels = [f"Yield {p*100:+.0f}%" for p in yield_changes]
    p_labels = [f"Price {p*100:+.0f}%" for p in price_changes]

    return (
        pd.DataFrame(mean_grid, index=y_labels, columns=p_labels),
        pd.DataFrame(loss_grid, index=y_labels, columns=p_labels),
    )


def compute_correlation_analysis(result: SimulationResult) -> pd.DataFrame:
    """Compute Spearman rank and Pearson correlations between simulated inputs and Net Income.

    Handles constant (fixed) inputs gracefully without raising NaN warnings.
    """
    df = result.dataframe
    ni = df["Net Income"].to_numpy()

    candidates = [
        ("Simulated Yield", "Marketable Copra Yield"),
        ("Simulated Selling Price", "Farmgate Selling Price"),
        ("Total Production Cost", "Total Production Cost"),
    ]
    if result.config.cost_mode == "itemized":
        candidates.extend(
            [
                ("Simulated Labor Cost", "Labor Cost"),
                ("Simulated Harvesting Cost", "Harvesting Cost"),
                ("Simulated Drying Cost", "Drying Cost"),
                ("Simulated Transportation Cost", "Transportation Cost"),
                ("Simulated Other Costs", "Other Production Costs"),
            ]
        )

    rows = []
    for col, label in candidates:
        x = df[col].to_numpy()
        if np.std(x) < 1e-12 or np.std(ni) < 1e-12:
            rows.append(
                {
                    "Input Variable": label,
                    "Spearman Rank Correlation (rho)": 0.0,
                    "Pearson Correlation (r)": 0.0,
                    "Squared Rank Correlation (Approx. Share)": 0.0,
                    "Note": "Constant (fixed) input — zero variance.",
                }
            )
            continue

        rho, _ = stats.spearmanr(x, ni)
        r, _ = stats.pearsonr(x, ni)
        rows.append(
            {
                "Input Variable": label,
                "Spearman Rank Correlation (rho)": float(rho),
                "Pearson Correlation (r)": float(r),
                "Squared Rank Correlation (Approx. Share)": float(rho ** 2),
                "Note": "Statistical association in simulated outputs (not necessarily causal).",
            }
        )

    out_df = pd.DataFrame(rows)
    out_df["Abs Spearman"] = out_df["Spearman Rank Correlation (rho)"].abs()
    out_df = out_df.sort_values("Abs Spearman", ascending=False).drop(columns=["Abs Spearman"]).reset_index(drop=True)
    return out_df
