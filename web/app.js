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
let analysisRanForSim = { simId: null, tabs: new Set() };
let currentPage = "simulation";
let currentAnalysisTab = "risk";

let pricePoolCounts = { all: 117, recent_2021_2025: 58, pre_2025: 107, excl_sv_2021: 116 };
let customEmpiricalData = { yield: null, price: null, total_cost: null };
let hasYieldData = false;
let hasCostData = false;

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

let _resizeTimer = null;
window.addEventListener("resize", () => {
  clearTimeout(_resizeTimer);
  _resizeTimer = setTimeout(() => {
    document.querySelectorAll(`#page-${currentPage} .js-plotly-plot`).forEach((p) => {
      if (p.offsetParent !== null) Plotly.Plots.resize(p);
    });
    if (currentPage === "inputs" && mapInstance && !document.getElementById("inputs-map").classList.contains("hidden")) {
      mapInstance.resize();
    }
  }, 150);
});

// ------------------------------------------------------------------
// Navigation & Tab-Aware Lazy Chart Rendering
// ------------------------------------------------------------------
function ensureVisibleChartsRendered() {
  if (!latestSim) return;
  if (renderedViewState.simId !== latestSim.simulation_id) {
    renderedViewState = { simId: latestSim.simulation_id, views: new Set() };
  }

  if (currentPage === "simulation" && !renderedViewState.views.has("simulation")) {
    CopraCharts.renderNetIncomeDistribution("chart-sim-dist", latestSim, 365);
    CopraCharts.renderRunningMeanTrace("chart-sim-trace", latestSim, 365);
    renderedViewState.views.add("simulation");
  } else if (currentPage === "analysis") {
    if (currentAnalysisTab === "risk" && !renderedViewState.views.has("an-risk")) {
      CopraCharts.renderCdfChart("chart-an-cdf", latestSim, 345);
      CopraCharts.renderRiskQuantiles("chart-an-quantiles", latestSim, 345);
      CopraCharts.renderInputDistribution("chart-an-yield", "yield", latestSim, 290);
      CopraCharts.renderInputDistribution("chart-an-price", "price", latestSim, 290);
      CopraCharts.renderInputDistribution("chart-an-cost", "cost", latestSim, 290);
      renderedViewState.views.add("an-risk");
    } else if (currentAnalysisTab !== "risk") {
      autoRunAnalysisTab(currentAnalysisTab);
    }
  }
}

function autoRunAnalysisTab(atab) {
  if (!latestSim) return;
  if (analysisRanForSim.simId !== latestSim.simulation_id) {
    analysisRanForSim = { simId: latestSim.simulation_id, tabs: new Set() };
  }
  if (analysisRanForSim.tabs.has(atab)) return;
  analysisRanForSim.tabs.add(atab);
  if (atab === "scenarios") runScenarios();
  else if (atab === "sensitivity") runSensitivity();
  else if (atab === "convergence") runConvergence();
}

