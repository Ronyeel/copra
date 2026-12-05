/* Copra Risk Analytics — Global Chart & Data Visualization System
 * Unified statistical research styling, reusable layout/axis helpers,
 * WebGL dense scatter + 2D density views, and modal inspection.
 */

(function (global) {
  "use strict";

  // ------------------------------------------------------------------
  // 1. Global Visual Identity Palette & Typography
  // ------------------------------------------------------------------
  const CHART_THEME = {
    primary: "#245B35",
    darkGreen: "#174526",
    positive: "#4F8060",
    lightGreenFill: "rgba(79, 128, 96, 0.20)",
    meanOrange: "#D97724",
    negative: "#C56B62",
    gold: "#D6A83C",
    goldText: "#8F6610",
    text: "#2B302C",
    muted: "#5A605B",
    grid: "#ECE9E2",
    border: "#CFCBC0",
    bg: "#FFFFFF",
    fontFamily: '"Inter", system-ui, -apple-system, "Segoe UI", sans-serif',
  };

  const PLOT_CONFIG = {
    responsive: true,
    displaylogo: false,
    modeBarButtonsToRemove: [
      "select2d",
      "lasso2d",
      "hoverClosestCartesian",
      "hoverCompareCartesian",
      "toggleSpikelines",
    ],
    toImageButtonOptions: {
      format: "png",
      width: 760,
      height: 470,
      scale: 3,
      filename: "copra_risk_chart",
    },
  };

  // Track last rendered spec per divId for instant full-screen modal inspection
  const CHART_REGISTRY = new Map();

  // ------------------------------------------------------------------
  // 2. Formatting Helpers
  // ------------------------------------------------------------------
  function fmtPHP(v, dec = 2) {
    if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
    const sign = v < 0 ? "-" : "";
    return `${sign}₱${Math.abs(v).toLocaleString("en-PH", {
      minimumFractionDigits: dec,
      maximumFractionDigits: dec,
    })}`;
  }

  function fmtPct(p, dec = 2) {
    if (p === null || p === undefined || Number.isNaN(p)) return "N/A";
    return `${(p * 100).toFixed(dec)}%`;
  }

  function fmtNum(v, dec = 1) {
    if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
    return Number(v).toLocaleString("en-PH", {
      minimumFractionDigits: dec,
      maximumFractionDigits: dec,
    });
  }

  // ------------------------------------------------------------------
  // 3. Reusable Chart Styling & Axis Helpers
  // ------------------------------------------------------------------
  function applyChartTheme(layout) {
    layout.font = Object.assign(
      {
        family: CHART_THEME.fontFamily,
        size: 11.5,
        color: CHART_THEME.text,
      },
      layout.font || {}
    );
    layout.paper_bgcolor = CHART_THEME.bg;
    layout.plot_bgcolor = CHART_THEME.bg;
    layout.hoverlabel = Object.assign(
      {
        bgcolor: "#FFFFFF",
        bordercolor: CHART_THEME.primary,
        font: {
          family: CHART_THEME.fontFamily,
          size: 11.5,
          color: CHART_THEME.text,
        },
        align: "left",
      },
      layout.hoverlabel || {}
    );
    layout.transition = { duration: 0 };
    return layout;
  }

  function formatPhpAxis(axis = {}, decimals = 0) {
    return Object.assign({}, axis, {
      tickprefix: "₱",
      tickformat: decimals > 0 ? `,.${decimals}f` : ",.0f",
      separatethousands: true,
    });
  }

  function formatPercentageAxis(axis = {}, range = [0, 102]) {
    return Object.assign({}, axis, {
      ticksuffix: "%",
      range,
    });
  }

  function formatYieldAxis(axis = {}, decimals = 0) {
    return Object.assign({}, axis, {
      ticksuffix: " kg",
      tickformat: decimals > 0 ? `,.${decimals}f` : ",.0f",
    });
  }

  function configureHoverTemplate(lines) {
    return lines.join("<br>") + "<extra></extra>";
  }

  function configureChartLayout({
    title = "",
    subtitle = "",
    xTitle = "",
    yTitle = "",
    height = 360,
    xFormat = null,
    yFormat = null,
    showLegend = true,
    showXGrid = false,
    showYGrid = true,
    margin = null,
  } = {}) {
    const fullTitle = subtitle
      ? `${title}<br><sup style="color:${CHART_THEME.muted};font-weight:400;">${subtitle}</sup>`
      : title;

    let xaxis = {
      title: { text: xTitle, standoff: 10, font: { size: 12, color: CHART_THEME.text, weight: 600 } },
      automargin: true,
      showgrid: showXGrid,
      gridcolor: CHART_THEME.grid,
      gridwidth: 1,
      showline: true,
      linecolor: CHART_THEME.border,
      linewidth: 1,
      zeroline: false,
      tickfont: { color: CHART_THEME.text, size: 11.5, weight: 500 },
    };

    let yaxis = {
      title: { text: yTitle, standoff: 12, font: { size: 12, color: CHART_THEME.text, weight: 600 } },
      automargin: true,
      showgrid: showYGrid,
      gridcolor: CHART_THEME.grid,
      gridwidth: 1,
      showline: true,
      linecolor: CHART_THEME.border,
      linewidth: 1,
      zeroline: false,
      tickfont: { color: CHART_THEME.text, size: 11.5, weight: 500 },
    };

    if (xFormat === "php") xaxis = formatPhpAxis(xaxis, 0);
    else if (xFormat === "php2") xaxis = formatPhpAxis(xaxis, 2);
    else if (xFormat === "pct") xaxis = formatPercentageAxis(xaxis, undefined);
    else if (xFormat === "kg") xaxis = formatYieldAxis(xaxis, 0);

    if (yFormat === "php") yaxis = formatPhpAxis(yaxis, 0);
    else if (yFormat === "php2") yaxis = formatPhpAxis(yaxis, 2);
    else if (yFormat === "pct") yaxis = formatPercentageAxis(yaxis, undefined);
    else if (yFormat === "kg") yaxis = formatYieldAxis(yaxis, 0);

    const topMargin = showLegend
      ? subtitle
        ? 86
        : 72
      : subtitle
      ? 64
      : 48;

    const layout = {
      title: {
        text: fullTitle,
        font: { size: 14, color: CHART_THEME.darkGreen, family: CHART_THEME.fontFamily, weight: 600 },
        x: 0,
        xanchor: "left",
        y: 0.97,
        yanchor: "top",
      },
      xaxis,
      yaxis,
      height,
      autosize: true,
      margin: margin || { l: 74, r: 22, t: topMargin, b: 52 },
      showlegend: showLegend,
      legend: {
        orientation: "h",
        y: 1.04,
        yanchor: "bottom",
        x: 0,
        xanchor: "left",
        font: { size: 11, color: CHART_THEME.text, weight: 500 },
        bgcolor: "rgba(255,255,255,0)",
        itemclick: "toggle",
      },
      shapes: [],
      annotations: [],
    };

    return applyChartTheme(layout);
  }

  function addZeroReferenceLine(layout, orientation = "y", label = "Break-Even (₱0)") {
    layout.shapes = layout.shapes || [];
    layout.annotations = layout.annotations || [];
    if (orientation === "x") {
      layout.shapes.push({
        type: "line",
        x0: 0,
        x1: 0,
        y0: 0,
        y1: 1,
        yref: "paper",
        line: { color: CHART_THEME.text, width: 1.35, dash: "dash" },
      });
      if (label) {
        layout.annotations.push({
          x: 0,
          y: 0.98,
          yref: "paper",
          text: label,
          showarrow: false,
          xanchor: "left",
          xshift: 5,
          bgcolor: "rgba(255,255,255,0.9)",
          font: { size: 10, color: CHART_THEME.text },
        });
      }
    } else {
      layout.shapes.push({
        type: "line",
        x0: 0,
        x1: 1,
        xref: "paper",
        y0: 0,
        y1: 0,
        line: { color: CHART_THEME.text, width: 1.35, dash: "dash" },
      });
      if (label) {
        layout.annotations.push({
          x: 0.99,
          xref: "paper",
          y: 0,
          yref: "y",
          text: label,
          showarrow: false,
          xanchor: "right",
          yanchor: "bottom",
          yshift: 4,
          bgcolor: "rgba(255,255,255,0.88)",
          font: { size: 10, color: CHART_THEME.text },
        });
      }
    }
    return layout;
  }

  let PLOT_REVISION = 1;

  function plotChart(divId, traces, layout, configOverrides = {}) {
    const el = document.getElementById(divId);
    if (!el) return;
    PLOT_REVISION += 1;
    layout.datarevision = PLOT_REVISION;
    const cfg = Object.assign({}, PLOT_CONFIG, configOverrides);
    CHART_REGISTRY.set(divId, { traces, layout, cfg });
    Plotly.react(divId, traces, layout, cfg);
  }

  // ------------------------------------------------------------------
  // 4. Full-Screen Chart Inspection Modal
  // ------------------------------------------------------------------
  function openChartModal(divId) {
    const spec = CHART_REGISTRY.get(divId);
    if (!spec) return;
    const modal = document.getElementById("chart-modal");
    const target = document.getElementById("chart-modal-plot");
    if (!modal || !target) return;
    modal.classList.remove("hidden");
    const expandedLayout = Object.assign({}, spec.layout, {
      height: Math.max(480, Math.min(680, window.innerHeight - 140)),
      autosize: true,
    });
    setTimeout(() => {
      Plotly.newPlot(target, spec.traces, expandedLayout, spec.cfg);
    }, 20);
  }

  function closeChartModal() {
    const modal = document.getElementById("chart-modal");
    const target = document.getElementById("chart-modal-plot");
    if (modal) modal.classList.add("hidden");
    if (target && target.data) Plotly.purge(target);
  }

  // ------------------------------------------------------------------
  // 5. Individual Standardized Chart Renderers
  // ------------------------------------------------------------------

  /** A. Net Income Probability Distribution (Publication-Ready Histogram + KDE + Zero-Overlap Reference Lines) */
  function renderNetIncomeDistribution(divId, data, height = 395) {
    const h = data.charts.histogram;
    const s = data.stats;
    const lossX = [], lossY = [], posX = [], posY = [];
    h.centers.forEach((c, i) => {
      if (c < 0) {
        lossX.push(c);
        lossY.push(h.density[i]);
      } else {
        posX.push(c);
        posY.push(h.density[i]);
      }
    });

    const topY = (h.max_density && h.max_density > 0) ? h.max_density * 1.14 : 1;
    const traces = [];

    if (posX.length) {
      traces.push({
        type: "bar",
        x: posX,
        y: posY,
        width: h.width,
        name: `Positive (${fmtPct(s.prob_positive + s.prob_breakeven)})`,
        marker: { color: CHART_THEME.positive, opacity: 0.42, line: { width: 0 } },
        hovertemplate: configureHoverTemplate([
          "Net Income: ₱%{x:,.2f}",
          "Probability Density: %{y:.2e}",
          "Outcome: Positive / Break-Even",
        ]),
      });
    }
    if (lossX.length) {
      traces.push({
        type: "bar",
        x: lossX,
        y: lossY,
        width: h.width,
        name: `Loss (${fmtPct(s.prob_loss)})`,
        marker: { color: CHART_THEME.negative, opacity: 0.56, line: { width: 0 } },
        hovertemplate: configureHoverTemplate([
          "Net Income: ₱%{x:,.2f}",
          "Probability Density: %{y:.2e}",
          "Outcome: Financial Loss (NI < ₱0)",
        ]),
      });
    }
    if (h.kde_x && h.kde_x.length) {
      traces.push({
        type: "scatter",
        mode: "lines",
        x: h.kde_x,
        y: h.kde_y,
        name: "Density (KDE)",
        line: { color: CHART_THEME.darkGreen, width: 2.5, shape: "spline", smoothing: 0.6 },
        hovertemplate: configureHoverTemplate([
          "Net Income: ₱%{x:,.2f}",
          "KDE Density: %{y:.2e}",
        ]),
      });
    }

    // Publication-grade reference lines as legend-linked traces (never overlap on any dataset!)
    const refLines = [
      {
        x: s.mean,
        name: `Mean (${fmtPHP(s.mean, 0)})`,
        line: { color: CHART_THEME.meanOrange, width: 2.1, dash: "solid" },
      },
      {
        x: s.median,
        name: `Median (${fmtPHP(s.median, 0)})`,
        line: { color: CHART_THEME.primary, width: 1.8, dash: "dot" },
      },
      {
        x: s.p05,
        name: `5% VaR (${fmtPHP(s.p05, 0)})`,
        line: { color: CHART_THEME.negative, width: 1.5, dash: "dashdot" },
      },
      {
        x: 0,
        name: "Break-Even (₱0)",
        line: { color: CHART_THEME.text, width: 1.4, dash: "dash" },
      },
    ];

    refLines.forEach((rl) => {
      if (rl.x === null || rl.x === undefined || Number.isNaN(rl.x)) return;
      traces.push({
        type: "scatter",
        mode: "lines",
        x: [rl.x, rl.x],
        y: [0, topY],
        name: rl.name,
        line: rl.line,
        hovertemplate: `${rl.name}<extra></extra>`,
      });
    });

    const layout = configureChartLayout({
      title: "Net Income Probability Distribution",
      xTitle: "Net Income (PHP / Cycle)",
      yTitle: "Probability Density",
      height,
      xFormat: "php",
      showLegend: true,
      showXGrid: true,
      showYGrid: true,
      margin: { l: 74, r: 22, t: 92, b: 54 },
    });
    layout.bargap = 0.04;
    layout.yaxis.tickformat = ".1e";
    layout.yaxis.nticks = 5;
    layout.yaxis.range = [0, topY];
    layout.legend = {
      orientation: "h",
      y: 1.04,
      yanchor: "bottom",
      x: 0,
      xanchor: "left",
      font: { size: 11, weight: 500, color: CHART_THEME.text },
      bgcolor: "rgba(255,255,255,0)",
      tracegroupgap: 6,
    };

    plotChart(divId, traces, layout);
  }

  /** Running Mean Trace (Dark Green Line + Subtle Light-Green 95% CI Band) */
  function renderRunningMeanTrace(divId, data, height = 395) {
    const rm = data.charts.running_mean;
    const custom = rm.x.map((_, i) => [rm.lower[i], rm.upper[i]]);
    const traces = [
      {
        type: "scatter",
        mode: "lines",
        fill: "toself",
        fillcolor: CHART_THEME.lightGreenFill,
        line: { color: "transparent" },
        hoverinfo: "skip",
        name: "95% Confidence Interval",
        x: [...rm.x, ...rm.x.slice().reverse()],
        y: [...rm.upper, ...rm.lower.slice().reverse()],
      },
      {
        type: "scatter",
        mode: "lines",
        x: rm.x,
        y: rm.mean,
        customdata: custom,
        name: "Running Mean",
        line: { color: CHART_THEME.darkGreen, width: 2.3 },
        hovertemplate: configureHoverTemplate([
          "Iterations (N): %{x:,}",
          "Running Mean: ₱%{y:,.2f}",
          "95% CI: ₱%{customdata[0]:,.2f} to ₱%{customdata[1]:,.2f}",
        ]),
      },
    ];
    const layout = configureChartLayout({
      title: "Monte Carlo Running Mean Trace",
      xTitle: "Iterations (N)",
      yTitle: "Mean Net Income (PHP)",
      height,
      yFormat: "php",
      showLegend: true,
      showXGrid: true,
      showYGrid: true,
      margin: { l: 78, r: 22, t: 78, b: 54 },
    });
    layout.xaxis.tickformat = ",";
    layout.yaxis.nticks = 6;
    layout.legend = {
      orientation: "h",
      y: 1.04,
      yanchor: "bottom",
      x: 0,
      xanchor: "left",
      font: { size: 11, weight: 500, color: CHART_THEME.text },
      bgcolor: "rgba(255,255,255,0)",
    };
    plotChart(divId, traces, layout);
  }

  /** B. Cumulative Distribution Function (Empirical CDF) */
  function renderCdfChart(divId, data, height = 345) {
    const cdf = data.charts.cdf;
    const s = data.stats;

    const traces = [
      {
        type: "scatter",
        mode: "lines",
        x: cdf.x,
        y: cdf.y,
        name: "Empirical CDF",
        fill: "tozeroy",
        fillcolor: "rgba(36, 91, 53, 0.07)",
        line: { color: CHART_THEME.primary, width: 2.2 },
        hovertemplate: configureHoverTemplate([
          "Net Income: ₱%{x:,.2f}",
          "Cumulative Probability: %{y:.2f}%",
        ]),
      },
      {
        type: "scatter",
        mode: "markers",
        x: [s.p05, s.median, s.p95],
        y: [5, 50, 95],
        customdata: ["5th Percentile", "Median (50th)", "95th Percentile"],
        name: "Key Percentiles (P5 / P50 / P95)",
        marker: { color: CHART_THEME.gold, size: 7.5, line: { color: CHART_THEME.darkGreen, width: 1 } },
        hovertemplate: configureHoverTemplate([
          "%{customdata}",
          "Net Income: ₱%{x:,.2f}",
          "Cumulative Probability: %{y:.0f}%",
        ]),
      },
      {
        type: "scatter",
        mode: "markers+text",
        x: [0],
        y: [s.prob_loss * 100],
        name: `Loss Probability (${fmtPct(s.prob_loss)})`,
        marker: { color: CHART_THEME.negative, size: 8.5, line: { color: "#FFFFFF", width: 1.2 } },
        text: [`  P(NI < 0) = ${fmtPct(s.prob_loss)}`],
        textposition: "middle right",
        textfont: { size: 11, weight: 600, color: CHART_THEME.negative },
        hovertemplate: configureHoverTemplate([
          "Break-Even Threshold: ₱0.00",
          "Probability of Loss: %{y:.2f}%",
        ]),
      },
    ];

    const layout = configureChartLayout({
      title: "Empirical Cumulative Distribution Function (CDF)",
      xTitle: "Net Income (PHP / cycle)",
      yTitle: "Cumulative Probability (%)",
      height,
      xFormat: "php",
      yFormat: "pct",
      showLegend: true,
    });
    layout.yaxis.range = [0, 104];
    layout.yaxis.dtick = 20;
    addZeroReferenceLine(layout, "x", null);

    const el = document.getElementById(divId);
    if (!el) return;
    PLOT_REVISION += 1;
    layout.datarevision = PLOT_REVISION;
    const cfg = Object.assign({}, PLOT_CONFIG);
    CHART_REGISTRY.set(divId, { traces, layout, cfg });
    Plotly.newPlot(divId, traces, layout, cfg);
  }

  /** Risk Quantiles Bar Chart */
  function renderRiskQuantiles(divId, data, height = 345) {
    const q = data.charts.quantiles;
    const qColors = q.values.map((v, i) =>
      v < 0 ? CHART_THEME.negative : q.labels[i] === "Median" ? CHART_THEME.gold : CHART_THEME.positive
    );
    const minV = Math.min(...q.values, 0);
    const maxV = Math.max(...q.values, 0);
    const pad = Math.max((maxV - minV) * 0.16, 500);

    const traces = [
      {
        type: "bar",
        x: q.labels,
        y: q.values,
        marker: { color: qColors, line: { width: 0 } },
        text: q.values.map((v) => fmtPHP(v, 0)),
        textposition: "outside",
        textfont: { size: 10.5, weight: 600, color: CHART_THEME.text },
        cliponaxis: false,
        hovertemplate: configureHoverTemplate([
          "Risk Quantile: %{x}",
          "Net Income: ₱%{y:,.2f}",
        ]),
      },
    ];

    const layout = configureChartLayout({
      title: "Net Income Risk Quantiles",
      xTitle: "Percentile / Tail Measure",
      yTitle: "Net Income (PHP / cycle)",
      height,
      yFormat: "php",
      showLegend: false,
    });
    layout.yaxis.range = [minV < 0 ? minV - pad : 0, maxV + pad];
    addZeroReferenceLine(layout, "y", null);

    const el = document.getElementById(divId);
    if (!el) return;
    PLOT_REVISION += 1;
    layout.datarevision = PLOT_REVISION;
    const cfg = Object.assign({}, PLOT_CONFIG);
    CHART_REGISTRY.set(divId, { traces, layout, cfg });
    Plotly.newPlot(divId, traces, layout, cfg);
  }

  /** C, D, E. Input Distributions (Yield, Farmgate Price, Production Cost) */
  function renderInputDistribution(divId, kind, data, height = 290) {
    const d = data.charts.inputs[kind];
    const costMode = data.config && data.config.cost_mode === "total" ? "total" : "itemized";

    const meta = {
      yield: {
        title: "Copra Yield Distribution",
        subtitle: `Mean: ${fmtNum(d.mean, 1)} kg · Median: ${fmtNum(d.median, 1)} kg`,
        xTitle: "Marketable Copra Yield (kg / cycle)",
        xFormat: "kg",
        color: CHART_THEME.positive,
        hoverVal: "Copra Yield: %{x:,.1f} kg",
      },
      price: {
        title: "Farmgate Price Distribution",
        subtitle: `Mean: ${fmtPHP(d.mean, 2)}/kg · Median: ${fmtPHP(d.median, 2)}/kg`,
        xTitle: "Farmgate Selling Price (PHP / kg)",
        xFormat: "php2",
        color: CHART_THEME.primary,
        hoverVal: "Farmgate Price: ₱%{x:,.2f} / kg",
      },
      cost: {
        title: costMode === "itemized" ? "Total Production Cost (Sum of Components)" : "Total Production Cost Distribution",
        subtitle: `Mean: ${fmtPHP(d.mean, 0)} · Median: ${fmtPHP(d.median, 0)}${costMode === "itemized" ? " (L+H+D+T+O)" : ""}`,
        xTitle: "Total Production Cost (PHP / cycle)",
        xFormat: "php",
        color: "#6B746C",
        hoverVal: "Total Production Cost: ₱%{x:,.2f}",
      },
    }[kind];

    const hasKde = d.kde_x && d.kde_x.length > 0;
    const traces = [
      {
        type: "bar",
        x: d.x,
        y: hasKde ? d.density : d.counts,
        customdata: d.counts,
        width: d.width,
        name: "Simulated Histogram",
        marker: { color: meta.color, opacity: hasKde ? 0.36 : 0.72, line: { width: 0 } },
        hovertemplate: configureHoverTemplate([
          meta.hoverVal,
          "Simulated Cycles: %{customdata:,}",
        ]),
      },
    ];

    if (hasKde) {
      traces.push({
        type: "scatter",
        mode: "lines",
        x: d.kde_x,
        y: d.kde_y,
        name: "Gaussian KDE",
        line: { color: CHART_THEME.darkGreen, width: 2.1, shape: "spline", smoothing: 0.6 },
        hovertemplate: configureHoverTemplate([meta.hoverVal, "KDE Density: %{y:.2e}"]),
      });
    }

    const layout = configureChartLayout({
      title: meta.title,
      subtitle: meta.subtitle,
      xTitle: meta.xTitle,
      yTitle: hasKde ? "Probability Density" : "Simulated Cycles",
      height,
      xFormat: meta.xFormat,
      showLegend: false,
      margin: { l: 64, r: 16, t: 62, b: 48 },
    });
    layout.bargap = 0.04;
    if (hasKde) {
      layout.yaxis.tickformat = ".2g";
      layout.yaxis.nticks = 4;
    }

    layout.shapes.push({
      type: "line",
      x0: d.mean,
      x1: d.mean,
      y0: 0,
      y1: 1,
      yref: "paper",
      line: { color: CHART_THEME.gold, width: 1.7, dash: "solid" },
    });

    const el = document.getElementById(divId);
    if (!el) return;
    PLOT_REVISION += 1;
    layout.datarevision = PLOT_REVISION;
    const cfg = Object.assign({}, PLOT_CONFIG);
    CHART_REGISTRY.set(divId, { traces, layout, cfg });
    Plotly.newPlot(divId, traces, layout, cfg);
  }

  /** 3. Gross Revenue vs. Net Income (WebGL Scatter + Optional 2D Density View) */
  function renderGrossRevenueVsNetIncome(divId, data, viewMode = "scatter", showTrend = true, height = 400) {
    const sc = data.charts.scatter;
    const totalN = sc.total_n || sc.gr.length;
    const dispN = sc.displayed_n || sc.gr.length;

    const grSpan = Math.max((sc.gr_max || 1) - (sc.gr_min || 0), 1);
    const niSpan = Math.max((sc.ni_max || 1) - (sc.ni_min || 0), 1);
    const xRange = [Math.max(0, sc.gr_min - 0.03 * grSpan), sc.gr_max + 0.03 * grSpan];
    const yRange = [Math.min(sc.ni_min, 0) - 0.05 * niSpan, sc.ni_max + 0.05 * niSpan];

    const traces = [];
    let subtitle = "";

    if (viewMode === "density" && sc.density2d) {
      subtitle = `2D Density Aggregation (All ${totalN.toLocaleString()} Simulated Cycles — Display Technique)`;
      // Mask zero cells as null so empty background remains pure white
      const zMasked = sc.density2d.z.map((row) => row.map((v) => (v > 0 ? v : null)));
      traces.push({
        type: "heatmap",
        x: sc.density2d.x,
        y: sc.density2d.y,
        z: zMasked,
        colorscale: [
          [0.0, "#EDF3EE"],
          [0.25, "#A8C6B1"],
          [0.55, "#4F8060"],
          [0.82, "#245B35"],
          [1.0, "#174526"],
        ],
        colorbar: {
          title: { text: "Cycles", font: { size: 11, weight: 600, color: CHART_THEME.text } },
          thickness: 12,
          len: 0.78,
          tickfont: { size: 10.5, weight: 500, color: CHART_THEME.text },
        },
        hoverongaps: false,
        name: "Cycle Density",
        hovertemplate: configureHoverTemplate([
          "Gross Revenue (bin): ₱%{x:,.0f}",
          "Net Income (bin): ₱%{y:,.0f}",
          "Simulated Cycles in Bin: %{z:,}",
        ]),
      });
    } else {
      subtitle =
        dispN < totalN
          ? `Individual Observations (${dispN.toLocaleString()} of ${totalN.toLocaleString()} cycles shown; all loss cycles preserved)`
          : `All ${totalN.toLocaleString()} Simulated Observations (WebGL Accelerated)`;

      const posX = [], posY = [], posC = [];
      const negX = [], negY = [], negC = [];
      const costs = sc.cost || [];
      for (let i = 0; i < sc.gr.length; i++) {
        if (sc.ni[i] < 0) {
          negX.push(sc.gr[i]);
          negY.push(sc.ni[i]);
          negC.push(costs[i] !== undefined ? costs[i] : sc.gr[i] - sc.ni[i]);
        } else {
          posX.push(sc.gr[i]);
          posY.push(sc.ni[i]);
          posC.push(costs[i] !== undefined ? costs[i] : sc.gr[i] - sc.ni[i]);
        }
      }

      const ptSize = dispN >= 15000 ? 2.8 : dispN >= 6000 ? 3.4 : 4.2;
      const ptOpacity = dispN >= 15000 ? 0.34 : dispN >= 6000 ? 0.42 : 0.52;

      if (posX.length) {
        traces.push({
          type: "scattergl",
          mode: "markers",
          x: posX,
          y: posY,
          customdata: posC,
          name: `Positive / Break-Even (${posX.length.toLocaleString()})`,
          marker: {
            color: CHART_THEME.primary,
            size: ptSize,
            opacity: ptOpacity,
            line: { width: 0 },
          },
          hovertemplate: configureHoverTemplate([
            "Gross Revenue: ₱%{x:,.2f}",
            "Production Cost: ₱%{customdata:,.2f}",
            "Net Income: ₱%{y:,.2f}",
          ]),
        });
      }

      if (negX.length) {
        traces.push({
          type: "scattergl",
          mode: "markers",
          x: negX,
          y: negY,
          customdata: negC,
          name: `Financial Loss (${negX.length.toLocaleString()})`,
          marker: {
            color: CHART_THEME.negative,
            size: Math.min(ptSize + 0.8, 4.8),
            opacity: Math.min(ptOpacity + 0.25, 0.78),
            line: { width: 0 },
          },
          hovertemplate: configureHoverTemplate([
            "Gross Revenue: ₱%{x:,.2f}",
            "Production Cost: ₱%{customdata:,.2f}",
            "Net Income: ₱%{y:,.2f}",
          ]),
        });
      }
    }

    // Optional descriptive linear reference line (computed over ALL N cycles)
    if (showTrend && sc.ols) {
      traces.push({
        type: "scatter",
        mode: "lines",
        x: [sc.ols.x0, sc.ols.x1],
        y: [sc.ols.y0, sc.ols.y1],
        name: `Linear Reference (r = ${sc.ols.r.toFixed(2)}, Descriptive)`,
        line: { color: CHART_THEME.gold, width: 2, dash: "solid" },
        hovertemplate: configureHoverTemplate([
          "Descriptive Linear Reference (Non-Causal)",
          "Gross Revenue: ₱%{x:,.2f}",
          "Reference Net Income: ₱%{y:,.2f}",
        ]),
      });
    }

    const layout = configureChartLayout({
      title: "Gross Revenue vs. Net Income",
      subtitle,
      xTitle: "Gross Revenue (PHP)",
      yTitle: "Net Income (PHP)",
      height,
      xFormat: "php",
      yFormat: "php",
      showLegend: true,
      showXGrid: true,
      showYGrid: true,
    });
    layout.xaxis.range = xRange;
    layout.yaxis.range = yRange;
    addZeroReferenceLine(layout, "y", "Break-Even (₱0 Net Income)");

    const el = document.getElementById(divId);
    if (!el) return;
    PLOT_REVISION += 1;
    layout.datarevision = PLOT_REVISION;
    const cfg = Object.assign({}, PLOT_CONFIG);
    CHART_REGISTRY.set(divId, { traces, layout, cfg });
    Plotly.newPlot(divId, traces, layout, cfg);
  }

  /** F. Scenario Comparison Charts */
  function _scenarioColor(name) {
    const low = String(name || "").toLowerCase();
    if (low.includes("base")) return CHART_THEME.primary;
    if (low.includes("favor") || low.includes("high") || low.includes("best") || low.includes("optim")) return CHART_THEME.positive;
    if (low.includes("drop") || low.includes("shock") || low.includes("unfavor") || low.includes("adverse") || low.includes("low") || low.includes("surge")) {
      return CHART_THEME.negative;
    }
    return CHART_THEME.gold;
  }

  function renderScenarioComparison(meanDivId, lossDivId, rows) {
    const names = rows.map((r) => r.Scenario);
    const means = rows.map((r) => r["Mean Net Income"]);
    const medians = rows.map((r) => r["Median Net Income"]);
    const p05s = rows.map((r) => r["5th Percentile"]);
    const losses = rows.map((r) => r["Probability of Financial Loss"] * 100);
    const scenColors = names.map(_scenarioColor);

    const meanTraces = [
      {
        type: "bar",
        name: "Mean Net Income",
        x: names,
        y: means,
        marker: { color: scenColors, opacity: 0.92 },
        hovertemplate: configureHoverTemplate([
          "Scenario: %{x}",
          "Mean Net Income: ₱%{y:,.2f}",
        ]),
      },
      {
        type: "bar",
        name: "Median Net Income",
        x: names,
        y: medians,
        marker: { color: CHART_THEME.gold, opacity: 0.78 },
        hovertemplate: configureHoverTemplate([
          "Scenario: %{x}",
          "Median Net Income: ₱%{y:,.2f}",
        ]),
      },
      {
        type: "scatter",
        mode: "lines+markers",
        name: "5th Percentile (Downside)",
        x: names,
        y: p05s,
        line: { color: CHART_THEME.negative, width: 2, dash: "dot" },
        marker: { color: CHART_THEME.negative, size: 6.5 },
        hovertemplate: configureHoverTemplate([
          "Scenario: %{x}",
          "5th Percentile: ₱%{y:,.2f}",
        ]),
      },
    ];

    const meanLayout = configureChartLayout({
      title: "Scenario Net Income Comparison",
      xTitle: "Production & Market Scenario",
      yTitle: "Net Income (PHP / cycle)",
      height: 365,
      yFormat: "php",
      showLegend: true,
      margin: { l: 74, r: 20, t: 74, b: 84 },
    });
    meanLayout.barmode = "group";
    meanLayout.xaxis.tickangle = -18;
    addZeroReferenceLine(meanLayout, "y", null);
    plotChart(meanDivId, meanTraces, meanLayout);

    const maxLoss = Math.max(...losses, 5);
    const lossTraces = [
      {
        type: "bar",
        x: names,
        y: losses,
        marker: { color: losses.map((v) => (v > 10 ? CHART_THEME.negative : v > 2 ? CHART_THEME.gold : CHART_THEME.positive)) },
        text: losses.map((v) => `${v.toFixed(1)}%`),
        textposition: "outside",
        textfont: { size: 11, weight: 600, color: CHART_THEME.text },
        cliponaxis: false,
        hovertemplate: configureHoverTemplate([
          "Scenario: %{x}",
          "Probability of Loss: %{y:.2f}%",
        ]),
      },
    ];

    const lossLayout = configureChartLayout({
      title: "Financial Loss Probability by Scenario",
      xTitle: "Production & Market Scenario",
      yTitle: "Probability of Loss (%)",
      height: 365,
      yFormat: "pct",
      showLegend: false,
      margin: { l: 64, r: 20, t: 54, b: 84 },
    });
    lossLayout.yaxis.range = [0, Math.min(108, maxLoss * 1.22)];
    lossLayout.xaxis.tickangle = -18;
    plotChart(lossDivId, lossTraces, lossLayout);
  }

  /** G. Sensitivity Tornado Chart & Combined Yield × Price Heatmap */
  function renderSensitivityCharts(tornadoDivId, heatmapDivId, data, swingPct) {
    // Sort ascending by total swing so largest impact variable appears at TOP of horizontal bar chart
    const tor = data.tornado
      .slice()
      .sort((a, b) => {
        const spanA = Math.abs(a["High Delta"] - a["Low Delta"]);
        const spanB = Math.abs(b["High Delta"] - b["Low Delta"]);
        return spanA - spanB;
      });

    const yLabels = tor.map((r) => r["Input Variable"]);
    const lowD = tor.map((r) => r["Low Delta"]);
    const highD = tor.map((r) => r["High Delta"]);

    // Separate strictly into negative-impact vs positive-impact directions for clarity
    const negX = tor.map((r) => Math.min(r["Low Delta"], r["High Delta"], 0));
    const posX = tor.map((r) => Math.max(r["Low Delta"], r["High Delta"], 0));
    const negTag = tor.map((r) => (r["Low Delta"] <= r["High Delta"] ? `-${swingPct}% input` : `+${swingPct}% input`));
    const posTag = tor.map((r) => (r["High Delta"] >= r["Low Delta"] ? `+${swingPct}% input` : `-${swingPct}% input`));

    const maxAbs = Math.max(...lowD.map(Math.abs), ...highD.map(Math.abs), 1000);

    const torTraces = [
      {
        type: "bar",
        orientation: "h",
        name: "Unfavorable Impact (Income Decrease)",
        y: yLabels,
        x: negX,
        customdata: negTag,
        marker: { color: CHART_THEME.negative, opacity: 0.9 },
        text: negX.map((v) => (v < -1 ? fmtPHP(v, 0) : "")),
        textposition: "outside",
        textfont: { size: 10.5, weight: 600, color: CHART_THEME.negative },
        cliponaxis: false,
        hovertemplate: configureHoverTemplate([
          "Input Variable: %{y}",
          "Condition: %{customdata}",
          "Change vs. Baseline: ₱%{x:,.2f}",
        ]),
      },
      {
        type: "bar",
        orientation: "h",
        name: "Favorable Impact (Income Increase)",
        y: yLabels,
        x: posX,
        customdata: posTag,
        marker: { color: CHART_THEME.positive, opacity: 0.9 },
        text: posX.map((v) => (v > 1 ? `+${fmtPHP(v, 0)}` : "")),
        textposition: "outside",
        textfont: { size: 10.5, weight: 600, color: CHART_THEME.primary },
        cliponaxis: false,
        hovertemplate: configureHoverTemplate([
          "Input Variable: %{y}",
          "Condition: %{customdata}",
          "Change vs. Baseline: +₱%{x:,.2f}",
        ]),
      },
    ];

    const torLayout = configureChartLayout({
      title: `Sensitivity Tornado Chart (±${swingPct}% Input Swing)`,
      xTitle: "Change in Mean Net Income vs. Baseline (PHP)",
      yTitle: "",
      height: 360,
      xFormat: "php",
      showLegend: true,
      showXGrid: true,
      showYGrid: false,
      margin: { l: 155, r: 44, t: 74, b: 52 },
    });
    torLayout.barmode = "overlay";
    torLayout.xaxis.range = [-maxAbs * 1.28, maxAbs * 1.28];
    addZeroReferenceLine(torLayout, "x", null);
    plotChart(tornadoDivId, torTraces, torLayout);

    // Combined Yield x Price Heatmap
    const hm = data.heatmap;
    const hmTraces = [
      {
        type: "heatmap",
        x: hm.x,
        y: hm.y,
        z: hm.z_mean,
        customdata: hm.z_loss,
        zmid: 0,
        colorscale: [
          [0, CHART_THEME.negative],
          [0.5, "#FBF8F1"],
          [1, CHART_THEME.positive],
        ],
        text: hm.z_mean.map((row) => row.map((v) => fmtPHP(v, 0))),
        texttemplate: "%{text}",
        textfont: { size: 11, weight: 600, color: CHART_THEME.text },
        showscale: false,
        hovertemplate: configureHoverTemplate([
          "Farmgate Price: %{x}",
          "Copra Yield: %{y}",
          "Mean Net Income: ₱%{z:,.2f}",
          "Probability of Loss: %{customdata:.2f}%",
        ]),
      },
    ];

    const hmLayout = configureChartLayout({
      title: "Combined Yield × Price Mean Net Income",
      xTitle: "Farmgate Price Stress Level",
      yTitle: "Copra Yield Stress Level",
      height: 360,
      showLegend: false,
      showXGrid: false,
      showYGrid: false,
      margin: { l: 92, r: 20, t: 54, b: 62 },
    });
    plotChart(heatmapDivId, hmTraces, hmLayout);
  }

  /** H. Convergence Analysis Charts (Mean Stability + Tolerance Band, MCSE Decay) */
  function renderConvergenceCharts(meanDivId, mcseDivId, data) {
    const rows = data.table;
    const ns = rows.map((r) => r["Iterations (N)"]);
    const means = rows.map((r) => r["Mean Net Income"]);
    const mcses = rows.map((r) => r["Monte Carlo Standard Error (MCSE)"]);
    const tolPct = Number(data.tolerance_pct || 0.5);
    const finalMean = means[means.length - 1];
    const tolBand = Math.abs(finalMean) * (tolPct / 100.0);

    const meanTraces = [
      {
        type: "scatter",
        mode: "lines",
        x: [ns[0], ns[ns.length - 1], ns[ns.length - 1], ns[0]],
        y: [finalMean + tolBand, finalMean + tolBand, finalMean - tolBand, finalMean - tolBand],
        fill: "toself",
        fillcolor: "rgba(79, 128, 96, 0.14)",
        line: { color: "transparent" },
        hoverinfo: "skip",
        name: `±${tolPct}% Tolerance Band`,
      },
      {
        type: "scatter",
        mode: "lines+markers",
        x: ns,
        y: means,
        customdata: mcses,
        name: "Estimated Mean (±1.96 MCSE)",
        error_y: {
          type: "data",
          array: mcses.map((m) => 1.96 * m),
          visible: true,
          color: CHART_THEME.gold,
          thickness: 1.6,
          width: 4,
        },
        line: { color: CHART_THEME.primary, width: 2.2 },
        marker: { color: CHART_THEME.darkGreen, size: 6.5 },
        hovertemplate: configureHoverTemplate([
          "Iterations (N): %{x:,}",
          "Mean Net Income: ₱%{y:,.2f}",
          "MCSE: ±₱%{customdata:,.2f}",
        ]),
      },
    ];

    const l1 = configureChartLayout({
      title: "Mean Net Income Convergence",
      xTitle: "Simulation Iterations (N, log scale)",
      yTitle: "Mean Net Income (PHP)",
      height: 345,
      yFormat: "php",
      showLegend: true,
    });
    l1.xaxis.type = "log";
    l1.xaxis.tickvals = ns;
    l1.xaxis.ticktext = ns.map((n) => n.toLocaleString());
    plotChart(meanDivId, meanTraces, l1);

    // Theoretical O(1/sqrt(N)) decay anchored to first checkpoint
    const theo = ns.map((n) => mcses[0] * Math.sqrt(ns[0] / n));
    const mcseTraces = [
      {
        type: "scatter",
        mode: "lines+markers",
        x: ns,
        y: mcses,
        name: "Observed MCSE",
        line: { color: CHART_THEME.negative, width: 2.2 },
        marker: { color: CHART_THEME.negative, size: 6.5 },
        hovertemplate: configureHoverTemplate([
          "Iterations (N): %{x:,}",
          "Observed MCSE: ₱%{y:,.2f}",
        ]),
      },
      {
        type: "scatter",
        mode: "lines",
        x: ns,
        y: theo,
        name: "Theoretical 1/√N Reference",
        line: { color: CHART_THEME.gold, width: 1.7, dash: "dash" },
        hovertemplate: configureHoverTemplate([
          "Iterations (N): %{x:,}",
          "Theoretical 1/√N MCSE: ₱%{y:,.2f}",
        ]),
      },
    ];

    const l2 = configureChartLayout({
      title: "Monte Carlo Standard Error (MCSE) Decay",
      xTitle: "Simulation Iterations (N, log scale)",
      yTitle: "Standard Error of Mean (PHP)",
      height: 345,
      yFormat: "php",
      showLegend: true,
    });
    l2.xaxis.type = "log";
    l2.xaxis.tickvals = ns;
    l2.xaxis.ticktext = ns.map((n) => n.toLocaleString());
    plotChart(mcseDivId, mcseTraces, l2);
  }

  /** Municipal Historical Annual Price Trend (3D Map Side Panel) */
  function renderMunicipalPriceTrend(divId, muniName, annualPrices) {
    const valid = annualPrices.prices.filter((v) => v !== null && v !== undefined && !Number.isNaN(v));
    const meanP = valid.length ? valid.reduce((a, b) => a + b, 0) / valid.length : null;

    const traces = [
      {
        type: "scatter",
        mode: "lines+markers",
        connectgaps: false,
        x: annualPrices.years,
        y: annualPrices.prices,
        name: "Observed Annual Price",
        line: { color: CHART_THEME.primary, width: 2.2 },
        marker: { color: CHART_THEME.gold, size: 6.5, line: { color: CHART_THEME.darkGreen, width: 1 } },
        hovertemplate: configureHoverTemplate([
          `Municipality: ${muniName}`,
          "Year: %{x}",
          "Average Price: ₱%{y:,.2f} / kg",
        ]),
      },
    ];

    const layout = configureChartLayout({
      title: `${muniName} — Annual Copra Price Trend`,
      xTitle: "Observation Year",
      yTitle: "Price (PHP / kg)",
      height: 235,
      yFormat: "php2",
      showLegend: false,
      margin: { l: 64, r: 16, t: 44, b: 44 },
    });
    layout.xaxis.dtick = 1;
    if (meanP !== null) {
      layout.shapes.push({
        type: "line",
        x0: 0,
        x1: 1,
        xref: "paper",
        y0: meanP,
        y1: meanP,
        line: { color: CHART_THEME.gold, width: 1.4, dash: "dot" },
      });
    }

    const el = document.getElementById(divId);
    if (!el) return;
    PLOT_REVISION += 1;
    layout.datarevision = PLOT_REVISION;
    const cfg = Object.assign({}, PLOT_CONFIG);
    CHART_REGISTRY.set(divId, { traces, layout, cfg });
    Plotly.newPlot(divId, traces, layout, cfg);
  }

  global.CopraCharts = {
    THEME: CHART_THEME,
    PLOT_CONFIG,
    fmtPHP,
    fmtPct,
    fmtNum,
    applyChartTheme,
    formatPhpAxis,
    formatPercentageAxis,
    formatYieldAxis,
    configureHoverTemplate,
    configureChartLayout,
    addZeroReferenceLine,
    openChartModal,
    closeChartModal,
    renderNetIncomeDistribution,
    renderRunningMeanTrace,
    renderCdfChart,
    renderRiskQuantiles,
    renderInputDistribution,
    renderGrossRevenueVsNetIncome,
    renderScenarioComparison,
    renderSensitivityCharts,
    renderConvergenceCharts,
    renderMunicipalPriceTrend,
  };
})(window);
