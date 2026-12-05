/* Copra Risk Analytics — Native Zero-Lag Client (Python Starlette Backend) */

const COLORS = {
  forest: CopraCharts.THEME.primary,
  green: CopraCharts.THEME.positive,
  gold: CopraCharts.THEME.gold,
  red: CopraCharts.THEME.negative,
  charcoal: CopraCharts.THEME.text,
  muted: CopraCharts.THEME.muted,
  border: CopraCharts.THEME.border,
  grid: CopraCharts.THEME.grid,
};

const fmtPHP = CopraCharts.fmtPHP;
const fmtPct = CopraCharts.fmtPct;

let latestSim = null;
let renderedViewState = { simId: null, views: new Set() };
let currentPage = "overview";
let currentAnalysisTab = "overview";
let scatterViewMode = "scatter";

let geojsonCache = null;
let mapInstance = null;
let mapReady = false;
let mapHoveredId = null;
let latestMapData = null;
let selectedMuni = "daet";
let muniReqSeq = 0;

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") CopraCharts.closeChartModal();
});

// ------------------------------------------------------------------
// Instant 0ms Navigation + Tab-Aware Lazy Chart Rendering
// ------------------------------------------------------------------
function ensureVisibleChartsRendered() {
  if (!latestSim) return;
  if (renderedViewState.simId !== latestSim.simulation_id) {
    renderedViewState = { simId: latestSim.simulation_id, views: new Set() };
  }

  if (currentPage === "overview" && !renderedViewState.views.has("overview")) {
    CopraCharts.renderNetIncomeDistribution("chart-overview-dist", latestSim, 365);
    renderedViewState.views.add("overview");
  } else if (currentPage === "simulation" && !renderedViewState.views.has("simulation")) {
    CopraCharts.renderNetIncomeDistribution("chart-sim-dist", latestSim, 355);
    CopraCharts.renderRunningMeanTrace("chart-sim-trace", latestSim, 355);
    renderedViewState.views.add("simulation");
  } else if (currentPage === "analysis") {
    if (currentAnalysisTab === "overview" && !renderedViewState.views.has("an-overview")) {
      CopraCharts.renderCdfChart("chart-an-cdf", latestSim, 345);
      CopraCharts.renderRiskQuantiles("chart-an-quantiles", latestSim, 345);
      renderedViewState.views.add("an-overview");
    } else if (currentAnalysisTab === "dist" && !renderedViewState.views.has("an-dist")) {
      CopraCharts.renderNetIncomeDistribution("chart-an-hist", latestSim, 375);
      CopraCharts.renderInputDistribution("chart-an-yield", "yield", latestSim, 290);
      CopraCharts.renderInputDistribution("chart-an-price", "price", latestSim, 290);
      CopraCharts.renderInputDistribution("chart-an-cost", "cost", latestSim, 290);
      updateScatterChart();
      renderedViewState.views.add("an-dist");
    }
  }
}

function setScatterView(mode) {
  scatterViewMode = mode;
  document.querySelectorAll("#scatter-view-toggle .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === mode);
  });
  updateScatterChart();
}

function updateScatterChart() {
  if (!latestSim) return;
  const chk = document.getElementById("scatter-trend-chk");
  const showTrend = chk ? chk.checked : true;
  CopraCharts.renderGrossRevenueVsNetIncome("chart-an-scatter", latestSim, scatterViewMode, showTrend, 410);
}

function goPage(page) {
  currentPage = page;
  document.querySelectorAll(".page").forEach((el) => el.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.page === page));
  const target = document.getElementById(`page-${page}`);
  if (target) target.classList.add("active");

  // Sync N and Seed between Inputs & Simulation
  if (page === "simulation") {
    document.getElementById("run-n").value = document.getElementById("sim-n").value;
    document.getElementById("run-seed").value = document.getElementById("sim-seed").value;
  } else if (page === "inputs") {
    document.getElementById("sim-n").value = document.getElementById("run-n").value;
    document.getElementById("sim-seed").value = document.getElementById("run-seed").value;
  }

  // Render active tab charts lazily and resize visible plots
  setTimeout(() => {
    ensureVisibleChartsRendered();
    document.querySelectorAll(`#page-${page} .js-plotly-plot`).forEach((p) => Plotly.Plots.resize(p));
    if (page === "inputs" && mapInstance && !document.getElementById("inputs-map").classList.contains("hidden")) {
      mapInstance.resize();
    }
  }, 25);
}

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => goPage(btn.dataset.page));
});

// Inputs Subtabs
document.querySelectorAll("#inputs-subtabs .subtab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#inputs-subtabs .subtab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    const sub = btn.dataset.sub;
    document.getElementById("inputs-params").classList.toggle("hidden", sub !== "params");
    document.getElementById("inputs-map").classList.toggle("hidden", sub !== "map");
    document.getElementById("inputs-import").classList.toggle("hidden", sub !== "import");
    if (sub === "map") initMapIfNeeded();
  });
});

