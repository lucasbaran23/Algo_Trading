/* AGENTIC TRADER: an adaptive agent over the Signal Lab strategies. Before each session it reads every market's state,
   predicts each strategy's result after costs with models it keeps learning (and slowly forgetting), arms only the
   strategies whose prediction clears its uncertainty, and otherwise stands aside. Paper only: it never sends orders.
   Every number comes from /api/agent (real 1-minute history, walk-forward, forward paper log). */
"use strict";

const AGT = { data: null, sel: "ES", all: false, err: "", timer: null, ask: { q: "", a: "", busy: false, err: "" } };

const agtChip = (txt, c = "") => `<span class="agt-chip ${c}">${esc(txt)}</span>`;

function agtState(s) {
  return [agtChip(`vol ${s.vol_pct}th pct · ${s.vol_regime}`, s.vol_regime === "high" ? "warn" : ""),
    agtChip(`trend ${s.trend}`, s.trend === "up" ? "up" : s.trend === "down" ? "down" : ""),
    agtChip(`gap ${signed(s.gap_sigma, 2)}σ`), s.release_pre_open ? agtChip("release before open", "warn") : "",
    s.report_today ? agtChip("weekly report today", "warn") : "", s.earnings_window ? agtChip("earnings season") : ""].join(" ");
}

function agtToday(d) {
  const rows = d.today.map((m) => {
    const best = m.arms[0];
    return `<tr data-agtsel="${m.market}" style="cursor:pointer" class="${m.market === AGT.sel ? "sel" : ""}">
      <td class="sym">${m.market}</td><td>${agtState(m.state)}</td>
      <td class="${m.took ? "up" : m.armed.length ? "warn" : "muted"}">${m.took ? "PAPER TRADE" : m.armed.length ? `ARMED ${m.armed.length}` : m.in_session ? "STAND ASIDE" : "CLOSED"}</td>
      <td>${best ? `${esc(best.label)} <span class="${cls(best.pred_r)}">${signed(best.pred_r, 3)}R</span> <small class="muted">± ${fx(best.se, 3)}</small>` : "—"}</td></tr>`;
  }).join("");
  const m = d.today.find((x) => x.market === AGT.sel) || d.today[0];
  const detail = !m ? "" : `<div class="sec" style="margin-top:8px">${m.market} · ${m.in_session ? `SESSION ${esc(m.session)}` : `LAST SESSION ${esc(m.session)}`}</div>
    <div class="notice ${m.took ? "up" : ""}">${esc(m.action)}</div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>STRATEGY</th><th>PREDICTED R</th><th>LOWER BOUND</th><th>DECISION</th><th>WHY (EFFECT ON THE PREDICTION)</th><th>TODAY'S SETUP</th></tr></thead><tbody>
    ${m.arms.map((a) => `<tr><td><a href="#" data-agtlab="${m.market}|${a.strategy}">${esc(a.label)}</a> <small class="muted">${a.trades_seen} trades</small></td>
      <td class="${cls(a.pred_r)}">${signed(a.pred_r, 3)}</td><td class="${cls(a.lower)}">${signed(a.lower, 3)}</td>
      <td class="${a.armed ? "up" : "muted"}">${a.armed ? "ARMED" : "not armed"}</td>
      <td><small>${a.reasons.length ? a.reasons.map((r) => `${esc(r.factor)} <span class="${cls(r.effect_r)}">${signed(r.effect_r, 3)}</span>`).join(" · ") : "baseline only"}</small></td>
      <td><small>${a.setup ? esc(a.setup.status || "—") : "—"}</small></td></tr>`).join("")}</tbody></table></div>`;
  return `<div class="box"><div class="sec">TODAY · MARKET STATE AND DECISIONS <span class="muted">click a market for its strategies</span></div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>MARKET</th><th>STATE AT THE OPEN</th><th>DECISION</th><th>BEST CANDIDATE</th></tr></thead><tbody>${rows}</tbody></table></div>
    ${detail}</div>`;
}

