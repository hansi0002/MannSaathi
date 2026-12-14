// Research dashboard: tabs, plain SVG charts with hover tooltips, sessions, trends, knowledge base.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const LEVEL = { minimal: "Minimal", mild: "Mild", moderate: "Moderate", "moderately severe": "Mod. severe", severe: "Severe" };
const METHOD = { llm: "AI", rules: "Keywords", button: "Tapped option" };
const prettyFile = (f) => f.replace(/\.(pdf|md|txt)$/i, "").replace(/[_-]+/g, " ");
const sourceName = (title) => {
  const [doc, section = ""] = title.split("›").map((x) => x.trim());
  return /^part \d+$/i.test(section) ? prettyFile(doc) : (section || doc).split(" / ")[0].trim();
};

// ---------------------------------------------------------------- fetch
const withToken = (url) => url; // the dashboard is open to everyone (no password)
async function get(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`Request failed (${r.status})`);
  return r.json();
}

// ---------------------------------------------------------------- tabs
document.querySelectorAll(".tab").forEach((t) => (t.onclick = () => {
  document.querySelectorAll(".tab").forEach((x) => x.setAttribute("aria-selected", String(x === t)));
  document.querySelectorAll("[data-panel]").forEach((p) => p.classList.toggle("hidden", p.dataset.panel !== t.dataset.tab));
  if (t.dataset.tab === "kb") kbLoad();
  else if (t.dataset.tab === "trends") loadCodes();
  else start(); // always show the latest data
}));

// Refresh the numbers and sessions every 15 s while the page is open and visible.
setInterval(() => {
  const tab = document.querySelector('.tab[aria-selected="true"]').dataset.tab;
  if (!document.hidden && (tab === "overview" || tab === "sessions") && $("detail").classList.contains("hidden")) start();
}, 15000);

async function loadCodes() {
  try {
    const codes = await get("/api/admin/participants");
    $("codes").innerHTML = codes.map((c) => `<option value="${esc(c.code)}">${c.completed} completed</option>`).join("");
    $("codeHint").textContent = codes.length ? `Codes with completed check-ins: ${codes.map((c) => c.code).join(", ")}` : "No completed check-ins with a participant code yet.";
  } catch (_) {}
}

async function start() {
  try {
    const [stats, rows] = await Promise.all([get("/api/admin/stats"), get("/api/admin/screenings")]);
    $("exp1").href = "/api/admin/export/screenings.csv";
    $("exp2").href = "/api/admin/export/responses.csv";
    renderStats(stats);
    bars($("phqChart"), stats.phq_severity);
    bars($("gadChart"), stats.gad_severity);
    table(rows);
  } catch (e) {
    $("stats").innerHTML = `<p class="empty">Couldn't load the data. Check that the server is running, then refresh.</p>`;
  }
}

function renderStats(s) {
  const items = [
    [s.total, "Check-ins started"], [s.completed, "Completed"], [s.declined, "Said no at consent"],
    [s.flagged, "Safety alerts", s.flagged > 0],
  ];
  $("stats").innerHTML = items.map(([v, l, alert]) =>
    `<div class="stat ${alert ? "alert" : ""}"><div class="num">${esc(v)}</div><div class="lbl">${esc(l)}</div></div>`).join("");
}

// ---------------------------------------------------------------- tooltip
const tip = $("tip");
function showTip(e, html) {
  tip.innerHTML = html;
  tip.classList.remove("hidden");
  tip.style.left = `${e.clientX + 12}px`;
  tip.style.top = `${e.clientY - 36}px`;
}
const hideTip = () => tip.classList.add("hidden");

