/* Index Desk: YM / ES / NQ. Dow 30 internals (price weights, who moves the Dow, scenarios, risk, correlation),
   how the three index futures move together and apart, volatility indices and company news. */
"use strict";

const IDX = { d: null, mi: null, sc: null, rows: [["UNH", -5], ["", 0], ["", 0]] };

function idxBars(w) {          // who's moving the Dow today: diverging bars in Dow points
  const rows = [...w].sort((a, b) => b.points - a.points);
  const W = 640, rh = 15, H = rows.length * rh + 10, mid = 330, mx = Math.max(...rows.map((r) => Math.abs(r.points)), 1);
  const sc = (v) => (v / mx) * 240;
  return `<svg viewBox="0 0 ${W} ${H}" class="opt-svg" role="img" aria-label="Dow points contributed by each member today">
    <line x1="${mid}" x2="${mid}" y1="0" y2="${H}" style="stroke:var(--line)"/>
    ${rows.map((r, i) => { const y = 5 + i * rh, x = r.points >= 0 ? mid : mid + sc(r.points);
      return `<rect x="${x}" y="${y}" width="${Math.max(1, Math.abs(sc(r.points)))}" height="${rh - 4}" rx="2" style="fill:var(--${r.points >= 0 ? "up" : "down"})"><title>${r.ticker}: ${signed(r.chg_pct, 2)}% = ${signed(r.points, 1)} Dow pts</title></rect>
        <text x="${r.points >= 0 ? mid - 6 : mid + 6}" y="${y + 10}" font-size="10" text-anchor="${r.points >= 0 ? "end" : "start"}" style="fill:var(--ink-2)">${r.ticker}</text>
        <text x="${r.points >= 0 ? mid + sc(r.points) + 4 : mid + sc(r.points) - 4}" y="${y + 10}" font-size="10" text-anchor="${r.points >= 0 ? "start" : "end"}" style="fill:var(--muted)">${signed(r.points, 0)}</text>`; }).join("")}
  </svg>`;
}

function idxLines(series, labels, colors, W = 640, H = 180, fmt = (v) => fx(v, 2)) {
  const all = series.flat().filter((v) => v != null);
  if (!all.length) return "";
  const lo = Math.min(...all), hi = Math.max(...all), n = Math.max(...series.map((s) => s.length));
  const x = (i) => 40 + (i / Math.max(1, n - 1)) * (W - 48), y = (v) => 8 + (1 - (v - lo) / (hi - lo || 1)) * (H - 26);
  return `<svg viewBox="0 0 ${W} ${H}" class="opt-svg" role="img" aria-label="${esc(labels.join(", "))}">
    ${lo < 0 && hi > 0 ? `<line x1="40" x2="${W - 8}" y1="${y(0)}" y2="${y(0)}" style="stroke:var(--line)"/>` : ""}
    ${series.map((s, k) => `<polyline fill="none" stroke-width="1.8" style="stroke:${colors[k]}" points="${s.map((v, i) => v == null ? null : `${x(i)},${y(v)}`).filter(Boolean).join(" ")}"/>`).join("")}
    <text x="4" y="${y(hi) + 4}" font-size="9" style="fill:var(--muted)">${fmt(hi)}</text><text x="4" y="${y(lo)}" font-size="9" style="fill:var(--muted)">${fmt(lo)}</text>
  </svg><div class="legend">${labels.map((l, k) => `<span><i style="background:${colors[k]}"></i>${esc(l)}</span>`).join("")}</div>`;
}

function idxHeat(c) {
  const n = c.tickers.length, cell = 17, pad = 44, W = pad + n * cell + 4;
  const col = (v) => v >= 0 ? `rgb(var(--up-rgb) / ${Math.min(1, v) * 0.85})` : `rgb(var(--down-rgb) / ${Math.min(1, -v) * 0.85})`;
  return `<svg viewBox="0 0 ${W} ${W}" class="opt-svg" role="img" aria-label="Correlation of daily returns between Dow members, grouped by sector">
    ${c.tickers.map((t, i) => `<text x="${pad - 3}" y="${pad + i * cell + 12}" font-size="9" text-anchor="end" style="fill:var(--ink-2)">${t}</text>
      <text x="${pad + i * cell + 9}" y="${pad - 4}" font-size="9" text-anchor="start" transform="rotate(-60 ${pad + i * cell + 9} ${pad - 4})" style="fill:var(--ink-2)">${t}</text>`).join("")}
    ${c.matrix.map((row, i) => row.map((v, j) => `<rect x="${pad + j * cell}" y="${pad + i * cell}" width="${cell - 1}" height="${cell - 1}" style="fill:${i === j ? "var(--surface-2)" : col(v)}"><title>${c.tickers[i]} / ${c.tickers[j]}: ${fx(v, 2)}</title></rect>`).join("")).join("")}
  </svg>`;
}

