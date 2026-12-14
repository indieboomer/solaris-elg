/* Exploratory analyses (protocol exploratory.yaml): forecast variants (lag, window, g, W1, PSF
   screen) each against its own red-noise null (synthetic), memory, dips and recovery; BH FDR. */
const XP = { code: "ELG-4", data: null, summary: null, variant: null, band: "r" };

async function xpProtocol() {
  const s = await api("/api/exploratory");
  XP.summary = s;
  const sp = s.exploratory_protocol || {}, st = sp.state || {}, box = $("#xp-protocol");
  box.innerHTML = "";
  box.append(el("div", {}, "Exploratory protocol ", el("code", {}, (sp.sha || "").slice(0, 16)), " · ",
    sp.frozen_sha === sp.sha ? el("b", {}, "frozen (exploratory)") : el("b", { class: "warn" }, "not frozen (freezes when the job starts)"),
    st.unblinded ? ` · first target results ${st.unblinded.utc}` : " · no target result yet", " · ",
    el("a", { href: "#", onclick: (e) => { e.preventDefault(); const pre = $("#xp-yaml"); pre.textContent = sp.text; pre.classList.toggle("hidden"); } }, "view exploratory.yaml")),
    el("div", { class: "row gap", style: "margin-top:.5rem" },
      el("button", { class: "btn", onclick: async () => { await api("/api/jobs", { method: "POST", body: { type: "exploratory", params: {} } }); location.hash = "#/center"; } },
        "Run exploratory analyses"), el("a", { href: "#/center", class: "small" }, "progress in Experiment Center")));
  const t = $("#xp-family"); t.innerHTML = "";
  if (!s.tests) { t.append(el("tr", {}, el("td", { class: "muted" }, s.status || "not run"))); return; }
  t.append(el("tr", {}, ...["test (target | analysis | variant)", "p", "q (BH)", ""].map((h) => el("th", {}, h))));
  for (const r of [...s.tests].sort((a, b) => a.p - b.p)) {
    const hit = r.q !== null && r.q <= s.q_threshold;
    t.append(el("tr", {}, el("td", {}, r.test), el("td", {}, fmt(r.p, 3)), el("td", {}, fmt(r.q, 3)), el("td", { class: hit ? "warn" : "muted" }, hit ? `q ≤ ${s.q_threshold}` : "")));
  }
  $("#xp-family-note").textContent = `${s.family_size} tests; ${s.significant_after_fdr.length} at q ≤ ${s.q_threshold}. ${s.note || ""}`;
}

