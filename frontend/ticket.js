// ORDER TICKET · AUTO BRACKET: the stop, target and size for the trader's own limit (or market) order, and how the
// same order went at the same time of day in past sessions (POST /api/prop/bracket, backend/app/risk/bracket.py,
// docs/BRACKET_PLANNER.md). Decision support: the trader picks the market, side and price; nothing here is a signal.
const TK = { timer: null, seq: 0, plan: null, qtyTouched: false };

function tkStore(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(`ticket.${key}`);
    localStorage.setItem(`ticket.${key}`, value);
  } catch { /* no storage: defaults every time */ }
  return null;
}

function ticketInit(fromPreset) {
  TK.plan = null;
  TK.qtyTouched = fromPreset;
  const flat = tkStore("flat");
  if (flat && $("#t_flat")) $("#t_flat").value = flat;
  tkTypeChanged();
  tkLabel();
  planSoon(0);
}

function tkTypeChanged() {
  const lim = $("#t_type")?.value === "LIMIT";
  const p = $("#t_price");
  if (!p) return;
  p.disabled = !lim;
  p.closest("label").classList.toggle("off", !lim);
}

function tkSymChanged() {
  const sym = $("#t_sym").value, p = $("#t_price");
  p.step = S.universe[sym]?.tick_size ?? 0.01;
  const last = S.rows[sym]?.last;
  if (last != null) p.value = px(sym, last);
  TK.qtyTouched = false;
}

function tkLabel() {
  const b = $("#t_place");
  if (!b) return;
  const sym = $("#t_sym").value, side = $("#t_side").value, type = $("#t_type").value;
  const price = parseFloat($("#t_price").value);
  b.textContent = `PLACE ${side} ${$("#t_qty").value || 1} ${sym} ${type === "LIMIT" ? `LMT ${Number.isFinite(price) ? px(sym, price) : "?"}` : "MKT"}`;
  b.classList.toggle("buy", side === "BUY");
  b.classList.toggle("sell", side === "SELL");
}

function tkBody() {
  const own = !$("#t_auto").checked;
  const body = {
    symbol: $("#t_sym").value, side: $("#t_side").value,
    risk_pct: parseFloat($("#t_risk").value) || 20, flat_time: $("#t_flat").value || "16:10",
  };
  if ($("#t_type").value === "LIMIT") {
    const p = parseFloat($("#t_price").value);
    if (Number.isFinite(p) && p > 0) body.price = p;
  }
  if (own) {
    body.stop_ticks = parseInt($("#t_stop").value, 10) || null;
    body.target_ticks = parseInt($("#t_target").value, 10) || null;
  }
  return body;
}

function planSoon(delay = 400) {
  clearTimeout(TK.timer);
  TK.timer = setTimeout(planBracket, delay);
}

async function planBracket() {
  const out = $("#bracketOut");
  if (!out) return;
  const body = tkBody(), seq = ++TK.seq;
  if (!TK.plan) out.innerHTML = '<div class="muted pad">Replaying this order on past sessions…</div>';
  else out.classList.add("stale");
  try {
    const p = await api("/api/prop/bracket", { method: "POST", body, timeout: 90000 });
    if (seq !== TK.seq || !$("#bracketOut")) return;
    TK.plan = p;
    if ($("#t_auto").checked) {
      $("#t_stop").value = p.stop.ticks;
      $("#t_target").value = p.target.ticks;
    }
    if (!TK.qtyTouched) $("#t_qty").value = p.size.contracts;
    out.innerHTML = bracketHtml(p);
    tkLabel();
  } catch (e) {
    if (seq !== TK.seq || !$("#bracketOut")) return;
    TK.plan = null;
    out.innerHTML = `<div class="notice">${esc(e.message)}</div>`;
  } finally {
    if (seq === TK.seq) $("#bracketOut")?.classList.remove("stale");
  }
}

