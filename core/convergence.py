"""Numerical Convergence Analysis module for Copra Risk Analytics.

Evaluates numerical stability of Monte Carlo estimates as the number of iterations N
increases (e.g., 1,000; 5,000; 10,000; 25,000; 50,000; 100,000).

Important methodological distinction:
    Convergence indicates numerical stability of the Monte Carlo estimator under the
    chosen model assumptions; it does NOT establish empirical accuracy or validate
    the underlying probability distributions.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import List, Optional
import numpy as np
import pandas as pd

from core.simulation import SimulationConfig, run_monte_carlo_simulation


DEFAULT_CONVERGENCE_SIZES = [1_000, 5_000, 10_000, 25_000, 50_000]


@dataclass
class ConvergenceAssessment:
    """Result of numerical convergence analysis across increasing iteration counts."""

    table: pd.DataFrame
    tolerance_pct: float
    is_converged: bool
    summary_text: str
    methodological_caution: str


def run_convergence_analysis(
    base_config: SimulationConfig,
    iteration_sizes: Optional[List[int]] = None,
    tolerance_pct: float = 0.50,
    include_100k: bool = False,
) -> ConvergenceAssessment:
    """Run convergence testing across increasing simulation sizes using consistent inputs & seed."""
    if iteration_sizes is None:
        sizes = list(DEFAULT_CONVERGENCE_SIZES)
        if (include_100k or base_config.n_iterations >= 100_000) and 100_000 not in sizes:
            sizes.append(100_000)
        if base_config.n_iterations >= 250_000 and 250_000 not in sizes:
            sizes.append(250_000)
        if base_config.n_iterations > 100_000 and base_config.n_iterations not in sizes:
            sizes.append(int(base_config.n_iterations))
        sizes = sorted(set(sizes))
    else:
        sizes = sorted(set(int(s) for s in iteration_sizes if s >= 1_000))

    # Execute ONE master simulation at max(sizes) and evaluate prefix checkpoints
    # (common random stream: ~2x faster and statistically smoother convergence diagnostics).
    max_n = sizes[-1]
    master_cfg = deepcopy(base_config)
    master_cfg.n_iterations = max_n
    master_res = run_monte_carlo_simulation(master_cfg)
    master_ni = master_res.dataframe["Net Income"].to_numpy()
    master_gr = master_res.dataframe["Simulated Gross Revenue"].to_numpy()
    master_cost = master_res.dataframe["Total Production Cost"].to_numpy()

    from core.statistics import compute_simulation_statistics

    rows = []
    prev_mean = None
    prev_std = None
    prev_loss = None

    for n in sizes:
        st = compute_simulation_statistics(
            master_ni[:n],
            confidence_level=base_config.confidence_level,
            gross_revenue=master_gr[:n],
            total_cost=master_cost[:n],
        )

        delta_mean = np.nan if prev_mean is None else (st.mean - prev_mean)
        rel_delta_mean_pct = (
            np.nan
            if prev_mean is None or abs(prev_mean) < 1e-9
            else abs(st.mean - prev_mean) / abs(prev_mean) * 100.0
        )
        delta_std = np.nan if prev_std is None else (st.std - prev_std)
        delta_loss_pp = np.nan if prev_loss is None else (st.prob_loss - prev_loss) * 100.0

        rows.append(
            {
                "Iterations (N)": n,
                "Mean Net Income": st.mean,
                "Standard Deviation": st.std,
                "Probability of Financial Loss": st.prob_loss,
                "Monte Carlo Standard Error (MCSE)": st.mcse,
                "Delta Mean (PHP)": delta_mean,
                "Relative Mean Change (%)": rel_delta_mean_pct,
                "Delta Std Dev (PHP)": delta_std,
                "Delta Loss Prob (pp)": delta_loss_pp,
                "Runtime (s)": round(master_res.runtime_seconds * (n / max_n), 4),
            }
        )
        prev_mean = st.mean
        prev_std = st.std
        prev_loss = st.prob_loss

    df = pd.DataFrame(rows)

    if len(df) >= 2:
        last_rel_change = df["Relative Mean Change (%)"].iloc[-1]
        last_mcse = df["Monte Carlo Standard Error (MCSE)"].iloc[-1]
        last_n = int(df["Iterations (N)"].iloc[-1])
        is_converged = bool(np.isfinite(last_rel_change) and last_rel_change <= tolerance_pct)
        if is_converged:
            summary = (
                f"Numerically stable at N = {last_n:,}: the relative change in Mean Net Income "
                f"between the two largest runs is {last_rel_change:.3f}% (within the {tolerance_pct:.2f}% "
                f"tolerance), with MCSE = PHP {last_mcse:,.2f}."
            )
        else:
            summary = (
                f"Not yet within the {tolerance_pct:.2f}% tolerance at N = {last_n:,}: relative "
                f"change in Mean Net Income was {last_rel_change:.3f}% (MCSE = PHP {last_mcse:,.2f}). "
                f"Consider increasing the number of iterations for tighter numerical precision."
            )
    else:
        is_converged = False
        summary = "At least two iteration sizes are required to evaluate numerical convergence."

    caution = (
        "Methodological Note: Numerical convergence indicates only that the Monte Carlo sampling "
        "error (MCSE) has stabilized under the configured probability distributions. It does NOT "
        "prove empirical accuracy or validate that the input assumptions represent actual Camarines "
        "Norte farm outcomes."
    )

    return ConvergenceAssessment(
        table=df,
        tolerance_pct=tolerance_pct,
        is_converged=is_converged,
        summary_text=summary,
        methodological_caution=caution,
    )
