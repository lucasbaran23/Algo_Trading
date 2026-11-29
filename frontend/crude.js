/* Crude Oil Desk (CL): EIA weekly petroleum vs the 5-year range, the real futures curve, crack spreads, Brent-WTI,
   EIA's world balance forecast, seasonality and the report calendar. Helpers here (deskBand, deskCurve, deskSeas)
   are reused by the Gold Desk. */
"use strict";

const CLD = { d: null };

function deskBand(b, H = 170) {      // seasonal chart: 5-year min-max band, 5-year average, last year, this year
  const W = 520, pad = 30, n = b.weeks.length;
  const all = [...b.min5, ...b.max5, ...b.current, ...b.last_year].filter((v) => v != null);
  if (!all.length) return '<div class="muted">No data.</div>';
  const lo = Math.min(...all), hi = Math.max(...all);
  const x = (i) => pad + (i / (n - 1)) * (W - pad - 6), y = (v) => 6 + (1 - (v - lo) / (hi - lo || 1)) * (H - 24);
  const line = (arr) => arr.map((v, i) => v == null ? null : `${x(i)},${y(v)}`).filter(Boolean).join(" ");
  const upper = b.max5.map((v, i) => v == null ? null : `${x(i)},${y(v)}`).filter(Boolean);
  const lower = b.min5.map((v, i) => v == null ? null : `${x(i)},${y(v)}`).filter(Boolean).reverse();
  const mticks = [1, 5, 9, 14, 18, 22, 27, 31, 36, 40, 44, 48].map((w, k) => `<text x="${x(w - 1)}" y="${H - 4}" font-size="9" style="fill:var(--muted)">${MON[k]}</text>`).join("");
  return `<svg viewBox="0 0 ${W} ${H}" class="opt-svg" role="img" aria-label="${esc(b.label)} by week of year versus the 5-year range">
    <polygon points="${[...upper, ...lower].join(" ")}" style="fill:var(--surface-2);opacity:.9"/>
    <polyline fill="none" stroke-width="1.4" stroke-dasharray="4 3" style="stroke:var(--muted)" points="${line(b.avg5)}"/>
    <polyline fill="none" stroke-width="1.4" style="stroke:var(--s3);opacity:.8" points="${line(b.last_year)}"/>
    <polyline fill="none" stroke-width="2.2" style="stroke:var(--s1)" points="${line(b.current)}"/>
    <text x="2" y="${y(hi) + 8}" font-size="9" style="fill:var(--muted)">${fx(hi, 0)}</text><text x="2" y="${y(lo)}" font-size="9" style="fill:var(--muted)">${fx(lo, 0)}</text>${mticks}
  </svg><div class="legend"><span><i style="background:var(--s1)"></i>${b.year}</span><span><i style="background:var(--s3)"></i>${b.year - 1}</span>
    <span><i style="background:var(--muted)"></i>5-yr avg</span><span><i style="background:var(--surface-2)"></i>5-yr range ${b.range_years[0] || ""}–${b.range_years[b.range_years.length - 1] || ""}</span></div>`;
}

function deskCurve(c, nd = 2) {      // futures strip as bars with the change on the day
  const v = c.contracts.filter((r) => r.last);
  if (!v.length) return '<div class="muted">No contract quotes.</div>';
  const W = 640, H = 170, bw = (W - 40) / v.length, lo = Math.min(...v.map((r) => r.last)) * 0.995, hi = Math.max(...v.map((r) => r.last)) * 1.002;
  const y = (p) => 8 + (1 - (p - lo) / (hi - lo || 1)) * (H - 34);
  return `<svg viewBox="0 0 ${W} ${H}" class="opt-svg" role="img" aria-label="Futures curve by contract month">
    ${v.map((r, i) => `<rect x="${36 + i * bw + 1}" y="${y(r.last)}" width="${Math.max(2, bw - 3)}" height="${H - 26 - y(r.last)}" rx="2" style="fill:var(--${i === 0 ? "s1" : "s4"});opacity:${i === 0 ? 1 : 0.75}">
      <title>${r.code} ${r.label}: ${fx(r.last, nd)} (${signed(r.chg_pct, 2)}% today) · last trade ${r.last_trade}</title></rect>
      ${i % 2 === 0 || v.length < 14 ? `<text x="${36 + i * bw + bw / 2}" y="${H - 14}" font-size="9" text-anchor="middle" style="fill:var(--muted)">${r.label}</text>` : ""}`).join("")}
    <text x="2" y="${y(hi) + 8}" font-size="9" style="fill:var(--muted)">${fx(hi, nd)}</text><text x="2" y="${y(lo)}" font-size="9" style="fill:var(--muted)">${fx(lo, nd)}</text>
  </svg>`;
}