function xpVariants(vs) {
  const ok = vs.filter((v) => v.status === "computed");
  const lab = (v) => v.key.replace(/\|/g, " · ");
  Plotly.react("xp-delta", [
    { x: ok.map(lab), y: ok.map((v) => v.null_q95), mode: "markers", name: "null 95 % (red noise, synthetic)",
      marker: { symbol: "line-ew-open", size: 16, color: COLORS.silver } },
    { x: ok.map(lab), y: ok.map((v) => v.delta), mode: "markers", name: "Δ target (± se)",
      error_y: { type: "data", array: ok.map((v) => v.delta_se || 0), color: "rgba(185,195,205,0.5)", thickness: 1 },
      marker: { size: 9, color: ok.map((v) => v.is_primary ? COLORS.amber : (v.p !== null && v.p < 0.05 ? COLORS.teal : COLORS.blue)) },
      customdata: ok.map((v) => [v.n_test, fmt(v.p, 3)]), hovertemplate: "%{x}<br>Δ %{y:.3f}, n %{customdata[0]}, p %{customdata[1]}<extra></extra>" },
  ], plotLayout({ margin: { l: 55, r: 10, t: 10, b: 150 }, xaxis: { tickangle: -45, type: "category" },
    yaxis: { title: "Δ (nats per unit)", zeroline: true, zerolinecolor: "rgba(190,205,220,0.3)" } }), PLOT_CFG);
  $("#xp-delta").on("plotly_click", (ev) => { const p = ev.points[0]; if (p) { XP.variant = ok.find((v) => lab(v) === p.x).key; xpUnits(); } });
  const t = $("#xp-variants"); t.innerHTML = "";
  t.append(el("tr", {}, ...["IR", "optical", "lag (d)", "window (d)", "PSF", "status", "Δ ± se", "n test", "null 95 %", "p", "Δ without one season (min … max)"].map((h) => el("th", {}, h))));
  for (const v of vs) {
    const lo = (v.leave_one_season_out || []).map((s) => s.delta_without).filter((x) => x !== null);
    t.append(el("tr", { class: "click" + (v.is_primary ? " sel" : ""), onclick: () => { XP.variant = v.key; xpUnits(); } },
      el("td", {}, v.ir_band), el("td", {}, v.optical_band), el("td", {}, v.optical_lag_days), el("td", {}, v.optical_window_days),
      el("td", {}, v.psf ? "yes" : "–"), el("td", { class: v.status === "computed" ? "" : "muted" }, v.is_primary ? "= primary (reference)" : v.status),
      el("td", {}, v.delta == null ? "–" : `${fmt(v.delta, 3)} ± ${fmt(v.delta_se, 3)}`), el("td", {}, v.n_test ?? "–"),
      el("td", {}, fmt(v.null_q95, 3)), el("td", {}, fmt(v.p, 3)),
      el("td", {}, lo.length ? `${fmt(Math.min(...lo), 2)} … ${fmt(Math.max(...lo), 2)}` : "–")));
  }
}

function xpUnits() {
  const v = (XP.data.variants || []).find((x) => x.key === XP.variant) || (XP.data.variants || []).find((x) => x.is_primary);
  if (!v) return;
  XP.variant = v.key;
  $("#xp-unit-title").textContent = `Per unit: ${v.key.replace(/\|/g, " · ")}`;
  const u = v.per_unit || [];
  const d = u.map((r) => tToDate(r.t));
  Plotly.react("xp-units", [
    { x: d, y: u.map((r) => r.y), error_y: { type: "data", array: u.map((r) => r.err), color: COLORS.silver }, mode: "markers", name: `${v.ir_band} measured`, marker: { color: COLORS.text, size: 8 } },
    { x: d, y: u.map((r) => r.m0_mean), error_y: { type: "data", array: u.map((r) => r.m0_sd), color: COLORS.grey }, mode: "markers", name: "M0 (IR history)", marker: { color: COLORS.grey, size: 7, symbol: "diamond" } },
    { x: d, y: u.map((r) => r.m1_mean), error_y: { type: "data", array: u.map((r) => r.m1_sd), color: COLORS.teal }, mode: "markers", name: "M1 (+ optical)", marker: { color: COLORS.teal, size: 7, symbol: "square" } },
    { x: d, y: u.map((r) => r.delta), type: "bar", name: "contribution to Δ", yaxis: "y2", marker: { color: u.map((r) => r.delta >= 0 ? "rgba(92,200,196,0.35)" : "rgba(215,106,106,0.35)") } },
  ], plotLayout({ yaxis: { title: `${v.ir_band} (mJy)` }, yaxis2: { title: "Δ (nats)", overlaying: "y", side: "right", showgrid: false } }), PLOT_CFG);
}

function xpMemory(m) {
  $("#xp-memory").textContent = m.status === "computed"
    ? `W2 history: forecasts from the whole past vs only the last ${m.train_window_units} units (M0, primary settings): ` +
      `${fmt(m.gain_long_over_short, 3)} ± ${fmt(m.se, 3)} nats per unit over ${m.n_test} units (positive = long memory helps). Descriptive, not in the family.`
    : `Memory: ${m.status}.`;
}

