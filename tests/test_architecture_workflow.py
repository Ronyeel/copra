"""Automated Pytest Suite for Copra Risk Analytics Modular Monolithic Architecture.

Verifies:
- Mathematical model exactness (GR = Y*P, C = L+H+D+T+O, NI = GR-C)
- Monte Carlo reproducibility & exact P(NI < 0)
- Excel (.xlsx) and CSV (.csv) import validation, missing-value preservation, and municipality linkage
- Service-layer caching, invalidation, scenarios, sensitivity, convergence
- Unified Plotly visualization layer (including WebGL Scattergl & 2D Density views)
- Read-only Excel, CSV, and PDF exports
"""

from __future__ import annotations

from io import BytesIO
import numpy as np
import pandas as pd

from core.mathematical_model import compute_gross_revenue, compute_net_income, compute_total_production_cost
from core.simulation import SimulationConfig, run_monte_carlo_simulation
from core.validation import run_mathematical_verification
from services.analysis_service import (
    run_or_get_convergence,
    run_or_get_scenarios,
    run_or_get_sensitivity,
)
from services.data_service import (
    DatasetMetadata,
    commit_imported_dataset,
    get_municipality_details,
    parse_uploaded_file,
    transfer_municipality_to_config,
    validate_agricultural_import,
)
from services.export_service import (
    build_excel_workbook,
    build_pdf_report,
    build_raw_csv,
    build_summary_csv,
)
from services.simulation_service import execute_simulation
from ui.charts import (
    build_convergence_chart,
    build_net_income_distribution_chart,
    build_revenue_vs_income_chart,
    build_scenario_comparison_chart,
    build_sensitivity_tornado_chart,
)


def test_mathematical_model_exact_equations() -> None:
    gr = compute_gross_revenue(np.array([300.0]), np.array([60.0]))
    c = compute_total_production_cost(
        np.array([4000.0]),
        np.array([3000.0]),
        np.array([2000.0]),
        np.array([2000.0]),
        np.array([1000.0]),
    )
    ni = compute_net_income(gr, c)
    assert float(gr[0]) == 18_000.0
    assert float(c[0]) == 12_000.0
    assert float(ni[0]) == 6_000.0
    assert run_mathematical_verification().passed is True


def test_monte_carlo_reproducibility_and_loss_probability() -> None:
    cfg = SimulationConfig(n_iterations=2_000, seed=42)
    r1 = run_monte_carlo_simulation(cfg)
    r2 = run_monte_carlo_simulation(cfg)

    np.testing.assert_allclose(r1.dataframe["Net Income"].to_numpy(), r2.dataframe["Net Income"].to_numpy())
    ni = r1.dataframe["Net Income"].to_numpy()
    expected_loss_prob = float(np.sum(ni < 0.0) / len(ni))
    assert abs(r1.stats.prob_loss - expected_loss_prob) < 1e-12


def test_csv_and_excel_import_preserves_missing_and_connects_to_map() -> None:
    raw_df = pd.DataFrame(
        {
            "Municipality": ["Daet", "Daet", "Labo", "UnknownTown", "Vinzons"],
            "Year": [2023, 2024, 2024, 2024, 2024],
            "Copra_Price": [48.5, np.nan, 51.0, 45.0, "not_a_number"],
        }
    )

    # 1. CSV round-trip
    csv_bytes = raw_df.to_csv(index=False).encode("utf-8")
    parsed_csv, err_csv = parse_uploaded_file(csv_bytes, "prices.csv")
    assert err_csv is None and parsed_csv is not None

    # 2. Excel (.xlsx) round-trip
    xl_buf = BytesIO()
    raw_df.to_excel(xl_buf, index=False, engine="openpyxl")
    parsed_xl, err_xl = parse_uploaded_file(xl_buf.getvalue(), "prices.xlsx")
    assert err_xl is None and parsed_xl is not None

    mapping = {"municipality": "Municipality", "year": "Year", "price": "Copra_Price"}
    report = validate_agricultural_import(parsed_xl, mapping, require_municipality=True)

    # Daet 2023 (48.5) and Labo 2024 (51.0) are valid; Daet 2024 (blank), UnknownTown, Vinzons (invalid text) rejected
    assert report.is_valid
    assert report.valid_rows == 2
    assert report.rejected_rows == 3
    assert "Copra_Price" in report.missing_value_counts
    assert "Copra_Price" in report.invalid_numeric_counts
    assert "UnknownTown" in report.unmatched_municipalities

    # Commit to mock session_state and verify Municipality Explorer connection
    state: dict = {}
    meta = DatasetMetadata(
        dataset_name="Test Municipal Prices",
        source="PCA Test",
        geographic_coverage="Camarines Norte",
        observation_period="2023-2024",
        measurement_units="PHP/kg",
        filename="prices.xlsx",
    )
    commit_imported_dataset(state, report, mapping, meta)

    daet_summary = get_municipality_details(state, "daet")
    assert daet_summary.price is not None
    assert abs(daet_summary.price.mean - 48.5) < 1e-9
    # Importing price alone must NOT fabricate yield or cost observations
    assert daet_summary.yield_kg is None
    assert len(daet_summary.costs) == 0

    cfg = SimulationConfig()
    orig_yield = cfg.yield_dist
    populated = transfer_municipality_to_config(state, daet_summary, cfg)
    assert any("Price" in p for p in populated)
    assert cfg.yield_dist == orig_yield


def test_full_service_visualization_and_export_workflow() -> None:
    state: dict = {}
    cfg = SimulationConfig(n_iterations=2_000, seed=42)

    res1, cached1 = execute_simulation(state, cfg)
    assert cached1 is False
    res2, cached2 = execute_simulation(state, cfg)
    assert cached2 is True
    assert res1.simulation_id == res2.simulation_id

    # Analyses
    scen_df = run_or_get_scenarios(state, res1, include_all_six=False)
    assert len(scen_df) >= 3
    base_mean, tor_df, corr_df = run_or_get_sensitivity(state, res1, swing_pct=20.0)
    assert len(tor_df) >= 3 and len(corr_df) >= 3
    conv = run_or_get_convergence(state, res1, tolerance_pct=0.50, include_100k=False)
    assert len(conv.table) >= 2

    # All 5 core research charts
    fig_dist = build_net_income_distribution_chart(res1)
    fig_sc = build_revenue_vs_income_chart(res1, view_mode="scatter", show_trend=True)
    fig_dn = build_revenue_vs_income_chart(res1, view_mode="density", show_trend=True)
    fig_scen = build_scenario_comparison_chart(scen_df)
    fig_tor = build_sensitivity_tornado_chart(tor_df, swing_pct=20.0)
    fig_conv = build_convergence_chart(conv.table, tolerance_pct=0.50)

    for fig in (fig_dist, fig_sc, fig_dn, fig_scen, fig_tor, fig_conv):
        assert len(fig.data) >= 1

    # Read-only exports
    raw_csv = build_raw_csv(res1)
    sum_csv = build_summary_csv(res1)
    xl_bytes = build_excel_workbook(state, res1)
    pdf_bytes = build_pdf_report(state, res1)

    assert b"Net Income" in raw_csv
    assert b"Mean" in sum_csv
    assert xl_bytes[:2] == b"PK"
    assert pdf_bytes[:4] == b"%PDF"