function deskSeas(s) {               // month-of-year returns and this year's path vs the average year
  if (!s || s.error) return `<div class="muted">${esc(s?.error || "No history")}</div>`;
  const mx = Math.max(...s.months.map((m) => Math.abs(m.avg_pct)), 0.5);
  const p = s.path;
  return `<table class="tbl"><thead><tr><th>MONTH</th><th>AVG</th><th>MEDIAN</th><th>% UP</th><th>YEARS</th></tr></thead><tbody>
    ${s.months.map((m) => `<tr${s.this_month && m.month === s.this_month.month ? ' class="sel"' : ""}><td class="sym">${m.label}</td>
      <td style="${ngHeat(m.avg_pct, mx)}" class="${cls(m.avg_pct)}">${signed(m.avg_pct, 1)}%</td><td>${signed(m.median_pct, 1)}%</td><td>${fx(m.up_pct, 0)}%</td><td>${m.years}</td></tr>`).join("")}
  </tbody></table>
  ${idxLines([p.avg, p.current], [`Average year (${p.years} yrs)`, String(p.year)], ["var(--muted)", "var(--s1)"], 520, 150, (v) => signed(v, 0) + "%")}
  <div class="muted">Year-to-date % change from the first trading day. Seasonality is a tendency, not a signal: weight it below inventories and the curve.</div>`;
}

function cldReport() {
  const r = CLD.d.report, by = Object.fromEntries(r.rows.map((x) => [x.key, x]));
  const f = (x, k) => x.kind === "stock" ? `${signed(x[k], 1)} mb` : x.unit === "%" ? `${signed(x[k], 1)} pts` : `${signed(x[k], 0)} kb/d`;
  const val = (x) => x.kind === "stock" ? `${fx(x.value, 1)} mb` : x.unit === "%" ? `${fx(x.value, 1)}%` : `${fx(x.value, 0)} kb/d`;
  return `<div class="box"><div class="sec">EIA WEEKLY PETROLEUM · WEEK ENDING ${r.week} <span class="muted">${esc(CLD.d.weekly_source)}${r.total_draw_mb != null ? ` · crude + gasoline + distillate ${signed(r.total_draw_mb, 1)} mb` : ""}</span></div>
    <ul class="dt-bullets">${r.reading.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>
    <table class="tbl"><thead><tr><th>SERIES</th><th>LATEST</th><th>WEEK Δ</th><th>VS LAST YEAR</th><th>VS 5-YR AVG</th></tr></thead><tbody>
    ${r.rows.map((x) => { const draw = x.kind === "stock" ? -1 : 1;
      return `<tr><td class="sym">${esc(x.label)}</td><td>${val(x)}</td><td class="${x.key === "spr" || x.kind !== "stock" ? "" : cls(draw * x.chg)}">${f(x, "chg")}</td>
        <td>${f(x, "vs_year_ago")}</td><td class="${x.kind === "stock" && x.key !== "spr" ? cls(-x.vs_5y) : ""}">${f(x, "vs_5y")}${x.vs_5y_pct != null && x.kind === "stock" ? ` <span class="muted">(${signed(x.vs_5y_pct, 1)}%)</span>` : ""}</td></tr>`; }).join("")}
    </tbody></table>
    <div class="muted">Stocks in million barrels; flows in thousand barrels/day. Green = bullish for price (a draw, or stocks below normal). ${by.cushing ? `Cushing's operational floor is roughly 20 mb.` : ""}</div></div>`;
}

