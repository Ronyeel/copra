"""Statistical Analysis Service — cached Scenarios, Sensitivity, Convergence, and Validation."""

from __future__ import annotations

from typing import Any, Dict, Tuple
import pandas as pd

from core.convergence import ConvergenceAssessment, run_convergence_analysis
from core.scenarios import ScenarioDefinition, default_scenarios, run_scenario_analysis
from core.sensitivity import (
    compute_correlation_analysis,
    compute_tornado_data,
    run_oat_sensitivity,
)
from core.simulation import SimulationResult
from core.validation import (
    UNAVAILABLE_EMPIRICAL_STATEMENT,
    run_computational_verification,
    run_input_validation_checks,
    run_mathematical_verification,
)


def core_three_scenarios() -> list[ScenarioDefinition]:
    """Return the three core comparative scenarios (Baseline, Favorable, Unfavorable)."""
    all_sc = default_scenarios()
    # default_scenarios() contains Baseline, Favorable Market & Yield, and Unfavorable scenarios
    by_name = {s.name.lower(): s for s in all_sc}
    picked: list[ScenarioDefinition] = []
    for s in all_sc:
        low = s.name.lower()
        if "typical" in low or "baseline" in low or "favorable" in low or "combined adverse" in low or "unfavorable" in low:
            picked.append(s)
    if len(picked) < 3:
        picked = [
            ScenarioDefinition(
                name="Baseline",
                description="Current configured input distributions.",
                yield_multiplier=1.0,
                price_multiplier=1.0,
                cost_multiplier=1.0,
            ),
            ScenarioDefinition(
                name="Favorable Scenario",
                description="+15% yield and +15% farmgate price under baseline costs.",
                yield_multiplier=1.15,
                price_multiplier=1.15,
                cost_multiplier=1.0,
            ),
            ScenarioDefinition(
                name="Unfavorable Scenario",
                description="-15% yield, -20% farmgate price, and +10% production costs.",
                yield_multiplier=0.85,
                price_multiplier=0.80,
                cost_multiplier=1.10,
            ),
        ]
    return picked


def run_or_get_scenarios(
    session_state: Any,
    res: SimulationResult,
    include_all_six: bool = False,
) -> pd.DataFrame:
    """Run or return cached scenario comparison table for the active simulation."""
    cache_tag = f"{res.simulation_id}_{'all' if include_all_six else 'core'}"
    if session_state.get("scenario_sim_id") == cache_tag and session_state.get("scenario_df") is not None:
        return session_state["scenario_df"]

    scenarios = default_scenarios() if include_all_six else core_three_scenarios()
    comp_df, _ = run_scenario_analysis(res.config, scenarios)
    session_state["scenario_df"] = comp_df
    session_state["scenario_sim_id"] = cache_tag
    return comp_df


def run_or_get_sensitivity(
    session_state: Any,
    res: SimulationResult,
    swing_pct: float = 20.0,
) -> Tuple[float, pd.DataFrame, pd.DataFrame]:
    """Run or return cached Tornado sensitivity and correlation results."""
    cache_tag = f"{res.simulation_id}_{swing_pct:.1f}"
    if (
        session_state.get("sensitivity_sim_id") == cache_tag
        and session_state.get("tornado_df") is not None
        and session_state.get("corr_df") is not None
    ):
        return (
            float(session_state["tornado_base_mean"]),
            session_state["tornado_df"],
            session_state["corr_df"],
        )

    n_s = min(res.config.n_iterations, 50_000)
    base_mean, tor_df = compute_tornado_data(res.config, swing_pct=swing_pct / 100.0, n_iterations_override=n_s)
    oat_df = run_oat_sensitivity(res.config, n_iterations_override=n_s)
    corr_df = compute_correlation_analysis(res)

    session_state["tornado_base_mean"] = base_mean
    session_state["tornado_df"] = tor_df
    session_state["tornado_swing_pct"] = swing_pct
    session_state["oat_df"] = oat_df
    session_state["corr_df"] = corr_df
    session_state["sensitivity_sim_id"] = cache_tag
    return base_mean, tor_df, corr_df


def run_or_get_convergence(
    session_state: Any,
    res: SimulationResult,
    tolerance_pct: float = 0.50,
    include_100k: bool = False,
) -> ConvergenceAssessment:
    """Run or return cached numerical convergence checkpoints."""
    cache_tag = f"{res.simulation_id}_{tolerance_pct:.2f}_{include_100k}"
    if (
        session_state.get("convergence_sim_id") == cache_tag
        and session_state.get("convergence_result") is not None
    ):
        return session_state["convergence_result"]

    conv = run_convergence_analysis(
        res.config,
        tolerance_pct=tolerance_pct,
        include_100k=include_100k,
    )
    session_state["convergence_result"] = conv
    session_state["convergence_tol_pct"] = tolerance_pct
    session_state["convergence_sim_id"] = cache_tag
    return conv


def get_verification_bundle(session_state: Any, res: SimulationResult) -> Dict[str, Any]:
    """Return mathematical, input, and computational verification results."""
    math_v = session_state.get("math_verif") or run_mathematical_verification()
    session_state["math_verif"] = math_v
    in_df = run_input_validation_checks(res.config)
    comp_df = session_state.get("comp_verif_df")
    if comp_df is None:
        comp_df = run_computational_verification(res.config)
        session_state["comp_verif_df"] = comp_df
    return {
        "math_verif": math_v,
        "input_val_df": in_df,
        "comp_verif_df": comp_df,
        "empirical_note": UNAVAILABLE_EMPIRICAL_STATEMENT,
    }
