/* Sky: ELG-1, ELG-4, ELG-5 on an offline all-sky map (Plotly, Mollweide), each target's field
   (controls pool, Gaia neighbours, WISE/ZTF beams) and optional online imagery (Aladin Lite, CDS).
   Only real catalogue positions are drawn. Mollweide fallback helpers adapted from SOLARIS sky.js (rev 761754f). */
const SKY = { data: null, frame: "eq", fields: {}, cur: "ELG-4", aladin: null, showPools: true, showConst: true, region: false, figures: null };

const R2D = 180 / Math.PI, D2R = Math.PI / 180;
function galToEq(l, b) {
  const raG = 192.85948 * D2R, decG = 27.12825 * D2R, lNCP = 122.93192 * D2R, L = l * D2R, B = b * D2R;
  const d = Math.asin(Math.sin(B) * Math.sin(decG) + Math.cos(B) * Math.cos(decG) * Math.cos(lNCP - L));
  const y = Math.cos(B) * Math.sin(lNCP - L), x = Math.sin(B) * Math.cos(decG) - Math.cos(B) * Math.sin(decG) * Math.cos(lNCP - L);
  return [(((raG + Math.atan2(y, x)) * R2D) % 360 + 360) % 360, d * R2D];
}
function eqToGal(ra, dec) {
  const raG = 192.85948 * D2R, decG = 27.12825 * D2R, lNCP = 122.93192 * D2R, a = ra * D2R, d = dec * D2R;
  const b = Math.asin(Math.sin(d) * Math.sin(decG) + Math.cos(d) * Math.cos(decG) * Math.cos(a - raG));
  const y = Math.cos(d) * Math.sin(a - raG), x = Math.sin(d) * Math.cos(decG) - Math.cos(d) * Math.sin(decG) * Math.cos(a - raG);
  return [(((lNCP - Math.atan2(y, x)) * R2D) % 360 + 360) % 360, b * R2D];
}
function eclToEq(lam, beta) {
  const e = 23.4392911 * D2R, L = lam * D2R, B = beta * D2R;
  const d = Math.asin(Math.sin(B) * Math.cos(e) + Math.cos(B) * Math.sin(e) * Math.sin(L));
  const a = Math.atan2(Math.sin(L) * Math.cos(e) - Math.tan(B) * Math.sin(e), Math.cos(L));
  return [((a * R2D) % 360 + 360) % 360, d * R2D];
}
/* map coordinates: east to the left (astronomical convention), centre RA 180h / l = 0 */
function skyXY(ra, dec) {
  const [a, b] = SKY.frame === "gal" ? eqToGal(ra, dec) : [ra, dec];
  const c = SKY.frame === "gal" ? 0 : 180;
  return [-((((a - c) % 360) + 540) % 360 - 180), b];
}
function lineTrace(pts, name, color, dash, width = 1) {
  const lon = [], lat = [];
  let prev = null;
  for (const [ra, dec] of pts) {
    const [x, y] = skyXY(ra, dec);
    if (prev !== null && Math.abs(x - prev) > 180) { lon.push(null); lat.push(null); }
    lon.push(x); lat.push(y); prev = x;
  }
  return { type: "scattergeo", mode: "lines", lon, lat, name, hoverinfo: "name",
           line: { color, width, dash: dash || "solid" } };
}
const STATE_STYLE = {
  kept: ["kept (control)", COLORS.teal, 7], amplitude: ["lost: optical amplitude ratio", COLORS.amber, 5],
  infeasible: ["lost: test not feasible", COLORS.grey, 5], crowded: ["lost: crowded", COLORS.red, 5],
  "archive error": ["lost: archive error", COLORS.violet, 5], "not needed": ["not needed (n reached)", COLORS.blue, 5],
  "not downloaded": ["pool, not downloaded", "rgba(185,195,205,0.35)", 3], other: ["lost: other", COLORS.silver, 5],
};
const TARGET_COLOR = (r) => r.status === "computed" ? COLORS.teal : r.has_data ? COLORS.amber : COLORS.grey;

