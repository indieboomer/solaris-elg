/* Object Lab: common time axis for ZTF and WISE with separate scales, visits, SED, identification */
const OL = { code: "ELG-4", version: "clean", scale: "flux", lc: null, detail: null };
const ZP_AB = 3631e3, ZP_W = { W1: 309.540e3, W2: 171.787e3 };
const toMag = (f, zp) => (f > 0 ? -2.5 * Math.log10(f / zp) : null);
const magErr = (f, e) => (f > 0 && e !== null ? 1.0857 * e / f : null);

function lcTraces() {
  const d = OL.lc, mag = OL.scale === "mag", tr = [];
  for (const s of Object.values(d.ztf)) {
    tr.push({ x: s.t.map(tToDate), y: mag ? s.mag : s.flux, type: "scattergl", mode: "markers", yaxis: "y",
      name: `ZTF ${s.band} exp (${s.oid})`, legendgroup: `z${s.band}${s.oid}`, showlegend: false,
      marker: { size: 3, color: BAND_COLORS[s.band] || COLORS.grey, opacity: 0.22 }, hoverinfo: "skip" });
  }
  for (const s of Object.values(d.ztf_nights)) {
    const zp = ZP_AB;
    tr.push({ x: s.t.map(tToDate), y: mag ? s.flux.map((f) => toMag(f, zp)) : s.flux, type: "scatter", mode: "markers",
      yaxis: "y", name: `ZTF ${s.band} nights · oid ${s.oid}`, legendgroup: `z${s.band}${s.oid}`,
      error_y: { type: "data", array: mag ? s.flux.map((f, i) => magErr(f, s.flux_err[i])) : s.flux_err, thickness: 0.6, width: 0, color: "rgba(200,200,200,.35)" },
      marker: { size: 4, color: BAND_COLORS[s.band] || COLORS.grey, symbol: s.oid.startsWith("15") ? "diamond" : "circle" },
      customdata: s.n_exp.map((n, i) => [n, s.night[i]]),
      hovertemplate: `ZTF ${s.band} %{x|%Y-%m-%d}<br>%{y:.4f}<br>%{customdata[0]} exposures<extra>oid ${s.oid}</extra>` });
  }
  for (const [inst, w] of Object.entries(d.wise)) {
    for (const b of ["W1", "W2"]) {
      const k = b.toLowerCase();
      tr.push({ x: w.t.map(tToDate), y: mag ? w[`${k}mpro`] : w[`${k}_flux`], type: "scattergl", mode: "markers", yaxis: "y2",
        name: `${inst} ${b} exp`, showlegend: false, marker: { size: 3, color: BAND_COLORS[b], opacity: 0.25 }, hoverinfo: "skip" });
    }
  }
  for (const b of ["W1", "W2"]) {
    const k = b.toLowerCase(), v = d.visits;
    tr.push({ x: v.map((r) => tToDate(r.t)), y: v.map((r) => (mag ? r[`${k}_mag`] : r[`${k}_flux`])), type: "scatter",
      mode: "markers", yaxis: "y2", name: `${b} visits`,
      error_y: { type: "data", array: v.map((r) => (mag ? magErr(r[`${k}_flux`], r[`${k}_flux_err`]) : r[`${k}_flux_err`])), thickness: 1, width: 3, color: BAND_COLORS[b] },
      marker: { size: 8, color: BAND_COLORS[b], line: { color: "#05070a", width: 1 } },
      customdata: v.map((r) => [r.visit, r.n_exp, r.instrument, r.ztf_r_nights_30d_before]),
      hovertemplate: `${b} visit %{customdata[0]} · %{x|%Y-%m-%d}<br>%{y:.4f}<br>%{customdata[1]} exposures (%{customdata[2]})<br>ZTF r nights in 30 d before: %{customdata[3]}<extra></extra>` });
  }
  return tr;
}

function seasonLines() {
  const jd0 = OL.lc.conjunction_jd0; if (!jd0) return [];
  const all = [...Object.values(OL.lc.ztf).flatMap((s) => s.t), ...OL.lc.visits.map((v) => v.t)];
  if (!all.length) return [];
  const lo = Math.min(...all), hi = Math.max(...all), shapes = [];
  const t0 = jd0 - 2400000.5;
  for (let k = Math.floor((lo - t0) / 365.2422) - 1; k <= Math.ceil((hi - t0) / 365.2422) + 1; k++) {
    const t = t0 + k * 365.2422;
    if (t < lo - 200 || t > hi + 200) continue;
    shapes.push({ type: "rect", xref: "x", yref: "paper", x0: tToDate(t - 25), x1: tToDate(t + 25), y0: 0, y1: 1,
      fillcolor: "rgba(226,170,79,0.05)", line: { width: 0 } });
  }
  return shapes;
}

