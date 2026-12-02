/* CHAMELEON (adaptive market playbook) and WIZARD (prop-evaluation pass planner): risk tools built on the research.
   The research found no rule that beats micro costs reliably, so these screens give context, limits and sizing,
   never trade calls. */
"use strict";

const CHM = { d: null, sym: "ES", acct: { dd: 2000, pct: 10, stop: null } };
const WIZ = { firms: null, inp: null, res: null, busy: false, preset: null, presetBusy: false, presetErr: "", loadPreset: false };
const MKTS = ["ES", "NQ", "YM", "GC", "CL", "NG"];
const regimeCls = (l) => (l === "Uptrend" ? "up" : l === "Downtrend" ? "down" : "warn");

function chmCard(c) {
  const rg = c.regime || {}, nz = c.noise || {}, ct = c.contract || {};
  const stop = CHM.acct.stop ?? (c.suggested_min_stop ? Number(c.suggested_min_stop.toPrecision(3)) : null);
  const budget = CHM.acct.dd * CHM.acct.pct / 100;
  const perC = stop ? stop * ct.point_value : null;
  const n = perC ? Math.floor(budget / perC) : null;
  return `
    <div class="box"><div class="sec">${esc(c.symbol)} · ${esc(rg.label || "—")} <span class="muted">${esc(rg.vol_state || "")} · trades as ${esc(ct.name || "")}</span></div>
      <div class="muted" style="margin-bottom:4px">Bias: <b class="${regimeCls(rg.label)}">${esc(rg.bias || "—")}</b></div>
      <div class="tiles">${tile("Daily regime", esc(rg.label || "—"), regimeCls(rg.label))}
        ${tile("vs 20-day avg", `${signed(rg.dist_ma20_sigma, 2)} σ`, cls(rg.dist_ma20_sigma))}${tile("20-day slope", `${signed(rg.slope20_pct, 2)}%`, cls(rg.slope20_pct))}
        ${tile("Daily RSI(14)", fx(rg.rsi14, 0))}${tile("Volatility (1y pct)", `${fx(100 * (rg.vol_pct ?? NaN), 0)}%`, rg.vol_pct >= 0.8 ? "warn" : "")}
        ${tile("Avg daily range", `${fx(rg.atr20, 2)} pts`)}${tile("…per contract", money(c.atr20_usd_per_contract))}</div>
      <div class="dt-row dt-r2b">
        <div><div class="sec">MOVING AVERAGES</div><table class="tbl"><thead><tr><th>AVG</th><th>LEVEL</th><th>PRICE IS</th></tr></thead><tbody>
          ${["20", "50", "200"].map((k) => `<tr><td class="sym">${k}-day</td><td>${px(c.symbol, rg.ma?.[k])}</td>
            <td class="${rg.above?.[k] ? "up" : rg.above?.[k] === false ? "down" : ""}">${rg.above?.[k] == null ? "—" : rg.above[k] ? "above" : "below"}</td></tr>`).join("")}</tbody></table></div>
        <div><div class="sec">NORMAL NOISE <span class="muted">last ${nz.sessions ?? "—"} sessions, points</span></div><table class="tbl"><thead><tr><th>WINDOW</th><th>TYPICAL</th><th>BIG (80%)</th></tr></thead><tbody>
          ${[5, 15, 30].map((w) => `<tr><td class="sym">${w} min</td><td>${fx(nz[`m${w}_median`], 2)}</td><td>${fx(nz[`m${w}_p80`], 2)}</td></tr>`).join("")}</tbody></table>
          <div class="muted">A stop inside the big 15-minute swing (${fx(c.suggested_min_stop, 2)} pts) is mostly noise.</div></div></div>
      <div class="sec" style="margin-top:6px">SIZE IN ${esc(ct.name || "")} <span class="muted">${"$" + fx(ct.point_value, ct.point_value < 10 ? 2 : 0)} per point · ~${"$" + fx(ct.fee_rt, 2)} fees per round turn</span></div>
      <div class="form" style="margin-bottom:4px">
        <label>Max drawdown ($)<input type="number" data-chm="dd" value="${CHM.acct.dd}" min="100" step="100"></label>
        <label>Risk per trade (% of it)<input type="number" data-chm="pct" value="${CHM.acct.pct}" min="1" max="50" step="0.5"></label>
        <label>Stop (points)<input type="number" data-chm="stop" value="${stop ?? ""}" min="0" step="any"></label></div>
      <div class="tiles">${tile("Risk budget", money(budget))}${tile("Risk per contract", money(perC))}
        ${tile("Contracts", n == null ? "—" : n, n === 0 ? "down" : "up")}${tile("Fees / risk", perC ? `${fx(100 * ct.fee_rt / perC, 1)}%` : "—")}</div>
      ${n === 0 ? `<div class="notice">Even one ${esc(ct.name)} risks more than your budget at this stop: widen the budget, tighten the stop (if it stays outside the noise), or skip the trade.</div>` : ""}
      <div class="sec" style="margin-top:6px">RELEASE LOCKOUTS <span class="muted">flat ${CHM.d.lockout_minutes.before} min before to ${CHM.d.lockout_minutes.after} min after</span></div>
      ${(c.events || []).length ? `<table class="tbl"><thead><tr><th>DAY</th><th>TIME</th><th>RELEASE</th><th>FLAT</th><th>FIRST 5 MIN (×DAY RANGE)</th><th>DIRECTION HELD 1H</th></tr></thead><tbody>
        ${c.events.map((e) => `<tr><td>${esc(e.day.slice(5))}</td><td>${esc(e.time)}</td><td class="sym">${esc(e.name)}${e.estimated ? " <span class='muted'>(est.)</span>" : ""}</td>
          <td class="warn">${esc(e.lockout_from)}–${esc(e.lockout_to)}</td><td>${e.first5_move_x_range == null ? "—" : fx(e.first5_move_x_range, 2)}</td>
          <td>${e.continued_60m_pct == null ? "—" : fx(e.continued_60m_pct, 0) + "%"}</td></tr>`).join("")}</tbody></table>`
        : '<div class="muted">No top-tier release for this market today or tomorrow.</div>'}
      <div class="sec" style="margin-top:6px">PLAYBOOK</div><ul class="muted" style="margin:2px 0 0 16px;padding:0">${(c.guidance || []).map((g) => `<li>${esc(g)}</li>`).join("")}</ul>
    </div>`;
}

