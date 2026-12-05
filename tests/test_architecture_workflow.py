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

from core.mathematical_model import (
    compute_breakeven_price,
    compute_gross_revenue,
    compute_net_income,
    compute_total_production_cost,
)
from core.scenarios import run_pool_sensitivity, run_yield_cost_benchmarks
from core.simulation import SimulationConfig, run_monte_carlo_simulation
from core.validation import run_mathematical_verification
from data.municipality_data import get_price_pool, load_default_municipal_price_table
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
from server import _build_chart_payload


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

    # Web chart payload (histogram, KDE, running mean, CDF, scatter, 2D density)
    chart_payload = _build_chart_payload(res1)
    assert len(chart_payload["histogram"]["centers"]) >= 10
    assert len(chart_payload["running_mean"]["mean"]) >= 5
    assert len(chart_payload["scatter"]["gr"]) >= 100
    assert len(chart_payload["scatter"]["density2d"]["z"]) >= 10

    # Read-only exports
    raw_csv = build_raw_csv(res1)
    sum_csv = build_summary_csv(res1)
    xl_bytes = build_excel_workbook(state, res1)
    pdf_bytes = build_pdf_report(state, res1)

    assert b"Net Income" in raw_csv
    assert b"Mean" in sum_csv
    assert xl_bytes[:2] == b"PK"
    assert pdf_bytes[:4] == b"%PDF"


def test_study_parametric_baseline_and_empirical_benchmarks() -> None:
    # Default SimulationConfig matches Paper Section III parametric run (seed=42, N=10,000)
    cfg = SimulationConfig()
    res = run_monte_carlo_simulation(cfg)
    assert abs(res.stats.mean - 4297.44) < 1.0
    assert abs(res.stats.median - 2700.82) < 1.0
    assert abs(res.stats.prob_loss - 0.3682) < 0.001
    assert abs(res.stats.breakeven_price - (res.stats.mean_production_cost / 700.0)) < 1e-6
    assert abs(float(compute_breakeven_price(20_000.0, 700.0)) - 28.57142857) < 1e-5

    tbl = load_default_municipal_price_table()
    assert tbl is not None
    arr_all, _, _ = get_price_pool({"price": tbl}, "all")
    arr_recent, _, _ = get_price_pool({"price": tbl}, "recent_2021_2025")
    assert len(arr_all) > len(arr_recent) > 0

    yc_df = run_yield_cost_benchmarks(arr_all, n_iterations=1_000, seed=42)
    assert len(yc_df) == 6
    pool_df = run_pool_sensitivity(tbl["df"], n_iterations=1_000, seed=42)
    assert len(pool_df) == 6


def test_server_api_endpoints_end_to_end() -> None:
    import asyncio
    import json
    from urllib.parse import urlsplit
    from server import app

    def _call_asgi(method: str, url: str, json_body: dict | None = None) -> tuple[int, bytes]:
        parts = urlsplit(url)
        body_bytes = json.dumps(json_body).encode("utf-8") if json_body is not None else b""
        headers = [(b"content-type", b"application/json")] if json_body is not None else []
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": parts.path,
            "raw_path": parts.path.encode("utf-8"),
            "query_string": parts.query.encode("utf-8"),
            "headers": headers,
            "server": ("127.0.0.1", 3000),
            "client": ("127.0.0.1", 12345),
        }
        sent: list[dict] = []
        req_sent = False

        async def receive():
            nonlocal req_sent
            if not req_sent:
                req_sent = True
                return {"type": "http.request", "body": body_bytes, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(msg):
            sent.append(msg)

        asyncio.run(app(scope, receive, send))
        status = next(m["status"] for m in sent if m["type"] == "http.response.start")
        content = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
        return status, content

    s_code, s_body = _call_asgi("GET", "/api/state")
    assert s_code == 200
    st = json.loads(s_body)
    assert st["has_price_pool"] is True
    assert len(st["municipalities"]) == 12

    # Run default study simulation with empirical pool
    c_sim, b_sim = _call_asgi(
        "POST",
        "/api/simulate",
        {
            "n_iterations": 2000,
            "seed": 42,
            "cost_mode": "total",
            "yield_dist": {"dist_type": "fixed", "params": {"value": 700}},
            "price_dist": {"dist_type": "empirical", "params": {"pool": "all"}},
            "total_cost_dist": {"dist_type": "fixed", "params": {"value": 20000}},
        },
    )
    assert c_sim == 200
    sim_data = json.loads(b_sim)
    assert sim_data["exact_empirical_loss"] is not None
    assert abs(sim_data["stats"]["breakeven_price"] - 20000 / 700) < 1e-4

    assert _call_asgi("POST", "/api/scenarios")[0] == 200
    assert _call_asgi("POST", "/api/study-benchmarks")[0] == 200
    assert _call_asgi("POST", "/api/sensitivity", {"swing_pct": 20})[0] == 200
    c_conv, b_conv = _call_asgi("POST", "/api/convergence", {"tolerance_pct": 0.5, "include_100k": False})
    assert c_conv == 200
    assert json.loads(b_conv)["math_verification"]["passed"] is True

    c_fit, b_fit = _call_asgi("POST", "/api/fit-price", {"pool": "all"})
    assert c_fit == 200
    assert len(json.loads(b_fit)["candidates"]) >= 1

    # Map endpoints
    assert _call_asgi("GET", "/api/map/data?mode=Copra%20Price")[0] == 200
    assert _call_asgi("GET", "/api/map/municipality/daet")[0] == 200
    c_use, b_use = _call_asgi("POST", "/api/map/use-for-sim", {"muni_id": "daet"})
    assert c_use == 200
    assert json.loads(b_use)["config"]["price_dist"]["params"]["pool"] == "muni:daet"

    # Exports
    assert _call_asgi("GET", "/api/export/excel")[0] == 200
    assert _call_asgi("GET", "/api/export/pdf")[0] == 200
    assert _call_asgi("GET", "/api/export/csv")[0] == 200
    assert _call_asgi("GET", "/api/export/summary-csv")[0] == 200
