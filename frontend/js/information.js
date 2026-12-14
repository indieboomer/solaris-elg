/* Information layer (secondary protocol, exploratory): admissibility, metrics vs matched OU null
   (synthetic), recovery checks, seasons, influence, WISE inside visits, control pool, BH FDR. */
const IN = { code: "ELG-4", band: "r", data: null, summary: null, metric: "mi_lag3" };
const IN_LABEL = {
  amplitude: "amplitude (relative sd, noise removed)", permutation_entropy: "permutation entropy (order 3)",
  lempel_ziv: "Lempel–Ziv complexity", ordinal_irreversibility: "ordinal time irreversibility (bits)",
  pred_gain: "predictive gain OU vs white noise (nats/night)", memory_gain: "memory: fitted τ vs short τ (nats/night)",
  unusual_season_z: "most unusual season (max robust z)",
};
const inLabel = (m) => IN_LABEL[m] || (m.startsWith("mi_lag") ? `mutual information at ${m.slice(6)} d (bits)`
  : m.startsWith("asym_lag") ? `increment skewness at ${m.slice(8)} d` : m);

async function inProtocol() {
  const s = await api("/api/information");
  IN.summary = s;
  const sp = s.secondary_protocol || {}, st = sp.state || {}, box = $("#in-protocol");
  box.innerHTML = "";
  box.append(el("div", {}, "Secondary protocol ", el("code", {}, (sp.sha || "").slice(0, 16)), " · ",
    sp.frozen_sha === sp.sha ? el("b", {}, "frozen (exploratory)") : el("b", { class: "warn" }, "not frozen (freezes when the job starts)"),
    st.unblinded ? ` · first target metrics ${st.unblinded.utc}` : " · no target metric yet", " · ",
    el("a", { href: "#", onclick: (e) => { e.preventDefault(); const pre = $("#in-yaml"); pre.textContent = sp.text; pre.classList.toggle("hidden"); } }, "view secondary.yaml")),
    el("div", { class: "row gap", style: "margin-top:.5rem" },
      el("button", { class: "btn", onclick: async () => { await api("/api/jobs", { method: "POST", body: { type: "information", params: {} } }); location.hash = "#/center"; } },
        "Run information layer"), el("a", { href: "#/center", class: "small" }, "progress in Experiment Center")));
  const t = $("#in-family"); t.innerHTML = "";
  if (!s.tests) { t.append(el("tr", {}, el("td", { class: "muted" }, s.status || "not run"))); return; }
  t.append(el("tr", {}, ...["test (target | instrument band | metric)", "p", "q (BH)", ""].map((h) => el("th", {}, h))));
  for (const r of [...s.tests].sort((a, b) => a.p - b.p)) {
    const hit = r.q !== null && r.q <= s.q_threshold;
    t.append(el("tr", {}, el("td", {}, r.test), el("td", {}, fmt(r.p, 3)), el("td", {}, fmt(r.q, 3)),
      el("td", { class: hit ? "warn" : "muted" }, hit ? `q ≤ ${s.q_threshold}` : "")));
  }
  $("#in-family-note").textContent = `${s.family_size} tests with a defined p-value; ${s.significant_after_fdr.length} at q ≤ ${s.q_threshold}. ` +
    "N/A metrics are not in the family. " + (s.note || "");
}