function idxScenario() {
  const d = IDX.d, opts = d.weights.map((w) => w.ticker).sort();
  const s = IDX.sc;
  return `<div class="box"><div class="sec">WHAT IF… <span class="muted">move some members, see the Dow</span></div>
    <form id="idxForm">${IDX.rows.map(([t, v], i) => `<div class="gs-ctl" style="margin-bottom:4px"><select data-idxt="${i}"><option value="">—</option>${opts.map((o) => `<option ${o === t ? "selected" : ""}>${o}</option>`).join("")}</select>
      <input data-idxv="${i}" type="number" step="0.5" value="${v}" style="width:80px"> %</div>`).join("")}
      <div class="row-actions"><button class="tbtn on" type="submit">CALCULATE</button>
        <button class="tbtn" type="button" data-idxpre="UNH:-5">UNH −5%</button><button class="tbtn" type="button" data-idxpre="GS:3,JPM:2,AXP:2">Banks rally</button>
        <button class="tbtn" type="button" data-idxpre="NVDA:4,MSFT:2,AAPL:2,CRM:2">Tech rally</button><button class="tbtn" type="button" data-idxpre="CAT:-4,HON:-2,MMM:-2,BA:-3">Industrials sell-off</button></div></form>
    ${s ? `<div class="tiles">${tile("Direct", `${signed(s.direct_points, 0)} pts (${signed(s.dow_pct_direct, 2)}%)`, cls(s.direct_points))}
        ${tile("With co-movement", `${signed(s.total_points, 0)} pts (${signed(s.dow_pct_total, 2)}%)`, cls(s.total_points))}
        ${tile("Per YM ($5/pt)", money(s.usd_per_ym_contract), cls(s.total_points))}${tile("Per MYM ($0.50/pt)", money(s.usd_per_mym_contract), cls(s.total_points))}</div>
      <div class="muted">Members that typically follow: ${s.followers.map((f) => `${f.ticker} ${signed(f.move_pct, 1)}% (${signed(f.points, 0)})`).join(" · ")}</div>
      <div class="muted">${esc(s.note)}</div>` : ""}</div>`;
}