function goPage(page) {
  currentPage = page;
  document.querySelectorAll(".page").forEach((el) => el.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.page === page));
  const target = document.getElementById(`page-${page}`);
  if (target) target.classList.add("active");

  if (page === "simulation") updateActiveConfigChips();

  setTimeout(() => {
    ensureVisibleChartsRendered();
    document.querySelectorAll(`#page-${page} .js-plotly-plot`).forEach((p) => {
      if (p.offsetParent !== null) Plotly.Plots.resize(p);
    });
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
// Dynamic Input Parameter Fields & Study Presets
// ------------------------------------------------------------------
const DEFAULT_PARAMS = {
  yield: {
    fixed: { value: 700 },
    triangular: { min: 500, mode: 700, max: 900 },
    uniform: { min: 500, max: 900 },
    normal: { mean: 700, std: 100 },
    lognormal: { param_mode: "arithmetic", mean: 700, std: 100 },
  },
  price: {
    lognormal: { param_mode: "arithmetic", mean: 34.84, std: 13.55 },
    empirical: { pool: "all" },
    triangular: { min: 21.75, mode: 30.29, max: 74.74 },
    normal: { mean: 34.84, std: 13.55 },
    uniform: { min: 21.75, max: 74.74 },
    fixed: { value: 34.84 },
  },
};

function _poolOptionsHTML(selectedPool = "all") {
  const c = pricePoolCounts || {};
  const opts = [
    { v: "all", lbl: `Complete 2016–2025 Municipal Pool (n=${c.all ?? 117})` },
    { v: "recent_2021_2025", lbl: `Recent Window 2021–2025 (n=${c.recent_2021_2025 ?? 58})` },
    { v: "pre_2025", lbl: `Pre-2025 Window 2016–2024 (n=${c.pre_2025 ?? 107})` },
    { v: "excl_sv_2021", lbl: `Excl. San Vicente 2021 Outlier (n=${c.excl_sv_2021 ?? 116})` },
  ];
  if (selectedPool && selectedPool.startsWith("muni:")) {
    const mName = selectedPool.split(":")[1].replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());
    opts.unshift({ v: selectedPool, lbl: `Selected Municipality: ${mName}` });
  } else if (selectedPool === "custom" && customEmpiricalData.price) {
    opts.unshift({ v: "custom", lbl: `Transferred Records (n=${customEmpiricalData.price.length})` });
  }
  return opts
    .map((o) => `<option value="${o.v}" ${o.v === selectedPool ? "selected" : ""}>${o.lbl}</option>`)
    .join("");
}

function renderParamFields(prefix, customParams = null) {
  const type = document.getElementById(`${prefix}-type`).value;
  const wrap = document.getElementById(`${prefix}-params`);
  const p = customParams || DEFAULT_PARAMS[prefix][type] || {};

  if (type === "fixed") {
    const defVal = prefix === "yield" ? 700 : 34.84;
    wrap.innerHTML = `<div class="field"><label>${prefix === "yield" ? "Yield (kg / cycle)" : "Price (₱ / kg)"}</label><input id="${prefix}-val" type="number" step="any" value="${p.value ?? defVal}" oninput="clearPresetHighlight()" /></div>`;
  } else if (type === "empirical") {
    const selPool = p.pool || "all";
    if (p.data && Array.isArray(p.data)) customEmpiricalData[prefix] = p.data;
    wrap.innerHTML = `<div class="field"><label>Historical Price Pool</label><select id="${prefix}-pool" onchange="clearPresetHighlight(); updateActiveConfigChips();">${_poolOptionsHTML(selPool)}</select></div>`;
  } else if (type === "triangular") {
    wrap.innerHTML = `
      <div class="field"><label>Minimum</label><input id="${prefix}-min" type="number" step="any" value="${p.min ?? 500}" oninput="clearPresetHighlight()" /></div>
      <div class="field"><label>Most Likely</label><input id="${prefix}-mode" type="number" step="any" value="${p.mode ?? 700}" oninput="clearPresetHighlight()" /></div>
      <div class="field"><label>Maximum</label><input id="${prefix}-max" type="number" step="any" value="${p.max ?? 900}" oninput="clearPresetHighlight()" /></div>`;
  } else if (type === "uniform") {
    wrap.innerHTML = `
      <div class="field"><label>Minimum</label><input id="${prefix}-min" type="number" step="any" value="${p.min ?? 500}" oninput="clearPresetHighlight()" /></div>
      <div class="field"><label>Maximum</label><input id="${prefix}-max" type="number" step="any" value="${p.max ?? 900}" oninput="clearPresetHighlight()" /></div>`;
  } else {
    wrap.innerHTML = `
      <div class="field"><label>Average</label><input id="${prefix}-mean" type="number" step="any" value="${p.mean ?? 34.84}" oninput="clearPresetHighlight()" /></div>
      <div class="field"><label>Std. Dev.</label><input id="${prefix}-std" type="number" step="any" value="${p.std ?? 13.55}" oninput="clearPresetHighlight()" /></div>`;
  }
  updateActiveConfigChips();
}

function renderTotalCostFields(customParams = null) {
  const t = document.getElementById("total-cost-type").value;
  const wrap = document.getElementById("cost-total");
  const p = customParams || (t === "fixed" ? { value: 20000 } : { min: 16000, mode: 20000, max: 24000 });
  if (t === "fixed") {
    wrap.innerHTML = `<div class="field" style="max-width:240px;"><label>Fixed Cost (₱ / cycle)</label><input id="c-tot-val" type="number" step="any" value="${p.value ?? 20000}" oninput="clearPresetHighlight()" /></div>`;
  } else {
    wrap.innerHTML = `
      <div class="field"><label>Minimum (₱)</label><input id="c-tot-min" type="number" step="any" value="${p.min ?? 16000}" oninput="clearPresetHighlight()" /></div>
      <div class="field"><label>Most Likely (₱)</label><input id="c-tot-mode" type="number" step="any" value="${p.mode ?? 20000}" oninput="clearPresetHighlight()" /></div>
      <div class="field"><label>Maximum (₱)</label><input id="c-tot-max" type="number" step="any" value="${p.max ?? 24000}" oninput="clearPresetHighlight()" /></div>`;
  }
  updateActiveConfigChips();
}

function toggleCostMode() {
  const isTotal = document.getElementById("cost-mode").value === "total";
  document.getElementById("total-cost-type-wrap").classList.toggle("hidden", !isTotal);
  document.getElementById("cost-total").classList.toggle("hidden", !isTotal);
  document.getElementById("cost-itemized").classList.toggle("hidden", isTotal);
  updateActiveConfigChips();
}

function clearPresetHighlight() {
  document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
}

function applyStudyPreset(key) {
  clearPresetHighlight();
  const btnMap = {
    parametric: "preset-parametric",
    emp_700: "preset-emp-700",
    emp_2800: "preset-emp-2800",
    recent: "preset-recent",
  };
  if (btnMap[key]) document.getElementById(btnMap[key]).classList.add("active");

  document.getElementById("farm-id").value = "Reference Farm CN-01";
  document.getElementById("farm-location").value = "Camarines Norte";
  document.getElementById("cost-mode").value = "total";
  toggleCostMode();

  if (key === "parametric") {
    document.getElementById("farm-cycle").value = "Quarterly Harvest Cycle (90 Days)";
    document.getElementById("yield-type").value = "fixed";
    renderParamFields("yield", { value: 700 });
    document.getElementById("price-type").value = "lognormal";
    renderParamFields("price", { param_mode: "arithmetic", mean: 34.84, std: 13.55 });
    document.getElementById("total-cost-type").value = "triangular";
    renderTotalCostFields({ min: 16000, mode: 20000, max: 24000 });
  } else if (key === "emp_700") {
    document.getElementById("farm-cycle").value = "Quarterly Harvest Cycle (700 kg)";
    document.getElementById("yield-type").value = "fixed";
    renderParamFields("yield", { value: 700 });
    document.getElementById("price-type").value = "empirical";
    renderParamFields("price", { pool: "all" });
    document.getElementById("total-cost-type").value = "fixed";
    renderTotalCostFields({ value: 20000 });
  } else if (key === "emp_2800") {
    document.getElementById("farm-cycle").value = "Single Harvest Cycle (2,800 kg)";
    document.getElementById("yield-type").value = "fixed";
    renderParamFields("yield", { value: 2800 });
    document.getElementById("price-type").value = "empirical";
    renderParamFields("price", { pool: "all" });
    document.getElementById("total-cost-type").value = "fixed";
    renderTotalCostFields({ value: 20000 });
  } else if (key === "recent") {
    document.getElementById("farm-cycle").value = "Quarterly Harvest Cycle (90 Days)";
    document.getElementById("yield-type").value = "fixed";
    renderParamFields("yield", { value: 700 });
    document.getElementById("price-type").value = "empirical";
    renderParamFields("price", { pool: "recent_2021_2025" });
    document.getElementById("total-cost-type").value = "triangular";
    renderTotalCostFields({ min: 16000, mode: 20000, max: 24000 });
  }
  updateActiveConfigChips();
}

function _setSelectValueEnsuringOption(selectId, val) {
  const sel = document.getElementById(selectId);
  if (!sel || !val) return;
  const exists = Array.from(sel.options).some((o) => o.value === val);
  if (!exists) {
    const opt = document.createElement("option");
    opt.value = val;
    opt.textContent = val;
    sel.appendChild(opt);
  }
  sel.value = val;
}

function onFarmLocationChange() {
  const sel = document.getElementById("farm-location");
  const opt = sel.options[sel.selectedIndex];
  const muniId = opt ? opt.dataset.muniId || "" : "";
  const farmInput = document.getElementById("farm-id");

  if (muniId) {
    selectedMuni = muniId;
    const muniName = sel.value.replace(/,\s*Camarines Norte$/i, "").trim();
    if (!farmInput.value.trim() || farmInput.value.startsWith("Reference Farm")) {
      farmInput.value = `Reference Farm — ${muniName}`;
    }
    if (document.getElementById("price-type").value === "empirical") {
      renderParamFields("price", { pool: `muni:${muniId}` });
    }
  } else {
    if (!farmInput.value.trim() || farmInput.value.startsWith("Reference Farm")) {
      farmInput.value = "Reference Farm CN-01";
    }
    if (document.getElementById("price-type").value === "empirical") {
      const poolEl = document.getElementById("price-pool");
      if (poolEl && poolEl.value.startsWith("muni:")) {
        renderParamFields("price", { pool: "all" });
      }
    }
  }
  updateActiveConfigChips();
}

function syncFormFromConfig(cfg) {
  if (!cfg) return;
  clearPresetHighlight();
  document.getElementById("farm-id").value = cfg.farm_id || "Reference Farm CN-01";
  _setSelectValueEnsuringOption("farm-location", cfg.location || "Camarines Norte");
  _setSelectValueEnsuringOption("farm-cycle", cfg.production_cycle || "Quarterly Harvest Cycle (90 Days)");
  if (cfg.n_iterations) document.getElementById("run-n").value = cfg.n_iterations;
  if (cfg.seed !== undefined) document.getElementById("run-seed").value = cfg.seed;
  if (cfg.confidence_level) document.getElementById("run-cl").value = String(cfg.confidence_level);

  if (cfg.yield_dist) {
    document.getElementById("yield-type").value = cfg.yield_dist.dist_type || "fixed";
    renderParamFields("yield", cfg.yield_dist.params || {});
  }
  if (cfg.price_dist) {
    document.getElementById("price-type").value = cfg.price_dist.dist_type || "lognormal";
    renderParamFields("price", cfg.price_dist.params || {});
  }

  document.getElementById("cost-mode").value = cfg.cost_mode === "itemized" ? "itemized" : "total";
  toggleCostMode();

  if (cfg.total_cost_dist) {
    const tcType = cfg.total_cost_dist.dist_type === "fixed" ? "fixed" : "triangular";
    document.getElementById("total-cost-type").value = tcType;
    renderTotalCostFields(cfg.total_cost_dist.params || {});
  }
  if (cfg.labor_dist && cfg.labor_dist.params) {
    document.getElementById("c-l-min").value = cfg.labor_dist.params.min ?? 5500;
    document.getElementById("c-l-mode").value = cfg.labor_dist.params.mode ?? 6500;
    document.getElementById("c-l-max").value = cfg.labor_dist.params.max ?? 7800;
  }
  if (cfg.harvesting_dist && cfg.harvesting_dist.params) {
    document.getElementById("c-h-min").value = cfg.harvesting_dist.params.min ?? 4000;
    document.getElementById("c-h-mode").value = cfg.harvesting_dist.params.mode ?? 5000;
    document.getElementById("c-h-max").value = cfg.harvesting_dist.params.max ?? 6200;
  }
  if (cfg.drying_dist && cfg.drying_dist.params) {
    document.getElementById("c-d-min").value = cfg.drying_dist.params.min ?? 3200;
    document.getElementById("c-d-mode").value = cfg.drying_dist.params.mode ?? 4000;
    document.getElementById("c-d-max").value = cfg.drying_dist.params.max ?? 5000;
  }
  if (cfg.transportation_dist && cfg.transportation_dist.params) {
    document.getElementById("c-t-min").value = cfg.transportation_dist.params.min ?? 2200;
    document.getElementById("c-t-mode").value = cfg.transportation_dist.params.mode ?? 3000;
    document.getElementById("c-t-max").value = cfg.transportation_dist.params.max ?? 3800;
  }
  if (cfg.other_dist && cfg.other_dist.params) {
    document.getElementById("c-o-val").value = cfg.other_dist.params.value ?? 1500;
  }
  updateActiveConfigChips();
}

function readDistSpec(prefix) {
  const dist_type = document.getElementById(`${prefix}-type`).value;
  const num = (id) => parseFloat(document.getElementById(id).value);
  if (dist_type === "fixed") return { dist_type, params: { value: num(`${prefix}-val`) } };
  if (dist_type === "empirical") {
    const pool = document.getElementById(`${prefix}-pool`).value;
    if (pool === "custom" && customEmpiricalData[prefix]) {
      return { dist_type, params: { pool: "custom", data: customEmpiricalData[prefix] } };
    }
    return { dist_type, params: { pool } };
  }
  if (dist_type === "triangular") return { dist_type, params: { min: num(`${prefix}-min`), mode: num(`${prefix}-mode`), max: num(`${prefix}-max`) } };
  if (dist_type === "uniform") return { dist_type, params: { min: num(`${prefix}-min`), max: num(`${prefix}-max`) } };
  if (dist_type === "lognormal") return { dist_type, params: { param_mode: "arithmetic", mean: num(`${prefix}-mean`), std: num(`${prefix}-std`) } };
  return { dist_type, params: { mean: num(`${prefix}-mean`), std: num(`${prefix}-std`) } };
}

function readTotalCostSpec() {
  const t = document.getElementById("total-cost-type").value;
  const num = (id) => parseFloat(document.getElementById(id).value);
  if (t === "fixed") return { dist_type: "fixed", params: { value: num("c-tot-val") } };
  return { dist_type: "triangular", params: { min: num("c-tot-min"), mode: num("c-tot-mode"), max: num("c-tot-max") } };
}

function buildConfigPayload() {
  const n = parseInt(document.getElementById("run-n").value || "10000", 10);
  const seed = parseInt(document.getElementById("run-seed").value || "42", 10);
  const cl = parseFloat(document.getElementById("run-cl").value || "0.95");
  const costMode = document.getElementById("cost-mode").value;
  const num = (id) => parseFloat(document.getElementById(id).value);
  return {
    farm_id: document.getElementById("farm-id").value,
    production_cycle: document.getElementById("farm-cycle").value,
    location: document.getElementById("farm-location").value || "Camarines Norte",
    n_iterations: n,
    seed,
    confidence_level: cl,
    cost_mode: costMode,
    yield_dist: readDistSpec("yield"),
    price_dist: readDistSpec("price"),
    labor_dist: { dist_type: "triangular", params: { min: num("c-l-min"), mode: num("c-l-mode"), max: num("c-l-max") } },
    harvesting_dist: { dist_type: "triangular", params: { min: num("c-h-min"), mode: num("c-h-mode"), max: num("c-h-max") } },
    drying_dist: { dist_type: "triangular", params: { min: num("c-d-min"), mode: num("c-d-mode"), max: num("c-d-max") } },
    transportation_dist: { dist_type: "triangular", params: { min: num("c-t-min"), mode: num("c-t-mode"), max: num("c-t-max") } },
    other_dist: { dist_type: "fixed", params: { value: num("c-o-val") } },
    total_cost_dist: readTotalCostSpec(),
  };
}

function _describeDistShort(prefix) {
  const tEl = document.getElementById(`${prefix}-type`);
  if (!tEl) return "";
  const t = tEl.value;
  const v = (id) => document.getElementById(id)?.value;
  const unit = prefix === "yield" ? " kg" : " ₱/kg";
  if (t === "fixed") return `${v(`${prefix}-val`)}${unit}`;
  if (t === "empirical") {
    const sel = document.getElementById(`${prefix}-pool`);
    return sel ? sel.options[sel.selectedIndex]?.text.replace(/\(n=\d+\)/, "").trim() || "Historical Pool" : "Historical Pool";
  }
  if (t === "triangular") return `${v(`${prefix}-min`)}–${v(`${prefix}-mode`)}–${v(`${prefix}-max`)}${unit}`;
  if (t === "uniform") return `${v(`${prefix}-min`)}–${v(`${prefix}-max`)}${unit}`;
  if (t === "lognormal") return `Lognormal ₱${v(`${prefix}-mean`)}±${v(`${prefix}-std`)}`;
  return `Avg ${v(`${prefix}-mean`)}±${v(`${prefix}-std`)}${unit}`;
}

function updateActiveConfigChips() {
  const el = document.getElementById("active-config-chips");
  if (!el) return;
  const loc = document.getElementById("farm-location")?.value || "Camarines Norte";
  const costMode = document.getElementById("cost-mode")?.value || "total";
  let costTxt = "";
  if (costMode === "itemized") {
    costTxt = "Itemized (L+H+D+T+O)";
  } else {
    const tcType = document.getElementById("total-cost-type")?.value || "triangular";
    costTxt = tcType === "fixed"
      ? `₱${Number(document.getElementById("c-tot-val")?.value || 20000).toLocaleString()}`
      : `₱${Number(document.getElementById("c-tot-min")?.value || 16000).toLocaleString()}–₱${Number(document.getElementById("c-tot-max")?.value || 24000).toLocaleString()}`;
  }
  el.innerHTML =
    `<span class="chip"><strong>Area:</strong> ${loc}</span>` +
    `<span class="chip"><strong>Yield:</strong> ${_describeDistShort("yield")}</span>` +
    `<span class="chip"><strong>Price:</strong> ${_describeDistShort("price")}</span>` +
    `<span class="chip"><strong>Cost:</strong> ${costTxt}</span>`;
}

// ------------------------------------------------------------------
// Distribution Goodness-of-Fit Assessment (Researcher Tool)
// ------------------------------------------------------------------
async function runPriceDistributionFit() {
  const btn = document.getElementById("btn-fit-price");
  const status = document.getElementById("fit-price-status");
  const box = document.getElementById("fit-price-box");
  btn.disabled = true;
  status.textContent = "Testing candidate distributions (bootstrap KS)...";

  const poolEl = document.getElementById("price-pool");
  const poolKey = poolEl && poolEl.value !== "custom" ? poolEl.value : "all";

  try {
    const r = await fetch("/api/fit-price", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pool: poolKey }),
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "Fitting failed.");
    status.textContent = `Evaluated ${d.pool_label} (n=${d.summary.n}).`;

    let html = `<div class="notice" style="margin-bottom:0.55rem;">` +
      `<strong>${d.pool_label} (n = ${d.summary.n}):</strong> Average ₱${d.summary.mean.toFixed(2)}/kg · Std. Dev. ₱${d.summary.std.toFixed(2)}/kg · Median ₱${d.summary.median.toFixed(2)}/kg.` +
      (d.warning ? `<br><span class="muted">${d.warning}</span>` : "") +
      `</div>`;

    if (d.sufficient_data && d.candidates && d.candidates.length) {
      html += `<div class="table-wrap"><table><thead><tr><th>Distribution</th><th>Parameters</th><th>AIC</th><th>KS (D)</th><th>Bootstrap p</th><th>Assessment</th></tr></thead><tbody>` +
        d.candidates.map((c) =>
          `<tr><td><strong>${c["Candidate Distribution"]}</strong></td><td style="font-size:0.78rem;">${c["Estimated Parameters"]}</td><td>${c["AIC"]}</td><td>${c["KS Statistic (D)"]}</td><td>${c["Bootstrap KS p-value"]}</td><td class="muted" style="font-size:0.76rem;">${c["Interpretation"]}</td></tr>`
        ).join("") +
        `</tbody></table></div>` +
        `<div class="btn-row" style="margin-top:0.5rem;">` +
        `<button class="btn btn-secondary btn-sm" onclick="applyFittedLognormal(${d.summary.mean.toFixed(2)}, ${d.summary.std.toFixed(2)})">Apply Lognormal (₱${d.summary.mean.toFixed(2)}±₱${d.summary.std.toFixed(2)})</button>` +
        `<button class="btn btn-secondary btn-sm" onclick="applyEmpiricalPool('${poolKey}')">Use Historical Pool Directly</button>` +
        `</div>`;
    }
    box.innerHTML = html;
    box.classList.remove("hidden");
  } catch (err) {
    status.innerHTML = `<span style="color:var(--red);">${err.message}</span>`;
  } finally {
    btn.disabled = false;
  }
}

