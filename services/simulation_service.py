"""Simulation Service — validated, fingerprint-cached Monte Carlo execution."""

from __future__ import annotations

from typing import Any, Callable, List, Optional, Tuple

from core.simulation import (
    SimulationConfig,
    SimulationResult,
    run_monte_carlo_simulation,
    validate_simulation_config,
)
from data.municipality_data import normalize_municipality_id


def _invalidate_dependent_caches(session_state: Any) -> None:
    for key in (
        "scenario_df",
        "scenario_fingerprint",
        "sensitivity_cache",
        "convergence_cache",
        "export_cache",
    ):
        session_state.pop(key, None)


def validate_config(cfg: SimulationConfig) -> List[str]:
    """Validate all simulation parameters before execution."""
    return validate_simulation_config(cfg)


def execute_simulation(
    session_state: Any,
    cfg: SimulationConfig,
    progress_callback: Optional[Callable[[float], None]] = None,
) -> Tuple[SimulationResult, bool]:
    """Run or reuse a cached Monte Carlo simulation for `cfg`.

    Returns `(result, was_cached)`. Invalidates dependent analysis/export caches
    only when a new simulation is executed.
    """
    errors = validate_simulation_config(cfg)
    if errors:
        raise ValueError(" | ".join(errors))

    fp = cfg.fingerprint()
    cached_fp = session_state.get("sim_fingerprint")
    cached_res: Optional[SimulationResult] = session_state.get("sim_result")

    if cached_fp == fp and cached_res is not None:
        res = cached_res
        was_cached = True
    else:
        res = run_monte_carlo_simulation(cfg, progress_callback=progress_callback)
        session_state["sim_result"] = res
        session_state["sim_fingerprint"] = fp
        _invalidate_dependent_caches(session_state)
        was_cached = False

    m_id = session_state.get("active_muni_id") or normalize_municipality_id(cfg.farm.location)
    if m_id:
        session_state.setdefault("sim_results_by_muni", {})[m_id] = res

    return res, was_cached