// Analysis Subtabs
document.querySelectorAll("#analysis-subtabs .subtab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    currentAnalysisTab = btn.dataset.atab;
    document.querySelectorAll("#analysis-subtabs .subtab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    document.querySelectorAll(".atab").forEach((t) => t.classList.add("hidden"));
    const tab = document.getElementById(`atab-${btn.dataset.atab}`);
    tab.classList.remove("hidden");
    setTimeout(() => {
      ensureVisibleChartsRendered();
      tab.querySelectorAll(".js-plotly-plot").forEach((p) => Plotly.Plots.resize(p));
    }, 25);
  });
});

// ------------------------------------------------------------------
// Dynamic Input Parameter Fields
// ------------------------------------------------------------------
const DEFAULT_PARAMS = {
  yield: {
    triangular: { min: 250, mode: 400, max: 550 },
    uniform: { min: 250, max: 550 },
    normal: { mean: 400, std: 60 },
    lognormal: { param_mode: "arithmetic", mean: 400, std: 60 },
  },
  price: {
    lognormal: { param_mode: "arithmetic", mean: 48, std: 9 },
    triangular: { min: 35, mode: 48, max: 65 },
    normal: { mean: 48, std: 9 },
    uniform: { min: 35, max: 65 },
  },
};

function renderParamFields(prefix, customParams = null) {
  const type = document.getElementById(`${prefix}-type`).value;
  const wrap = document.getElementById(`${prefix}-params`);
  const p = customParams || DEFAULT_PARAMS[prefix][type];
  if (type === "triangular") {
    wrap.innerHTML = `
      <div class="field"><label>Min</label><input id="${prefix}-min" type="number" step="any" value="${p.min ?? 250}" /></div>
      <div class="field"><label>Most Likely</label><input id="${prefix}-mode" type="number" step="any" value="${p.mode ?? 400}" /></div>
      <div class="field"><label>Max</label><input id="${prefix}-max" type="number" step="any" value="${p.max ?? 550}" /></div>`;
  } else if (type === "uniform") {
    wrap.innerHTML = `
      <div class="field"><label>Min</label><input id="${prefix}-min" type="number" step="any" value="${p.min ?? 250}" /></div>
      <div class="field"><label>Max</label><input id="${prefix}-max" type="number" step="any" value="${p.max ?? 550}" /></div>`;
  } else {
    wrap.innerHTML = `
      <div class="field"><label>Mean</label><input id="${prefix}-mean" type="number" step="any" value="${p.mean ?? 48}" /></div>
      <div class="field"><label>Std Dev</label><input id="${prefix}-std" type="number" step="any" value="${p.std ?? 9}" /></div>`;
  }
}

function toggleCostMode() {
  const isTotal = document.getElementById("cost-mode").value === "total";
  document.getElementById("cost-itemized").classList.toggle("hidden", isTotal);
  document.getElementById("cost-total").classList.toggle("hidden", !isTotal);
}

function readDistSpec(prefix) {
  const dist_type = document.getElementById(`${prefix}-type`).value;
  const num = (id) => parseFloat(document.getElementById(id).value);
  if (dist_type === "triangular") return { dist_type, params: { min: num(`${prefix}-min`), mode: num(`${prefix}-mode`), max: num(`${prefix}-max`) } };
  if (dist_type === "uniform") return { dist_type, params: { min: num(`${prefix}-min`), max: num(`${prefix}-max`) } };
  if (dist_type === "lognormal") return { dist_type, params: { param_mode: "arithmetic", mean: num(`${prefix}-mean`), std: num(`${prefix}-std`) } };
  return { dist_type, params: { mean: num(`${prefix}-mean`), std: num(`${prefix}-std`) } };
}

function buildConfigPayload() {
  const n = parseInt(document.getElementById("run-n").value || document.getElementById("sim-n").value, 10);
  const seed = parseInt(document.getElementById("run-seed").value || document.getElementById("sim-seed").value, 10);
  const costMode = document.getElementById("cost-mode").value;
  const num = (id) => parseFloat(document.getElementById(id).value);
  return {
    farm_id: document.getElementById("farm-id").value,
    production_cycle: document.getElementById("farm-cycle").value,
    location: selectedMuni ? `${selectedMuni}, Camarines Norte` : "Camarines Norte",
    n_iterations: n,
    seed,
    cost_mode: costMode,
    yield_dist: readDistSpec("yield"),
    price_dist: readDistSpec("price"),
    labor_dist: { dist_type: "triangular", params: { min: num("c-l-min"), mode: num("c-l-mode"), max: num("c-l-max") } },
    harvesting_dist: { dist_type: "triangular", params: { min: num("c-h-min"), mode: num("c-h-mode"), max: num("c-h-max") } },
    drying_dist: { dist_type: "triangular", params: { min: num("c-d-min"), mode: num("c-d-mode"), max: num("c-d-max") } },
    transportation_dist: { dist_type: "triangular", params: { min: num("c-t-min"), mode: num("c-t-mode"), max: num("c-t-max") } },
    other_dist: { dist_type: "fixed", params: { value: num("c-o-val") } },
    total_cost_dist: { dist_type: "triangular", params: { min: num("c-tot-min"), mode: num("c-tot-mode"), max: num("c-tot-max") } },
  };
}