function chmRender() {
  if (S.view !== "CHM" || !CHM.d) return;
  const d = CHM.d, c = d.cards[CHM.sym];
  $("#view").innerHTML = `<div class="dt">
    <div class="box"><div class="sec">CHAMELEON · ADAPTIVE MARKET PLAYBOOK <span class="muted">rebuilt every day · ${esc(d.generated)}</span></div>
      <div class="muted">Regime, noise, release lockouts and position size for each market. Not trade calls: our research found no rule that beats
        micro costs reliably, so CHAMELEON keeps you on the right side of the measurable risks instead.</div>
      <ul class="muted" style="margin:4px 0 0 16px;padding:0">${d.research.map((r) => `<li>${esc(r)}</li>`).join("")}</ul></div>
    <div class="box"><div class="sec">ALL MARKETS</div><table class="tbl"><thead><tr><th>MARKET</th><th>REGIME</th><th>VOLATILITY</th><th>MIN STOP</th><th>NEXT LOCKOUT</th></tr></thead><tbody>
      ${MKTS.map((m) => { const x = d.cards[m] || {}, rg = x.regime || {}, e = (x.events || [])[0];
        return `<tr class="${m === CHM.sym ? "sel" : ""}" data-chmsym="${m}" style="cursor:pointer"><td class="sym">${m}</td><td class="${regimeCls(rg.label)}">${esc(rg.label || "—")}</td>
          <td>${esc(rg.vol_state || "—")}</td><td>${fx(x.suggested_min_stop, 2)}</td><td>${e ? `${esc(e.day.slice(5))} ${esc(e.lockout_from)}` : "—"}</td></tr>`; }).join("")}</tbody></table>
      <div class="dt-tdrow" style="margin-top:4px">${MKTS.map((m) => `<button class="tbtn ${m === CHM.sym ? "on" : ""}" data-chmsym="${m}">${m}</button>`).join("")}</div></div>
    ${c && !c.error ? chmCard(c) : `<div class="box muted">${esc(c?.error || "No data")}</div>`}
    ${chmBasket()}
    ${CHM.shadow ? `<div class="box"><div class="sec">RESEARCH SHADOW TEST · ES / NQ TREND LEAD <span class="muted">not a signal · forward record since ${esc(CHM.shadow.start)}</span></div>
      <div class="muted">The best (not yet significant) result of the ML study, logged every day without being shown as a trade, so the market
        decides whether it is real. ${esc(CHM.shadow.rule)}.</div>
      <div class="tiles">${tile("Verdict", esc(CHM.shadow.verdict), CHM.shadow.verdict === "CONFIRMED" ? "up" : CHM.shadow.verdict === "REJECTED" ? "down" : "warn")}
        ${tile("Days logged", CHM.shadow.days_logged)}${tile("Trades", CHM.shadow.trades)}${tile("Avg R", CHM.shadow.avg_r == null ? "—" : signed(CHM.shadow.avg_r, 3), cls(CHM.shadow.avg_r))}
        ${tile("t", fx(CHM.shadow.t, 2))}</div></div>` : ""}
  </div>`;
}

