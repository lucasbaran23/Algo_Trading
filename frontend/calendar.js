/* Economic calendar: the next three weeks of scheduled releases for the MVP markets, with real dates and where each
   date comes from (Fed, BLS schedule, BEA, rule). */
"use strict";

const CAL = { d: null, mk: new Set(["ES", "NQ", "YM", "GC", "CL", "NG"]), min: 1 };
const CAL_MARKETS = ["ES", "NQ", "YM", "GC", "CL", "NG"];

function calRender() {
  if (S.view !== "CAL") return;                 // the user moved on while this was loading
  const d = CAL.d, s = d.sources;
  const ev = d.events.filter((e) => e.stars >= CAL.min && e.markets.some((m) => CAL.mk.has(m)));
  const days = {};
  ev.forEach((e) => { (days[e.date] = days[e.date] || []).push(e); });
  const today = new Date().toISOString().slice(0, 10);
  $("#view").innerHTML = `<div class="dt">
    <div class="box"><div class="sec">FILTER <span class="muted">times are U.S. Eastern</span></div>
      <div class="dt-tdrow">${CAL_MARKETS.map((m) => `<button class="tbtn ${CAL.mk.has(m) ? "on" : ""}" data-calmk="${m}">${m}</button>`).join("")}
        <span class="muted" style="margin:0 6px">importance</span>${[1, 2, 3].map((n) => `<button class="tbtn ${CAL.min === n ? "on" : ""}" data-calmin="${n}">${"★".repeat(n)}+</button>`).join("")}</div>
      <div class="muted" style="margin-top:6px">Sources: FOMC ${esc(s.fomc)} · CPI &amp; payrolls ${esc(s.bls)} · GDP/PCE ${esc(s.bea)} · weekly reports by rule with holiday shifts.</div></div>
    ${Object.entries(days).map(([dt, list]) => `<div class="box"><div class="sec">${dt === today ? "TODAY · " : ""}${list[0].weekday.toUpperCase()} ${dt}</div>
      ${list.map((e) => `<div class="dt-ev s${e.stars}"><span class="t">${e.time || "all day"}</span><span><b>${esc(e.name)}</b> ${starsHtml(e.stars)}
        ${e.estimated ? '<span class="badge sim">DATE EST.</span>' : ""} <span class="muted">${e.markets.join(" ")}${e.source && e.source !== "rule" ? " · " + esc(e.source) : ""}</span>
        ${e.note ? `<div class="muted">${esc(e.note)}</div>` : ""}</span></div>`).join("")}</div>`).join("") || '<div class="box muted">Nothing scheduled for this filter.</div>'}
  </div>`;
}

VIEWS.CAL = async function (v) {
  setTitle("ECONOMIC CALENDAR · FOMC · CPI · PAYROLLS · PCE · EIA · NEXT 3 WEEKS");
  tools("");
  v.innerHTML = '<div class="pad muted">Loading the calendar…</div>';
  CAL.d = await api("/api/econ/calendar?days=21");
  calRender();
};

document.addEventListener("click", (ev) => {
  if (S.view !== "CAL") return;
  const m = ev.target.closest("[data-calmk]"), n = ev.target.closest("[data-calmin]");
  if (m) { const k = m.dataset.calmk; CAL.mk.has(k) ? CAL.mk.delete(k) : CAL.mk.add(k); calRender(); }
  if (n) { CAL.min = +n.dataset.calmin; calRender(); }
});
