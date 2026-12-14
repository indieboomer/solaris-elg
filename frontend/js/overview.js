/* Overview: target cards, audit strip, empty state with Run Quick */
const SCI_CLASS = { "no data": "grey", "insufficient data": "amber", "identification uncertain": "amber" };

async function overviewShow() {
  const d = await loadTargets(true);
  const a = d.audit;
  $("#audit-strip").innerHTML = "";
  if (a.sha) {
    $("#audit-strip").append(el("span", {}, "Hypothesis source ", el("b", {}, a.repo), " pinned at ",
      el("code", {}, a.sha.slice(0, 12)), ` (commit ${a.commit_date}) · synced ${a.synced_utc}`));
    for (const ch of a.status_changes || []) $("#audit-strip").append(el("div", { class: "warn" },
      `${ch.code}: author status changed from “${ch.previous}” (${ch.previous_sha.slice(0, 8)}) to “${ch.current}” (${ch.current_sha.slice(0, 8)}) — both versions kept.`));
  }
  const any = d.targets.some((t) => t.has_data);
  $("#empty-state").classList.toggle("hidden", any);
  if (!any) api("/api/estimate").then((e) => { $("#est").textContent = "≈ " + fmtBytes(e.bytes_estimate); });
  const box = $("#cards"); box.innerHTML = "";
  for (const t of d.targets) {
    const c = t.counts || {};
    const span = c.common_span ? `${tToISO(c.common_span.t_start)} → ${tToISO(c.common_span.t_end)} (${c.common_span.years.toFixed(1)} yr)` : "–";
    const srcErr = Object.entries(t.sources || {}).filter(([, v]) => v.status === "error").map(([k]) => k);
    box.append(el("div", { class: `panel card ${t.code === "ELG-4" ? "lead" : ""}` },
      el("div", { class: "row between" }, el("div", {}, el("div", { class: "eyebrow" }, t.code === "ELG-4" ? "start here" : "target"),
        el("h3", {}, t.code)), el("span", { class: `badge ${SCI_CLASS[t.scientific_status] || "teal"}` }, t.scientific_status)),
      el("div", { class: "tiny muted" }, `Gaia ${t.gaia_id_declared} (declared DR4) · WISEA ${t.wisea}`),
      el("p", { class: "small" }, t.reason, el("span", { class: "tiny muted" }, " — author's claim, to be verified")),
      el("table", { class: "kv small" },
        el("tr", {}, el("td", {}, "ZTF rows (clean / raw)"), el("td", {}, t.has_data ? `${c.ztf_rows_clean} / ${c.ztf_rows_raw}` : "–")),
        el("tr", {}, el("td", {}, "ZTF r nights"), el("td", {}, t.has_data ? (c.ztf_nights_clean_by_band || {}).r ?? 0 : "–")),
        el("tr", {}, el("td", {}, "WISE exposures → visits"), el("td", {}, t.has_data ? `${c.wise_exposures_clean} → ${c.wise_visits}` : "–")),
        el("tr", {}, el("td", {}, "Common optical/IR span"), el("td", {}, span)),
        el("tr", {}, el("td", {}, "Visits with optical feature"), el("td", {}, t.feasibility ?
          `${t.feasibility.n_usable} of ${t.feasibility.n_visits} NEOWISE visits → ${t.feasibility.n_forecastable} forecastable in ${t.feasibility.forecast_seasons} season(s)` : "–")),
        el("tr", {}, el("td", {}, "Main result"), el("td", {}, "not computed (forecast test arrives in 0.2.0)")),
        el("tr", {}, el("td", {}, "Independence"), el("td", {}, "retrospective — same archives the author used")),
        el("tr", {}, el("td", {}, "Author status"), el("td", {}, t.author_status || "–")),
        el("tr", {}, el("td", {}, "Last build"), el("td", {}, t.built_utc || "–"))),
      t.data_blocks.length ? el("div", { class: "tiny warn" }, "Blocks: " + t.data_blocks.join("; ")) : null,
      srcErr.length ? el("div", { class: "tiny warn" }, "Archive errors: " + srcErr.join(", ") + " (retry from the Experiment Center or import a file)") : null,
      el("a", { class: "btn small", href: `#/object/${t.code}` }, "open in Object Lab")));
  }
  const w = $("#withdrawn"); w.innerHTML = "";
  w.append(el("span", { class: "muted" }, "Withdrawn by the author's 2026-12-13 audit, shown for transparency and never used as controls: "),
    ...d.withdrawn.map((x) => el("span", { class: "chip" }, `${x.code} · ${x.author_status || x.status_brief}`)));
}

S.views.overview = {
  init() {
    $("#btn-quick").onclick = async () => {
      $("#btn-quick").disabled = true;
      await api("/api/jobs", { method: "POST", body: { type: "ingest", params: {} } });
      location.hash = "#/center";
    };
  },
  show: overviewShow,
};

S.views.controls = {
  show() {
    const items = [
      ["Control distribution", "N/A — matched controls (Quick 50 / Standard 1000 / Extended 5000 per target) are selected in 0.2.0 / 1.0.0."],
      ["Feature balance", "N/A — needs the control selection."],
      ["Natural scenarios", "N/A — measurement noise, red noise, common trend, spots, dust occultation and neighbour blending are simulated in the real sampling from 0.2.0."],
      ["Power", "N/A — power vs amplitude and lag is computed before any target result (0.2.0); without power no ‘no effect’ conclusion is possible."],
      ["Single-season influence", "N/A — leave-one-visit / leave-one-season analysis of Δ (0.2.0)."],
    ];
    const box = $("#ctl-cards"); box.innerHTML = "";
    for (const [h, t] of items) box.append(el("div", { class: "panel card" }, el("h4", {}, h), el("p", { class: "small muted" }, t)));
  },
};