function drawSky() {
  const d = SKY.data; if (!d) return;
  const tr = [];
  const N = 361;
  tr.push(lineTrace(Array.from({ length: N }, (_, i) => galToEq(i, 0)), "Galactic plane", "rgba(185,195,205,0.55)", null, 1.4));
  tr.push(lineTrace(Array.from({ length: N }, (_, i) => galToEq(i, 10)), "|b| = 10°", "rgba(185,195,205,0.18)", "dot"));
  tr.push(lineTrace(Array.from({ length: N }, (_, i) => galToEq(i, -10)), "|b| = 10° ", "rgba(185,195,205,0.18)", "dot"));
  tr.push(lineTrace(Array.from({ length: N }, (_, i) => eclToEq(i, 0)), "Ecliptic", "rgba(226,170,79,0.55)", "dash"));
  tr.push(lineTrace(Array.from({ length: N }, (_, i) => [i, d.survey_limits.ztf_dec_min]), "ZTF southern limit (Dec −30°)",
    "rgba(215,106,106,0.5)", "dashdot"));
  const nep = skyXY(...d.survey_limits.nep);
  tr.push({ type: "scattergeo", mode: "markers+text", lon: [nep[0]], lat: [nep[1]], text: ["NEP"], textposition: "top center",
    textfont: { color: "rgba(226,170,79,0.8)", size: 10 }, marker: { symbol: "cross-thin", size: 9, color: COLORS.amber,
      line: { color: COLORS.amber, width: 1.5 } }, name: "North ecliptic pole", hoverinfo: "name" });
  if (SKY.showConst && SKY.figures) {
    const lon = [], lat = [], lx = [], ly = [], ln = [];
    for (const c of SKY.figures.constellations) {
      for (const line of c.lines) {
        let prev = null;
        for (const [ra, dec] of line) {
          const [x, y] = skyXY(ra, dec);
          if (prev !== null && Math.abs(x - prev) > 180) { lon.push(null); lat.push(null); }
          lon.push(x); lat.push(y); prev = x;
        }
        lon.push(null); lat.push(null);
      }
      const [x, y] = skyXY(...c.label);
      lx.push(x); ly.push(y); ln.push(c.name);
    }
    for (const c of SKY.figures.labels_only || []) { const [x, y] = skyXY(...c.label); lx.push(x); ly.push(y); ln.push(c.name); }
    tr.push({ type: "scattergeo", mode: "lines", lon, lat, name: "constellations (stick figures)", hoverinfo: "skip",
      line: { color: "rgba(120,150,210,0.55)", width: 1 } });
    tr.push({ type: "scattergeo", mode: "text", lon: lx, lat: ly, text: ln, name: "constellation names", showlegend: false, hoverinfo: "skip",
      textfont: { color: "rgba(150,175,225,0.85)", size: SKY.region ? 13 : 10, family: "Georgia, serif" } });
    const st = SKY.figures.stars, sxy = st.map((s) => skyXY(s.ra, s.dec));
    tr.push({ type: "scattergeo", mode: "markers+text", lon: sxy.map((q) => q[0]), lat: sxy.map((q) => q[1]), text: st.map((s) => s.name),
      textposition: "bottom center", textfont: { color: "rgba(230,235,240,0.7)", size: SKY.region ? 11 : 9 },
      marker: { size: st.map((s) => Math.max(3, 8 - 1.6 * (s.mag ?? 2))), color: "rgba(255,250,235,0.9)" }, name: "bright stars", showlegend: false,
      hovertemplate: "%{text}<extra></extra>" });
  }
  if (SKY.showPools) {
    for (const [code, f] of Object.entries(SKY.fields)) {
      if (!f.pool || !f.pool.length) continue;
      const xy = f.pool.map((p) => skyXY(p.ra, p.dec));
      tr.push({ type: "scattergeo", mode: "markers", lon: xy.map((q) => q[0]), lat: xy.map((q) => q[1]),
        marker: { size: 2.5, color: "rgba(92,200,196,0.45)" }, name: `${code} controls pool (${f.pool.length})`, hoverinfo: "name" });
    }
  }
  const w = d.withdrawn.filter((x) => x.ra !== undefined);
  if (w.length) {
    const xy = w.map((x) => skyXY(x.ra, x.dec));
    tr.push({ type: "scattergeo", mode: "markers+text", lon: xy.map((q) => q[0]), lat: xy.map((q) => q[1]),
      text: w.map((x) => x.code), textposition: "bottom center", textfont: { color: COLORS.muted, size: 10 },
      marker: { size: 9, symbol: "x-thin", color: COLORS.muted, line: { color: COLORS.muted, width: 1.5 } }, name: "withdrawn (not a control)",
      customdata: w.map((x) => [x.designation, x.status, x.ra.toFixed(3), x.dec.toFixed(3)]),
      hovertemplate: "%{text}<br>%{customdata[0]}<br>%{customdata[1]}<br>RA %{customdata[2]}°, Dec %{customdata[3]}° (approx.)<extra></extra>" });
  }
  const t = d.targets, xy = t.map((x) => skyXY(x.ra, x.dec));
  tr.push({ type: "scattergeo", mode: "markers+text", lon: xy.map((q) => q[0]), lat: xy.map((q) => q[1]),
    text: t.map((x) => x.code), textposition: t.map((x) => SKY.region && x.code === "ELG-4" ? "bottom center" : "top center"),
    textfont: { color: COLORS.text, size: SKY.region ? 14 : 12 },
    marker: { size: t.map((x) => x.code === SKY.cur ? 15 : 11), color: t.map(TARGET_COLOR), line: { color: "#fff", width: t.map((x) => x.code === SKY.cur ? 2 : 0.8) } },
    name: "ELG targets", customdata: t.map((x) => [x.ra.toFixed(4), x.dec.toFixed(4), x.l.toFixed(2), x.b.toFixed(2), x.ecl_lat.toFixed(2), x.status, x.constellation || ""]),
    hovertemplate: "<b>%{text}</b> · %{customdata[6]}<br>RA %{customdata[0]}°, Dec %{customdata[1]}°<br>l %{customdata[2]}°, b %{customdata[3]}°" +
      "<br>ecliptic lat %{customdata[4]}°<br>%{customdata[5]}<extra></extra>" });
  const ctr = skyXY(205, 45);                          // the three targets lie around RA 14h, Dec +45
  const geo = { projection: { type: "mollweide" }, showland: false, showcoastlines: false, showcountries: false, showocean: false,
    showframe: true, framecolor: "rgba(190,205,220,0.35)", bgcolor: "#05070a",
    lonaxis: { showgrid: true, dtick: 30, gridcolor: "rgba(92,200,196,0.13)", range: SKY.region ? [ctr[0] - 50, ctr[0] + 50] : [-180, 180] },
    lataxis: { showgrid: true, dtick: 30, gridcolor: "rgba(92,200,196,0.13)", range: SKY.region ? [2, 88] : [-90, 90] } };
  const ann = SKY.region ? [{ xref: "paper", yref: "paper", x: 0.5, y: 1.0, xanchor: "center", yanchor: "bottom", showarrow: false,
    text: "SOLARIS-ELG · ELG-1 (Hercules), ELG-4 (Boötes), ELG-5 (Camelopardalis) · catalogue positions (Gaia DR3, 2MASS)",
    font: { size: 11, color: "rgba(185,195,205,0.75)" } }] : [];
  const lab = SKY.frame === "gal" ? "Galactic (l, b), centre l = 0°, l increases to the left" : "Equatorial J2000, centre RA = 12h, RA increases to the left (east)";
  Plotly.react("sky-map", tr, plotLayout({ geo, margin: { l: 5, r: 5, t: SKY.region ? 28 : 5, b: 5 }, showlegend: !SKY.region,
    legend: { orientation: "v", x: 0, y: 0, bgcolor: "rgba(5,7,10,0.6)", font: { size: 10 } }, annotations: ann }), PLOT_CFG);
  $("#sky-frame-note").textContent = lab;
  const m = $("#sky-map");
  m.removeAllListeners && m.removeAllListeners("plotly_click");
  m.on("plotly_click", (ev) => { const p = ev.points[0]; if (p && p.data.name === "ELG targets") selectSkyTarget(t[p.pointIndex].code); });
}

