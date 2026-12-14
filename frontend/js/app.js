/* SOLARIS-ELG core: API helper, router, status bar, shared plot style (adapted from SOLARIS app.js, rev 761754f) */
const S = { views: {}, inited: new Set(), current: null, targets: null };

async function api(path, opts = {}) {
  const o = Object.assign({ headers: { "Content-Type": "application/json" } }, opts);
  if (o.body && typeof o.body !== "string" && !(o.body instanceof Blob)) o.body = JSON.stringify(o.body);
  const r = await fetch(path, o);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch (e) { /* ignore */ }
    throw new Error(`${r.status} ${msg}`);
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const el = (tag, attrs = {}, ...children) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null) e.setAttribute(k, v);
  }
  for (const c of children.flat()) if (c !== null && c !== undefined) e.append(c.nodeType ? c : document.createTextNode(c));
  return e;
};
const fmtBytes = (b) => { if (!b && b !== 0) return "–"; const u = ["B", "kB", "MB", "GB", "TB"]; let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; } return `${b.toFixed(i ? 1 : 0)} ${u[i]}`; };
const fmtDur = (s) => { if (!s) return "0 s"; if (s < 60) return `${s.toFixed(1)} s`; if (s < 3600) return `${(s / 60).toFixed(1)} min`;
  return `${(s / 3600).toFixed(2)} h`; };
const fmtTime = (ts) => ts ? new Date(ts * 1000).toLocaleString() : "–";
const fmt = (v, d = 3) => (v === null || v === undefined || Number.isNaN(v)) ? "–"
  : (typeof v === "number" ? (Number.isInteger(v) && Math.abs(v) >= 10 ? String(v) : v.toFixed(d)) : String(v));
/* t = BJD_TDB - 2400000.5 -> JS Date (for the time axis; < 1 min from UTC, irrelevant at plot scale) */
const tToDate = (t) => new Date((t - 40587) * 86400000);
const tToISO = (t) => tToDate(t).toISOString().slice(0, 10);

const COLORS = { teal: "#5cc8c4", blue: "#5b8fd9", violet: "#9a86d4", amber: "#e2aa4f", grey: "#6c7682",
  silver: "#b9c3cd", red: "#d76a6a", text: "#e6ebf0", muted: "#7d8a97", green: "#7fbf7f" };
const BAND_COLORS = { g: "#6fbf73", r: "#d76a6a", i: "#c9a26b", W1: "#5b8fd9", W2: "#9a86d4" };

function plotLayout(extra = {}) {
  const AX = { gridcolor: "rgba(190,205,220,0.07)", zerolinecolor: "rgba(190,205,220,0.15)", linecolor: "rgba(190,205,220,0.2)" };
  extra = Object.assign({}, extra);
  for (const k of Object.keys(extra)) if (/^[xy]axis\d*$/.test(k)) extra[k] = Object.assign({}, AX, extra[k]);
  return Object.assign({
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "Inter, Segoe UI, sans-serif", color: COLORS.silver, size: 11 },
    margin: { l: 60, r: 15, t: 10, b: 40 },
    xaxis: { gridcolor: "rgba(190,205,220,0.07)", zerolinecolor: "rgba(190,205,220,0.15)", linecolor: "rgba(190,205,220,0.2)" },
    yaxis: { gridcolor: "rgba(190,205,220,0.07)", zerolinecolor: "rgba(190,205,220,0.15)", linecolor: "rgba(190,205,220,0.2)" },
    legend: { orientation: "h", y: 1.08, font: { size: 10 } },
    hoverlabel: { bgcolor: "#0a0e13", bordercolor: COLORS.teal, font: { family: "Consolas, monospace" } },
  }, extra);
}
const PLOT_CFG = { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["lasso2d", "select2d"] };

async function loadTargets(force = false) {
  if (!S.targets || force) S.targets = await api("/api/targets");
  return S.targets;
}
function fillTargetSelect(sel, value) {
  sel.innerHTML = "";
  for (const t of S.targets.targets) sel.append(el("option", { value: t.code }, t.code));
  sel.value = value || "ELG-4";
}

/* ---- router: #/view[/arg] ---- */
function route() {
  const parts = location.hash.replace(/^#\/?/, "").split("/");
  const v = S.views[parts[0]] ? parts[0] : "overview";
  $$(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.view === v));
  $$(".view").forEach((s) => s.classList.toggle("active", s.id === `view-${v}`));
  if (S.current && S.current !== v && S.views[S.current].hide) S.views[S.current].hide();
  S.current = v;
  const view = S.views[v];
  const go = async () => {
    if (!S.inited.has(v)) { S.inited.add(v); view.init && await view.init(); }
    view.show && view.show(parts.slice(1));
  };
  go().catch((e) => console.error(e));
  setTimeout(() => $$(`#view-${v} .js-plotly-plot`).forEach((p) => Plotly.Plots.resize(p)), 380);
}
window.addEventListener("hashchange", route);

async function pollStatus() {
  try {
    const s = await api("/api/system");
    S.system = s;
    const busy = s.current_job !== null && s.current_job !== undefined;
    $("#status-dot").className = "dot " + (busy ? "busy" : "ok");
    $("#status-text").textContent = busy ? `job #${s.current_job} running · CPU ${s.cpu_percent.toFixed(0)}%` : `idle · v${s.version}`;
  } catch (e) {
    $("#status-dot").className = "dot"; $("#status-text").textContent = "offline";
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  pollStatus(); setInterval(pollStatus, 4000);
  try { await loadTargets(); } catch (e) { /* offline */ }
  route();
});