function applyFittedLognormal(meanVal, stdVal) {
  clearPresetHighlight();
  document.getElementById("price-type").value = "lognormal";
  renderParamFields("price", { param_mode: "arithmetic", mean: meanVal, std: stdVal });
}

function applyEmpiricalPool(poolKey) {
  clearPresetHighlight();
  document.getElementById("price-type").value = "empirical";
  renderParamFields("price", { pool: poolKey });
}

// ------------------------------------------------------------------
// Monte Carlo Execution & Results
// ------------------------------------------------------------------
function metricHTML(label, val, sub, cls = "") {
  return `<div class="metric"><div class="metric-label">${label}</div><div class="metric-val ${cls}">${val}</div><div class="metric-sub">${sub}</div></div>`;
}

function renderConciseResultsTable(containerId, rows) {
  const html = `<table><thead><tr><th>Measure</th><th>Result</th><th>Meaning</th></tr></thead><tbody>${rows
    .map((r) => `<tr><td>${r.Measure}</td><td><strong>${r.Value}</strong></td><td class="muted">${r.Ref}</td></tr>`)
    .join("")}</tbody></table>`;
  document.getElementById(containerId).innerHTML = html;
}

function renderSimulationEverywhere(data) {
  latestSim = data;
  renderedViewState = { simId: data.simulation_id, views: new Set() };
  analysisRanForSim = { simId: data.simulation_id, tabs: new Set() };
  const s = data.stats;

  // Reset analysis containers so stale results from an earlier run are never shown
  ["scen-results", "bench-results", "sens-results", "conv-results"].forEach((id) => {
    document.getElementById(id)?.classList.add("hidden");
  });

  const beVal = s.breakeven_price > 0 ? `${fmtPHP(s.breakeven_price)}/kg` : "N/A";
  const lossSub = data.exact_empirical_loss !== null && data.exact_empirical_loss !== undefined
    ? `Exact historical rate: ${fmtPct(data.exact_empirical_loss)} · Profit: ${fmtPct(s.prob_positive)}`
    : `Chance of Profit: ${fmtPct(s.prob_positive)}`;

  const cards =
    metricHTML("Average Net Income", fmtPHP(s.mean), `Sampling margin: ±${fmtPHP(s.mcse)}`, s.mean >= 0 ? "pos" : "neg") +
    metricHTML("Typical Income (Median)", fmtPHP(s.median), `Likely range: ${fmtPHP(s.p05, 0)} to ${fmtPHP(s.p95, 0)}`, s.median >= 0 ? "pos" : "neg") +
    metricHTML("Chance of Loss", fmtPct(s.prob_loss), lossSub, s.prob_loss > 0.05 ? "neg" : "pos") +
    metricHTML("Break-Even Price", beVal, `Average cycle cost: ${fmtPHP(s.mean_production_cost, 0)}`, "");

  document.getElementById("sim-empty").classList.add("hidden");
  document.getElementById("sim-output").classList.remove("hidden");
  document.getElementById("sim-plain-summary").textContent = data.plain_summary || "";
  document.getElementById("sim-metrics").innerHTML = cards;
  renderConciseResultsTable("tbl-concise", data.concise_results);

  document.getElementById("analysis-empty").classList.add("hidden");
  document.getElementById("analysis-content").classList.remove("hidden");

  document.getElementById("export-empty").classList.add("hidden");
  document.getElementById("export-ready").classList.remove("hidden");
  document.getElementById("export-meta").innerHTML = `<strong>Active Simulation:</strong> ${s.n_iterations.toLocaleString()} runs · Seed ${data.config.seed} · Average Net Income: ${fmtPHP(s.mean)}`;

  ensureVisibleChartsRendered();
}