// ------------------------------------------------------------------
// Monte Carlo Execution & Charts (Delegated to CopraCharts)
// ------------------------------------------------------------------
function metricHTML(label, val, sub, cls = "") {
  return `<div class="metric"><div class="metric-label">${label}</div><div class="metric-val ${cls}">${val}</div><div class="metric-sub">${sub}</div></div>`;
}

function renderConciseResultsTable(containerId, rows) {
  const html = `<table><thead><tr><th>Measure</th><th>Simulated Result</th><th>Model Reference</th></tr></thead><tbody>${rows
    .map((r) => `<tr><td>${r.Measure}</td><td><strong>${r.Value}</strong></td><td class="muted">${r.Ref}</td></tr>`)
    .join("")}</tbody></table>`;
  document.getElementById(containerId).innerHTML = html;
}

function copyResultsLatex() {
  if (!latestSim || !latestSim.concise_results) return;
  const body = latestSim.concise_results
    .map((r) => `${r.Measure.replace(/%/g, "\\%").replace(/</g, "$<$").replace(/s_NI/g, "$s_{NI}$")} & ${r.Value.replace(/₱/g, "PHP\\,").replace(/%/g, "\\%")} \\\\ \\hline`)
    .join("\n");
  const tex =
    "\\begin{table}[!t]\n\\caption{Simulated Net-Income Summary Statistics}\n\\centering\n\\scriptsize\n" +
    "\\begin{tabularx}{\\columnwidth}{|>{\\raggedright\\arraybackslash}X|>{\\raggedleft\\arraybackslash}p{0.42\\columnwidth}|}\n\\hline\n" +
    "\\textbf{Measure} & \\textbf{Value} \\\\ \\hline\n" + body + "\n\\end{tabularx}\n\\end{table}";
  navigator.clipboard.writeText(tex).then(() => {
    document.getElementById("latex-copy-msg").textContent = "Copied IEEE LaTeX table to clipboard.";
  });
}

function renderSimulationEverywhere(data) {
  latestSim = data;
  renderedViewState = { simId: data.simulation_id, views: new Set() };
  const s = data.stats;
  const cards =
    metricHTML("Expected Net Income", fmtPHP(s.mean), `MCSE: ±${fmtPHP(s.mcse)}`, s.mean >= 0 ? "pos" : "neg") +
    metricHTML("Median Net Income", fmtPHP(s.median), "50th percentile", s.median >= 0 ? "pos" : "neg") +
    metricHTML("Probability of Loss", fmtPct(s.prob_loss), `Positive: ${fmtPct(s.prob_positive)}`, s.prob_loss > 0.05 ? "neg" : "") +
    metricHTML("Iterations", s.n_iterations.toLocaleString(), `Seed ${data.config.seed} · ${data.runtime_ms} ms`);

  // Overview
  document.getElementById("overview-empty").classList.add("hidden");
  document.getElementById("overview-results").classList.remove("hidden");
  document.getElementById("overview-metrics").innerHTML = cards;

  // Simulation page
  document.getElementById("sim-output").classList.remove("hidden");
  document.getElementById("sim-metrics").innerHTML = cards;

  // Analysis page
  document.getElementById("analysis-empty").classList.add("hidden");
  document.getElementById("analysis-content").classList.remove("hidden");
  document.getElementById("an-metrics").innerHTML = cards;
  renderConciseResultsTable("tbl-concise", data.concise_results);

  // Export page
  document.getElementById("export-empty").classList.add("hidden");
  document.getElementById("export-ready").classList.remove("hidden");
  document.getElementById("export-meta").innerHTML = `<strong>Active Run:</strong> ${data.simulation_id} · ${s.n_iterations.toLocaleString()} iterations · Seed ${data.config.seed} · Mean: ${fmtPHP(s.mean)}`;

  // Render only charts for the currently visible page/tab immediately; others render lazily on tab switch
  ensureVisibleChartsRendered();
}

async function runSimulation() {
  const btn = document.getElementById("btn-run-sim");
  const status = document.getElementById("sim-status");
  btn.disabled = true;
  status.textContent = "Running vectorized Python Monte Carlo simulation...";
  try {
    const res = await fetch("/api/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(buildConfigPayload()),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Simulation failed.");
    status.innerHTML = `<span style="color:var(--green);font-weight:600;">Completed ${data.stats.n_iterations.toLocaleString()} iterations in ${data.runtime_ms} ms.</span>`;
    renderSimulationEverywhere(data);
  } catch (err) {
    status.innerHTML = `<span style="color:var(--red);font-weight:600;">${err.message}</span>`;
  } finally {
    btn.disabled = false;
  }
}