function chmBasket() {
  const b = CHM.basket;
  if (!b) return "";
  if (b.status !== "ready") return `<div class="box"><div class="sec">TODAY'S SIGNAL BASKET</div><div class="muted">Backtesting every strategy on every market from the real history… ${b.done}/${b.total}</div></div>`;
  const items = b.items.filter((x) => !x.error);
  const live = items.filter((x) => ["pending", "active", "closed"].includes(x.today?.status));
  const board = items.slice().sort((a, c) => (c.summary?.avg_r ?? -9) - (a.summary?.avg_r ?? -9)).slice(0, 10);
  const lvl = (x) => `<span class="${{ strong: "up", promising: "up", weak: "warn", none: "down" }[x.badge?.level] || "warn"}">${esc(x.badge?.level || "—")}</span>`;
  return `<div class="box"><div class="sec">TODAY'S SIGNAL BASKET <span class="muted">every strategy, default settings, every market · click a row to edit it in the Signal Lab</span></div>
    ${live.length ? `<table class="tbl"><thead><tr><th>MARKET</th><th>STRATEGY</th><th>STATUS</th><th>SIDE</th><th>ENTRY</th><th>STOP</th><th>TP1</th><th>TP2</th><th>P(TP1) HIST.</th><th>ML P(PROFIT)</th><th>BACKTEST</th></tr></thead><tbody>
      ${live.map((x) => { const o = (x.today.orders || [])[0] || {}; return `<tr data-labopen="${x.market}|${x.strategy}" style="cursor:pointer"><td class="sym">${x.market}</td><td>${esc(x.label)}</td>
        <td>${esc(x.today.status)}</td><td class="${o.side === "LONG" ? "up" : "down"}">${esc(o.side || "")}${(x.today.orders || []).length > 1 ? " / both" : ""}</td>
        <td>${px(x.market, o.entry)}</td><td>${px(x.market, o.stop)}</td><td>${px(x.market, o.tp1)}</td><td>${o.tp2 == null ? "—" : px(x.market, o.tp2)}</td>
        <td>${fx(x.summary.p_tp1, 0)}% <small>(${x.summary.n})</small></td><td>${x.ml_today?.[0] == null ? "—" : fx(x.ml_today[0], 0) + "%"}</td><td>${lvl(x)}</td></tr>`; }).join("")}</tbody></table>`
      : '<div class="muted">No strategy has a setup right now (outside the session, or no conditions met yet).</div>'}
    <div class="sec" style="margin-top:6px">BACKTEST SCOREBOARD <span class="muted">best average trade first; "none" = loses after costs or in the later held-out part</span></div>
    <table class="tbl"><thead><tr><th>MARKET</th><th>STRATEGY</th><th>TRADES</th><th>P(TP1)</th><th>AVG R</th><th>LATER AVG R</th><th>PF</th><th>VERDICT</th></tr></thead><tbody>
      ${board.map((x) => `<tr data-labopen="${x.market}|${x.strategy}" style="cursor:pointer"><td class="sym">${x.market}</td><td>${esc(x.label)}</td><td>${x.summary.n}</td><td>${fx(x.summary.p_tp1, 0)}%</td>
        <td class="${cls(x.summary.avg_r)}">${signed(x.summary.avg_r, 3)}</td><td class="${cls(x.holdout_avg_r)}">${signed(x.holdout_avg_r, 3)}</td><td>${fx(x.summary.pf, 2)}</td><td>${lvl(x)}</td></tr>`).join("")}</tbody></table></div>`;
}