function cldCracks() {
  const k = CLD.d.cracks;
  if (!k || k.error) return `<div class="box"><div class="sec">CRACK SPREADS</div><div class="muted">${esc(k?.error || "")}</div></div>`;
  const s = k.stats, row = (l, x, u = "$") => `<tr><td class="sym">${l}</td><td>${u}${fx(x.last, 2)}</td><td class="${cls(x.chg_20d)}">${signed(x.chg_20d, 2)}</td><td>${fx(x.pctile_1y, 0)}</td><td>${fx(x.min_1y, 2)} – ${fx(x.max_1y, 2)}</td></tr>`;
  return `<div class="box"><div class="sec">REFINING MARGINS &amp; BRENT–WTI <span class="muted">${esc(k.source)} · ${k.asof} · $/bbl</span></div>
    <div class="headline"><span>${esc(k.reading)}</span></div>
    ${idxLines([k.series.crack_321.values, k.series.brent_wti.values], ["3-2-1 crack", "Brent − WTI"], ["var(--s1)", "var(--s3)"], 640, 160, (v) => "$" + fx(v, 0))}
    <table class="tbl"><thead><tr><th>SPREAD</th><th>LAST</th><th>20D Δ</th><th>1Y PCTL</th><th>1Y RANGE</th></tr></thead><tbody>
      ${row("3-2-1 crack", s.crack_321)}${row("Gasoline crack (RBOB − WTI)", s.gasoline_crack)}${row("Distillate crack (ULSD − WTI)", s.distillate_crack)}
      ${row("Brent − WTI", s.brent_wti)}${row("ULSD / RBOB ratio", s.ho_rb_ratio, "")}</tbody></table>
    <div class="muted">Legs: WTI $${fx(k.legs.CL, 2)} · RBOB $${fx(k.legs.RB_gal, 4)}/gal ($${fx(k.legs.RB_bbl, 2)}/bbl) · ULSD $${fx(k.legs.HO_gal, 4)}/gal ($${fx(k.legs.HO_bbl, 2)}/bbl) · Brent $${fx(k.legs.BZ, 2)}.
      A wide Brent–WTI spread pulls U.S. crude into exports (supports WTI); a narrow one keeps barrels at home.</div></div>`;
}

function cldCurve() {
  const c = CLD.d.curve;
  if (!c || c.error) return `<div class="box"><div class="sec">FUTURES CURVE</div><div class="muted">${esc(c?.error || "")}</div></div>`;
  const s = c.summary;
  return `<div class="box"><div class="sec">CL FUTURES CURVE <span class="muted">${esc(c.source)} · front ${s.front} (last trade ${s.front_last_trade})</span></div>
    <div class="tiles">${tile("Structure", s.shape || "—", s.shape === "BACKWARDATION" ? "up" : s.shape === "CONTANGO" ? "down" : "")}${tile("M1 − M2", signed(s.m1_m2, 2))}
      ${tile("M1 − M6", signed(s.m1_m6, 2))}${tile("M1 − M12", signed(s.m1_m12, 2))}${tile(`Dec–Dec ${s.dec_codes?.join("/") || ""}`, signed(s.dec_dec, 2))}${tile("Next-year strip", fx(s.cal_strip_next, 2))}</div>
    ${deskCurve(c)}
    <div class="muted">Backwardation (front above deferred) = tight prompt supply, inventories drawing; contango = surplus, storage paid to hold barrels.
      CL trading ends 3 business days before the 25th of the month before delivery.</div></div>`;
}

