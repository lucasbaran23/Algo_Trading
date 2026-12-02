/* SIGNAL LAB: editable strategy templates backtested on the real 1-minute history (Databento), with today's setup,
   probabilities from the backtest (with confidence intervals), a walk-forward ML probability, the prop replay of the
   strategy's real trades and an exit optimiser that tunes on the earlier part only. Nothing here is typed-in data. */
"use strict";

const LAB = { schema: null, cfg: null, res: null, opt: null, gaps: null, busy: "", err: "",
              pf: null, pfRule: "wf_positive", pfCustom: new Set(), pfBusy: false, pfErr: "", pfOpen: false,
              io: { open: false, market: "CL", params: null, res: null, busy: false, err: "" },
              ng: { open: false, res: null, busy: false, err: "" } };
const IO_SCRIPT = { rsi: 14, lo: 30, hi: 70, vol: "ratio", n: 14, k: 1, exit: "reverse", hours: "all", delay: 0 };

function labDefaults(name) {
  const t = LAB.schema.templates[name];
  return { market: LAB.cfg?.market || "ES", strategy: name, timeframe: t.tf, firm: LAB.cfg?.firm || "topstep", plan: LAB.cfg?.plan || "50K",
           params: Object.fromEntries(t.params.map((p) => [p.key, p.default])),
           filters: LAB.cfg?.filters || Object.fromEntries(LAB.schema.filters.map((p) => [p.key, p.default])) };
}

