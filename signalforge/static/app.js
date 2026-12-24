"use strict";
const $ = (id) => document.getElementById(id);
const state = { datasets: [], runs: [], current: null, detailRequest: 0, busy: false };
const modelNames = { momentum: "Trend momentum", mean_reversion: "Mean reversion", ridge: "Walk-forward ridge" };
const percent = value => value == null || !Number.isFinite(value) ? "N/A" : `${new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Math.abs(value) < .00005 ? 0 : value * 100)}%`;
function formatDate(value) {
  if (!value) return "N/A";
  const date = new Date(value.length === 10 ? `${value}T00:00:00Z` : value);
  return Number.isNaN(date.getTime()) ? "N/A" : new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" }).format(date);
}
const money = value => value == null || !Number.isFinite(value) ? "N/A" : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(value);
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let toastTimer;

function setBusy(busy, message) {
  state.busy = busy;
  $("config-fields").disabled = busy;
  for (const id of ["run-button", "compare-button", "demo-button", "open-import", "library-import", "retry-workspace", "import-submit"]) $(id).disabled = busy;
  for (const button of document.querySelectorAll("[data-run], [data-delete], [data-use]")) button.disabled = busy;
  $("run-form").setAttribute("aria-busy", String(busy));
  if (message) $("workflow-status").textContent = message;
}
function runError(message) {
  $("run-error").textContent = message;
  $("run-error").hidden = !message;
  if (message && !$("view-research").hidden) $("run-error").focus();
}
function workspaceWarning(message) {
  $("connection-message").textContent = message;
  $("connection-error").hidden = false;
}
function validateRun(payload, comparison = false) {
  const c = payload.config;
  const dataset = state.datasets.find(d => d.id === payload.dataset_id);
  if (!dataset) return "Choose a dataset. Load the synthetic demo or import a CSV first.";
  if (!payload.name) return "Enter an experiment name containing at least one non-space character.";
  if (c.max_position_size <= 0 || c.drawdown_warning <= 0 || c.daily_loss_warning <= 0 || c.concentration_warning <= 0 || (c.volatility_target != null && c.volatility_target <= 0)) return "Maximum position, active volatility target and warning thresholds must be greater than 0%. Leave volatility target blank to turn it off.";
  if (c.train_fraction + c.validation_fraction > .9 + 1e-12) return "Development and validation must total at most 90%, leaving at least 10% for the final test.";
  const ridge = comparison || c.strategy === "ridge";
  if (ridge && c.train_window < c.lookback) return "Ridge/comparison training window must be at least the lookback. Expand Ridge training to adjust it.";
  let warmup = c.lookback + (ridge ? c.train_window + 1 : 0);
  if (c.volatility_target != null) warmup = Math.max(warmup, c.volatility_lookback);
  const minimum = Math.max(60, warmup + 21);
  if (dataset.row_count < minimum) return `This ${comparison ? "three-strategy comparison" : "configuration"} needs at least ${minimum} observations; the selected dataset has ${dataset.row_count}. Reduce lookback/training history or choose more data.`;
  return "";
}
function cacheRun(run) {
  const summary = { id: run.id, name: run.name, created_at: run.created_at, dataset_id: run.dataset_id, metrics: run.metrics, config: run.config };
  if (run.research) summary.research = { dataset: run.research.dataset, metrics: run.research.metrics, out_of_sample: { metrics: run.research.out_of_sample.metrics }, comparison_id: run.research.comparison_id };
  state.runs = [summary, ...state.runs.filter(r => r.id !== run.id)].slice(0, 100);
  renderRuns();
}
function cacheDataset(dataset) {
  state.datasets = [dataset, ...state.datasets.filter(d => d.id !== dataset.id)];
  renderDatasets(dataset.id);
}

function toast(message, error = false) {
  $("toast").textContent = message;
  $("toast").classList.toggle("error", error);
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, error ? 9000 : 4500);
}

