/* Prop backtest: the researched ORB narrow-range strategy on real hourly bars, sized and replayed under each prop
   firm's rules. Pass rates come from starting a fresh evaluation on every out-of-sample day. */
"use strict";

const PB = { d: null, port: "All six", firm: null, risk: 15 };

function pbMonthly(c) {
  const m = Object.entries(c.monthly || {});
  if (!m.length) return "";
  const W = 640, H = 150, bw = (W - 40) / m.length, mx = Math.max(...m.map(([, v]) => Math.abs(v)), 1), y0 = H / 2;
  return `<svg viewBox="0 0 ${W} ${H}" class="opt-svg" role="img" aria-label="Monthly P&L at the selected risk">
    <line x1="36" x2="${W}" y1="${y0}" y2="${y0}" style="stroke:var(--line)"/>
    ${m.map(([k, v], i) => { const h = (Math.abs(v) / mx) * (H / 2 - 18);
      return `<rect x="${36 + i * bw + 2}" y="${v >= 0 ? y0 - h : y0}" width="${Math.max(2, bw - 4)}" height="${h}" rx="2" style="fill:var(--${v >= 0 ? "up" : "down"})"><title>${k}: ${money(v)}</title></rect>
        <text x="${36 + i * bw + bw / 2}" y="${H - 2}" font-size="9" text-anchor="middle" style="fill:var(--muted)">${k.slice(2)}</text>`; }).join("")}
    <text x="2" y="14" font-size="9" style="fill:var(--muted)">${money(mx)}</text>
  </svg>`;
}

