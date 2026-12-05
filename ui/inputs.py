"""Inputs page — clean, direct configuration for Yield, Farmgate Price, Production Costs, and Simulation Settings."""

from __future__ import annotations

from typing import List, Optional
import numpy as np
import pandas as pd
import streamlit as st

from core.distributions import (
    DistributionSpec,
    arithmetic_to_lognormal_params,
    lognormal_to_arithmetic_stats,
    validate_distribution_spec,
)
from core.simulation import MAX_ITERATIONS, MIN_ITERATIONS, SimulationConfig
from services.state_service import get_config, navigate_to
from ui.data_import import render_data_import_section
from ui.municipality_map import render_municipality_map_section
from ui.theme import render_page_banner


DIST_OPTIONS = {
    "triangular": "Triangular",
    "uniform": "Uniform",
    "normal": "Normal",
    "lognormal": "Lognormal",
    "fixed": "Fixed",
    "empirical": "Empirical (Uploaded Data)",
}


def _render_simple_distribution(
    title: str,
    unit: str,
    spec: DistributionSpec,
    allowed: List[str],
    key_prefix: str,
    empirical_series: Optional[np.ndarray] = None,
) -> DistributionSpec:
    """Render only the parameters relevant to the selected distribution."""
    st.markdown(f"**{title}** (`{unit}`)")
    default_idx = allowed.index(spec.dist_type) if spec.dist_type in allowed else 0
    dist_type = st.selectbox(
        "Distribution",
        options=allowed,
        index=default_idx,
        format_func=lambda x: DIST_OPTIONS.get(x, x.capitalize()),
        key=f"{key_prefix}_dist",
        label_visibility="collapsed",
    )

    p = dict(spec.params)
    lb = 0.01 if spec.enforce_positive else 0.0

    if dist_type == "fixed":
        val = st.number_input(
            f"Value ({unit})",
            min_value=lb,
            value=max(lb, float(p.get("value", p.get("mode", p.get("mean", 1000.0))))),
            key=f"{key_prefix}_val",
        )
        new_p = {"value": float(val)}

    elif dist_type == "triangular":
        d_min = max(lb, float(p.get("min", 35.0 if spec.enforce_positive else 250.0)))
        d_mode = max(d_min, float(p.get("mode", max(d_min, 48.0 if spec.enforce_positive else 400.0))))
        d_max = max(d_mode, float(p.get("max", max(d_mode, 62.0 if spec.enforce_positive else 550.0))))
        c1, c2, c3 = st.columns(3)
        with c1:
            mn = st.number_input(f"Minimum ({unit})", min_value=lb, value=d_min, key=f"{key_prefix}_min")
        with c2:
            md = st.number_input(f"Most likely ({unit})", min_value=lb, value=d_mode, key=f"{key_prefix}_mode")
        with c3:
            mx = st.number_input(f"Maximum ({unit})", min_value=lb, value=d_max, key=f"{key_prefix}_max")
        new_p = {"min": float(mn), "mode": float(md), "max": float(mx)}

    elif dist_type == "uniform":
        d_min = max(lb, float(p.get("min", 35.0 if spec.enforce_positive else 250.0)))
        d_max = max(d_min, float(p.get("max", max(d_min + 5.0, 60.0 if spec.enforce_positive else 550.0))))
        c1, c2 = st.columns(2)
        with c1:
            mn = st.number_input(f"Minimum ({unit})", min_value=lb, value=d_min, key=f"{key_prefix}_umin")
        with c2:
            mx = st.number_input(f"Maximum ({unit})", min_value=lb, value=d_max, key=f"{key_prefix}_umax")
        new_p = {"min": float(mn), "max": float(mx)}

    elif dist_type == "normal":
        d_mean = max(lb, float(p.get("mean", p.get("mode", 48.0 if spec.enforce_positive else 400.0))))
        d_std = max(0.0, float(p.get("std", max(1.0, d_mean * 0.15))))
        c1, c2 = st.columns(2)
        with c1:
            mean_v = st.number_input(f"Mean ({unit})", min_value=lb, value=d_mean, key=f"{key_prefix}_nmean")
        with c2:
            std_v = st.number_input(f"Std Dev ({unit})", min_value=0.0, value=d_std, key=f"{key_prefix}_nstd")
        new_p = {"mean": float(mean_v), "std": float(std_v)}

    elif dist_type == "lognormal":
        param_mode = st.radio(
            "Parameterization",
            options=["arithmetic", "log_params"],
            index=0 if p.get("param_mode", "arithmetic") == "arithmetic" else 1,
            format_func=lambda x: f"Mean & Std Dev ({unit})" if x == "arithmetic" else "Log-scale (mu_log, sigma_log)",
            horizontal=True,
            key=f"{key_prefix}_lnmode",
        )
        if param_mode == "arithmetic":
            c1, c2 = st.columns(2)
            with c1:
                m_v = st.number_input(f"Mean ({unit})", min_value=0.01, value=max(0.01, float(p.get("mean", 48.0))), key=f"{key_prefix}_lnm")
            with c2:
                s_v = st.number_input(f"Std Dev ({unit})", min_value=0.01, value=max(0.01, float(p.get("std", 9.0))), key=f"{key_prefix}_lns")
            mu_l, sig_l = arithmetic_to_lognormal_params(m_v, s_v)
            st.caption(f"Log-scale: mu_log = {mu_l:.4f}, sigma_log = {sig_l:.4f}")
            new_p = {"param_mode": "arithmetic", "mean": float(m_v), "std": float(s_v)}
        else:
            c1, c2 = st.columns(2)
            with c1:
                mu_v = st.number_input("mu_log", value=float(p.get("mu_log", 3.85)), format="%.5f", key=f"{key_prefix}_lnmu")
            with c2:
                sig_v = st.number_input("sigma_log", min_value=0.001, value=max(0.001, float(p.get("sigma_log", 0.185))), format="%.5f", key=f"{key_prefix}_lnsig")
            arith = lognormal_to_arithmetic_stats(mu_v, sig_v)
            st.caption(f"Implied mean = {arith['mean']:.2f} {unit}, std = {arith['std']:.2f} {unit}")
            new_p = {"param_mode": "log_params", "mu_log": float(mu_v), "sigma_log": float(sig_v)}

    else:  # empirical
        if empirical_series is not None and len(empirical_series) > 0:
            st.success(f"Using {len(empirical_series)} uploaded observations.")
            new_p = {"data": empirical_series.tolist()}
        elif p.get("data"):
            st.info(f"Using {len(p['data'])} loaded observations.")
            new_p = {"data": p["data"]}
        else:
            st.warning("Upload a CSV or Excel file in the optional import panel below to use Empirical sampling.")
            new_p = {"data": []}

    new_spec = DistributionSpec(
        variable_name=spec.variable_name,
        dist_type=dist_type,  # type: ignore[arg-type]
        params=new_p,
        basis=spec.basis,
        notes=spec.notes,
        enforce_positive=spec.enforce_positive,
        unit=unit,
        source=spec.source,
    )
    errs = validate_distribution_spec(new_spec)
    for e in errs:
        st.error(e)
    return new_spec