function bracketHtml(p) {
  const s = p.symbol, h = p.history || {}, c = p.chosen || {}, ctx = p.context || {}, sign = p.side === "BUY" ? 1 : -1;
  const pc = (v) => (v == null ? "—" : `${fx(v, 0)}%`);
  const rr = (v) => (v == null ? "—" : `${v > 0 ? "+" : ""}${fx(v, 2)}R`);
  const entry = p.order_type === "MARKET" ? `MARKET · fills about ${px(s, p.expected_fill)}`
    : p.marketable ? `LIMIT ${px(s, p.limit)} · at or through the market (${px(s, p.last)}): fills at once`
      : `LIMIT ${px(s, p.limit)} · ${p.limit_offset_ticks} ticks ${sign > 0 ? "below" : "above"} the market (${px(s, p.last)})`;
  const over = p.size.risk_total > p.size.risk_budget + 0.005;
  const alerts = [
    ...(p.check?.reasons || []).map((r) => `<div class="notice danger">${esc(r)}</div>`),
    ...[...(p.warnings || []), ...(p.check?.warnings || [])].map((w) => `<div class="notice">${esc(w)}</div>`),
  ].join("");
  const sub = (t) => `<small>${t}</small>`;
  const tiles = [
    tile("Stop", px(s, p.stop.price) + sub(`${p.stop.ticks} ticks · ${money(p.stop.usd_per_contract)}/ct`)),
    tile("Target", px(s, p.target.price) + sub(`${fx(p.target.r, 2)}R · ${p.target.ticks} ticks`)),
    tile("Size", `${p.size.contracts} ${esc(s)}` + sub(`risk ${money(p.size.risk_total)} of ${money(p.size.risk_budget)}`), over ? "warn" : ""),
    p.order_type === "LIMIT" && !p.marketable
      ? tile("Limit filled", pc(h.fill_pct) + sub(h.fill_median_min == null ? "in past sessions" : `median ${fx(h.fill_median_min, 0)} min`), h.fill_pct != null && h.fill_pct < 30 ? "warn" : "") : "",
    tile("Target first", pc(c.target_first_pct) + sub(c.target_first_95 ? `95%: ${fx(c.target_first_95[0], 0)}–${fx(c.target_first_95[1], 0)}%` : "")),
    tile("Stop first", pc(c.stop_first_pct)),
    tile("Open at close-out", pc(c.open_at_closeout_pct) + sub(`flat by ${esc(ctx.flat_time || "")}`)),
    tile("Average result", rr(c.avg_r) + sub(`no edge: ${rr(c.no_edge_avg_r)}`), c.avg_r_95 && c.avg_r_95[0] > 0 ? "up" : ""),
  ].join("");
  const rows = (p.targets || []).map((t) => {
    const on = t.target_ticks === p.target.ticks;
    const lo = t.avg_r_95 ? t.avg_r_95[0] : null, hi = t.avg_r_95 ? t.avg_r_95[1] : null;
    return `<tr class="${on ? "sel" : "row"}" data-act="pickTarget" data-ticks="${t.target_ticks}" title="Use this target">
      <td>${fx(t.r, 2)}R<br><span class="muted">${px(s, p.expected_fill + sign * t.target_ticks * p.tick)}</span></td>
      <td>${pc(t.target_first_pct)}</td><td>${pc(t.stop_first_pct)}</td><td>${pc(t.open_at_closeout_pct)}</td>
      <td class="${lo > 0 ? "up" : hi < 0 ? "down" : ""}">${rr(t.avg_r)}<br><span class="muted">${lo == null ? "" : `±${fx((hi - lo) / 2, 2)}`}</span></td>
      <td>${pc(t.breakeven_win_pct)}</td></tr>`;
  }).join("");
  const sample = `${h.sessions ?? 0} past sessions, ${esc(h.from || "—")} to ${esc(h.to || "—")} (${esc(h.source || "")}${h.roll_adjusted ? ", roll-adjusted" : ""}${h.left_out_by_audit ? `; ${h.left_out_by_audit} left out by the data audit` : ""})`;
  const own = !p.stop.auto || !p.target.auto;
  return `<div class="sec">${own ? "YOUR BRACKET" : "AUTO BRACKET"} <span class="muted">${esc(p.side)} ${esc(entry)}</span></div>
    ${ctx.clock_note ? `<div class="muted bk-clock">${esc(ctx.clock_note)}</div>` : ""}
    ${alerts}
    <div class="tiles bk-tiles">${tiles}</div>
    ${rows ? `<div class="tbl-wrap"><table class="tbl bk-tbl"><thead><tr><th title="Target in multiples of the stop, and its price">Target</th><th title="Filled orders that reached the target first">Tgt</th><th title="Filled orders stopped out first">Stop</th><th title="Filled orders still open at the close-out">Open</th><th title="Average result after costs, with its 95% range">Avg</th><th title="Wins needed to break even after costs">Need</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="muted bk-legend">Tgt / Stop / Open: how the filled orders ended (target first, stop first, still open at the close-out). Avg: average result after costs ± its 95% range. Need: the share of wins that breaks even after costs. Tap a row to use that target.</div>` : ""}
    <div class="muted bk-notes">
      <p><b>Stop:</b> ${esc(p.stop.basis)}${p.stop.auto ? "" : ` Yours: ${p.stop.ticks} ticks; the noise stop is ${p.stop.noise_ticks}.`}</p>
      <p><b>Target:</b> ${esc(p.target.basis)}</p>
      <p><b>Odds:</b> ${sample}. Fills on 1-minute bars, the worst case inside a bar, your commissions. ${(p.notes || []).map(esc).join(" ")}</p>
    </div>`;
}

document.addEventListener("input", (ev) => {
  const id = ev.target.id;
  if (!["t_price", "t_risk", "t_stop", "t_target", "t_qty", "t_flat"].includes(id)) return;
  if (id === "t_stop" || id === "t_target") $("#t_auto").checked = false;
  if (id === "t_qty") TK.qtyTouched = true;
  if (id === "t_flat") tkStore("flat", ev.target.value);
  tkLabel();
  if (id !== "t_qty") planSoon();
});

document.addEventListener("change", (ev) => {
  const id = ev.target.id;
  if (!["t_sym", "t_side", "t_type", "t_auto"].includes(id)) return;
  if (id === "t_sym") tkSymChanged();
  if (id === "t_type") tkTypeChanged();
  tkLabel();
  planSoon(0);
});

document.addEventListener("click", (ev) => {
  const t = ev.target.closest("[data-act='placeTicket'],[data-act='pickTarget']");
  if (!t) return;
  if (t.dataset.act === "pickTarget") {
    $("#t_target").value = t.dataset.ticks;
    $("#t_auto").checked = false;
    planSoon(0);
    return;
  }
  const type = $("#t_type").value, price = parseFloat($("#t_price").value);
  if (type === "LIMIT" && !(Number.isFinite(price) && price > 0)) {
    $("#ticketMsg").innerHTML = '<div class="notice danger">Enter the limit price.</div>';
    return;
  }
  sendOrder($("#t_side").value, { type, price: type === "LIMIT" ? price : null });
});
