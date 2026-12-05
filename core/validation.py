"""Model Verification and Validation module for Copra Risk Analytics.

Implements all four verification/validation pillars from the research paper:
    A. Mathematical Verification (Known deterministic test case: Y=300, P=60, C=12000 -> GR=18000, NI=6000)
    B. Input Validation (Domain constraints, parameter consistency, valid iteration count)
    C. Computational Verification (Reproducibility, output shape, domain bounds, probability bounds)
    D. Empirical Validation (Only when independent historical farm-level income observations are provided)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd
from scipy import stats

from core.mathematical_model import compute_gross_revenue, compute_net_income
from core.simulation import (
    SimulationConfig,
    SimulationResult,
    run_monte_carlo_simulation,
    validate_simulation_config,
)


UNAVAILABLE_EMPIRICAL_STATEMENT = (
    "Empirical validation could not be conducted due to insufficient independent "
    "farm-level income observations. The model was evaluated through computational "
    "verification, input assessment, sensitivity analysis, and numerical convergence testing."
)


@dataclass
class MathematicalVerificationResult:
    """Result of the known analytical test case."""

    yield_kg: float
    price_php: float
    production_cost_php: float
    expected_gross_revenue: float
    computed_gross_revenue: float
    expected_net_income: float
    computed_net_income: float
    passed: bool
    message: str


def run_mathematical_verification() -> MathematicalVerificationResult:
    """Execute the paper's known analytical test case:
        Yield = 300 kg, Selling Price = PHP 60/kg, Production Cost = PHP 12,000
        Expected Gross Revenue = PHP 18,000
        Expected Net Income = PHP 6,000
    """
    y = 300.0
    p = 60.0
    c = 12_000.0
    expected_gr = 18_000.0
    expected_ni = 6_000.0

    computed_gr = float(compute_gross_revenue(y, p))
    computed_ni = float(compute_net_income(computed_gr, c))

    passed = bool(
        np.isclose(computed_gr, expected_gr, atol=1e-9)
        and np.isclose(computed_ni, expected_ni, atol=1e-9)
    )
    msg = (
        "PASS: Computed Gross Revenue (PHP 18,000.00) and Net Income (PHP 6,000.00) match exact analytical values."
        if passed
        else "FAIL: Computed values deviate from expected analytical test case."
    )
    return MathematicalVerificationResult(
        yield_kg=y,
        price_php=p,
        production_cost_php=c,
        expected_gross_revenue=expected_gr,
        computed_gross_revenue=computed_gr,
        expected_net_income=expected_ni,
        computed_net_income=computed_ni,
        passed=passed,
        message=msg,
    )


def run_input_validation_checks(config: SimulationConfig) -> pd.DataFrame:
    """Run structured input validation checks on a SimulationConfig."""
    errors = validate_simulation_config(config)
    checks = [
        (
            "Valid Simulation Count (1,000 to 1,000,000)",
            1_000 <= config.n_iterations <= 1_000_000,
            f"Configured N = {config.n_iterations:,}",
        ),
        (
            "Valid Nonnegative Random Seed",
            isinstance(config.seed, int) and config.seed >= 0,
            f"Configured seed = {config.seed}",
        ),
        (
            "No Cost Double-Counting",
            config.cost_mode in ("itemized", "total"),
            f"Active cost mode: '{config.cost_mode}' (mutually exclusive)",
        ),
        (
            "Distribution Parameters & Domain Bounds (Y>=0, P>0, C>=0)",
            len([e for e in errors if "Number of iterations" not in e and "Random seed" not in e]) == 0,
            "All active distribution parameters passed validation." if not errors else "; ".join(errors),
        ),
        (
            "Reference Farm & Unit Consistency",
            bool(config.farm.farm_id.strip()) and bool(config.farm.production_cycle.strip()),
            f"Farm: {config.farm.farm_id} | Cycle: {config.farm.production_cycle} | Units: kg/cycle, PHP/kg, PHP/cycle",
        ),
    ]
    return pd.DataFrame(
        [
            {"Check": name, "Status": "PASS" if ok else "FAIL", "Details": detail}
            for name, ok, detail in checks
        ]
    )


def run_computational_verification(config: SimulationConfig) -> pd.DataFrame:
    """Execute automated computational verification checks on the simulation engine."""
    from copy import deepcopy

    test_cfg = deepcopy(config)
    test_cfg.n_iterations = min(max(config.n_iterations, 1_000), 5_000)

    res1 = run_monte_carlo_simulation(test_cfg)
    res2 = run_monte_carlo_simulation(test_cfg)
    df = res1.dataframe

    reproducible = bool(np.allclose(df["Net Income"].to_numpy(), res2.dataframe["Net Income"].to_numpy(), atol=0.0))
    dims_ok = len(df) == test_cfg.n_iterations and df.shape[1] == 11
    yield_nonneg = bool(np.all(df["Simulated Yield"].to_numpy() >= 0.0))
    price_pos = bool(np.all(df["Simulated Selling Price"].to_numpy() > 0.0))
    cost_nonneg = bool(np.all(df["Total Production Cost"].to_numpy() >= 0.0))
    formula_ok = bool(
        np.allclose(
            df["Net Income"].to_numpy(),
            df["Simulated Yield"].to_numpy() * df["Simulated Selling Price"].to_numpy()
            - df["Total Production Cost"].to_numpy(),
            atol=1e-6,
        )
    )
    prob_sum = res1.stats.prob_loss + res1.stats.prob_positive + res1.stats.prob_breakeven
    prob_ok = bool(np.isclose(prob_sum, 1.0, atol=1e-9)) and (0.0 <= res1.stats.prob_loss <= 1.0)
    mcse_ok = bool(np.isclose(res1.stats.mcse, res1.stats.std / np.sqrt(test_cfg.n_iterations), atol=1e-9))

    checks = [
        ("Random Seed Reproducibility", reproducible, f"Two identical runs with seed={test_cfg.seed} produced bit-exact Net Income arrays."),
        ("Simulation Output Dimensions", dims_ok, f"Generated {len(df):,} rows x {df.shape[1]} structured columns."),
        ("Nonnegative Yield Constraint (Y >= 0)", yield_nonneg, f"Min simulated yield = {df['Simulated Yield'].min():.2f} kg/cycle."),
        ("Positive Selling Price Constraint (P > 0)", price_pos, f"Min simulated price = PHP {df['Simulated Selling Price'].min():.2f}/kg."),
        ("Nonnegative Production Cost Constraint (C >= 0)", cost_nonneg, f"Min simulated cost = PHP {df['Total Production Cost'].min():.2f}/cycle."),
        ("Vectorized Formula Identity (NI = Y*P - C)", formula_ok, "Verified across all simulated iterations within 1e-6 tolerance."),
        ("Probability Partition Consistency", prob_ok, f"P(NI<0) + P(NI==0) + P(NI>0) = {prob_sum:.6f}."),
        ("Monte Carlo Standard Error Formula (SD / sqrt(N))", mcse_ok, f"MCSE = PHP {res1.stats.mcse:,.4f} vs SD = PHP {res1.stats.std:,.4f}."),
    ]
    return pd.DataFrame(
        [
            {"Verification Test": name, "Status": "PASS" if ok else "FAIL", "Details": detail}
            for name, ok, detail in checks
        ]
    )


def run_empirical_validation(
    sim_result: SimulationResult,
    observed_income: Optional[np.ndarray],
    min_observations: int = 10,
) -> Dict[str, Any]:
    """Compare simulated net income against independent observed farm-level net income if available."""
    if observed_income is None:
        return {
            "performed": False,
            "message": UNAVAILABLE_EMPIRICAL_STATEMENT,
            "comparison_df": pd.DataFrame(),
            "ks_stat": None,
            "ks_pvalue": None,
            "mw_stat": None,
            "mw_pvalue": None,
        }

    obs = np.asarray(observed_income, dtype=float)
    obs = obs[np.isfinite(obs)]
    if obs.size < min_observations:
        return {
            "performed": False,
            "message": UNAVAILABLE_EMPIRICAL_STATEMENT + f" (Provided n={obs.size}; minimum {min_observations} required.)",
            "comparison_df": pd.DataFrame(),
            "ks_stat": None,
            "ks_pvalue": None,
            "mw_stat": None,
            "mw_pvalue": None,
        }

    sim = sim_result.dataframe["Net Income"].to_numpy()
    ks_stat, ks_p = stats.ks_2samp(obs, sim)
    mw_stat, mw_p = stats.mannwhitneyu(obs, sim, alternative="two-sided")

    obs_mean, sim_mean = float(np.mean(obs)), float(np.mean(sim))
    obs_med, sim_med = float(np.median(obs)), float(np.median(sim))
    obs_std, sim_std = float(np.std(obs, ddof=1)), float(np.std(sim, ddof=1))
    obs_p05, sim_p05 = float(np.percentile(obs, 5)), float(np.percentile(sim, 5))
    obs_p95, sim_p95 = float(np.percentile(obs, 95)), float(np.percentile(sim, 95))
    obs_loss, sim_loss = float(np.mean(obs < 0)), float(np.mean(sim < 0))

    comp_df = pd.DataFrame(
        [
            {"Metric": "Sample Size (n)", "Observed": float(obs.size), "Simulated": float(sim.size), "Difference (Sim - Obs)": float(sim.size - obs.size)},
            {"Metric": "Mean Net Income (PHP)", "Observed": obs_mean, "Simulated": sim_mean, "Difference (Sim - Obs)": sim_mean - obs_mean},
            {"Metric": "Median Net Income (PHP)", "Observed": obs_med, "Simulated": sim_med, "Difference (Sim - Obs)": sim_med - obs_med},
            {"Metric": "Standard Deviation (PHP)", "Observed": obs_std, "Simulated": sim_std, "Difference (Sim - Obs)": sim_std - obs_std},
            {"Metric": "5th Percentile (PHP)", "Observed": obs_p05, "Simulated": sim_p05, "Difference (Sim - Obs)": sim_p05 - obs_p05},
            {"Metric": "95th Percentile (PHP)", "Observed": obs_p95, "Simulated": sim_p95, "Difference (Sim - Obs)": sim_p95 - obs_p95},
            {"Metric": "Probability of Financial Loss", "Observed": obs_loss, "Simulated": sim_loss, "Difference (Sim - Obs)": sim_loss - obs_loss},
        ]
    )

    return {
        "performed": True,
        "message": (
            f"Empirical comparison conducted against n={obs.size} independent farm-level income "
            f"observations. Two-sample KS statistic = {ks_stat:.4f} (p = {ks_p:.4f}); "
            f"Mann-Whitney U p-value = {mw_p:.4f}. Interpret alongside sample size, period alignment, "
            f"and farm-level comparability."
        ),
        "comparison_df": comp_df,
        "ks_stat": float(ks_stat),
        "ks_pvalue": float(ks_p),
        "mw_stat": float(mw_stat),
        "mw_pvalue": float(mw_p),
    }