// ------------------------------------------------------------------
// Scenarios, Sensitivity, Convergence
// ------------------------------------------------------------------
async function runScenarios() {
  const btn = document.getElementById("btn-run-scen");
  btn.disabled = true;
  const res = await fetch("/api/scenarios", { method: "POST" });
  const data = await res.json();
  btn.disabled = false;
  if (!res.ok) return alert(data.error);

  document.getElementById("scen-results").classList.remove("hidden");
  const rows = data.rows;
  CopraCharts.renderScenarioComparison("chart-scen-mean", "chart-scen-loss", rows);

  document.getElementById("tbl-scen").innerHTML = `<table><thead><tr><th>Scenario</th><th>Mean NI</th><th>Median NI</th><th>Std Dev</th><th>P(Loss)</th><th>5th Pct</th><th>95th Pct</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${r.Scenario}</td><td>${fmtPHP(r["Mean Net Income"])}</td><td>${fmtPHP(r["Median Net Income"])}</td><td>${fmtPHP(r["Standard Deviation"])}</td><td>${fmtPct(r["Probability of Financial Loss"])}</td><td>${fmtPHP(r["5th Percentile"])}</td><td>${fmtPHP(r["95th Percentile"])}</td></tr>`).join("")}</tbody></table>`;
}

async function runSensitivity() {
  const btn = document.getElementById("btn-run-sens");
  btn.disabled = true;
  const swing = parseFloat(document.getElementById("sens-swing").value || "20");
  const res = await fetch("/api/sensitivity", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ swing_pct: swing }),
  });
  const data = await res.json();
  btn.disabled = false;
  if (!res.ok) return alert(data.error);

  document.getElementById("sens-results").classList.remove("hidden");
  CopraCharts.renderSensitivityCharts("chart-sens-tornado", "chart-sens-heatmap", data, swing);

  document.getElementById("tbl-corr").innerHTML = `<table><thead><tr><th>Input Variable</th><th>Spearman (rho)</th><th>Pearson (r)</th><th>Note</th></tr></thead><tbody>${data.correlation.map((r) => `<tr><td>${r["Input Variable"]}</td><td>${r["Spearman Rank Correlation (rho)"].toFixed(4)}</td><td>${r["Pearson Correlation (r)"].toFixed(4)}</td><td class="muted">${r.Note}</td></tr>`).join("")}</tbody></table>`;
}

async function runConvergence() {
  const btn = document.getElementById("btn-run-conv");
  btn.disabled = true;
  const res = await fetch("/api/convergence", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      tolerance_pct: parseFloat(document.getElementById("conv-tol").value || "0.5"),
      include_100k: document.getElementById("conv-100k").checked,
    }),
  });
  const data = await res.json();
  btn.disabled = false;
  if (!res.ok) return alert(data.error);

  document.getElementById("conv-results").classList.remove("hidden");
  document.getElementById("conv-banner").textContent = data.summary;
  const rows = data.table;
  CopraCharts.renderConvergenceCharts("chart-conv-mean", "chart-conv-mcse", data);

  document.getElementById("tbl-conv").innerHTML = `<table><thead><tr><th>N</th><th>Mean NI</th><th>Std Dev</th><th>P(Loss)</th><th>MCSE</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${r["Iterations (N)"].toLocaleString()}</td><td>${fmtPHP(r["Mean Net Income"])}</td><td>${fmtPHP(r["Standard Deviation"])}</td><td>${fmtPct(r["Probability of Financial Loss"])}</td><td>${fmtPHP(r["Monte Carlo Standard Error (MCSE)"])}</td></tr>`).join("")}</tbody></table>`;

  const mv = data.math_verification;
  document.getElementById("verif-summary").innerHTML = `<div class="notice ok"><strong>Analytical Test Case:</strong> ${mv.message}</div><p class="muted">${data.empirical_note}</p>`;
}

