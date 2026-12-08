# Copra Income Risk Simulator

**A Localized Python-Based Monte Carlo Simulation Model for Assessing Copra Farmer Income Risk and Variability under Price and Yield Uncertainty in Camarines Norte**

**Repository:** https://github.com/Ronyeel/copra

Copra Income Risk Simulator is a web-based Monte Carlo simulation tool built in Python to estimate net-income variability, break-even farmgate prices, and the probability of financial loss per harvest cycle for copra farming in Camarines Norte, Philippines. It combines historical municipal copra price records (2016–2025), consultation-informed cost and yield assumptions, interactive provincial mapping, scenario and sensitivity analysis, and exportable Excel, CSV, and PDF research outputs.

It was developed to support agricultural researchers, students, local government planners, and Philippine Coconut Authority (PCA) personnel who need a transparent, reproducible way to evaluate farm-level income risk rather than relying only on single-point averages.

## Table of Contents

- [Research Background](#research-background)
- [Research Methodology](#research-methodology)
- [System Features](#system-features)
- [Technology Stack](#technology-stack)
- [System Requirements](#system-requirements)
- [Installation and Setup](#installation-and-setup)
- [User Guide — How to Use the System](#user-guide--how-to-use-the-system)
- [Dataset Documentation](#dataset-documentation)
- [Reproducing the Research Results](#reproducing-the-research-results)
- [Project Directory Structure](#project-directory-structure)
- [Troubleshooting](#troubleshooting)
- [Research Limitations](#research-limitations)
- [Citation and Academic Attribution](#citation-and-academic-attribution)
- [License and Contributions](#license-and-contributions)

---

## Research Background

Coconut and copra production remain central to rural livelihoods in Camarines Norte. However, farm-level earnings fluctuate substantially across harvest cycles because dried copra yields vary, farmgate selling prices shift with market conditions, and expenses for labor, harvesting, drying, and transportation can offset gross revenues.

Conventional income estimates that rely on a single historical average of yield, price, and cost provide a useful starting point, yet they hide both the spread of possible outcomes and the likelihood of operating at a loss during unfavorable cycles. To address this gap, the study applies Monte Carlo simulation in Python to evaluate thousands of simulated harvest cycles under explicitly documented input distributions and scenarios.

The system is designed to support agricultural economics coursework, local planning exercises, and sensitivity investigations by:

- Representing yield, selling price, and production cost as either fixed values, empirical municipal pools, or probability distributions.
- Quantifying downside risk metrics—specifically loss probability and lower-tail outcomes—alongside expected net income.
- Separating documented municipal observations from provisional assumptions so results are interpreted as conditional risk estimates rather than exact forecasts of individual farmer earnings.

---

## Research Methodology

### 1. Mathematical Model

All computations evaluate a consistently defined reference farm over a single production cycle using uniform units (`kg/cycle` for yield, `PHP/kg` for selling price, and `PHP/cycle` for costs and net income).

- **Gross Revenue ($GR$):**
  $$GR = Y \times P$$
  where $Y \ge 0$ is marketable copra yield (`kg/cycle`) and $P > 0$ is the farmgate selling price (`PHP/kg`).

- **Total Production Cost ($C$):**
  $$C = L + H + D + T + O$$
  where $L$, $H$, $D$, $T$, and $O$ denote labor, harvesting, drying, transportation, and other non-overlapping cycle costs (`PHP/cycle`). When component-level costs are unavailable, a single total production cost distribution or fixed figure is used instead so expenses are never double-counted.

- **Net Income per Simulation Iteration ($NI_i$):**
  $$NI_i = Y_i P_i - C_i, \quad i = 1, 2, \ldots, N$$

- **Summary and Risk Measures:**
  - Mean net income: $\overline{NI} = \frac{1}{N}\sum_{i=1}^{N} NI_i$
  - Sample standard deviation: $s_{NI} = \sqrt{\frac{1}{N-1}\sum_{i=1}^{N}(NI_i - \overline{NI})^2}$
  - Probability of financial loss: $\widehat{P}(NI < 0) = \frac{1}{N}\sum_{i=1}^{N}\mathbf{1}(NI_i < 0)$
  - Break-even farmgate price: $BE = \overline{C} / \overline{Y}$ (or $C / Y$ when fixed)
  - Monte Carlo standard error (numerical sampling precision of the mean): $\text{MCSE} = s_{NI} / \sqrt{N}$
  - Expected Shortfall (worst 5% tail average): mean of simulated outcomes at or below the 5th percentile ($P_5$).

### 2. Data Collection, Preprocessing, and Modeling Workflow

```mermaid
flowchart LR
    A["Municipal Price Workbook (.xlsx) & Uploaded CSV/Excel"] --> B["Validation & Cleaning (Blanks Preserved as NaN)"]
    B --> C["Input Specification (Fixed, Parametric, or Empirical Pool)"]
    C --> D["Vectorized Monte Carlo Engine (N Iterations, Seed = 42)"]
    D --> E["Risk Metrics & Charts (Mean, Median, P5-P95, Loss %, Break-Even)"]
    D --> F["Scenarios, Sensitivity, Convergence & Verification"]
    E --> G["Excel, CSV & PDF Exports"]
    F --> G
```

### 3. Input Modeling and Statistical Methods

- **Missing-Value Policy:** Blank cells in municipal price tables or uploaded spreadsheets are preserved as `NaN` (missing). They are never replaced with zero or interpolated.
- **Supported Input Distributions:** `fixed`, `triangular`, `uniform`, `normal` (lower-truncated at `0` for yield/cost and `> 0` for price), `lognormal` (parameterized via arithmetic mean and standard deviation converted to $\mu_{\log}$ and $\sigma_{\log}$), and `empirical` (bootstrap resampling with replacement from observed records).
- **Distribution Goodness-of-Fit (`core/distributions.py`):** When at least 15 comparable observations exist (30+ recommended), candidate distributions (`Lognormal`, `Normal`, `Triangular`, `Uniform`) are evaluated using maximum likelihood estimation, AIC, BIC, and a **parametric bootstrap Kolmogorov–Smirnov (KS) test**. Using a bootstrap KS p-value avoids the common error of reading an uncorrected asymptotic KS p-value after estimating distribution parameters from the same dataset.
- **Convergence Testing (`core/convergence.py`):** Evaluates numerical stability by running separate simulations at checkpoints (`1,000`, `5,000`, `10,000`, `25,000`, `50,000`, and optionally `100,000` runs) with the configured inputs and seed, then checks whether the relative change in mean net income falls within a user-specified tolerance (default `0.50%`). Estimates may fluctuate between checkpoints; MCSE is also reported for each run.
- **Verification and Validation (`core/validation.py`):**
  1. *Mathematical verification:* Checks the deterministic identity $300\text{ kg} \times \text{PHP } 60/\text{kg} - \text{PHP } 12{,}000 = \text{PHP } 6{,}000$ ($GR = \text{PHP } 18{,}000$).
  2. *Input validation:* Verifies iteration bounds (`1,000` to `1,000,000`), non-negative seed, domain bounds ($Y \ge 0$, $P > 0$, $C \ge 0$), and mutual exclusivity of itemized vs. total cost mode.
  3. *Computational verification:* Checks bit-exact seed reproducibility, output dimensions, formula identity across all rows, probability partition ($\sum P = 1$), and the $\text{MCSE}$ identity.
  4. *Empirical validation:* Runs a two-sample KS test and Mann–Whitney U test only when independent observed farm-level net-income data (`n >= 10`) are uploaded; otherwise, it explicitly reports that empirical validation could not be performed.

### 4. Original Study Methodology vs. Additional Software Capabilities

| Aspect | Original Research Study | Additional Software Capabilities |
|---|---|---|
| Core equations & risk metrics | `GR = Y * P`, `C = L+H+D+T+O`, `NI = GR - C`, mean, SD, quantiles, loss probability | Break-even price KPI, Expected Shortfall (5% tail), plain-English risk summary |
| Price & yield configurations | Farmer-reported 2,800 kg/year converted to 700 kg/cycle across four harvests; ₱16k/₱20k/₱24k costs; 2016–2025 empirical pools; Log-normal (`34.84 ± 13.55`) + Triangular (`16k–20k–24k`) | Interactive Uniform/Normal/Triangular/Lognormal/Fixed/Empirical editors and itemized cost breakdown |
| Sensitivity & scenarios | Six Table V scenarios, yield × cost benchmarks, price-pool sensitivity | One-at-a-time tornado chart, 5 × 5 yield × price heatmap, Spearman & Pearson correlations, optional Gaussian copula in `core/simulation.py` (disabled by default) |
| Geospatial & reporting | Camarines Norte 12-municipality scope | Interactive 3D MapLibre choropleth map, Excel/CSV data importer with wide-table unpivoting, 8-sheet Excel, CSV, and PDF report exports |

---

## System Features

- **Monte Carlo Simulation Workspace (`Simulation` tab):** Executes vectorized simulations (`1,000` to `1,000,000` runs) with configurable random seed and confidence level. Produces a plain-English risk summary, four summary cards (Average Net Income, Typical Income/Median, Chance of Loss, Break-Even Price), a Net Income outcome histogram with trend curve, a running-average stability trace, and a summary statistics table.
- **Custom Inputs (`Inputs & Map` → `Farm & Price Inputs`):** Configure yield, farmgate price, and either single total cost or itemized cost components (`L + H + D + T + O`) with the available distribution selectors. Includes a researcher **Distribution Fit Diagnostics** panel (AIC and bootstrap KS test).
- **Interactive Camarines Norte 3D Map (`Inputs & Map` → `Camarines Norte 3D Map`):** Renders all 12 Camarines Norte municipalities using GeoJSON boundaries and MapLibre GL JS. Users can switch map layers (`Farmgate Price`, `Simulated Loss Risk`, plus `Copra Yield` and `Production Cost` when uploaded), filter by year (`2016–2025`), inspect annual price trends, and transfer a municipality's observed prices directly into the simulation inputs with one click.
- **Excel & CSV Dataset Importer (`Inputs & Map` → `Import Excel / CSV`):** Reads `.xlsx`, `.xls`, and `.csv` files, automatically reshapes wide `Municipality × Year` tables into long format, validates numeric domains while preserving blank cells as missing, links matched municipalities to the 3D map, and accepts an optional observed net-income column for empirical validation.
- **Risk, Scenario, Sensitivity & Verification Analysis (`Analysis` tab):**
  - *Risk & Inputs:* Cumulative probability chart (`Chance of Earning Up To Any Amount`), percentile breakdown bar chart, and simulated input histograms.
  - *Scenarios & Benchmarks:* Runs the six standard stress scenarios (Typical, Favorable, Unfavorable, Price Sensitivity, Yield Sensitivity, Combined Uncertainty) as well as three cost benchmarks for the `700 kg/cycle` annual-yield average and empirical price-pool sensitivity checks.
  - *What Drives Risk:* Tornado chart, combined `Yield × Price` mean net-income heatmap, and Spearman/Pearson correlation table.
  - *Reliability & Checks:* Convergence checkpoints (`1,000` to `50,000`/`100,000` runs), MCSE decay chart, mathematical verification (`300 × 60 − 12,000 = 6,000`), input/engine verification checklists, and empirical validation status.
- **Export Center (`Export` tab):** Generates a read-only 8-worksheet `.xlsx` workbook, raw iteration `.csv`, statistical summary `.csv`, and formatted `.pdf` research report with embedded charts.

---

## Technology Stack

| Technology | Purpose | Version |
|---|---|---|
| Python | Core runtime and computational backend | 3.14 (3.12+ compatible; `render.yaml` specifies `3.12.7`) |
| Starlette | ASGI web framework and REST API routing | `>=0.38.0` (tested on `1.10.0`) |
| Uvicorn | ASGI HTTP server | `>=0.30.0` (tested on `0.55.0`) |
| NumPy | Vectorized random sampling and array arithmetic | `>=1.26.0` (tested on `2.5.5`) |
| SciPy | Probability distributions, KDE, KS & Mann–Whitney tests | `>=1.13.0` (tested on `1.18.1`) |
| Pandas | Tabular data cleaning, unpivoting, and summaries | `>=2.2.0` (tested on `3.1.1`) |
| OpenPyXL | Reading `.xlsx` data and writing 8-sheet Excel workbooks | `>=3.1.5` (tested on `3.1.5`) |
| ReportLab | Programmatic PDF research report generation | `>=4.2.0` (tested on `5.1.2`) |
| Pytest | Automated verification and API test suite | `>=8.0.0` (tested on `9.2.0`) |
| Plotly.js | Interactive browser charts (loaded via CDN in `web/index.html`) | `2.35.2` |
| MapLibre GL JS | 3D municipal choropleth map (loaded via CDN in `web/index.html`) | `4.7.1` |

*(Note: Matplotlib is optionally used by `exports/pdf_exporter.py` if installed in the environment; otherwise ReportLab falls back to built-in vector bar charts.)*

---

## System Requirements

- **Operating System:** Windows 10/11, macOS, or Linux.
- **Runtime:** Python 3.12 or newer (3.14 verified locally).
- **Python Dependencies:** Listed in [`requirements.txt`](requirements.txt).
- **Database:** None required. All datasets and simulation results run in memory from local Excel/CSV/GeoJSON files.
- **Browser & Network:** Any modern desktop or mobile web browser (Chrome, Edge, Firefox, Safari). An internet connection is needed for the browser to load Plotly.js, MapLibre GL JS, and map label glyphs from their public CDNs; core Python calculations run locally.
- **Hardware:** Standard laptop or desktop (4 GB+ RAM recommended; 10,000-iteration runs finish in a few milliseconds).

---

## Installation and Setup

1. **Prerequisites:** Install Python 3.12+ (with `pip` and `venv`) and optionally Git.
2. **Get the Project Files:** Clone the repository or extract the project archive:
   ```bash
   git clone https://github.com/Ronyeel/copra.git
   cd copra
   ```
3. **Create and Activate a Virtual Environment:**
   - On Windows (PowerShell):
     ```powershell
     python -m venv .venv
     .\.venv\Scripts\Activate.ps1
     ```
   - On macOS / Linux:
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```
4. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
5. **Configure Environment Variables (Optional):**
   - By default, [`server.py`](server.py) serves on `127.0.0.1` port `3000`. Set the `PORT` environment variable only if you need a different port.
6. **Confirm Required Data Files:** Verify that [`data/camarines_norte_municipalities.geojson`](data/camarines_norte_municipalities.geojson) is in `data/`. To run empirical municipal benchmarks or map-based historical price views, place your municipal price workbook (`Municipal_Copra_Prices_2016_2025.xlsx`) in the project root or upload your `.xlsx`/`.csv` dataset in the UI via **Inputs & Map → Import Excel / CSV**.
7. **Start the Application:**
   ```bash
   python server.py
   ```
   Then open **http://127.0.0.1:3000** in your browser.
8. **Verify the Installation with Automated Tests:**
   ```bash
   pytest -v
   ```
   All 6 tests in [`tests/test_architecture_workflow.py`](tests/test_architecture_workflow.py) should pass.

---

## User Guide — How to Use the System

1. **Launch and Open the Simulator:** Start `python server.py` and visit `http://127.0.0.1:3000`. The app opens on the **Simulation** tab with the Camarines Norte study baseline already loaded.
2. **Run a Quick Simulation:** Leave **Simulation Runs** at `10000` and click **Run Simulation**. Within a second, you will see:
   - A plain-English summary explaining expected earnings, median outcome, loss risk, and break-even price.
   - Four key cards: **Average Net Income**, **Typical Income (Median)**, **Chance of Loss**, and **Break-Even Price**.
   - **Possible Net Income Outcomes** (percentage histogram with trend curve and reference markers) and **Average Net Income Stability** (running average with 95% confidence band).
   - **Harvest Cycle Income Summary** table. Click **Expand** above any chart to inspect it full-screen.
3. **Configure Inputs (`Inputs & Map` → `Farm & Price Inputs`):**
   - Pick an **Input Method** for **Copra Yield**, **Farmgate Price** (including `Historical Municipal Price Pool`), and **Production Cost** (`Single Total Cost per Cycle` or `Itemized Costs`).
   - Click **Apply Inputs & Run Simulation** when finished.
4. **Use Municipality Data from the 3D Map (`Inputs & Map` → `Camarines Norte 3D Map`):**
   - Click any of the 12 municipalities on the 3D map (or choose it from the **Municipality** dropdown).
   - Use **Year Filter** to inspect a single year or all available years (`2016–2025`).
   - Click **Use Municipality Data** to load that municipality's observed prices into your simulation setup, then click **Run Simulation Now**.
5. **Upload Your Own Data (`Inputs & Map` → `Import Excel / CSV`):**
   - Select an `.xlsx`, `.xls`, or `.csv` file. Wide `Municipality × Year` tables are automatically reshaped into row format.
   - Location values from uploaded records populate the farm-location and imported-location selectors. Use a unique label such as `Town, Province` if place names repeat. Imported locations outside Camarines Norte remain usable for input summaries and simulations; the bundled boundary map and choropleth currently cover Camarines Norte only and require matching GeoJSON to map other areas.
   - Review the preview table, verify column matching (including optional **Observed Net Income** if you want empirical validation), and click **Import Valid Records**.
6. **Explore Deeper Analysis (`Analysis` tab):**
   - **Risk & Inputs:** Inspect the cumulative probability curve (`Chance of Earning Up To Any Amount`), percentile bar chart, and input histograms.
   - **Scenarios & Benchmarks:** Compare the six what-if scenarios, or click **Compare Cycle Costs & Price Pools** to inspect cost benchmarks and temporal price regimes.
   - **What Drives Risk:** Adjust **Input Change Tested (± %)** and view the tornado chart, `Yield × Price` heatmap, and correlation table.
   - **Reliability & Checks:** Inspect convergence checkpoints (`1,000`–`50,000`/`100,000` runs), mathematical verification, input/engine check badges, and empirical validation results.
7. **Export Outputs (`Export` tab):** Download the 8-sheet **Excel Workbook (`.xlsx`)**, **Raw Simulation Runs (`.csv`)**, **Statistical Summary (`.csv`)**, or **PDF Report (`.pdf`)**.

---

## Dataset Documentation

| Item | Description |
|---|---|
| Dataset Name | `Municipal_Copra_Prices_2016_2025.xlsx` (PCA Camarines Norte office workbook supplied by the researcher) |
| Original Source | Philippine Coconut Authority (PCA), Camarines Norte office |
| Coverage Period | 2016–2025 (10 annual periods) |
| Geographic Coverage | All 12 municipalities of Camarines Norte (Basud, Capalonga, Daet, Jose Panganiban, Labo, Mercedes, Paracale, San Lorenzo Ruiz, San Vicente, Santa Elena, Talisay, Vinzons) |
| File Format | Microsoft Excel (`.xlsx`) with 4 worksheets: `Municipality Prices`, `Price Records`, `Data Dictionary`, `Dataset Summary` |
| Variables | `municipality`, `year`, `copra_price`, `unit`, `data_status` |
| Units | The PCA workbook's Data Dictionary marks the unit as unspecified. The simulator's income calculations interpret the values as `PHP/kg` for the reported scenarios; confirm this unit and price definition with PCA before treating the PHP results as verified estimates. |

**Data availability:** The PCA Camarines Norte workbook supplied by the researcher is bundled in the project root as `Municipal_Copra_Prices_2016_2025.xlsx`. The default empirical loader uses the `Municipality Prices` sheet selected for this study. The default parametric simulation can also run without that workbook.

### Dataset Structure, Missing Values, and Spatial File

- **Structure:** `Municipality Prices` holds a wide `12 × 10` matrix. The simulator unpivots this selected sheet into 120 municipality-year prices.
- **Reconciled records:** During workbook preparation, three numeric values in `Municipality Prices` had been left blank in `Price Records`. The researcher confirmed this was an entry error. The bundled workbook now fills those long-sheet cells from the matching wide-sheet values, so both sheets contain 120 available prices. The corrections copy values already present in the PCA-supplied wide sheet; the workbook does not specify a price unit, which still requires confirmation from PCA Camarines Norte.
- **Spatial Boundaries (`data/camarines_norte_municipalities.geojson`):** Contains 12 polygon features with `muni_id`, official `name`, 10-digit `psgc` code, `area_km2`, `centroid_lon`, and `centroid_lat`.
- **Custom Datasets:** Additional datasets placed in `data/` or uploaded via the UI are not redistributed in the repository unless explicitly added; [`data/README.md`](data/README.md) documents recommended column headers.

---

## Reproducing the Research Results

### 1. Default Parametric Baseline (Paper Section III — Continuous Risk Profile)

Running the default configuration (`SimulationConfig()` with `N = 10,000`, `seed = 42`, Yield `Fixed = 700 kg/cycle`, Price `LogNormal(mean = 34.84, std = 13.55)`, Total Cost `Triangular(16,000, 20,000, 24,000)`) produces the following exact output:

- **Mean Net Income:** `PHP 4,297.44 / cycle` (`MCSE = PHP 96.78`)
- **Median Net Income:** `PHP 2,700.82 / cycle`
- **Standard Deviation:** `PHP 9,677.71 / cycle`
- **5th Percentile (Bottom 5% Cutoff):** `-PHP 8,247.87 / cycle`
- **95th Percentile:** `PHP 22,314.25 / cycle`
- **Probability of Financial Loss $P(NI < 0)$:** `36.82%` (`63.18%` positive)
- **Break-Even Selling Price:** `PHP 28.60 / kg` (based on simulated mean cost)

### 2. PCA Empirical Municipal Price Benchmarks (researcher-supplied workbook)

Using the **Scenarios & Benchmarks → Compare Cycle Costs & Price Pools** action (or `run_yield_cost_benchmarks` and `run_pool_sensitivity` in [`core/scenarios.py`](core/scenarios.py) with `N = 10,000`, `seed = 42`) on the selected `Municipality Prices` sheet (`120` values):

| Yield (kg/cycle) | Cost (PHP) | Break-Even (PHP/kg) | MC Mean NI (PHP) | Exact Mean NI (PHP) | MC Loss (%) | Exact Loss (%) |
|---:|---:|---:|---:|---:|---:|---:|
| 700 | 16,000 | 22.86 | 8,296.43 | 8,384.56 | 2.57% | 2.50% |
| 700 | 20,000 | 28.57 | 4,296.43 | 4,384.56 | 34.90% | 34.17% |
| 700 | 24,000 | 34.29 | 296.43 | 384.56 | 65.82% | 65.00% |

*Reproducibility and data note:* These results use all 120 prices in the workbook (mean 34.84, sample SD 13.55). The researcher corrected three blank `Price Records` cells using corresponding values already present in `Municipality Prices`; the bundled workbook now has 120 available records in both sheets. The study uses the PCA-confirmed unit PHP/kg; the workbook's Data Dictionary does not itself record that unit. Results are deterministic for a given dataset, `seed`, and `N` under the same NumPy `default_rng` version; changing the seed, iteration count, or dataset rows will produce different Monte Carlo sampling fluctuations.

### 3. Deterministic Verification Check

Under **Analysis → Reliability & Checks**, the mathematical test case verifies:
- `Yield = 300 kg`, `Price = PHP 60/kg`, `Cost = PHP 12,000` → `Gross Revenue = PHP 18,000.00`, `Net Income = PHP 6,000.00` (`PASS`).

---

## Project Directory Structure

```text
copra/
├── core/
│   ├── convergence.py                  # Multi-N numerical stability checks and MCSE decay
│   ├── distributions.py                # Distribution specs, vectorized sampling, bootstrap KS fitting
│   ├── mathematical_model.py           # Exact GR, C, NI, and break-even price equations
│   ├── scenarios.py                    # 6 stress scenarios, yield x cost benchmarks, pool sensitivity
│   ├── sensitivity.py                  # OAT sensitivity, tornado swing, 2-way grid, correlations
│   ├── simulation.py                   # SimulationConfig, SimulationResult, Gaussian copula, engine
│   ├── statistics.py                   # Descriptive & financial risk summary statistics
│   └── validation.py                   # Mathematical, input, computational, and empirical validation
├── data/
│   ├── camarines_norte_municipalities.geojson  # 12-municipality boundaries & centroids
│   ├── importer.py                     # Excel (.xlsx/.xls) and CSV reading utilities
│   ├── municipality_data.py            # Municipal aggregation, price pools, map choropleth styling
│   └── README.md                       # Notes on expected user-supplied dataset formats
├── exports/
│   ├── csv_exporter.py                 # Raw iteration and statistical summary CSV writers
│   ├── excel_exporter.py               # Formatted 8-worksheet .xlsx workbook builder
│   └── pdf_exporter.py                 # ReportLab + Matplotlib/vector PDF generator
├── services/
│   ├── analysis_service.py             # Cached scenario, sensitivity, convergence, verification helpers
│   ├── data_service.py                 # Upload inspection, wide-to-long unpivoting, validation
│   ├── export_service.py               # Service-layer export wrappers
│   └── simulation_service.py           # Fingerprint-cached simulation execution
├── tests/
│   └── test_architecture_workflow.py   # End-to-end math, import, service, API, and export tests
├── utils/
│   └── formatting.py                   # PHP, percentage, and number formatters
├── web/
│   ├── app.js                          # Client state, MapLibre map, import & analysis UI
│   ├── charts.js                       # Unified Plotly chart theme, renderers, and modal zoom
│   ├── index.html                      # Single-page web interface
│   └── styles.css                      # Responsive layout and visual styling
├── pytest.ini                          # Pytest configuration
├── render.yaml                         # Render deployment configuration (uvicorn server:app)
├── requirements.txt                    # Python package requirements
├── server.py                           # Starlette ASGI backend and static web server
└── README.md                           # Project documentation
```

---

## Troubleshooting

- **Command `python` opens Microsoft Store or is not found (Windows):** Ensure Python 3.12+ is installed and added to `PATH`, or run directly through the virtual environment executable (`.\.venv\Scripts\python.exe server.py`).
- **Missing package errors (`ModuleNotFoundError`):** Confirm your virtual environment is activated before running `pip install -r requirements.txt` and `python server.py`.
- **Port 3000 already in use:** Set a different port before launching:
  - PowerShell: `$env:PORT="3050"; python server.py`
  - bash: `PORT=3050 python server.py`
- **3D Map or Charts do not render:** Ensure your browser has internet access to load `maplibre-gl@4.7.1`, `plotly-2.35.2`, and the MapLibre font glyphs CDN.
- **Excel/CSV upload rejected:** Ensure at least one numeric variable (`price`, `yield`, `cost`, or `farm_income`) is mapped, selling prices are strictly positive (`> 0`), and municipality names match one of the 12 official Camarines Norte municipalities (or unmap the municipality column if importing province-wide/single-farm records).
- **`Starlette` TestClient fails with missing `httpx`:** The automated test suite in [`tests/test_architecture_workflow.py`](tests/test_architecture_workflow.py) invokes the ASGI app directly without requiring `httpx`; run `pytest -v` directly.

---

## Research Limitations

- **Conditional Outputs, Not Individual Forecasts:** Simulated distributions characterize possible net-income outcomes conditional on the configured distributions and cost assumptions. They do not predict an individual farmer's future earnings or represent province-wide farm-level averages.
- **Annual Yield Allocation:** The farmer-reported `2,800 kg/year` is represented as an average `700 kg/cycle` across four harvests. This equal allocation does not capture seasonal differences in actual cycle yields; collecting cycle-level records would allow the simulator to represent those differences directly.
- **Municipal Price Workbook:** The bundled PCA Camarines Norte workbook contains 120 available prices in both sheets after the researcher corrected three long-sheet blanks using the corresponding wide-sheet values. The study uses the PCA-confirmed PHP/kg unit, although the workbook's Data Dictionary leaves its unit field blank.
- **Input Independence Default:** Yield, price, and production cost are sampled independently by default (`use_copula=False`) because available data do not establish empirical joint dependence.
- **Empirical Validation Scope:** No historical farm-level net-income series is bundled with the repository; empirical validation (`KS` and `Mann–Whitney U` tests) is only active when an independent observed net-income dataset is uploaded.

---

## Citation and Academic Attribution

If you use this software, its workflow, or the bundled municipal dataset in academic work, please cite the original study and acknowledge the software authors:

**Study Authors & Affiliation:**
- Joaquin Railey Pineda, Louise James B. Rada, Exequiel Reyes, and Ronniel S. Victa
- College of Computing and Multimedia Studies, University of Camarines Norte, Daet, Philippines

**Manuscript Title:**
- *"A Localized Python-Based Monte Carlo Simulation Model for Assessing Copra Farmer Income Risk and Variability under Price and Yield Uncertainty in Camarines Norte"*

**Suggested BibTeX Template (complete publication venue, year, and DOI once published):**

```bibtex
@unpublished{pineda_copra_mc_camnorte,
  author = {Pineda, Joaquin Railey and Rada, Louise James B. and Reyes, Exequiel and Victa, Ronniel S.},
  title  = {A Localized Python-Based Monte Carlo Simulation Model for Assessing Copra Farmer Income Risk and Variability under Price and Yield Uncertainty in Camarines Norte},
  url    = {https://github.com/Ronyeel/copra},
  note   = {College of Computing and Multimedia Studies, University of Camarines Norte, Daet, Philippines (Year, venue, and DOI to be added upon publication)}
}
```

---

## License and Contributions

No `LICENSE` file is currently included in this repository, so permissions for reuse, modification, and redistribution have not yet been formally specified. Contact the authors before redistributing or incorporating the code or bundled dataset into external projects.

Contributions and academic feedback are welcome:
- **Bug reports:** Open an issue describing the input parameters, file format, and steps that triggered the problem.
- **Improvements and extensions:** Fork the repository, add unit tests in `tests/` for any mathematical or data-handling changes, verify `pytest -v` passes, and submit a pull request.
- **Additional research data:** If adding validated Camarines Norte yield or itemized cost surveys, preserve missing observations as blanks and document sources and units clearly in `data/README.md`.