function inMetricsTable(b) {
  const t = $("#in-metrics"); t.innerHTML = "";
  t.append(el("tr", {}, ...["metric", "target", "null 5–95 % (synthetic)", "percentile", "p", "recovery AUC", "status"].map((h) => el("th", {}, h))));
  const q = {};
  for (const r of IN.summary.tests || []) q[r.test] = r.q;
  for (const [m, v] of Object.entries(b.metrics || {})) {
    const auc = Object.entries(v.recovery_auc || {}).map(([k, a]) => `${k.replace("_", " ")} ${a == null ? "–" : fmt(a, 2)}`).join(", ");
    const qq = q[`${IN.code}|ZTF ${IN.band}|${m}`];
    t.append(el("tr", { class: "click", onclick: () => { IN.metric = m; inControls(); } },
      el("td", {}, inLabel(m)), el("td", {}, v.value == null ? "–" : fmt(v.value, 3)),
      el("td", {}, v.null_q05 == null ? "–" : `${fmt(v.null_q05, 3)} … ${fmt(v.null_q95, 3)}`),
      el("td", {}, v.percentile == null ? "–" : fmt(v.percentile, 2)),
      el("td", {}, v.p == null ? "–" : fmt(v.p, 3) + (qq != null ? ` (q ${fmt(qq, 3)})` : "")),
      el("td", { class: "small" }, auc || "–"),
      el("td", { class: "wrap small " + (v.status === "ok" ? "" : "muted") }, v.status === "ok" ? "ok" : `N/A: ${v.reason}`)));
  }
}

function inIntervals(b) {
  const ms = Object.entries(b.metrics || {}).filter(([, v]) => v.value != null && v.null_q05 != null);
  const z = ms.map(([, v]) => { const s = (v.null_q95 - v.null_q05) / 3.29 || 1; return (v.value - v.null_median) / s; });
  const lab = ms.map(([m]) => inLabel(m));
  Plotly.react("in-intervals", [
    { x: ms.map(() => -1.645), y: lab, mode: "markers", marker: { symbol: "line-ns-open", size: 14, color: COLORS.silver }, name: "null 5 %", hoverinfo: "skip" },
    { x: ms.map(() => 1.645), y: lab, mode: "markers", marker: { symbol: "line-ns-open", size: 14, color: COLORS.silver }, name: "null 95 %", hoverinfo: "skip" },
    { x: z, y: lab, mode: "markers", name: `${IN.code} (${IN.band})`, marker: { size: 11, color: ms.map(([, v]) => v.status === "ok" ? COLORS.teal : COLORS.grey) },
      customdata: ms.map(([, v]) => [fmt(v.value, 3), v.status === "ok" ? `p ${fmt(v.p, 3)}` : "N/A"]),
      hovertemplate: "%{y}<br>value %{customdata[0]}, %{customdata[1]}<br>%{x:.2f} null sd from the null median<extra></extra>" },
  ], plotLayout({ margin: { l: 300, r: 15, t: 10, b: 40 }, showlegend: false,
    xaxis: { title: "standardised distance from the matched OU null (null 5–95 % = ±1.645)", zeroline: true, zerolinecolor: "rgba(190,205,220,0.3)" },
    shapes: [{ type: "rect", x0: -1.645, x1: 1.645, yref: "paper", y0: 0, y1: 1, fillcolor: "rgba(185,195,205,0.07)", line: { width: 0 } }] }), PLOT_CFG);
}