def render_inputs_page() -> None:
    """Render the Inputs & Data page with 3 clean sub-views: Parameters, 3D Map, and Import Data."""
    cfg: SimulationConfig = get_config()
    raw_emp = st.session_state.setdefault("empirical_arrays", {})

    render_page_banner(
        "Inputs & Agricultural Data",
        "Configure simulation distributions, explore Camarines Norte municipalities, or import Excel/CSV observations.",
    )

    view = st.segmented_control(
        "Input view",
        options=["Parameters", "Municipality Explorer (3D Map)", "Import Data (.xlsx / .csv)"],
        default="Parameters",
        key="inputs_view_mode",
        label_visibility="collapsed",
    ) or "Parameters"

    if view == "Municipality Explorer (3D Map)":
        render_municipality_map_section()
    elif view == "Import Data (.xlsx / .csv)":
        render_data_import_section()
    else:
        _render_parameter_inputs(cfg, raw_emp)


def _render_parameter_inputs(cfg: SimulationConfig, raw_emp: dict) -> None:
    """Render the direct parameter configuration form."""

    # 1. Yield & Farmgate Price
    col_y, col_p = st.columns(2, gap="large")
    with col_y:
        cfg.yield_dist = _render_simple_distribution(
            "Marketable Copra Yield (Y)",
            "kg",
            cfg.yield_dist,
            ["triangular", "uniform", "normal", "lognormal", "empirical"],
            "inp_y",
            raw_emp.get("yield"),
        )
    with col_p:
        cfg.price_dist = _render_simple_distribution(
            "Farmgate Selling Price (P)",
            "PHP/kg",
            cfg.price_dist,
            ["lognormal", "triangular", "normal", "uniform", "empirical"],
            "inp_p",
            raw_emp.get("price"),
        )

    st.markdown("---")

    # 2. Production Costs (Option A: Individual Components vs Option B: Total Cost)
    st.markdown("#### Production Costs (C)")
    cfg.cost_mode = st.radio(
        "Production cost input mode",
        options=["itemized", "total"],
        index=0 if cfg.cost_mode == "itemized" else 1,
        format_func=lambda x: (
            "Option A: Individual Cost Components (Labor + Harvesting + Drying + Transportation + Other)"
            if x == "itemized"
            else "Option B: Total Production Cost per Cycle"
        ),
        horizontal=True,
    )

    if cfg.cost_mode == "itemized":
        t1, t2, t3, t4, t5 = st.tabs(["Labor (L)", "Harvesting (H)", "Drying (D)", "Transportation (T)", "Other (O)"])
        with t1:
            cfg.labor_dist = _render_simple_distribution("Labor Cost", "PHP/cycle", cfg.labor_dist, ["fixed", "triangular", "uniform", "normal", "lognormal", "empirical"], "inp_l", raw_emp.get("labor"))
        with t2:
            cfg.harvesting_dist = _render_simple_distribution("Harvesting Cost", "PHP/cycle", cfg.harvesting_dist, ["fixed", "triangular", "uniform", "normal", "lognormal", "empirical"], "inp_h", raw_emp.get("harvesting"))
        with t3:
            cfg.drying_dist = _render_simple_distribution("Drying Cost", "PHP/cycle", cfg.drying_dist, ["fixed", "triangular", "uniform", "normal", "lognormal", "empirical"], "inp_d", raw_emp.get("drying"))
        with t4:
            cfg.transportation_dist = _render_simple_distribution("Transportation Cost", "PHP/cycle", cfg.transportation_dist, ["fixed", "triangular", "uniform", "normal", "lognormal", "empirical"], "inp_t", raw_emp.get("transportation"))
        with t5:
            cfg.other_dist = _render_simple_distribution("Other Production Costs", "PHP/cycle", cfg.other_dist, ["fixed", "triangular", "uniform", "normal", "lognormal", "empirical"], "inp_o", raw_emp.get("other"))
    else:
        cfg.total_cost_dist = _render_simple_distribution(
            "Total Production Cost",
            "PHP/cycle",
            cfg.total_cost_dist,
            ["fixed", "triangular", "uniform", "normal", "lognormal", "empirical"],
            "inp_tot",
            raw_emp.get("total_cost"),
        )

    st.markdown("---")

    # 3. Simulation Settings
    st.markdown("#### Simulation Settings")
    s1, s2, s3, s4 = st.columns([1.0, 0.9, 1.3, 1.3])
    with s1:
        cfg.n_iterations = int(
            st.number_input(
                "Number of iterations",
                min_value=MIN_ITERATIONS,
                max_value=MAX_ITERATIONS,
                value=int(cfg.n_iterations),
                step=1_000,
                help="Default: 10,000. Supports up to 1,000,000 iterations.",
            )
        )
    with s2:
        cfg.seed = int(
            st.number_input(
                "Random seed",
                min_value=0,
                max_value=2_147_483_647,
                value=int(cfg.seed),
                step=1,
                help="Default: 42. Ensures reproducible simulation results.",
            )
        )
    with s3:
        cfg.farm.farm_id = st.text_input("Reference farm (optional)", value=cfg.farm.farm_id)
    with s4:
        cfg.farm.production_cycle = st.text_input("Production cycle (optional)", value=cfg.farm.production_cycle)

    st.write("")
    b1, _ = st.columns([1.0, 2.4])
    with b1:
        st.button(
            "Continue to Simulation",
            type="primary",
            width="stretch",
            on_click=navigate_to,
            args=("Simulation",),
        )