async function chmPollBasket() {
  try { CHM.basket = await api("/api/lab/basket"); } catch (e) { CHM.basket = null; return; }
  if (S.view === "CHM") chmRender();
  if (CHM.basket.status !== "ready" && S.view === "CHM") setTimeout(chmPollBasket, 5000);
}

async function chmView(v) {
  setTitle("CHAMELEON · ADAPTIVE MARKET PLAYBOOK");
  tools("");
  v.innerHTML = '<div class="pad muted">Loading the playbook…</div>';
  [CHM.d, CHM.shadow] = await Promise.all([api("/api/chameleon"), api("/api/shadow").catch(() => null)]);
  CHM.acct.stop = null;
  chmRender();
  chmPollBasket();
}

/* ---------------------------------------------------------------- WIZARD */
function wizChart(rows, ref) {
  const W = 640, H = 170, x0 = 34, bw = (W - x0 - 6) / rows.length;
  const y = (v) => H - 18 - (v / 100) * (H - 30);
  const line = (key, arr) => arr.map((r, i) => `${i ? "L" : "M"}${x0 + i * bw + bw / 2},${y(r[key])}`).join(" ");
  return `<svg viewBox="0 0 ${W} ${H}" class="opt-svg" role="img" aria-label="Pass and fail rate by risk per trade">
    ${[0, 25, 50, 75, 100].map((t) => `<line x1="${x0}" x2="${W}" y1="${y(t)}" y2="${y(t)}" style="stroke:var(--line)"/><text x="2" y="${y(t) + 3}" font-size="9" style="fill:var(--muted)">${t}%</text>`).join("")}
    ${rows.map((r, i) => `<rect x="${x0 + i * bw + 3}" y="${y(r.pass_pct)}" width="${Math.max(2, bw / 2 - 4)}" height="${H - 18 - y(r.pass_pct)}" rx="2" style="fill:var(--up)"><title>${r.risk_pct}%: pass ${r.pass_pct}%</title></rect>
      <rect x="${x0 + i * bw + bw / 2}" y="${y(r.fail_pct)}" width="${Math.max(2, bw / 2 - 4)}" height="${H - 18 - y(r.fail_pct)}" rx="2" style="fill:var(--down)"><title>${r.risk_pct}%: fail ${r.fail_pct}%</title></rect>
      <text x="${x0 + i * bw + bw / 2}" y="${H - 4}" font-size="9" text-anchor="middle" style="fill:var(--muted)">${r.risk_pct}%</text>`).join("")}
    <path d="${line("pass_pct", ref)}" fill="none" style="stroke:var(--warn);stroke-width:1.5;stroke-dasharray:4 3"/></svg>
    <div class="muted">Green = pass, red = fail, dashed = pass rate with no edge (break-even win rate) at the same reward:risk.</div>`;
}