function inSeasons(b) {
  const rows = b.seasons || [];
  const ms = ["amplitude", "mi_lag3", "mi_lag10", "asym_lag3", "asym_lag10"];
  const tr = ms.map((m, i) => ({ x: rows.map((r) => r.season), y: rows.map((r) => r[m]), name: inLabel(m), mode: "lines+markers",
    yaxis: i === 0 ? "y" : "y2", line: { width: 1.2 } }));
  const u = (b.unusual_season || {})._max;
  Plotly.react("in-seasons", tr, plotLayout({ margin: { l: 55, r: 55, t: 30, b: 40 },
    xaxis: { title: "ZTF season", dtick: 1, gridcolor: "rgba(190,205,220,0.07)" }, yaxis: { title: "amplitude", gridcolor: "rgba(190,205,220,0.07)" },
    yaxis2: { title: "MI (bits) / skewness", overlaying: "y", side: "right", showgrid: false },
    legend: { orientation: "h", y: 1.18, font: { size: 9 } },
    shapes: u ? [{ type: "rect", xref: "x", x0: u.season - 0.4, x1: u.season + 0.4, yref: "paper", y0: 0, y1: 1,
      fillcolor: "rgba(226,170,79,0.15)", line: { width: 0 } }] : [] }), PLOT_CFG);
  $("#in-seasons-note").textContent = u
    ? `Most unusual season: ${u.season} on ${inLabel(u.metric)} (robust z ${fmt(u.z, 2)}). The same selection is repeated in every synthetic realization; ` +
      `its null status: ${(b.metrics.unusual_season_z || {}).status === "ok" ? "p " + fmt(b.metrics.unusual_season_z.p, 3) : "N/A – " + (b.metrics.unusual_season_z || {}).reason}.`
    : "Fewer than 3 seasons with enough nights.";
  const t = $("#in-influence"); t.innerHTML = "";
  const keys = ["amplitude", "pred_gain", "memory_gain", "mi_lag3", "mi_lag10", "asym_lag3", "asym_lag10"];
  t.append(el("tr", {}, el("th", {}, "season left out"), ...keys.map((k) => el("th", {}, k.replace("_", " ")))));
  t.append(el("tr", {}, el("td", {}, "none"), ...keys.map((k) => el("td", {}, fmt((b.metrics[k] || {}).value, 3)))));
  for (const r of b.influence || []) t.append(el("tr", {}, el("td", {}, r.season_left_out), ...keys.map((k) => el("td", {}, fmt(r[k], 3)))));
}

function inWise(w) {
  const t = $("#in-wise"); t.innerHTML = "";
  t.append(el("tr", {}, ...["band", "segments", "metric", "target", "null 5–95 % (shuffled inside visits)", "p", "recovery AUC", "status"].map((h) => el("th", {}, h))));
  for (const [band, b] of Object.entries(w || {})) {
    const sg = b._segments || {};
    for (const [m, v] of Object.entries(b).filter(([k]) => !k.startsWith("_"))) {
      t.append(el("tr", {}, el("td", {}, band), el("td", { class: "small" }, `${sg.n_segments ?? 0} visits, ${sg.n_exposures ?? 0} exp.`),
        el("td", {}, inLabel(m)), el("td", {}, v.value == null ? "–" : fmt(v.value, 4)),
        el("td", {}, v.null_q05 == null ? "–" : `${fmt(v.null_q05, 4)} … ${fmt(v.null_q95, 4)}`), el("td", {}, v.p == null ? "–" : fmt(v.p, 3)),
        el("td", { class: "small" }, Object.entries(v.recovery_auc || {}).map(([k, a]) => `${k} ${fmt(a, 2)}`).join(", ") || "–"),
        el("td", { class: "wrap small" }, v.status === "ok" ? "ok" : `N/A: ${v.reason}`)));
    }
  }
}

function inControls() {
  const c = (IN.data || {}).controls || {}, b = ((IN.data || {}).bands || {}).r || {};
  const stars = (c.stars || []).filter((s) => s.status === "ok");
  const m = IN.metric;
  const tv = ((b.metrics || {})[m] || {}).value, ta = ((b.metrics || {}).amplitude || {}).value;
  $("#in-ctl-metric").value = m;
  Plotly.react("in-controls", [
    { x: stars.map((s) => s.amplitude), y: stars.map((s) => s[m]), mode: "markers", name: `control pool (${stars.length})`,
      marker: { size: 6, color: COLORS.silver, opacity: 0.7 }, text: stars.map((s) => s.source_id), hovertemplate: "Gaia %{text}<br>amp %{x:.3f}<br>%{y:.3f}<extra></extra>" },
    ...(tv != null ? [{ x: [ta], y: [tv], mode: "markers+text", text: [IN.code], textposition: "top center", name: IN.code,
      marker: { size: 13, symbol: "star", color: COLORS.amber, line: { color: "#fff", width: 1 } } }] : []),
  ], plotLayout({ xaxis: { title: "optical amplitude (ZTF r, relative sd)", type: "log", tickvals: [0.001, 0.003, 0.01, 0.03, 0.1, 0.3], ticktext: ["0.001", "0.003", "0.01", "0.03", "0.1", "0.3"], gridcolor: "rgba(190,205,220,0.07)" }, yaxis: { title: inLabel(m), gridcolor: "rgba(190,205,220,0.07)" } }), PLOT_CFG);
  $("#in-controls-note").textContent = c.status === "computed"
    ? `${stars.length} stars of the downloaded control pool with ≥ 60 r nights, same PSF screen and metrics (no simulations). ` +
      "Descriptive only: the metrics depend on amplitude and star type (SOLARIS R8), so the target is read against stars of similar amplitude."
    : `Control pool: ${c.reason || "not computed"}.`;
}