function idxRender() {
  const v = $("#view"), d = IDX.d;
  if (!v || S.view !== "IDX" || !d) return;
  const r = d.relations, t = d.today, vol = d.vol, dv = d.divisor, f = d.futures, ic = d.intraday_corr || {};
  const fut = (s) => f[s] ? `<span class="tbtn">${s} <b>${px(s, f[s].last)}</b> <span class="${cls(f[s].chg_pct)}">${signed(f[s].chg_pct, 2)}%</span></span>` : "";
  const risk = Object.fromEntries(d.risk_share.map((x) => [x.ticker, x.risk_pct]));
  const sameUp = r.sign_table.up.up, opp = r.sign_table.up.down + r.sign_table.down.up;
  v.innerHTML = `<div class="dt">
    <div class="dt-head"><div class="dt-title"><div class="dt-sym">YM · ES · NQ<span>U.S. index futures desk · Dow 30 internals</span></div>
      <div class="headline">${fut("YM")}${fut("ES")}${fut("NQ")}<span class="badge ${d.source === "SIM" ? "sim" : "live"}">${esc(d.source)}</span></div></div>
      <div class="dt-badges"><span class="bias ${r.rotation.z > 1 ? "b-down" : r.rotation.z < -1 ? "b-up" : "b-flat"}">${esc(r.rotation.label)}</span>
        ${t?.divergent ? '<span class="bias b-down">DOW / NASDAQ DIVERGING TODAY</span>' : ""}</div></div>
    <div id="idxInt">${IDX.mi ? idxInternals() : '<div class="box muted">Loading ES / NQ internals (S&amp;P 500 and Nasdaq-100 members)…</div>'}</div>
    <div class="tiles">
      ${t ? tile("Today Dow / S&P / Nasdaq", `<span class="${cls(t.chg_pct.DJI)}">${signed(t.chg_pct.DJI, 2)}</span> / <span class="${cls(t.chg_pct.SPX)}">${signed(t.chg_pct.SPX, 2)}</span> / <span class="${cls(t.chg_pct.NDX)}">${signed(t.chg_pct.NDX, 2)}</span>%`) : ""}
      ${t ? tile("Nasdaq minus Dow today", `${signed(t.nasdaq_minus_dow_pct, 2)}% (z ${signed(t.spread_z, 1)})`) : ""}
      ${tile("$1 in any member", `${fx(dv.points_per_dollar, 2)} Dow pts`)}${tile("Member list check", dv.explained_pct != null ? `${fx(dv.explained_pct, 0)}% of today's move` : "ok", dv.explained_pct != null && (dv.explained_pct < 85 || dv.explained_pct > 115) ? "down" : "")}
      ${tile("Dow per 1% Nasdaq", `${fx(r.beta.dow_per_nasdaq_60, 2)}% (60d)`)}${tile("Opposite-direction days", `${fx(r.opposite_pct.last_20, 0)}% (20d) · ${fx(r.opposite_pct.last_250, 0)}% (1y)`)}
      ${["VXD", "VIX", "VXN"].filter((k) => vol[k]).map((k) => tile(`${k} · implied day`, `${fx(vol[k].last, 1)} (P${fx(vol[k].pct_1y, 0)}) · ±${fx(vol[k].implied_day_move_pts, 0)} pts`)).join("")}
    </div>
    <div class="dt-row dt-r2b">
      <div class="box"><div class="sec">WHO'S MOVING THE DOW TODAY <span class="muted">Dow points per member · price-weighted: a $1 move in any stock = ${fx(dv.points_per_dollar, 2)} pts</span></div>${idxBars(d.weights)}
        ${dv.actual_points != null ? `<div class="muted">Members add up to ${signed(dv.explained_points, 0)} pts vs the Dow's ${signed(dv.actual_points, 0)} (${esc(dv.note)})</div>` : ""}</div>
      <div>${idxScenario()}
        <div class="box"><div class="sec">WHERE THE DOW'S RISK COMES FROM <span class="muted">share of daily variance, 60 days</span></div>
          <table class="tbl"><thead><tr><th>MEMBER</th><th>WEIGHT</th><th>RISK SHARE</th><th>1% MOVE =</th></tr></thead><tbody>
          ${d.risk_share.slice(0, 8).map((x) => { const w = d.weights.find((y) => y.ticker === x.ticker); return `<tr><td class="sym">${x.ticker}</td><td>${fx(x.weight_pct, 1)}%</td><td><b>${fx(x.risk_pct, 1)}%</b></td><td>${fx(w?.pts_per_1pct, 1)} pts</td></tr>`; }).join("")}
          </tbody></table><div class="muted">A high-priced, volatile member carries more of the Dow's risk than its weight suggests.</div></div></div>
    </div>
    <div class="box"><div class="sec">DOW 30 · PRICE WEIGHTS <span class="muted">sorted by weight · RV = 20-day realized volatility; typical day = 1 realized-vol day in Dow points</span></div>
      <table class="tbl"><thead><tr><th>MEMBER</th><th>SECTOR</th><th>PRICE</th><th>WEIGHT</th><th>TODAY</th><th>DOW PTS</th><th>1% =</th><th>RV 20D</th><th>TYPICAL DAY</th><th>RISK SHARE</th></tr></thead><tbody>
      ${d.weights.map((w) => `<tr><td class="sym">${w.ticker} <span class="muted">${esc(w.name)}</span></td><td>${esc(w.sector)}</td><td>${fx(w.price, 2)}</td><td>${fx(w.weight_pct, 2)}%</td>
        <td class="${cls(w.chg_pct)}">${signed(w.chg_pct, 2)}%</td><td class="${cls(w.points)}"><b>${signed(w.points, 1)}</b></td><td>${fx(w.pts_per_1pct, 1)}</td><td>${fx(w.rv20_pct, 0)}%</td>
        <td>±${fx(w.exp_day_move_pts, 0)}</td><td>${fx(risk[w.ticker], 1)}%</td></tr>`).join("")}
      </tbody></table></div>
    <div class="dt-row dt-r2b">
      <div class="box"><div class="sec">YM vs NQ vs ES · ROLLING 20-DAY CORRELATION <span class="muted">daily returns of the cash indices · 1 year</span></div>
        ${idxLines([r.rolling.DJI_NDX.c20, r.rolling.DJI_SPX.c20, r.rolling.SPX_NDX.c20], [`Dow–Nasdaq (now ${fx(r.rolling.DJI_NDX.now20, 2)})`, `Dow–S&P (${fx(r.rolling.DJI_SPX.now20, 2)})`, `S&P–Nasdaq (${fx(r.rolling.SPX_NDX.now20, 2)})`], ["var(--s2)", "var(--s1)", "var(--s3)"])}
        <div class="muted">Dow–Nasdaq is the loosest pair: the Dow is price-weighted and value-heavy (banks, industrials, health care), the Nasdaq-100 is cap-weighted big tech.</div></div>
      <div class="box"><div class="sec">HOW OFTEN THEY DISAGREE <span class="muted">last ${r.days} sessions · flat = within ±0.1%</span></div>
        <table class="tbl"><thead><tr><th>DOW \\ NASDAQ</th><th>UP</th><th>FLAT</th><th>DOWN</th></tr></thead><tbody>
        ${["up", "flat", "down"].map((a) => `<tr><td class="sym">${a.toUpperCase()}</td>${["up", "flat", "down"].map((b) => `<td class="${(a === "up" && b === "down") || (a === "down" && b === "up") ? "down" : ""}">${r.sign_table[a][b]}</td>`).join("")}</tr>`).join("")}
        </tbody></table>
        <div class="muted">Same direction up: ${sameUp} days · opposite directions: ${opp} days (${fx(r.opposite_pct.last_250, 0)}%), ${fx(r.opposite_pct.last_20, 0)}% in the last 20 sessions.</div>
        <div class="sec" style="margin-top:6px">ON BIG DAYS</div>
        <table class="tbl"><thead><tr><th>WHEN</th><th>DAYS</th><th>THE OTHER AVG</th><th>% UP</th><th>% OPPOSITE</th></tr></thead><tbody>
        ${[["Nasdaq ≥ +1%", "nasdaq_up_1", "Dow"], ["Nasdaq ≤ −1%", "nasdaq_down_1", "Dow"], ["Dow ≥ +1%", "dow_up_1", "Nasdaq"], ["Dow ≤ −1%", "dow_down_1", "Nasdaq"]].map(([l, k, o]) => { const c = r.conditional[k];
          return `<tr><td class="sym">${l}</td><td>${c.n}</td><td class="${cls(c.avg_pct)}">${o} ${signed(c.avg_pct, 2)}%</td><td>${fx(c.up_pct, 0)}%</td><td>${fx(c.opposite_pct, 0)}%</td></tr>`; }).join("")}
        </tbody></table>
        <div class="sec" style="margin-top:6px">TYPICAL DOW MOVE FOR A NASDAQ MOVE <span class="muted">60-day fit · ±${fx(r.dow_given_nasdaq.resid_sd_pct, 2)}% noise</span></div>
        <div class="dt-tdrow">${r.dow_given_nasdaq.table.map((x) => `<span class="dt-tdchip">NQ ${signed(x.nasdaq_pct, 1)}% → YM <b class="${cls(x.dow_pct)}">${signed(x.dow_pct, 2)}%</b></span>`).join("")}</div></div>
    </div>
    <div class="dt-row dt-r2b">
      <div class="box"><div class="sec">ROTATION · NASDAQ MINUS DOW <span class="muted">20-day cumulative return spread, % · z ${signed(r.rotation.z, 2)}</span></div>
        ${idxLines([r.rotation.series], ["Nasdaq − Dow, 20 days"], ["var(--s4)"], 640, 170, (v) => signed(v, 1) + "%")}
        <div class="muted">Above zero: money favouring big tech (NQ leads, YM lags). Below: rotation into value, banks, industrials (YM leads). Extremes (|z| > 2) tend to mean-revert, but rotations can trend for weeks.</div></div>
      <div class="box"><div class="sec">INTRADAY · 5-MINUTE CORRELATION OF THE FUTURES <span class="muted">${esc(ic.source || "")} · avg YM–NQ ${fx(ic.avg?.ym_nq, 2)}, YM–ES ${fx(ic.avg?.ym_es, 2)}, ES–NQ ${fx(ic.avg?.es_nq, 2)}</span></div>
        ${ic.sessions ? `<table class="tbl"><thead><tr><th>SESSION</th><th>YM–NQ</th><th>YM–ES</th><th>ES–NQ</th><th>YM</th><th>NQ</th></tr></thead><tbody>
          ${ic.sessions.slice(-10).reverse().map((x) => `<tr><td>${x.date}</td><td class="${x.ym_nq < 0.5 ? "down" : ""}">${fx(x.ym_nq, 2)}</td><td>${fx(x.ym_es, 2)}</td><td>${fx(x.es_nq, 2)}</td>
            <td class="${cls(x.ym_pct)}">${signed(x.ym_pct, 2)}%</td><td class="${cls(x.nq_pct)}">${signed(x.nq_pct, 2)}%</td></tr>`).join("")}</tbody></table>` : `<div class="muted">${esc(ic.error || "")}</div>`}
        <div class="muted">Low YM–NQ correlation sessions (red) are rotation days: trade YM on its own drivers (the heavy members), not as a shadow of NQ.</div></div>
    </div>
    <div class="dt-row dt-r2b">
      <div class="box"><div class="sec">VOLATILITY INDICES <span class="muted">VXD (Dow), VIX (S&P), VXN (Nasdaq) · 1 year${vol.vxn_minus_vxd != null ? ` · VXN − VXD ${signed(vol.vxn_minus_vxd, 1)} pts` : ""}</span></div>
        ${idxLines(["VXD", "VIX", "VXN"].filter((k) => vol[k]).map((k) => vol[k].series), ["VXD", "VIX", "VXN"].filter((k) => vol[k]), ["var(--s1)", "var(--s3)", "var(--s2)"], 640, 170, (v) => fx(v, 0))}
        <table class="tbl"><thead><tr><th>INDEX</th><th>LEVEL</th><th>1Y PCTL</th><th>REALIZED 20D</th><th>IMPLIED DAY MOVE</th></tr></thead><tbody>
        ${["VXD", "VIX", "VXN"].filter((k) => vol[k]).map((k) => `<tr><td class="sym">${k} <span class="muted">${vol[k].index}</span></td><td>${fx(vol[k].last, 2)}</td><td>${fx(vol[k].pct_1y, 0)}</td><td>${fx(vol[k].realised_20d, 1)}%</td><td>±${fx(vol[k].implied_day_move_pts, 0)} pts (${fx(vol[k].implied_day_move_pct, 2)}%)</td></tr>`).join("")}
        </tbody></table>
        <div class="muted">Implied above realized = options pricing more movement than recent days delivered. Per-stock implied vol needs an options data feed (see docs/DATA_SOURCES.md); realized vol is shown per member instead.</div></div>
      <div class="box"><div class="sec">CORRELATION OF DOW MEMBERS <span class="muted">60-day daily returns, grouped by sector · average pair ${fx(d.correlation.avg_pairwise, 2)}</span></div>${idxHeat(d.correlation)}</div>
    </div>
    <div class="box"><div class="sec">COMPANY NEWS <span class="muted">heaviest members and today's biggest movers · "1% =" is that stock's Dow-point sensitivity</span></div>
      <table class="tbl"><thead><tr><th>TIME</th><th>MEMBER</th><th>1% =</th><th>TONE</th><th>HEADLINE</th></tr></thead><tbody>
      ${d.news.slice(0, 20).map((n) => `<tr><td>${new Date(n.ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</td><td class="sym">${n.ticker}</td><td>${fx(n.pts_per_1pct, 1)} pts</td>
        <td class="${n.tone === "positive" ? "up" : n.tone === "negative" ? "down" : ""}">${n.tone}</td><td>${n.url ? `<a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(n.title)}</a>` : esc(n.title)} <span class="muted">${esc(n.source)}</span></td></tr>`).join("") || '<tr><td colspan="5" class="muted">No headlines.</td></tr>'}
      </tbody></table></div>
  </div>`;
}

// ------------------------------------------------------------------ ES / NQ internals
function idxContribBars(rows, fut) {
  const r = [...rows].sort((a, b) => b.fut_pts - a.fut_pts), W = 520, rh = 15, H = r.length * rh + 8, mid = 260;
  const mx = Math.max(...r.map((x) => Math.abs(x.fut_pts)), 0.1), sc = (v) => (v / mx) * 190;
  return `<svg viewBox="0 0 ${W} ${H}" class="opt-svg" role="img" aria-label="${fut} points contributed by the biggest movers">
    <line x1="${mid}" x2="${mid}" y1="0" y2="${H}" style="stroke:var(--line)"/>
    ${r.map((x, i) => { const y = 4 + i * rh, x0 = x.fut_pts >= 0 ? mid : mid + sc(x.fut_pts);
      return `<rect x="${x0}" y="${y}" width="${Math.max(1, Math.abs(sc(x.fut_pts)))}" height="${rh - 4}" rx="2" style="fill:var(--${x.fut_pts >= 0 ? "up" : "down"})"><title>${x.ticker} ${signed(x.chg_pct, 2)}% × ${fx(x.weight_pct, 2)}% weight = ${signed(x.fut_pts, 1)} ${fut} pts</title></rect>
        <text x="${x.fut_pts >= 0 ? mid - 6 : mid + 6}" y="${y + 10}" font-size="10" text-anchor="${x.fut_pts >= 0 ? "end" : "start"}" style="fill:var(--ink-2)">${x.ticker} ${signed(x.chg_pct, 1)}%</text>
        <text x="${x.fut_pts >= 0 ? mid + sc(x.fut_pts) + 4 : mid + sc(x.fut_pts) - 4}" y="${y + 10}" font-size="10" text-anchor="${x.fut_pts >= 0 ? "start" : "end"}" style="fill:var(--muted)">${signed(x.fut_pts, 1)}</text>`; }).join("")}
  </svg>`;
}

function idxInternals() {
  const m = IDX.mi;
  if (m.error) return `<div class="box muted">ES/NQ internals unavailable: ${esc(m.error)}</div>`;
  const card = (k) => { const c = m[k]; if (!c) return ""; const b = c.breadth;
    return `<div class="box"><div class="sec">WHO'S MOVING ${k} <span class="muted">${c.future === "ES" ? "S&amp;P 500 · SPY holdings " + esc(m.holdings_asof) : `Nasdaq-100 · weights ESTIMATED (${m.ndx_weights.covered_members} members, ±${fx(m.ndx_weights.tracking_bp_per_day_1m, 0)} bp/day)`}</span></div>
      <div class="tiles">${tile("Index", `${signed(c.index_chg_pct, 2)}%`, cls(c.index_chg_pct))}${tile(`${k} pts (cash move)`, signed(c.fut_pts_total, 1), cls(c.fut_pts_total))}
        ${tile("Mega-caps", `${signed(c.mega_bp, 0)} bp`, cls(c.mega_bp))}${tile("Everything else", `${signed(c.rest_bp, 0)} bp`, cls(c.rest_bp))}
        ${tile("Up / down", `${b.up} / ${b.down}`)}${tile("Median stock", `${signed(b.median_chg_pct, 2)}%`, cls(b.median_chg_pct))}${tile("Above 20-day avg", `${fx(b.pct_above_20d, 0)}%`)}</div>
      <div class="headline"><span>${esc(c.reading)}</span></div>
      ${idxContribBars(c.top, k)}
      <table class="tbl"><thead><tr><th>MEGA-CAP</th><th>WEIGHT</th><th>CHG</th><th>${k} PTS</th><th>1% =</th></tr></thead><tbody>
        ${c.mega.map((x) => `<tr><td class="sym">${x.ticker}</td><td>${fx(x.weight_pct, 2)}%</td><td class="${cls(x.chg_pct)}">${signed(x.chg_pct, 2)}%</td><td class="${cls(x.fut_pts)}">${signed(x.fut_pts, 1)}</td><td>${fx(x.pts_per_1pct, 1)} pts</td></tr>`).join("")}
        <tr><td class="sym">Total (${fx(c.mega_weight_pct, 1)}% of the index)</td><td></td><td></td><td class="${cls(c.mega_pts)}">${signed(c.mega_pts, 1)}</td><td></td></tr></tbody></table>
      <div class="muted">Model ${signed(c.model_bp, 0)} bp vs actual ${signed(c.actual_bp, 0)} bp (gap ${signed(c.tracking_bp, 0)} bp). "1% =" is how many ${k} points a 1% move in that stock is worth.</div></div>`; };
  const ew = Object.entries(m.equal_vs_cap || {});
  return `<div class="dt-row dt-r2b">${card("ES")}${card("NQ")}</div>
    ${ew.length ? `<div class="box"><div class="sec">EQUAL WEIGHT VS CAP WEIGHT <span class="muted">is the move broad or carried by the giants?</span></div>
      <div class="tiles">${ew.map(([k, x]) => `${tile(`${k} ${x.pair} today`, `${signed(x.equal_minus_cap_1d, 2)}%`, cls(x.equal_minus_cap_1d))}${tile(`${k} 20 days`, `${signed(x.equal_minus_cap_20d, 2)}%`, cls(x.equal_minus_cap_20d))}`).join("")}</div>
      <div class="muted">Positive = the average stock beat the heavyweights (broad market); negative = a narrow, mega-cap-led tape where ES/NQ can hide weak breadth.</div></div>` : ""}`;
}

async function idxLoadInternals() {
  try { IDX.mi = await api("/api/indices/internals"); } catch (e) { IDX.mi = { error: String(e.message || e) }; }
  const el = $("#idxInt");
  if (el && S.view === "IDX") el.innerHTML = idxInternals();
}

async function idxScenarioRun(shocks) {
  IDX.sc = await api("/api/indices/scenario", { method: "POST", body: { shocks } });
  idxRender();
}

VIEWS.IDX = async function (v) {
  setTitle("INDEX DESK · YM / ES / NQ · WHO'S MOVING THE INDEX · DOW 30 · DIVERGENCE");
  tools(`<button class="tbtn" data-idxrefresh="1">↻ REFRESH</button>`);
  v.innerHTML = '<div class="pad muted">Loading the Dow 30, the index relationships and the volatility indices…</div>';
  idxLoadInternals();
  IDX.d = await api("/api/indices/desk");
  if (!IDX.sc) { try { IDX.sc = await api("/api/indices/scenario", { method: "POST", body: { shocks: { UNH: -5 } } }); } catch { IDX.sc = null; } }
  idxRender();
};

document.addEventListener("submit", (ev) => {
  if (ev.target.id !== "idxForm") return;
  ev.preventDefault();
  const shocks = {};
  IDX.rows = IDX.rows.map((_, i) => [$(`[data-idxt="${i}"]`).value, parseFloat($(`[data-idxv="${i}"]`).value) || 0]);
  IDX.rows.forEach(([t, v]) => { if (t && v) shocks[t] = v; });
  if (Object.keys(shocks).length) idxScenarioRun(shocks);
});
document.addEventListener("click", async (ev) => {
  if (S.view !== "IDX") return;
  const p = ev.target.closest("[data-idxpre]");
  if (p) {
    const pairs = p.dataset.idxpre.split(",").map((x) => x.split(":"));
    IDX.rows = [...pairs.map(([t, v]) => [t, parseFloat(v)]), ["", 0], ["", 0]].slice(0, Math.max(3, pairs.length));
    return idxScenarioRun(Object.fromEntries(pairs.map(([t, v]) => [t, parseFloat(v)])));
  }
  if (ev.target.closest("[data-idxrefresh]")) { IDX.d = await api("/api/indices/desk"); idxRender(); idxLoadInternals(); }
});
