"""Probability distribution specifications, vectorized sampling, and statistical fitting.

Statistical integrity rules:
- Never automatically declare any distribution statistically valid.
- Clearly distinguish empirical data, consultation-informed assumptions, and illustrative scenarios.
- For lognormal distributions, explicitly separate arithmetic moments (mean, std)
  from underlying logarithmic parameters (mu_log, sigma_log).
- For goodness-of-fit testing (Kolmogorov-Smirnov), account for parameter estimation
  from the same sample via a parametric bootstrap rather than relying solely on the
  asymptotic KS p-value.
- Enforce domain bounds: yield >= 0, selling price > 0, production costs >= 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional, Tuple
import math
import numpy as np
import pandas as pd
from scipy import stats


DistType = Literal["fixed", "triangular", "uniform", "normal", "lognormal", "empirical"]
BasisType = Literal[
    "assumption",
    "historical",
    "pca",
    "consultation",
    "user_entered",
    "empirical",
    "scenario",
]

BASIS_LABELS: Dict[str, str] = {
    "historical": "Historical Agricultural Records",
    "pca": "PCA-Provided Information",
    "consultation": "Consultation-Informed Assumptions",
    "user_entered": "User-Entered Values",
    "assumption": "Assumption-Based (Provisional)",
    "empirical": "Empirically Supported (Uploaded Data)",
    "scenario": "Illustrative Hypothetical Scenario",
}

MIN_EMPIRICAL_FIT_N = 15
RECOMMENDED_EMPIRICAL_FIT_N = 30


@dataclass
class DistributionSpec:
    """Specification for an uncertain (or fixed) simulation input."""

    variable_name: str
    dist_type: DistType
    params: Dict[str, Any] = field(default_factory=dict)
    basis: BasisType = "assumption"
    notes: str = ""
    enforce_positive: bool = False  # True for selling price (> 0), False for >= 0
    unit: str = ""
    source: str = "Provisional Research Assumption"

    def to_summary_dict(self) -> Dict[str, Any]:
        """Return a clean human-readable representation for tables and reports."""
        clean_params = {
            k: (f"n={len(v)} observations" if k == "data" and isinstance(v, (list, np.ndarray)) else v)
            for k, v in self.params.items()
        }
        return {
            "Variable": self.variable_name,
            "Distribution": self.dist_type.capitalize(),
            "Parameters": str(clean_params),
            "Unit": self.unit,
            "Data Source": self.source,
            "Basis": BASIS_LABELS.get(self.basis, self.basis),
            "Notes": self.notes,
        }


def arithmetic_to_lognormal_params(mean: float, std: float) -> Tuple[float, float]:
    """Convert positive arithmetic mean and std to underlying lognormal (mu_log, sigma_log).

    If X ~ LogNormal(mu_log, sigma_log), then:
        E[X]   = exp(mu_log + 0.5 * sigma_log^2)
        Var[X] = (exp(sigma_log^2) - 1) * exp(2 * mu_log + sigma_log^2)
    """
    if mean <= 0:
        raise ValueError("Arithmetic mean for lognormal distribution must be strictly positive.")
    if std <= 0:
        raise ValueError("Arithmetic standard deviation for lognormal distribution must be strictly positive.")
    variance_ratio = (std / mean) ** 2
    sigma_log = math.sqrt(math.log1p(variance_ratio))
    mu_log = math.log(mean) - 0.5 * (sigma_log ** 2)
    return mu_log, sigma_log


def lognormal_to_arithmetic_stats(mu_log: float, sigma_log: float) -> Dict[str, float]:
    """Compute arithmetic mean, median, mode, and std from underlying (mu_log, sigma_log)."""
    if sigma_log <= 0:
        raise ValueError("Underlying logarithmic sigma (sigma_log) must be strictly positive.")
    mean = math.exp(mu_log + 0.5 * (sigma_log ** 2))
    median = math.exp(mu_log)
    mode = math.exp(mu_log - (sigma_log ** 2))
    std = mean * math.sqrt(math.expm1(sigma_log ** 2))
    return {"mean": mean, "median": median, "mode": mode, "std": std}


def validate_distribution_spec(spec: DistributionSpec) -> List[str]:
    """Validate a DistributionSpec and return a list of error messages (empty if valid)."""
    errors: List[str] = []
    lb = 1e-6 if spec.enforce_positive else 0.0
    bound_desc = "strictly positive (> 0)" if spec.enforce_positive else "nonnegative (>= 0)"
    d = spec.dist_type
    p = spec.params

    if d == "fixed":
        val = p.get("value")
        if val is None or not np.isfinite(val):
            errors.append(f"{spec.variable_name}: Fixed value must be a finite number.")
        elif (spec.enforce_positive and val <= 0) or (not spec.enforce_positive and val < 0):
            errors.append(f"{spec.variable_name}: Fixed value must be {bound_desc}.")

    elif d == "triangular":
        mn, md, mx = p.get("min"), p.get("mode"), p.get("max")
        if any(x is None or not np.isfinite(x) for x in (mn, md, mx)):
            errors.append(f"{spec.variable_name}: Triangular parameters (min, mode, max) must be finite numbers.")
        else:
            if (spec.enforce_positive and mn <= 0) or (not spec.enforce_positive and mn < 0):
                errors.append(f"{spec.variable_name}: Triangular minimum must be {bound_desc}.")
            if not (mn <= md <= mx):
                errors.append(f"{spec.variable_name}: Triangular parameters must satisfy min <= mode <= max.")
            if mn == mx:
                # Allowed only as degenerate fixed value, warn or handle in sampler
                pass

    elif d == "uniform":
        mn, mx = p.get("min"), p.get("max")
        if any(x is None or not np.isfinite(x) for x in (mn, mx)):
            errors.append(f"{spec.variable_name}: Uniform parameters (min, max) must be finite numbers.")
        else:
            if (spec.enforce_positive and mn <= 0) or (not spec.enforce_positive and mn < 0):
                errors.append(f"{spec.variable_name}: Uniform minimum must be {bound_desc}.")
            if mn > mx:
                errors.append(f"{spec.variable_name}: Uniform minimum must be <= maximum.")

    elif d == "normal":
        mean, std = p.get("mean"), p.get("std")
        if any(x is None or not np.isfinite(x) for x in (mean, std)):
            errors.append(f"{spec.variable_name}: Normal parameters (mean, std) must be finite numbers.")
        else:
            if (spec.enforce_positive and mean <= 0) or (not spec.enforce_positive and mean < 0):
                errors.append(f"{spec.variable_name}: Normal mean must be {bound_desc}.")
            if std < 0:
                errors.append(f"{spec.variable_name}: Normal standard deviation must be >= 0.")

    elif d == "lognormal":
        param_mode = p.get("param_mode", "log_params")
        if param_mode == "arithmetic":
            mean, std = p.get("mean"), p.get("std")
            if any(x is None or not np.isfinite(x) for x in (mean, std)):
                errors.append(f"{spec.variable_name}: Lognormal arithmetic mean and std must be finite numbers.")
            elif mean <= 0 or std <= 0:
                errors.append(f"{spec.variable_name}: Lognormal arithmetic mean and std must be > 0.")
        else:
            mu_log, sigma_log = p.get("mu_log"), p.get("sigma_log")
            if any(x is None or not np.isfinite(x) for x in (mu_log, sigma_log)):
                errors.append(f"{spec.variable_name}: Lognormal (mu_log, sigma_log) must be finite numbers.")
            elif sigma_log <= 0:
                errors.append(f"{spec.variable_name}: Lognormal sigma_log must be > 0.")

    elif d == "empirical":
        data = p.get("data")
        if data is None or len(data) == 0:
            errors.append(f"{spec.variable_name}: Empirical distribution requires at least 1 valid observation.")
        else:
            arr = np.asarray(data, dtype=float)
            arr = arr[np.isfinite(arr)]
            if len(arr) == 0:
                errors.append(f"{spec.variable_name}: Empirical data contains no finite values.")
            elif (spec.enforce_positive and np.any(arr <= 0)) or (not spec.enforce_positive and np.any(arr < 0)):
                errors.append(f"{spec.variable_name}: Empirical observations must be {bound_desc}.")
    else:
        errors.append(f"{spec.variable_name}: Unsupported distribution type '{d}'.")

    return errors


def sample_distribution(
    spec: DistributionSpec,
    n: int,
    rng: np.random.Generator,
    uniform_u: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Draw n vectorized samples from a validated DistributionSpec.

    If `uniform_u` (array of shape (n,) in (0, 1)) is provided, inverse-CDF (ppf)
    sampling is used to support Gaussian copula dependence modeling.
    """
    errors = validate_distribution_spec(spec)
    if errors:
        raise ValueError("; ".join(errors))

    d = spec.dist_type
    p = spec.params
    lb = 1e-6 if spec.enforce_positive else 0.0

    if uniform_u is not None:
        u = np.clip(np.asarray(uniform_u, dtype=float), 1e-12, 1.0 - 1e-12)
    else:
        u = None

    if d == "fixed":
        return np.full(n, float(p["value"]), dtype=float)

    if d == "triangular":
        mn, md, mx = float(p["min"]), float(p["mode"]), float(p["max"])
        if mx == mn:
            return np.full(n, mn, dtype=float)
        if u is None:
            return rng.triangular(left=mn, mode=md, right=mx, size=n)
        c = (md - mn) / (mx - mn)
        return stats.triang.ppf(u, c=c, loc=mn, scale=(mx - mn))

    if d == "uniform":
        mn, mx = float(p["min"]), float(p["max"])
        if mx == mn:
            return np.full(n, mn, dtype=float)
        if u is None:
            return rng.uniform(low=mn, high=mx, size=n)
        return mn + u * (mx - mn)

    if d == "normal":
        mean, std = float(p["mean"]), float(p["std"])
        if std == 0.0:
            return np.full(n, max(mean, lb), dtype=float)
        if u is None and mean >= lb:
            # Fast vectorized rejection sampling for exact lower-truncated normal (10-20x faster than scipy.stats.truncnorm.rvs)
            draws = rng.normal(loc=mean, scale=std, size=n)
            bad = draws < lb
            while np.any(bad):
                count_bad = int(np.sum(bad))
                draws[bad] = rng.normal(loc=mean, scale=std, size=count_bad)
                bad = draws < lb
            return draws
        a = (lb - mean) / std
        b = np.inf
        if u is None:
            return stats.truncnorm.rvs(a, b, loc=mean, scale=std, size=n, random_state=rng)
        return stats.truncnorm.ppf(u, a, b, loc=mean, scale=std)

    if d == "lognormal":
        param_mode = p.get("param_mode", "log_params")
        if param_mode == "arithmetic":
            mu_log, sigma_log = arithmetic_to_lognormal_params(float(p["mean"]), float(p["std"]))
        else:
            mu_log, sigma_log = float(p["mu_log"]), float(p["sigma_log"])
        if u is None:
            return rng.lognormal(mean=mu_log, sigma=sigma_log, size=n)
        return stats.lognorm.ppf(u, s=sigma_log, scale=math.exp(mu_log))

    if d == "empirical":
        arr = np.asarray(p["data"], dtype=float)
        arr = arr[np.isfinite(arr)]
        if u is None:
            return rng.choice(arr, size=n, replace=True)
        sorted_arr = np.sort(arr)
        idx = np.clip((u * len(sorted_arr)).astype(int), 0, len(sorted_arr) - 1)
        return sorted_arr[idx]

    raise ValueError(f"Unsupported distribution type: {d}")


