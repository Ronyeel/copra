/* Copra Risk Analytics — Native Zero-Lag Client (Python Starlette Backend) */

const COLORS = {
  forest: "#174B25",
  green: "#467B4D",
  gold: "#E5AD28",
  red: "#B84A42",
  charcoal: "#252525",
  muted: "#5C5850",
  border: "#DDD5C5",
  grid: "#EAE4D7",
};

const PLOT_CFG = { responsive: true, displaylogo: false };

let latestSim = null;
let geojsonCache = null;
let mapInstance = null;
let mapReady = false;
let mapHoveredId = null;
let latestMapData = null;
let selectedMuni = "daet";

// Formatting helpers
const fmtPHP = (v, dec = 2) => {
  if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
  const sign = v < 0 ? "-" : "";
  return `${sign}₱${Math.abs(v).toLocaleString("en-PH", { minimumFractionDigits: dec, maximumFractionDigits: dec })}`;
};
const fmtPct = (p) => (p === null || p === undefined ? "N/A" : `${(p * 100).toFixed(2)}%`);

function baseLayout(title, xTitle, yTitle, height = 360, curX = false, curY = false, showLegend = true) {
  return {
    title: { text: title, font: { size: 13.5, color: COLORS.forest }, x: 0, y: 0.97 },
    xaxis: {
      title: { text: xTitle, standoff: 10 },
      automargin: true,
      showgrid: false,
      showline: true,
      linecolor: COLORS.border,
      tickprefix: curX ? "₱" : "",
      tickformat: curX ? ",.0f" : undefined,
      tickfont: { color: COLORS.muted, size: 11 },
    },
    yaxis: {
      title: { text: yTitle, standoff: 12 },
      automargin: true,
      showgrid: true,
      gridcolor: COLORS.grid,
      showline: true,
      linecolor: COLORS.border,
      tickprefix: curY ? "₱" : "",
      tickformat: curY ? ",.0f" : undefined,
      tickfont: { color: COLORS.muted, size: 11 },
    },
    height,
    autosize: true,
    paper_bgcolor: "#FFFFFF",
    plot_bgcolor: "#FFFFFF",
    margin: { l: 78, r: 22, t: showLegend ? 72 : 50, b: 52 },
    showlegend: showLegend,
    legend: {
      orientation: "h",
      y: 1.13,
      yanchor: "bottom",
      x: 0,
      xanchor: "left",
      font: { size: 10.5, color: COLORS.muted },
      bgcolor: "rgba(255,255,255,0)",
    },
  };
}

// ------------------------------------------------------------------
// Instant 0ms Navigation
// ------------------------------------------------------------------
function goPage(page) {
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

  // Trigger Plotly resize on visible charts
  setTimeout(() => {
    document.querySelectorAll(`#page-${page} .js-plotly-plot`).forEach((p) => Plotly.Plots.resize(p));
    if (page === "inputs" && mapInstance && !document.getElementById("inputs-map").classList.contains("hidden")) {
      mapInstance.resize();
    }
  }, 30);
}

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => goPage(btn.dataset.page));
});

// Inputs Subtabs
document.querySelectorAll("#inputs-subtabs .subtab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#inputs-subtabs .subtab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    const isMap = btn.dataset.sub === "map";
    document.getElementById("inputs-params").classList.toggle("hidden", isMap);
    document.getElementById("inputs-map").classList.toggle("hidden", !isMap);
    if (isMap) initMapIfNeeded();
  });
});