async function runSimulation() {
  const btn = document.getElementById("btn-run-sim");
  const status = document.getElementById("sim-status");
  btn.disabled = true;
  status.textContent = "Running simulation...";
  try {
    const res = await fetch("/api/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(buildConfigPayload()),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Simulation failed.");
    status.innerHTML = `<span style="color:var(--green);font-weight:600;">Done: ${data.stats.n_iterations.toLocaleString()} runs in ${data.runtime_ms} ms.</span>`;
    renderSimulationEverywhere(data);
    if (mapInstance && mapReady) await refreshMapData();
  } catch (err) {
    status.innerHTML = `<span style="color:var(--red);font-weight:600;">${err.message}</span>`;
  } finally {
    btn.disabled = false;
  }
}

// ------------------------------------------------------------------
// Scenarios, Benchmarks, Sensitivity, Convergence & Verification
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

  document.getElementById("tbl-scen").innerHTML = `<table><thead><tr><th>Scenario</th><th>Average Net Income</th><th>Median</th><th>Variability (SD)</th><th>Loss Risk</th><th>Bottom 5%</th><th>Top 5%</th></tr></thead><tbody>${rows.map((r) => `<tr><td><strong>${r.Scenario}</strong></td><td>${fmtPHP(r["Mean Net Income"])}</td><td>${fmtPHP(r["Median Net Income"])}</td><td>${fmtPHP(r["Standard Deviation"])}</td><td>${fmtPct(r["Probability of Financial Loss"])}</td><td>${fmtPHP(r["5th Percentile"])}</td><td>${fmtPHP(r["95th Percentile"])}</td></tr>`).join("")}</tbody></table>`;
}