function targetTable() {
  const tb = $("#sky-table"); tb.innerHTML = "";
  tb.append(el("tr", {}, ...["target", "constellation", "RA", "Dec", "l", "b", "ecl. lat", "G", "BP−RP", "distance", "WISE visits", "forecastable", "status"].map((h) => el("th", {}, h))));
  for (const r of SKY.data.targets) {
    tb.append(el("tr", { class: "click" + (r.code === SKY.cur ? " sel" : ""), onclick: () => selectSkyTarget(r.code) },
      el("td", {}, el("span", { class: "sw", style: `background:${TARGET_COLOR(r)}` }), " " + r.code),
      el("td", {}, r.constellation || "–"), el("td", {}, fmt(r.ra, 4)), el("td", {}, fmt(r.dec, 4)), el("td", {}, fmt(r.l, 2)), el("td", {}, fmt(r.b, 2)),
      el("td", {}, fmt(r.ecl_lat, 2)), el("td", {}, fmt(r.gaia_g, 2)), el("td", {}, fmt(r.bp_rp, 2)),
      el("td", {}, r.parallax ? `${(1000 / r.parallax).toFixed(1)} pc` : "–"),
      el("td", {}, r.n_wise_visits ?? "–"), el("td", {}, r.n_forecastable ?? "–"),
      el("td", { class: "wrap", title: r.verdict || "" }, r.status + (r.delta !== null && r.delta !== undefined ? ` · Δ ${fmt(r.delta, 3)} ± ${fmt(r.delta_se, 3)}` : ""))));
  }
  const w = SKY.data.withdrawn.map((x) => `${x.code} (${x.designation.replace(/_/g, " ")}; ${x.status})`).join(" · ");
  $("#sky-withdrawn").textContent = "Withdrawn, shown for transparency only: " + w + ". Their positions come from the designation and are approximate.";
}

