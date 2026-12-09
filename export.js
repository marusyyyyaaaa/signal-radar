/* Signal Radar: export leads or check results to Excel / CSV.
   The user picks triggers, segments, period and minimum score; each row carries the signal
   plus what is known about the company (radar DB, Claude research, Clutch if unlocked, optionally Wikidata),
   with the source of the profile named in its own column. */
{
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const LEGAL = /\b(incorporated|inc|llc|l l c|ltd|limited|gmbh|mbh|co kg|kg|ag|se|sa|s a|sas|sarl|sl|s l|slu|s l u|bv|b v|nv|n v|plc|corp|corporation|co|company|group|holdings?|technologies|lp|l p|llp|oy|oyj|ab|as|a s|aps|asa|spa|s p a|srl|s r l|sro|s r o|kft|zrt|doo|d o o|ad|sp z o o|sp zoo|spolka z ograniczona odpowiedzialnoscia|spolka akcyjna|sp k|sp j|pty|pte|bhd|kk)\b/g;
const LEGAL_T = new RegExp("\\s(" + LEGAL.source.slice(3, -3) + ")$");
/* lower-case, no accents or punctuation; legal forms are stripped from the END only, so "N.V.I. Inc." stays "n v i" */
const norm = s => { let x = String(s || "").toLowerCase().replace(/ł/g, "l").replace(/ø/g, "o").replace(/æ/g, "ae").replace(/ß/g, "ss").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9а-яёіїєґ]+/g, " ").trim(), p;
  do { p = x; x = x.replace(LEGAL_T, "").trim(); } while (p !== x); return x; };
/* same company? "exact" | "partial" (the shorter name opens the longer one word by word) | "" */
const sameCo = (a, b) => { const x = norm(a), y = norm(b); if (!x || !y) return ""; if (x === y) return "exact";
  const [s, l] = x.length < y.length ? [x, y] : [y, x], st = s.split(" "), lt = l.split(" ");
  return s.length >= 4 && st.some(w => w.length >= 4) && st.every((w, i) => lt[i] === w) ? "partial" : ""; };
const ls = k => { try { return JSON.parse(localStorage.getItem(k)) || {}; } catch (e) { return {}; } };
const ST = {new: "New", qualified: "Qualified", contacted: "Contacted", meeting: "Meeting", skip: "Not a fit"};
const SRC = {openfda: "openFDA", cisa: "CISA", ctgov: "ClinicalTrials.gov", nih: "NIH RePORTER", sec: "SEC EDGAR", ted: "TED (EU)",
  news: "Google News", gdelt: "GDELT", careers: "Careers page", clutch: "Clutch", research: "Claude research", nvd: "NVD (CVE)",
  usaspending: "USAspending.gov", pma: "openFDA PMA"};
const SITE = location.origin + location.pathname;

let mode = "leads", base = [];

/* ---------- collect rows from the current source ---------- */
function fromLeads() {
  const R = window.SR, st = ls("sr-status");
  return R.leads.filter(l => !l.news).map(l => ({company: l.company, seg: l.seg, icp: l.icp, country: l.country || "", size: l.size || "",
    type: l.signal, label: R.SIG[l.signal] || l.signal, date: l.date || "", detail: l.detail || "", why: l.angle || "", score: l.score ?? "",
    src: SRC[l.source] || l.source || "", url: l.url || "", status: ST[st[l.id] || "new"], prof: l}));
}
function fromCheck() {
  const rows = (window.SRcheck && window.SRcheck.rows) || [], out = [];
  for (const r of rows) { if (!r.res) continue;
    const known = window.SR.leads.find(l => norm(l.company) === norm(r.name)) || {};
    if (!r.res.signals.length) out.push({company: r.name, seg: known.seg || "", icp: known.icp || "", country: known.country || "", size: known.size || "",
      type: "none", label: "No new signals", date: "", detail: "", why: "", score: "", src: "", url: "", status: "", prof: known});
    for (const s of r.res.signals) out.push({company: r.name, seg: s.seg || known.seg || "", icp: s.icp || known.icp || "", country: s.country || known.country || "",
      size: s.size || known.size || "", type: s.type || "news", label: s.label, date: s.date || "", detail: s.text || "", why: s.why || "", score: s.score ?? "",
      src: s.src || "", url: s.url || "", status: "", prof: known}); }
  return out;
}