async function inLoad() {
  IN.data = await api(`/api/information/${IN.code}`);
  const d = IN.data, na = $("#in-na"), body = $("#in-body");
  if (!d.bands || d.status === "not run" || d.status === "no data") {
    na.classList.remove("hidden"); body.classList.add("hidden");
    na.innerHTML = ""; na.append(el("p", { class: "muted" }, `${IN.code}: ${d.status || "not run"}. Run the information layer above (after the download).`));
    return;
  }
  na.classList.add("hidden"); body.classList.remove("hidden");
  const bands = Object.keys(d.bands);
  const seg = $("#in-band"); seg.innerHTML = "";
  bands.forEach((bn) => seg.append(el("button", { class: bn === IN.band ? "on" : "", onclick: () => { IN.band = bn; inLoad(); } }, `ZTF ${bn}`)));
  if (!d.bands[IN.band]) IN.band = bands[0];
  const b = d.bands[IN.band];
  const ad = $("#in-adm"); ad.innerHTML = "";
  if (b.status !== "computed") {
    ad.append(el("div", { class: "warn" }, `ZTF ${IN.band}: N/A – ${b.reason}`));
    ["#in-metrics", "#in-influence"].forEach((id) => { $(id).innerHTML = ""; });
    Plotly.purge("in-intervals"); Plotly.purge("in-seasons");
  } else {
    const sg = b.segments || {};
    ad.append(el("div", {}, `${b.n_nights} nights · matched OU null: τ = ${fmt(b.ou_fit.tau, 1)} d, sd = ${fmt(b.ou_fit.sd, 3)} · `,
      sg.admissible ? `equal-cadence measures on ${sg.n_segments} segments (${sg.n_bins} bins of ${sg.bin_days} d)`
        : el("span", { class: "warn" }, `equal-cadence measures N/A: ${sg.reason}`)));
    inMetricsTable(b); inIntervals(b); inSeasons(b);
  }
  const ex = d.psf_excluded || [];
  $("#in-excluded").textContent = ex.length
    ? `PSF screen removed ${ex.length} exposure(s): ` + ex.map((e) => `${e.band} night ${e.night} (${fmt(e.mag, 2)} mag, chi ${fmt(e.chi, 1)}, sharp ${fmt(e.sharp, 2)})`).join("; ")
    : "PSF screen removed no exposure.";
  inWise(d.wise);
  inControls();
}

S.views.information = {
  async init() {
    fillTargetSelect($("#in-target"), IN.code);
    $("#in-target").onchange = (e) => { IN.code = e.target.value; inLoad(); };
    const sel = $("#in-ctl-metric");
    ["amplitude", "pred_gain", "memory_gain", "mi_lag3", "mi_lag10", "mi_lag30", "mi_lag100", "mi_lag300", "asym_lag3", "asym_lag10", "asym_lag30"]
      .forEach((m) => sel.append(el("option", { value: m }, inLabel(m))));
    sel.onchange = (e) => { IN.metric = e.target.value; inControls(); };
  },
  async show() { await inProtocol(); await inLoad(); },
};