function cldBalance() {
  const b = CLD.d.balance;
  if (!b || b.error) return `<div class="box"><div class="sec">EIA BALANCE</div><div class="muted">${esc(b?.error || "")}</div></div>`;
  const w = b.world, fcI = w.findIndex((r) => r.forecast);
  const W = 640, H = 160, n = w.length, vals = w.map((r) => r.surplus).filter((v) => v != null), mx = Math.max(...vals.map(Math.abs), 0.5);
  const bw = (W - 40) / n, y0 = H / 2 - 6, sc = (v) => (v / mx) * (H / 2 - 18);
  const bars = w.map((r, i) => r.surplus == null ? "" : `<rect x="${36 + i * bw}" y="${r.surplus >= 0 ? y0 - sc(r.surplus) : y0}" width="${Math.max(1, bw - 1.5)}" height="${Math.abs(sc(r.surplus))}"
    style="fill:var(--${r.surplus >= 0 ? "down" : "up"});opacity:${r.forecast ? 0.55 : 0.9}"><title>${r.month}${r.forecast ? " (forecast)" : ""}: ${signed(r.surplus, 2)} mb/d · supply ${fx(r.world_supply, 2)} · demand ${fx(r.world_demand, 2)}</title></rect>`).join("");
  const last = (arr, k) => [...arr].reverse().find((r) => !r.forecast && r[k] != null);
  const us = last(b.us, "us_production"), p = b.prices.filter((r) => r.forecast).slice(0, 13);
  return `<div class="box"><div class="sec">WORLD OIL BALANCE · EIA STEO <span class="muted">${esc(b.source)} · ${esc(b.forecast_date || "")} · supply − demand, mb/d</span></div>
    ${b.reading ? `<div class="headline"><span>${esc(b.reading)}</span></div>` : ""}
    <svg viewBox="0 0 ${W} ${H}" class="opt-svg" role="img" aria-label="World oil surplus or deficit by month, history and forecast">
      <line x1="36" x2="${W}" y1="${y0}" y2="${y0}" style="stroke:var(--line)"/>${bars}
      ${fcI > 0 ? `<line x1="${36 + fcI * bw}" x2="${36 + fcI * bw}" y1="4" y2="${H - 14}" stroke-dasharray="3 3" style="stroke:var(--ink-2)"/><text x="${36 + fcI * bw + 4}" y="12" font-size="10" style="fill:var(--ink-2)">forecast →</text>` : ""}
      <text x="2" y="14" font-size="9" style="fill:var(--muted)">+${fx(mx, 1)}</text><text x="2" y="${H - 16}" font-size="9" style="fill:var(--muted)">−${fx(mx, 1)}</text>
      <text x="36" y="${H - 2}" font-size="9" style="fill:var(--muted)">${w[0]?.month}</text><text x="${W - 4}" y="${H - 2}" font-size="9" text-anchor="end" style="fill:var(--muted)">${w[n - 1]?.month}</text>
    </svg>
    <div class="kv"><span>U.S. crude production (${us?.month})</span><span>${fx(us?.us_production, 2)} mb/d · Permian ${fx(us?.permian, 2)}</span>
      <span>EIA price path (WTI / Brent)</span><span>${p.filter((_, i) => i % 3 === 0).map((r) => `${r.month}: $${fx(r.wti, 0)} / $${fx(r.brent, 0)}`).join(" · ")}</span></div>
    <div class="muted">Red bars = surplus (stocks build, bearish), green = deficit. Lighter bars are EIA's forecast; it is revised every month.</div></div>`;
}

function cldFlows() {
  const f = CLD.d.flows;
  if (!f.production) return "";
  return `<div class="box"><div class="sec">FLOWS · 3 YEARS <span class="muted">weekly, thousand barrels/day</span></div>
    ${idxLines([f.production.values, f.imports.values, f.exports.values], ["Production", "Imports", "Exports"], ["var(--s1)", "var(--s3)", "var(--s2)"], 640, 160, (v) => fx(v, 0))}
    ${f.refinery_util ? idxLines([f.refinery_util.values], ["Refinery utilization %"], ["var(--s4)"], 640, 110, (v) => fx(v, 0) + "%") : ""}</div>`;
}