function xpDips(dp) {
  const box = $("#xp-dips-note");
  if (!dp || dp.status !== "computed") { box.textContent = `Dips: ${(dp || {}).status || "not run"}.`; Plotly.purge("xp-dips"); $("#xp-events").innerHTML = ""; return; }
  const seg = $("#xp-dband"); seg.innerHTML = "";
  Object.keys(dp.bands).forEach((b) => seg.append(el("button", { class: b === XP.band ? "on" : "", onclick: () => { XP.band = b; xpDips(dp); } }, `ZTF ${b}`)));
  if (!dp.bands[XP.band]) XP.band = Object.keys(dp.bands)[0];
  const b = dp.bands[XP.band], c = b.curve;
  const ev = b.events || [];
  Plotly.react("xp-dips", [
    { x: c.t.map(tToDate), y: c.resid_sigma, mode: "markers", name: "residual from the running median (σ)", marker: { size: 4, color: BAND_COLORS[XP.band] || COLORS.silver } },
    { x: ev.map((e) => tToDate(e.t_min)), y: ev.map((e) => e.depth_sigma), mode: "markers", name: "event minimum", marker: { size: 13, symbol: "triangle-down", color: COLORS.amber } },
  ], plotLayout({ yaxis: { title: "residual (robust σ)" },
    shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: -3, y1: -3, line: { color: COLORS.red, dash: "dot", width: 1 } }] }), PLOT_CFG);
  const nl = b.null || {};
  box.textContent = `${ev.length} event(s) in ${XP.band} (null: mean ${fmt(nl.n_events_mean, 2)}, 95 % ${fmt(nl.n_events_q95, 0)}; p ${fmt(b.p_n_events, 3)}). ` +
    `Fall faster than recovery: ${b.n_fast_fall} of ${b.n_fall_defined} (null pooled ${fmt(nl.frac_fast_fall_pooled, 2)}; p ${fmt(b.p_fast_fall, 3)}). ` +
    `Kaplan–Meier median recovery ${b.km_median_recovery_days == null ? "–" : fmt(b.km_median_recovery_days, 1) + " d"} (null ${fmt(nl.km_median_recovery_q50, 1)} d), ${b.n_censored} censored. ` +
    `PSF screen removed ${dp.psf_excluded.length} exposure(s). Null series are synthetic (matched OU).`;
  const t = $("#xp-events"); t.innerHTML = "";
  t.append(el("tr", {}, ...["minimum", "nights", "depth", "depth (σ)", "fall (d)", "recovery (d)", "censored", "fall faster", "other band"].map((h) => el("th", {}, h))));
  for (const e of ev) t.append(el("tr", {}, el("td", {}, tToISO(e.t_min)), el("td", {}, e.n_nights), el("td", {}, fmt(e.depth, 3)),
    el("td", {}, fmt(e.depth_sigma, 2)), el("td", {}, e.fall_days == null ? "–" : fmt(e.fall_days, 1)), el("td", {}, fmt(e.recovery_days, 1)),
    el("td", {}, e.recovery_censored ? "yes" : "no"), el("td", {}, e.fast_fall == null ? "–" : (e.fast_fall ? "yes" : "no")),
    el("td", {}, e.confirmed_other_band == null ? "no simultaneous data" : (e.confirmed_other_band ? "confirmed" : "not confirmed"))));
}

async function xpLoad() {
  XP.data = await api(`/api/exploratory/${XP.code}`);
  const d = XP.data, na = $("#xp-na"), body = $("#xp-body");
  if (d.status !== "computed") {
    na.classList.remove("hidden"); body.classList.add("hidden");
    na.innerHTML = ""; na.append(el("p", { class: "muted" }, `${XP.code}: ${d.status}. Run the exploratory analyses above (after the download).`));
    return;
  }
  na.classList.add("hidden"); body.classList.remove("hidden");
  xpVariants(d.variants || []); xpUnits(); xpMemory(d.memory || {}); xpDips(d.dips);
}

S.views.exploratory = {
  async init() {
    fillTargetSelect($("#xp-target"), XP.code);
    $("#xp-target").onchange = (e) => { XP.code = e.target.value; XP.variant = null; xpLoad(); };
  },
  async show() { await xpProtocol(); await xpLoad(); },
};
