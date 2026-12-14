/* Controls v2 (0.5.0, protocol controls_v2.yaml): variability-matched controls from the whole ZTF
   sky; the identical frozen test; p against the controls; Holm. Shown below the primary test. */
const CV = { scope: "standard" };

async function cvLoad() {
  const s = await api(`/api/controls_v2?scope=${CV.scope}`);
  const sp = s.controls_v2_protocol || {}, st = sp.state || {}, box = $("#cv-protocol");
  box.innerHTML = "";
  box.append(el("div", {}, "Controls v2 protocol ", el("code", {}, (sp.sha || "").slice(0, 16)), " · ",
    sp.frozen_sha === sp.sha ? el("b", {}, "frozen") : el("b", { class: "warn" }, "not frozen (freezes when the job starts)"),
    st.unblinded ? ` · first result ${st.unblinded.utc}` : "", " · ",
    el("a", { href: "#", onclick: (e) => { e.preventDefault(); const pre = $("#cv-yaml"); pre.textContent = sp.text; pre.classList.toggle("hidden"); } }, "view controls_v2.yaml")),
    el("div", { class: "row gap", style: "margin-top:.5rem" },
      ...["standard", "extended"].map((sc) => el("button", { class: "btn" + (sc === CV.scope ? "" : " ghost"), onclick: () => { CV.scope = sc; cvLoad(); } }, `${sc} sky`)),
      el("button", { class: "btn", onclick: async () => { await api("/api/jobs", { method: "POST", body: { type: "controls_v2", params: { scope: CV.scope } } }); location.hash = "#/center"; } },
        `Run controls v2 (${CV.scope})`)));
  const t = $("#cv-summary"); t.innerHTML = "";
  t.append(el("tr", {}, ...["target", "status", "Δ", "pool", "kept", "p", "p (Holm)", "verdict"].map((h) => el("th", {}, h))));
  for (const r of s.targets || []) t.append(el("tr", {}, el("td", {}, r.code), el("td", {}, r.status), el("td", {}, fmt(r.delta, 3)),
    el("td", {}, r.n_pool ?? "–"), el("td", {}, r.n_kept ?? "–"), el("td", {}, fmt(r.p_controls, 3)), el("td", {}, fmt(r.p_holm, 3)),
    el("td", { class: "wrap small" }, r.verdict || "")));
  const d = await api(`/api/controls_v2/${CT.code}?scope=${CV.scope}`);
  const body = $("#cv-body");
  if (d.status !== "computed") { body.classList.add("hidden"); $("#cv-na").textContent = `${CT.code}: ${d.status} (${CV.scope} sky).`; return; }
  body.classList.remove("hidden"); $("#cv-na").textContent = "";
  const cs = d.controls;
  Plotly.react("cv-scatter", [
    { x: cs.map((c) => c.opt_amp_train), y: cs.map((c) => c.delta), mode: "markers", name: "controls (real stars)",
      error_y: { type: "data", array: cs.map((c) => c.delta_se || 0), color: "rgba(185,195,205,0.35)", thickness: 1 },
      marker: { size: 7, color: COLORS.silver }, text: cs.map((c) => c.source_id),
      hovertemplate: "Gaia DR3 %{text}<br>amplitude %{x:.3f}, Δ %{y:.3f}<extra></extra>" },
    { x: [d.target_features.opt_amp_train], y: [d.target_delta], mode: "markers", name: CT.code,
      error_y: { type: "data", array: [d.target_delta_se || 0], color: COLORS.amber }, marker: { size: 13, color: COLORS.amber, symbol: "star" } },
  ], plotLayout({ xaxis: { title: "ZTF r training amplitude (robust sd)", type: "log" }, yaxis: { title: "Δ (nats per unit)", zeroline: true } }), PLOT_CFG);
  $("#cv-note").textContent = `${d.n_kept} controls kept of ${d.n_downloaded} downloaded (pool ${d.n_pool} from ${d.tiles.length} Gaia sky tiles). ` +
    (d.p_controls != null ? `${CT.code} Δ ${fmt(d.target_delta, 3)}; controls median ${fmt(d.controls_median, 3)}, 95 % ${fmt(d.controls_q95, 3)}; p = ${fmt(d.p_controls, 3)} (resolution ${fmt(d.p_resolution, 3)}). ` : "") +
    (d.interpretable ? "Exchangeable on the required features." : `Not interpretable (needs ≥ ${d.min_controls} controls and the target inside the 5–95 % range of the required features).`);
  const bt = $("#cv-balance"); bt.innerHTML = "";
  bt.append(el("tr", {}, ...["feature", "required", "target", "controls median", "5 %", "95 %", "target percentile", "inside"].map((h) => el("th", {}, h))));
  for (const b of d.balance) bt.append(el("tr", {}, el("td", {}, b.feature), el("td", {}, b.required ? "yes" : "reported"), el("td", {}, fmt(b.target, 3)),
    el("td", {}, fmt(b.controls_median, 3)), el("td", {}, fmt(b.controls_q05, 3)), el("td", {}, fmt(b.controls_q95, 3)),
    el("td", {}, b.target_percentile == null ? "–" : fmt(100 * b.target_percentile, 0) + " %"),
    el("td", { class: b.inside_5_95 ? "" : (b.required ? "warn" : "muted") }, b.inside_5_95 ? "yes" : "no")));
  const lt = $("#cv-lost"); lt.innerHTML = "";
  lt.append(el("tr", {}, el("th", {}, "Gaia DR3"), el("th", {}, "variability index"), el("th", {}, "reason"), el("th", {}, "Δ (descriptive only)")));
  for (const l of d.lost) lt.append(el("tr", {}, el("td", {}, l.source_id), el("td", {}, fmt(l.variability_index, 3)), el("td", { class: "wrap small" }, l.reason), el("td", {}, fmt(l.delta_descriptive, 3))));
}

{
  const base = S.views.controls;
  S.views.controls = { ...base, async show() { await base.show(); await cvLoad(); } };
  const sel = () => $("#ctl-target");
  document.addEventListener("change", (e) => { if (e.target === sel()) cvLoad(); });
}
