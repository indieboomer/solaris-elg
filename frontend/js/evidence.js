/* Evidence & Report: author / reproduction / archive / independent data, audit pin, manifest */
const EV = { code: "ELG-4" };

async function evLoad() {
  const [ev, au, man] = await Promise.all([api(`/api/objects/${EV.code}/evidence`), api("/api/audit"), api(`/api/manifest?target=${EV.code}&limit=200`)]);
  const st = $("#ev-status"); st.innerHTML = "";
  st.append(el("div", { class: "eyebrow" }, EV.code),
    el("div", { class: "small" }, "Author status: ", el("b", {}, ev.author_status || "–"), ev.audit_sha ? ` (pinned ${ev.audit_sha.slice(0, 12)})` : ""),
    el("div", { class: "small warn" }, "Independence: " + ev.independence));
  const t = $("#ev-table"); t.innerHTML = "";
  t.append(el("tr", {}, ...["claim", "author", "reproduction (frozen author tables)", "archive (re-download)", "independent data", "status", "note"].map((h) => el("th", {}, h))));
  for (const r of ev.rows) t.append(el("tr", {}, el("td", {}, r.claim), el("td", {}, fmt(r.author, 3)), el("td", { class: "wrap" }, r.reproduction),
    el("td", { class: "wrap" }, String(r.archive ?? "–")), el("td", {}, r.independent), el("td", {}, el("span", { class: "badge" }, r.status)),
    el("td", { class: "wrap tiny" }, r.note)));
  const v = ev.visit_comparison;
  if (v && v.rows) {
    const x = v.rows.map((r) => tToDate(r.author_mjd));
    Plotly.react("ev-visits", [
      { x, y: v.rows.map((r) => r.author_w2), name: "author W2 (median mag)", mode: "markers", marker: { color: COLORS.amber, size: 8, symbol: "square-open" } },
      { x, y: v.rows.map((r) => r.ours_w2), name: "re-download W2", mode: "markers", marker: { color: BAND_COLORS.W2, size: 6 } },
    ], plotLayout({ height: 260, yaxis: Object.assign({}, plotLayout().yaxis, { autorange: "reversed", title: "W2 (mag)" }) }), PLOT_CFG);
    $("#ev-visits-note").textContent = `${v.n_matched} of ${v.n_author} author visits matched (median |Δt| ${fmt(v.median_abs_dt_days, 3)} d); median ΔW1 ${fmt(v.median_dw1_mag, 4)}, ΔW2 ${fmt(v.median_dw2_mag, 4)} mag. ${v.note}.`;
  } else { Plotly.purge("ev-visits"); $("#ev-visits-note").textContent = "No author visit table or no re-downloaded visits for this target."; }
  const a = $("#ev-audit"); a.innerHTML = "";
  if (au.synced) {
    a.append(el("table", { class: "kv small" },
      el("tr", {}, el("td", {}, "Repository"), el("td", {}, au.repo)),
      el("tr", {}, el("td", {}, "Pinned commit"), el("td", {}, el("code", {}, au.sha))),
      el("tr", {}, el("td", {}, "Commit date / message"), el("td", {}, `${au.commit_date} — ${au.commit_message}`)),
      el("tr", {}, el("td", {}, "Synced"), el("td", {}, au.synced_utc)),
      el("tr", {}, el("td", {}, "Syncs recorded"), el("td", {}, au.history.length))),
      el("div", { class: "tiny muted" }, au.note));
    const o = au.objects[EV.code];
    if (o) {
      a.append(el("div", { class: "tiny" }, `${o.files.length} files fetched from ${o.dir}:`),
        el("ul", { class: "tiny" }, ...o.files.map((f) => el("li", {}, `${f.path} · ${fmtBytes(f.bytes)} · sha256 ${String(f.sha256).slice(0, 12)}`))),
        el("div", { class: "tiny" }, "Correction history of this folder:"),
        el("ul", { class: "tiny" }, ...(o.history || []).map((h) => el("li", {}, `${h.date.slice(0, 16)} ${h.sha.slice(0, 8)} — ${h.message}`))));
    }
  } else a.append(el("p", { class: "muted" }, "Not synced yet."));
  const m = $("#ev-manifest"); m.innerHTML = "";
  m.append(el("tr", {}, ...["time (UTC)", "source", "release", "status", "records", "bytes", "cache", "sha256"].map((h) => el("th", {}, h))));
  for (const r of man) m.append(el("tr", { title: r.query || r.url }, el("td", {}, r.retrieved_utc), el("td", {}, r.source), el("td", {}, r.release || "–"),
    el("td", { class: r.status === "ok" ? "" : "warn" }, r.status + (r.error ? `: ${r.error.slice(0, 80)}` : "")), el("td", {}, r.n_records ?? "–"),
    el("td", {}, fmtBytes(r.bytes)), el("td", {}, r.from_cache ? "cache" : "net"), el("td", { class: "tiny" }, (r.sha256 || "").slice(0, 12))));
}

S.views.evidence = {
  init() { fillTargetSelect($("#ev-target"), EV.code); $("#ev-target").onchange = () => { EV.code = $("#ev-target").value; evLoad(); }; },
  show() { evLoad().catch((e) => { $("#ev-status").textContent = String(e); }); },
};
