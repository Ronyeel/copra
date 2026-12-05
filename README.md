# Copra Risk Analytics

**A Localized Python-Based Monte Carlo Simulation Model for Assessing Copra Farmer Income Risk and Variability under Price and Yield Uncertainty in Camarines Norte**

## Modular Monolithic Architecture (7 Layers)

| Layer | Directory / Files | Responsibility |
| --- | --- | --- |
| 1. Presentation Layer | `app.py`, `ui/` (`overview.py`, `inputs.py`, `data_import.py`, `municipality_map.py`, `simulation.py`, `analysis.py`, `export_center.py`, `theme.py`) | Streamlit UI, single-page 8-section Results dashboard, Excel/CSV import UI |
| 2. Application & Service Layer | `services/` (`state_service.py`, `data_service.py`, `simulation_service.py`, `analysis_service.py`, `export_service.py`) | Session-state lifecycle, caching/invalidation, data validation, workflow orchestration |
| 3. Monte Carlo Simulation Engine | `core/mathematical_model.py`, `core/distributions.py`, `core/simulation.py` | Vectorized NumPy sampling, equations `GR = Y × P`, `C = L + H + D + T + O`, `NI = GR - C` |
| 4. Agricultural Data Layer | `data/municipality_data.py`, `data/importer.py`, `data/camarines_norte_municipalities.geojson` | Municipal price dataset loading, GeoJSON boundaries, PSGC/municipality matching |
| 5. Statistical Analysis Layer | `core/statistics.py`, `core/scenarios.py`, `core/sensitivity.py`, `core/convergence.py`, `core/validation.py` | Descriptive & risk metrics, scenario comparisons, tornado sensitivity, convergence |
| 6. Visualization Layer | `ui/charts.py`, `components/maplibre_cn/` | Unified Plotly research theme, WebGL Scattergl/2D density charts, MapLibre GL JS 3D map |
| 7. Export Layer | `exports/` (`excel_exporter.py`, `csv_exporter.py`, `pdf_exporter.py`) | Read-only 8-worksheet Excel workbook, Raw & Summary CSVs, ReportLab PDF report |

## Local Setup & Run

```bash
python -m venv .venv
.venv\Scripts\activate      # Windows
# source .venv/bin/activate # macOS / Linux
pip install -r requirements.txt
streamlit run app.py
```

## Automated Tests

```bash
pytest -v
```

## Render Deployment

The repository includes `render.yaml` and `requirements.txt` for direct deployment on Render as a Python Web Service (stateless, no persistent local disk required).