// ------------------------------------------------------------------
// Native MapLibre GL JS 3D Map (Direct on page, zero iframe lag!)
// ------------------------------------------------------------------
async function initMapIfNeeded() {
  if (!geojsonCache) {
    const r = await fetch("/api/map/geojson");
    geojsonCache = await r.json();
  }
  if (mapInstance) {
    mapInstance.resize();
    return;
  }

  mapInstance = new maplibregl.Map({
    container: "cn-map",
    style: {
      version: 8,
      glyphs: "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf",
      sources: {},
      layers: [{ id: "bg", type: "background", paint: { "background-color": "#EFE9DC" } }],
    },
    center: [122.72, 14.13],
    zoom: 9.25,
    pitch: 30,
    bearing: -4,
    antialias: true,
  });
  mapInstance.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");

  mapInstance.on("load", async () => {
    mapReady = true;
    const labels = {
      type: "FeatureCollection",
      features: geojsonCache.features.map((f) => ({
        type: "Feature",
        properties: { name: f.properties.name, muni_id: f.properties.muni_id },
        geometry: { type: "Point", coordinates: [f.properties.centroid_lon, f.properties.centroid_lat] },
      })),
    };
    mapInstance.addSource("cn-munis", { type: "geojson", data: geojsonCache, promoteId: "muni_id" });
    mapInstance.addSource("cn-labels", { type: "geojson", data: labels });

    mapInstance.addLayer({
      id: "muni-extrusion",
      type: "fill-extrusion",
      source: "cn-munis",
      paint: {
        "fill-extrusion-color": ["coalesce", ["feature-state", "color"], "#2B5B38"],
        "fill-extrusion-height": ["coalesce", ["feature-state", "height"], 600],
        "fill-extrusion-base": 0,
        "fill-extrusion-opacity": 0.92,
      },
    });
    mapInstance.addLayer({
      id: "muni-outline",
      type: "line",
      source: "cn-munis",
      paint: {
        "line-color": [
          "case",
          ["boolean", ["feature-state", "selected"], false],
          "#12391D",
          ["boolean", ["feature-state", "hover"], false],
          "#1B1F1C",
          "#FFFDF8",
        ],
        "line-width": [
          "case",
          ["boolean", ["feature-state", "selected"], false],
          3.2,
          ["boolean", ["feature-state", "hover"], false],
          2.0,
          1.0,
        ],
      },
    });
    mapInstance.addLayer({
      id: "muni-labels",
      type: "symbol",
      source: "cn-labels",
      layout: { "text-field": ["get", "name"], "text-font": ["Open Sans Regular"], "text-size": 11, "text-anchor": "center", "text-allow-overlap": true },
      paint: { "text-color": "#1A1D1B", "text-halo-color": "#FFFDF8", "text-halo-width": 1.6 },
    });

    const badge = document.getElementById("map-hover");
    const _baseHeight = (id) => {
      const h = (latestMapData && latestMapData.heights && latestMapData.heights[id]) || 600;
      return id === selectedMuni ? Math.max(h + 550, 1300) : h;
    };
    mapInstance.on("mousemove", "muni-extrusion", (e) => {
      mapInstance.getCanvas().style.cursor = "pointer";
      if (!e.features || !e.features.length) return;
      const mid = e.features[0].properties.muni_id;
      const mname = e.features[0].properties.name;
      if (mapHoveredId && mapHoveredId !== mid) {
        mapInstance.setFeatureState({ source: "cn-munis", id: mapHoveredId }, { hover: false, height: _baseHeight(mapHoveredId) });
      }
      mapHoveredId = mid;
      mapInstance.setFeatureState({ source: "cn-munis", id: mid }, { hover: true, height: _baseHeight(mid) + 350 });

      const tip = (latestMapData && latestMapData.tooltips && latestMapData.tooltips[mid]) || "No data";
      const tier = latestMapData && latestMapData.tiers ? latestMapData.tiers[mid] : null;
      const rank = latestMapData && latestMapData.ranks ? latestMapData.ranks[mid] : null;
      const val = latestMapData && latestMapData.values ? latestMapData.values[mid] : null;
      const col = latestMapData && latestMapData.colors ? latestMapData.colors[mid] : "#2B5B38";
      const pstats = (latestMapData && latestMapData.provincial_stats) || {};

      let metaLine = "";
      if (rank && pstats.count) {
        metaLine = `Rank #${rank} of ${pstats.count}`;
        if (val !== null && val !== undefined && pstats.mean !== null && pstats.mean !== undefined) {
          const diff = val - pstats.mean;
          const sign = diff >= 0 ? "+" : "−";
          const absD = Math.abs(diff);
          const diffFmt = pstats.unit === "% Loss Risk"
            ? `${sign}${absD.toFixed(1)} pp`
            : (pstats.unit || "").includes("PHP")
              ? `${sign}₱${absD.toFixed(2)}`
              : `${sign}${absD.toFixed(1)}`;
          metaLine += ` · ${diffFmt} vs. prov. avg`;
        }
      }

      const pillHtml = tier
        ? `<span class="tier-pill" style="background:${col};">${tier}</span>`
        : "";
      badge.style.display = "block";
      badge.innerHTML =
        `<div class="map-hover-head"><span>${mname}</span>${pillHtml}</div>` +
        `<div class="map-hover-val">${tip.split(" · ")[0]}</div>` +
        (metaLine ? `<div class="map-hover-meta">${metaLine}</div>` : "");
    });
    mapInstance.on("mouseleave", "muni-extrusion", () => {
      mapInstance.getCanvas().style.cursor = "";
      if (mapHoveredId) {
        mapInstance.setFeatureState({ source: "cn-munis", id: mapHoveredId }, { hover: false, height: _baseHeight(mapHoveredId) });
      }
      mapHoveredId = null;
      badge.style.display = "none";
    });
    mapInstance.on("click", "muni-extrusion", (e) => {
      if (!e.features || !e.features.length) return;
      selectMunicipality(e.features[0].properties.muni_id);
    });

    await refreshMapData();
    await selectMunicipality(selectedMuni);
    mapInstance.resize();
  });
}