async function api(path, options = {}) {
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const message = Array.isArray(body.detail) ? body.detail.map(x => `${x.loc.slice(1).join(".")}: ${x.msg}`).join("; ") : body.detail;
    const error = new Error(message || `Request failed (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return response.status === 204 ? null : response.json();
}

function showView(name) {
  document.querySelectorAll(".view").forEach(view => { view.hidden = view.id !== `view-${name}`; });
  document.querySelectorAll(".nav-item").forEach(item => {
    item.classList.toggle("active", item.dataset.view === name);
    if (item.dataset.view === name) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  });
  $("breadcrumb-current").textContent = { research: "Research lab", datasets: "Data library", experiments: "Experiments", methodology: "Methodology" }[name];
  $(`title-${name}`).focus();
}
document.querySelectorAll("[data-view]").forEach(button => button.addEventListener("click", () => showView(button.dataset.view)));

function datasetNote() {
  const data = state.datasets.find(item => item.id === $("dataset").value);
  $("dataset-note").textContent = data ? `${data.row_count.toLocaleString()} observed bars · ${formatDate(data.start)} → ${formatDate(data.end)}` : "Daily adjusted close prices · one asset per dataset";
  $("overview-data").textContent = data ? `Selected data: ${data.name} · ${data.row_count.toLocaleString()} observations · ${formatDate(data.start)} → ${formatDate(data.end)}. Dates are not exchange-calendar validated.` : "No dataset selected. Load the synthetic demo or import a CSV to begin.";
  if (state.current && data?.id !== state.current.dataset_id) markConfigDirty();
}
function markConfigDirty() {
  if (state.current) $("result-context").textContent = `Configuration edited. Results still show saved “${state.current.name}” on ${state.current.dataset.name}. Run a backtest to calculate the new configuration.`;
}

function renderDatasets(selected) {
  const prior = selected || $("dataset").value;
  $("dataset").replaceChildren();
  if (!state.datasets.length) $("dataset").add(new Option("Load demo or import a CSV", ""));
  for (const item of state.datasets) $("dataset").add(new Option(item.name, item.id));
  if (state.datasets.some(item => item.id === prior)) $("dataset").value = prior;
  $("data-count").textContent = state.datasets.length;
  datasetNote();
  $("dataset-library").innerHTML = state.datasets.length ? state.datasets.map(item => `
    <article class="panel dataset-card"><div class="dataset-icon">▤</div><h2>${escapeHtml(item.name)}</h2>
    <p>${item.row_count.toLocaleString()} observations · daily close<br>${formatDate(item.start)} → ${formatDate(item.end)}</p>
    <code title="SHA-256 content fingerprint">SHA-256 ${item.fingerprint}</code>
    <button class="button secondary" data-use="${item.id}">Research this dataset ↗</button></article>`).join("") : '<div class="panel empty-list">Your library is empty. Import a CSV or load synthetic demo data from the research lab.</div>';
  document.querySelectorAll("[data-use]").forEach(button => button.addEventListener("click", () => {
    $("dataset").value = button.dataset.use;
    datasetNote(); showView("research");
  }));
}

function runTable(runs) {
  if (!runs.length) return '<div class="empty-list">No experiments yet. Load a demo or CSV in Research lab, then run your first backtest.</div>';
  return `<div class="table-scroll" tabindex="0" role="region" aria-label="Saved experiment history, scroll horizontally for all columns"><table><caption class="sr-only">Saved experiments: full-history return/drawdown and evaluation-period Sharpe</caption><thead><tr><th scope="col">EXPERIMENT / MODEL</th><th scope="col">FULL RETURN</th><th scope="col">EVAL. SHARPE</th><th scope="col">FULL DRAWDOWN</th><th scope="col">CREATED (UTC)</th><th scope="col">ACTIONS</th></tr></thead><tbody>${runs.map(run => `<tr>
    <td><button class="table-name" data-run="${run.id}">${escapeHtml(run.name)} ↗</button><span class="table-sub">${modelNames[run.config.strategy]} · ${run.config.lookback} bars · ${run.config.fee_bps + run.config.slippage_bps} bps · ${escapeHtml(run.config.symbol ?? "UNSPECIFIED")}</span><span class="table-sub">${escapeHtml(run.research?.dataset?.name ?? state.datasets.find(d => d.id === run.dataset_id)?.name ?? "Dataset unavailable")} · ${run.research ? escapeHtml(run.config.evaluation_mode ?? "chronological") : "Legacy report"}</span></td>
    <td class="${run.metrics.total_return >= 0 ? "positive" : "negative"}">${percent(run.metrics.total_return)}</td><td>${run.metrics.sharpe == null ? "N/A" : run.metrics.sharpe.toFixed(2)}</td>
    <td>${percent(run.metrics.max_drawdown)}</td><td><time datetime="${escapeHtml(run.created_at)}">${escapeHtml(formatDate(run.created_at))}</time></td><td><a class="text-link" href="/api/runs/${run.id}/export" download aria-label="Download CSV for ${escapeHtml(run.name)}">CSV ↓</a> <button class="delete-button" data-delete="${run.id}" aria-label="Delete ${escapeHtml(run.name)}">Delete</button></td>
    </tr>`).join("")}</tbody></table></div>`;
}

function clearResult() {
  ++state.detailRequest;
  state.current = null;
  for (const id of ["return", "sharpe", "drawdown", "cagr", "vol", "exposure", "fills"]) $(`metric-${id}`).textContent = "—";
  $("metric-return").classList.remove("negative");
  $("metric-benchmark").textContent = "Full sample, net of costs";
  $("chart-empty").hidden = false; $("chart-wrapper").hidden = true; $("export-link").hidden = true;
  $("chart-subtitle").textContent = "Full history · inspect a saved or new experiment.";
  $("chart-status").textContent = "Ready for your first experiment";
  $("evaluation-note").textContent = "Run an experiment to inspect its evaluation period and assumptions.";
  $("research-results").textContent = "Run an experiment to inspect its research report.";
  $("report-link").hidden = true;
  $("portfolio-results").textContent = "Run an experiment to inspect positions, cash, P&L and risk warnings.";
  $("risk-status").textContent = "NO RESULT";
  $("risk-status").classList.remove("warning", "ok");
  $("chart-readout").textContent = "";
  $("result-context").textContent = "No experiment displayed. Configure a run to generate evidence.";
}

function renderRuns() {
  $("run-count").textContent = state.runs.length;
  $("recent-count").textContent = Math.min(5, state.runs.length);
  $("recent-runs").innerHTML = runTable(state.runs.slice(0, 5));
  renderHistory();
  renderComparisons();
  bindRunActions();
}
function renderHistory() {
  const term = $("history-search").value.trim().toLowerCase(), model = $("history-model").value;
  const matches = state.runs.filter(run => (!model || run.config.strategy === model) && [run.name, run.config.symbol, run.research?.dataset?.name, state.datasets.find(d => d.id === run.dataset_id)?.name].filter(Boolean).join(" ").toLowerCase().includes(term));
  const order = $("history-order").value;
  matches.sort((a, b) => order === "name" ? a.name.localeCompare(b.name) : (Date.parse(a.created_at) - Date.parse(b.created_at)) * (order === "oldest" ? 1 : -1));
  $("history-count").textContent = `Showing ${matches.length} of ${state.runs.length} loaded experiments (latest 100 maximum).`;
  $("all-runs").innerHTML = matches.length || !state.runs.length ? runTable(matches) : '<p class="empty-list">No experiments match these filters. Clear the search or select all strategies.</p>';
  bindRunActions();
}
function bindRunActions() {
  for (const button of document.querySelectorAll("[data-run]")) { button.disabled = state.busy; button.onclick = () => openRun(button.dataset.run); }
  for (const button of document.querySelectorAll("[data-delete]")) { button.disabled = state.busy; button.onclick = () => deleteRun(button.dataset.delete); }
}
async function openRun(id) {
  if (state.busy) return;
  const ticket = ++state.detailRequest;
  setBusy(true, "Opening saved experiment…");
  try {
    const run = await api(`/runs/${id}`);
    if (ticket !== state.detailRequest) return;
    populateConfig(run); displayResult(run); showView("research");
    $("workflow-status").textContent = `Opened “${run.name}”. Configuration is restored; results remain the saved snapshot.`;
    runError("");
  } catch (error) { const message = `Could not open the saved experiment. ${error.message}`; runError(message); $("workflow-status").textContent = message; toast(error.message, true); }
  finally { setBusy(false); }
}
async function deleteRun(id) {
  if (state.busy) return;
  const run = state.runs.find(item => item.id === id);
  if (!run || !window.confirm(`Permanently delete experiment “${run.name}”? Source data is retained. This result cannot be recovered in the app.`)) return;
  setBusy(true, "Deleting saved result…"); ++state.detailRequest;
  try {
    await api(`/runs/${id}`, { method: "DELETE" });
    if (state.current?.id === id) clearResult();
    state.runs = state.runs.filter(item => item.id !== id); renderRuns();
    $("workflow-status").textContent = `Deleted “${run.name}”. Source dataset retained.`;
    toast("Experiment deleted.");
  } catch (error) { const message = `Could not confirm deletion. Reload history before retrying. ${error.message}`; runError(message); $("workflow-status").textContent = message; toast(error.message, true); }
  finally { setBusy(false); }
}

function updateStrategy() {
  const strategy = $("strategy").value;
  $("ml-fields").hidden = false;
  $("ml-fields").open = strategy === "ridge";
  $("strategy-description").textContent = {
    momentum: "Follow positive trailing returns. Stay in cash when momentum fades.",
    mean_reversion: "Buy trailing declines beyond the threshold. Return to cash as the signal fades.",
    ridge: "Predict returns after next-close execution with a rolling ridge model, refitted every 20 bars.",
  }[strategy];
}

function populateConfig(run) {
  $("run-name").value = run.name;
  $("dataset").value = run.dataset_id;
  const mapping = { strategy: "strategy", lookback: "lookback", threshold: "threshold", fee_bps: "fees", slippage_bps: "slippage", initial_capital: "capital", annualization: "annualization", train_window: "train-window", ridge_alpha: "ridge-alpha" };
  for (const [key, id] of Object.entries(mapping)) $(id).value = key === "threshold" ? run.config[key] * 100 : run.config[key];
  $("symbol").value = run.config.symbol ?? "UNSPECIFIED";
  $("evaluation-mode").value = run.config.evaluation_mode ?? "chronological";
  $("train-fraction").value = (run.config.train_fraction ?? .6) * 100;
  $("validation-fraction").value = (run.config.validation_fraction ?? .2) * 100;
  for (const [key, id, fallback] of [["random_seed", "random-seed", 42], ["rolling_window", "rolling-window", 63], ["bootstrap_samples", "bootstrap-samples", 200], ["bootstrap_block", "bootstrap-block", 10]]) $(id).value = run.config[key] ?? fallback;
  for (const [key, id, fallback] of [["position_size", "position-size", 1], ["max_position_size", "max-position-size", 1], ["drawdown_warning", "drawdown-warning", .2], ["daily_loss_warning", "daily-loss-warning", .03], ["concentration_warning", "concentration-warning", .5]]) $(id).value = (run.config[key] ?? fallback) * 100;
  $("volatility-target").value = run.config.volatility_target == null ? "" : run.config.volatility_target * 100;
  $("volatility-lookback").value = run.config.volatility_lookback ?? 20;
  datasetNote(); updateStrategy();
}

function svgElement(tag, attrs = {}, text) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
  if (text !== undefined) element.textContent = text;
  return element;
}

function drawChart(run) {
  const svg = $("equity-chart"), rows = run.series;
  svg.replaceChildren();
  svg.append(svgElement("title", {}, `${run.name}: strategy versus buy-and-hold equity`));
  const values = rows.flatMap(row => [row.equity, row.benchmark]);
  // Normalize before adding plot padding so extreme finite equities do not
  // overflow SVG coordinates. This changes display scaling only.
  const scale = Math.max(...values), min = Math.min(...values) / scale;
  const spread = Math.max(1 - min, .02);
  const bottom = Math.max(0, min - spread * .1), top = Math.min(1 + spread * .12, Number.MAX_VALUE / scale);
  const x = i => 68 + i / (rows.length - 1) * 810;
  const y = value => 290 - (value / scale - bottom) / (top - bottom) * 265;
  const compact = value => new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(value);
  for (let i = 0; i < 5; i++) {
    const normalized = bottom + (top - bottom) * i / 4;
    const value = Math.min(Number.MAX_VALUE, normalized * scale), cy = 290 - i / 4 * 265;
    svg.append(svgElement("line", { x1: 68, x2: 878, y1: cy, y2: cy, stroke: "#2a3325", "stroke-dasharray": "3 6" }));
    svg.append(svgElement("text", { x: 55, y: cy + 4, fill: "#bccbb1", "font-size": 12, "text-anchor": "end" }, `$${compact(value)}`));
  }
  const warmup = rows.findIndex(row => row.date === run.metrics.evaluation_start);
  if (warmup > 0) {
    svg.append(svgElement("rect", { x: 68, y: 25, width: x(warmup) - 68, height: 265, fill: "#aac88b", opacity: .035 }));
    svg.append(svgElement("text", { x: 74, y: 19, fill: "#a5b898", "font-size": 10 }, "BEFORE EVALUATION"));
  }
  const path = key => rows.map((row, i) => `${i ? "L" : "M"}${x(i).toFixed(2)},${y(row[key]).toFixed(2)}`).join(" ");
  svg.append(svgElement("path", { d: `${path("equity")} L878,290 L68,290 Z`, fill: "#b7e787", opacity: .055 }));
  svg.append(svgElement("path", { d: path("benchmark"), fill: "none", stroke: "#9aaf8b", "stroke-width": 1.8, "stroke-dasharray": "5 4" }));
  svg.append(svgElement("path", { d: path("equity"), fill: "none", stroke: "#c5ee8b", "stroke-width": 2.2, "stroke-linejoin": "round" }));
  const guide = svgElement("line", { y1: 25, y2: 290, stroke: "#879b72", "stroke-width": 1, visibility: "hidden" });
  const point = svgElement("circle", { r: 4, fill: "#c5ee8b", visibility: "hidden" });
  const label = svgElement("text", { x: 878, y: 316, fill: "#c5d6b7", "font-size": 11, "text-anchor": "end" });
  svg.append(guide, point, label);
  let selected = rows.length - 1;
  $("chart-cursor").max = rows.length - 1;
  function inspect(index) {
    selected = Math.max(0, Math.min(rows.length - 1, index));
    const row = rows[selected];
    guide.setAttribute("x1", x(selected)); guide.setAttribute("x2", x(selected)); guide.setAttribute("visibility", "visible");
    point.setAttribute("cx", x(selected)); point.setAttribute("cy", y(row.equity)); point.setAttribute("visibility", "visible");
    label.textContent = `${formatDate(row.date)} · Strategy $${compact(row.equity)} · B&H $${compact(row.benchmark)}`;
    const readout = `${formatDate(row.date)} · Strategy ${money(row.equity)} · Buy & hold ${money(row.benchmark)}`;
    $("chart-cursor").value = selected;
    $("chart-cursor").setAttribute("aria-valuetext", readout);
    $("chart-readout").textContent = readout;
  }
  $("chart-cursor").oninput = () => inspect(+$("chart-cursor").value);
  svg.onpointermove = event => {
    const rect = svg.getBoundingClientRect();
    const px = (event.clientX - rect.left) / rect.width * 900;
    const index = Math.max(0, Math.min(rows.length - 1, Math.round((px - 68) / 810 * (rows.length - 1))));
    inspect(index);
  };
  svg.onpointerleave = () => inspect(selected);
  inspect(selected);
  $("chart-range").replaceChildren(...[rows[0].date, rows.at(-1).date].map(date => {
    const span = document.createElement("span"); span.textContent = formatDate(date); return span;
  }));
  const sample = rows.filter((row, i) => i < 5 || i >= rows.length - 5);
  $("chart-table").innerHTML = reportTable(["Date (UTC label)", "Strategy equity (USD)", "Buy & hold (USD)"], sample.map(row => [formatDate(row.date), money(row.equity), money(row.benchmark)]));
}

function displayResult(run) {
  state.current = run;
  $("result-context").textContent = `Displaying saved “${run.name}” on ${run.dataset.name}. Configuration changes do not update this result until you run again.`;
  const m = run.metrics;
  $("metric-return").textContent = percent(m.total_return);
  $("metric-return").classList.toggle("negative", m.total_return < 0);
  $("metric-benchmark").textContent = `vs. ${percent(m.benchmark_return)} buy & hold`;
  $("metric-sharpe").textContent = m.sharpe == null ? "N/A" : m.sharpe.toFixed(2);
  $("metric-drawdown").textContent = percent(m.max_drawdown);
  $("metric-cagr").textContent = percent(m.cagr);
  $("metric-vol").textContent = percent(m.volatility);
  $("metric-exposure").textContent = percent(m.exposure);
  $("metric-fills").textContent = m.fills.toLocaleString();
  $("chart-subtitle").textContent = `${run.name} · ${run.dataset.name} · full history`;
  $("chart-status").textContent = `${run.series.length.toLocaleString()} bars · net of fees & slippage`;
  $("chart-empty").hidden = true; $("chart-wrapper").hidden = false;
  $("evaluation-note").textContent = `Sharpe, annual growth, volatility and exposure: evaluation from ${formatDate(m.evaluation_start)} (${m.evaluation_periods} observed bars; ${run.config.annualization}/year). Headline return/drawdown and chart: full history. Research report: matched evaluation metrics.`;
  $("export-link").href = `/api/runs/${run.id}/export`; $("export-link").hidden = false;
  drawChart(run);
  renderResearch(run);
  renderPortfolio(run);
}

const decimal = value => value == null || !Number.isFinite(Number(value)) ? "N/A" : Number(value).toLocaleString("en-US", { maximumFractionDigits: 2 });
function reportTable(headers, rows) {
  const title = headers.join(" / ");
  return `<div class="table-scroll" role="region" tabindex="0" aria-label="${escapeHtml(title)}; scroll horizontally for all columns"><table><caption class="sr-only">${escapeHtml(title)}</caption><thead><tr>${headers.map(h => `<th scope="col">${escapeHtml(h)}</th>`).join("")}</tr></thead><tbody>${rows.length ? rows.map(row => `<tr>${row.map(cell => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("") : `<tr><td colspan="${headers.length}">No records for this reporting period.</td></tr>`}</tbody></table></div>`;
}
function renderPortfolio(run) {
  const p = run.portfolio;
  if (!p) {
    $("risk-status").textContent = "UNAVAILABLE"; $("risk-status").classList.remove("warning", "ok");
    $("portfolio-results").textContent = "Legacy result: portfolio accounting was not stored. Re-run to inspect positions and risk. Historical calculations remain unchanged.";
    return;
  }
  const s = p.snapshot;
  const labels = { drawdown: "Drawdown warning threshold reached", daily_loss: "Daily net-loss warning threshold reached", concentration: "Single-asset concentration exceeds warning threshold", pre_trade_position_limit: "Price drift breached the position cap before rebalancing", volatility_target: "Latest estimated portfolio volatility exceeds target" };
  $("risk-status").textContent = s.risk_status === "warning" ? "WARNING" : "OK AT LAST CLOSE";
  $("risk-status").classList.toggle("warning", s.risk_status === "warning");
  $("risk-status").classList.toggle("ok", s.risk_status === "ok");
  const fields = [["Portfolio value", money(s.equity)], ["Cash balance", money(s.cash)], ["Position market value", money(s.market_value)], ["Fractional shares", Number(s.shares).toLocaleString(undefined, { maximumFractionDigits: 6 })], ["Current exposure", percent(s.exposure)], ["Gross asset leverage", `${decimal(s.gross_leverage)}×`], ["Realized P&L", money(s.realized_pnl)], ["Unrealized P&L", money(s.unrealized_pnl)], ["Full-history drawdown", percent(s.drawdown)], ["Latest net bar return", percent(s.bar_return)], ["Total transaction costs", money(run.metrics.total_cost)], ["Closing position cap", percent(p.limits.max_position_size)], ["Volatility target", p.limits.volatility_target == null ? "Off" : percent(p.limits.volatility_target)], ["Latest estimated volatility", percent(s.estimated_portfolio_volatility)]];
  $("portfolio-results").innerHTML = `<p class="report-scope">As of ${escapeHtml(s.date)}. ${p.sizing_enabled ? "Fractional positions rebalance at the following close." : "Original all-or-cash sizing."} This is a historical snapshot, not a live portfolio.</p>
    <div class="exposure-indicator"><label for="portfolio-exposure">Exposure ${percent(s.exposure)} · cash ${percent(1 - s.exposure)}</label><meter id="portfolio-exposure" min="0" max="1" value="${escapeHtml(s.exposure)}" aria-label="Portfolio exposure">${percent(s.exposure)}</meter></div>
    <p class="report-scope">Strategy ${percent(run.metrics.total_return)} vs benchmark ${percent(run.metrics.benchmark_return)} · full history, strategy net of modeled costs.</p>
    ${s.alerts.length ? `<ul class="report-warnings">${s.alerts.map(code => `<li>${escapeHtml(labels[code] ?? code)}</li>`).join("")}</ul>` : '<p class="report-scope">No configured warning threshold is breached at the last close. This does not establish low risk.</p>'}
    <p class="report-scope">Historical status: ${escapeHtml(p.historical_risk_status)} · ${p.warning_bars} warning bars. Monitoring thresholds do not liquidate holdings or guarantee a loss/volatility limit.</p>
    <div class="report-metrics">${fields.map(([name, value]) => `<div><span>${escapeHtml(name)}</span><strong>${escapeHtml(value)}</strong></div>`).join("")}</div>
    <details><summary>Recent risk events</summary>${reportTable(["Date", "Warnings"], p.events.slice(-10).map(event => [event.date, event.codes.map(code => labels[code] ?? code).join("; ")]))}</details>
    <details><summary>Closing book · last 10 observations</summary>${reportTable(["Date", "Cash", "Position value", "Exposure", "Realized P&L", "Unrealized P&L", "Fill cost"], p.series.slice(-10).map(row => [row.date, money(row.cash), money(row.market_value), percent(row.exposure), money(row.realized_pnl), money(row.unrealized_pnl), money(row.transaction_cost)]))}</details>`;
}
function renderResearch(run) {
  $("report-link").href = `/api/runs/${run.id}/report`; $("report-link").hidden = false;
  const r = run.research;
  if (!r) { $("research-results").textContent = "Legacy result: extended analytics were not stored. Re-run to generate a versioned research report. Original results are preserved."; return; }
  const m = r.metrics;
  const fields = [["Evaluation return", percent(m.total_return)], ["Annualized return", percent(m.annualized_return)], ["Sortino", decimal(m.sortino)], ["Calmar", decimal(m.calmar)], ["Completed trades", decimal(m.number_of_trades)], ["Win rate", percent(m.win_rate)], ["Profit factor", decimal(m.profit_factor)], ["Turnover (× portfolio)", decimal(m.turnover)], ["Transaction costs ($)", decimal(m.total_transaction_costs)], ["Longest drawdown (bars)", decimal(m.max_drawdown_duration)]];
  const splitRows = Object.entries(r.splits).map(([name, s]) => s ? [name, `${s.metrics.start} → ${s.metrics.end}`, s.metrics.bars, percent(s.metrics.total_return), decimal(s.metrics.sharpe), percent(s.metrics.benchmark_return)] : [name, "Not reserved", "—", "N/A", "N/A", "N/A"]);
  const ci = r.confidence_intervals, test = r.out_of_sample.metrics;
  $("research-results").innerHTML = `<p class="report-scope">${escapeHtml(r.dataset.name)} · ${escapeHtml(r.dataset.symbol)} · ${escapeHtml(m.start)} → ${escapeHtml(m.end)} · engine ${escapeHtml(r.engine_version)} · bootstrap seed ${r.random_seed}</p>
    <ul class="report-warnings">${r.warnings.map(w => `<li>${escapeHtml(w)}</li>`).join("")}</ul>
    <div class="report-metrics">${fields.map(([name, value]) => `<div><span>${escapeHtml(name)}</span><strong>${escapeHtml(value)}</strong></div>`).join("")}</div>
    <h3>Chronological periods</h3><p class="report-scope">${test ? `Final test return ${percent(test.total_return)} vs ${percent(test.benchmark_return)} benchmark. Online ML may update from labels observed earlier within this segment.` : "Full-sample exploration; no out-of-sample result."}</p>
    ${reportTable(["Period", "Observed dates", "Bars", "Net return", "Sharpe", "Benchmark"], splitRows)}
    <details><summary>95% moving-block bootstrap intervals</summary><p class="report-scope">${ci.samples} samples · ${ci.block_length}-bar blocks. ${escapeHtml(ci.limitations)}</p>${reportTable(["Evaluation metric", "Lower", "Upper"], [["Total return", percent(ci.total_return.lower), percent(ci.total_return.upper)], ["Annualized return", percent(ci.annualized_return.lower), percent(ci.annualized_return.upper)], ["Sharpe", decimal(ci.sharpe.lower), decimal(ci.sharpe.upper)]])}</details>
    <details><summary>Rolling risk · last 12 observations (${r.rolling_window}-bar window)</summary>${reportTable(["Date", "Rolling Sharpe", "Rolling volatility", "Drawdown", "Duration (bars)"], r.rolling.slice(-12).map(x => [x.date, decimal(x.sharpe), percent(x.volatility), percent(x.drawdown), x.drawdown_duration]))}</details>
    <details><summary>Monthly returns · boundary months may be partial</summary>${reportTable(["Month", "Observed bars", "Net strategy", "Benchmark"], r.monthly_returns.map(x => [x.month, x.bars, percent(x.total_return), percent(x.benchmark_return)]))}</details>
    <details><summary>Trade ledger · latest 10 entries</summary><p class="report-scope">${escapeHtml(r.conventions.trade_statistics)} P&L includes entry costs and actual exit costs; open trades have no assumed exit.</p>${reportTable(["Entry", "Exit", "Status", "P&L ($)", "Return"], r.trades.slice(-10).map(x => [x.entry_date, x.exit_date ?? "Open", x.status, decimal(x.pnl), percent(x.return)]))}</details>`;
}
function renderComparisons() {
  const latest = state.runs.find(run => run.research?.comparison_id);
  if (!latest) { $("comparison-results").textContent = "Compare all three strategies to create a common-period research table."; return; }
  const group = state.runs.filter(run => run.research?.comparison_id === latest.research.comparison_id).sort((a, b) => Object.keys(modelNames).indexOf(a.config.strategy) - Object.keys(modelNames).indexOf(b.config.strategy));
  const testOnly = $("comparison-scope").value === "test";
  const rows = group.map(run => { const r = run.research, m = testOnly ? r.out_of_sample.metrics : r.metrics; return [modelNames[run.config.strategy], m ? `${formatDate(m.start)} → ${formatDate(m.end)}` : "Not reserved", percent(m?.total_return), percent(m?.benchmark_return), decimal(m?.sharpe), decimal(m?.sortino), percent(m?.max_drawdown), percent(r.out_of_sample.metrics?.total_return), m?.number_of_trades ?? "N/A"]; });
  $("comparison-results").innerHTML = `<p class="report-scope">${escapeHtml(latest.research.dataset?.name ?? "Saved dataset")} · ${escapeHtml(latest.config.symbol ?? "UNSPECIFIED")} · ${testOnly ? "Final test segment (adaptive/prequential)" : "Shared evaluation period"}. Parameters were user-selected; these are not performance recommendations.</p>${group.length < 3 ? '<p class="report-scope">Incomplete comparison: a saved strategy result was deleted or is outside recent history.</p>' : ""}${reportTable(["Strategy", "Shared evaluation", "Net return", "Benchmark", "Sharpe", "Sortino", "Drawdown", "Final test", "Closed trades"], rows)}<div class="comparison-actions">${group.map(run => `<button class="button secondary" data-run="${run.id}">Open ${escapeHtml(modelNames[run.config.strategy])} ↗</button>`).join("")}</div>`;
  bindRunActions();
}

function runPayload() {
  const num = (id, fallback) => $(id).value === "" ? fallback : +$(id).value;
  return { name: $("run-name").value.trim(), dataset_id: $("dataset").value,
    config: { strategy: $("strategy").value, lookback: +$("lookback").value, threshold: +$("threshold").value / 100,
      fee_bps: +$("fees").value, slippage_bps: +$("slippage").value, initial_capital: +$("capital").value,
      annualization: +$("annualization").value, train_window: +$("train-window").value, ridge_alpha: +$("ridge-alpha").value,
      symbol: $("symbol").value.trim() || "UNSPECIFIED", evaluation_mode: $("evaluation-mode").value || "chronological",
      train_fraction: num("train-fraction", 60) / 100, validation_fraction: num("validation-fraction", 20) / 100,
      random_seed: num("random-seed", 42), rolling_window: num("rolling-window", 63),
      bootstrap_samples: num("bootstrap-samples", 200), bootstrap_block: num("bootstrap-block", 10),
      position_size: num("position-size", 100) / 100, max_position_size: num("max-position-size", 100) / 100,
      volatility_target: $("volatility-target").value === "" ? null : +$("volatility-target").value / 100,
      volatility_lookback: num("volatility-lookback", 20), drawdown_warning: num("drawdown-warning", 20) / 100,
      daily_loss_warning: num("daily-loss-warning", 3) / 100, concentration_warning: num("concentration-warning", 50) / 100 } };
}

$("dataset").addEventListener("change", datasetNote);
$("strategy").addEventListener("change", updateStrategy);
$("run-form").addEventListener("input", markConfigDirty);
$("comparison-scope").addEventListener("change", renderComparisons);
for (const id of ["history-search", "history-model", "history-order"]) $(id).addEventListener(id === "history-search" ? "input" : "change", renderHistory);
$("run-form").addEventListener("invalid", event => {
  const details = event.target.closest("details");
  if (details) details.open = true;
}, true);
$("run-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (state.busy) return;
  const payload = runPayload(), validation = validateRun(payload);
  if (validation) { runError(validation); return; }
  runError("");
  const button = $("run-button");
  setBusy(true, "Running and saving experiment. Configuration is locked until the request completes…");
  button.textContent = "Running experiment…";
  const ticket = ++state.detailRequest;
  try {
    const run = await api("/runs", { method: "POST", body: JSON.stringify(payload) });
    if (ticket === state.detailRequest) displayResult(run);
    cacheRun(run);
    $("workflow-status").textContent = `Saved “${run.name}”. Download the CSV or full JSON report, or inspect the research and risk sections.`;
    toast("Experiment completed and saved.");
  } catch (error) {
    const message = `${error.status ? "Backtest rejected" : "Save status unknown; refresh history before retrying to avoid duplicates"}. ${error.message}`;
    runError(message);
    if (!error.status) workspaceWarning(message);
    $("workflow-status").textContent = "Experiment request needs attention. Review the error below the configuration.";
    toast(error.message, true);
  } finally { setBusy(false); button.textContent = "Run backtest →"; }
});

$("compare-button").addEventListener("click", async () => {
  if (state.busy) return;
  if (!$("run-form").reportValidity()) return;
  const payload = runPayload(), validation = validateRun(payload, true);
  if (validation) { runError(validation); return; }
  runError(""); setBusy(true, "Calculating all three strategies with shared dates. This may take a moment…");
  $("compare-button").textContent = "Comparing strategies…";
  const ticket = ++state.detailRequest;
  let saved = false;
  try {
    const comparison = await api("/comparisons", { method: "POST", body: JSON.stringify(payload) });
    saved = true;
    state.runs = await api("/runs"); renderRuns();
    const run = await api(`/runs/${comparison.rows[0].run_id}`);
    if (ticket === state.detailRequest) { populateConfig(run); displayResult(run); }
    $("workflow-status").textContent = "Three comparison runs saved. Inspect the shared-period table; use Open to review each strategy.";
    toast("Three strategies saved with a common evaluation period.");
  } catch (error) {
    const message = saved ? `Comparison saved, but results could not be refreshed. Retry loading the workspace; do not repeat the comparison just to refresh. ${error.message}` : `${error.status ? "Comparison rejected" : "Save status unknown; reload history before retrying"}. ${error.message}`;
    runError(message); toast(message, true); $("workflow-status").textContent = message;
    if (saved || !error.status) workspaceWarning(message);
  } finally { setBusy(false); $("compare-button").textContent = "Compare all three strategies ↗"; }
});

$("demo-button").addEventListener("click", async () => {
  if (state.busy) return;
  setBusy(true, "Loading deterministic synthetic demo data…");
  try {
    const dataset = await api("/datasets/demo", { method: "POST" });
    cacheDataset(dataset);
    $("symbol").value = "SYNTH";
    markConfigDirty();
    $("workflow-status").textContent = "Synthetic demo selected. Choose a model and Run backtest, or Compare all three strategies. These are artificial prices.";
    runError("");
    toast("Synthetic demo loaded. Choose a model and run your experiment.");
  } catch (error) { const message = `Could not confirm demo loading. ${error.message}`; runError(message); $("workflow-status").textContent = message; toast(error.message, true); }
  finally { setBusy(false); }
});

function openImport() { if (state.busy) return; $("import-error").textContent = ""; $("import-dialog").showModal(); }
$("open-import").addEventListener("click", openImport);
$("library-import").addEventListener("click", openImport);
$("close-import").addEventListener("click", () => $("import-dialog").close());
$("import-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (state.busy) return;
  const button = $("import-submit"); setBusy(true, "Validating and saving CSV data…"); button.textContent = "Validating CSV…";
  $("import-error").textContent = "";
  try {
    const file = $("csv-file").files[0];
    if (!file || file.size > 1_500_000) throw new Error("Choose a CSV smaller than 1.5 MB.");
    const name = $("dataset-name").value.trim();
    if (!name) throw new Error("Enter a dataset name containing at least one non-space character.");
    const dataset = await api("/datasets", { method: "POST", body: JSON.stringify({ name, csv: await file.text() }) });
    cacheDataset(dataset);
    $("import-dialog").close(); $("import-form").reset(); toast("Dataset validated and saved.");
    $("workflow-status").textContent = `Imported “${dataset.name}”. Select your model and execution assumptions, then run an experiment.`;
  } catch (error) { $("import-error").textContent = error.message; $("import-error").focus(); $("workflow-status").textContent = `Import needs attention. ${error.message}`; }
  finally { setBusy(false); button.textContent = "Validate & import →"; }
});

async function initialize() {
  if (state.busy) return;
  setBusy(true, "Loading datasets and saved experiments…");
  $("connection-error").hidden = true;
  const ticket = ++state.detailRequest;
  try {
    const [health, datasets, runs] = await Promise.all([api("/health"), api("/datasets"), api("/runs")]);
    $("system-label").textContent = health.status === "ok" ? "All systems operational" : "Check system status";
    state.datasets = datasets; state.runs = runs; renderDatasets(); renderRuns();
    $("workflow-status").textContent = runs.length ? "Workspace loaded. Opening the most recent saved result…" : "Workspace ready. Load the synthetic demo or import a CSV to start.";
    if (runs.length) {
      try {
        const run = await api(`/runs/${runs[0].id}`);
        if (ticket === state.detailRequest) { populateConfig(run); displayResult(run); $("workflow-status").textContent = `Opened latest saved experiment: ${run.name}.`; }
      } catch (error) { $("workflow-status").textContent = `Workspace loaded, but the latest result could not open. Use experiment history to retry. ${error.message}`; }
    }
  } catch (error) {
    $("system-label").textContent = "Connection unavailable";
    $("connection-message").textContent = `Workspace could not be loaded. Confirm the local server is running, then retry. ${error.message}`;
    $("connection-error").hidden = false;
    $("workflow-status").textContent = "Loading failed. Retry workspace loading; calculations have not been started.";
    toast(`${error.message} Retry loading the workspace to reconnect.`, true);
  } finally { setBusy(false); }
}
$("retry-workspace").addEventListener("click", initialize);
initialize();