function tangent(ra0, dec0, ra, dec) {   // gnomonic offsets in degrees (x positive to the east)
  const a = (ra - ra0) * D2R, d = dec * D2R, d0 = dec0 * D2R;
  const c = Math.sin(d0) * Math.sin(d) + Math.cos(d0) * Math.cos(d) * Math.cos(a);
  return [Math.cos(d) * Math.sin(a) / c * R2D, (Math.cos(d0) * Math.sin(d) - Math.sin(d0) * Math.cos(d) * Math.cos(a)) / c * R2D];
}
function circle(r, n = 120) { return [Array.from({ length: n + 1 }, (_, i) => r * Math.cos(2 * Math.PI * i / n)), Array.from({ length: n + 1 }, (_, i) => r * Math.sin(2 * Math.PI * i / n))]; }

function drawField(f) {
  const tr = [], c0 = f.gaia_match || { ra: f.ra, dec: f.dec };
  if (f.radius_deg) {
    const [cx, cy] = circle(f.radius_deg);
    tr.push({ x: cx, y: cy, mode: "lines", line: { color: "rgba(190,205,220,0.3)", dash: "dot", width: 1 }, name: `field radius ${f.radius_deg}°`, hoverinfo: "name" });
  }
  const groups = {};
  for (const p of f.pool) (groups[p.reason] = groups[p.reason] || []).push(p);
  for (const [k, ps] of Object.entries(groups).sort((a, b) => (a[0] === "not downloaded" ? -1 : 0) - (b[0] === "not downloaded" ? -1 : 0))) {
    const st = STATE_STYLE[k] || STATE_STYLE.other, xy = ps.map((p) => tangent(c0.ra, c0.dec, p.ra, p.dec));
    tr.push({ x: xy.map((q) => q[0]), y: xy.map((q) => q[1]), mode: "markers", type: "scattergl", name: `${st[0]} (${ps.length})`,
      marker: { size: st[2], color: st[1] },
      customdata: ps.map((p) => [p.source_id, fmt(p.g, 2), fmt(p.bp_rp, 2), fmt(p.parallax, 2), p.delta === null || p.delta === undefined ? "–" : fmt(p.delta, 3)]),
      hovertemplate: "Gaia DR3 %{customdata[0]}<br>G %{customdata[1]}, BP−RP %{customdata[2]}, ϖ %{customdata[3]} mas<br>Δ %{customdata[4]}<extra>" + st[0] + "</extra>" });
  }
  tr.push({ x: [0], y: [0], mode: "markers+text", text: [f.code], textposition: "top center", textfont: { color: COLORS.text },
    marker: { size: 13, symbol: "star", color: COLORS.amber, line: { color: "#fff", width: 1 } }, name: f.code, hoverinfo: "name" });
  const lim = (f.radius_deg || 1) * 1.08;
  Plotly.react("sky-field", tr, plotLayout({ margin: { l: 55, r: 10, t: 10, b: 40 },
    xaxis: { title: "ΔRA·cos Dec (deg, east ←)", autorange: false, range: [lim, -lim], gridcolor: "rgba(190,205,220,0.07)", zeroline: false },
    yaxis: { title: "ΔDec (deg)", range: [-lim, lim], scaleanchor: "x", gridcolor: "rgba(190,205,220,0.07)", zeroline: false },
    legend: { orientation: "v", x: 1.02, y: 1, font: { size: 10 } } }), PLOT_CFG);
  const n = f.pool.length;
  $("#sky-field-note").innerHTML = n
    ? `${n} Gaia DR3 stars in the field pass the catalogue tolerances (controls pool, as downloaded); ` +
      `${f.n_kept ?? 0} of ${f.n_wanted ?? "–"} wanted controls kept. Colours give the reason each candidate was lost; ` +
      `Δ for lost stars is descriptive only. Protocol ${f.controls_protocol_sha ? f.controls_protocol_sha.slice(0, 12) : "–"}.`
    : "The controls step has not run for this target on this volume, so the field shows only the target.";
}