function _fmtMapStat(val, unit) {
  if (val === null || val === undefined) return "—";
  if (unit === "% Loss Risk") return `${Number(val).toFixed(1)}%`;
  if ((unit || "").includes("PHP")) return `₱${Number(val).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return `${Number(val).toFixed(1)} ${unit || ""}`.trim();
}

function applyMapStates() {
  if (!mapInstance || !mapReady || !latestMapData || !geojsonCache) return;
  for (const f of geojsonCache.features) {
    const mid = f.properties.muni_id;
    const isSel = mid === selectedMuni;
    const baseColor = latestMapData.colors[mid] || "#2B5B38";
    const baseHeight = latestMapData.heights[mid] || 600;
    mapInstance.setFeatureState({ source: "cn-munis", id: mid }, {
      selected: isSel,
      color: baseColor,
      height: isSel ? Math.max(baseHeight + 550, 1300) : baseHeight,
    });
  }

  // Provincial Summary Strip
  const strip = document.getElementById("map-summary-strip");
  const ps = latestMapData.provincial_stats || {};
  if (strip) {
    if (ps.count > 0 && ps.mean !== null && ps.mean !== undefined) {
      strip.classList.remove("hidden");
      strip.innerHTML =
        `<div class="map-stat-chip"><span class="chip-lbl">Provincial Avg</span><strong>${_fmtMapStat(ps.mean, ps.unit)}</strong></div>` +
        `<div class="map-stat-chip"><span class="chip-lbl">Highest</span><strong style="color:#1F6E43;">${ps.highest_name} (${_fmtMapStat(ps.max, ps.unit)})</strong></div>` +
        `<div class="map-stat-chip"><span class="chip-lbl">Lowest</span><strong style="color:#C0564B;">${ps.lowest_name} (${_fmtMapStat(ps.min, ps.unit)})</strong></div>` +
        `<div class="map-stat-chip"><span class="chip-lbl">Coverage</span><strong>${ps.count} / ${ps.total} municipalities</strong></div>`;
    } else {
      strip.classList.add("hidden");
    }
  }

  // Discrete Low / Medium / High Legend
  const leg = latestMapData.legend;
  const el = document.getElementById("map-legend");
  if (!leg || !leg.tiers || !leg.tiers.length) {
    el.innerHTML =
      `<div class="legend-title">${leg ? leg.title : "Camarines Norte"}</div>` +
      `<div class="legend-nodata"><span class="nodata-swatch" style="background:#2B5B38;border-color:#12391D;"></span>Municipal boundary</div>` +
      `<div class="legend-nodata"><span class="nodata-swatch" style="background:transparent;border:2px solid #12391D;"></span>Selected municipality</div>`;
  } else {
    const unitTag = leg.unit ? ` <span class="legend-unit">(${leg.unit})</span>` : "";
    const rows = leg.tiers.map((t) =>
      `<div class="legend-tier-row">` +
        `<span class="legend-swatch" style="background:${t.color};"></span>` +
        `<span class="legend-tier-lbl">${t.label}</span>` +
        `<span class="legend-tier-range">${t.range}</span>` +
        `<span class="legend-tier-cnt">(${t.count})</span>` +
      `</div>`
    ).join("");
    const missingCount = (ps.total || 12) - (ps.count || 0);
    const noDataRow = missingCount > 0
      ? `<div class="legend-nodata"><span class="nodata-swatch"></span>No data (${missingCount})</div>`
      : "";
    el.innerHTML =
      `<div class="legend-title">${leg.title}${unitTag}</div>` +
      `<div class="legend-tiers">${rows}</div>` +
      noDataRow +
      `<div class="legend-nodata" style="margin-top:4px;padding-top:4px;border-top:1px solid #EAE4D7;"><span class="nodata-swatch" style="background:transparent;border:2px solid #12391D;"></span>Dark border = selected</div>`;
  }
}

async function refreshMapData() {
  const mode = encodeURIComponent(document.getElementById("map-mode").value);
  const year = encodeURIComponent(document.getElementById("map-year").value);
  const r = await fetch(`/api/map/data?mode=${mode}&year=${year}`);
  latestMapData = await r.json();
  applyMapStates();
  if (selectedMuni) await selectMunicipality(selectedMuni);
}

async function selectMunicipality(muniId) {
  selectedMuni = muniId;
  const reqId = ++muniReqSeq;
  document.getElementById("map-muni-select").value = muniId;
  applyMapStates();

  const year = encodeURIComponent(document.getElementById("map-year").value);
  const r = await fetch(`/api/map/municipality/${muniId}?year=${year}`);
  const d = await r.json();
  if (reqId !== muniReqSeq) return; // Ignore out-of-order response from earlier click

  document.getElementById("muni-title").textContent = d.name;
  const badgesEl = document.getElementById("muni-badges");
  if (badgesEl && latestMapData) {
    const tier = latestMapData.tiers ? latestMapData.tiers[muniId] : null;
    const rank = latestMapData.ranks ? latestMapData.ranks[muniId] : null;
    const col = latestMapData.colors ? latestMapData.colors[muniId] : "#2B5B38";
    const cnt = latestMapData.provincial_stats ? latestMapData.provincial_stats.count : null;
    let bHtml = "";
    if (tier) bHtml += `<span class="tier-pill" style="background:${col};">${tier}</span>`;
    if (rank && cnt) bHtml += `<span class="rank-pill">Rank #${rank}/${cnt}</span>`;
    badgesEl.innerHTML = bHtml;
  }
  document.getElementById("muni-confirm-chk").checked = false;
  document.getElementById("muni-transfer-msg").textContent = "";

  if (!d.has_any_data) {
    document.getElementById("muni-body").innerHTML = `<div class="notice">No data available for ${d.name}${year ? ` (${year})` : ""}.</div>`;
    document.getElementById("muni-trend-wrap").classList.add("hidden");
    document.getElementById("muni-transfer-box").classList.add("hidden");
    return;
  }

  let html = "";
  if (d.price) {
    const ps = (latestMapData && latestMapData.provincial_stats) || {};
    let subAvg = `Median: ₱${d.price.median.toFixed(2)}`;
    if (ps.mean !== null && ps.mean !== undefined && (ps.unit || "").includes("PHP")) {
      const diff = d.price.mean - ps.mean;
      const sign = diff >= 0 ? "+" : "−";
      subAvg += ` · ${sign}₱${Math.abs(diff).toFixed(2)} vs. prov. avg`;
    }
    html += `<div class="grid-2" style="margin-bottom:0.6rem;">` +
      metricHTML("Average Price", `₱${d.price.mean.toFixed(2)}`, subAvg) +
      metricHTML("Observed Range", `₱${d.price.min.toFixed(2)} – ₱${d.price.max.toFixed(2)}`, `n = ${d.price.count} records`) +
      `</div>`;
  }
  if (d.missing_years && d.missing_years.length) {
    html += `<div class="muted">Missing years (blank): ${d.missing_years.join(", ")}</div>`;
  }
  document.getElementById("muni-body").innerHTML = html;

  if (d.annual_prices && d.annual_prices.years.length >= 2) {
    document.getElementById("muni-trend-wrap").classList.remove("hidden");
    CopraCharts.renderMunicipalPriceTrend("chart-muni-trend", d.name, d.annual_prices);
  } else {
    document.getElementById("muni-trend-wrap").classList.add("hidden");
  }
  document.getElementById("muni-transfer-box").classList.remove("hidden");
}