function drawLC() {
  const mag = OL.scale === "mag";
  const lay = plotLayout({
    height: 560, margin: { l: 70, r: 15, t: 30, b: 40 }, hovermode: "closest", shapes: seasonLines(),
    xaxis: Object.assign(plotLayout().xaxis, { type: "date", anchor: "y2" }),
    yaxis: Object.assign({}, plotLayout().yaxis, { domain: [0.55, 1], title: mag ? "ZTF mag (AB)" : "ZTF flux (mJy)", autorange: mag ? "reversed" : true }),
    yaxis2: Object.assign({}, plotLayout().yaxis, { domain: [0, 0.45], title: mag ? "WISE mag (Vega)" : "WISE flux (mJy)", autorange: mag ? "reversed" : true }),
    legend: { orientation: "h", y: 1.07, font: { size: 9 } },
  });
  Plotly.react("ol-lc", lcTraces(), lay, PLOT_CFG);
  const p = $("#ol-lc");
  p.removeAllListeners && p.removeAllListeners("plotly_click");
  p.on("plotly_click", (ev) => {
    const pt = ev.points[0];
    if (pt && pt.data.name.endsWith("visits")) showVisit(pt.customdata[0]);
  });
}

function showVisit(i) {
  const v = OL.lc.visits.find((r) => r.visit === i); if (!v) return;
  const nights = Object.values(OL.lc.ztf_nights).filter((s) => s.band === "r").flatMap((s) =>
    s.t.map((t, j) => ({ t, oid: s.oid, flux: s.flux[j], n: s.n_exp[j] }))).filter((n) => n.t < v.t_start && n.t >= v.t_start - 30)
    .sort((a, b) => a.t - b.t);
  const box = $("#ol-visit"); box.innerHTML = "";
  box.append(el("h4", {}, `Visit ${v.visit} · ${v.instrument} · season ${v.season}`),
    el("table", { class: "kv small" },
      el("tr", {}, el("td", {}, "Span"), el("td", {}, `${tToISO(v.t_start)} → ${tToISO(v.t_end)} (${v.n_exp} exposures)`)),
      el("tr", {}, el("td", {}, "W1"), el("td", {}, `${fmt(v.w1_flux, 3)} ± ${fmt(v.w1_flux_err, 3)} mJy (${fmt(v.w1_mag, 3)} mag)`)),
      el("tr", {}, el("td", {}, "W2"), el("td", {}, `${fmt(v.w2_flux, 3)} ± ${fmt(v.w2_flux_err, 3)} mJy (${fmt(v.w2_mag, 3)} mag)`)),
      el("tr", {}, el("td", {}, "W2 reduced χ² within visit"), el("td", {}, fmt(v.w2_chi2r, 2))),
      el("tr", {}, el("td", {}, "Optical cut-off (visit start)"), el("td", {}, tToISO(v.t_start))),
      el("tr", {}, el("td", {}, "ZTF r nights in the 30 d before"), el("td", {}, `${nights.length} ${nights.length >= 3 ? "(≥ 3: usable)" : "(< 3: visit would be rejected)"}`)),
      ...forecastRows(v)),
    el("div", { class: "tiny muted" }, nights.length ? "ZTF r nights in the window (exposures): " +
      nights.map((n) => `${tToISO(n.t)} (${n.n})`).join(", ") : "No ZTF r night in the 30 d window."));
}

function forecastRows(v) {
  const fc = OL.analysis && OL.analysis.forecast;
  const row = (a, b) => el("tr", {}, el("td", {}, a), el("td", {}, b));
  if (v.instrument !== "NEOWISE") return [row("Forecast M0 / M1", "not forecast (AllWISE predates ZTF)")];
  if (!fc) return [row("Forecast M0 / M1", "N/A — the analysis has not been run (Controls & Models)")];
  const u = (fc.units || []).find((x) => v.t_start >= x.t_start - 1e-6 && v.t_start <= x.t_end + 1e-6);
  if (!u) return [row("Forecast M0 / M1", "N/A — visit not in a forecast unit")];
  const f = (fc.forecasts || []).find((x) => x.unit === u.unit);
  const head = row("Forecast unit", `${u.unit} (${u.n_visits} visit(s) merged into one pass, ${u.n_exp} exposures) · W2 ${fmt(u.y, 3)} ± ${fmt(u.err, 3)} mJy · optical feature ${u.x == null ? "none" : fmt(u.x, 4)}`);
  if (fc.status !== "computed") return [head, row("Forecast M0 / M1", `N/A — ${fc.status}`)];
  if (!f) return [head, row("Forecast M0 / M1", Number.isFinite(u.x) ? "training unit (not forecast)" : "not usable: < 3 ZTF r nights before the unit")];
  return [head,
    row("Forecast M0 (IR only)", `${fmt(f.m0_mean, 3)} ± ${fmt(f.m0_sd, 3)} mJy · log p ${fmt(f.m0_logp, 3)}`),
    row("Forecast M1 (+ ZTF r)", `${fmt(f.m1_mean, 3)} ± ${fmt(f.m1_sd, 3)} mJy · log p ${fmt(f.m1_logp, 3)}`),
    row("Contribution to Δ", `${fmt(f.delta, 3)} nats (trained on ${f.n_train} earlier units; cut-off ${tToISO(f.cutoff)})`)];
}