// ---------------------------------------------------------------- bar chart (one series, one hue)
function niceTicks(max) {
  const step = max <= 5 ? 1 : max <= 10 ? 2 : Math.ceil(max / 5 / 5) * 5;
  const out = [];
  for (let v = 0; v <= max + step - 1e-9; v += step) out.push(v);
  if (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
  return out;
}
function roundTop(x, y, w, h, r) {
  r = Math.min(r, h, w / 2);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}
function bars(el, data) {
  const labels = Object.keys(data), vals = Object.values(data);
  if (!vals.some((v) => v > 0)) { el.innerHTML = `<p class="empty">No completed full check-ups yet.</p>`; return; }
  const W = 440, H = 220, m = { t: 10, r: 8, b: 34, l: 30 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const ticks = niceTicks(Math.max(1, ...vals)), top = ticks[ticks.length - 1];
  const bw = iw / labels.length, barW = Math.min(46, bw - 16);
  const y = (v) => m.t + ih - (v / top) * ih;
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Number of people per level">`;
  for (const t of ticks) {
    s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}" stroke="${css("--grid")}"/>`;
    s += `<text x="${m.l - 8}" y="${y(t) + 4}" text-anchor="end" font-size="12" fill="${css("--ink-2")}">${t}</text>`;
  }
  labels.forEach((l, i) => {
    const x = m.l + i * bw + (bw - barW) / 2, h = (vals[i] / top) * ih;
    if (h > 0) s += `<path d="${roundTop(x, y(vals[i]), barW, h, 4)}" fill="${css("--series")}"/>`;
    s += `<rect x="${m.l + i * bw}" y="${m.t}" width="${bw}" height="${ih}" fill="transparent" data-l="${esc(LEVEL[l] || l)}" data-v="${vals[i]}"/>`;
    s += `<text x="${m.l + i * bw + bw / 2}" y="${H - m.b + 20}" text-anchor="middle" font-size="12" fill="${css("--ink-2")}">${esc(LEVEL[l] || l)}</text>`;
  });
  s += `<line x1="${m.l}" x2="${W - m.r}" y1="${m.t + ih}" y2="${m.t + ih}" stroke="${css("--axis")}"/></svg>`;
  el.innerHTML = s;
  el.querySelectorAll("rect[data-l]").forEach((r) => {
    r.onmousemove = (e) => showTip(e, `<b>${r.dataset.l}</b>: ${r.dataset.v} ${r.dataset.v === "1" ? "person" : "people"}`);
    r.onmouseleave = hideTip;
  });
}

// ---------------------------------------------------------------- line chart (small multiples)
function line(el, title, points, maxScore, cutoff) {
  const W = 440, H = 210, m = { t: 12, r: 12, b: 30, l: 30 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const x = (i) => m.l + (points.length === 1 ? iw / 2 : (i / (points.length - 1)) * iw);
  const y = (v) => m.t + ih - (v / maxScore) * ih;
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(title)} over time">`;
  for (const t of niceTicks(maxScore).filter((t) => t <= maxScore)) {
    s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}" stroke="${css("--grid")}"/>`;
    s += `<text x="${m.l - 8}" y="${y(t) + 4}" text-anchor="end" font-size="12" fill="${css("--ink-2")}">${t}</text>`;
  }
  s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(cutoff)}" y2="${y(cutoff)}" stroke="${css("--ink-2")}" stroke-dasharray="4 4"/>`;
  s += `<polyline fill="none" stroke="${css("--series")}" stroke-width="2" stroke-linejoin="round" points="${points.map((p, i) => `${x(i)},${y(p.v)}`).join(" ")}"/>`;
  points.forEach((p, i) => (s += `<circle cx="${x(i)}" cy="${y(p.v)}" r="4.5" fill="${css("--series")}" stroke="#fff" stroke-width="2"/>`));
  s += `<line class="xh" x1="0" x2="0" y1="${m.t}" y2="${m.t + ih}" stroke="${css("--axis")}" visibility="hidden"/>`;
  s += `<rect x="${m.l}" y="${m.t}" width="${iw}" height="${ih}" fill="transparent" class="hit"/>`;
  s += `<text x="${m.l}" y="${H - 8}" font-size="12" fill="${css("--ink-2")}">${esc(points[0].d)}</text>`;
  if (points.length > 1) s += `<text x="${W - m.r}" y="${H - 8}" text-anchor="end" font-size="12" fill="${css("--ink-2")}">${esc(points[points.length - 1].d)}</text>`;
  s += "</svg>";
  el.innerHTML = `<h2>${esc(title)}</h2><p class="sub">Dashed line: score where a closer look is advised (${cutoff})</p>${s}`;
  const svg = el.querySelector("svg"), xh = svg.querySelector(".xh"), hit = svg.querySelector(".hit");
  hit.onmousemove = (e) => {
    const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
    const lx = pt.matrixTransform(svg.getScreenCTM().inverse()).x;
    let best = 0;
    points.forEach((_, i) => { if (Math.abs(x(i) - lx) < Math.abs(x(best) - lx)) best = i; });
    xh.setAttribute("x1", x(best)); xh.setAttribute("x2", x(best)); xh.setAttribute("visibility", "visible");
    showTip(e, `<b>${esc(points[best].d)}</b><br>Score: ${points[best].v}`);
  };
  hit.onmouseleave = () => { xh.setAttribute("visibility", "hidden"); hideTip(); };
}