async function runStudyBenchmarks() {
  const btn = document.getElementById("btn-run-bench");
  btn.disabled = true;
  const res = await fetch("/api/study-benchmarks", { method: "POST" });
  const data = await res.json();
  btn.disabled = false;
  if (!res.ok) return alert(data.error);

  document.getElementById("bench-results").classList.remove("hidden");
  document.getElementById("tbl-bench-yc").innerHTML = `<table><thead><tr><th>Copra Yield</th><th>Cycle Cost</th><th>Break-Even Price</th><th>Average Net Income</th><th>5th – 95th Range</th><th>Simulated Loss</th><th>Exact Historical Loss</th></tr></thead><tbody>${data.yield_cost_table.map((r) => `<tr><td>${Number(r["Yield (kg/cycle)"]).toLocaleString()} kg</td><td>${fmtPHP(r["Cost (PHP)"], 0)}</td><td>${fmtPHP(r["Break-Even (PHP/kg)"])}/kg</td><td>${fmtPHP(r["Mean NI (PHP)"])}</td><td>${fmtPHP(r["P5 (PHP)"], 0)} to ${fmtPHP(r["P95 (PHP)"], 0)}</td><td>${r["MC Loss (%)"].toFixed(2)}%</td><td>${r["Exact Loss (%)"].toFixed(2)}%</td></tr>`).join("")}</tbody></table>`;

  document.getElementById("tbl-bench-pool").innerHTML = `<table><thead><tr><th>Price Pool</th><th>Cycle Cost</th><th>Average Net Income</th><th>Variability (SD)</th><th>Simulated Loss</th><th>Exact Loss</th></tr></thead><tbody>${data.pool_sensitivity_table.map((r) => `<tr><td><strong>${r["Price Pool"]}</strong></td><td>${fmtPHP(r["Cost (PHP)"], 0)}</td><td>${fmtPHP(r["Mean NI (PHP)"])}</td><td>${fmtPHP(r["Std Dev (PHP)"])}</td><td>${r["MC Loss (%)"].toFixed(2)}%</td><td>${r["Exact Loss (%)"].toFixed(2)}%</td></tr>`).join("")}</tbody></table>`;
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

  if (data.tornado && data.tornado.length) {
    const top = data.tornado[data.tornado.length - 1];
    document.getElementById("sens-takeaway").innerHTML =
      `<strong>Biggest Income Driver:</strong> A ±${swing}% change in <strong>${top["Input Variable"]}</strong> causes the largest swing in average net income (<strong>${fmtPHP(top["Total Swing"])}</strong> total range around the baseline average of ${fmtPHP(data.base_mean)}).`;
  }

  CopraCharts.renderSensitivityCharts("chart-sens-tornado", "chart-sens-heatmap", data, swing);

  document.getElementById("tbl-corr").innerHTML = `<table><thead><tr><th>Input Factor</th><th>Rank Correlation (Spearman)</th><th>Linear Correlation (Pearson)</th><th>Approx. Variance Share</th></tr></thead><tbody>${data.correlation.map((r) => `<tr><td>${r["Input Variable"]}</td><td>${r["Spearman Rank Correlation (rho)"].toFixed(4)}</td><td>${r["Pearson Correlation (r)"].toFixed(4)}</td><td>${(r["Squared Rank Correlation (Approx. Share)"] * 100).toFixed(1)}%</td></tr>`).join("")}</tbody></table>`;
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
  const banner = document.getElementById("conv-banner");
  banner.className = data.is_converged ? "notice ok" : "notice";
  banner.textContent = data.summary;

  const rows = data.table;
  CopraCharts.renderConvergenceCharts("chart-conv-mean", "chart-conv-mcse", data);

  document.getElementById("tbl-conv").innerHTML = `<table><thead><tr><th>Runs</th><th>Average Net Income</th><th>Variability (SD)</th><th>Loss Risk</th><th>Sampling Margin</th><th>Mean Shift</th><th>Loss Shift</th></tr></thead><tbody>${rows.map((r) => {
    const rel = r["Relative Mean Change (%)"] === null ? "—" : `${r["Relative Mean Change (%)"].toFixed(3)}%`;
    const dl = r["Delta Loss Prob (pp)"] === null ? "—" : `${r["Delta Loss Prob (pp)"].toFixed(3)} pp`;
    return `<tr><td>${r["Iterations (N)"].toLocaleString()}</td><td>${fmtPHP(r["Mean Net Income"])}</td><td>${fmtPHP(r["Standard Deviation"])}</td><td>${fmtPct(r["Probability of Financial Loss"])}</td><td>±${fmtPHP(r["Monte Carlo Standard Error (MCSE)"])}</td><td>${rel}</td><td>${dl}</td></tr>`;
  }).join("")}</tbody></table>`;

  const mv = data.math_verification;
  const inChecks = data.input_checks || [];
  const compChecks = data.comp_checks || [];
  const inPass = inChecks.filter((c) => c.Status === "PASS").length;
  const compPass = compChecks.filter((c) => c.Status === "PASS").length;

  document.getElementById("verif-pills").innerHTML =
    `<span class="chip"><strong>Formula Check:</strong> <span class="status-badge ${mv.passed ? "pass" : "fail"}">${mv.passed ? "PASS" : "FAIL"}</span></span>` +
    `<span class="chip"><strong>Input Validation:</strong> <span class="status-badge ${inPass === inChecks.length ? "pass" : "fail"}">${inPass}/${inChecks.length} PASS</span></span>` +
    `<span class="chip"><strong>Engine Checks:</strong> <span class="status-badge ${compPass === compChecks.length ? "pass" : "fail"}">${compPass}/${compChecks.length} PASS</span></span>`;

  document.getElementById("verif-summary").innerHTML =
    `<div class="notice ${mv.passed ? "ok" : "err"}"><strong>Analytical Test Case (300 kg × ₱60/kg − ₱12,000 cost = ₱6,000):</strong> ${mv.message}</div>`;

  const _badge = (st) => `<span class="status-badge ${st === "PASS" ? "pass" : "fail"}">${st}</span>`;
  document.getElementById("tbl-input-checks").innerHTML = `<table><thead><tr><th>Check</th><th>Status</th><th>Details</th></tr></thead><tbody>${inChecks.map((c) => `<tr><td>${c.Check}</td><td>${_badge(c.Status)}</td><td class="muted">${c.Details}</td></tr>`).join("")}</tbody></table>`;
  document.getElementById("tbl-comp-checks").innerHTML = `<table><thead><tr><th>Check</th><th>Status</th><th>Details</th></tr></thead><tbody>${compChecks.map((c) => `<tr><td>${c["Verification Test"]}</td><td>${_badge(c.Status)}</td><td class="muted">${c.Details}</td></tr>`).join("")}</tbody></table>`;

  const ev = data.empirical_validation || {};
  let empHtml = `<div class="notice ${ev.performed ? "ok" : ""}"><strong>Historical Comparison:</strong> ${ev.message || data.empirical_note}</div>`;
  if (ev.performed && ev.comparison && ev.comparison.length) {
    empHtml += `<div class="table-wrap"><table><thead><tr><th>Metric</th><th>Observed</th><th>Simulated</th><th>Difference</th></tr></thead><tbody>${ev.comparison.map((r) => `<tr><td>${r.Metric}</td><td>${Number(r.Observed).toLocaleString(undefined, { maximumFractionDigits: 4 })}</td><td>${Number(r.Simulated).toLocaleString(undefined, { maximumFractionDigits: 4 })}</td><td>${Number(r["Difference (Sim - Obs)"]).toLocaleString(undefined, { maximumFractionDigits: 4 })}</td></tr>`).join("")}</tbody></table></div>`;
  }
  document.getElementById("emp-val-box").innerHTML = empHtml;
}