async function useMunicipalityForSim() {
  if (!document.getElementById("muni-confirm-chk").checked) {
    document.getElementById("muni-transfer-msg").textContent = "Please check the confirmation box first.";
    return;
  }
  const year = document.getElementById("map-year").value;
  const r = await fetch("/api/map/use-for-sim", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ muni_id: selectedMuni, year }),
  });
  const d = await r.json();
  if (!r.ok) {
    document.getElementById("muni-transfer-msg").textContent = d.error;
    return;
  }
  document.getElementById("farm-id").value = d.config.farm_id;
  document.getElementById("muni-transfer-msg").innerHTML = `<span style="color:var(--green);font-weight:600;">Transferred ${d.municipality} data (${d.populated.join(", ")}).</span>`;
}

// ------------------------------------------------------------------
// Excel (.xlsx/.xls) & CSV Data Import
// ------------------------------------------------------------------
let pendingImportFile = { name: "", b64: "" };

function handleImportFileSelect() {
  const inp = document.getElementById("imp-file");
  const status = document.getElementById("imp-status");
  if (!inp.files || !inp.files.length) return;
  const file = inp.files[0];
  status.textContent = `Reading ${file.name}...`;
  document.getElementById("imp-meta-name").value = file.name.replace(/\.[^.]+$/, "");

  const reader = new FileReader();
  reader.onload = () => {
    const bytes = new Uint8Array(reader.result);
    let bin = "";
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    pendingImportFile = { name: file.name, b64: btoa(bin) };
    document.getElementById("imp-sheet").innerHTML = "";
    previewImportedFile(false);
  };
  reader.readAsArrayBuffer(file);
}

function _fillColSelect(elId, cols, selected) {
  const sel = document.getElementById(elId);
  sel.innerHTML = ['<option value="">(Not in file)</option>']
    .concat(cols.map((c) => `<option value="${c}">${c}</option>`))
    .join("");
  sel.value = selected || "";
}

function _readImportMapping() {
  const v = (id) => document.getElementById(id).value || null;
  return {
    municipality: v("imp-col-muni"),
    year: v("imp-col-year"),
    price: v("imp-col-price"),
    yield: v("imp-col-yield"),
    total_cost: v("imp-col-cost"),
  };
}