function wizRender() {
  if (S.view !== "WIZ" || !WIZ.firms) return;
  const i = WIZ.inp, r = WIZ.res, sel = `${i.firm}|${i.plan}`;
  const best = r?.recommended, ds = best ? String(best.daily_stop_r ?? "None") : "None", rows = r ? r.grid[ds] : [];
  $("#view").innerHTML = `<div class="dt">
    <div class="box"><div class="sec">WIZARD · PASS PLANNER <span class="muted">Monte Carlo of your numbers under the firm's rules</span></div>
      <div class="muted">Enter your own statistics (from your journal). WIZARD simulates thousands of evaluations at every risk level and daily stop and shows
        how often you pass, fail or run out of days. Sizing cannot create an edge, but for a given edge it decides whether you pass before you fail.</div>
      <div class="form" style="margin-top:6px">
        <label>Firm / plan<select data-wiz="firmplan">${WIZ.firms.map((f) => `<option value="${esc(f.firm)}|${esc(f.plan)}" ${`${f.firm}|${f.plan}` === sel ? "selected" : ""}>${esc(f.name)}</option>`).join("")}</select></label>
        <label>Win rate (%)<input type="number" data-wiz="win_rate" value="${i.win_rate}" min="1" max="99" step="1"></label>
        <label>Average win (R)<input type="number" data-wiz="avg_win_r" value="${i.avg_win_r}" min="0.2" max="10" step="0.1"></label>
        <label>Trades per day<input type="number" data-wiz="trades_per_day" value="${i.trades_per_day}" min="1" max="10" step="1"></label>
        <label>Costs per trade (R)<input type="number" data-wiz="cost_r" value="${i.cost_r}" min="0" max="1" step="0.01"></label>
        <label>Days you give it<input type="number" data-wiz="days" value="${i.days}" min="5" max="120" step="1"></label></div>
      <div class="dt-tdrow" style="margin-top:6px"><button class="tbtn on" data-wizrun="1">${WIZ.busy ? "SIMULATING…" : "SIMULATE"}</button>
        <button class="tbtn" data-wizpreset="1">${WIZ.presetBusy ? "LOADING THE PLAN… (about 15 s the first time)" : "LOAD THE IN-N-OUT NG PLAN"}</button></div>
      ${WIZ.presetErr ? `<div class="notice">${esc(WIZ.presetErr)}</div>` : ""}</div>
    ${wizPresetBox()}
    ${r ? `<div class="box"><div class="sec">RESULT · ${esc(r.rules.name)} <span class="muted">target ${money(r.rules.target)} · max drawdown ${money(r.rules.max_dd)} (${esc(r.rules.mode.replace("_", " "))})</span></div>
      <div class="tiles">${tile("Expectancy / trade", `${signed(r.expectancy_r, 3)} R`, cls(r.expectancy_r))}${tile("Break-even win rate", `${fx(r.breakeven_win_rate, 1)}%`)}
        ${tile("Edge", esc(r.edge), r.edge === "positive" ? "up" : r.edge === "negative" ? "down" : "warn")}
        ${tile("Best risk / trade", `${best.risk_pct}% (${money(best.risk_usd)})`)}${tile("Daily stop", best.daily_stop_r ? `${best.daily_stop_r} R` : "none")}
        ${tile("Pass", `${fx(best.pass_pct, 0)}%`, "up")}${tile("Fail", `${fx(best.fail_pct, 0)}%`, "down")}${tile("Days to pass", best.median_days_to_pass ?? "—")}</div>
      ${r.notes.map((n) => `<div class="notice" style="margin-top:4px">${esc(n)}</div>`).join("")}
      <div class="dt-row dt-r2b" style="margin-top:6px">
        <div><div class="sec">PASS / FAIL BY RISK PER TRADE <span class="muted">daily stop: ${best.daily_stop_r ? best.daily_stop_r + " R" : "none"}</span></div>${wizChart(rows, r.no_edge_reference)}</div>
        <div><div class="sec">EVERY SETTING <span class="muted">pass / fail %</span></div><table class="tbl"><thead><tr><th>RISK</th><th>NO STOP</th><th>2R STOP</th><th>3R STOP</th></tr></thead><tbody>
          ${r.grid["None"].map((x, k) => `<tr><td class="sym">${x.risk_pct}% (${money(x.risk_usd)})</td>${["None", "2.0", "3.0"].map((g) => { const y = r.grid[g][k];
            const on = y.risk_pct === best.risk_pct && g === ds; return `<td class="${on ? "sel" : ""}"><span class="up">${fx(y.pass_pct, 0)}</span> / <span class="down">${fx(y.fail_pct, 0)}</span></td>`; }).join("")}</tr>`).join("")}
          </tbody></table></div></div></div>` : ""}
  </div>`;
}

