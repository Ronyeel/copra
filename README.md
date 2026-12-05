# COPRA RISK ANALYTICS

**A Localized Python-Based Monte Carlo Simulation Model for Assessing Copra Farmer Income Risk and Variability under Price and Yield Uncertainty in Camarines Norte**

An academic, research-grade Monte Carlo simulation application built with Python and Streamlit. It serves as the computational instrument for evaluating copra farmer net income risk, financial loss probability, scenario outcomes, input sensitivity, numerical convergence, and model verification in Camarines Norte.

---

## Core Mathematical Model

All Monte Carlo iterations refer to the **same reference farm and production cycle** using consistent units (`kg/cycle`, `PHP/kg`, `PHP/cycle`):

- **Gross Revenue:** `GR = Y × P`
- **Total Production Cost:** `C = L + H + D + T + O` (or documented total cost without double-counting)
- **Net Income per Iteration:** `NI_i = Y_i × P_i - C_i`
- **Probability of Financial Loss:** `P(NI < 0) = Count(NI_i < 0) / N`
- **Monte Carlo Standard Error:** `MCSE = SD(NI) / √N`

The simulator computes 16+ statistical risk measures (Mean, Median, Standard Deviation, Min/Max, 5th/10th/25th/75th/90th/95th Percentiles, Probability of Financial Loss, Probability of Positive Income, MCSE, Confidence Interval of the Estimated Mean, and Lower-5% Expected Shortfall / CVaR).

---

## Key Features & Navigation Modules

1. **01 — Overview** — Study framing, active reference farm status, latest simulation snapshot, and Net Income distribution preview.
2. **02 — Data Input** — Reference farm setup, editable manual data entry tables, downloadable 6-worksheet Excel template, multi-sheet Excel/CSV import with column mapping, non-silent row-level validation & review, and full data provenance tracking.
3. **03 — Distribution Setup** — Configurable probability distributions (Triangular, Uniform, Normal, Lognormal with explicit arithmetic vs. log-scale parameters, Fixed, Empirical), live distribution shape previews prior to simulation, and SciPy empirical fitting with parametric bootstrap Kolmogorov-Smirnov diagnostics.
4. **04 — Monte Carlo Simulation** — Active input assumption audit table, iteration count (1,000–1,000,000), reproducible seed (`numpy.random.default_rng`), optional Gaussian copula dependence, vectorized execution with progress bar, and auditable raw iteration preview.
5. **05 — Results Analysis** — Tabbed interactive Plotly visualizations (Net Income Histogram with loss/positive regions, CDF, Yield/Price/Cost distributions, Gross Revenue vs. Net Income, Loss vs. Positive breakdown), all 16+ risk measures, and explicit distinction between SD, MCSE, and Mean CI.
6. **06 — Scenario Analysis** — Six configurable scenarios (Typical, Favorable, Unfavorable, Price Sensitivity, Yield Sensitivity, Combined Uncertainty) with explicit illustrative labeling.
7. **07 — Sensitivity Analysis** — Tornado chart, One-at-a-Time (OAT) impact curves, Combined Yield × Price heatmaps, and Spearman/Pearson correlations with explicit independence vs. correlation regime documentation.
8. **08 — Model Assessment** — Automatic analytical verification (`Y=300`, `P=₱60`, `C=₱12,000` → `GR=₱18,000`, `NI=₱6,000`), input & computational verification, numerical convergence testing (1,000–100,000 checkpoints), and empirical validation when independent farm-level income data are provided.
9. **09 — Export Center** — Structured **8-worksheet formatted Excel workbook** (`.xlsx` with frozen headers, AutoFilter, PHP currency formats, and Simulation ID), memory-efficient **raw CSV export**, and **PDF Research Report** (`.pdf`).

---

## Project Structure

```text
copra/
├── app.py                          # Main Streamlit application entry point
├── requirements.txt                # Python dependencies
├── pytest.ini                      # Pytest configuration
├── README.md                       # Documentation
├── .streamlit/
│   └── config.toml                 # Clean agricultural analytics theme
├── core/
│   ├── __init__.py
│   ├── mathematical_model.py       # Deterministic & vectorized financial equations
│   ├── distributions.py            # Distribution specs, sampling, bootstrap KS fitting
│   ├── statistics.py               # 16+ risk metrics, SD vs. MCSE, Expected Shortfall
│   ├── simulation.py               # Vectorized Monte Carlo engine & Gaussian copula
│   ├── scenarios.py                # 6 configurable research scenarios
│   ├── sensitivity.py              # OAT, Tornado, 2-way combined, rank correlations
│   ├── convergence.py              # Numerical stability & convergence testing
│   ├── validation.py               # Analytical, input, computational & empirical checks
│   └── data_loader.py              # CSV/Excel loading & data quality validation
├── data/
│   └── README.md                   # User-supplied dataset guide (no fabricated records)
├── ui/
│   ├── __init__.py
│   ├── theme.py                    # Shared CSS, KPI cards & Plotly theme
│   ├── dashboard.py                # 1. Overview Dashboard
│   ├── configuration.py            # 2. Simulation Configuration
│   ├── data_management.py          # 3. Input Data Management
│   ├── distribution_analysis.py    # 4. Probability Distribution Analysis
│   ├── results.py                  # 5. Monte Carlo Simulation & Charts
│   ├── scenario_analysis.py        # 6. Scenario Analysis
│   ├── sensitivity_analysis.py     # 7. Sensitivity Analysis
│   ├── model_validation.py         # 8. Model Validation & Convergence
│   └── reports.py                  # 9. Results & Reports Export
├── utils/
│   ├── __init__.py
│   ├── formatting.py               # Philippine Peso (₱) & percentage formatting
│   ├── export_excel.py             # 9-sheet OpenPyXL research workbook generator
│   └── export_pdf.py               # 13-section ReportLab PDF research report generator
└── tests/
    ├── test_mathematical_model.py
    ├── test_distributions.py
    ├── test_simulation.py
    ├── test_statistics.py
    └── test_validation.py
```

---

## Installation & Execution

### Prerequisites
- Python **3.11 or newer**

### 1. Create and Activate a Virtual Environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Run the Application

```bash
streamlit run app.py
```

### 4. Run Automated Tests

```bash
pytest -v
```

---

## Research Integrity & Limitations

- **No Fabricated Data:** No synthetic PCA or Camarines Norte historical records are bundled. Default inputs are explicitly labeled as provisional assumptions.
- **No Exact Income Prediction:** Simulated outputs represent conditional probability distributions for a reference farm under stated assumptions, not exact forecasts of individual farmers' future earnings.
- **Convergence ≠ Validity:** Larger iteration counts reduce Monte Carlo Standard Error (`MCSE`), improving numerical precision, but do not validate misspecified input distributions.
- **Empirical Validation Transparency:** Empirical validation is reported only when independent farm-level income observations are uploaded.
