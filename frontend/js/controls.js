/* Controls & Models: protocol state, primary test per target, simulations (synthetic), power, matched controls */
const CT = { code: "ELG-4" };
const SCEN_COLORS = { measurement_noise: COLORS.grey, red_noise: COLORS.silver, common_trend: COLORS.amber,
  spots: COLORS.green, dust_occultation: COLORS.blue, neighbour_blend: COLORS.violet };

async function ctProtocol() {
  const [pr, sm] = await Promise.all([api("/api/protocol"), api("/api/analysis")]);
  const box = $("#ctl-protocol"); box.innerHTML = "";
  const st = pr.state || {};
  box.append(
    el("div", {}, "Protocol ", el("code", {}, pr.sha.slice(0, 16)), " · ",
      pr.frozen ? el("b", {}, pr.confirmatory ? "frozen (confirmatory)" : "frozen (exploratory, after unblinding)") : el("b", { class: "warn" }, "not frozen"),
      st.unblinded ? ` · first target forecast ${st.unblinded.utc}` : " · no target forecast yet",
      " · ", el("a", { href: "#", onclick: (e) => { e.preventDefault(); ctShowProtocol(pr.text); } }, "view protocol.yaml")),
    el("div", { class: "row gap", style: "margin-top:.5rem" },
      el("button", { class: "btn", onclick: () => ctSubmit("analysis") }, "Run analysis (freeze → simulate → forecast → controls)"),
      el("a", { href: "#/center", class: "small" }, "progress in Experiment Center")));
  const t = $("#ctl-summary"); t.innerHTML = "";
  t.append(el("tr", {}, ...["target", "status", "Δ (nats/unit)", "n test", "MAE M1−M0 (mJy)", "threshold Δ95 (red noise)",
    "power at minimal effect", "controls", "p (controls)", "p Holm", "leakage check", "verdict"].map((h) => el("th", {}, h))));
  for (const r of sm.targets || []) t.append(el("tr", { class: "click", onclick: () => { CT.code = r.code; $("#ctl-target").value = r.code; ctLoad(); } },
    el("td", {}, r.code), el("td", {}, r.status), el("td", {}, r.delta == null ? "–" : `${fmt(r.delta, 3)} ± ${fmt(r.delta_se, 3)}`),
    el("td", {}, r.n_test ?? "–"), el("td", {}, fmt(r.mae_difference, 4)), el("td", {}, fmt(r.threshold, 3)),
    el("td", { class: r.power_ok === false ? "warn" : "" }, r.power_at_minimal_effect == null ? "–" : fmt(r.power_at_minimal_effect, 2)),
    el("td", {}, r.n_controls ?? "–"), el("td", {}, r.p_controls == null ? "–" : `${fmt(r.p_controls, 3)} (res. ${fmt(r.p_controls_resolution, 3)})`),
    el("td", {}, fmt(r.p_holm, 3)), el("td", {}, r.leakage || "–"), el("td", { class: "wrap small" }, r.verdict || "–")));
  if (sm.status) t.append(el("tr", {}, el("td", { colspan: 12, class: "muted" }, sm.status)));
}

function ctShowProtocol(text) {
  const na = $("#ctl-na"); na.classList.remove("hidden"); na.innerHTML = "";
  na.append(el("h4", {}, "protocol.yaml"), el("pre", { class: "tiny scroll", style: "max-height:420px" }, text),
    el("button", { class: "btn ghost", onclick: () => na.classList.add("hidden") }, "close"));
}

async function ctSubmit(type) {
  await api("/api/jobs", { method: "POST", body: { type, params: {} } });
  location.hash = "#/center";
}

