"use strict";
// Unit-test dashboard orchestration without a browser or third-party DOM.
const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const vm = require("node:vm");

class Element {
  constructor() {
    this.value = ""; this.textContent = ""; this.innerHTML = "";
    this.hidden = false; this.children = []; this.listeners = {}; this.attributes = {};
    this.classList = { toggle() {}, add() {}, remove() {} };
  }
  setAttribute(key, value) { this.attributes[key] = String(value); }
  removeAttribute(key) { delete this.attributes[key]; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  add(option) { this.children.push(option); if (!this.value) this.value = option.value; }
  addEventListener(event, callback) { this.listeners[event] = callback; }
  getBoundingClientRect() { return { left: 0, width: 900 }; }
  showModal() { this.open = true; }
  close() { this.open = false; }
  reset() {}
  reportValidity() { return true; }
  focus() { this.focused = true; }
  closest() { return this.parentDetails ?? null; }
}

const dataset = { id: "dataset-1", name: "Synthetic", row_count: 1000, start: "2024-01-01", end: "2024-03-01", fingerprint: "abc123" };
const run = {
  id: "run-1", name: "Research <script>", dataset_id: dataset.id, dataset,
  created_at: "2024-03-01T12:00:00Z",
  config: { strategy: "momentum", lookback: 20, threshold: .01, fee_bps: 5, slippage_bps: 5, initial_capital: 100000, annualization: 252, train_window: 126, ridge_alpha: 1 },
  metrics: { total_return: .02, benchmark_return: .03, sharpe: 1.2, max_drawdown: -.01, cagr: .04, volatility: .12, exposure: .5, fills: 2, evaluation_start: "2024-01-02", evaluation_periods: 2 },
  series: [
    { date: "2024-01-01", equity: 100000, benchmark: 100000 },
    { date: "2024-01-02", equity: 101000, benchmark: 102000 },
    { date: "2024-01-03", equity: 102000, benchmark: 103000 },
  ],
};

async function dashboard(handler) {
  const ids = [...readFileSync("signalforge/static/index.html", "utf8").matchAll(/id="([^"]+)"/g)].map(match => match[1]);
  const elements = new Map(ids.map(id => [id, new Element()]));
  const requests = [];
  const context = vm.createContext({
    document: {
      getElementById(id) { assert.ok(elements.has(id), `Unknown element: ${id}`); return elements.get(id); },
      querySelectorAll(selector) { return selector === ".view" ? [...elements].filter(([id]) => id.startsWith("view-")).map(([id, el]) => Object.assign(el, { id })) : []; },
      createElement: () => new Element(), createElementNS: () => new Element(),
    },
    Option: class { constructor(text, value) { this.text = text; this.value = value; } },
    setTimeout: () => 1, clearTimeout() {}, window: { confirm: () => true },
    fetch: async (url, options = {}) => {
      requests.push({ url, options });
      const data = handler ? await handler(url, options) : undefined;
      return { ok: data?.ok ?? true, status: data?.status ?? 200, json: async () => data?.body ?? (url === "/api/health" ? { status: "ok" } : []) };
    },
  });
  vm.runInContext(readFileSync("signalforge/static/app.js", "utf8"), context);
  await new Promise(resolve => setImmediate(resolve));
  return { context, requests, get: id => elements.get(id) };
}

test("empty workspace initializes and navigation selects the requested view", async () => {
  const app = await dashboard();
  assert.equal(app.get("system-label").textContent, "All systems operational");
  assert.equal(app.get("run-count").textContent, 0);
  assert.match(app.get("recent-runs").innerHTML, /No experiments yet/);
  app.context.showView("datasets");
  assert.equal(app.get("view-datasets").hidden, false);
  assert.equal(app.get("view-research").hidden, true);
  assert.equal(app.get("breadcrumb-current").textContent, "Data library");
});

test("saved experiment restores inputs, escapes names and draws finite paths", async () => {
  const app = await dashboard(url => ({ body: url === "/api/datasets" ? [dataset] : url === "/api/runs" ? [run] : url === "/api/runs/run-1" ? run : { status: "ok" } }));
  assert.equal(app.get("threshold").value, 1);
  assert.equal(app.get("metric-return").textContent, "2.00%");
  assert.equal(app.get("chart-wrapper").hidden, false);
  assert.equal(app.get("export-link").href, "/api/runs/run-1/export");
  assert.match(app.get("recent-runs").innerHTML, /Research &lt;script&gt;/);
  assert.doesNotMatch(app.get("recent-runs").innerHTML, /Research <script>/);
  const paths = app.get("equity-chart").children.filter(child => child.attributes.d);
  assert.equal(paths.length, 3);
  for (const path of paths) assert.doesNotMatch(path.attributes.d, /NaN|Infinity/);
  app.get("equity-chart").onpointermove({ clientX: 400 });
  assert.match(app.get("equity-chart").children.at(-1).textContent, /Strategy/);
});

test("submission converts percentage inputs and restores controls", async () => {
  const app = await dashboard((url, options) => ({ body: options.method === "POST" ? run : url === "/api/runs" ? [] : url === "/api/datasets" ? [dataset] : { status: "ok" } }));
  const values = { "run-name": "Configured run", dataset: dataset.id, strategy: "momentum", lookback: "20", threshold: "1.5", fees: "5", slippage: "3", capital: "100000", annualization: "252", "train-window": "126", "ridge-alpha": "1" };
  for (const [id, value] of Object.entries(values)) app.get(id).value = value;
  await app.get("run-form").listeners.submit({ preventDefault() {} });
  const sent = app.requests.find(request => request.options.method === "POST");
  const payload = JSON.parse(sent.options.body);
  assert.equal(payload.config.threshold, .015);
  assert.equal(payload.config.slippage_bps, 3);
  assert.equal(payload.name, "Configured run");
  assert.equal(app.get("run-button").disabled, false);
  assert.equal(app.get("toast").textContent, "Experiment completed and saved.");
});

test("validation errors are visible and failed requests re-enable controls", async () => {
  const app = await dashboard((url, options) => options.method === "POST" ? { ok: false, status: 422, body: { detail: "This configuration needs more rows." } } : url === "/api/datasets" ? { body: [dataset] } : undefined);
  app.context.populateConfig(run);
  await app.get("run-form").listeners.submit({ preventDefault() {} });
  assert.equal(app.get("toast").textContent, "This configuration needs more rows.");
  assert.equal(app.get("run-button").disabled, false);
});

const researchRun = {
  ...run,
  research: {
    dataset: { name: "Research <market>", symbol: "SYNTH" }, engine_version: "2.0.0", random_seed: 42,
    comparison_id: "group-1", rolling_window: 5,
    metrics: { total_return: .02, annualized_return: .04, start: "2024-01-01", end: "2024-03-01", bars: 60, sortino: 1.3, calmar: 2, number_of_trades: 2, win_rate: .5, profit_factor: 1.1, turnover: 4, total_transaction_costs: 20, max_drawdown_duration: 6, sharpe: 1.2, benchmark_return: .03, max_drawdown: -.02 },
    splits: { training: null, validation: null, test: null },
    out_of_sample: { metrics: null }, warnings: ["Small <sample>"],
    confidence_intervals: { samples: 100, block_length: 5, limitations: "Not a forecast.", total_return: { lower: -.02, upper: .05 }, annualized_return: { lower: -.04, upper: .1 }, sharpe: { lower: -1, upper: 2 } },
    rolling: [{ date: "2024-03-01", sharpe: 1.2, volatility: .1, drawdown: -.01, drawdown_duration: 3 }],
    monthly_returns: [{ month: "2024-01", bars: 20, total_return: .01, benchmark_return: .02 }],
    trades: [], conventions: { trade_statistics: "Closed round trips only." },
  },
};

test("research report renders metrics and safely escapes report metadata", async () => {
  const app = await dashboard();
  app.context.displayResult(researchRun);
  const html = app.get("research-results").innerHTML;
  assert.match(html, /Research &lt;market&gt;/);
  assert.match(html, /Small &lt;sample&gt;/);
  assert.match(html, /Monthly returns/);
  assert.match(html, /Rolling Sharpe/);
  assert.match(html, /No.*out-of-sample|no out-of-sample/);
  assert.equal(app.get("report-link").href, "/api/runs/run-1/report");
});

test("legacy results explain unavailable analytics and clear removes the report", async () => {
  const app = await dashboard();
  app.context.displayResult(run);
  assert.match(app.get("research-results").textContent, /Legacy result/);
  app.context.clearResult();
  assert.equal(app.get("report-link").hidden, true);
});

test("research settings serialize percentages and preserve a zero seed", async () => {
  const app = await dashboard();
  app.context.populateConfig(run);
  app.get("train-fraction").value = "50";
  app.get("validation-fraction").value = "20";
  app.get("random-seed").value = "0";
  app.get("symbol").value = "ABC";
  const payload = app.context.runPayload();
  assert.equal(payload.config.train_fraction, .5);
  assert.equal(payload.config.validation_fraction, .2);
  assert.equal(payload.config.random_seed, 0);
  assert.equal(payload.config.symbol, "ABC");
});

test("comparison request refreshes its saved table and re-enables controls", async () => {
  let created = false;
  const app = await dashboard((url, options) => {
    if (url === "/api/comparisons" && options.method === "POST") { created = true; return { body: { rows: [{ run_id: "run-1" }] } }; }
    if (url === "/api/runs") return { body: created ? [researchRun] : [] };
    if (url === "/api/datasets") return { body: [dataset] };
    if (url === "/api/runs/run-1") return { body: researchRun };
    return { body: { status: "ok" } };
  });
  app.context.populateConfig(run);
  await app.get("compare-button").listeners.click();
  assert.match(app.get("comparison-results").innerHTML, /Shared evaluation/);
  assert.match(app.get("comparison-results").innerHTML, /Incomplete comparison/);
  assert.equal(app.get("compare-button").disabled, false);
  assert.equal(app.get("run-button").disabled, false);
});

const portfolioSnapshot = { date: "2024-03-01", equity: 101000, cash: 60000, market_value: 41000, shares: 410, exposure: .405940594, gross_leverage: .405940594, realized_pnl: 600, unrealized_pnl: 400, drawdown: -.02, bar_return: -.01, estimated_portfolio_volatility: .1, transaction_cost: 2, risk_status: "warning", alerts: ["concentration"] };
const portfolioRun = { ...run, metrics: { ...run.metrics, total_cost: 42 }, portfolio: { snapshot: portfolioSnapshot, sizing_enabled: true, limits: { max_position_size: .5, volatility_target: .1 }, historical_risk_status: "warning", warning_bars: 3, series: [portfolioSnapshot], events: [{ date: "2024-03-01", codes: ["concentration"] }] } };

test("portfolio report shows exposure, costs, P&L and explicit risk text", async () => {
  const app = await dashboard();
  app.context.displayResult(portfolioRun);
  const html = app.get("portfolio-results").innerHTML;
  assert.match(html, /Current exposure/);
  assert.match(html, /Realized P&amp;L/);
  assert.match(html, /Unrealized P&amp;L/);
  assert.match(html, /Transaction costs|transaction costs/);
  assert.match(html, /Single-asset concentration/);
  assert.match(html, /not a live portfolio/);
  assert.equal(app.get("risk-status").textContent, "WARNING");
  app.context.clearResult();
  assert.equal(app.get("risk-status").textContent, "NO RESULT");
});

test("risk settings serialize percent values and distinguish off from zero", async () => {
  const app = await dashboard();
  app.context.populateConfig(run);
  assert.equal(app.context.runPayload().config.volatility_target, null);
  app.get("position-size").value = "0";
  app.get("max-position-size").value = "40";
  app.get("volatility-target").value = "10";
  app.get("drawdown-warning").value = "15";
  const payload = app.context.runPayload();
  assert.equal(payload.config.position_size, 0);
  assert.equal(payload.config.max_position_size, .4);
  assert.equal(payload.config.volatility_target, .1);
  assert.equal(payload.config.drawdown_warning, .15);
});

test("saved sizing settings restore and legacy portfolio state is unavailable", async () => {
  const app = await dashboard();
  app.context.populateConfig({ ...run, config: { ...run.config, position_size: .5, max_position_size: .4, volatility_target: .12, daily_loss_warning: .02 } });
  assert.equal(app.get("position-size").value, 50);
  assert.equal(app.get("max-position-size").value, 40);
  assert.equal(app.get("volatility-target").value, 12);
  app.context.displayResult(run);
  assert.equal(app.get("risk-status").textContent, "UNAVAILABLE");
  assert.match(app.get("portfolio-results").textContent, /Legacy result/);
});

test("view navigation focuses the heading and dates stay in UTC", async () => {
  const app = await dashboard();
  app.context.showView("datasets");
  assert.equal(app.get("title-datasets").focused, true);
  assert.equal(app.context.formatDate("2024-01-01"), "01 Jan 2024");
  assert.equal(app.context.formatDate("2024-01-01T23:59:00Z"), "01 Jan 2024");
  assert.equal(app.context.formatDate("invalid"), "N/A");
  assert.equal(vm.runInContext("percent(-0.00000001)", app.context), "0.00%");
  assert.equal(vm.runInContext("money(1234.5)", app.context), "$1,234.50");
});

test("chart range inspection exposes exact values without pointer interaction", async () => {
  const app = await dashboard();
  app.context.displayResult(run);
  app.get("chart-cursor").value = "0";
  app.get("chart-cursor").oninput();
  assert.match(app.get("chart-readout").textContent, /01 Jan 2024.*100,000.00/);
  assert.match(app.get("chart-cursor").attributes["aria-valuetext"], /Buy & hold/);
  assert.match(app.get("chart-table").innerHTML, /100,000.00/);
  assert.match(app.get("chart-table").innerHTML, /role="region"/);
  app.get("chart-cursor").value = "2";
  app.get("chart-cursor").oninput();
  assert.match(app.get("chart-readout").textContent, /03 Jan 2024.*102,000.00/);
});

test("large finite equity values do not overflow SVG coordinates", async () => {
  const app = await dashboard();
  const extreme = { ...run, series: run.series.map((row, i) => ({ ...row, equity: 1e308 + i * 1e307, benchmark: 1.7e308 - i * 1e307 })) };
  app.context.displayResult(extreme);
  const paths = app.get("equity-chart").children.filter(node => node.attributes.d);
  assert.equal(paths.length, 3);
  for (const path of paths) assert.doesNotMatch(path.attributes.d, /NaN|Infinity/);
});

test("history search, strategy filter and order leave stored summaries intact", async () => {
  const older = { ...run, id: "run-2", name: "Alpha", created_at: "2024-02-01T12:00:00Z", config: { ...run.config, strategy: "ridge", symbol: "XYZ" } };
  const app = await dashboard(url => ({ body: url === "/api/runs" ? [run, older] : url === "/api/datasets" ? [dataset] : url === "/api/runs/run-1" ? run : { status: "ok" } }));
  app.get("history-model").value = "ridge";
  app.context.renderHistory();
  assert.match(app.get("all-runs").innerHTML, /Alpha/);
  assert.doesNotMatch(app.get("all-runs").innerHTML, /Research &lt;script&gt;/);
  app.get("history-search").value = "no match";
  app.context.renderHistory();
  assert.match(app.get("history-count").textContent, /Showing 0 of 2/);
  app.get("history-search").value = "";
  app.get("history-model").value = "";
  app.get("history-order").value = "oldest";
  app.context.renderHistory();
  assert.ok(app.get("all-runs").innerHTML.indexOf("Alpha") < app.get("all-runs").innerHTML.indexOf("Research &lt;script&gt;"));
  assert.match(app.get("history-count").textContent, /Showing 2 of 2/);
});

test("configuration edits label the displayed result as a saved snapshot", async () => {
  const app = await dashboard();
  app.context.displayResult(run);
  app.get("run-form").listeners.input();
  assert.match(app.get("result-context").textContent, /Configuration edited.*Results still show saved/);
  assert.equal(app.get("metric-return").textContent, "2.00%");
});

test("busy save locks configuration and prevents a second submission", async () => {
  let resolvePost;
  const app = await dashboard((url, options) => {
    if (options.method === "POST") return new Promise(resolve => { resolvePost = resolve; });
    return url === "/api/datasets" ? { body: [dataset] } : undefined;
  });
  app.context.populateConfig(run);
  const pending = app.get("run-form").listeners.submit({ preventDefault() {} });
  assert.equal(app.get("config-fields").disabled, true);
  assert.equal(app.get("run-form").attributes["aria-busy"], "true");
  await app.get("run-form").listeners.submit({ preventDefault() {} });
  assert.equal(app.requests.filter(r => r.options.method === "POST").length, 1);
  resolvePost({ body: run }); await pending;
  assert.equal(app.get("config-fields").disabled, false);
  assert.equal(app.get("run-form").attributes["aria-busy"], "false");
});

test("confirmed saves update history without a fragile follow-up GET", async () => {
  let listReads = 0;
  const app = await dashboard((url, options) => {
    if (url === "/api/runs" && !options.method && ++listReads > 1) throw new Error("history refresh offline");
    if (options.method === "POST") return { body: run };
    if (url === "/api/datasets") return { body: [dataset] };
  });
  app.context.populateConfig(run);
  await app.get("run-form").listeners.submit({ preventDefault() {} });
  assert.equal(listReads, 1);
  assert.match(app.get("recent-runs").innerHTML, /Research &lt;script&gt;/);
  assert.equal(app.get("toast").textContent, "Experiment completed and saved.");
});

test("connection failure has an explicit GET-only retry", async () => {
  let offline = true;
  const app = await dashboard(url => { if (url === "/api/health" && offline) throw new Error("offline"); });
  assert.equal(app.get("connection-error").hidden, false);
  assert.equal(app.get("retry-workspace").disabled, false);
  offline = false;
  await app.get("retry-workspace").listeners.click();
  assert.equal(app.get("connection-error").hidden, true);
  assert.equal(app.get("system-label").textContent, "All systems operational");
  assert.equal(app.requests.filter(r => r.options.method).length, 0);
});

test("comparison save is acknowledged when fetching its results fails", async () => {
  let created = false;
  const app = await dashboard((url, options) => {
    if (url === "/api/datasets") return { body: [dataset] };
    if (url === "/api/comparisons") { created = true; return { body: { rows: [{ run_id: run.id }] } }; }
    if (url === "/api/runs" && created) throw new Error("offline");
  });
  app.context.populateConfig(run);
  await app.get("compare-button").listeners.click();
  assert.match(app.get("run-error").textContent, /Comparison saved.*Retry loading/);
  assert.equal(app.get("connection-error").hidden, false);
  assert.equal(app.get("compare-button").disabled, false);
  assert.equal(app.requests.filter(r => r.options.method === "POST").length, 1);
});

test("insufficient comparison history is caught before the request", async () => {
  const app = await dashboard(url => url === "/api/datasets" ? { body: [{ ...dataset, row_count: 60 }] } : undefined);
  app.context.populateConfig(run);
  await app.get("compare-button").listeners.click();
  assert.match(app.get("run-error").textContent, /at least 168 observations/);
  assert.equal(app.requests.filter(r => r.options.method === "POST").length, 0);
  assert.equal(app.get("run-error").focused, true);
});

test("comparison test scope labels unreserved periods rather than inventing results", async () => {
  const app = await dashboard(url => ({ body: url === "/api/runs" ? [researchRun] : url === "/api/datasets" ? [dataset] : url === "/api/runs/run-1" ? researchRun : { status: "ok" } }));
  app.get("comparison-scope").value = "test";
  app.get("comparison-scope").listeners.change();
  assert.match(app.get("comparison-results").innerHTML, /Not reserved/);
  assert.match(app.get("comparison-results").innerHTML, /adaptive\/prequential/);
});

test("clearing a result invalidates an outstanding detail response", async () => {
  let resolveDetail;
  const app = await dashboard((url) => url === "/api/runs/run-1" ? new Promise(resolve => { resolveDetail = resolve; }) : undefined);
  const pending = app.context.openRun("run-1");
  app.context.clearResult();
  resolveDetail({ body: run }); await pending;
  assert.equal(app.get("metric-return").textContent, "—");
  assert.equal(app.get("chart-wrapper").hidden, true);
});

test("invalid fields inside advanced settings open their disclosure", async () => {
  const app = await dashboard();
  const disclosure = { open: false };
  app.get("train-window").parentDetails = disclosure;
  app.get("run-form").listeners.invalid({ target: app.get("train-window") });
  assert.equal(disclosure.open, true);
});

test("positive risk constraints are explained before submitting", async () => {
  const app = await dashboard(url => url === "/api/datasets" ? { body: [dataset] } : undefined);
  app.context.populateConfig(run);
  app.get("max-position-size").value = "0";
  await app.get("run-form").listeners.submit({ preventDefault() {} });
  assert.match(app.get("run-error").textContent, /greater than 0%/);
  assert.equal(app.requests.filter(r => r.options.method === "POST").length, 0);
});