function drawClose(f) {
  const tr = [], m = f.gaia_match;
  const ra0 = m ? m.ra : f.ra, dec0 = m ? m.dec : f.dec, as = 3600;
  for (const [r, name, col, dash] of [[3.2, "WISE W2 beam (FWHM 6.4″)", COLORS.violet, "solid"], [1.0, "ZTF PSF (FWHM ≈ 2″)", COLORS.red, "solid"],
    [6.0, "crowding rule (6″ radius)", "rgba(190,205,220,0.35)", "dot"]]) {
    const [cx, cy] = circle(r);
    tr.push({ x: cx, y: cy, mode: "lines", name, hoverinfo: "name", line: { color: col, width: 1, dash } });
  }
  if (f.neighbours.length) {
    const xy = f.neighbours.map((n) => tangent(ra0, dec0, n.ra, n.dec).map((v) => v * as));
    tr.push({ x: xy.map((q) => q[0]), y: xy.map((q) => q[1]), mode: "markers", name: `Gaia neighbours (${f.neighbours.length})`,
      marker: { size: f.neighbours.map((n) => Math.max(4, 16 - (n.phot_g_mean_mag || 20) * 0.6)), color: COLORS.silver },
      customdata: f.neighbours.map((n) => [n.source_id, fmt(n.phot_g_mean_mag, 2), fmt(n.sep_declared_arcsec, 2)]),
      hovertemplate: "Gaia %{customdata[0]}<br>G %{customdata[1]}, %{customdata[2]}″ from the declared position<extra></extra>" });
  }
  const dp = tangent(ra0, dec0, f.ra, f.dec).map((v) => v * as);
  tr.push({ x: [dp[0]], y: [dp[1]], mode: "markers", name: "declared position (author, J2000)", marker: { symbol: "x-thin", size: 11, color: COLORS.amber, line: { color: COLORS.amber, width: 2 } } });
  if (m) {
    // proper-motion track 2010.5 (AllWISE) – 2024.5 (end of NEOWISE / ZTF), relative to the Gaia epoch
    const ys = [2010.5, 2014.0, 2016.0, 2019.0, 2021.5, 2024.5];
    const px = ys.map((y) => (m.pmra || 0) / 1000 * (y - (m.ref_epoch || 2016))), py = ys.map((y) => (m.pmdec || 0) / 1000 * (y - (m.ref_epoch || 2016)));
    tr.push({ x: px, y: py, mode: "lines+markers", name: "target, proper-motion track 2010.5–2024.5", text: ys.map(String),
      line: { color: COLORS.teal, width: 1.5 }, marker: { size: 5, color: COLORS.teal }, hovertemplate: "epoch %{text}<extra></extra>" });
  }
  tr.push({ x: [0], y: [0], mode: "markers", name: `Gaia match (epoch ${m ? m.ref_epoch : "–"})`, marker: { symbol: "star", size: 13, color: COLORS.amber, line: { color: "#fff", width: 1 } } });
  Plotly.react("sky-close", tr, plotLayout({ margin: { l: 55, r: 10, t: 10, b: 40 },
    xaxis: { title: "ΔRA·cos Dec (arcsec, east ←)", range: [16, -16], gridcolor: "rgba(190,205,220,0.07)", zeroline: false },
    yaxis: { title: "ΔDec (arcsec)", range: [-16, 16], scaleanchor: "x", gridcolor: "rgba(190,205,220,0.07)", zeroline: false },
    legend: { orientation: "v", x: 1.02, y: 1, font: { size: 10 } } }), PLOT_CFG);
  $("#sky-close-note").textContent = m
    ? `Gaia ${m.source_id}: G ${fmt(m.phot_g_mean_mag, 2)}, ${fmt(m.sep_declared_arcsec, 2)}″ from the declared position; ` +
      `${f.neighbours.length} other Gaia source(s) within 15″ (the Gaia query radius).`
    : "No Gaia match on this volume yet (run the ingestion); only the declared position is shown.";
}