// ------------------------------------------------------------------
// Native MapLibre GL JS 3D Map (Retained & Connected to Inputs)
// ------------------------------------------------------------------
function updateMapModeOptions() {
  const sel = document.getElementById("map-mode");
  if (!sel) return;
  const current = sel.value;
  const opts = [
    { v: "Copra Price", lbl: "Farmgate Price (₱/kg)" },
    { v: "Income Risk", lbl: "Simulated Loss Risk (%)" },
  ];
  if (hasYieldData) opts.push({ v: "Copra Yield", lbl: "Copra Yield (kg/cycle)" });
  if (hasCostData) opts.push({ v: "Production Cost", lbl: "Production Cost (₱/cycle)" });
  sel.innerHTML = opts.map((o) => `<option value="${o.v}">${o.lbl}</option>`).join("");
  if (opts.some((o) => o.v === current)) sel.value = current;
}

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
      const val = latestMapData && latestMapData.values ? latestMapData.values[mid] : null;
      const col = latestMapData && latestMapData.colors ? latestMapData.colors[mid] : "#2B5B38";
      const pstats = (latestMapData && latestMapData.provincial_stats) || {};

      let metaLine = "";
      if (val !== null && val !== undefined && pstats.mean !== null && pstats.mean !== undefined) {
        const diff = val - pstats.mean;
        const sign = diff >= 0 ? "+" : "−";
        const absD = Math.abs(diff);
        const diffFmt = pstats.unit === "% Loss Risk"
          ? `${sign}${absD.toFixed(1)} pp`
          : (pstats.unit || "").includes("PHP")
            ? `${sign}₱${absD.toFixed(2)}`
            : `${sign}${absD.toFixed(1)}`;
        metaLine = `${diffFmt} vs. provincial avg`;
      }

      const pillHtml = tier ? `<span class="tier-pill" style="background:${col};">${tier}</span>` : "";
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

  const strip = document.getElementById("map-summary-strip");
  const ps = latestMapData.provincial_stats || {};
  if (strip) {
    if (ps.count > 0 && ps.mean !== null && ps.mean !== undefined) {
      strip.classList.remove("hidden");
      strip.innerHTML =
        `<div class="map-stat-chip"><span class="chip-lbl">Provincial Avg</span><strong>${_fmtMapStat(ps.mean, ps.unit)}</strong></div>` +
        `<div class="map-stat-chip"><span class="chip-lbl">Highest</span><strong style="color:#1F6E43;">${ps.highest_name} (${_fmtMapStat(ps.max, ps.unit)})</strong></div>` +
        `<div class="map-stat-chip"><span class="chip-lbl">Lowest</span><strong style="color:#C0564B;">${ps.lowest_name} (${_fmtMapStat(ps.min, ps.unit)})</strong></div>` +
        `<div class="map-stat-chip"><span class="chip-lbl">Coverage</span><strong>${ps.count} / ${ps.total} towns</strong></div>`;
    } else {
      strip.classList.add("hidden");
    }
  }

  const leg = latestMapData.legend;
  const el = document.getElementById("map-legend");
  if (!leg || !leg.tiers || !leg.tiers.length) {
    el.innerHTML =
      `<div class="legend-title">${leg ? leg.title : "Camarines Norte"}</div>` +
      `<div class="legend-nodata"><span class="nodata-swatch"></span>Run a municipality simulation first to view this layer</div>` +
      `<div class="legend-nodata"><span class="nodata-swatch" style="background:transparent;border:2px solid #12391D;"></span>Dark border = selected</div>`;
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
    const noDataRow = missingCount > 0 ? `<div class="legend-nodata"><span class="nodata-swatch"></span>No data (${missingCount})</div>` : "";
    el.innerHTML =
      `<div class="legend-title">${leg.title}${unitTag}</div>` +
      `<div class="legend-tiers">${rows}</div>` +
      noDataRow +
      `<div class="legend-nodata" style="margin-top:4px;padding-top:4px;border-top:1px solid #EAE4D7;"><span class="nodata-swatch" style="background:transparent;border:2px solid #12391D;"></span>Dark border = selected</div>`;
  }
}