@dataclass
class FitCandidateResult:
    """Goodness-of-fit evaluation for a single candidate probability distribution."""

    distribution: str
    scipy_name: str
    params: Tuple[float, ...]
    readable_params: Dict[str, float]
    ks_statistic: float
    ks_asymptotic_pvalue: float
    ks_bootstrap_pvalue: Optional[float]
    log_likelihood: float
    aic: float
    bic: float
    interpretation: str


def fit_candidate_distributions(
    data: np.ndarray,
    variable_type: Literal["yield", "price", "cost"] = "yield",
    n_bootstrap: int = 200,
    seed: int = 42,
) -> Dict[str, Any]:
    """Fit candidate probability distributions using SciPy and parametric bootstrap KS test.

    Returns a dictionary containing:
        - sufficient_data: bool
        - sample_size: int
        - warning: Optional[str]
        - results: List[FitCandidateResult]
        - results_df: pd.DataFrame
    """
    arr = np.asarray(data, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = len(arr)

    if n < MIN_EMPIRICAL_FIT_N:
        return {
            "sufficient_data": False,
            "sample_size": n,
            "warning": (
                f"Insufficient observations for statistical distribution fitting (n={n}; "
                f"minimum {MIN_EMPIRICAL_FIT_N} comparable observations required, "
                f"{RECOMMENDED_EMPIRICAL_FIT_N}+ recommended). Use documented expert-informed "
                f"ranges or explicitly labeled illustrative scenarios instead of forcing a fit."
            ),
            "results": [],
            "results_df": pd.DataFrame(),
        }

    if variable_type == "price" and np.any(arr <= 0):
        raise ValueError("Historical selling prices must be strictly positive (> 0) for distribution fitting.")
    if np.any(arr < 0):
        raise ValueError("Historical yield and cost values must be nonnegative (>= 0) for distribution fitting.")

    warning = None
    if n < RECOMMENDED_EMPIRICAL_FIT_N:
        warning = (
            f"Small sample size (n={n} < {RECOMMENDED_EMPIRICAL_FIT_N}). Goodness-of-fit tests "
            f"have limited statistical power; treat fitted distributions as provisional and "
            f"combine with domain judgment and diagnostic plots."
        )

    if variable_type == "price":
        candidates = [
            ("Lognormal", "lognorm", stats.lognorm),
            ("Normal", "norm", stats.norm),
            ("Triangular", "triang", stats.triang),
            ("Uniform", "uniform", stats.uniform),
        ]
    elif variable_type == "yield":
        candidates = [
            ("Triangular", "triang", stats.triang),
            ("Normal", "norm", stats.norm),
            ("Uniform", "uniform", stats.uniform),
            ("Lognormal", "lognorm", stats.lognorm),
        ]
    else:
        candidates = [
            ("Triangular", "triang", stats.triang),
            ("Normal", "norm", stats.norm),
            ("Lognormal", "lognorm", stats.lognorm),
            ("Uniform", "uniform", stats.uniform),
        ]

    rng = np.random.default_rng(seed)
    fit_results: List[FitCandidateResult] = []

    for label, scipy_name, dist_obj in candidates:
        try:
            if scipy_name == "lognorm":
                if np.any(arr <= 0):
                    continue
                # Fix floc=0 so standard 2-parameter lognormal is fitted (strictly positive support)
                params = dist_obj.fit(arr, floc=0)
                k = 2
                s, loc, scale = params
                mu_log = math.log(scale)
                arith = lognormal_to_arithmetic_stats(mu_log, s)
                readable = {
                    "mu_log": round(mu_log, 6),
                    "sigma_log": round(s, 6),
                    "implied_mean": round(arith["mean"], 4),
                    "implied_std": round(arith["std"], 4),
                }
            elif scipy_name == "norm":
                params = dist_obj.fit(arr)
                k = 2
                readable = {"mean": round(float(params[0]), 4), "std": round(float(params[1]), 4)}
            elif scipy_name == "triang":
                params = dist_obj.fit(arr)
                k = 3
                c, loc, scale = params
                readable = {
                    "min": round(float(loc), 4),
                    "mode": round(float(loc + c * scale), 4),
                    "max": round(float(loc + scale), 4),
                }
            elif scipy_name == "uniform":
                params = dist_obj.fit(arr)
                k = 2
                loc, scale = params
                readable = {"min": round(float(loc), 4), "max": round(float(loc + scale), 4)}
            else:
                continue

            # Log-likelihood, AIC, BIC
            pdf_vals = dist_obj.pdf(arr, *params)
            pdf_vals = np.clip(pdf_vals, 1e-300, None)
            ll = float(np.sum(np.log(pdf_vals)))
            aic = 2.0 * k - 2.0 * ll
            bic = k * math.log(n) - 2.0 * ll

            # Observed KS statistic
            ks_stat, ks_asymp_p = stats.kstest(arr, dist_obj.cdf, args=params)
            ks_stat = float(ks_stat)
            ks_asymp_p = float(ks_asymp_p)

            # Parametric bootstrap KS p-value (accounts for parameter estimation from same sample)
            boot_stats = np.empty(n_bootstrap, dtype=float)
            valid_boot = 0
            for b_idx in range(n_bootstrap):
                sim_sample = dist_obj.rvs(*params, size=n, random_state=rng)
                try:
                    if scipy_name == "lognorm":
                        b_params = dist_obj.fit(sim_sample, floc=0)
                    else:
                        b_params = dist_obj.fit(sim_sample)
                    b_ks, _ = stats.kstest(sim_sample, dist_obj.cdf, args=b_params)
                    boot_stats[valid_boot] = b_ks
                    valid_boot += 1
                except Exception:
                    continue

            if valid_boot > 0:
                ks_boot_p = float((np.sum(boot_stats[:valid_boot] >= ks_stat) + 1) / (valid_boot + 1))
            else:
                ks_boot_p = None

            if ks_boot_p is not None:
                if ks_boot_p >= 0.10:
                    interp = (
                        "No strong statistical evidence against fit (bootstrap KS p >= 0.10). "
                        "Evaluate alongside AIC, domain bounds, and Q-Q/ECDF plots."
                    )
                elif ks_boot_p >= 0.05:
                    interp = (
                        "Marginal fit (0.05 <= bootstrap KS p < 0.10). Inspect tail behavior "
                        "and compare AIC before selecting."
                    )
                else:
                    interp = (
                        "Poor goodness-of-fit (bootstrap KS p < 0.05). Data show statistically "
                        "notable departure from this candidate distribution."
                    )
            else:
                interp = "Bootstrap p-value unavailable; rely on AIC and visual diagnostics."

            fit_results.append(
                FitCandidateResult(
                    distribution=label,
                    scipy_name=scipy_name,
                    params=tuple(float(x) for x in params),
                    readable_params=readable,
                    ks_statistic=ks_stat,
                    ks_asymptotic_pvalue=ks_asymp_p,
                    ks_bootstrap_pvalue=ks_boot_p,
                    log_likelihood=ll,
                    aic=aic,
                    bic=bic,
                    interpretation=interp,
                )
            )
        except Exception:
            continue

    fit_results.sort(key=lambda r: r.aic)

    rows = [
        {
            "Candidate Distribution": r.distribution,
            "Estimated Parameters": ", ".join(f"{k}={v}" for k, v in r.readable_params.items()),
            "KS Statistic (D)": round(r.ks_statistic, 4),
            "Bootstrap KS p-value": round(r.ks_bootstrap_pvalue, 4) if r.ks_bootstrap_pvalue is not None else np.nan,
            "Asymptotic KS p-value (Uncorrected)": round(r.ks_asymptotic_pvalue, 4),
            "AIC": round(r.aic, 2),
            "BIC": round(r.bic, 2),
            "Interpretation": r.interpretation,
        }
        for r in fit_results
    ]

    return {
        "sufficient_data": True,
        "sample_size": n,
        "warning": warning,
        "results": fit_results,
        "results_df": pd.DataFrame(rows),
    }