function agtRecord(d) {
  const r = d.record, s = r.summary, g = r.gross, b = r.baseline_all;
  const grid = d.robustness ? `<div><div class="sec">ROBUSTNESS <span class="muted">other settings, never used to choose</span></div>
    <table class="tbl"><thead><tr><th>ARM WHEN PREDICTION − z·SE &gt; 0</th><th>FORGETTING (HALF-LIFE)</th><th>TRADES</th><th>AVG R</th><th>t</th></tr></thead><tbody>
    ${d.robustness.map((x) => `<tr class="${x.primary ? "sel" : ""}"><td class="sym">z = ${x.z}${x.context === false ? " · no market state" : ""}${x.primary ? " (the agent)" : ""}</td><td>${esc(x.half_life)}</td><td>${x.n}</td>
      <td class="${cls(x.avg_r)}">${signed(x.avg_r, 3)}</td><td>${fx(x.t, 2)}</td></tr>`).join("")}</tbody></table></div>`
    : `<div><div class="sec">ROBUSTNESS</div><div class="muted">Testing 17 other settings in the background… open the tab again in a minute.</div></div>`;
  return `<div class="box"><div class="sec">TRACK RECORD · WALK-FORWARD <span class="muted">${esc(r.from)} → ${esc(r.to)} · every decision used only earlier sessions</span></div>
    <div class="notice ${badgeCls(r.verdict.level)}"><b>${esc(r.verdict.level.toUpperCase())}</b> · ${esc(r.verdict.text)}</div>
    <div class="tiles">${tile("Avg trade after costs", `${signed(s.avg_r, 3)} R`, cls(s.avg_r))}${tile("Before costs", `${signed(g.avg_r, 3)} R`, cls(g.avg_r))}
      ${tile("Trades", s.n)}${tile("Days it traded", `${fx(s.trade_days_pct, 0)}%`)}${tile("t", fx(s.t, 2))}${tile("Max drawdown", `${fx(s.max_dd_r, 1)} R`, "down")}
      ${tile(`Since ${esc(r.recent_from || "")}`, `${signed(r.recent.avg_r, 3)} R`, cls(r.recent.avg_r))}
      ${tile("Arm everything (baseline)", `${signed(b.avg_r, 3)} R`, cls(b.avg_r))}
      ${r.prop ? tile(`Best prop pass · ${esc(r.prop_firm || "")}`, `${fx(r.prop.pass_pct, 1)}%`) : ""}</div>
    <div class="dt-row dt-r2b">
      <div><div class="sec">CUMULATIVE R</div>${labEquity(r.equity)}</div>
      <div><div class="sec">BY YEAR <span class="muted">agent vs arming everything</span></div><table class="tbl"><thead><tr><th>YEAR</th><th>TRADES</th><th>DAYS TRADED</th><th>AVG R</th><th>TOTAL R</th><th>ARM ALL</th></tr></thead><tbody>
        ${r.by_year.map((y) => `<tr><td class="sym">${y.year}</td><td>${y.n}</td><td>${fx(y.trade_days_pct, 0)}%</td><td class="${cls(y.avg_r)}">${signed(y.avg_r, 3)}</td>
          <td class="${cls(y.total_r)}">${signed(y.total_r, 1)}</td><td class="${cls(y.all_avg_r)}">${signed(y.all_avg_r, 3)}</td></tr>`).join("")}</tbody></table></div></div>
    <div class="dt-row dt-r2b">
      <div><div class="sec">WHAT IT TRADED MOST</div><table class="tbl"><tbody>${r.most_used.map(([k, n]) => `<tr><td>${esc(k)}</td><td>${n}</td></tr>`).join("") || `<tr><td class="muted">Nothing yet</td></tr>`}</tbody></table></div>
      ${grid}</div></div>`;
}