// Analysis Subtabs
document.querySelectorAll("#analysis-subtabs .subtab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#analysis-subtabs .subtab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    document.querySelectorAll(".atab").forEach((t) => t.classList.add("hidden"));
    const tab = document.getElementById(`atab-${btn.dataset.atab}`);
    tab.classList.remove("hidden");
    setTimeout(() => tab.querySelectorAll(".js-plotly-plot").forEach((p) => Plotly.Plots.resize(p)), 30);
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
// Monte Carlo Execution & Charts
// ------------------------------------------------------------------
function metricHTML(label, val, sub, cls = "") {
  return `<div class="metric"><div class="metric-label">${label}</div><div class="metric-val ${cls}">${val}</div><div class="metric-sub">${sub}</div></div>`;
}

function renderNetIncomeHist(divId, data, height = 385) {
  const h = data.charts.histogram;
  const s = data.stats;
  const lossX = [], lossY = [], posX = [], posY = [];
  h.centers.forEach((c, i) => {
    if (c < 0) { lossX.push(c); lossY.push(h.density[i]); }
    else { posX.push(c); posY.push(h.density[i]); }
  });

  const traces = [];
  if (lossX.length) {
    traces.push({
      type: "bar",
      x: lossX,
      y: lossY,
      width: h.width,
      name: `Loss Region (${fmtPct(s.prob_loss)})`,
      marker: { color: COLORS.red, opacity: 0.48, line: { width: 0 } },
      hovertemplate: "Net Income: ₱%{x:,.0f}<br>Density: %{y:.2e}<extra></extra>",
    });
  }
  if (posX.length) {
    traces.push({
      type: "bar",
      x: posX,
      y: posY,
      width: h.width,
      name: `Positive Region (${fmtPct(s.prob_positive + s.prob_breakeven)})`,
      marker: { color: COLORS.forest, opacity: 0.36, line: { width: 0 } },
      hovertemplate: "Net Income: ₱%{x:,.0f}<br>Density: %{y:.2e}<extra></extra>",
    });
  }
  if (h.kde_x.length) {
    traces.push({
      type: "scatter",
      mode: "lines",
      x: h.kde_x,
      y: h.kde_y,
      name: "Gaussian KDE",
      line: { color: "#12391D", width: 2.6, shape: "spline", smoothing: 0.6 },
      fill: "tozeroy",
      fillcolor: "rgba(23, 75, 37, 0.05)",
      hovertemplate: "Net Income: ₱%{x:,.0f}<br>KDE Density: %{y:.2e}<extra></extra>",
    });
  }

  const layout = baseLayout("Net Income Probability Distribution", "Net Income (PHP / cycle)", "Probability Density", height, true, false, true);
  layout.bargap = 0.04;
  layout.yaxis.tickformat = ".1e";
  layout.yaxis.nticks = 5;
  if (h.max_density && h.max_density > 0) {
    layout.yaxis.range = [0, h.max_density * 1.18];
  }

  layout.shapes = [
    { type: "line", x0: 0, x1: 0, y0: 0, y1: 1, yref: "paper", line: { color: COLORS.charcoal, width: 1.4, dash: "dash" } },
    { type: "line", x0: s.mean, x1: s.mean, y0: 0, y1: 1, yref: "paper", line: { color: "#C98E10", width: 1.8 } },
    { type: "line", x0: s.median, x1: s.median, y0: 0, y1: 1, yref: "paper", line: { color: COLORS.green, width: 1.5, dash: "dot" } },
  ];

  // Staggered annotations positioned in headroom above the distribution curve
  const meanRight = s.mean >= s.median;
  layout.annotations = [
    {
      x: 0, y: 0.98, yref: "paper", text: "Break-Even (₱0)", showarrow: false,
      xanchor: "left", xshift: 5, bgcolor: "rgba(255,255,255,0.88)", font: { size: 10, color: COLORS.charcoal },
    },
    {
      x: s.mean, y: 0.98, yref: "paper", text: `Mean: ${fmtPHP(s.mean, 0)}`, showarrow: false,
      xanchor: meanRight ? "left" : "right", xshift: meanRight ? 6 : -6,
      bgcolor: "rgba(255,255,255,0.9)", font: { size: 10.5, color: "#9A6B12" },
    },
    {
      x: s.median, y: 0.89, yref: "paper", text: `Median: ${fmtPHP(s.median, 0)}`, showarrow: false,
      xanchor: meanRight ? "right" : "left", xshift: meanRight ? -6 : 6,
      bgcolor: "rgba(255,255,255,0.9)", font: { size: 10, color: COLORS.green },
    },
  ];
  Plotly.newPlot(divId, traces, layout, PLOT_CFG);
}

function renderRunningMean(divId, data, height = 350) {
  const rm = data.charts.running_mean;
  const traces = [
    {
      type: "scatter", mode: "lines", fill: "toself", fillcolor: "rgba(229,173,40,0.22)",
      line: { color: "transparent" }, hoverinfo: "skip", name: "95% MCSE Band",
      x: [...rm.x, ...rm.x.slice().reverse()], y: [...rm.upper, ...rm.lower.slice().reverse()],
    },
    { type: "scatter", mode: "lines", x: rm.x, y: rm.mean, name: "Running Mean", line: { color: COLORS.forest, width: 2 } },
  ];
  const layout = baseLayout("Monte Carlo Running Mean Trace", "Iteration (N)", "Mean Net Income (PHP)", height, false, true, true);
  Plotly.newPlot(divId, traces, layout, PLOT_CFG);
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
  renderNetIncomeHist("chart-overview-dist", data, 350);

  // Simulation page
  document.getElementById("sim-output").classList.remove("hidden");
  document.getElementById("sim-metrics").innerHTML = cards;
  renderNetIncomeHist("chart-sim-dist", data, 340);
  renderRunningMean("chart-sim-trace", data, 340);

  // Analysis page
  document.getElementById("analysis-empty").classList.add("hidden");
  document.getElementById("analysis-content").classList.remove("hidden");
  document.getElementById("an-metrics").innerHTML = cards;

  // CDF
  const cdf = data.charts.cdf;
  const cdfLayout = baseLayout("Cumulative Income Probability (CDF)", "Net Income (PHP)", "Cumulative Probability (%)", 330, true, false, false);
  cdfLayout.yaxis.range = [0, 102];
  cdfLayout.yaxis.ticksuffix = "%";
  cdfLayout.shapes = [{ type: "line", x0: 0, x1: 0, y0: 0, y1: 100, line: { color: COLORS.red, width: 1.4, dash: "dash" } }];
  Plotly.newPlot("chart-an-cdf", [
    { type: "scatter", mode: "lines", x: cdf.x, y: cdf.y, fill: "tozeroy", fillcolor: "rgba(23,75,37,0.08)", line: { color: COLORS.forest, width: 2 } },
    { type: "scatter", mode: "markers+text", x: [0], y: [s.prob_loss * 100], marker: { color: COLORS.red, size: 8 }, text: [`  P(Loss) ${fmtPct(s.prob_loss)}`], textposition: "middle right" },
  ], cdfLayout, PLOT_CFG);

  // Quantiles
  const q = data.charts.quantiles;
  const qColors = q.values.map((v, i) => (v < 0 ? COLORS.red : (q.labels[i] === "Median" ? COLORS.gold : COLORS.green)));
  Plotly.newPlot("chart-an-quantiles", [{
    type: "bar", x: q.labels, y: q.values, marker: { color: qColors },
    text: q.values.map((v) => fmtPHP(v, 0)), textposition: "outside",
  }], baseLayout("Net Income Risk Quantiles", "Percentile", "Net Income (PHP)", 330, false, true, false), PLOT_CFG);

  renderConciseResultsTable("tbl-concise", data.concise_results);

  // Income Distribution tab charts
  renderNetIncomeHist("chart-an-hist", data, 370);
  const inp = data.charts.inputs;
  Plotly.newPlot("chart-an-yield", [{ type: "bar", x: inp.yield.x, y: inp.yield.y, width: inp.yield.width, marker: { color: COLORS.green } }], baseLayout("Copra Yield", "kg / cycle", "Cycles", 270, false, false, false), PLOT_CFG);
  Plotly.newPlot("chart-an-price", [{ type: "bar", x: inp.price.x, y: inp.price.y, width: inp.price.width, marker: { color: COLORS.forest } }], baseLayout("Farmgate Price", "PHP / kg", "Cycles", 270, true, false, false), PLOT_CFG);
  Plotly.newPlot("chart-an-cost", [{ type: "bar", x: inp.cost.x, y: inp.cost.y, width: inp.cost.width, marker: { color: COLORS.muted } }], baseLayout("Production Cost", "PHP / cycle", "Cycles", 270, true, false, false), PLOT_CFG);

  const sc = data.charts.scatter;
  Plotly.newPlot("chart-an-scatter", [{
    type: "scattergl", mode: "markers", x: sc.gr, y: sc.ni,
    marker: { size: 4, opacity: 0.5, color: sc.ni.map((v) => (v < 0 ? COLORS.red : COLORS.forest)) },
  }], baseLayout("Gross Revenue vs. Net Income", "Gross Revenue (PHP)", "Net Income (PHP)", 330, true, true, false), PLOT_CFG);

  // Export page
  document.getElementById("export-empty").classList.add("hidden");
  document.getElementById("export-ready").classList.remove("hidden");
  document.getElementById("export-meta").innerHTML = `<strong>Active Run:</strong> ${data.simulation_id} · ${s.n_iterations.toLocaleString()} iterations · Seed ${data.config.seed} · Mean: ${fmtPHP(s.mean)}`;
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
  const names = rows.map((r) => r.Scenario);
  Plotly.newPlot("chart-scen-mean", [
    { type: "bar", name: "Mean", x: names, y: rows.map((r) => r["Mean Net Income"]), marker: { color: COLORS.forest } },
    { type: "scatter", mode: "lines+markers", name: "5th Pct", x: names, y: rows.map((r) => r["5th Percentile"]), line: { color: COLORS.red, dash: "dot" } },
  ], baseLayout("Expected Net Income by Scenario", "", "PHP / cycle", 340, false, true, true), PLOT_CFG);

  Plotly.newPlot("chart-scen-loss", [{
    type: "bar", x: names, y: rows.map((r) => r["Probability of Financial Loss"] * 100), marker: { color: COLORS.red },
    text: rows.map((r) => `${(r["Probability of Financial Loss"] * 100).toFixed(1)}%`), textposition: "outside",
  }], baseLayout("Financial Loss Probability", "", "Loss (%)", 340, false, false, false), PLOT_CFG);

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
  const tor = data.tornado;
  Plotly.newPlot("chart-sens-tornado", [
    { type: "bar", orientation: "h", name: `-${swing}%`, y: tor.map((r) => r["Input Variable"]), x: tor.map((r) => r["Low Delta"]), marker: { color: COLORS.red } },
    { type: "bar", orientation: "h", name: `+${swing}%`, y: tor.map((r) => r["Input Variable"]), x: tor.map((r) => r["High Delta"]), marker: { color: COLORS.forest } },
  ], Object.assign(baseLayout("Tornado Sensitivity Chart", "Change vs. Baseline (PHP)", "", 340, true, false, true), { barmode: "overlay" }), PLOT_CFG);

  const hm = data.heatmap;
  Plotly.newPlot("chart-sens-heatmap", [{
    type: "heatmap", x: hm.x, y: hm.y, z: hm.z_mean, zmid: 0,
    colorscale: [[0, "#C96A6A"], [0.5, "#FBF5E9"], [1, "#467B4D"]],
    text: hm.z_mean.map((row) => row.map((v) => fmtPHP(v, 0))), texttemplate: "%{text}", showscale: false,
  }], baseLayout("Combined Yield × Price Mean Net Income", "", "", 340, false, false, false), PLOT_CFG);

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
  const ns = rows.map((r) => r["Iterations (N)"]);

  const l1 = baseLayout("Mean Net Income Stability", "Iterations (log)", "Mean (PHP)", 320, false, true, false);
  l1.xaxis.type = "log";
  Plotly.newPlot("chart-conv-mean", [{
    type: "scatter", mode: "lines+markers", x: ns, y: rows.map((r) => r["Mean Net Income"]),
    error_y: { type: "data", array: rows.map((r) => 1.96 * r["Monte Carlo Standard Error (MCSE)"]), visible: true, color: COLORS.gold },
    line: { color: COLORS.forest, width: 2 },
  }], l1, PLOT_CFG);

  const l2 = baseLayout("MCSE Decay", "Iterations (log)", "MCSE (PHP)", 320, false, true, false);
  l2.xaxis.type = "log";
  Plotly.newPlot("chart-conv-mcse", [{
    type: "scatter", mode: "lines+markers", x: ns, y: rows.map((r) => r["Monte Carlo Standard Error (MCSE)"]),
    line: { color: COLORS.red, width: 2 },
  }], l2, PLOT_CFG);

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
    center: [122.74, 14.13],
    zoom: 9.1,
    pitch: 32,
    bearing: -6,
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
        "fill-extrusion-color": ["case", ["boolean", ["feature-state", "hover"], false], "#467B4D", ["coalesce", ["feature-state", "color"], "#2B5B38"]],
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
        "line-color": ["case", ["boolean", ["feature-state", "selected"], false], "#12391D", "#FFFDF8"],
        "line-width": ["case", ["boolean", ["feature-state", "selected"], false], 2.5, 1.0],
      },
    });
    mapInstance.addLayer({
      id: "muni-labels",
      type: "symbol",
      source: "cn-labels",
      layout: { "text-field": ["get", "name"], "text-font": ["Open Sans Regular"], "text-size": 11, "text-anchor": "center", "text-allow-overlap": true },
      paint: { "text-color": "#1A1D1B", "text-halo-color": "#FFFDF8", "text-halo-width": 1.5 },
    });

    const badge = document.getElementById("map-hover");
    mapInstance.on("mousemove", "muni-extrusion", (e) => {
      mapInstance.getCanvas().style.cursor = "pointer";
      if (!e.features || !e.features.length) return;
      const mid = e.features[0].properties.muni_id;
      if (mapHoveredId && mapHoveredId !== mid) mapInstance.setFeatureState({ source: "cn-munis", id: mapHoveredId }, { hover: false });
      mapHoveredId = mid;
      mapInstance.setFeatureState({ source: "cn-munis", id: mid }, { hover: true });
      const tip = (latestMapData && latestMapData.tooltips && latestMapData.tooltips[mid]) || "No data";
      badge.style.display = "block";
      badge.textContent = `${e.features[0].properties.name} — ${tip}`;
    });
    mapInstance.on("mouseleave", "muni-extrusion", () => {
      mapInstance.getCanvas().style.cursor = "";
      if (mapHoveredId) mapInstance.setFeatureState({ source: "cn-munis", id: mapHoveredId }, { hover: false });
      mapHoveredId = null;
      badge.style.display = "none";
    });
    mapInstance.on("click", "muni-extrusion", (e) => {
      if (!e.features || !e.features.length) return;
      selectMunicipality(e.features[0].properties.muni_id);
    });

    await refreshMapData();
    await selectMunicipality(selectedMuni);
  });
}