function labField(p, val, scope) {
  const attr = `data-lab="${scope}" data-key="${esc(p.key)}" title="${esc(p.help || "")}"`;
  if (p.type === "choice") return `<label>${esc(p.label)}<select ${attr}>${p.choices.map((c) => `<option ${String(c) === String(val) ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label>`;
  if (p.type === "bool") return `<label>${esc(p.label)}<select ${attr}><option value="true" ${val ? "selected" : ""}>yes</option><option value="false" ${!val ? "selected" : ""}>no</option></select></label>`;
  return `<label>${esc(p.label)}<input type="number" ${attr} value="${val}" ${p.min != null ? `min="${p.min}"` : ""} ${p.max != null ? `max="${p.max}"` : ""} step="${p.step || "any"}"></label>`;
}

const ci = (x) => (x ? `<small>${fx(x[0], 0)}–${fx(x[1], 0)}%</small>` : "");
const badgeCls = (l) => ({ strong: "up", promising: "up", weak: "warn", none: "down", insufficient: "warn" }[l] || "");

function labEquity(eq, unit = "R") {
  if (!eq?.length) return "";
  const W = 640, H = 150, ys = eq.map((p) => p[1]), mn = Math.min(0, ...ys), mx = Math.max(0, ...ys), rng = mx - mn || 1;
  const x = (i) => 30 + (i / Math.max(1, eq.length - 1)) * (W - 36), y = (v) => H - 16 - ((v - mn) / rng) * (H - 26);
  return `<svg viewBox="0 0 ${W} ${H}" class="opt-svg" role="img" aria-label="Cumulative R">
    <line x1="30" x2="${W}" y1="${y(0)}" y2="${y(0)}" style="stroke:var(--line)"/>
    <path d="${eq.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p[1])}`).join(" ")}" fill="none" style="stroke:var(--${ys[ys.length - 1] >= 0 ? "up" : "down"});stroke-width:1.6"/>
    <text x="2" y="12" font-size="9" style="fill:var(--muted)">${unit === "$" ? money(mx) : `${fx(mx, 0)}R`}</text><text x="2" y="${H - 18}" font-size="9" style="fill:var(--muted)">${unit === "$" ? money(mn) : `${fx(mn, 0)}R`}</text>
    <text x="30" y="${H - 2}" font-size="9" style="fill:var(--muted)">${esc(eq[0][0])}</text><text x="${W}" y="${H - 2}" font-size="9" text-anchor="end" style="fill:var(--muted)">${esc(eq[eq.length - 1][0])}</text></svg>`;
}

const labTbl = (title, rows) => rows?.length ? `<div><div class="sec">${title}</div><table class="tbl"><thead><tr><th>GROUP</th><th>TRADES</th><th>P(TP1)</th><th>AVG R</th><th>PF</th></tr></thead><tbody>
  ${rows.map((r) => `<tr><td class="sym">${esc(r.group)}</td><td>${r.n}</td><td>${fx(r.p_tp1, 0)}%</td><td class="${cls(r.avg_r)}">${signed(r.avg_r, 3)}</td><td>${fx(r.pf, 2)}</td></tr>`).join("")}</tbody></table></div>` : "";

function labToday(r) {
  const td = r.today;
  if (!td) return "";
  const ct = r.contract, pr = r.prop?.recommended, budget = pr ? pr.risk_usd : null;
  const ml = r.ml?.today;
  const orders = td.orders || [];
  return `<div class="box"><div class="sec">TODAY · ${esc(r.market)} · ${esc(r.label)} <span class="muted">${esc((td.status || "").toUpperCase())}</span></div>
    ${td.text ? `<div class="muted">${esc(td.text)}</div>` : ""}
    ${td.context ? `<div class="muted">Today: gap ${signed(td.context.gap_z, 2)} σ · ${esc(td.context.vol_regime)} volatility · daily trend ${td.context.trend > 0 ? "up" : td.context.trend < 0 ? "down" : "flat"} ·
      ${td.context.release ? `release day (${esc(td.context.release_time)})` : "no release so far"} · ${td.context.earnings_window ? "earnings-season window" : "outside earnings season"}</div>` : ""}
    ${orders.length ? `<table class="tbl" style="margin-top:4px"><thead><tr><th>SIDE</th><th>ORDER</th><th>ENTRY</th><th>STOP</th><th>TP1</th><th>TP2</th><th>RISK / ${esc(ct.name)}</th><th>SIZE @ ${pr ? pr.risk_pct + "%" : "—"}</th><th>ML P(PROFIT)</th><th>LIVE</th></tr></thead><tbody>
      ${orders.map((o, k) => `<tr><td class="${o.side === "LONG" ? "up" : "down"}">${o.side}</td><td>${esc(o.order)}</td><td>${px(r.market, o.entry)}</td><td>${px(r.market, o.stop)}</td>
        <td>${px(r.market, o.tp1)}</td><td>${o.tp2 == null ? "—" : px(r.market, o.tp2)}</td><td>${money(o.risk_per_contract)}</td>
        <td>${budget && o.risk_per_contract ? Math.floor(budget / o.risk_per_contract) : "—"}</td><td>${ml?.[k] == null ? "—" : fx(ml[k], 0) + "%"}</td>
        <td><small>${esc(String(o.live_from).slice(11, 16))}–${esc(String(o.expires).slice(11, 16))}</small></td></tr>`).join("")}</tbody></table>` : ""}
    ${td.trade ? `<div class="muted">Triggered ${esc(td.trade.t_entry)} at ${px(r.market, td.trade.entry)} · ${esc(td.trade.exit)} · ${signed(td.trade.R, 2)} R so far</div>` : ""}
    ${r.days_like_today ? `<div class="muted" style="margin-top:4px">History on days like today (${esc(r.days_like_today.rule)}): ${r.days_like_today.n} trades,
      P(TP1) ${fx(r.days_like_today.p_tp1, 0)}% ${ci(r.days_like_today.p_tp1_ci)}, avg ${signed(r.days_like_today.avg_r, 3)} R.</div>` : ""}</div>`;
}

function labResults() {
  const r = LAB.res;
  if (!r) return "";
  const s = r.summary, ho = r.holdout, tr = r.train, ml = r.ml, pr = r.prop;
  return `${labToday(r)}
    <div class="box"><div class="sec">BACKTEST · ${esc(r.market)} · ${esc(r.label)} · ${r.timeframe}-MIN CHART <span class="muted">${esc(r.data.from)} → ${esc(r.data.to)} · ${r.data.sessions} sessions · ${esc(r.data.source)} · ${esc(r.contract.name)}</span></div>
      <div class="notice" style="border-color:var(--${badgeCls(r.badge.level) === "up" ? "up" : badgeCls(r.badge.level) === "down" ? "down" : "warn"})"><b>${esc(r.badge.level.toUpperCase())}</b> · ${esc(r.badge.text)}</div>
      <div class="tiles" style="margin-top:4px">${tile("Trades", s.n ?? 0)}${tile("P(TP1 first)", `${fx(s.p_tp1, 0)}% ${ci(s.p_tp1_ci)}`)}${tile("P(TP2)", s.p_tp2 == null ? "—" : `${fx(s.p_tp2, 0)}% ${ci(s.p_tp2_ci)}`)}
        ${tile("P(profit)", `${fx(s.p_profit, 0)}% ${ci(s.p_profit_ci)}`)}${tile("Avg trade", `${signed(s.avg_r, 3)} R`, cls(s.avg_r))}${tile("Profit factor", fx(s.pf, 2))}
        ${tile("t-stat", fx(s.t, 2))}${tile("Max drawdown", `${fx(s.max_dd_r, 1)} R`, "down")}${tile("Worst day", `${fx(s.worst_day_r, 1)} R`, "down")}${tile("Avg hold", `${s.avg_minutes ?? "—"} min`)}</div>
      ${r.costs ? `<div class="sec" style="margin-top:4px">BEFORE vs AFTER COSTS <span class="muted">${esc(r.costs.assumed)}</span></div>
      <div class="tiles">${tile("Before costs", `${signed(r.costs.gross.avg_r, 3)} R`, cls(r.costs.gross.avg_r))}${tile("…t / PF", `${fx(r.costs.gross.t, 2)} / ${fx(r.costs.gross.pf, 2)}`)}
        ${tile("Slippage only", `${signed(r.costs.slippage_only.avg_r, 3)} R`, cls(r.costs.slippage_only.avg_r))}${tile("After all costs", `${signed(r.costs.net.avg_r, 3)} R`, cls(r.costs.net.avg_r))}
        ${tile("Costs per trade", `${fx(r.costs.cost_per_trade_r, 3)} R (${money(r.costs.cost_per_trade_usd)})`, "down")}${tile("Avg risk / contract", money(r.costs.avg_risk_usd))}</div>
      <div class="muted">Costs weigh less when the stop is wider (bigger risk per contract), with limit entries (no entry slippage) and with fewer trades.</div>` : ""}
      <div class="dt-row dt-r2b">
        <div><div class="sec">CUMULATIVE R</div>${labEquity(r.equity)}</div>
        <div><div class="sec">EARLIER vs LATER <span class="muted">later part from ${esc(r.data.holdout_from)} (not used to judge)</span></div><table class="tbl"><thead><tr><th></th><th>TRADES</th><th>P(TP1)</th><th>AVG R</th><th>PF</th></tr></thead><tbody>
          ${[["Earlier", tr], ["Later (held out)", ho]].map(([k, x]) => `<tr><td class="sym">${k}</td><td>${x.n ?? 0}</td><td>${fx(x.p_tp1, 0)}%</td><td class="${cls(x.avg_r)}">${signed(x.avg_r, 3)}</td><td>${fx(x.pf, 2)}</td></tr>`).join("")}</tbody></table>
          ${labTbl("BY YEAR", r.by_year)}</div></div>
      <div class="dt-row dt-r2b">${labTbl("BY VOLATILITY REGIME", r.by_regime)}${labTbl("BY DAILY TREND", r.by_trend)}</div>
      <div class="dt-row dt-r2b">${labTbl("RELEASE DAYS", r.by_release)}${labTbl("LONG vs SHORT", r.by_side)}</div></div>
    <div class="box"><div class="sec">MACHINE LEARNING · P(PROFITABLE TRADE) <span class="muted">logistic model, trained only on earlier years</span></div>
      ${ml.available ? `<div class="tiles">${tile("Out-of-sample trades", ml.oos_trades)}${tile("AUC", fx(ml.auc, 3), ml.auc > 0.55 ? "up" : "warn")}${tile("Base rate", `${fx(ml.base_rate, 0)}%`)}
          ${tile("Brier (model / naive)", `${fx(ml.brier, 3)} / ${fx(ml.brier_baseline, 3)}`)}${tile("All OOS trades", `${signed(ml.oos_all.avg_r, 3)} R`, cls(ml.oos_all.avg_r))}
          ${ml.oos_filtered ? tile(`Filtered ≥ ${fx(100 * ml.min_prob, 0)}%`, `${signed(ml.oos_filtered.avg_r, 3)} R (${ml.oos_filtered.n})`, cls(ml.oos_filtered.avg_r)) : ""}</div>
        <div class="muted">${esc(ml.verdict)} AUC 0.5 = coin flip. Calibration (predicted → actual): ${ml.calibration.filter((c) => c.n).map((c) => `${esc(c.pred)}: ${fx(c.actual_pct, 0)}% (${c.n})`).join(" · ")}</div>`
        : `<div class="muted">${esc(ml.why)}</div>`}</div>
    <div class="box"><div class="sec">PROP REPLAY · ${esc(pr.firm || "")} <span class="muted">${esc(pr.basis || "")} · ${pr.horizon_days || ""} trading days per evaluation</span></div>
      ${pr.available ? `<table class="tbl"><thead><tr><th>RISK / TRADE</th><th>PASS %</th><th>FAIL %</th><th>DAYS TO PASS</th></tr></thead><tbody>
        ${pr.rows.map((x) => `<tr class="${x.risk_pct === pr.recommended.risk_pct ? "sel" : ""}"><td class="sym">${x.risk_pct}% (${money(x.risk_usd)})</td><td class="up">${fx(x.pass_pct, 0)}</td><td class="down">${fx(x.fail_pct, 0)}</td><td>${x.median_days ?? "—"}</td></tr>`).join("")}</tbody></table>`
        : '<div class="muted">Not enough trades in the later part.</div>'}</div>
    ${LAB.opt ? labOpt() : ""}
    <div class="box"><div class="sec">LATEST TRADES</div><table class="tbl"><thead><tr><th>DATE</th><th>SIDE</th><th>ENTRY</th><th>STOP</th><th>TP1</th><th>TP2</th><th>EXIT</th><th>R</th></tr></thead><tbody>
      ${r.recent.slice().reverse().map((t) => `<tr><td>${esc(t.date)}</td><td class="${t.side > 0 ? "up" : "down"}">${t.side > 0 ? "LONG" : "SHORT"}</td><td>${px(r.market, t.entry)}</td><td>${px(r.market, t.stop)}</td>
        <td>${px(r.market, t.tp1)}</td><td>${t.tp2 == null ? "—" : px(r.market, t.tp2)}</td><td>${esc(t.exit)}</td><td class="${cls(t.R)}">${signed(t.R, 2)}</td></tr>`).join("")}</tbody></table>
      <div class="muted">${r.notes.map(esc).join(" ")}</div></div>`;
}

function labOpt() {
  const o = LAB.opt, c = o.chosen_on_training, y = o.your_setting;
  const row = (k, x) => x ? `<tr><td class="sym">${k}</td><td><small>${esc(JSON.stringify(x.params))}</small></td><td>${x.train.n ?? 0}</td><td class="${cls(x.train.avg_r)}">${signed(x.train.avg_r, 3)}</td>
    <td>${x.holdout.n ?? 0}</td><td class="${cls(x.holdout.avg_r)}">${signed(x.holdout.avg_r, 3)}</td></tr>` : "";
  return `<div class="box"><div class="sec">EXIT OPTIMISER <span class="muted">${o.combos_tested} combinations, chosen on data before ${esc(o.holdout_from)}</span></div>
    <table class="tbl"><thead><tr><th></th><th>STOP / TP1 / TP2</th><th>TRAIN N</th><th>TRAIN AVG R</th><th>LATER N</th><th>LATER AVG R</th></tr></thead><tbody>
      ${row("Chosen on training", c)}${row("Your setting", y)}${o.table.slice(1, 6).map((x, i) => row(`#${i + 2}`, x)).join("")}</tbody></table>
    <div class="muted">${esc(o.note)}</div>${c ? '<div class="dt-tdrow" style="margin-top:4px"><button class="tbtn" data-labapply="1">APPLY CHOSEN EXITS</button></div>' : ""}</div>`;
}

function labGaps() {
  const g = LAB.gaps;
  if (!g || LAB.cfg.strategy !== "gap_fill") return "";
  const t = g.today;
  return `<div class="box"><div class="sec">GAP FILL PROBABILITY · ${esc(g.market)} <span class="muted">${g.sessions} sessions ${esc(g.from)} → ${esc(g.to)} · regular session vs prior close</span></div>
    ${t ? `<div class="notice">Today: gap ${signed(t.gap_pts, 2)} pts (${signed(t.gap_sigma, 2)} σ) from the prior close ${px(g.market, t.prior_close)}.
      ${t.history ? `Gaps like this filled by 10:30 ${fx(t.history.by_1030.pct, 0)}%, by noon ${fx(t.history.by_1200.pct, 0)}%, by the close ${fx(t.history.by_close.pct, 0)}% ${ci(t.history.by_close.ci)} (${t.history.n} cases).` : ""}</div>` : ""}
    <table class="tbl"><thead><tr><th>GAP (σ)</th><th>DIRECTION</th><th>CASES</th><th>BY 10:30</th><th>BY NOON</th><th>BY CLOSE</th><th>MEDIAN TIME</th></tr></thead><tbody>
      ${g.table.map((r) => `<tr><td class="sym">${esc(r.bucket)}</td><td>${esc(r.direction)}</td><td>${r.n}</td><td>${fx(r.by_1030.pct, 0)}%</td><td>${fx(r.by_1200.pct, 0)}%</td>
        <td>${fx(r.by_close.pct, 0)}% ${ci(r.by_close.ci)}</td><td>${r.median_minutes == null ? "—" : fx(r.median_minutes, 0) + " min"}</td></tr>`).join("")}</tbody></table></div>`;
}

function labPointsHint(sc, c) {
  const ct = sc.contracts?.[c.market];
  if (!ct) return "";
  const pts = +c.params.tp1_pts || 0, pv = ct.point_value, usd = (v) => "$" + v.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return `<div class="muted" style="margin-top:2px">${esc(ct.name)}: 1 point = ${usd(pv)} per contract${pts > 0 ? ` · TP1 ${fx(pts, 2)} points = ${usd(pts * pv)} per contract` : ""}.
    Scaling out needs at least 2 contracts: "Size at TP1" 50% = 1 of 2 off at TP1, the stop on the other moves to the entry, and the rest
    follows the runner setting.</div>`;
}

function labRender() {
  if (S.view !== "LAB" || !LAB.schema) return;
  const sc = LAB.schema, c = LAB.cfg, t = sc.templates[c.strategy];
  $("#view").innerHTML = `<div class="dt">
    <div class="box"><div class="sec">SIGNAL LAB · EDITABLE STRATEGIES ON REAL HISTORY <span class="muted">Databento 1-minute bars · micro contracts (NG full size)</span></div>
      <div class="muted">Pick a market and a strategy, change the chart timeframe, parameters and filters, and run the backtest. Fills are simulated on
        1-minute bars with costs. Probabilities come from the backtest with 95% ranges; the ML probability comes from a model trained only on earlier years.
        Nothing is typed in or simulated.</div>
      <div class="form" style="margin-top:6px">
        <label>Market<select data-lab="top" data-key="market">${sc.markets.map((m) => `<option ${m === c.market ? "selected" : ""}>${m}</option>`).join("")}</select></label>
        <label>Strategy<select data-lab="top" data-key="strategy">${Object.entries(sc.templates).map(([k, v]) => `<option value="${k}" ${k === c.strategy ? "selected" : ""}>${esc(v.label)}</option>`).join("")}</select></label>
        <label>Chart (minutes)<select data-lab="top" data-key="timeframe">${sc.timeframes.map((x) => `<option ${x === c.timeframe ? "selected" : ""}>${x}</option>`).join("")}</select></label>
        <label>Prop firm<select data-lab="top" data-key="firmplan">${sc.firms.map((f) => `<option value="${esc(f.firm)}|${esc(f.plan)}" ${`${f.firm}|${f.plan}` === `${c.firm}|${c.plan}` ? "selected" : ""}>${esc(f.name)}</option>`).join("")}</select></label></div>
      <div class="muted" style="margin-top:4px">${esc(t.about)}</div>
      <div class="sec" style="margin-top:6px">PARAMETERS</div><div class="form">${t.params.map((p) => labField(p, c.params[p.key], "param")).join("")}</div>
      ${labPointsHint(sc, c)}
      <div class="sec" style="margin-top:6px">FILTERS &amp; ML</div><div class="form">${sc.filters.map((p) => labField(p, c.filters[p.key], "filter")).join("")}</div>
      <div class="dt-tdrow" style="margin-top:6px"><button class="tbtn on" data-labrun="1">${LAB.busy === "run" ? "RUNNING…" : "RUN BACKTEST"}</button>
        <button class="tbtn" data-labopt="1">${LAB.busy === "opt" ? "OPTIMISING… (about a minute)" : "OPTIMISE EXITS"}</button>
        <button class="tbtn" data-labreset="1">RESET TO DEFAULTS</button></div>
      ${LAB.err ? `<div class="notice" style="margin-top:4px">${esc(LAB.err)}</div>` : ""}</div>
    ${labPortfolio()}${labInnout()}${labNgPlan()}${labGaps()}${labResults()}</div>`;
}

/* ---- In-N-Out: the trader's TradingView 1-minute RSI + standard-deviation strategy on the full history ---- */
function labInnout() {
  const io = LAB.io, p = io.params || (io.params = { ...IO_SCRIPT }), r = io.res;
  const head = `<div class="sec">IN-N-OUT · 1-MINUTE RSI + STANDARD-DEVIATION SPIKE <span class="muted">your TradingView script on 7 years of 1-minute bars · before costs</span></div>`;
  if (!io.open) return `<div class="box">${head}<div class="muted">Buy when RSI is oversold during a volatility spike, sell when overbought; stop-and-reverse like the script, or out at RSI 50.</div>
    <div class="dt-tdrow" style="margin-top:6px"><button class="tbtn" data-ioopen="1">OPEN IN-N-OUT</button></div></div>`;
  const sel = (key, opts) => `<select data-io="${key}">${opts.map(([v, l]) => `<option value="${v}" ${String(p[key]) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  const num = (key, min, max, step) => `<input type="number" data-io="${key}" value="${p[key]}" min="${min}" max="${max}" step="${step}">`;
  const form = `<div class="form">
      <label>Market<select data-io="market">${["CL", "NG", "GC", "ES", "NQ", "YM"].map((m) => `<option ${m === io.market ? "selected" : ""}>${m}</option>`).join("")}</select></label>
      <label>RSI length${num("rsi", 2, 50, 1)}</label><label>Buy when RSI ≤${num("lo", 5, 49, 1)}</label><label>Sell when RSI ≥${num("hi", 51, 95, 1)}</label>
      <label>Volatility filter${sel("vol", [["ratio", "stdev vs its own average (script)"], ["z", "price ≥ k sigma from its average"]])}</label>
      <label>Length (bars)${num("n", 5, 100, 1)}</label><label>k (1 = script, 3 = 3 sigma)${num("k", 0.5, 5, 0.5)}</label>
      <label>Exit${sel("exit", [["reverse", "opposite signal, stop-and-reverse (script)"], ["rsi50", "flat when RSI crosses 50"]])}</label>
      <label>Hours${sel("hours", [["all", "all hours (script)"], ["rth", "regular session only"]])}</label>
      <label>Fill${sel("delay", [[0, "next bar's open (TradingView)"], [1, "1 minute later (robustness)"], [2, "2 minutes later"]])}</label></div>
    <div class="dt-tdrow" style="margin-top:6px"><button class="tbtn on" data-iorun="1">${io.busy ? "RUNNING… (first run of a market loads 7 years)" : "RUN IN-N-OUT"}</button>
      <button class="tbtn" data-ioreset="1">RESET TO THE SCRIPT</button></div>
    ${io.err ? `<div class="notice">${esc(io.err)}</div>` : ""}`;
  if (!r) return `<div class="box">${head}${form}</div>`;
  const s = r.summary || {}, st = r.study || {};
  const studyRow = (lab, x) => x ? `<tr><td class="sym">${lab}</td><td class="${cls(x.walk_forward.net_usd)}">${money(x.walk_forward.net_usd)}</td><td>${fx(x.walk_forward.t_daily, 2)}</td>
      <td>${x.walk_forward.positive_halves}/${x.walk_forward.halves}</td><td>${fx(x.pbo, 2)}</td><td>${fx(x.spa_p, 3)}</td><td><small>${esc(x.best.variant)} · ${money(x.best.avg_trade_usd)}/trade</small></td></tr>` : "";
  return `<div class="box">${head}${form}
    <div class="sec" style="margin-top:8px">${esc(r.market)} · ${esc(r.name)}${r.params.delay ? ` · filled ${r.params.delay} min later` : ""} <span class="muted">${esc(r.from)} → ${esc(r.to)} · 1 contract · 1 tick = ${money(r.tick_usd)}</span></div>
    <div class="tiles">${tile("Trades", s.trades ?? 0)}${tile("Per day", fx(s.per_day, 1))}${tile("Net", money(s.net_usd), cls(s.net_usd))}
      ${tile("Avg trade", `${signed(s.avg_ticks, 2)} ticks (${money(s.avg_usd)})`, Math.abs(s.avg_ticks || 0) < 1 ? "warn" : cls(s.avg_ticks))}
      ${tile("Winners", `${fx(s.win_pct, 1)}%`)}${tile("Profit factor", fx(s.pf, 3))}${tile("t (daily)", fx(s.t_daily, 2))}${tile("Max drawdown", money(s.max_dd_usd), "down")}</div>
    <div class="notice">${esc(r.notes[1])}</div>
    <div class="dt-row dt-r2b">
      <div><div class="sec">CUMULATIVE P&amp;L ($, 1 CONTRACT)</div>${labEquity(r.equity, "$")}</div>
      <div><div class="sec">BY YEAR</div><table class="tbl"><thead><tr><th>YEAR</th><th>TRADES</th><th>NET</th><th>AVG TICKS</th><th>WINNERS</th></tr></thead><tbody>
        ${r.by_year.map((y) => `<tr><td class="sym">${y.year}</td><td>${y.trades}</td><td class="${cls(y.net_usd)}">${money(y.net_usd)}</td><td class="${cls(y.avg_ticks)}">${signed(y.avg_ticks, 2)}</td><td>${fx(y.win_pct, 0)}%</td></tr>`).join("")}</tbody></table></div></div>
    ${st.grid || st.three_sigma ? `<div class="sec">OPTIMISED WITHOUT HINDSIGHT · ${esc(r.market)} <span class="muted">each half-year traded with the best setting of the earlier years only</span></div>
      <div class="tbl-wrap"><table class="tbl"><thead><tr><th>SETTINGS SEARCHED</th><th>WALK-FORWARD NET</th><th>t</th><th>HALF-YEARS UP</th><th>PBO</th><th>SPA p</th><th>BEST IN HINDSIGHT</th></tr></thead><tbody>
      ${studyRow("all 504 settings", st.grid)}${studyRow("the 144 '3 sigma' settings", st.three_sigma)}</tbody></table></div>
      <div class="muted">PBO = probability the best setting is overfit (under 0.5 is good); SPA p = chance the best of all settings is luck (under 0.05 is good).</div>` : ""}
    <div class="sec">NOW · LAST BAR ${esc(r.now.bar)}</div>
    <div class="muted">RSI ${fx(r.now.rsi, 1)} · stdev ${fx(r.now.stdev_ratio, 2)}x its average · price ${signed(r.now.z, 2)} sigma from its average · signal on this bar: <b>${esc(r.now.signal_on_last_bar)}</b> ·
      this setting would be <b>${esc(r.now.position)}</b>${r.now.since ? ` since ${esc(r.now.since)}` : ""}. Paper information only; the history ends ${esc(r.to)} (delayed data).</div>
    ${r.notes.filter((_, i) => i !== 1).map((n) => `<div class="muted">· ${esc(n)}</div>`).join("")}</div>`;
}

/* ---- the NG prop plan: the In-N-Out preset picked for prop rules (paper only; weak after the exact-price fix) ---- */
function labNgPlan() {
  const g = LAB.ng, r = g.res;
  const head = `<div class="sec">NG PROP PLAN · IN-N-OUT PRESET <span class="muted">paper only · before costs · forward record from 2026-12-03</span></div>`;
  if (!g.open) return `<div class="box">${head}<div class="muted">The In-N-Out version picked for prop-firm rules: NG, 3-sigma move with a higher-timeframe EMA
    behind the entry, 1+1 contracts, stop 10 ticks, first leg out at +40, runner to RSI 50. Re-measured with exact prices it is
    weak (not significant in 2024-2026); the forward paper record decides.</div>
    <div class="dt-tdrow" style="margin-top:6px"><button class="tbtn" data-ngopen="1">OPEN THE NG PROP PLAN</button></div></div>`;
  if (!r) return `<div class="box">${head}<div class="muted">${g.busy ? "Loading the plan's history and live state… (about 15 s the first time)" : ""}</div>${g.err ? `<div class="notice">${esc(g.err)}</div>` : ""}</div>`;
  const h = r.history, L = r.live, f = r.forward, t = L.last_trade;
  const side = (x) => (x > 0 ? "LONG" : "SHORT");
  return `<div class="box">${head}
    <div class="muted">${r.rules_text.map((x) => esc(x)).join(" ")}</div>
    <div class="sec" style="margin-top:8px">NOW · ${esc(L.bar)}</div>
    <div class="tiles">${tile("Setup on the last bar", esc(L.setup_now), L.setup_now === "no setup" ? "" : "warn")}${tile("RSI 14", fx(L.rsi14, 1))}${tile("Price vs average", `${signed(L.z20, 2)} σ`)}
      ${tile("Nearest EMA", L.nearest_ema_levels[0] ? `${esc(L.nearest_ema_levels[0].level)} ${fx(L.nearest_ema_levels[0].ticks_away, 0)} ticks` : "—")}</div>
    <div class="muted">${t ? `Latest plan trade: ${side(t.side)} from ${esc(t.entry_t || t.signal_t)} at ${fx(t.entry, 3)} · stop ${fx(t.stop, 3)} · first leg target ${fx(t.tp1, 3)} · <b>${esc(t.status)}</b>
      ${t.leg1 != null ? ` · leg 1 ${signed(t.leg1, 1)} ticks` : ""}${t.leg2 != null ? ` · leg 2 ${signed(t.leg2, 1)} ticks` : ""}${t.unrealized_ticks != null ? ` · open ${signed(t.unrealized_ticks, 1)} ticks` : ""}`
      : "No plan trade in the last 8 hours."} The history ends with the delayed data; this is not a live order feed.</div>
    <div class="sec" style="margin-top:8px">HISTORY ${esc(h.from)} → ${esc(h.to)} <span class="muted">with the day rules · 1+1 full-size NG</span></div>
    <div class="tiles">${tile("Trades", h.trades)}${tile("Per day", fx(h.per_day, 1))}${tile("Avg per leg", `${signed(h.avg_ticks_per_leg, 2)} ticks`, cls(h.avg_ticks_per_leg))}
      ${tile("t", fx(h.t, 2))}${tile("Winners", `${fx(h.win_pct, 0)}%`)}${tile("Both legs stopped", `${fx(h.stopped_pct, 0)}%`)}${tile("Net (1+1 NG)", money(h.net_usd_full), cls(h.net_usd_full))}</div>
    <div class="dt-row dt-r2b">
      <div><div class="sec">CUMULATIVE ($, 1+1 NG)</div>${labEquity(r.equity, "$")}</div>
      <div><div class="sec">BY YEAR</div><table class="tbl"><thead><tr><th>YEAR</th><th>TRADES</th><th>AVG / LEG</th><th>NET</th><th>WINNERS</th></tr></thead><tbody>
        ${r.by_year.map((y) => `<tr><td class="sym">${y.year}</td><td>${y.trades}</td><td class="${cls(y.avg_ticks_per_leg)}">${signed(y.avg_ticks_per_leg, 2)}</td>
          <td class="${cls(y.net_usd_full)}">${money(y.net_usd_full)}</td><td>${fx(y.win_pct, 0)}%</td></tr>`).join("")}</tbody></table></div></div>
    <div class="sec">PROP EVALUATIONS STARTED 2024-2026 <span class="muted">the plan's own trades · 1+1 NG with the day rules · 50K templates (unverified)</span></div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>FIRM</th><th>PASS</th><th>FAIL</th><th>ONE TICK PER LEG AGAINST</th><th>COIN FLIP, SAME SIZE</th></tr></thead><tbody>
      ${Object.entries(r.prop).map(([k, x]) => `<tr><td class="sym">${esc(k)}</td><td class="up">${fx(x.pass_2024_26, 1)}%</td><td class="down">${fx(x.fail_2024_26, 1)}%</td>
        <td>${fx(x.minus_1_tick, 1)}%</td><td>${x.coin_flip == null ? "—" : `${fx(x.coin_flip, 1)}%`}</td></tr>`).join("")}</tbody></table></div>
    <div class="dt-tdrow" style="margin-top:6px"><button class="tbtn on" data-ngwiz="1">SEE PASS ODDS FOR YOUR FIRM IN WIZARD</button></div>
    <div class="sec" style="margin-top:8px">FORWARD PAPER RECORD <span class="muted">from ${esc(f.start)} · logged after each completed day, never rewritten</span></div>
    <div class="tiles">${tile("Status", esc(f.status), { CONFIRMED: "up", REJECTED: "down" }[f.status.split(" ")[0]] || "warn")}${tile("Trades", `${f.trades} / ${f.needed}`)}
      ${tile("Avg per leg", f.avg_ticks_per_leg == null ? "—" : `${signed(f.avg_ticks_per_leg, 2)} ticks`, cls(f.avg_ticks_per_leg))}${tile("t", fx(f.t, 2))}</div>
    <div class="muted">${esc(f.rule)}</div>
    ${r.notes.map((n) => `<div class="muted">· ${esc(n)}</div>`).join("")}</div>`;
}

async function labNgRun() {
  const g = LAB.ng;
  g.busy = true; g.err = ""; labRender();
  try { g.res = await api("/api/lab/ngplan", { timeout: 300000 }); } catch (e) { g.err = e.message || String(e); }
  g.busy = false; labRender();
}

async function labInnoutRun() {
  const io = LAB.io;
  io.busy = true; io.err = ""; labRender();
  try { io.res = await api("/api/lab/innout", { method: "POST", body: { market: io.market, params: io.params }, timeout: 300000 }); }
  catch (e) { io.err = e.message || String(e); }
  io.busy = false; labRender();
}

/* ---- portfolio of strategies: members chosen each year from earlier trades only ---- */
function labPortfolio() {
  const sc = LAB.schema, rules = sc.portfolio_rules || {}, r = LAB.pf;
  const head = `<div class="sec">PORTFOLIO OF STRATEGIES <span class="muted">default settings · members chosen each year from earlier trades only</span></div>`;
  if (!LAB.pfOpen) return `<div class="box">${head}<div class="muted">Combine the strategies as one portfolio instead of judging them one at a time.</div>
    <div class="dt-tdrow" style="margin-top:6px"><button class="tbtn" data-pfopen="1">OPEN PORTFOLIO TEST</button></div></div>`;
  const tpl = Object.entries(sc.templates);
  const picker = LAB.pfRule !== "custom" ? "" : `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>STRATEGY</th>${sc.markets.map((m) => `<th>${m}</th>`).join("")}</tr></thead><tbody>
    ${tpl.map(([k, v]) => `<tr><td class="sym">${esc(v.label)}</td>${sc.markets.map((m) => `<td><input type="checkbox" data-pfpick="${m}:${k}" ${LAB.pfCustom.has(`${m}:${k}`) ? "checked" : ""} aria-label="${m} ${esc(v.label)}"></td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  const s = r?.summary, g = r?.gross;
  const res = !r ? "" : r.status !== "ready" ? `<div class="muted" style="margin-top:6px">The strategy backtests are still being built (${r.done}/${r.total}). Run again in a minute.</div>` : `
    <div class="notice ${badgeCls(r.badge.level)}" style="margin-top:6px"><b>${esc(r.badge.level.toUpperCase())}</b> · ${esc(r.badge.text)}</div>
    <div class="muted">Out of sample: ${esc(r.oos_from)} → ${esc(r.oos_to)}.</div>
    ${r.coverage?.missing?.length ? `<div class="notice warn">Built from ${r.coverage.used} of ${r.coverage.of} strategies: the data of ${esc([...new Set(r.coverage.missing.map((m) => m.split(":")[0]))].join(", "))}
      failed to load, so those strategies are left out. Rebuild the basket on the CHAMELEON tab to retry.</div>` : ""}
    <div class="tiles">${tile("Avg trade after costs", `${signed(s.avg_r, 3)} R`, cls(s.avg_r))}${tile("Before costs", `${signed(g.avg_r, 3)} R`, cls(g.avg_r))}
      ${tile("Trades", s.n)}${tile("Trades / day", fx(s.trades_per_day, 1))}${tile("Daily t", fx(s.t_daily, 2))}${tile("Sharpe (yr)", fx(s.sharpe, 2))}
      ${tile("Up days", `${fx(s.p_day_up, 0)}%`)}${tile("Max drawdown", `${fx(s.max_dd_r, 1)} R`, "down")}
      ${tile(`Since ${esc(r.recent_from || "")}`, `${signed(r.recent?.avg_r, 3)} R`, cls(r.recent?.avg_r))}</div>
    <div class="dt-row dt-r2b">
      <div><div class="sec">CUMULATIVE R (OUT OF SAMPLE)</div>${labEquity(r.equity)}</div>
      <div><div class="sec">BY YEAR</div><table class="tbl"><thead><tr><th>YEAR</th><th>MEMBERS</th><th>TRADES</th><th>AVG R</th><th>TOTAL R</th></tr></thead><tbody>
        ${r.by_year.map((y) => `<tr><td class="sym">${y.year}</td><td>${y.members}</td><td>${y.n}</td><td class="${cls(y.avg_r)}">${signed(y.avg_r, 3)}</td><td class="${cls(y.total_r)}">${signed(y.total_r, 1)}</td></tr>`).join("")}</tbody></table></div></div>
    <div class="dt-row dt-r2b">
      <div><div class="sec">PROP REPLAY · ${esc(r.prop.firm)} <span class="muted">out-of-sample days</span></div>
        ${r.prop.split_risk ? `<div class="muted">Risk per trade split across the day's trades: best ${fx(r.prop.split_risk.pass_pct, 1)}% pass / ${fx(r.prop.split_risk.fail_pct, 1)}% fail at ${fx(r.prop.split_risk.risk_pct, 1)}% of the drawdown per day-unit.</div>` : ""}
        <table class="tbl"><thead><tr><th>CONTRACTS PER STRATEGY</th><th>PASS</th><th>FAIL</th><th>MEDIAN DAYS</th></tr></thead><tbody>
        ${r.prop.contracts.map((c) => `<tr><td class="sym">${c.contracts}</td><td class="up">${fx(c.pass_pct, 1)}%</td><td class="down">${fx(c.fail_pct, 1)}%</td><td>${c.median_days ?? "—"}</td></tr>`).join("")}</tbody></table>
        <div class="muted">With 1 contract per strategy the portfolio's daily result swings by about ${money(r.prop.day_sd_usd_1c)} (1 standard deviation).</div></div>
      <div><div class="sec">HOW MUCH THEY MOVE TOGETHER</div>
        <div class="muted">${r.corr.strategies} strategies ≈ ${fx(r.corr.effective_independent, 1)} independent bets.</div>
        <table class="tbl"><thead><tr><th>PAIRS OF STRATEGIES</th><th>AVG CORRELATION</th></tr></thead><tbody>
        ${r.corr.groups.map((x) => `<tr><td class="sym">${esc(x.group)}</td><td>${fx(x.avg_corr, 2)}</td></tr>`).join("")}</tbody></table></div></div>
    <div class="sec">MEMBERS NOW <span class="muted">chosen from all trades so far · ${r.current.length}</span></div>
    ${r.current.length ? `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>MARKET</th><th>STRATEGY</th><th>REGIME</th><th>TRADES</th><th>AVG R</th><th>t</th><th>TODAY</th></tr></thead><tbody>
      ${r.current.map((m) => `<tr><td class="sym">${m.market}</td><td><a href="#" data-labopen="${m.market}|${m.strategy}">${esc(m.label)}</a></td><td>${esc(m.regime || "any")}</td><td>${m.n}</td>
        <td class="${cls(m.avg_r)}">${signed(m.avg_r, 3)}</td><td>${fx(m.t, 2)}</td><td>${esc(m.today?.status || "—")}</td></tr>`).join("")}</tbody></table></div>` : `<div class="muted">No strategy qualifies under this rule today.</div>`}
    ${r.notes.map((n) => `<div class="muted">· ${esc(n)}</div>`).join("")}`;
  return `<div class="box">${head}
    <div class="form"><label>Members<select data-pfrule="1" style="min-width:min(300px, 100%)">${Object.entries(rules).map(([k, v]) => `<option value="${k}" ${k === LAB.pfRule ? "selected" : ""}>${esc(v.label)}</option>`).join("")}</select></label></div>
    <div class="muted">${esc(rules[LAB.pfRule]?.text || "")}.</div>
    ${picker}
    <div class="dt-tdrow" style="margin-top:6px"><button class="tbtn on" data-pfrun="1">${LAB.pfBusy ? "RUNNING…" : "RUN PORTFOLIO"}</button></div>
    ${LAB.pfErr ? `<div class="notice" style="margin-top:4px">${esc(LAB.pfErr)}</div>` : ""}${res}</div>`;
}

async function labPortfolioRun() {
  LAB.pfBusy = true; LAB.pfErr = ""; labRender();
  try {
    const q = new URLSearchParams({ rule: LAB.pfRule, members: [...LAB.pfCustom].join(","), firm: LAB.cfg.firm, plan: LAB.cfg.plan });
    LAB.pf = await api(`/api/lab/portfolio?${q}`, { timeout: 180000 });
  } catch (e) { LAB.pfErr = e.message || String(e); }
  LAB.pfBusy = false; labRender();
}

async function labRun(kind = "run") {
  LAB.busy = kind; LAB.err = ""; labRender();
  try {
    const body = { ...LAB.cfg };
    if (kind === "run") {
      [LAB.res, LAB.gaps] = await Promise.all([api("/api/lab/backtest", { method: "POST", body, timeout: 180000 }),
        LAB.cfg.strategy === "gap_fill" ? api(`/api/lab/gaps?market=${LAB.cfg.market}`, { timeout: 120000 }) : Promise.resolve(null)]);
      LAB.opt = null;
    } else LAB.opt = await api("/api/lab/optimize", { method: "POST", body, timeout: 300000 });
  } catch (e) { LAB.err = e.message; }
  LAB.busy = ""; labRender();
}

async function labView(v) {
  setTitle("SIGNAL LAB · EDITABLE STRATEGIES ON REAL HISTORY");
  tools("");
  v.innerHTML = '<div class="pad muted">Loading the Signal Lab…</div>';
  LAB.schema = LAB.schema || await api("/api/lab/schema");
  LAB.cfg = LAB.cfg || labDefaults("gap_fill");
  labRender();
  if (!LAB.res) await labRun();
}
VIEWS.LAB = (v) => labView(v);

function labOpen(market, strategy) {                       // used by the CHAMELEON basket
  LAB.cfg = { ...labDefaults(strategy), market };
  LAB.res = null;
  S.view = "LAB";
  renderView();
}

document.addEventListener("click", (ev) => {
  if (S.view !== "LAB") return;
  if (ev.target.closest("[data-pfopen]")) { LAB.pfOpen = true; labRender(); }            // the portfolio works while a backtest runs
  if (ev.target.closest("[data-pfrun]") && !LAB.pfBusy) labPortfolioRun();
  if (ev.target.closest("[data-ioopen]")) { LAB.io.open = true; labRender(); }
  if (ev.target.closest("[data-ngopen]") && !LAB.ng.busy) { LAB.ng.open = true; labNgRun(); }
  if (ev.target.closest("[data-ngwiz]") && typeof WIZ !== "undefined") { WIZ.loadPreset = true; S.view = "WIZ"; renderView(); window.scrollTo(0, 0); return; }
  if (ev.target.closest("[data-iorun]") && !LAB.io.busy) labInnoutRun();
  if (ev.target.closest("[data-ioreset]")) { LAB.io.params = { ...IO_SCRIPT }; LAB.io.res = null; labRender(); }
  if (LAB.busy) return;
  const lo = ev.target.closest("[data-labopen]");
  if (lo) { ev.preventDefault(); const [m, st] = lo.dataset.labopen.split("|"); labOpen(m, st); window.scrollTo(0, 0); return; }
  if (ev.target.closest("[data-labrun]")) labRun("run");
  if (ev.target.closest("[data-labopt]")) labRun("opt");
  if (ev.target.closest("[data-labreset]")) { LAB.cfg = labDefaults(LAB.cfg.strategy); labRender(); }
  if (ev.target.closest("[data-labapply]") && LAB.opt?.chosen_on_training) { Object.assign(LAB.cfg.params, LAB.opt.chosen_on_training.params); labRun("run"); }
});
document.addEventListener("change", (ev) => {
  const iof = S.view === "LAB" && ev.target.closest("[data-io]");
  if (iof) {
    const k = iof.dataset.io, raw = iof.value;
    if (k === "market") LAB.io.market = raw;
    else LAB.io.params[k] = ["vol", "exit", "hours"].includes(k) ? raw : Number(raw);
    return;
  }
  if (S.view === "LAB" && ev.target.closest("[data-pfrule]")) { LAB.pfRule = ev.target.value; LAB.pf = null; labRender(); return; }
  const pick = S.view === "LAB" && ev.target.closest("[data-pfpick]");
  if (pick) { const k = pick.dataset.pfpick; if (pick.checked) LAB.pfCustom.add(k); else LAB.pfCustom.delete(k); return; }
  const el = ev.target.closest("[data-lab]");
  if (!el || S.view !== "LAB") return;
  const scope = el.dataset.lab, key = el.dataset.key, raw = el.value;
  const val = el.tagName === "SELECT" ? (raw === "true" ? true : raw === "false" ? false : isNaN(Number(raw)) ? raw : Number(raw)) : Number(raw);
  if (scope === "top") {
    if (key === "strategy") { const keep = { market: LAB.cfg.market, firm: LAB.cfg.firm, plan: LAB.cfg.plan, filters: LAB.cfg.filters }; LAB.cfg = { ...labDefaults(raw), ...keep }; }
    else if (key === "firmplan") { const [f, p] = raw.split("|"); LAB.cfg.firm = f; LAB.cfg.plan = p; }
    else LAB.cfg[key] = key === "timeframe" ? Number(raw) : raw;
    labRender();
  } else if (scope === "param") { LAB.cfg.params[key] = val; if (key === "tp1_pts") labRender(); }
  else LAB.cfg.filters[key] = val;
});