function agtLearned(d) {
  const rows = [...d.learned].sort((a, b) => b.pred_neutral - a.pred_neutral);
  const show = AGT.all ? rows : rows.slice(0, 12);
  return `<div class="box"><div class="sec">WHAT IT HAS LEARNED <span class="muted">its current view of each strategy · sorted by predicted R</span></div>
    <div class="muted">Prediction on a plain day (no gap, normal volatility) with the strategy's current form; "moves it most" = how the
      prediction changes with the market state; "armed" = share of sessions each year the agent was willing to trade it.</div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>MARKET</th><th>STRATEGY</th><th>TRADES SEEN</th><th>LAST 20 / 60</th><th>PREDICTED R</th><th>MOVES IT MOST</th><th>ARMED BY YEAR</th></tr></thead><tbody>
    ${show.map((x) => `<tr><td class="sym">${x.market}</td><td>${esc(x.label)}</td><td>${x.trades_seen}</td>
      <td><span class="${cls(x.form20)}">${signed(x.form20, 2)}</span> / <span class="${cls(x.form60)}">${signed(x.form60, 2)}</span></td>
      <td class="${cls(x.pred_neutral)}">${signed(x.pred_neutral, 3)} <small class="muted">± ${fx(x.se, 3)}</small></td>
      <td><small>${x.sensitivities.map((s) => `${esc(s.factor)} <span class="${cls(s.effect_r)}">${signed(s.effect_r, 3)}</span>`).join(" · ")}</small></td>
      <td><small>${Object.entries(x.armed_pct_by_year).map(([y, p]) => `${y.slice(2)}: ${p}%`).join(" · ") || "never"}</small></td></tr>`).join("")}</tbody></table></div>
    ${rows.length > 12 ? `<div class="dt-tdrow" style="margin-top:6px"><button class="tbtn" data-agtall="1">${AGT.all ? "SHOW TOP 12" : `SHOW ALL ${rows.length}`}</button></div>` : ""}</div>`;
}

function agtForward(f) {
  const st = { CONFIRMED: "up", REJECTED: "down" }[f.status] || "warn";
  return `<div class="box"><div class="sec">FORWARD PAPER RECORD <span class="muted">from ${esc(f.start)} · logged after every session, never rewritten</span></div>
    <div class="tiles">${tile("Status", f.status, st)}${tile("Sessions", f.sessions)}${tile("Trades", `${f.trades} / ${f.needed}`)}
      ${tile("Avg R", f.avg_r == null ? "—" : `${signed(f.avg_r, 3)} R`, cls(f.avg_r))}${tile("t", fx(f.t, 2))}</div>
    <div class="muted">${esc(f.rule)}${f.warning ? ` ${esc(f.warning)}` : ""}</div>
    ${f.recent?.length ? `<table class="tbl"><thead><tr><th>SESSION</th><th>MARKET</th><th>ARMED</th><th>TRADE</th><th>R</th></tr></thead><tbody>
      ${f.recent.flatMap((day) => Object.entries(day).filter(([k]) => k !== "date").map(([mkt, v]) => `<tr><td class="sym">${esc(day.date)}</td><td>${mkt}</td>
        <td><small>${esc((v.armed || []).join(", ") || "—")}</small></td><td>${esc(v.took || "stand aside")}</td><td class="${cls(v.R)}">${v.R == null ? "—" : signed(v.R, 3)}</td></tr>`)).join("")}</tbody></table>`
      : `<div class="muted">The first forward session is ${esc(f.start)}: nothing logged yet.</div>`}</div>`;
}

function agtAsk() {
  const a = AGT.ask;
  return `<div class="box"><div class="sec">ASK THE AGENT <span class="muted">answers come from the agent's own numbers (Prop Copilot)</span></div>
    <div class="form"><label style="flex:1 1 100%">Question<input type="text" data-agtq="1" value="${esc(a.q)}" maxlength="500"
      placeholder="Why is it standing aside on NQ today? What has it learned about gold?" style="width:100%"></label></div>
    <div class="dt-tdrow" style="margin-top:6px"><button class="tbtn on" data-agtask="1">${a.busy ? "THINKING…" : "ASK"}</button></div>
    ${a.err ? `<div class="notice">${esc(a.err)}</div>` : ""}${a.a ? `<div class="copilot-answer" style="white-space:pre-wrap;margin-top:6px">${esc(a.a)}</div>` : ""}</div>`;
}