function applyMapStates() {
  if (!mapInstance || !mapReady || !latestMapData || !geojsonCache) return;
  for (const f of geojsonCache.features) {
    const mid = f.properties.muni_id;
    const isSel = mid === selectedMuni;
    mapInstance.setFeatureState({ source: "cn-munis", id: mid }, {
      selected: isSel,
      color: isSel ? COLORS.gold : (latestMapData.colors[mid] || "#2B5B38"),
      height: isSel ? Math.max((latestMapData.heights[mid] || 600) + 600, 1300) : (latestMapData.heights[mid] || 600),
    });
  }
  const leg = latestMapData.legend;
  const el = document.getElementById("map-legend");
  if (!leg || leg.min === null || leg.min === undefined) {
    el.innerHTML = `<div style="font-weight:600;color:var(--forest);">${leg ? leg.title : "Camarines Norte"}</div><div class="legend-nodata"><span class="nodata-swatch" style="background:#E5AD28;"></span>Selected</div>`;
  } else {
    el.innerHTML = `<div style="font-weight:600;color:var(--forest);">${leg.title}</div><div class="legend-bar" style="background:linear-gradient(to right,${leg.low_color},${leg.high_color});"></div><div class="legend-scale"><span>${Number(leg.min).toFixed(2)}</span><span>${Number(leg.max).toFixed(2)}</span></div><div class="legend-nodata"><span class="nodata-swatch"></span>No data available</div>`;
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
  document.getElementById("map-muni-select").value = muniId;
  applyMapStates();

  const year = encodeURIComponent(document.getElementById("map-year").value);
  const r = await fetch(`/api/map/municipality/${muniId}?year=${year}`);
  const d = await r.json();

  document.getElementById("muni-title").textContent = d.name;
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
    html += `<div class="grid-2" style="margin-bottom:0.6rem;">` +
      metricHTML("Average Price", d.price.mean.toFixed(2), `Median: ${d.price.median.toFixed(2)}`) +
      metricHTML("Observed Range", `${d.price.min.toFixed(2)} – ${d.price.max.toFixed(2)}`, `n = ${d.price.count} records`) +
      `</div>`;
  }
  html += `<div class="muted">Source: <strong>${d.source_file}</strong> · Period: <strong>${d.observation_period}</strong></div>`;
  if (d.missing_years && d.missing_years.length) {
    html += `<div class="muted">Missing years (blank): ${d.missing_years.join(", ")}</div>`;
  }
  document.getElementById("muni-body").innerHTML = html;

  if (d.annual_prices && d.annual_prices.years.length >= 2) {
    document.getElementById("muni-trend-wrap").classList.remove("hidden");
    const tl = baseLayout(`${d.name} — Annual Price Trend`, "Year", "Price", 215, false, false, false);
    tl.xaxis.dtick = 1;
    Plotly.newPlot("chart-muni-trend", [{
      type: "scatter", mode: "lines+markers", connectgaps: false,
      x: d.annual_prices.years, y: d.annual_prices.prices,
      line: { color: COLORS.forest, width: 2 }, marker: { color: COLORS.gold, size: 6 },
    }], tl, PLOT_CFG);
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
