/* Gold Desk (GC): real yields and the dollar, the futures curve and carry, positioning, ETF flow proxy, ratios,
   seasonality and the Fed calendar. Uses deskCurve/deskSeas from crude.js and idxLines from indexdesk.js. */
"use strict";

const GCD = { d: null };

function gcdDrivers() {
  const r = GCD.d.rates, dr = GCD.d.drivers;
  if (!dr || dr.error) return `<div class="box"><div class="sec">MACRO DRIVERS</div><div class="muted">${esc(dr?.error || "")}</div></div>`;
  const L = dr.levels, norm = (a) => { const lo = Math.min(...a), hi = Math.max(...a); return a.map((v) => 100 * (v - lo) / (hi - lo || 1)); };
  const inv = (a) => a.map((v) => 100 - v);
  return `<div class="box"><div class="sec">REAL YIELDS · DOLLAR · GOLD <span class="muted">${esc(GCD.d.yield_source)} · ${r.date}</span></div>
    <div class="tiles">${tile("10y real (TIPS)", `${fx(r.real10, 2)}%`)}${tile("20d Δ real", `${signed(r.real10_chg20d_bp, 0)} bp`, cls(-r.real10_chg20d_bp))}
      ${tile("10y nominal", `${fx(r.nominal10, 2)}%`)}${tile("10y breakeven", `${fx(r.breakeven10, 2)}%`)}${tile("20d Δ breakeven", `${signed(r.breakeven_chg20d_bp, 0)} bp`, cls(r.breakeven_chg20d_bp))}
      ${tile("3m T-bill", `${fx(r.bill3m, 2)}%`)}</div>
    <div class="headline"><span>${esc(dr.reading)}</span></div>
    ${idxLines([norm(L.gold), inv(norm(L.real10)), inv(norm(L.dxy))], ["Gold", "10y real yield (inverted)", "Dollar index (inverted)"], ["var(--warn)", "var(--s1)", "var(--s3)"], 640, 170, () => "")}
    <table class="tbl"><thead><tr><th>DAILY CORRELATION WITH GOLD</th><th>60 DAYS</th><th>250 DAYS</th></tr></thead><tbody>
      <tr><td class="sym">10y real yield</td><td>${fx(dr.corr60_real10, 2)}</td><td>${fx(dr.corr250_real10, 2)}</td></tr>
      <tr><td class="sym">Dollar index</td><td>${fx(dr.corr60_dxy, 2)}</td><td>${fx(dr.corr250_dxy, 2)}</td></tr>
      <tr><td class="sym">10y breakeven (inflation)</td><td>${fx(dr.corr60_breakeven10, 2)}</td><td>${fx(dr.corr250_breakeven10, 2)}</td></tr></tbody></table>
    <div class="muted">Lines are scaled 0–100 over 2 years; yields and the dollar are inverted, so lines moving together = the textbook relationship.
      Last 120 days: +10 bp real yield ≈ ${signed(dr.beta_per_10bp_real, 2)}% gold, +1% dollar ≈ ${signed(dr.beta_per_1pct_dxy, 2)}% gold (joint fit).</div></div>`;
}

function gcdCurve() {
  const c = GCD.d.curve;
  if (!c || c.error) return `<div class="box"><div class="sec">GC CURVE</div><div class="muted">${esc(c?.error || "")}</div></div>`;
  const s = c.summary;
  return `<div class="box"><div class="sec">GC FUTURES CURVE &amp; CARRY <span class="muted">${esc(c.source)} · active months</span></div>
    <div class="tiles">${tile("Trade", s.active || "—")}${tile("First notice", s.active_fnd?.slice(5) || "—")}${tile("Implied financing", `${fx(s.implied_rate_pct, 2)}%`)}
      ${tile("3m T-bill", `${fx(s.bill3m_pct, 2)}%`)}${tile("Bill − implied", `${signed(s.lease_proxy_pct, 2)}%`)}</div>
    ${deskCurve(c, 1)}
    <table class="tbl"><thead><tr><th>CONTRACT</th><th>LAST</th><th>CHG</th><th>VOLUME</th><th>FIRST NOTICE</th><th>LAST TRADE</th></tr></thead><tbody>
      ${c.contracts.map((r) => `<tr${r.code === s.active ? ' class="sel"' : ""}><td class="sym">${r.code}${r.suspect ? ' <span class="muted" title="' + esc(r.suspect) + '">?</span>' : ""}</td><td>${fx(r.last, 1)}</td>
        <td class="${cls(r.chg)}">${signed(r.chg, 1)}</td><td>${r.volume != null ? r.volume.toLocaleString() : "—"}</td><td>${r.first_notice}</td><td>${r.last_trade}</td></tr>`).join("")}</tbody></table>
    <div class="muted">Gold is in contango by roughly the cost of money: the spread between months implies a financing rate. Implied above the bill rate
      means metal is plentiful to borrow; a sharp drop (or backwardation) signals physical tightness. Speculators roll before first notice.</div></div>`;
}