$("trendBtn").onclick = async () => {
  const code = $("pcode").value.trim();
  if (!code) return;
  const all = await get(`/api/admin/participants/${encodeURIComponent(code)}`);
  // If they only have the other type of check-up, switch to it instead of showing nothing.
  if (all.length && !all.some((r) => r.mode === $("pmode").value)) $("pmode").value = all[0].mode;
  const quick = $("pmode").value === "quick";
  const rows = all.filter((r) => r.mode === $("pmode").value);
  if (!rows.length) {
    $("trend").innerHTML = `<p class="empty">No completed check-ins for "${esc(code)}". Check the code: pick one from the suggestions above.</p>`;
    return;
  }
  const d = (r) => new Date(r.completed_at).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const note = rows.length === 1 ? `<p class="muted" style="grid-column:1/-1">Only 1 ${quick ? "daily check-in" : "full check-up"} so far. The line appears after the next one.</p>` : "";
  $("trend").innerHTML = `${note}<div class="chart" id="t1"></div><div class="chart" id="t2"></div>`;
  line($("t1"), "Low mood (depression)", rows.map((r) => ({ d: d(r), v: r.phq_total })), quick ? 6 : 27, quick ? 3 : 10);
  line($("t2"), "Worry (anxiety)", rows.map((r) => ({ d: d(r), v: r.gad_total })), quick ? 6 : 21, quick ? 3 : 10);
};
$("pcode").onkeydown = (e) => { if (e.key === "Enter") $("trendBtn").click(); };

// ---------------------------------------------------------------- sessions
function statusPill(r) {
  if (r.status === "done") return '<span class="pill ok">Completed</span>';
  if (r.status === "declined") return '<span class="pill">Declined</span>';
  return '<span class="pill">In progress</span>';
}
function table(rows) {
  if (!rows.length) { $("table").innerHTML = `<tr><td class="empty">No check-ins yet. Open the participant app to start one.</td></tr>`; return; }
  $("table").innerHTML = "<tr><th>Date</th><th>Participant</th><th>Language</th><th>Type</th><th>Status</th><th>Depression</th><th>Anxiety</th><th></th></tr>" +
    rows.map((r) => `<tr class="clickable" data-id="${esc(r.id)}">
      <td>${esc(new Date(r.created_at).toLocaleString())}</td><td>${esc(r.participant_code)}</td>
      <td>${r.language === "hi" ? "Hindi" : "English"}</td><td>${r.mode === "quick" ? "Daily" : "Full"}</td>
      <td>${statusPill(r)}</td><td>${r.phq_total ?? "–"}</td><td>${r.gad_total ?? "–"}</td>
      <td>${r.flagged ? '<span class="pill flag">Safety alert</span>' : ""}</td></tr>`).join("");
  $("table").querySelectorAll("tr[data-id]").forEach((tr) => (tr.onclick = () => detail(tr.dataset.id)));
}