function drawSED() {
  const sed = (OL.detail.summary || {}).sed || [];
  const det = sed.filter((p) => !p.upper_limit), ul = sed.filter((p) => p.upper_limit);
  Plotly.react("ol-sed", [
    { x: det.map((p) => p.wavelength_um), y: det.map((p) => p.nu_fnu_W_m2), text: det.map((p) => p.band), mode: "markers+text",
      textposition: "top center", type: "scatter", name: "catalogue", marker: { color: COLORS.teal, size: 8 },
      error_y: { type: "data", array: det.map((p) => (p.flux_err_mjy ? p.nu_fnu_W_m2 * p.flux_err_mjy / p.flux_mjy : 0)), thickness: 1 },
      hovertemplate: "%{text} %{x} µm<br>νFν %{y:.3e} W/m²<extra></extra>" },
    { x: ul.map((p) => p.wavelength_um), y: ul.map((p) => p.nu_fnu_W_m2), text: ul.map((p) => p.band), mode: "markers+text",
      textposition: "top center", type: "scatter", name: "upper limit", marker: { color: COLORS.amber, size: 10, symbol: "triangle-down" } },
  ], plotLayout({ height: 300, xaxis: Object.assign({}, plotLayout().xaxis, { type: "log", title: "λ (µm)" }),
    yaxis: Object.assign({}, plotLayout().yaxis, { type: "log", title: "νFν (W m⁻²)", exponentformat: "e" }) }), PLOT_CFG);
}