function gcdPositioning() {
  const c = GCD.d.cot, f = GCD.d.flows;
  return `<div class="box"><div class="sec">POSITIONING &amp; FLOWS <span class="muted">CFTC ${c.available ? c.date : ""} · ${esc(c.source || "")}</span></div>
    ${c.available ? `<div class="tiles">${tile("Managed money net", c.mm_net.toLocaleString())}${tile("Week Δ", signed(c.mm_chg, 0), cls(c.mm_chg))}
      ${tile("COT index 3y", fx(c.mm_index_3y, 0))}${tile("Open interest", c.oi.toLocaleString())}</div>
      <div class="headline"><span>${esc(c.reading)}</span></div>
      ${idxLines([c.series.values], ["Managed money net (contracts)"], ["var(--s1)"], 640, 130, (v) => fx(v / 1000, 0) + "k")}` : '<div class="muted">No COT data.</div>'}
    ${f.available ? `<div class="sec" style="margin-top:6px">GLD FLOW PROXY <span class="muted">20-day up-day minus down-day dollar volume · z ${signed(f.z, 2)}</span></div>
      ${idxLines([f.series.values], ["GLD flow pressure, $m (20 days)"], ["var(--s3)"], 640, 120, (v) => fx(v / 1000, 1) + "bn")}
      <div class="muted">Proxy, not reported flows: buying pressure in the biggest gold ETF. Dollar volume $${fx(f.dollar_volume_20d_avg_musd / 1000, 1)}bn/day (20d) vs $${fx(f.dollar_volume_1y_avg_musd / 1000, 1)}bn (1y).</div>` : ""}</div>`;
}

function gcdRatios() {
  const r = GCD.d.ratios, m = GCD.d.market;
  const row = (l, x, nd = 2) => `<tr><td class="sym">${l}</td><td>${fx(x.last, nd)}</td><td class="${cls(x.chg_20d)}">${signed(x.chg_20d, nd)}</td><td>${fx(x.pctile_1y, 0)}</td><td>${fx(x.min_1y, nd)} – ${fx(x.max_1y, nd)}</td></tr>`;
  return `<div class="box"><div class="sec">CROSS-ASSET <span class="muted">${esc(GCD.d.price_source)}</span></div>
    <table class="tbl"><thead><tr><th></th><th>LAST</th><th>20D Δ</th><th>1Y PCTL</th><th>1Y RANGE</th></tr></thead><tbody>
      ${row("Gold (GC)", m.GC, 1)}${row("Silver (SI)", m.SI)}${row("Dollar index", m.DXY)}${row("Gold / silver ratio", r.gold_silver)}${row("Gold / oil ratio", r.gold_oil)}</tbody></table>
    ${idxLines([r.gold_silver_series.values], ["Gold / silver ratio"], ["var(--s4)"], 640, 130, (v) => fx(v, 0))}
    <div class="muted">A rising gold/silver ratio = defensive, haven-led gold demand; a falling ratio = risk-on, industrial metals leading.</div></div>`;
}

function gcdCalendar() {
  const f = GCD.d.fomc, ev = GCD.d.events;
  return `<div class="box"><div class="sec">FED &amp; MACRO CALENDAR <span class="muted">${esc(f.source)}</span></div>
    ${f.next ? `<div class="tiles">${tile("Next FOMC", `${f.next.date.slice(5)} 14:00 ET`)}${tile("In", `${f.next.days} days`)}${tile("Dot plot", f.next.sep ? "YES" : "no")}</div>` : ""}
    <div class="muted" style="margin:4px 0">Upcoming meetings: ${f.upcoming.map((x) => `${x.date}${x.sep ? "*" : ""}`).join(" · ")} <span>(* = projections / dot plot)</span></div>
    ${ev.map((e) => `<div class="dt-ev s${e.stars}"><span class="t">${e.date.slice(5)} ${e.time || ""}</span><span><b>${esc(e.name)}</b> ${starsHtml(e.stars)}${e.estimated ? ' <span class="muted">(date estimated)</span>' : ""}</span></div>`).join("") || '<div class="muted">No scheduled gold events in the next 2 weeks.</div>'}
    <div class="muted">Gold reacts to anything that moves real yields and the dollar: CPI, payrolls, FOMC and the Chair's press conference.</div></div>`;
}

function gcdRender() {
  if (S.view !== "GCD") return;                 // the user moved on while this was loading
  const d = GCD.d, q = d.quote || {}, r = d.rates;
  $("#view").innerHTML = `<div class="dt">
    <div class="tiles">${tile("GC", `${fx(q.last, 1)} <small class="${cls(q.chg_pct)}">${signed(q.chg_pct, 2)}%</small>`)}
      ${tile("10y real", `${fx(r.real10, 2)}%`)}${tile("Dollar index", fx(d.market.DXY.last, 2))}${tile("Gold/silver", fx(d.ratios.gold_silver.last, 1))}
      ${tile("MM net (COT)", d.cot.available ? d.cot.mm_net.toLocaleString() : "—")}${tile("Implied carry", `${fx(d.curve?.summary?.implied_rate_pct, 2)}%`)}
      ${tile("Next FOMC", d.fomc.next ? d.fomc.next.date.slice(5) : "—")}</div>
    <div class="dt-row dt-r2b">${gcdDrivers()}${gcdCurve()}</div>
    <div class="dt-row dt-r2b">${gcdPositioning()}${gcdRatios()}</div>
    <div class="dt-row dt-r2b"><div class="box"><div class="sec">SEASONALITY · GC <span class="muted">${esc(d.seasonality?.source || "")} · continuous front month</span></div>${deskSeas(d.seasonality)}</div>${gcdCalendar()}</div>
  </div>`;
}

VIEWS.GCD = async function (v) {
  setTitle("GOLD DESK · GC · REAL YIELDS · DOLLAR · CURVE · POSITIONING · FED");
  tools(`<button class="tbtn" data-gcdrefresh="1">↻ REFRESH</button>`);
  v.innerHTML = '<div class="pad muted">Loading Treasury real yields, the GC curve and positioning…</div>';
  GCD.d = await api("/api/gold/desk");
  gcdRender();
};

document.addEventListener("click", async (ev) => {
  if (S.view === "GCD" && ev.target.closest("[data-gcdrefresh]")) { GCD.d = await api("/api/gold/desk"); gcdRender(); }
});