async function ctLoad() {
  const d = await api(`/api/analysis/${CT.code}`);
  CT.d = d;
  $("#ctl-title").textContent = `Primary test · ${CT.code}`;
  const na = $("#ctl-na"); const body = $("#ctl-body");
  const fc = d.forecast, sim = d.simulations;
  if (!fc || fc.status !== "computed") {
    na.classList.remove("hidden"); body.classList.add("hidden"); na.innerHTML = "";
    const f = (fc && fc.feasibility) || (sim && sim.feasibility);
    na.append(el("h4", {}, `${CT.code}: ${fc ? fc.status : (sim ? sim.status : "not run")}`),
      el("p", { class: "small muted" }, typeof d.status === "string" ? d.status :
        f ? `Forecast units ${f.n_units}; with ≥ 3 ZTF r nights in the 30 d before: ${f.n_usable}; forecastable after 6 training units: ${f.n_test} in ${f.test_seasons} season(s). ` +
          "The protocol needs ≥ 4 forecasts in ≥ 2 seasons. No forecast, simulation power or control comparison is reported for this target; it is not counted as a result."
          : "The analysis has not been run for this target."));
    return;
  }
  na.classList.add("hidden"); body.classList.remove("hidden");
  const rows = fc.forecasts;
  const x = rows.map((r) => tToDate(r.t));
  Plotly.react("ctl-fc", [
    { x, y: rows.map((r) => r.y), error_y: { type: "data", array: rows.map((r) => r.err), visible: true, thickness: 1 }, mode: "markers", name: "observed W2", marker: { color: COLORS.text, size: 7 } },
    { x, y: rows.map((r) => r.m0_mean), error_y: { type: "data", array: rows.map((r) => r.m0_sd), visible: true, thickness: 1 }, mode: "markers", name: "M0 (IR only)", marker: { color: COLORS.grey, symbol: "diamond", size: 7 } },
    { x, y: rows.map((r) => r.m1_mean), error_y: { type: "data", array: rows.map((r) => r.m1_sd), visible: true, thickness: 1 }, mode: "markers", name: "M1 (+ ZTF r)", marker: { color: COLORS.teal, symbol: "square", size: 7 } },
  ], plotLayout({ xaxis: Object.assign(plotLayout().xaxis, { type: "date" }), yaxis: Object.assign({}, plotLayout().yaxis, { title: "W2 flux (mJy)" }) }), PLOT_CFG);
  Plotly.react("ctl-contrib", [{ x, y: rows.map((r) => r.delta), type: "bar", name: "Δ per unit",
    marker: { color: rows.map((r) => r.delta >= 0 ? COLORS.teal : COLORS.red) },
    customdata: rows.map((r) => [r.unit, r.season, r.x_nights, r.n_train]),
    hovertemplate: "unit %{customdata[0]} · season %{customdata[1]}<br>Δ %{y:.3f} nats<br>%{customdata[2]} r nights · trained on %{customdata[3]} units<extra></extra>" }],
    plotLayout({ xaxis: Object.assign(plotLayout().xaxis, { type: "date" }), yaxis: Object.assign({}, plotLayout().yaxis, { title: "log p(M1) − log p(M0)" }),
      shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: fc.delta, y1: fc.delta, line: { color: COLORS.amber, dash: "dot" } }] }), PLOT_CFG);

  // null distributions (synthetic)
  const sr = d.sim_rows || [];
  const scen = Object.keys(SCEN_COLORS);
  const traces = scen.map((s) => ({ x: sr.filter((r) => r[0] === s && r[3] != null).map((r) => r[3]), type: "histogram", name: s.replace("_", " "),
    opacity: 0.55, marker: { color: SCEN_COLORS[s] }, nbinsx: 40 }));
  const sh = [];
  if (sim && sim.threshold != null) sh.push({ type: "line", yref: "paper", y0: 0, y1: 1, x0: sim.threshold, x1: sim.threshold, line: { color: COLORS.silver, dash: "dash" } });
  sh.push({ type: "line", yref: "paper", y0: 0, y1: 1, x0: fc.delta, x1: fc.delta, line: { color: COLORS.amber, width: 3 } });
  Plotly.react("ctl-null", traces, plotLayout({ barmode: "overlay", shapes: sh, xaxis: Object.assign(plotLayout().xaxis, { title: "Δ (nats/unit)" }) }), PLOT_CFG);
  const sp = fc.scenario_percentiles || {};
  $("#ctl-null-note").textContent = `SYNTHETIC · M = ${sim.M} per scenario. Dashed: threshold (95th percentile under red noise) ${fmt(sim.threshold, 3)}. ` +
    `Amber: ${CT.code} Δ = ${fmt(fc.delta, 3)}; its percentile in each scenario: ` + Object.entries(sp).map(([k, v]) => `${k.replace("_", " ")} ${fmt(100 * v, 0)} %`).join(", ") + ".";

  // power heatmap
  const pw = sim.power || [];
  const fs = [...new Set(pw.map((r) => r.f))].sort((a, b) => a - b), lags = [...new Set(pw.map((r) => r.lag))].sort((a, b) => a - b);
  const z = lags.map((l) => fs.map((f) => (pw.find((r) => r.f === f && r.lag === l) || {}).rate_above_threshold ?? null));
  Plotly.react("ctl-power", [{ type: "heatmap", x: fs.map((f) => `${f * 100}%`), y: lags.map((l) => `${l} d`), z, zmin: 0, zmax: 1,
    colorscale: [[0, "#11161d"], [0.8, "#2f6f6c"], [1, COLORS.teal]], text: z.map((r) => r.map((v) => v == null ? "" : v.toFixed(2))), texttemplate: "%{text}",
    hovertemplate: "explained fraction %{x} · lag %{y}<br>power %{z:.2f}<extra></extra>" }],
    plotLayout({ xaxis: Object.assign(plotLayout().xaxis, { type: "category", title: "fraction of W2 variance driven by the optical latent" }),
      yaxis: Object.assign({}, plotLayout().yaxis, { type: "category", title: "IR lag" }) }), PLOT_CFG);
  $("#ctl-power-note").textContent = `SYNTHETIC. Power = share of realizations with Δ above the red-noise threshold (resolution ${fmt(sim.resolution, 3)}). ` +
    `At the minimal effect of interest (50 %, lag 0): ${fmt(sim.power_at_minimal_effect, 2)} — ${sim.power_ok ? "≥ 0.8, a null result is informative" : "< 0.8: a null result cannot exclude the minimal effect"}. ` +
    `Smallest explained fraction with power ≥ 0.8 at lag 0: ${sim.detection_limit_f_lag0 == null ? "none tested" : sim.detection_limit_f_lag0 * 100 + " %"}.`;

  // controls
  const ctl = d.controls;
  const bt = $("#ctl-balance"), lt = $("#ctl-lost"); bt.innerHTML = ""; lt.innerHTML = "";
  if (!ctl) {
    Plotly.purge("ctl-dist"); $("#ctl-dist").innerHTML = "";
    $("#ctl-dist-note").textContent = "N/A — controls have not been computed yet for this protocol (job 'Matched control stars').";
  } else {
    const cd = ctl.controls.map((c) => c.delta);
    Plotly.react("ctl-dist", [{ x: cd, type: "histogram", nbinsx: 30, marker: { color: COLORS.silver }, name: "controls" }],
      plotLayout({ shapes: [{ type: "line", yref: "paper", y0: 0, y1: 1, x0: fc.delta, x1: fc.delta, line: { color: COLORS.amber, width: 3 } }],
        xaxis: Object.assign(plotLayout().xaxis, { title: "Δ (nats/unit)" }) }), PLOT_CFG);
    const above = cd.filter((v) => v >= fc.delta).length;
    $("#ctl-dist-note").textContent = `${ctl.n_kept} of ${ctl.n_wanted} wanted controls (pool ${ctl.n_pool}, downloaded ${ctl.n_downloaded}). ` +
      `${above} control(s) with Δ ≥ ${CT.code}: p = ${fmt((1 + above) / (1 + cd.length), 3)} (resolution ${fmt(1 / (1 + cd.length), 3)}). ` +
      (ctl.exchangeable ? "Target inside the 5–95 % range of every matched feature." : "WARNING: target outside the controls' 5–95 % range for at least one feature; controls are not exchangeable.");
    bt.append(el("tr", {}, ...["feature", "target", "controls median", "5 %", "95 %", "target percentile", "inside"].map((h) => el("th", {}, h))));
    for (const b of ctl.balance) bt.append(el("tr", {}, el("td", {}, b.feature), el("td", {}, fmt(b.target, 3)), el("td", {}, fmt(b.controls_median, 3)),
      el("td", {}, fmt(b.controls_q05, 3)), el("td", {}, fmt(b.controls_q95, 3)), el("td", {}, b.target_percentile == null ? "–" : fmt(100 * b.target_percentile, 0) + " %"),
      el("td", { class: b.inside_5_95 ? "" : "warn" }, b.inside_5_95 ? "yes" : "no")));
    lt.append(el("tr", {}, el("th", {}, "Gaia DR3"), el("th", {}, "reason"), el("th", { title: "computed before the frozen exclusion rule was applied; never used in p" }, "Δ (descriptive only)")));
    for (const l of ctl.lost) lt.append(el("tr", {}, el("td", {}, l.source_id), el("td", { class: "wrap small" }, l.reason), el("td", {}, fmt(l.delta_descriptive, 3))));
  }
  const it = $("#ctl-influence"); it.innerHTML = "";
  it.append(el("tr", {}, el("th", {}, "left out"), el("th", {}, "Δ without")));
  for (const s of fc.leave_one_season_out) it.append(el("tr", {}, el("td", {}, `season ${s.season} (${s.n_removed} units)`), el("td", {}, fmt(s.delta_without, 3))));
  for (const u of fc.leave_one_unit_out) it.append(el("tr", {}, el("td", {}, `unit ${u.unit}`), el("td", {}, fmt(u.delta_without, 3))));
  it.append(el("tr", {}, el("td", {}, "leakage check"), el("td", {}, `${fc.leakage.status} (${fc.leakage.n_units_checked ?? 0} forecasts compared after changing all later data)`)));
}

S.views.controls = {
  async init() {
    await loadTargets();
    fillTargetSelect($("#ctl-target"), CT.code);
    $("#ctl-target").onchange = (e) => { CT.code = e.target.value; ctLoad(); };
  },
  async show() { await ctProtocol(); await ctLoad(); },
};