function drawTables() {
  const s = OL.detail.summary;
  const vt = $("#ol-visits"); vt.innerHTML = "";
  vt.append(el("tr", {}, ...["#", "instrument", "start", "end", "exp", "season", "W1 mJy", "±", "W2 mJy", "±", "W2 χ²ᵣ", "ZTF r nights 30 d"].map((h) => el("th", {}, h))));
  for (const v of OL.detail.visits) vt.append(el("tr", { class: "click", onclick: () => showVisit(v.visit) },
    el("td", {}, v.visit), el("td", {}, v.instrument), el("td", {}, tToISO(v.t_start)), el("td", {}, tToISO(v.t_end)),
    el("td", {}, v.n_exp), el("td", {}, v.season), el("td", {}, fmt(v.w1_flux)), el("td", {}, fmt(v.w1_flux_err)),
    el("td", {}, fmt(v.w2_flux)), el("td", {}, fmt(v.w2_flux_err)), el("td", {}, fmt(v.w2_chi2r, 2)),
    el("td", { class: v.ztf_r_nights_30d_before >= 3 ? "" : "muted" }, v.ztf_r_nights_30d_before)));
  const ct = $("#ol-cuts"); ct.innerHTML = "";
  ct.append(el("tr", {}, el("th", {}, "step"), el("th", {}, "before"), el("th", {}, "after"), el("th", {}, "removed")));
  for (const c of s.cuts) ct.append(el("tr", {}, el("td", { class: "wrap" }, c.step), el("td", {}, c.n_before), el("td", {}, c.n_after), el("td", {}, c.removed)));
  const g = s.gaia || {}, id = s.identification || {}, box = $("#ol-ident"); box.innerHTML = "";
  if (g.status === "ok") {
    const m = g.match;
    box.append(el("table", { class: "kv small" },
      el("tr", {}, el("td", {}, "Release used"), el("td", {}, `${g.release} (epoch ${g.ref_epoch})`)),
      el("tr", {}, el("td", {}, "Nearest source"), el("td", {}, `${m.source_id} at ${fmt(m.sep_declared_arcsec, 2)}″ · G ${fmt(m.phot_g_mean_mag, 2)} · BP−RP ${fmt(m.bp_rp, 2)}`)),
      el("tr", {}, el("td", {}, "Declared ID"), el("td", {}, `${OL.detail.target.gaia_id_declared} (declared ${OL.detail.target.gaia_release_declared}) — ${g.declared_id_equals_match ? "same number in this release" : "not the same number in this release"}; not assumed identical across releases`)),
      el("tr", {}, el("td", {}, "Proper motion"), el("td", {}, `${fmt(m.pmra, 2)}, ${fmt(m.pmdec, 2)} mas/yr · parallax ${fmt(m.parallax, 3)} mas · RUWE ${fmt(m.ruwe, 2)}`)),
      el("tr", {}, el("td", {}, "Variability flag"), el("td", {}, m.phot_variable_flag || "–")),
      el("tr", {}, el("td", {}, "ZTF object ids"), el("td", {}, (id.ztf_oids || []).join(", ") || "–")),
      el("tr", {}, el("td", {}, "WISE median offset"), el("td", {}, `${fmt(id.wise_median_sep_arcsec, 2)}″ · AllWISE nb ${id.allwise_nb ?? "–"}`)),
      el("tr", {}, el("td", {}, "Issues"), el("td", { class: id.issues && id.issues.length ? "warn" : "" }, (id.issues || []).join("; ") || "none found"))));
    const nb = g.neighbours || [];
    if (nb.length) {
      const t = el("table", { class: "table" }, el("tr", {}, ...["source_id", "sep ″", "G", "BP−RP"].map((h) => el("th", {}, h))));
      nb.forEach((n) => t.append(el("tr", {}, el("td", {}, n.source_id), el("td", {}, fmt(n.sep_declared_arcsec, 2)), el("td", {}, fmt(n.phot_g_mean_mag, 2)), el("td", {}, fmt(n.bp_rp, 2)))));
      box.append(el("div", { class: "tiny muted" }, `Gaia neighbours within 15″: ${nb.length}`), t);
    } else box.append(el("div", { class: "tiny muted" }, "No other Gaia source within 15″."));
  } else box.append(el("p", { class: "warn small" }, "Gaia unavailable: positions are not propagated with proper motion."));
  const st = $("#ol-sources"); st.innerHTML = "";
  st.append(el("tr", {}, ...["source", "status", "release", "records", "size", "retrieved (UTC)", "sha256"].map((h) => el("th", {}, h))));
  for (const [k, v] of Object.entries(s.sources || {})) st.append(el("tr", {}, el("td", {}, k), el("td", { class: v.status === "ok" ? "" : "warn" }, v.status || "–"),
    el("td", {}, v.release || v.error || "–"), el("td", {}, v.n_records ?? "–"), el("td", {}, fmtBytes(v.bytes)), el("td", {}, v.retrieved_utc || "–"),
    el("td", { class: "tiny", title: v.query || v.url || "" }, (v.sha256 || "").slice(0, 16))));
}

async function olLoad() {
  $("#ol-title").textContent = OL.code;
  OL.detail = await api(`/api/objects/${OL.code}`);
  const t = OL.detail.target;
  $("#ol-sub").textContent = `Gaia ${t.gaia_id_declared} (declared ${t.gaia_release_declared}) · WISEA ${t.wisea} · RA ${t.ra} Dec ${t.dec}`;
  $("#ol-csv").href = `/api/objects/${OL.code}/visits.csv`;
  $("#ol-empty").classList.toggle("hidden", OL.detail.has_data);
  $("#ol-body").classList.toggle("hidden", !OL.detail.has_data);
  if (!OL.detail.has_data) return;
  OL.lc = await api(`/api/objects/${OL.code}/lightcurve?version=${OL.version}`);
  try { OL.analysis = await api(`/api/analysis/${OL.code}`); } catch (e) { OL.analysis = null; }
  $("#ol-timeinfo").textContent = `· t: ${OL.lc.time} · ${OL.version}`;
  drawLC(); drawSED(); drawTables();
}

function segInit(id, key) {
  $$(`#${id} button`).forEach((b) => b.onclick = () => {
    $$(`#${id} button`).forEach((x) => x.classList.toggle("on", x === b));
    OL[key] = b.dataset.v;
    if (key === "version") olLoad(); else drawLC();
  });
}

S.views.object = {
  init() {
    fillTargetSelect($("#ol-target"), OL.code);
    $("#ol-target").onchange = () => { location.hash = `#/object/${$("#ol-target").value}`; };
    segInit("ol-version", "version"); segInit("ol-scale", "scale");
  },
  show(args) {
    if (args && args[0]) OL.code = decodeURIComponent(args[0]).toUpperCase();
    $("#ol-target").value = OL.code;
    olLoad().catch((e) => { $("#ol-sub").textContent = String(e); });
  },
};