async function detail(id) {
  const d = await get(`/api/admin/screenings/${id}`);
  $("detail").innerHTML = `<h2>${esc(d.participant_code)} · ${esc(new Date(d.created_at).toLocaleString())} ${d.flagged ? '<span class="pill flag">Safety alert</span>' : ""}</h2>
    <p class="sub">How each answer was scored</p>
    <div style="overflow-x:auto"><table><tr><th>Question</th><th>What they said</th><th>Score</th><th>Scored by</th></tr>
    ${d.responses.map((r) => `<tr><td>${esc(r.item_id.replace("_", " Q"))}</td><td>${esc(r.answer_text)}${r.risk ? ' <span class="pill flag">risk</span>' : ""}</td><td>${r.score}</td><td>${METHOD[r.method] || esc(r.method)}</td></tr>`).join("")}
    </table></div>
    <h2 style="margin-top:22px">Conversation</h2>
    <div class="transcript">${d.turns.map((t) => `<div class="msg ${t.role}">${esc(t.text.replace(/\s*\[\d+\]/g, ""))}</div>`).join("")}</div>`;
  $("detail").classList.remove("hidden");
  $("detail").scrollIntoView({ behavior: "smooth" });
}

// ---------------------------------------------------------------- knowledge base
async function kbLoad() {
  try {
    const d = await get("/api/admin/kb/documents");
    $("kbDocs").innerHTML = "<tr><th>Document</th><th>Sections</th><th></th></tr>" + d.documents.map((x) =>
      `<tr><td>${esc(x.title === x.source ? prettyFile(x.title) : x.title)}<div class="muted">${esc(x.source)}${x.origin === "builtin" ? " · built in" : " · added by you"}</div></td><td>${x.chunks}</td>
       <td>${x.origin === "upload" ? `<button class="btn-quiet" data-del="${esc(x.source)}">Remove</button>` : ""}</td></tr>`).join("");
    $("kbDocs").querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
      await fetch(withToken(`/api/admin/kb/documents/${encodeURIComponent(b.dataset.del)}`), { method: "DELETE" });
      $("kbMsg").textContent = `Removed ${b.dataset.del}.`;
      kbLoad();
    }));
  } catch (_) { $("kbMsg").textContent = "Couldn't load the documents. Refresh the page to try again."; }
}

$("kbUpload").onclick = async () => {
  const f = $("kbFile").files[0];
  if (!f) { $("kbMsg").textContent = "Choose a PDF, Markdown or text file first."; return; }
  const fd = new FormData();
  fd.append("file", f);
  $("kbMsg").textContent = `Adding ${f.name}…`;
  $("kbUpload").disabled = true;
  const r = await fetch(withToken("/api/admin/kb/documents"), { method: "POST", body: fd });
  const body = await r.json().catch(() => ({}));
  $("kbUpload").disabled = false;
  $("kbMsg").textContent = r.ok ? `Added ${body.source} (${body.chunks} sections). The assistant can now use it.` : (body.detail || "Couldn't add this file.");
  $("kbFile").value = "";
  kbLoad();
};

$("kbAsk").onclick = async () => {
  const question = $("kbQ").value.trim();
  if (!question) return;
  $("kbOut").innerHTML = `<p class="muted">Finding an answer…</p>`;
  const language = /[ऀ-ॿ]/.test(question) ? "hi" : "en";
  try {
    const r = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, language }) });
    const a = await r.json();
    const srcs = [...new Set(a.sources.map((s) => sourceName(s.title)))];
    $("kbOut").innerHTML = `<div class="answer-box">${esc(a.answer.replace(/\s*\[\d+\]/g, ""))}${srcs.length ? `<span class="source">Based on: ${esc(srcs.join(", "))}</span>` : ""}</div>`;
  } catch (_) {
    $("kbOut").innerHTML = `<p class="muted">Couldn't get an answer. Try again.</p>`;
  }
};
$("kbQ").onkeydown = (e) => { if (e.key === "Enter") $("kbAsk").click(); };

start();
