/* CHAMELEON and WIZARD: proprietary intraday signals. These screens show only what customers get: today's signals and
   the hypothetical prop-firm backtest. The methods are not disclosed. */
"use strict";

const PRODUCTS = {
  CHM: { key: "chameleon", name: "CHAMELEON", api: "/api/chameleon",
         blurb: "The primary system, built to pass prop-firm evaluations." },
  WIZ: { key: "wizard", name: "WIZARD", api: "/api/wizard",
         blurb: "A second, independent system (low correlation with CHAMELEON). Strongest when run together with CHAMELEON; see the combined results below." },
};
const CHM = { d: null, firm: null, sig: [], view: "CHM", combo: false };

function chmMonthly(m) {
  const e = Object.entries(m || {});
  if (!e.length) return "";
  const W = 640, H = 150, bw = (W - 40) / e.length, mx = Math.max(...e.map(([, v]) => Math.abs(v)), 1), y0 = H / 2;
  return `<svg viewBox="0 0 ${W} ${H}" class="opt-svg" role="img" aria-label="Monthly hypothetical P&L">
    <line x1="36" x2="${W}" y1="${y0}" y2="${y0}" style="stroke:var(--line)"/>
    ${e.map(([k, v], i) => { const h = (Math.abs(v) / mx) * (H / 2 - 18);
      return `<rect x="${36 + i * bw + 2}" y="${v >= 0 ? y0 - h : y0}" width="${Math.max(2, bw - 4)}" height="${h}" rx="2" style="fill:var(--${v >= 0 ? "up" : "down"})"><title>${k}: ${money(v)}</title></rect>
        <text x="${36 + i * bw + bw / 2}" y="${H - 2}" font-size="9" text-anchor="middle" style="fill:var(--muted)">${k.slice(2)}</text>`; }).join("")}
    <text x="2" y="14" font-size="9" style="fill:var(--muted)">${money(mx)}</text></svg>`;
}