/* ---------- company profile: the same data as the company card ---------- */
const CACHE_KEY = "sr-prof-cache6";
let cache = {};
try { cache = JSON.parse(localStorage.getItem(CACHE_KEY)) || {}; } catch (e) { cache = {}; }
const saveCache = () => { try { localStorage.setItem(CACHE_KEY, JSON.stringify(cache)); } catch (e) { cache = {}; } };
const clutchOn = () => !!(window.Clutch && window.Clutch.state === "ready");
function cached(name) {
  const c = cache[norm(name)];
  if (!c) return null;
  if (Date.now() - c.t > 14 * 864e5) return null;
  if (clutchOn() && !c.cl) return null;  // gathered before the Clutch base was opened
  return c;
}
let stopFlag = false;
async function enrich(names, prog) {
  const f = window.SRcard && window.SRcard.profile; if (!f) return;
  const todo = [...new Set(names)].filter(n => !cached(n)); let i = 0, done = 0;
  stopFlag = false;
  const worker = async () => { while (i < todo.length && !stopFlag) { const n = todo[i++];
    const top = window.SR.leads.find(l => !l.news && norm(l.company) === norm(n)) || {};
    try { const p = await f(n, "", top); cache[norm(n)] = {t: Date.now(), cl: clutchOn(), f: p.fields, d: p.desc, p: p.people || []}; } catch (e) {}
    done++; if (done % 10 === 0) saveCache(); prog(`Building profiles as in the company card: ${done} of ${todo.length}`); } };
  await Promise.all(Array.from({length: 6}, worker));
  saveCache();
}
const PCOLS = [
  ["Website", ["Website"], true], ["Employees / headcount", ["Headcount", "Employees"]], ["Office / headquarters", ["Office", "Headquarters", "Legal address / HQ"]],
  ["Country", ["Country"]], ["Founded", ["Founded"]], ["Industry", ["Industries", "Industry"]], ["Main service", ["Main service"]],
  ["Assets (bank)", ["Assets"]], ["Rate", ["Rate"]], ["Min. project", ["Min. project"]], ["Clients", ["Clients"]], ["Offices", ["Offices"]],
  ["Legal name", ["Legal name"]], ["Legal address", ["Legal address / HQ"]], ["Entity status", ["Entity status"]],
  ["FDA registration address", ["FDA registration address"]], ["Clutch profile", ["Clutch profile"], true], ["Wikipedia", ["Wikipedia"], true], ["Wikidata", ["Wikidata record"], true], ["Company LinkedIn", ["LinkedIn"], true]];
function profile(name) {
  const c = cached(name) || cache[norm(name)] || {f: [], d: null}, out = {}, srcs = new Set();
  for (const [col, labels, link] of PCOLS) {
    const fld = labels.map(l => c.f.find(x => x.label === l)).find(Boolean);
    if (!fld) { out[col] = ""; continue; }
    out[col] = link ? (fld.href || fld.value) : fld.value; srcs.add(fld.src);
  }
  if (out["Website"] && !/^https?:/.test(out["Website"])) out["Website"] = "https://" + out["Website"];
  out.about = c.d ? c.d.text.replace(/\n/g, " ") : ""; if (c.d) srcs.add(c.d.src);
  out.srcs = [...srcs].join(", ");
  return out;
}

/* ---------- filters ---------- */
function picked(name) { return [...document.querySelectorAll(`#ex input[name="${name}"]:checked`)].map(x => x.value); }
function selection() {
  const types = new Set(picked("t")), segs = new Set(picked("s")), days = +$("#ex-days").value, min = +$("#ex-min").value || 0;
  const since = days ? new Date(Date.now() - days * 864e5).toISOString().slice(0, 10) : "";
  return base.filter(r => types.has(r.type) && (mode !== "leads" || segs.has(r.seg)) && (!since || !r.date || r.date >= since) && (r.score === "" || +r.score >= min));
}
function counts() {
  const rows = selection(), comp = new Set(rows.map(r => norm(r.company)));
  $("#ex-count").textContent = `${rows.filter(r => r.type !== "none").length} signals · ${comp.size} companies`;
  $("#ex-xlsx").disabled = $("#ex-csv").disabled = !rows.length;
}