async function selectSkyTarget(code) {
  SKY.cur = code;
  $("#sky-target").value = code;
  if (!SKY.fields[code]) SKY.fields[code] = await api(`/api/sky/${code}`);
  drawSky(); targetTable();
  drawField(SKY.fields[code]); drawClose(SKY.fields[code]);
  if (SKY.aladin) { const f = SKY.fields[code], m = f.gaia_match || f; SKY.aladin.gotoRaDec(m.ra, m.dec); }
  if (location.hash !== `#/sky/${code}`) history.replaceState(null, "", `#/sky/${code}`);
}

const SURVEYS = [["P/DSS2/color", "DSS2 colour (optical)"], ["P/PanSTARRS/DR1/color-z-zg-g", "Pan-STARRS DR1 (optical)"],
  ["P/2MASS/color", "2MASS (near-IR)"], ["P/allWISE/color", "AllWISE (mid-IR, W1–W4)"]];
function loadScript(src, timeoutMs = 10000) {
  return new Promise((resolve, reject) => {
    const s = document.createElement("script"), t = setTimeout(() => reject(new Error("timeout")), timeoutMs);
    s.src = src; s.onload = () => { clearTimeout(t); resolve(); }; s.onerror = () => { clearTimeout(t); reject(new Error("load error")); };
    document.head.appendChild(s);
  });
}
async function loadImagery() {
  const b = $("#sky-img-load"); b.disabled = true; b.textContent = "loading…";
  try {
    await loadScript("https://aladin.cds.unistra.fr/AladinLite/api/v3/latest/aladin.js");
    await A.init;
    const f = SKY.fields[SKY.cur] || {}, m = f.gaia_match || f;
    $("#sky-aladin").classList.remove("hidden");
    SKY.aladin = A.aladin("#sky-aladin", { survey: $("#sky-survey").value, fov: 0.03, target: `${m.ra} ${m.dec}`,
      showReticle: true, showCooGrid: false, showFrame: true, showZoomControl: true, showFullscreenControl: true,
      showLayersControl: false, showGotoControl: false, showProjectionControl: false, showSimbadPointerControl: true });
    const cat = A.catalog({ name: "ELG targets", sourceSize: 14, color: COLORS.amber, shape: "circle" });
    SKY.aladin.addCatalog(cat);
    cat.addSources(SKY.data.targets.map((t) => A.source(t.ra, t.dec, { name: t.code })));
    $("#sky-survey").onchange = () => SKY.aladin.setImageSurvey($("#sky-survey").value);
    b.classList.add("hidden"); $("#sky-survey").classList.remove("hidden");
  } catch (e) {
    b.disabled = false; b.textContent = "retry imagery";
    $("#sky-img-note").textContent = `Imagery unavailable (${e.message}). The maps above work offline.`;
  }
}

S.views.sky = {
  async init() {
    fillTargetSelect($("#sky-target"), SKY.cur);
    $("#sky-target").onchange = (e) => selectSkyTarget(e.target.value);
    $("#sky-frame").onclick = () => { SKY.frame = SKY.frame === "eq" ? "gal" : "eq";
      $("#sky-frame").textContent = SKY.frame === "eq" ? "Galactic frame" : "Equatorial frame"; drawSky(); };
    $("#sky-pools").onchange = (e) => { SKY.showPools = e.target.checked; drawSky(); };
    $("#sky-const").onchange = (e) => { SKY.showConst = e.target.checked; drawSky(); };
    if (/[?&]region=1/.test(location.search)) { SKY.region = true; $("#sky-region").textContent = "whole sky"; }
    $("#sky-region").onclick = () => { SKY.region = !SKY.region; $("#sky-region").textContent = SKY.region ? "whole sky" : "targets region"; drawSky(); };
    $("#sky-png").onclick = () => Plotly.downloadImage("sky-map", { format: "png", width: 1920, height: 1080,
      filename: `solaris-elg-sky-${SKY.region ? "region" : "all"}` });
    try { SKY.figures = await (await fetch("data/constellations.json")).json(); } catch (e) { SKY.figures = null; }
    SURVEYS.forEach(([id, n]) => $("#sky-survey").append(el("option", { value: id }, n)));
    $("#sky-img-load").onclick = loadImagery;
  },
  async show(args) {
    SKY.data = await api("/api/sky");
    SKY.fields = {};
    await Promise.all(SKY.data.targets.map(async (t) => { SKY.fields[t.code] = await api(`/api/sky/${t.code}`); }));
    const code = (args && args[0] && SKY.data.targets.some((t) => t.code === args[0])) ? args[0] : SKY.cur;
    await selectSkyTarget(code);
  },
};
