"""Core mathematical model for Copra Farmer Income Risk Assessment.

Implements the exact deterministic and stochastic relationships from the research study:
    Gross Revenue:          GR = Y * P
    Total Production Cost:  C  = L + H + D + T + O
    Net Income:             NI = GR - C
    Monte Carlo Iteration:  NI_i = Y_i * P_i - C_i

All quantities refer to the same reference farm and production cycle:
    - Yield (Y): kg / cycle
    - Selling Price (P): PHP / kg
    - Costs (L, H, D, T, O, C): PHP / cycle
    - Gross Revenue (GR) & Net Income (NI): PHP / cycle
"""

from __future__ import annotations

from typing import Union
import numpy as np

Numeric = Union[float, int, np.ndarray]


def compute_gross_revenue(yield_kg: Numeric, price_php: Numeric) -> Numeric:
    """Compute Gross Revenue: GR = Y * P (PHP/cycle)."""
    if np.any(np.asarray(yield_kg) < 0):
        raise ValueError("Marketable copra yield (Y) must be nonnegative (>= 0 kg/cycle).")
    if np.any(np.asarray(price_php) <= 0):
        raise ValueError("Farmgate selling price (P) must be strictly positive (> 0 PHP/kg).")
    return yield_kg * price_php


def compute_total_production_cost(
    labor: Numeric,
    harvesting: Numeric,
    drying: Numeric,
    transportation: Numeric,
    other: Numeric,
) -> Numeric:
    """Compute Total Production Cost: C = L + H + D + T + O (PHP/cycle)."""
    components = {
        "Labor Cost (L)": labor,
        "Harvesting Cost (H)": harvesting,
        "Drying Cost (D)": drying,
        "Transportation Cost (T)": transportation,
        "Other Production Costs (O)": other,
    }
    for name, val in components.items():
        if np.any(np.asarray(val) < 0):
            raise ValueError(f"{name} must be nonnegative (>= 0 PHP/cycle).")
    return labor + harvesting + drying + transportation + other


def compute_net_income(gross_revenue: Numeric, total_cost: Numeric) -> Numeric:
    """Compute Net Income: NI = GR - C (PHP/cycle)."""
    if np.any(np.asarray(total_cost) < 0):
        raise ValueError("Total production cost (C) must be nonnegative (>= 0 PHP/cycle).")
    return gross_revenue - total_cost


def compute_iteration_net_income(
    yield_kg: Numeric,
    price_php: Numeric,
    total_cost: Numeric,
) -> Numeric:
    """Compute Monte Carlo iteration Net Income: NI_i = Y_i * P_i - C_i."""
    gr = compute_gross_revenue(yield_kg, price_php)
    return compute_net_income(gr, total_cost)


def compute_breakeven_price(total_cost: Numeric, yield_kg: Numeric) -> Numeric:
    """Compute break-even farmgate selling price: BE = C / Y (PHP/kg)."""
    if np.any(np.asarray(total_cost) < 0):
        raise ValueError("Total production cost (C) must be nonnegative (>= 0 PHP/cycle).")
    if np.any(np.asarray(yield_kg) <= 0):
        raise ValueError("Marketable copra yield (Y) must be strictly positive (> 0 kg/cycle) for break-even price.")
    return total_cost / yield_kg
