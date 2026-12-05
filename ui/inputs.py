"""Inputs page — clean, direct configuration for Yield, Farmgate Price, Production Costs, and Simulation Settings."""

from __future__ import annotations

from typing import List, Optional
import numpy as np
import pandas as pd
import streamlit as st

from core.distributions import (
    MIN_EMPIRICAL_FIT_N,
    DistributionSpec,
    arithmetic_to_lognormal_params,
    fit_candidate_distributions,
    lognormal_to_arithmetic_stats,
    sample_distribution,
    validate_distribution_spec,
)
from core.simulation import MAX_ITERATIONS, MIN_ITERATIONS, SimulationConfig
from data.importer import list_excel_sheets, read_uploaded_table
from ui.municipality_map import render_municipality_map_section
from ui.theme import AGRI_GOLD, FOREST_GREEN, MUTED_TEXT, POSITIVE_GREEN, apply_plotly_theme, render_page_banner
import plotly.graph_objects as go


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
    """Render the streamlined Inputs page with lazy section switching (no idle 3D map mount)."""
    cfg: SimulationConfig = st.session_state["sim_config"]
    raw_emp = st.session_state.setdefault("empirical_arrays", {})

    render_page_banner("Inputs", "Configure model inputs or select a municipality from the Camarines Norte map.")

    view = st.segmented_control(
        "Input view",
        options=["Parameters", "Camarines Norte Map"],
        default="Parameters",
        key="inputs_view_mode",
        label_visibility="collapsed",
    ) or "Parameters"

    if view == "Camarines Norte Map":
        render_municipality_map_section()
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

    # Optional CSV / Excel import for Empirical distributions (simple, zero bureaucracy)
    with st.expander("Import Raw Observations from CSV or Excel (Optional — for Empirical Distributions)"):
        st.caption("Upload a CSV or Excel file and assign a numeric column to any variable for empirical sampling.")
        uploaded = st.file_uploader("Upload .csv or .xlsx", type=["csv", "xlsx", "xls"], key="simple_emp_upload")
        if uploaded is not None:
            fbytes = uploaded.getvalue()
            try:
                sheets = list_excel_sheets(fbytes, uploaded.name)
                sheet = st.selectbox("Worksheet", sheets, key="simple_emp_sheet") if sheets else None
                df = read_uploaded_table(fbytes, uploaded.name, sheet_name=sheet)
            except Exception as exc:
                st.error(f"Could not read file: {exc}")
                df = None

            if df is not None and not df.empty:
                st.dataframe(df.head(6), width="stretch", hide_index=True)
                ic1, ic2, ic3 = st.columns([1.2, 1.2, 1.0])
                with ic1:
                    target_var = st.selectbox(
                        "Assign to variable",
                        ["yield", "price", "total_cost", "labor", "harvesting", "drying", "transportation", "other", "farm_income"],
                        format_func=lambda x: "Historical Farm Income (Validation)" if x == "farm_income" else x.replace("_", " ").title(),
                    )
                with ic2:
                    col_choice = st.selectbox("Numeric column", list(df.columns))
                with ic3:
                    st.write("")
                    if st.button("Load Observations", width="stretch"):
                        nums = pd.to_numeric(df[col_choice], errors="coerce").dropna()
                        if target_var == "price":
                            nums = nums[nums > 0]
                        elif target_var != "farm_income":
                            nums = nums[nums >= 0]
                        if len(nums) == 0:
                            st.error("No valid numeric values found in the selected column.")
                        else:
                            raw_emp[target_var] = nums.to_numpy(dtype=float)
                            st.success(f"Loaded {len(nums)} valid observations for {target_var.replace('_', ' ')}.")

        # Table II Goodness-of-Fit Diagnostics (Parametric Bootstrap KS test per Zeimbekakis et al., 2024)
        fittable = [k for k in ("yield", "price", "total_cost") if k in raw_emp]
        if fittable:
            st.markdown("---")
            st.markdown("**Distribution Fit Diagnostics (Parametric Bootstrap KS Test & AIC)**")
            st.caption(
                "Evaluates candidate distributions (Triangular, Log-normal, Normal, Uniform) using "
                "parametric bootstrap KS p-values to account for parameter estimation from the same dataset."
            )
            fc1, fc2 = st.columns([1.4, 1.0])
            with fc1:
                fit_var = st.selectbox("Loaded dataset to evaluate", fittable, format_func=lambda x: x.replace("_", " ").title())
            with fc2:
                st.write("")
                run_gof = st.button("Run Goodness-of-Fit Test", width="stretch")
            if run_gof:
                arr = raw_emp[fit_var]
                vtype = "cost" if fit_var == "total_cost" else fit_var
                if len(arr) < MIN_EMPIRICAL_FIT_N:
                    st.warning(f"Only n={len(arr)} observations available (minimum {MIN_EMPIRICAL_FIT_N} required for distribution fitting).")
                else:
                    with st.spinner("Running parametric bootstrap goodness-of-fit diagnostics..."):
                        st.session_state[f"gof_{fit_var}"] = fit_candidate_distributions(arr, variable_type=vtype, n_bootstrap=150, seed=cfg.seed)
            gof_res = st.session_state.get(f"gof_{fit_var}")
            if gof_res and gof_res.get("results"):
                if gof_res["warning"]:
                    st.warning(gof_res["warning"])
                st.dataframe(gof_res["results_df"], width="stretch", hide_index=True)

    # Preview configured input distributions right on Inputs
    with st.expander("Preview Configured Input Distributions", expanded=False):
        rng_prev = np.random.default_rng(cfg.seed)
        pv1, pv2, pv3 = st.columns(3)
        try:
            with pv1:
                y_draws = sample_distribution(cfg.yield_dist, 4_000, rng_prev)
                fy = go.Figure(go.Histogram(x=y_draws, nbinsx=35, marker_color=POSITIVE_GREEN, opacity=0.84))
                fy.add_vline(x=float(np.mean(y_draws)), line_width=1.6, line_color=AGRI_GOLD, annotation_text=f"Mean: {np.mean(y_draws):,.1f}")
                apply_plotly_theme(fy, "Preview: Copra Yield", x_title="kg / cycle", y_title="Frequency", height=260, show_legend=False)
                st.plotly_chart(fy, width="stretch")
            with pv2:
                p_draws = sample_distribution(cfg.price_dist, 4_000, rng_prev)
                fp = go.Figure(go.Histogram(x=p_draws, nbinsx=35, marker_color=FOREST_GREEN, opacity=0.84))
                fp.add_vline(x=float(np.mean(p_draws)), line_width=1.6, line_color=AGRI_GOLD, annotation_text=f"Mean: ₱{np.mean(p_draws):,.2f}")
                apply_plotly_theme(fp, "Preview: Farmgate Price", x_title="PHP / kg", y_title="Frequency", height=260, show_legend=False, currency_x=True)
                st.plotly_chart(fp, width="stretch")
            with pv3:
                if cfg.cost_mode == "total":
                    c_draws = sample_distribution(cfg.total_cost_dist, 4_000, rng_prev)
                else:
                    c_draws = (
                        sample_distribution(cfg.labor_dist, 4_000, rng_prev)
                        + sample_distribution(cfg.harvesting_dist, 4_000, rng_prev)
                        + sample_distribution(cfg.drying_dist, 4_000, rng_prev)
                        + sample_distribution(cfg.transportation_dist, 4_000, rng_prev)
                        + sample_distribution(cfg.other_dist, 4_000, rng_prev)
                    )
                fc = go.Figure(go.Histogram(x=c_draws, nbinsx=35, marker_color=MUTED_TEXT, opacity=0.84))
                fc.add_vline(x=float(np.mean(c_draws)), line_width=1.6, line_color=AGRI_GOLD, annotation_text=f"Mean: ₱{np.mean(c_draws):,.0f}")
                apply_plotly_theme(fc, "Preview: Production Cost", x_title="PHP / cycle", y_title="Frequency", height=260, show_legend=False, currency_x=True)
                st.plotly_chart(fc, width="stretch")
        except Exception as exc:
            st.warning(f"Fix invalid input parameters above to preview distributions: {exc}")

    st.write("")
    b1, _ = st.columns([1.0, 2.4])
    with b1:
        st.button(
            "Continue to Simulation",
            type="primary",
            width="stretch",
            on_click=lambda: st.session_state.__setitem__("nav_section", "Simulation"),
        )