/* ---------- table ---------- */
const PHEAD = ["Company", "Segment", "ICP", "Size (estimate)", ...PCOLS.map(c => c[0]), "About", "Profile sources", "Who to contact (role)", "Why this role", "Known people (from sources)"];
const HEAD_SIG = [...PHEAD,
  "Trigger", "Signal date", "What happened", "Why now / approach angle", "Score", "Signal source", "Source link", "Signals at company", "Status", "Note", "LinkedIn: company people", "Sales Navigator: people", "Radar card"];
const HEAD_CO = [...PHEAD,
  "Triggers", "Signals", "Top score", "Latest signal", "Strongest signal", "Why now / approach angle", "All signals", "Source links", "Status", "Note", "LinkedIn: company people", "Sales Navigator: people", "Radar card"];
function table(rows, perCompany) {
  const notes = ls("sr-notes"), SEGS = window.SR.SEGS, groups = new Map();
  for (const r of base) { const k = norm(r.company); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); }
  const all = new Map();
  for (const l of window.SR.leads) if (!l.news) { const k = norm(l.company); if (!all.has(k)) all.set(k, []); all.get(k).push(l); }
  const coal = (r, f) => r[f] || ((groups.get(norm(r.company)) || []).find(x => x[f]) || {})[f] || ((all.get(norm(r.company)) || []).find(x => x[f]) || {})[f] || "";
  const head = r => { const p = profile(r.company);
    if (!p["Country"]) p["Country"] = coal(r, "country");
    const sg = (groups.get(norm(r.company)) || [r]).map(x => ({signal: x.type, score: x.score, label: x.label}));
    const w = window.SRX && window.SRX.whoFor ? window.SRX.whoFor(sg) : {roles: [], why: "", re: /$^/};
    const ppl = ((cache[norm(r.company)] || {}).p || []).map(x => `${x.name} — ${x.role} (${x.src}: ${x.url})`).join("\n");
    return [r.company, SEGS[coal(r, "seg")]?.n || coal(r, "seg"), coal(r, "icp"), coal(r, "size"), ...PCOLS.map(c => p[c[0]]), p.about, p.srcs, w.roles.join("; "), w.why, ppl]; };
  const tail = r => { const k = norm(r.company);
    return [notes[k] || "", window.SRli.people(window.SRplainCo(r.company)), window.SRli.snPeople(window.SRplainCo(r.company)), SITE + "#company=" + encodeURIComponent(r.company)]; };
  if (!perCompany) return [HEAD_SIG, ...rows.sort((a, b) => (+b.score || 0) - (+a.score || 0) || String(b.date).localeCompare(String(a.date)))
    .map(r => [...head(r), r.label, r.date, r.detail, r.why, r.score === "" ? "" : +r.score, r.src, r.url, (groups.get(norm(r.company)) || []).filter(x => x.type !== "none").length, r.status, ...tail(r)])];
  const out = [];
  const sel = new Map();
  for (const r of rows) { const k = norm(r.company); if (!sel.has(k)) sel.set(k, []); sel.get(k).push(r); }
  for (const g of sel.values()) {
    const s = g.filter(x => x.type !== "none").sort((a, b) => (+b.score || 0) - (+a.score || 0)), top = s[0] || g[0];
    const byDate = [...s].sort((a, b) => String(b.date).localeCompare(String(a.date)));
    out.push([...head(top), [...new Set(s.map(x => x.label))].join("; ") || "No new signals", s.length, top.score === "" ? "" : +top.score, byDate[0]?.date || "",
      s.length ? `${top.label}: ${top.detail}` : "", top.why, byDate.map(x => `${x.date} · ${x.label}: ${x.detail}`).join("\n"),
      [...new Set(byDate.map(x => x.url).filter(Boolean))].join("\n"), top.status, ...tail(top)]);
  }
  const si = HEAD_CO.indexOf("Top score"); out.sort((a, b) => (+b[si] || 0) - (+a[si] || 0));
  return [HEAD_CO, ...out];
}
function fname(ext) { return `signal-radar-${mode === "leads" ? "leads" : "check"}-${new Date().toISOString().slice(0, 10)}.${ext}`; }
function save(blob, name) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000); }
async function loadXLSX() {
  if (window.XLSX && window.XLSX.writeFile) return;
  await new Promise((ok, no) => { const s = document.createElement("script"); s.src = "https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"; s.onload = ok; s.onerror = () => no(new Error("Could not load the Excel module")); document.head.appendChild(s); });
}
async function run(fmt) {
  const msg = $("#ex-msg"), rows = selection(), per = $("#ex-group").value === "co";
  if (!rows.length) return;
  try {
    if ($("#ex-wd").checked) { $("#ex-stop").hidden = false; await enrich(rows.sort((a, b) => (+b.score || 0) - (+a.score || 0)).map(r => r.company), t => msg.textContent = t); $("#ex-stop").hidden = true; }
    msg.textContent = "Building the file…";
    const t = table(rows, per);
    if (fmt === "csv") {
      const q = v => { v = String(v ?? ""); return /[",\n;]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v; };
      save(new Blob(["﻿" + t.map(r => r.map(q).join(",")).join("\r\n")], {type: "text/csv;charset=utf-8"}), fname("csv"));
    } else {
      await loadXLSX();
      const X = window.XLSX, ws = X.utils.aoa_to_sheet(t), H = t[0];
      ws["!cols"] = H.map(h => ({wch: /About|What happened|Why|All signals|Strongest|Known people/.test(h) ? 60 : /link|LinkedIn|Sales Navigator|Radar card|Clutch|Wikipedia|Wikidata/i.test(h) ? 40 : /Company|Trigger|Website|Headquarters/.test(h) ? 24 : 14}));
      ws["!autofilter"] = {ref: X.utils.encode_range({s: {r: 0, c: 0}, e: {r: t.length - 1, c: H.length - 1}})};
      ws["!freeze"] = {xSplit: 1, ySplit: 1};
      H.forEach((h, c) => { if (!/link|LinkedIn|Sales Navigator|Radar card|Website|Clutch profile|Wikipedia|Wikidata/i.test(h)) return;
        for (let r = 1; r < t.length; r++) { const ref = X.utils.encode_cell({r, c}), v = String(t[r][c] || "").split("\n")[0];
          if (!v) continue; const u = /^https?:/.test(v) ? v : ""; if (u && ws[ref]) ws[ref].l = {Target: u}; } });
      const about = [["Signal Radar · CHI Software"], ["Exported", new Date().toLocaleString("en-GB")], ["Mode", mode === "leads" ? "Radar leads" : "List check results"],
        ["Rows", per ? "One row per company" : "One row per signal"], ["Triggers", picked("t").map(k => window.SR.SIG[k] || k).join("; ")],
        ...(mode === "leads" ? [["Segments", picked("s").map(k => window.SR.SEGS[k]?.n || k).join("; ")]] : []),
        ["Period", $("#ex-days").selectedOptions[0].textContent], ["Minimum score", $("#ex-min").value || "0"], [],
        ["Score", "80+ hot: reach out now; 60–79 warm; below 60 watch"],
        ["Profile sources", "The same as in the company card: Claude research, Clutch (when the base is open), Wikidata, GLEIF (LEI register), openFDA. An empty cell means no open data"],
        ["Before reaching out", "Verify the signal at its source link: dates and amounts come from the primary source"]];
      const wb = X.utils.book_new(); X.utils.book_append_sheet(wb, ws, per ? "Companies" : "Signals");
      const ws2 = X.utils.aoa_to_sheet(about); ws2["!cols"] = [{wch: 22}, {wch: 90}]; X.utils.book_append_sheet(wb, ws2, "About this export");
      X.writeFile(wb, fname("xlsx"), {compression: true});
    }
    msg.textContent = `Done: ${t.length - 1} rows.`;
  } catch (e) { msg.textContent = "Error: " + e.message; }
}

/* ---------- dialog ---------- */
function open(m) {
  mode = m; base = m === "leads" ? fromLeads() : fromCheck();
  const R = window.SR, cnt = {}, segc = {};
  for (const r of base) { cnt[r.type] = (cnt[r.type] || 0) + 1; segc[r.seg] = (segc[r.seg] || 0) + 1; }
  const curSig = m === "leads" ? $("#sig").value : "", curSeg = m === "leads" ? (document.querySelector('#tabs .tab[aria-pressed="true"]')?.dataset.seg || "") : "";
  const types = Object.keys(cnt).sort((a, b) => cnt[b] - cnt[a]);
  $("#ex-body").innerHTML = `<h3>Export ${m === "leads" ? "leads" : "check results"}</h3>
    <p class="m">Choose triggers and filters. For each company the file has segment, country, size, website, headcount, office, description and where each came from, plus the signal with date, explanation and source link.</p>
    <h4>Triggers <button class="lnk sm" data-all="t">all</button> · <button class="lnk sm" data-none="t">none</button></h4>
    <div class="chips">${types.map(k => `<label class="chip"><input type="checkbox" name="t" value="${esc(k)}" ${!curSig || curSig === k ? "checked" : ""}><span>${esc(k === "none" ? "No new signals" : (R.SIG[k] || k))}</span><i>${cnt[k]}</i></label>`).join("")}</div>
    ${m === "leads" ? `<h4>Segments</h4><div class="chips">${Object.entries(R.SEGS).map(([k, s]) => `<label class="chip" style="--c:${s.c}"><input type="checkbox" name="s" value="${k}" ${!curSeg || curSeg === k ? "checked" : ""}><span>${esc(s.n)}</span><i>${segc[k] || 0}</i></label>`).join("")}</div>` : ""}
    <h4>Options</h4>
    <div class="exgrid">
      <label>Period<select id="ex-days"><option value="0">All time</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option></select></label>
      <label>Minimum score<input id="ex-min" type="number" min="0" max="99" step="5" value="0"></label>
      <label>Rows in file<select id="ex-group"><option value="sig">One row per signal</option><option value="co">One row per company</option></select></label>
    </div>
    <label class="chk"><input type="checkbox" id="ex-wd" checked> Full company profile as in the card: website, headcount, office, rate and services (Clutch${clutchOn() ? "" : " — open the Clutch base in the Partners tab to add it"}), legal name and address (GLEIF), founding year and industry (Wikidata), FDA address. The first run takes about 1 min per 100 companies; after that it comes from the cache.</label>
    <div class="exbar"><span class="m" id="ex-count"></span><button class="btn" id="ex-stop" hidden>Stop and export</button><button class="btn" id="ex-csv">CSV</button><button class="btn p" id="ex-xlsx">Download Excel</button></div>
    <p class="m" id="ex-msg" aria-live="polite"></p>`;
  $("#ex").hidden = false; document.body.style.overflow = "hidden"; counts();
}
function close() { $("#ex").hidden = true; document.body.style.overflow = ""; }

document.body.insertAdjacentHTML("beforeend", `<div id="ex" hidden role="dialog" aria-modal="true" aria-label="Export"><div class="cbox exbox"><button class="xbtn" id="ex-close" aria-label="Close">×</button><div id="ex-body"></div></div></div>`);
document.addEventListener("click", e => {
  const t = e.target;
  if (t.closest("#csv")) { e.preventDefault(); e.stopImmediatePropagation(); open("leads"); return; }
  if (t.closest("#c-export")) { e.preventDefault(); e.stopImmediatePropagation(); open("check"); return; }
  if (!t.closest("#ex")) return;
  if (t.id === "ex" || t.id === "ex-close") return close();
  if (t.dataset.all || t.dataset.none) { document.querySelectorAll(`#ex input[name="${t.dataset.all || t.dataset.none}"]`).forEach(x => x.checked = !!t.dataset.all); counts(); }
  if (t.id === "ex-xlsx") run("xlsx");
  if (t.id === "ex-csv") run("csv");
  if (t.id === "ex-stop") stopFlag = true;
}, true);
document.addEventListener("change", e => { if (e.target.closest("#ex")) counts(); });
document.addEventListener("input", e => { if (e.target.id === "ex-min") counts(); });
document.addEventListener("keydown", e => { if (e.key === "Escape" && !$("#ex").hidden) close(); });
}