function pbRender() {
  if (S.view !== "PB") return;
  const d = PB.d, P = d.portfolios[PB.port], firms = Object.keys(P.by_firm);
  PB.firm = firms.includes(PB.firm) ? PB.firm : firms[0];
  const F = P.by_firm[PB.firm], r = F.rules, row = F.rows.find((x) => x.risk_pct === PB.risk) || F.rows[0], c = row.continuous;
  const best = [...F.rows].sort((a, b) => b.pass_pct - a.pass_pct)[0];
  $("#view").innerHTML = `<div class="dt">
    <div class="box"><div class="sec">RESEARCHED STRATEGY · OPENING-RANGE BREAKOUT, NARROW-RANGE DAYS <span class="muted">real hourly bars · out-of-sample from ${esc(P.oos_from)}</span></div>
      <div class="muted">Range = first session hour. Trade only when it is narrower than most of the last 20 days. Buy a break of the high / sell a break of the low,
        stop at the other side, target 1× the range (indices) or 2× (commodities), otherwise flat at the last session hour. One trade per market per day.
        Crabel (1990); Zarattini &amp; Aziz (2023). Configs were locked on the first 60% of data; every number here is from the untouched last 40%.</div>
      <div class="dt-tdrow" style="margin-top:6px">${Object.keys(d.portfolios).map((k) => `<button class="tbtn ${k === PB.port ? "on" : ""}" data-pbport="${esc(k)}">${esc(k)}</button>`).join("")}
        <span class="muted" style="margin:0 6px">firm</span>${firms.map((k) => `<button class="tbtn ${k === PB.firm ? "on" : ""}" data-pbfirm="${esc(k)}">${esc(k)}</button>`).join("")}</div></div>
    <div class="box"><div class="sec">${esc(PB.firm)} <span class="muted">target ${money(r.target)} · max drawdown ${money(r.max_dd)} ${esc(r.mode.replace("_", " "))} · daily loss limit ${r.dll ? money(r.dll) : "none"} · max ${r.max_contracts} contracts · templates, verify with the firm</span></div>
      <table class="tbl"><thead><tr><th>RISK / TRADE</th><th>AVG SIZE</th><th>PASS %</th><th>FAIL %</th><th>OPEN @60D</th><th>DAYS TO PASS</th><th>NET P&amp;L</th><th>MAX DD</th><th>WORST DAY</th><th>PF</th><th>SHARPE</th></tr></thead><tbody>
      ${F.rows.map((x) => `<tr class="${x.risk_pct === PB.risk ? "sel" : ""}" data-pbrisk="${x.risk_pct}" style="cursor:pointer"><td class="sym">${x.risk_pct}% (${money(x.risk_usd)})</td><td>${fx(x.avg_size_full_eq, 2)}</td>
        <td class="${x.pass_pct >= 50 ? "up" : ""}"><b>${fx(x.pass_pct, 0)}%</b></td><td class="${x.fail_pct >= 40 ? "down" : ""}">${fx(x.fail_pct, 0)}%</td><td>${fx(x.open_pct, 0)}%</td>
        <td>${x.median_days_to_pass ?? "—"}</td><td class="${cls(x.continuous.net_pnl)}">${money(x.continuous.net_pnl)}</td><td>${money(x.continuous.max_drawdown_trade_by_trade)}</td>
        <td class="down">${money(x.continuous.worst_day)}</td><td>${fx(x.continuous.profit_factor, 2)}</td><td>${fx(x.continuous.sharpe_daily_ann, 2)}</td></tr>`).join("")}</tbody></table>
      <div class="muted">Avg size in full-contract equivalents (0.3 = 3 micros). No-edge baseline (same trades, random signs) at 15% risk passes <b>${fx(F.coin_flip_pass_pct_at_15, 0)}%</b>.
        Best pass rate here: ${best.risk_pct}% risk per trade. Click a row for its detail.</div></div>
    <div class="dt-row dt-r2b">
      <div class="box"><div class="sec">AT ${row.risk_pct}% RISK (${money(row.risk_usd)} / TRADE) <span class="muted">continuous trading, no resets</span></div>
        <div class="tiles">${tile("Net P&L", money(c.net_pnl), cls(c.net_pnl))}${tile("Trades", c.trades)}${tile("Win %", fx(c.win_pct, 1))}${tile("Profit factor", fx(c.profit_factor, 2))}
          ${tile("Max drawdown", money(c.max_drawdown_trade_by_trade), "down")}${tile("Max DD (EOD)", money(c.max_drawdown_eod), "down")}${tile("Worst day", money(c.worst_day), "down")}${tile("Best day", money(c.best_day), "up")}
          ${tile("Avg day traded", money(c.avg_day_traded))}${tile("Green days", fx(c.green_days_pct, 0) + "%")}${tile("Losing streak", c.longest_losing_streak_days + " days")}${tile("Worst month", money(c.worst_month), "down")}</div>
        ${pbMonthly(c)}</div>
      <div class="box"><div class="sec">PER MARKET · 1 CONTRACT · OUT-OF-SAMPLE</div>
        <table class="tbl"><thead><tr><th>MKT</th><th>TRADES</th><th>NET</th><th>AVG</th><th>WIN %</th><th>PF</th><th>t</th><th>MAX DD</th><th>RISK/CT</th></tr></thead><tbody>
        ${Object.entries(d.per_market).map(([m, v]) => `<tr><td class="sym">${m}</td><td>${v.oos.n}</td><td class="${cls(v.oos.total)}">${money(v.oos.total)}</td><td>${money(v.oos.avg)}</td>
          <td>${fx(v.oos.win_pct, 0)}</td><td>${fx(v.oos.pf, 2)}</td><td>${fx(v.oos.t, 2)}</td><td>${money(v.oos.max_dd)}</td><td>${money(v.avg_risk_per_contract)}</td></tr>`).join("")}</tbody></table>
        <div class="muted">Per full contract; the account above trades micros (1/10) when a full contract would risk too much.</div></div>
    </div>
    <div class="box"><div class="sec">EVERY STRATEGY TESTED <span class="muted">one config per asset group, chosen in-sample · R = P&amp;L ÷ risk</span></div>
      <table class="tbl"><thead><tr><th>STRATEGY</th><th>GROUP</th><th>IS AVG R (t)</th><th>OOS AVG R (t)</th><th>OOS PF</th><th>CONFIGS OOS+</th><th>SOURCE</th></tr></thead><tbody>
      ${d.strategies.map((x) => `<tr><td class="sym">${esc(x.name)}</td><td>${x.group}</td><td>${fx(x.is.avg_r, 3)} (${fx(x.is.t, 1)})</td>
        <td class="${cls(x.oos.avg_r)}">${fx(x.oos.avg_r, 3)} (${fx(x.oos.t, 1)})</td><td>${fx(x.oos.pf, 2)}</td><td>${Math.round(100 * x.share_oos_positive)}%</td><td class="muted" style="white-space:normal;min-width:220px">${esc(x.cite)}</td></tr>`).join("")}</tbody></table>
      <div class="muted">Only the opening-range breakout held up out-of-sample in both groups. Live signals for it appear in TRADE SIGNALS as "ORB narrow-range (researched)".</div></div>
  </div>`;
}

VIEWS.PB = async function (v) {
  setTitle("PROP BACKTEST · RESEARCHED INTRADAY STRATEGY · TOPSTEP / APEX / TPT RULES");
  tools(`<button class="tbtn" data-pbrun="1">↻ RE-RUN ON LATEST DATA</button>`);
  v.innerHTML = '<div class="pad muted">Loading the prop backtest…</div>';
  PB.d = await api("/api/research/prop");
  pbRender();
};

document.addEventListener("click", async (ev) => {
  if (S.view !== "PB") return;
  const t = ev.target;
  const port = t.closest("[data-pbport]"), firm = t.closest("[data-pbfirm]"), risk = t.closest("[data-pbrisk]");
  if (port) { PB.port = port.dataset.pbport; return pbRender(); }
  if (firm) { PB.firm = firm.dataset.pbfirm; return pbRender(); }
  if (risk) { PB.risk = +risk.dataset.pbrisk; return pbRender(); }
  if (t.closest("[data-pbrun]")) {
    toast("PROP BACKTEST", "Re-running on the latest hourly bars (about 10 seconds)…");
    try { PB.d = await api("/api/research/prop/run", { method: "POST" }); pbRender(); } catch (e) { toast("PROP BACKTEST", e.message); }
  }
});