function wizPresetBox() {
  const p = WIZ.preset;
  if (!p) return "";
  const e = p.empirical, stale = `${WIZ.inp.firm}|${WIZ.inp.plan}` !== WIZ.presetFor;
  return `<div class="box"><div class="sec">IN-N-OUT NG PLAN · ITS REAL TRADING DAYS REPLAYED <span class="muted">${esc(e.firm)} · ${e.days} days · ${e.paths} random evaluations · before costs</span></div>
    <div class="muted">${esc(p.plan)}. The form above now holds its numbers: ${fx(p.inputs.win_rate, 1)}% winners, average win ${fx(p.inputs.avg_win_r, 2)} R
      (1 R = both legs stopped), ${fx(p.stats.trades_per_day, 1)} trades a day (${p.stats.trades} trades since 2021), costs 0.</div>
    ${stale ? `<div class="notice">You changed the firm: press LOAD THE IN-N-OUT NG PLAN again to replay it under the new rules.</div>` : ""}
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>SIZE</th><th>RISK / TRADE</th><th>PASS</th><th>FAIL</th><th>STILL OPEN</th><th>DAYS TO PASS</th></tr></thead><tbody>
    ${e.rows.map((r) => `<tr><td class="sym">${esc(r.label)}</td><td>${money(r.risk_per_trade_usd)}</td><td class="up">${fx(r.pass_pct, 1)}%</td><td class="down">${fx(r.fail_pct, 1)}%</td>
      <td>${fx(r.open_pct, 1)}%</td><td>${r.median_days ?? "—"}</td></tr>`).join("")}</tbody></table></div>
    <div class="muted">${esc(p.note)} Day rules: stop at +$1,200 or after 5 trades. One tick per leg against every trade lowers the pass rate by about a third.</div></div>`;
}

async function wizPreset() {
  const i = WIZ.inp;
  WIZ.presetBusy = true; WIZ.presetErr = ""; wizRender();
  try {
    const q = new URLSearchParams({ name: "innout_ng", firm: i.firm, plan: i.plan, days: i.days });
    const p = await api(`/api/wizard/preset?${q}`, { timeout: 180000 });
    WIZ.preset = p; WIZ.presetFor = `${i.firm}|${i.plan}`;
    Object.assign(WIZ.inp, { win_rate: p.inputs.win_rate, avg_win_r: p.inputs.avg_win_r, trades_per_day: p.inputs.trades_per_day, cost_r: p.inputs.cost_r });
  } catch (e) { WIZ.presetErr = e.message || String(e); }
  WIZ.presetBusy = false; wizRender();
  if (WIZ.preset) await wizRun();
}

async function wizRun() {
  const i = WIZ.inp;
  WIZ.busy = true; wizRender();
  try {
    const q = new URLSearchParams({ firm: i.firm, plan: i.plan, win_rate: i.win_rate, avg_win_r: i.avg_win_r, trades_per_day: i.trades_per_day, cost_r: i.cost_r, days: i.days });
    WIZ.res = await api(`/api/wizard/plan?${q}`);
  } finally { WIZ.busy = false; wizRender(); }
}

async function wizView(v) {
  setTitle("WIZARD · PROP-EVALUATION PASS PLANNER");
  tools("");
  v.innerHTML = '<div class="pad muted">Loading…</div>';
  const d = await api("/api/wizard");
  WIZ.firms = d.firms;
  WIZ.inp = WIZ.inp || { ...d.defaults };
  wizRender();
  if (WIZ.loadPreset) { WIZ.loadPreset = false; await wizPreset(); return; }
  if (!WIZ.res) await wizRun();
}

VIEWS.CHM = (v) => chmView(v);
VIEWS.WIZ = (v) => wizView(v);

document.addEventListener("click", (ev) => {
  if (S.view === "CHM") {
    const s = ev.target.closest("[data-chmsym]");
    if (s) { CHM.sym = s.dataset.chmsym; CHM.acct.stop = null; chmRender(); }
    const o = ev.target.closest("[data-labopen]");
    if (o && typeof labOpen === "function") { const [m, st] = o.dataset.labopen.split("|"); labOpen(m, st); }
  }
  if (S.view === "WIZ" && ev.target.closest("[data-wizrun]") && !WIZ.busy) wizRun();
  if (S.view === "WIZ" && ev.target.closest("[data-wizpreset]") && !WIZ.presetBusy) wizPreset();
});
document.addEventListener("change", (ev) => {
  const c = ev.target.closest("[data-chm]");
  if (c && S.view === "CHM") {
    const v = parseFloat(c.value);
    CHM.acct[c.dataset.chm] = Number.isFinite(v) && v > 0 ? v : (c.dataset.chm === "stop" ? null : CHM.acct[c.dataset.chm]);
    chmRender();
  }
  const w = ev.target.closest("[data-wiz]");
  if (w && S.view === "WIZ") {
    if (w.dataset.wiz === "firmplan") { const [f, p] = w.value.split("|"); WIZ.inp.firm = f; WIZ.inp.plan = p; }
    else WIZ.inp[w.dataset.wiz] = parseFloat(w.value);
  }
});