async function previewImportedFile(useCurrentMapping = false) {
  if (!pendingImportFile.b64) return;
  const status = document.getElementById("imp-status");
  const sheetSel = document.getElementById("imp-sheet");
  const payload = {
    filename: pendingImportFile.name,
    content_base64: pendingImportFile.b64,
    sheet_name: sheetSel.value || null,
    column_mapping: useCurrentMapping ? _readImportMapping() : null,
  };
  const r = await fetch("/api/import/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const d = await r.json();
  if (!r.ok) {
    status.innerHTML = `<span style="color:var(--red);font-weight:600;">${d.error}</span>`;
    document.getElementById("imp-preview-panel").classList.add("hidden");
    return;
  }

  status.textContent = `Loaded ${d.filename}${d.selected_sheet ? ` (Sheet: ${d.selected_sheet})` : ""}.`;
  const sheetWrap = document.getElementById("imp-sheet-wrap");
  if (d.sheets && d.sheets.length) {
    sheetWrap.classList.remove("hidden");
    sheetSel.innerHTML = d.sheets.map((s) => `<option value="${s}">${s}</option>`).join("");
    sheetSel.value = d.selected_sheet || d.sheets[0];
  } else {
    sheetWrap.classList.add("hidden");
  }

  const wideNote = document.getElementById("imp-wide-note");
  if (d.was_wide_matrix) {
    wideNote.classList.remove("hidden");
    wideNote.textContent = "Detected wide Municipality × Year matrix. Automatically reshaped into long format while preserving blank cells as missing.";
  } else {
    wideNote.classList.add("hidden");
  }

  // Preview table
  const cols = d.columns || [];
  const pRows = d.preview || [];
  document.getElementById("imp-preview-tbl").innerHTML = `<table><thead><tr>${cols.map((c) => `<th>${c}</th>`).join("")}</tr></thead><tbody>${pRows
    .map((row) => `<tr>${cols.map((c) => `<td>${row[c] === null || row[c] === undefined ? '<span class="muted">(blank)</span>' : row[c]}</td>`).join("")}</tr>`)
    .join("")}</tbody></table>`;

  if (!useCurrentMapping) {
    _fillColSelect("imp-col-muni", cols, d.column_mapping.municipality);
    _fillColSelect("imp-col-year", cols, d.column_mapping.year);
    _fillColSelect("imp-col-price", cols, d.column_mapping.price);
    _fillColSelect("imp-col-yield", cols, d.column_mapping.yield);
    _fillColSelect("imp-col-cost", cols, d.column_mapping.total_cost);
  }

  const v = d.validation;
  document.getElementById("imp-val-metrics").innerHTML =
    metricHTML("Total Rows", v.total_rows.toLocaleString(), "In table") +
    metricHTML("Valid Records", v.valid_rows.toLocaleString(), "Ready to import", v.valid_rows > 0 ? "pos" : "neg") +
    metricHTML("Rejected / Blank", v.rejected_rows.toLocaleString(), "Excluded from averages", v.rejected_rows > 0 ? "neg" : "") +
    metricHTML("Municipalities", String(v.matched_municipalities.length), "Of 12 Camarines Norte LGUs");

  let msgs = "";
  (v.errors || []).forEach((e) => { msgs += `<div class="notice err">${e}</div>`; });
  (v.warnings || []).forEach((w) => { msgs += `<div class="notice">${w}</div>`; });
  document.getElementById("imp-val-msgs").innerHTML = msgs;
  document.getElementById("btn-imp-commit").disabled = !v.is_valid;
  document.getElementById("imp-commit-msg").textContent = "";
  document.getElementById("imp-preview-panel").classList.remove("hidden");
}

async function commitImportedFile() {
  const btn = document.getElementById("btn-imp-commit");
  const msg = document.getElementById("imp-commit-msg");
  btn.disabled = true;
  const r = await fetch("/api/import/commit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      filename: pendingImportFile.name,
      content_base64: pendingImportFile.b64,
      sheet_name: document.getElementById("imp-sheet").value || null,
      column_mapping: _readImportMapping(),
      metadata: {
        dataset_name: document.getElementById("imp-meta-name").value,
        source: document.getElementById("imp-meta-source").value,
        observation_period: document.getElementById("imp-meta-period").value,
      },
    }),
  });
  const d = await r.json();
  btn.disabled = false;
  if (!r.ok) {
    msg.innerHTML = `<span style="color:var(--red);font-weight:600;">${d.error}</span>`;
    return;
  }
  const rec = d.record;
  msg.innerHTML = `<span style="color:var(--green);font-weight:600;">Imported ${rec.imported_rows.toLocaleString()} valid records from ${rec.dataset_name} (${rec.rejected_rows.toLocaleString()} rejected). Connected to 3D Map (${rec.municipalities_matched} municipalities).</span>`;

  // Refresh Observation Year dropdown and 3D Map if loaded
  if (d.available_years && d.available_years.length) {
    const yrSel = document.getElementById("map-year");
    yrSel.innerHTML = '<option value="">All Years (2016–2025 Avg)</option>' + d.available_years.map((y) => `<option value="${y}">${y}</option>`).join("");
  }
  if (mapInstance && mapReady) await refreshMapData();
}

// ------------------------------------------------------------------
// Initial Hydration
// ------------------------------------------------------------------
async function bootstrap() {
  renderParamFields("yield");
  renderParamFields("price");
  const r = await fetch("/api/state");
  const st = await r.json();
  selectedMuni = st.selected_muni || "daet";

  const muniSel = document.getElementById("map-muni-select");
  muniSel.innerHTML = st.municipalities.map((m) => `<option value="${m.muni_id}">${m.name}</option>`).join("");
  muniSel.value = selectedMuni;

  const yrSel = document.getElementById("map-year");
  st.available_years.forEach((y) => {
    const opt = document.createElement("option");
    opt.value = String(y);
    opt.textContent = String(y);
    yrSel.appendChild(opt);
  });

  if (st.simulation) renderSimulationEverywhere(st.simulation);
}

bootstrap();
