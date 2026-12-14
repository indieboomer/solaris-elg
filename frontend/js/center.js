/* Experiment Center: system tiles, run actions, import, queue with pause/resume/cancel, research log
   (queue and log rendering adapted from SOLARIS center.js, rev 761754f) */
const Center = { timer: null };

function tile(k, v) { return el("div", { class: "tile" }, el("div", { class: "k" }, k), el("div", { class: "v" }, v)); }

function chosenTargets() { return $$("#c-targets input:checked").map((i) => i.value); }

async function centerRefresh() {
  try {
    const [sys, jobs, log] = await Promise.all([api("/api/system"), api("/api/jobs?limit=50"), api("/api/log?limit=150")]);
    const t = $("#tiles"); t.innerHTML = "";
    t.append(tile("Version", sys.version), tile("CPU usage", `${sys.cpu_percent.toFixed(0)} %`),
      tile("Workers / cores", `${sys.max_workers} / ${sys.cpu_count}`), tile("Downloaded", fmtBytes(sys.bytes_downloaded)),
      tile("Archive requests", sys.archive_requests), tile("Free disk", fmtBytes(sys.disk_free)),
      tile("Jobs done / failed", `${sys.jobs.done || 0} / ${sys.jobs.failed || 0}`));
    const w = $("#workers");
    if (!w.dataset.touched) { w.max = sys.cpu_count; w.value = sys.max_workers; $("#workers-val").textContent = sys.max_workers; }
    const tb = $("#jobs-table tbody"); tb.innerHTML = "";
    for (const j of jobs) {
      const acts = el("td", {});
      const act = (label, a, cls = "ghost") => acts.append(el("button", { class: `btn small ${cls}`, onclick: async () => {
        await api(`/api/jobs/${j.id}/${a}`, { method: "POST" }); centerRefresh(); } }, label), " ");
      if (["queued", "running"].includes(j.status)) act("pause", "pause", "warn");
      if (j.status === "paused") act("resume", "resume");
      if (["queued", "running", "paused"].includes(j.status)) act("cancel", "cancel", "danger");
      if (["failed", "cancelled"].includes(j.status)) act("retry", "retry");
      const tr = el("tr", {},
        el("td", {}, j.id), el("td", {}, j.type, el("div", { class: "tiny muted" }, j.message || "")),
        el("td", {}, el("span", { class: `badge ${j.status}` }, j.status)),
        el("td", {}, el("div", { class: "bar" }, el("i", { style: `width:${(100 * j.progress).toFixed(1)}%` })),
          el("span", { class: "tiny muted" }, `${(100 * j.progress).toFixed(0)}%`)),
        el("td", {}, fmtDur(j.cpu_seconds)), el("td", {}, fmtTime(j.started)), acts);
      if (j.error) tr.title = j.error;
      tb.append(tr);
    }
    const lg = $("#log"); lg.innerHTML = "";
    for (const l of log) lg.append(el("div", { class: `l ${l.level}` },
      el("span", { class: "ts" }, new Date(l.ts * 1000).toLocaleTimeString()), l.job_id ? `[#${l.job_id}] ` : "", l.message));
  } catch (e) { /* offline */ }
}

async function centerInit() {
  const s = await api("/api/settings");
  const box = $("#c-targets");
  for (const t of S.targets.targets) box.append(el("label", { class: "check" },
    el("input", { type: "checkbox", value: t.code, ...(s.targets.includes(t.code) ? { checked: "" } : {}) }), ` ${t.code}`));
  const est = async () => { const e = await api("/api/estimate"); $("#c-est").textContent = "≈ " + fmtBytes(e.bytes_estimate) + " (first run)"; };
  box.onchange = async () => { await api("/api/settings", { method: "POST", body: { targets: chosenTargets() } }); est(); };
  est();
  const types = await api("/api/job-types");
  const jt = $("#job-types");
  types.forEach((t) => jt.append(el("div", { class: "jt" },
    el("div", {}, t.title, el("small", {}, t.description)),
    el("button", { class: "btn small ghost", onclick: async () => {
      await api("/api/jobs", { method: "POST", body: { type: t.type, params: { targets: chosenTargets() } } }); centerRefresh(); } }, "run"))));
  const w = $("#workers");
  w.oninput = () => { w.dataset.touched = "1"; $("#workers-val").textContent = w.value; };
  w.onchange = async () => { await api("/api/settings", { method: "POST", body: { max_workers: Number(w.value) } }); };
  fillTargetSelect($("#imp-target"));
  $("#imp-go").onclick = async () => {
    const f = $("#imp-file").files[0];
    if (!f) { $("#imp-msg").textContent = "choose a CSV file"; return; }
    try {
      const r = await api(`/api/import/${$("#imp-target").value}/${$("#imp-source").value}?origin=${encodeURIComponent($("#imp-origin").value)}`,
        { method: "POST", body: f, headers: { "Content-Type": "text/csv" } });
      $("#imp-msg").textContent = `imported ${r.n_rows} rows (sha256 ${r.sha256.slice(0, 12)}); run “Rebuild tables” to use it`;
    } catch (e) { $("#imp-msg").textContent = String(e); }
  };
}

S.views.center = {
  init: centerInit,
  show() { centerRefresh(); Center.timer = setInterval(centerRefresh, 2500); },
  hide() { clearInterval(Center.timer); },
};