function chmRender() {
  if (S.view !== CHM.view) return;
  const PR = PRODUCTS[CHM.view], combo = CHM.combo && CHM.d.with_chameleon;
  const d = combo ? { ...CHM.d, ...CHM.d.with_chameleon } : CHM.d, firms = Object.keys(d.firms);
  CHM.firm = firms.includes(CHM.firm) ? CHM.firm : firms[0];
  const F = d.firms[CHM.firm], r = F.rules, m = F.metrics, rec = F.frontier.find((x) => x.risk_pct === F.recommended_risk_pct) || F.frontier[0];
  const open = CHM.sig.filter((s) => s.setup === PR.key && (s.status === "PENDING" || s.status === "ACTIVE"));
  const st = CHM.d.status || { live: true }, paused = !st.live;
  $("#view").innerHTML = `<div class="dt">
    ${paused ? `<div class="box"><div class="notice" style="border-color:var(--down)"><b>${PR.name} SIGNALS PAUSED</b> · checked ${esc(st.checked || "")}<br>
      ${esc(st.reason || "")}<br><span class="muted">No live orders are sent while paused. The figures below are the corrected hypothetical backtest, kept for transparency.</span></div></div>` : ""}
    <div class="box"><div class="sec">${PR.name} · PROPRIETARY INTRADAY SIGNAL <span class="muted">ES · NQ · YM · GC · CL · NG · flat every day</span></div>
      <div class="muted">${esc(PR.blurb)} You get the orders (entry, stop, target, expiry) and a suggested size;
        the method stays private. Figures are a hypothetical out-of-sample backtest from ${esc(d.holdout_from)} to ${esc(d.holdout_to)}, after ${esc(d.costs)}.</div>
      <div class="tiles" style="margin-top:6px">${tile("Trades", CHM.d.summary.n)}${tile("Win rate", fx(CHM.d.summary.win_pct, 1) + "%")}${tile("Profit factor", fx(CHM.d.summary.pf, 2))}
        ${tile("Avg trade", `${signed(CHM.d.summary.avg_r, 2)} R`, cls(CHM.d.summary.avg_r))}${tile("Signals / day", fx(CHM.d.summary.trades_per_day, 1))}</div></div>
    <div class="box"><div class="sec">TODAY'S ${PR.name} SIGNALS <span class="muted">${paused ? "paused" : `${open.length} open · also in TRADE SIGNALS`}</span></div>
      ${paused ? '<div class="muted">Paused: no orders until the system passes revalidation.</div>' : open.length ? `<table class="tbl"><thead><tr><th>MARKET</th><th>SIDE</th><th>ORDER</th><th>ENTRY</th><th>STOP</th><th>TARGET</th><th>STATUS</th><th>EXPIRES</th></tr></thead><tbody>
        ${open.map((s) => `<tr><td class="sym">${s.symbol}</td><td class="${s.side > 0 ? "up" : "down"}">${s.direction}</td><td>${s.entry_type.toUpperCase()}</td>
          <td>${px(s.symbol, s.entry)}</td><td>${px(s.symbol, s.stop)}</td><td>${px(s.symbol, s.tp1)}</td><td>${s.status}</td>
          <td>${new Date(s.expires * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</td></tr>`).join("")}</tbody></table>`
        : '<div class="muted">No orders right now. Signals appear during the regular session on qualifying days; many days have none, by design.</div>'}</div>
    <div class="box"><div class="sec">PROP-FIRM BACKTEST${combo ? " · RUN WITH CHAMELEON" : ""} <span class="muted">a new evaluation started on every holdout day, 60 trading days each</span></div>
      ${CHM.d.with_chameleon ? `<div class="dt-tdrow" style="margin-bottom:4px"><button class="tbtn ${combo ? "" : "on"}" data-chmcombo="0">${PR.name} ALONE</button>
        <button class="tbtn ${combo ? "on" : ""}" data-chmcombo="1">WITH CHAMELEON (daily correlation ${fx(CHM.d.with_chameleon.daily_correlation, 2)})</button></div>` : ""}
      <div class="dt-tdrow">${firms.map((k) => `<button class="tbtn ${k === CHM.firm ? "on" : ""}" data-chmfirm="${esc(k)}">${esc(k)}</button>`).join("")}</div>
      <div class="muted" style="margin:4px 0">Target ${money(r.profit_target)} · max drawdown ${money(r.max_drawdown)} (${esc(r.drawdown)}) · daily loss limit ${r.daily_loss_limit ? money(r.daily_loss_limit) : "none"} · max ${r.max_contracts} contracts (firm rules as templates: confirm with your firm)</div>
      <div class="tiles">${tile(paused ? "Risk chosen on 2025 data" : "Recommended risk / trade", `${F.recommended_risk_pct}% (${money(F.recommended_risk_usd)})`)}${tile("Pass rate", fx(rec.pass_pct, 0) + "%", "up")}
        ${tile("Fail rate", fx(rec.fail_pct, 0) + "%", "down")}${tile("Median days to pass", rec.median_days_to_pass ?? "—")}${tile("Net P&L", money(m.net_pnl), cls(m.net_pnl))}
        ${tile("Max drawdown", money(m.max_drawdown), "down")}${tile("Worst day", money(m.worst_day), "down")}${tile("Worst month", money(m.worst_month), "down")}
        ${tile("Profit factor", fx(m.profit_factor, 2))}${tile("Green days", fx(m.green_days_pct, 0) + "%")}</div>
      <div class="dt-row dt-r2b">
        <div><div class="sec">RISK PER TRADE VS OUTCOME</div><table class="tbl"><thead><tr><th>RISK / TRADE</th><th>PASS %</th><th>FAIL %</th><th>STILL OPEN %</th><th>DAYS TO PASS</th></tr></thead><tbody>
          ${F.frontier.map((x) => `<tr class="${x.risk_pct === F.recommended_risk_pct ? "sel" : ""}"><td class="sym">${x.risk_pct}% (${money(x.risk_usd)})</td><td class="up">${fx(x.pass_pct, 0)}</td>
            <td class="down">${fx(x.fail_pct, 0)}</td><td>${fx(x.open_pct, 0)}</td><td>${x.median_days_to_pass ?? "—"}</td></tr>`).join("")}</tbody></table>
          <div class="muted">Recommended size was chosen on earlier data (2025) to maximise the pass rate; the table shows how the holdout behaved at every size.</div></div>
        <div><div class="sec">MONTHLY P&amp;L AT THE RECOMMENDED SIZE</div>${chmMonthly(m.monthly)}</div></div></div>
    <div class="box"><div class="sec">BY MARKET · 1 CONTRACT · HOLDOUT</div>
      <table class="tbl"><thead><tr><th>MARKET</th><th>TRADES</th><th>NET (1 CONTRACT)</th><th>WIN %</th><th>PF</th></tr></thead><tbody>
      ${Object.entries(d.per_market).map(([k, v]) => `<tr><td class="sym">${k}</td><td>${v.trades}</td><td class="${cls(v.net_1_contract)}">${money(v.net_1_contract)}</td><td>${fx(v.win_pct, 0)}</td><td>${fx(v.pf, 2)}</td></tr>`).join("")}</tbody></table></div>
    <div class="box"><div class="notice" style="font-size:10.5px;line-height:1.45">${esc(d.disclaimer)}</div>
      <div class="muted">Trading futures involves substantial risk of loss. Signals are not personalised advice. Past or simulated performance does not guarantee future results.</div></div>
  </div>`;
}

async function prodView(v, view) {
  const PR = PRODUCTS[view];
  setTitle(`${PR.name} · PROPRIETARY SIGNAL · PROP-FIRM BACKTEST`);
  tools("");
  v.innerHTML = `<div class="pad muted">Loading ${PR.name}…</div>`;
  const [d, sig] = await Promise.all([api(PR.api), api("/api/tsignals?status=open").catch(() => [])]);
  Object.assign(CHM, { d, sig, view, combo: false });
  chmRender();
}
VIEWS.CHM = (v) => prodView(v, "CHM");
VIEWS.WIZ = (v) => prodView(v, "WIZ");

document.addEventListener("click", (ev) => {
  if (S.view !== CHM.view) return;
  const f = ev.target.closest("[data-chmfirm]"), c = ev.target.closest("[data-chmcombo]");
  if (f) { CHM.firm = f.dataset.chmfirm; chmRender(); }
  if (c) { CHM.combo = c.dataset.chmcombo === "1"; chmRender(); }
});
