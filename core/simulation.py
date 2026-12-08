"""Vectorized Monte Carlo Simulation Engine for Copra Income Risk Simulator."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
from typing import Callable, List, Literal, Optional
import time
import numpy as np
import pandas as pd
from scipy import stats

from core.distributions import DistributionSpec, sample_distribution, validate_distribution_spec
from core.mathematical_model import (
    compute_gross_revenue,
    compute_net_income,
    compute_total_production_cost,
)
from core.statistics import SimulationStatistics, compute_simulation_statistics

MIN_ITERATIONS = 1_000
MAX_ITERATIONS = 1_000_000
DEFAULT_ITERATIONS = 10_000
DEFAULT_SEED = 42

@dataclass
class FarmConfiguration:
    """Reference farm and production cycle definition.

    All Monte Carlo iterations refer to this same reference farm and production cycle.
    """

    farm_id: str = "Reference Farm CN-01"
    location: str = "Camarines Norte"
    farm_size_ha: Optional[float] = 10.0
    production_cycle: str = "Quarterly Harvest Cycle (90 Days)"
    observation_period: str = "2016–2025"
    notes: str = (
        "Camarines Norte reference farm configuration based on PCA consultations "
        "and 2016–2025 municipal farmgate price records (conditional on stated assumptions)."
    )

@dataclass
class SimulationConfig:
    """Complete reproducible configuration for a Monte Carlo simulation run."""

    farm: FarmConfiguration = field(default_factory=FarmConfiguration)
    n_iterations: int = DEFAULT_ITERATIONS
    seed: int = DEFAULT_SEED
    yield_dist: DistributionSpec = field(
        default_factory=lambda: DistributionSpec(
            variable_name="Marketable Copra Yield (kg/cycle)",
            dist_type="fixed",
            params={"value": 700.0},
            basis="assumption",
            notes="Average 700 kg/cycle calculated from one farmer's reported 2,800 kg annual output divided across four harvest cycles; equal allocation is used because cycle-specific yields were not recorded.",
            enforce_positive=False,
            unit="kg/cycle",
            source="Single Farmer Interview (self-reported annual output; converted to a cycle average)",
        )
    )
    price_dist: DistributionSpec = field(
        default_factory=lambda: DistributionSpec(
            variable_name="Farmgate Selling Price (PHP/kg)",
            dist_type="lognormal",
            params={"param_mode": "arithmetic", "mean": 34.84, "std": 13.55},
            basis="historical",
            notes="Exploratory log-normal parameterization based on PCA Camarines Norte office municipal price records (2016–2025); prices are interpreted as PHP/kg, and pool composition should be checked against the source workbook.",
            enforce_positive=True,
            unit="PHP/kg",
            source="Philippine Coconut Authority, Camarines Norte Office (2016–2025)",
        )
    )
    cost_mode: Literal["itemized", "total"] = "total"
    labor_dist: DistributionSpec = field(
        default_factory=lambda: DistributionSpec(
            variable_name="Labor Cost (PHP/cycle)",
            dist_type="triangular",
            params={"min": 5500.0, "mode": 6500.0, "max": 7800.0},
            basis="assumption",
            notes="Illustrative allocation only; itemized labor records were not collected. The available cost anchor is one farmer's aggregate estimate.",
            enforce_positive=False,
        )
    )
    harvesting_dist: DistributionSpec = field(
        default_factory=lambda: DistributionSpec(
            variable_name="Harvesting Cost (PHP/cycle)",
            dist_type="triangular",
            params={"min": 4000.0, "mode": 5000.0, "max": 6200.0},
            basis="assumption",
            notes="Illustrative allocation only; itemized harvesting records were not collected. The available cost anchor is one farmer's aggregate estimate.",
            enforce_positive=False,
        )
    )
    drying_dist: DistributionSpec = field(
        default_factory=lambda: DistributionSpec(
            variable_name="Drying Cost (PHP/cycle)",
            dist_type="triangular",
            params={"min": 3200.0, "mode": 4000.0, "max": 5000.0},
            basis="assumption",
            notes="Illustrative allocation only; itemized drying records were not collected. The available cost anchor is one farmer's aggregate estimate.",
            enforce_positive=False,
        )
    )
    transportation_dist: DistributionSpec = field(
        default_factory=lambda: DistributionSpec(
            variable_name="Transportation Cost (PHP/cycle)",
            dist_type="triangular",
            params={"min": 2200.0, "mode": 3000.0, "max": 3800.0},
            basis="assumption",
            notes="Illustrative allocation only; itemized transportation records were not collected. The available cost anchor is one farmer's aggregate estimate.",
            enforce_positive=False,
        )
    )
    other_dist: DistributionSpec = field(
        default_factory=lambda: DistributionSpec(
            variable_name="Other Production Costs (PHP/cycle)",
            dist_type="fixed",
            params={"value": 1500.0},
            basis="assumption",
            notes="Illustrative allocation only; itemized other costs were not collected. The available cost anchor is one farmer's aggregate estimate.",
            enforce_positive=False,
        )
    )
    total_cost_dist: DistributionSpec = field(
        default_factory=lambda: DistributionSpec(
            variable_name="Total Production Cost (PHP/cycle)",
            dist_type="triangular",
            params={"min": 16000.0, "mode": 20000.0, "max": 24000.0},
            basis="assumption",
            notes="PHP 20,000/cycle consultation anchor with ±20% bounds (PHP 16,000–24,000). Used when cost_mode='total'.",
            enforce_positive=False,
            unit="PHP/cycle",
            source="Single Farmer Interview (self-reported PHP 20,000 aggregate; ±20% illustrative range)",
        )
    )
    use_copula: bool = False
    copula_corr: Optional[List[List[float]]] = None
    confidence_level: float = 0.95

    def fingerprint(self) -> str:
        """Return a deterministic hash of all mathematical simulation inputs."""
        payload = {
            "n": self.n_iterations,
            "seed": self.seed,
            "cost_mode": self.cost_mode,
            "use_copula": self.use_copula,
            "copula_corr": self.copula_corr,
            "cl": self.confidence_level,
            "dists": [
                (s.variable_name, s.dist_type, s.params)
                for s in self.active_distributions()
            ],
        }
        raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]

    def active_distributions(self) -> List[DistributionSpec]:
        """Return the list of active DistributionSpecs (respecting cost_mode to prevent double-counting)."""
        specs = [self.yield_dist, self.price_dist]
        if self.cost_mode == "itemized":
            specs.extend(
                [
                    self.labor_dist,
                    self.harvesting_dist,
                    self.drying_dist,
                    self.transportation_dist,
                    self.other_dist,
                ]
            )
        else:
            specs.append(self.total_cost_dist)
        return specs

@dataclass
class SimulationResult:
    """Complete output of a Monte Carlo simulation experiment."""

    config: SimulationConfig
    timestamp: str
    dataframe: pd.DataFrame
    stats: SimulationStatistics
    runtime_seconds: float
    dependence_note: str
    simulation_id: str = ""

def validate_simulation_config(config: SimulationConfig) -> List[str]:
    """Validate all simulation parameters before execution."""
    errors: List[str] = []

    if not isinstance(config.n_iterations, int) or not (MIN_ITERATIONS <= config.n_iterations <= MAX_ITERATIONS):
        errors.append(
            f"Number of iterations must be an integer between {MIN_ITERATIONS:,} and {MAX_ITERATIONS:,}."
        )

    if not isinstance(config.seed, int) or config.seed < 0:
        errors.append("Random seed must be a nonnegative integer.")

    if not (0.50 <= config.confidence_level < 1.0):
        errors.append("Confidence level must be between 0.50 and 0.999.")

    if config.farm.farm_size_ha is not None and config.farm.farm_size_ha <= 0:
        errors.append("Farm size (hectares) must be strictly positive when provided.")

    if config.cost_mode not in ("itemized", "total"):
        errors.append("cost_mode must be either 'itemized' or 'total'.")

    for spec in config.active_distributions():
        errors.extend(validate_distribution_spec(spec))

    if config.use_copula:
        if config.copula_corr is None:
            errors.append("Gaussian copula enabled but no correlation matrix was provided.")
        else:
            mat = np.asarray(config.copula_corr, dtype=float)
            if mat.shape != (3, 3):
                errors.append("Copula correlation matrix must be 3x3 (Yield, Price, Cost).")
            elif not np.allclose(mat, mat.T, atol=1e-8):
                errors.append("Copula correlation matrix must be symmetric.")
            elif not np.allclose(np.diag(mat), 1.0, atol=1e-8):
                errors.append("Copula correlation matrix diagonal entries must equal 1.0.")
            else:
                eigvals = np.linalg.eigvalsh(mat)
                if np.any(eigvals <= 0):
                    errors.append("Copula correlation matrix must be strictly positive definite.")

    return errors

def _generate_gaussian_copula_uniforms(
    n: int,
    corr_matrix: np.ndarray,
    rng: np.random.Generator,
) -> np.ndarray:
    """Generate n correlated uniform samples in (0, 1)^3 using a Gaussian copula."""
    chol = np.linalg.cholesky(corr_matrix)
    z = rng.standard_normal(size=(n, 3))
    correlated_z = z @ chol.T
    return stats.norm.cdf(correlated_z)

def run_monte_carlo_simulation(
    config: SimulationConfig,
    progress_callback: Optional[Callable[[float], None]] = None,
    allow_small_n: bool = False,
) -> SimulationResult:
    """Execute the vectorized Monte Carlo simulation for the configured reference farm.

    Parameters
    ----------
    config : SimulationConfig
        Validated simulation configuration.
    progress_callback : callable, optional
        Function accepting progress float in [0.0, 1.0].
    allow_small_n : bool
        Internal flag allowing small N during unit tests if needed.
    """
    errors = validate_simulation_config(config)
    if allow_small_n:
        errors = [e for e in errors if "Number of iterations" not in e]
    if errors:
        raise ValueError("Invalid simulation configuration:\n- " + "\n- ".join(errors))

    start_time = time.perf_counter()
    rng = np.random.default_rng(config.seed)
    n = config.n_iterations

    chunk_size = 250_000 if n > 250_000 else n
    n_chunks = int(np.ceil(n / chunk_size))

    yield_arr = np.empty(n, dtype=float)
    price_arr = np.empty(n, dtype=float)
    labor_arr = np.empty(n, dtype=float)
    harvesting_arr = np.empty(n, dtype=float)
    drying_arr = np.empty(n, dtype=float)
    transport_arr = np.empty(n, dtype=float)
    other_arr = np.empty(n, dtype=float)
    total_cost_arr = np.empty(n, dtype=float)

    corr_mat = np.asarray(config.copula_corr, dtype=float) if config.use_copula else None

    for c_idx in range(n_chunks):
        start = c_idx * chunk_size
        end = min(start + chunk_size, n)
        m = end - start

        if config.use_copula and corr_mat is not None:
            u = _generate_gaussian_copula_uniforms(m, corr_mat, rng)
            u_yield, u_price, u_cost = u[:, 0], u[:, 1], u[:, 2]
        else:
            u_yield = u_price = u_cost = None

        y_chunk = sample_distribution(config.yield_dist, m, rng, uniform_u=u_yield)
        p_chunk = sample_distribution(config.price_dist, m, rng, uniform_u=u_price)

        if config.cost_mode == "itemized":
            l_chunk = sample_distribution(config.labor_dist, m, rng, uniform_u=u_cost)
            h_chunk = sample_distribution(config.harvesting_dist, m, rng, uniform_u=u_cost)
            d_chunk = sample_distribution(config.drying_dist, m, rng, uniform_u=u_cost)
            t_chunk = sample_distribution(config.transportation_dist, m, rng, uniform_u=u_cost)
            o_chunk = sample_distribution(config.other_dist, m, rng, uniform_u=u_cost)
            c_chunk = compute_total_production_cost(l_chunk, h_chunk, d_chunk, t_chunk, o_chunk)
        else:
            l_chunk = np.zeros(m, dtype=float)
            h_chunk = np.zeros(m, dtype=float)
            d_chunk = np.zeros(m, dtype=float)
            t_chunk = np.zeros(m, dtype=float)
            o_chunk = np.zeros(m, dtype=float)
            c_chunk = sample_distribution(config.total_cost_dist, m, rng, uniform_u=u_cost)

        yield_arr[start:end] = y_chunk
        price_arr[start:end] = p_chunk
        labor_arr[start:end] = l_chunk
        harvesting_arr[start:end] = h_chunk
        drying_arr[start:end] = d_chunk
        transport_arr[start:end] = t_chunk
        other_arr[start:end] = o_chunk
        total_cost_arr[start:end] = c_chunk

        if progress_callback is not None:
            progress_callback(min(1.0, end / n))

    gross_rev_arr = compute_gross_revenue(yield_arr, price_arr)
    net_income_arr = compute_net_income(gross_rev_arr, total_cost_arr)

    df = pd.DataFrame(
        {
            "Iteration Number": np.arange(1, n + 1, dtype=np.int64),
            "Simulated Yield": yield_arr,
            "Simulated Selling Price": price_arr,
            "Simulated Gross Revenue": gross_rev_arr,
            "Simulated Labor Cost": labor_arr,
            "Simulated Harvesting Cost": harvesting_arr,
            "Simulated Drying Cost": drying_arr,
            "Simulated Transportation Cost": transport_arr,
            "Simulated Other Costs": other_arr,
            "Total Production Cost": total_cost_arr,
            "Net Income": net_income_arr,
        }
    )

    sim_stats = compute_simulation_statistics(
        net_income_arr,
        confidence_level=config.confidence_level,
        gross_revenue=gross_rev_arr,
        total_cost=total_cost_arr,
        yield_arr=yield_arr,
    )
    runtime = time.perf_counter() - start_time

    if config.use_copula:
        dep_note = (
            "Gaussian copula dependence applied across Yield, Selling Price, and Production Cost "
            "using the user-specified correlation matrix."
        )
    else:
        dep_note = (
            "Input variables were sampled independently (no correlation assumed). "
            "If empirical data demonstrate dependence between yield, price, and costs, "
            "enable the optional Gaussian copula in Sensitivity Analysis or Configuration."
        )

    now = datetime.now()
    sim_id = f"SIM-{now.strftime('%Y%m%d-%H%M%S')}-S{config.seed}-N{n}"

    return SimulationResult(
        config=config,
        timestamp=now.strftime("%Y-%m-%d %H:%M:%S"),
        dataframe=df,
        stats=sim_stats,
        runtime_seconds=runtime,
        dependence_note=dep_note,
        simulation_id=sim_id,
    )
