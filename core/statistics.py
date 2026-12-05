"""Statistical measures and risk metrics for Monte Carlo simulation outputs.

Calculates all 16 required statistical measures from the research methodology:
    1.  Mean Net Income
    2.  Median Net Income
    3.  Standard Deviation (sample variability of simulated outcomes)
    4.  Minimum Net Income
    5.  Maximum Net Income
    6.  5th Percentile
    7.  10th Percentile
    8.  25th Percentile
    9.  75th Percentile
    10. 90th Percentile
    11. 95th Percentile
    12. Probability of Financial Loss: P(NI < 0)
    13. Probability of Positive Income: P(NI > 0)
    14. Monte Carlo Standard Error: MCSE = Standard Deviation / sqrt(N)
    15. Confidence Interval of Estimated Mean Net Income
    16. Expected Shortfall under the lower 5% income outcomes (CVaR_5%)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple
import math
import numpy as np
import pandas as pd
from scipy import stats


@dataclass
class SimulationStatistics:
    """Comprehensive statistical summary of simulated Net Income outcomes."""

    n_iterations: int
    mean: float
    median: float
    std: float
    min_val: float
    max_val: float
    p05: float
    p10: float
    p25: float
    p75: float
    p90: float
    p95: float
    prob_loss: float
    prob_positive: float
    prob_breakeven: float
    mcse: float
    confidence_level: float
    ci_lower: float
    ci_upper: float
    expected_shortfall_5pct: float
    skewness: float
    kurtosis: float
    mean_gross_revenue: float = 0.0
    mean_production_cost: float = 0.0
    breakeven_price: float = 0.0

    def to_descriptive_table(self) -> pd.DataFrame:
        """Return Descriptive Statistics table."""
        rows = [
            ("Mean Net Income", self.mean, "PHP/cycle"),
            ("Median Net Income", self.median, "PHP/cycle"),
            ("Standard Deviation (Outcome Variability)", self.std, "PHP/cycle"),
            ("Minimum Net Income", self.min_val, "PHP/cycle"),
            ("Maximum Net Income", self.max_val, "PHP/cycle"),
            ("5th Percentile", self.p05, "PHP/cycle"),
            ("10th Percentile", self.p10, "PHP/cycle"),
            ("25th Percentile (Q1)", self.p25, "PHP/cycle"),
            ("75th Percentile (Q3)", self.p75, "PHP/cycle"),
            ("90th Percentile", self.p90, "PHP/cycle"),
            ("95th Percentile", self.p95, "PHP/cycle"),
            ("Skewness", self.skewness, "Dimensionless"),
            ("Excess Kurtosis", self.kurtosis, "Dimensionless"),
        ]
        return pd.DataFrame(rows, columns=["Metric", "Value", "Unit"])

    def to_risk_table(self) -> pd.DataFrame:
        """Return Financial Risk & Simulation Reliability Metrics table."""
        ci_pct = int(round(self.confidence_level * 100))
        rows = [
            ("Probability of Financial Loss P(NI < 0)", self.prob_loss, "Probability"),
            ("Probability of Positive Income P(NI > 0)", self.prob_positive, "Probability"),
            ("Probability of Breaking Even P(NI = 0)", self.prob_breakeven, "Probability"),
            ("Expected Shortfall (Lower 5% Outcomes)", self.expected_shortfall_5pct, "PHP/cycle"),
            ("Mean Gross Revenue", self.mean_gross_revenue, "PHP/cycle"),
            ("Mean Production Cost", self.mean_production_cost, "PHP/cycle"),
            ("Break-Even Selling Price", self.breakeven_price, "PHP/kg"),
            ("Monte Carlo Standard Error (MCSE = SD / sqrt(N))", self.mcse, "PHP/cycle"),
            (f"{ci_pct}% CI of Estimated Mean (Lower Bound)", self.ci_lower, "PHP/cycle"),
            (f"{ci_pct}% CI of Estimated Mean (Upper Bound)", self.ci_upper, "PHP/cycle"),
        ]
        return pd.DataFrame(rows, columns=["Metric", "Value", "Unit"])

    def to_table(self) -> pd.DataFrame:
        """Return combined structured DataFrame of all statistical & risk measures."""
        ci_pct = int(round(self.confidence_level * 100))
        rows = [
            ("Simulation Iterations (N)", f"{self.n_iterations:,}", "Count"),
            ("Mean Net Income", self.mean, "PHP/cycle"),
            ("Median Net Income", self.median, "PHP/cycle"),
            ("Standard Deviation (Outcome Variability)", self.std, "PHP/cycle"),
            ("Minimum Net Income", self.min_val, "PHP/cycle"),
            ("Maximum Net Income", self.max_val, "PHP/cycle"),
            ("5th Percentile", self.p05, "PHP/cycle"),
            ("10th Percentile", self.p10, "PHP/cycle"),
            ("25th Percentile (Q1)", self.p25, "PHP/cycle"),
            ("75th Percentile (Q3)", self.p75, "PHP/cycle"),
            ("90th Percentile", self.p90, "PHP/cycle"),
            ("95th Percentile", self.p95, "PHP/cycle"),
            ("Probability of Financial Loss P(NI < 0)", self.prob_loss, "Probability"),
            ("Probability of Positive Income P(NI > 0)", self.prob_positive, "Probability"),
            ("Probability of Breaking Even P(NI = 0)", self.prob_breakeven, "Probability"),
            ("Expected Shortfall (Lower 5% Outcomes)", self.expected_shortfall_5pct, "PHP/cycle"),
            ("Mean Gross Revenue", self.mean_gross_revenue, "PHP/cycle"),
            ("Mean Production Cost", self.mean_production_cost, "PHP/cycle"),
            ("Break-Even Selling Price", self.breakeven_price, "PHP/kg"),
            ("Monte Carlo Standard Error (MCSE)", self.mcse, "PHP/cycle"),
            (f"{ci_pct}% CI of Mean (Lower Bound)", self.ci_lower, "PHP/cycle"),
            (f"{ci_pct}% CI of Mean (Upper Bound)", self.ci_upper, "PHP/cycle"),
            ("Skewness", self.skewness, "Dimensionless"),
            ("Excess Kurtosis", self.kurtosis, "Dimensionless"),
        ]
        return pd.DataFrame(rows, columns=["Metric", "Value", "Unit"])


def compute_simulation_statistics(
    net_income: np.ndarray,
    confidence_level: float = 0.95,
    gross_revenue: np.ndarray | None = None,
    total_cost: np.ndarray | None = None,
    yield_arr: np.ndarray | None = None,
) -> SimulationStatistics:
    """Compute all 16+ required statistical measures from simulated Net Income array."""
    arr = np.asarray(net_income, dtype=float)
    if arr.ndim != 1 or arr.size == 0:
        raise ValueError("net_income must be a non-empty 1D numeric array.")
    if not (0.0 < confidence_level < 1.0):
        raise ValueError("confidence_level must be strictly between 0 and 1.")

    n = int(arr.size)
    mean_val = float(np.mean(arr))
    median_val = float(np.median(arr))
    std_val = float(np.std(arr, ddof=1)) if n > 1 else 0.0
    min_val = float(np.min(arr))
    max_val = float(np.max(arr))

    p05, p10, p25, p75, p90, p95 = [
        float(x) for x in np.percentile(arr, [5, 10, 25, 75, 90, 95])
    ]

    prob_loss = float(np.mean(arr < 0.0))
    prob_positive = float(np.mean(arr > 0.0))
    prob_breakeven = float(np.mean(arr == 0.0))

    # Monte Carlo Standard Error: MCSE = Standard Deviation / sqrt(N)
    # Distinct from outcome Standard Deviation (std_val).
    mcse = std_val / math.sqrt(n)

    alpha = 1.0 - confidence_level
    if n > 1:
        crit = float(stats.t.ppf(1.0 - alpha / 2.0, df=n - 1))
    else:
        crit = 0.0
    ci_lower = mean_val - crit * mcse
    ci_upper = mean_val + crit * mcse

    # Expected Shortfall under the lower 5% income outcomes (CVaR at alpha=0.05)
    tail_outcomes = arr[arr <= p05]
    expected_shortfall = float(np.mean(tail_outcomes)) if tail_outcomes.size > 0 else p05

    skewness = float(stats.skew(arr, bias=False)) if n > 2 and std_val > 0 else 0.0
    kurtosis = float(stats.kurtosis(arr, bias=False)) if n > 3 and std_val > 0 else 0.0

    mean_gr = float(np.mean(gross_revenue)) if gross_revenue is not None and len(gross_revenue) > 0 else 0.0
    mean_cost = float(np.mean(total_cost)) if total_cost is not None and len(total_cost) > 0 else 0.0
    mean_yield = float(np.mean(yield_arr)) if yield_arr is not None and len(yield_arr) > 0 else 0.0
    breakeven = (mean_cost / mean_yield) if mean_yield > 0 else 0.0

    return SimulationStatistics(
        n_iterations=n,
        mean=mean_val,
        median=median_val,
        std=std_val,
        min_val=min_val,
        max_val=max_val,
        p05=p05,
        p10=p10,
        p25=p25,
        p75=p75,
        p90=p90,
        p95=p95,
        prob_loss=prob_loss,
        prob_positive=prob_positive,
        prob_breakeven=prob_breakeven,
        mcse=mcse,
        confidence_level=confidence_level,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        expected_shortfall_5pct=expected_shortfall,
        skewness=skewness,
        kurtosis=kurtosis,
        mean_gross_revenue=mean_gr,
        mean_production_cost=mean_cost,
        breakeven_price=breakeven,
    )


def compute_descriptive_stats(values: np.ndarray) -> Dict[str, float]:
    """Compute descriptive statistics for an uploaded historical dataset."""
    arr = np.asarray(values, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = int(arr.size)
    if n == 0:
        return {}
    mean_val = float(np.mean(arr))
    std_val = float(np.std(arr, ddof=1)) if n > 1 else 0.0
    q25, q50, q75 = [float(x) for x in np.percentile(arr, [25, 50, 75])]
    return {
        "Count (n)": n,
        "Mean": mean_val,
        "Median": q50,
        "Std Dev": std_val,
        "CV (%)": (std_val / mean_val * 100.0) if mean_val != 0 else np.nan,
        "Minimum": float(np.min(arr)),
        "25th Percentile": q25,
        "75th Percentile": q75,
        "IQR": q75 - q25,
        "Maximum": float(np.max(arr)),
        "Skewness": float(stats.skew(arr, bias=False)) if n > 2 and std_val > 0 else 0.0,
        "Excess Kurtosis": float(stats.kurtosis(arr, bias=False)) if n > 3 and std_val > 0 else 0.0,
    }