async function refreshMapData() {
  const mode = encodeURIComponent(document.getElementById("map-mode")?.value || "Copra Price");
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
  if (reqId !== muniReqSeq) return;

  document.getElementById("muni-title").textContent = d.name;
  const badgesEl = document.getElementById("muni-badges");
  if (badgesEl && latestMapData) {
    const tier = latestMapData.tiers ? latestMapData.tiers[muniId] : null;
    const col = latestMapData.colors ? latestMapData.colors[muniId] : "#2B5B38";
    badgesEl.innerHTML = tier ? `<span class="tier-pill" style="background:${col};">${tier}</span>` : "";
  }
  document.getElementById("muni-transfer-msg").textContent = "";
  document.getElementById("btn-muni-go-sim").classList.add("hidden");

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
      metricHTML("Average Price", `₱${d.price.mean.toFixed(2)}/kg`, subAvg) +
      metricHTML("Price Range", `₱${d.price.min.toFixed(2)} – ₱${d.price.max.toFixed(2)}`, `${d.price.count} annual records`) +
      `</div>`;
  }
  if (d.yield_kg) {
    html += `<div class="notice" style="margin-bottom:0.5rem;"><strong>Observed Yield:</strong> Average ${d.yield_kg.mean.toLocaleString(undefined, { maximumFractionDigits: 1 })} kg/cycle (n=${d.yield_kg.count})</div>`;
  }
  if (d.costs && Object.keys(d.costs).length) {
    const costLines = Object.entries(d.costs).map(([k, v]) => `${k}: ${fmtPHP(v.mean)}`).join(" · ");
    html += `<div class="notice" style="margin-bottom:0.5rem;"><strong>Observed Costs:</strong> ${costLines}</div>`;
  }
  if (d.sim_loss_prob !== null && d.sim_loss_prob !== undefined) {
    html += `<div class="notice ok" style="margin-bottom:0.5rem;"><strong>Latest Simulated Risk:</strong> Average ${fmtPHP(d.sim_mean_income)} · Loss Risk ${fmtPct(d.sim_loss_prob)}</div>`;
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
  syncFormFromConfig(d.config);
  document.getElementById("muni-transfer-msg").innerHTML = `<span style="color:var(--green);font-weight:600;">Loaded ${d.municipality} (${d.populated.join(", ")}) into Simulation Inputs.</span>`;
  document.getElementById("btn-muni-go-sim").classList.remove("hidden");
}

// ------------------------------------------------------------------
// Excel (.xlsx/.xls) & CSV Data Import
// ------------------------------------------------------------------
let pendingImportFile = { name: "", b64: "" };
let latestImportPreview = null;
let importPreviewMode = "records";

function handleImportFileSelect() {
  const inp = document.getElementById("imp-file");
  const status = document.getElementById("imp-status");
  if (!inp.files || !inp.files.length) return;
  const file = inp.files[0];
  status.textContent = `Reading ${file.name}...`;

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

function setImportPreviewMode(mode) {
  importPreviewMode = mode;
  document.querySelectorAll("#imp-preview-toggle .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.pview === mode);
  });
  renderValidPreviewTable();
}

function _fmtPreviewCell(key, val) {
  if (val === null || val === undefined) return '<span class="muted">(blank)</span>';
  if (key === "price" || key === "total_cost" || key === "farm_income") {
    return fmtPHP(Number(val), 2);
  }
  if (key === "yield") return `${Number(val).toLocaleString()} kg`;
  return String(val);
}