function cldCalendar() {
  const c = CLD.d.calendar;
  if (!c || c.error) return "";
  return `<div class="box"><div class="sec">REPORT CALENDAR <span class="muted">ET · next 2 weeks</span></div>
    <div class="tiles">${tile("Next API", `${c.next_api.date.slice(5)} ${c.next_api.time}`)}${tile("Next EIA", `${c.next_eia.date.slice(5)} ${c.next_eia.time}`)}</div>
    ${c.events.map((e) => `<div class="dt-ev s${e.stars}"><span class="t">${e.date.slice(5)} ${e.time || ""}</span><span><b>${esc(e.name)}</b> ${starsHtml(e.stars)}${e.estimated ? ' <span class="muted">(date estimated)</span>' : ""}</span></div>`).join("")}
    <div class="muted">${esc(c.note)}</div></div>`;
}

function cldRender() {
  if (S.view !== "CLD") return;                 // the user moved on while this was loading
  const d = CLD.d, q = d.quote || {}, r = Object.fromEntries(d.report.rows.map((x) => [x.key, x]));
  const v = $("#view");
  v.innerHTML = `<div class="dt">
    <div class="tiles">${tile("CL", `${fx(q.last, 2)} <small class="${cls(q.chg_pct)}">${signed(q.chg_pct, 2)}%</small>`)}
      ${tile("Crude stocks vs 5-yr", `${signed(r.crude?.vs_5y_pct, 1)}%`, cls(-(r.crude?.vs_5y_pct || 0)))}${tile("Cushing", `${fx(r.cushing?.value, 1)} mb`)}
      ${tile("Refinery util.", `${fx(r.refinery_util?.value, 1)}%`)}${tile("3-2-1 crack", `$${fx(d.cracks?.stats?.crack_321?.last, 2)}`)}
      ${tile("Brent − WTI", `$${fx(d.cracks?.stats?.brent_wti?.last, 2)}`)}${tile("M1 − M2", signed(d.curve?.summary?.m1_m2, 2))}
      ${tile("Next EIA", d.calendar?.next_eia?.date?.slice(5) || "—")}</div>
    <div class="dt-row dt-r2b">${cldReport()}${cldCurve()}</div>
    <div class="dt-row dt-r2b">${Object.values(d.bands).map((b) => `<div class="box"><div class="sec">${esc(b.label.toUpperCase())} <span class="muted">million bbl, by week</span></div>${deskBand(b)}</div>`).join("")}</div>
    <div class="dt-row dt-r2b">${cldCracks()}${cldBalance()}</div>
    <div class="dt-row dt-r2b">${cldFlows()}<div class="box"><div class="sec">SEASONALITY · CL <span class="muted">${esc(d.seasonality?.source || "")} · roll-adjusted continuous</span></div>${deskSeas(d.seasonality)}</div></div>
    ${cldCalendar()}
    ${Object.keys(d.errors || {}).length ? `<div class="notice">Some EIA series failed: ${esc(Object.keys(d.errors).join(", "))}</div>` : ""}
  </div>`;
}

VIEWS.CLD = async function (v) {
  setTitle("CRUDE OIL DESK · CL · EIA WEEKLY · CURVE · CRACKS · BALANCE");
  tools(`<button class="tbtn" data-cldrefresh="1">↻ REFRESH</button>`);
  v.innerHTML = '<div class="pad muted">Loading EIA weekly petroleum, the CL curve and crack spreads…</div>';
  CLD.d = await api("/api/crude/desk");
  cldRender();
};

document.addEventListener("click", async (ev) => {
  if (S.view === "CLD" && ev.target.closest("[data-cldrefresh]")) { CLD.d = await api("/api/crude/desk"); cldRender(); }
});