function agtRender() {
  if (S.view !== "AGENT") return;
  const d = AGT.data, v = $("#view");
  if (AGT.err) { v.innerHTML = `<div class="pad"><div class="notice">${esc(AGT.err)}</div></div>`; return; }
  if (!d) { v.innerHTML = '<div class="pad muted">Loading the agent…</div>'; return; }
  if (d.status !== "ready") {
    v.innerHTML = `<div class="pad muted">The agent is waiting for the strategies' backtests on the real history (${d.done}/${d.total}). This page refreshes by itself.</div>`;
    return;
  }
  const cov = d.coverage?.missing?.length ? `<div class="notice">Running on ${d.coverage.used} of ${d.coverage.of} strategies: some market data failed to load.</div>` : "";
  v.innerHTML = `<div class="dt">
    <div class="box"><div class="sec">AGENTIC TRADER · ADAPTS TO THE MARKET, PAPER ONLY <span class="muted">${esc(d.rules)}</span></div>
      <div class="muted">${d.rules_text.map((t) => `· ${esc(t)}`).join("<br>")}</div>
      <div class="notice">${esc(d.notes[0])}</div>${cov}</div>
    ${agtToday(d)}${agtRecord(d)}${agtLearned(d)}${agtForward(d.forward)}${agtAsk()}
    <div class="box">${d.notes.slice(1).map((n) => `<div class="muted">· ${esc(n)}</div>`).join("")}</div></div>`;
}

async function agtLoad() {
  clearTimeout(AGT.timer);
  try {
    AGT.data = await api("/api/agent", { timeout: 300000 });
    AGT.err = "";
  } catch (e) { AGT.err = e.message || String(e); }
  agtRender();
  if (S.view === "AGENT" && AGT.data && AGT.data.status !== "ready") AGT.timer = setTimeout(agtLoad, 10000);
}

async function agtAskRun() {
  const a = AGT.ask;
  if (!a.q.trim() || a.busy) return;
  a.busy = true; a.err = ""; agtRender();
  try {
    const r = await api("/api/copilot/chat", { method: "POST", body: { message: `[Agentic Trader tab] ${a.q.trim()}` }, timeout: 180000 });
    a.a = r.reply || r.text || r.answer || JSON.stringify(r);
  } catch (e) { a.err = e.message || String(e); }
  a.busy = false; agtRender();
}

VIEWS.AGENT = async (v) => {
  setTitle("AGENTIC TRADER · ADAPTIVE AGENT OVER THE SIGNAL LAB STRATEGIES");
  tools("");
  v.innerHTML = '<div class="pad muted">Loading the agent… (the first load runs its whole walk-forward history)</div>';
  await agtLoad();
};

document.addEventListener("click", (ev) => {
  if (S.view !== "AGENT") return;
  const s = ev.target.closest("[data-agtsel]");
  if (s) { AGT.sel = s.dataset.agtsel; agtRender(); }
  if (ev.target.closest("[data-agtall]")) { AGT.all = !AGT.all; agtRender(); }
  if (ev.target.closest("[data-agtask]")) agtAskRun();
  const l = ev.target.closest("[data-agtlab]");
  if (l && typeof labOpen === "function") { ev.preventDefault(); const [m, st] = l.dataset.agtlab.split("|"); labOpen(m, st); }
});
document.addEventListener("input", (ev) => {
  if (S.view === "AGENT" && ev.target.closest("[data-agtq]")) AGT.ask.q = ev.target.value;
});
document.addEventListener("keydown", (ev) => {
  if (S.view === "AGENT" && ev.key === "Enter" && ev.target.closest("[data-agtq]")) agtAskRun();
});