function renderValidPreviewTable() {
  const d = latestImportPreview;
  const tblEl = document.getElementById("imp-preview-tbl");
  const countEl = document.getElementById("imp-preview-count");
  if (!d || !tblEl) return;

  const hasMuniSummary = Array.isArray(d.muni_summary) && d.muni_summary.length > 0;
  const summaryBtn = document.querySelector('#imp-preview-toggle [data-pview="summary"]');
  if (summaryBtn) summaryBtn.classList.toggle("hidden", !hasMuniSummary);
  if (importPreviewMode === "summary" && !hasMuniSummary) importPreviewMode = "records";

  if (importPreviewMode === "summary" && hasMuniSummary) {
    countEl.textContent = `${d.muni_summary.length} Camarines Norte municipalities`;
    const isMoney = ["price", "total_cost", "farm_income"].includes(d.muni_summary[0].metric_key);
    const fmtM = (v) => v === null || v === undefined ? "—" : isMoney ? fmtPHP(v, 2) : `${Number(v).toLocaleString(undefined, { maximumFractionDigits: 1 })} kg`;
    tblEl.innerHTML = `<table><thead><tr><th>Municipality</th><th>Valid Records</th><th>Blank / Skipped</th><th>Average</th><th>Range (Min – Max)</th></tr></thead><tbody>${d.muni_summary
      .map((m) => `<tr><td><strong>${m.municipality}</strong></td><td>${m.valid_count}</td><td>${m.missing_count > 0 ? `<span style="color:var(--red);">${m.missing_count}</span>` : "0"}</td><td>${fmtM(m.mean)}</td><td>${fmtM(m.min)} – ${fmtM(m.max)}</td></tr>`)
      .join("")}</tbody></table>`;
    return;
  }

  const hasNewPreview = Array.isArray(d.valid_preview) && Array.isArray(d.valid_columns) && d.valid_columns.length > 0;
  if (!hasNewPreview) {
    const rawCols = Array.isArray(d.columns) ? d.columns.map((c) => (typeof c === "string" ? { key: c, label: c } : c)) : [];
    const rawRows = Array.isArray(d.preview) ? d.preview : [];
    const totalValid = d.validation ? d.validation.valid_rows : rawRows.length;
    countEl.textContent = `Showing ${rawRows.length.toLocaleString()} sample rows (${totalValid.toLocaleString()} valid detected — restart server.py for full Valid Records & Summary view)`;
    if (rawCols.length > 0 && rawRows.length > 0) {
      tblEl.innerHTML = `<div class="notice" style="margin:0 0 8px;">Backend server update pending: press <strong>Ctrl+C</strong> in your terminal and restart <code>server.py</code>, then re-upload to load the full cleaned records and municipality summary.</div><table><thead><tr><th>#</th>${rawCols.map((c) => `<th>${c.label}</th>`).join("")}</tr></thead><tbody>${rawRows
        .map((row, idx) => `<tr><td class="muted">${idx + 1}</td>${rawCols.map((c) => `<td>${row[c.key] ?? ""}</td>`).join("")}</tr>`)
        .join("")}</tbody></table>`;
    } else {
      tblEl.innerHTML = `<div class="notice" style="margin:0;">Backend server needs a restart to serve the cleaned preview. Stop <code>server.py</code> (Ctrl+C), start it again, and refresh this page.</div>`;
    }
    return;
  }

  const vCols = d.valid_columns;
  const vRows = d.valid_preview;
  const totalValid = d.validation ? d.validation.valid_rows : vRows.length;
  countEl.textContent = vRows.length < totalValid
    ? `Showing first ${vRows.length.toLocaleString()} of ${totalValid.toLocaleString()} valid records`
    : `Showing all ${vRows.length.toLocaleString()} valid records`;

  tblEl.innerHTML = `<table><thead><tr><th>#</th>${vCols.map((c) => `<th>${c.label}</th>`).join("")}</tr></thead><tbody>${vRows
    .map((row, idx) => `<tr><td class="muted">${idx + 1}</td>${vCols.map((c) => `<td>${_fmtPreviewCell(c.key, row[c.key])}</td>`).join("")}</tr>`)
    .join("")}</tbody></table>`;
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
    farm_income: v("imp-col-income"),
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

  latestImportPreview = d;
  status.textContent = `Loaded ${d.filename}${d.selected_sheet ? ` (${d.selected_sheet})` : ""}.`;
  const sheetWrap = document.getElementById("imp-sheet-wrap");
  if (d.sheets && d.sheets.length > 1) {
    sheetWrap.classList.remove("hidden");
    sheetSel.innerHTML = d.sheets.map((s) => `<option value="${s}">${s}</option>`).join("");
    sheetSel.value = d.selected_sheet || d.sheets[0];
  } else {
    sheetWrap.classList.add("hidden");
  }

  const wideNote = document.getElementById("imp-wide-note");
  if (d.was_wide_matrix) {
    wideNote.classList.remove("hidden");
    wideNote.textContent = "Wide Municipality × Year table reshaped into clean records automatically (blank cells stayed blank).";
  } else {
    wideNote.classList.add("hidden");
  }

  const cols = d.columns || [];
  if (!useCurrentMapping) {
    _fillColSelect("imp-col-muni", cols, d.column_mapping.municipality);
    _fillColSelect("imp-col-year", cols, d.column_mapping.year);
    _fillColSelect("imp-col-price", cols, d.column_mapping.price);
    _fillColSelect("imp-col-yield", cols, d.column_mapping.yield);
    _fillColSelect("imp-col-cost", cols, d.column_mapping.total_cost);
    _fillColSelect("imp-col-income", cols, d.column_mapping.farm_income);
  }

  const v = d.validation;
  const activeMap = useCurrentMapping ? _readImportMapping() : d.column_mapping;
  const mapLabels = [
    ["municipality", "Municipality"],
    ["year", "Year"],
    ["price", "Price"],
    ["yield", "Yield"],
    ["total_cost", "Cost"],
    ["farm_income", "Net Income"],
  ];
  const matchedChips = mapLabels
    .filter(([k]) => activeMap[k])
    .map(([k, lbl]) => `<span class="chip"><strong>${lbl}:</strong> ${activeMap[k]}</span>`)
    .join("");
  document.getElementById("imp-matched-chips").innerHTML = matchedChips || '<span class="muted">No columns matched yet.</span>';

  const banner = document.getElementById("imp-summary-banner");
  if (v.is_valid) {
    banner.className = "notice ok";
    const skipTxt = v.rejected_rows > 0 ? ` (${v.rejected_rows.toLocaleString()} blank/skipped)` : "";
    const muniTxt = v.matched_municipalities.length > 0 ? ` across ${v.matched_municipalities.length} municipalities` : "";
    banner.innerHTML = `<strong>${v.valid_rows.toLocaleString()} valid records ready to import</strong>${muniTxt}${skipTxt}.`;
  } else {
    banner.className = "notice err";
    banner.innerHTML = `<strong>Needs column selection:</strong> ${(v.errors || []).join(" ") || "No valid numeric rows found."}`;
  }

  document.getElementById("imp-col-fix").classList.toggle("hidden", v.is_valid);

  let msgs = "";
  (v.errors || []).forEach((e) => { msgs += `<div class="notice err">${e}</div>`; });
  (v.warnings || []).forEach((w) => { msgs += `<div class="notice">${w}</div>`; });
  document.getElementById("imp-val-msgs").innerHTML = msgs;

  document.getElementById("imp-valid-section").classList.toggle("hidden", !v.is_valid);
  if (v.is_valid) {
    importPreviewMode = "records";
    document.querySelectorAll("#imp-preview-toggle .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.pview === "records");
    });
    renderValidPreviewTable();
  }

  document.getElementById("btn-imp-commit").disabled = !v.is_valid;
  document.getElementById("btn-imp-go-map").classList.add("hidden");
  document.getElementById("btn-imp-go-sim").classList.add("hidden");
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
        dataset_name: pendingImportFile.name.replace(/\.[^.]+$/, ""),
        source: "Uploaded Dataset",
        observation_period: (latestImportPreview && latestImportPreview.detected_period) || "Not specified",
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
  if (d.price_pool_counts) pricePoolCounts = d.price_pool_counts;
  hasYieldData = Boolean(d.has_yield_data);
  hasCostData = Boolean(d.has_cost_data);
  updateMapModeOptions();

  msg.innerHTML = `<span style="color:var(--green);font-weight:600;">Imported ${rec.imported_rows.toLocaleString()} records from ${rec.dataset_name}.</span>`;
  document.getElementById("btn-imp-go-map").classList.remove("hidden");
  document.getElementById("btn-imp-go-sim").classList.remove("hidden");

  if (d.available_years && d.available_years.length) {
    const yrSel = document.getElementById("map-year");
    yrSel.innerHTML = '<option value="">All Years (2016–2025 Avg)</option>' + d.available_years.map((y) => `<option value="${y}">${y}</option>`).join("");
  }
  if (document.getElementById("price-type").value === "empirical") {
    renderParamFields("price", { pool: document.getElementById("price-pool")?.value || "all" });
  }
  if (mapInstance && mapReady) await refreshMapData();
}

// ------------------------------------------------------------------
// Initial Hydration
// ------------------------------------------------------------------
async function bootstrap() {
  const r = await fetch("/api/state");
  const st = await r.json();
  selectedMuni = st.selected_muni || "daet";
  if (st.price_pool_counts) pricePoolCounts = st.price_pool_counts;
  hasYieldData = Boolean(st.has_yield_data);
  hasCostData = Boolean(st.has_cost_data);
  updateMapModeOptions();

  const locSel = document.getElementById("farm-location");
  locSel.innerHTML = '<option value="Camarines Norte">Camarines Norte (Province-Wide)</option>' +
    st.municipalities.map((m) => `<option value="${m.name}, Camarines Norte" data-muni-id="${m.muni_id}">${m.name}, Camarines Norte</option>`).join("");

  syncFormFromConfig(st.config);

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

  if (st.simulation) {
    renderSimulationEverywhere(st.simulation);
  } else {
    updateActiveConfigChips();
  }
}

bootstrap();
