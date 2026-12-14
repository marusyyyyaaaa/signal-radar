/* Signal Radar: two live modes on top of the static data.
   1) Check companies: one name, or a CSV / Excel list -> every current signal, or "no new signals".
   2) Discover: the tool finds companies itself from chosen segments, signals, region, period, keywords.
   Live sources called straight from the browser: openFDA, ClinicalTrials.gov, GDELT. Deep research requests
   go to Claude through a GitHub issue labelled "research"; results land in data/research.json. */
{
const SR = window.SR;
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const safe = u => typeof u === "string" && u.startsWith("https://") ? u : "";
const norm = s => String(s || "").toLowerCase().replace(/\b(inc|llc|ltd|gmbh|ag|sa|s\.a|bv|b\.v|plc|corp|corporation|co|company|limited|holdings?|group|technologies|technology)\b\.?/g, "").replace(/[^a-z0-9а-яёіїєґ]+/g, " ").trim();
const ymd = d => `${d.getFullYear()}${String(d.getMonth()+1).padStart(2,"0")}${String(d.getDate()).padStart(2,"0")}`;
const isoD = d => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
const daysBack = n => { const d = new Date(); d.setDate(d.getDate() - n); return d; };
const REPO = "marusyyyyaaaa/signal-radar";
let research = [], serverChecks = [], gdeltDown = false;
fetch("data/research.json?v=" + Date.now()).then(r => r.ok ? r.json() : {items: []}).then(j => research = j.items || []).catch(() => {});
fetch("data/checks/index.json?v=" + Date.now()).then(r => r.ok ? r.json() : {checks: []}).then(async j => {
  for (const c of (j.checks || []).slice(0, 20)) {
    try { const d = await (await fetch(c.file + "?v=" + Date.now())).json(); d.meta = c; serverChecks.push(d); } catch (e) {}
  }
  renderServer();
}).catch(() => {});
function renderServer() {
  const el = document.querySelector("#c-server"); if (!el) return;
  if (!serverChecks.length) { el.innerHTML = `<span class="m">No server checks yet.</span>`; return; }
  el.innerHTML = `<span class="m">Recent server checks:</span> ` + serverChecks.slice(0, 8).map((c, i) =>
    `<button class="btn sm" data-srv="${i}">#${esc(c.issue)} · ${esc(c.created)} · ${esc(c.companies.length)} co.</button>`).join(" ");
}

/* ---------- news classification ---------- */
const RULES = [
  ["warning", /\bwarning letter\b/i, "Regulator warning"],
  ["breach", /\b(data breach|ransomware|cyberattack|hacked)\b/i, "Breach"],
  ["outage", /\b(outage|downtime|system failure)\b/i, "Service outage"],
  ["ipo", /\b(ipo|files to go public)\b/i, "IPO"],
  ["layoffs", /\b(layoffs?|lays off|cuts? jobs|job cuts)\b/i, "Layoffs"],
  ["sunset", /\b(sunset|discontinu|winding down|shuts down)\b/i, "Platform sunset"],
  ["market_entry", /\b(enters|expands (in)?to|launches in) (the )?(us|u\.s\.|uk|europe|germany|united states)\b/i, "New market entry"],
  ["funding", /\b(raises?|raised|funding|series [a-e]|seed round|investment round|secures \$|closes \$|financing)\b/i, "Round"],
  ["ma", /\b(acquires?|acquired|acquisition|merger|merges|to buy|takeover)\b/i, "M&A"],
  ["leadership", /\b(appoints?|names?|hires?|new (cto|cio|ceo|chief)|chief (technology|information|digital|product) officer|vp of engineering)\b/i, "Leadership change"],
  ["product", /\b(launch(es|ed)?|unveils?|introduces?|releases?|rolls out|debuts?)\b/i, "Product launch"],
  ["partner", /\b(partners? with|partnership|collaborat|alliance|teams up)\b/i, "Partnership"],
  ["regulation", /\b(fda|clearance|510\(k\)|ce mark|approval|mdr|cyber resilience|dora|mica|t\+1|regulator|compliance)\b/i, "Regulation"],
  ["cyber", /\b(breach|ransomware|cyberattack|vulnerabilit|outage|hack(ed)?|incident)\b/i, "Incident / vulnerability"],
  ["fda_recall", /\brecall/i, "Recall"],
  ["expansion", /\b(expands?|expansion|new (plant|factory|facility|office|hub)|opens)\b/i, "Expansion"],
  ["platform", /\b(migrat|moderniz|replaces?|selects?|switch(es)? to|implementation of|goes live)\b/i, "Platform change"],
  ["hiring", /\b(hiring|to hire|jobs|recruit)\b/i, "Hiring"],
  ["layoffs", /\b(layoffs?|cuts? jobs|restructur)\b/i, "Layoffs"],
];
const classify = t => { for (const [k, re, n] of RULES) if (re.test(t)) return [k, n]; return ["news", "Mention"]; };

/* ---------- live sources ---------- */
async function getJSON(url, opt) {
  const ctl = new AbortController(); const tm = setTimeout(() => ctl.abort(), 20000);
  try { const r = await fetch(url, Object.assign({signal: ctl.signal}, opt || {})); if (r.status === 404) return null; if (!r.ok) throw new Error("HTTP " + r.status); return await r.json(); }
  finally { clearTimeout(tm); }
}
let gdeltNext = 0;
async function gdelt(query, days, max = 25, extra = "") {
  const wait = gdeltNext - Date.now(); gdeltNext = Math.max(Date.now(), gdeltNext) + 5600;
  if (wait > 0) await new Promise(r => setTimeout(r, wait));
  const span = days >= 90 ? "3months" : days + "d";
  const u = "https://api.gdeltproject.org/api/v2/doc/doc?" + new URLSearchParams({query: query + " sourcelang:english" + extra, mode: "artlist", format: "json", maxrecords: String(max), timespan: span, sort: "datedesc"});
  const r = await fetch(u); const txt = await r.text();
  if (!txt.trim().startsWith("{")) { if (/limit|slow down/i.test(txt)) throw new Error("GDELT asks to pause"); return []; }
  return (JSON.parse(txt).articles || []).map(a => ({
    date: (a.seendate || "").replace(/^(\d{4})(\d{2})(\d{2}).*/, "$1-$2-$3"), title: a.title || "", url: a.url || "", domain: a.domain || "", country: a.sourcecountry || ""}));
}
const fda = (kind, q, days) => {
  const f = ymd(daysBack(days)), t = ymd(new Date());
  const field = kind === "recall" ? "event_date_initiated" : "decision_date";
  return getJSON(`https://api.fda.gov/device/${kind === "recall" ? "recall" : "510k"}.json?search=${q}+AND+${field}:[${f}+TO+${t}]&limit=50`).then(j => j ? j.results || [] : []);
};
const ctgov = (params) => getJSON("https://clinicaltrials.gov/api/v2/studies?" + new URLSearchParams(Object.assign({pageSize: "50", fields: "NCTId,BriefTitle,LeadSponsorName,StudyFirstPostDate"}, params))).then(j => (j && j.studies) || []);
const ctRow = s => { const p = s.protocolSection || {}; return {sponsor: p.sponsorCollaboratorsModule?.leadSponsor?.name || "", nct: p.identificationModule?.nctId || "", title: p.identificationModule?.briefTitle || "", date: p.statusModule?.studyFirstPostDateStruct?.date || ""}; };
const fq = s => encodeURIComponent('"' + String(s).replace(/"/g, "") + '"');

/* ---------- mode 1: check companies ---------- */
async function checkOne(name, days, srcs) {
  const n = norm(name), out = [], errs = [], cutoff = isoD(daysBack(days));
  const match = c => { const m = norm(c); return m && n && (m === n || m.includes(n) || (n.length > 4 && n.includes(m))); };
  for (const l of [...SR.leads, ...research]) if (!l.news && match(l.company) && String(l.date) >= cutoff.slice(0, 4))
    out.push({type: l.signal, label: SR.SIG[l.signal] || l.signal, date: l.date, text: l.detail, why: l.angle, url: l.url, src: l.source === "research" ? "Claude research" : "Radar base"});
  for (const c of serverChecks) for (const r of c.companies || []) if (match(r.name))
    for (const x of r.signals || []) if (String(x.date) >= cutoff) out.push(Object.assign({}, x, {src: (x.src || "") + " · server check #" + c.issue}));
  const jobs = [];
  if (srcs.fda) {
    jobs.push(fda("recall", "recalling_firm:" + fq(name), days).then(rs => rs.forEach(r => out.push({type: "fda_recall", label: "FDA recall", date: String(r.event_date_initiated || "").replace(/(\d{4})(\d{2})(\d{2})/, "$1-$2-$3"), text: `${r.product_res_number || ""}: ${(r.reason_for_recall || r.root_cause_description || "").slice(0, 160)}`, url: r.cfres_id ? `https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=${r.cfres_id}` : "", src: "openFDA"}))).catch(e => errs.push("openFDA recalls: " + e.message)));
    jobs.push(fda("510k", "applicant:" + fq(name), days).then(rs => rs.forEach(r => out.push({type: "fda_510k", label: "New 510(k)", date: String(r.decision_date || ""), text: `${r.k_number}: ${r.device_name}`, url: `https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID=${r.k_number}`, src: "openFDA"}))).catch(e => errs.push("openFDA 510(k): " + e.message)));
  }
  if (srcs.ct) jobs.push(ctgov({"query.spons": name, "filter.advanced": `AREA[StudyFirstPostDate]RANGE[${cutoff},MAX]`}).then(rs => rs.map(ctRow).filter(r => match(r.sponsor)).forEach(r => out.push({type: "trial", label: "New clinical study", date: r.date, text: `${r.nct}: ${r.title}`, url: `https://clinicaltrials.gov/study/${r.nct}`, src: "ClinicalTrials.gov"}))).catch(e => errs.push("ClinicalTrials.gov: " + e.message)));
  if (srcs.news !== undefined) jobs.push(fetch("https://hn.algolia.com/api/v1/search_by_date?" + new URLSearchParams({query: `"${name.replace(/"/g, "")}"`, tags: "story", hitsPerPage: "30", numericFilters: "created_at_i>" + Math.floor(daysBack(days).getTime() / 1000)})).then(r => r.json()).then(j => {
    const key = (norm(name).split(" ")[0] || "").toLowerCase();
    for (const h of j.hits || []) { const t = h.title || ""; if (!key || !t.toLowerCase().includes(key)) continue; const [type, label] = classify(t); if (type === "news") continue;
      out.push({type, label, date: String(h.created_at || "").slice(0, 10), text: t, url: h.url && h.url.startsWith("https://") ? h.url : "https://news.ycombinator.com/item?id=" + h.objectID, src: "Hacker News"}); }
  }).catch(() => {}));
  if (srcs.news && gdeltDown) errs.push("News: the browser cannot reach the news API — press “News on server”");
  if (srcs.news && !gdeltDown) jobs.push(gdelt(`"${name.replace(/"/g, "")}"`, Math.min(days, 90), 30).then(as => {
    const seen = new Set();
    for (const a of as) { const k = a.title.toLowerCase().slice(0, 60); if (seen.has(k)) continue; seen.add(k);
      const [type, label] = classify(a.title); if (type === "news") continue;
      out.push({type, label, date: a.date, text: a.title, url: a.url, src: a.domain}); }
  }).catch(e => { if (/fetch|network|cors/i.test(e.message)) gdeltDown = true; errs.push(gdeltDown ? "News: the browser cannot reach the news API — press “News on server”" : "News: " + e.message); }));
  await Promise.all(jobs);
  const seen = new Set(), uniq = [];
  for (const x of out.sort((a, b) => String(b.date).localeCompare(String(a.date)))) {
    const k = (String(x.text).match(/[KZ]-?\d{4}-\d{4}|K\d{6}|NCT\d{8}/) || [String(x.text).toLowerCase().slice(0, 60)])[0];
    if (!seen.has(k)) { seen.add(k); uniq.push(x); } }
  return {name, signals: uniq, errs};
}

let checkRows = [], running = false, stopFlag = false;
function srcsFromUI() { return {fda: $("#c-fda").checked, ct: $("#c-ct").checked, news: $("#c-news").checked}; }
function renderCheck() {
  const done = checkRows.filter(r => r.res).length;
  $("#c-prog").textContent = checkRows.length ? `Checked ${done} of ${checkRows.length}${running ? "…" : ""}. With signals: ${checkRows.filter(r => r.res && r.res.signals.length).length}` : "";
  $("#c-out").innerHTML = checkRows.map((r, i) => {
    if (!r.res) return `<div class="cr"><div class="cn">${esc(r.name)}</div><div class="m">${r.busy ? "Searching for signals…" : "Queued"}</div></div>`;
    const s = r.res.signals, err = r.res.errs.length ? `<div class="m bad">Unavailable: ${esc(r.res.errs.join("; "))}</div>` : "";
    if (!s.length) return `<div class="cr"><div class="cn"><button class="lnk" data-card="${esc(r.name)}">${esc(r.name)}</button></div><div class="none">No new signals in the selected period</div>${err}<button class="btn sm" data-deep="${i}">Deep research by Claude</button></div>`;
    return `<div class="cr has"><div class="cn"><button class="lnk" data-card="${esc(r.name)}">${esc(r.name)}</button> <span class="pill" style="--c:var(--hot)">${s.length} ${s.length === 1 ? "signal" : s.length < 5 ? "signals" : "signals"}</span></div>
      <ul class="sl">${s.slice(0, 12).map(x => `<li><b>${esc(x.label)}</b> <span class="m">· ${esc(x.date)} · ${esc(x.src)}</span><br>${esc(x.text)}${x.why ? `<div class="why">${esc(x.why)}</div>` : ""}${safe(x.url) ? ` <a class="m" href="${esc(x.url)}" target="_blank" rel="noopener">source ↗</a>` : ""}</li>`).join("")}</ul>
      ${s.length > 12 ? `<div class="m">and ${s.length - 12}</div>` : ""}${err}<button class="btn sm" data-deep="${i}">Deep research by Claude</button></div>`;
  }).join("");
  $("#c-export").hidden = !done;
}
async function runCheck(names) {
  if (running) return;
  const days = +$("#c-days").value, srcs = srcsFromUI();
  checkRows = [...new Set(names.map(s => s.trim()).filter(Boolean))].slice(0, 1000).map(name => ({name}));
  running = true; stopFlag = false; $("#c-stop").hidden = false; renderCheck();
  let idx = 0;
  const worker = async () => { while (idx < checkRows.length && !stopFlag) { const r = checkRows[idx++]; r.busy = true; renderCheck();
    try { r.res = await checkOne(r.name, days, srcs); } catch (e) { r.res = {name: r.name, signals: [], errs: [e.message]}; } renderCheck(); } };
  await Promise.all([worker(), worker(), worker()]);
  running = false; $("#c-stop").hidden = true; renderCheck();
}
async function readFile(f) {
  const ext = f.name.split(".").pop().toLowerCase();
  let rows;
  if (ext === "csv" || ext === "txt") {
    const t = await f.text(), sep = (t.split("\n")[0].match(/;/g) || []).length > (t.split("\n")[0].match(/,/g) || []).length ? ";" : ",";
    rows = t.split(/\r?\n/).map(l => { const o = []; let cur = "", q = false; for (const ch of l) { if (ch === '"') q = !q; else if (ch === sep && !q) { o.push(cur); cur = ""; } else cur += ch; } o.push(cur); return o; });
  } else {
    if (!window.XLSX) await new Promise((ok, no) => { const s = document.createElement("script"); s.src = "https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"; s.onload = ok; s.onerror = () => no(new Error("Could not load the Excel reader")); document.head.appendChild(s); });
    const wb = XLSX.read(await f.arrayBuffer()); rows = XLSX.utils.sheet_to_json(wb.Sheets[wb.SheetNames[0]], {header: 1, defval: ""});
  }
  rows = rows.filter(r => r.some(c => String(c).trim()));
  if (!rows.length) return [];
  const head = rows[0].map(c => String(c).toLowerCase().trim());
  let col = head.findIndex(h => /^(company|company name|account|account name|organization|organisation|name|компания|название|организация|компанія|назва|організація)$/.test(h));
  const hasHead = col >= 0; if (col < 0) col = 0;
  return rows.slice(hasHead ? 1 : 0).map(r => String(r[col] ?? "").trim()).filter(Boolean);
}
function exportCheck() {
  const q = v => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const lines = [["company", "status", "signal", "date", "detail", "source", "url"].join(",")];
  for (const r of checkRows) { if (!r.res) continue;
    if (!r.res.signals.length) lines.push([r.name, "no new signals", "", "", "", "", ""].map(q).join(","));
    for (const s of r.res.signals) lines.push([r.name, "has signals", s.label, s.date, s.text, s.src, s.url].map(q).join(",")); }
  navigator.clipboard.writeText(lines.join("\n")).then(() => $("#c-export").textContent = "Copied", () => $("#c-export").textContent = "Failed").finally(() => setTimeout(() => $("#c-export").textContent = "Export Excel / CSV", 1500));
}
function deepLink(names) {
  const body = `Do deep signal research on these companies (all triggers, current data, approach angle per the ICP matrix):\n\n${names.slice(0, 120).map(n => "- " + n).join("\n")}\n\nPeriod: last ${$("#c-days").value} days.`;
  return `https://github.com/${REPO}/issues/new?` + new URLSearchParams({title: "Research: " + (names.length === 1 ? names[0] : names.length + " companies"), body, labels: "research"});
}

function serverLink(names) {
  const body = `${names.slice(0, 150).join("\n")}\n\nPeriod: last ${$("#c-days").value} days.`;
  return `https://github.com/${REPO}/issues/new?` + new URLSearchParams({title: "Check: " + (names.length === 1 ? names[0] : names.length + " companies"), body});
}

/* ---------- mode 2: discover ---------- */
const TPL = {
  fintech: {funding: '(fintech OR wealthtech OR insurtech OR "asset manager") (raises OR "series a" OR "series b" OR funding)', platform: '("core banking" OR "wealth platform" OR custodian OR "trading platform") (migration OR selects OR replaces OR "goes live")', regulation: '(DORA OR MiCA OR "T+1" OR PSD3) (bank OR broker OR "asset manager")', leadership: '(bank OR "wealth manager" OR fintech) (appoints OR names) ("chief technology officer" OR CTO OR CIO)', ma: '(fintech OR "wealth manager" OR RIA) (acquires OR merger)', product: '(fintech OR bank) (launches OR unveils) platform'},
  healthtech: {funding: '("medical device" OR medtech OR "digital health" OR biotech) (raises OR "series a" OR "series b" OR funding)', regulation: '("FDA clearance" OR "510(k)" OR "CE mark" OR "De Novo") (device OR software)', product: '(medtech OR "medical device") (launches OR unveils) (connected OR wearable OR "remote monitoring")', leadership: '(medtech OR biotech OR "medical device") (appoints OR names) (CTO OR "chief technology officer" OR "VP engineering")', cyber: '("medical device" OR hospital OR medtech) (vulnerability OR breach OR ransomware)', ma: '(medtech OR biotech) (acquires OR acquisition)'},
  industrial: {product: '(manufacturer OR OEM) (launches OR unveils) (connected OR IoT OR embedded OR "condition monitoring")', regulation: '"Cyber Resilience Act" (manufacturer OR product OR device)', expansion: '(manufacturer OR factory) ("new plant" OR "new factory" OR "expands production")', cyber: '(PLC OR SCADA OR firmware OR "industrial control") vulnerability', funding: '(robotics OR "industrial IoT" OR "smart factory" OR hardware) (raises OR funding)', leadership: '(manufacturer OR industrial) (appoints OR names) (CTO OR "chief digital officer")'},
  retail: {leadership: '(retailer OR "e-commerce" OR "consumer brand") (appoints OR names) (CTO OR CIO OR "chief digital officer" OR "head of e-commerce")', platform: '(retailer OR "e-commerce") (replatform OR "new commerce platform" OR "selects" OR migration)', ma: '(retailer OR "e-commerce") (acquires OR merger)', expansion: '(retailer OR "e-commerce") ("expands to" OR "launches in" OR marketplace)'},
  insurance: {leadership: '(insurer OR insurance OR insurtech OR MGA) (appoints OR names) (CTO OR CIO OR "chief data officer" OR "chief digital officer")', platform: '(insurer OR insurance) ("core system" OR "policy administration" OR "claims platform") (selects OR replaces OR migration)', ma: '(insurer OR MGA OR insurtech OR broker) (acquires OR merger)', funding: 'insurtech (raises OR "series b" OR "series c")'},
  logistics: {leadership: '(logistics OR "supply chain" OR freight OR 3PL) (appoints OR names) (CTO OR CIO OR "chief digital officer")', platform: '(logistics OR 3PL OR carrier) (TMS OR WMS OR telematics) (selects OR deploys OR replaces)', ma: '(logistics OR 3PL OR forwarder OR carrier) (acquires OR merger)', expansion: '(logistics OR 3PL) ("new warehouse" OR "new hub" OR "expands to")'},
  proptech: {leadership: '(proptech OR "real estate" OR "property management") (appoints OR names) (CTO OR CPO OR "chief digital officer")', funding: 'proptech (raises OR "series a" OR "series b")', ma: '(proptech OR "property management software") (acquires OR merger)', product: '(proptech OR "smart building") (launches OR unveils) platform'},
  partners: {funding: '("venture capital" OR VC) ("closes fund" OR "final close" OR "new fund")', partner: '("software development" OR "digital agency" OR consultancy OR "systems integrator") (acquires OR "wins contract" OR expands)', hiring: '("software house" OR "IT services" OR consultancy) (hiring OR "new delivery center" OR "nearshore")', product: '("Databricks partner" OR "Microsoft partner" OR "Salesforce partner") (launches OR expands)', ma: '("IT services" OR "digital agency" OR consultancy) (acquires OR acquisition)'},
};
const REGION = {any: "", eu: " (sourcecountry:germany OR sourcecountry:france OR sourcecountry:netherlands OR sourcecountry:spain OR sourcecountry:italy OR sourcecountry:sweden OR sourcecountry:poland OR sourcecountry:belgium OR sourcecountry:denmark OR sourcecountry:ireland)", uk: " sourcecountry:uk", us: " sourcecountry:us", dach: " (sourcecountry:germany OR sourcecountry:switzerland OR sourcecountry:austria)", nordics: " (sourcecountry:sweden OR sourcecountry:norway OR sourcecountry:denmark OR sourcecountry:finland)"};
const SIGN = {funding: "Round / fund", platform: "Platform change", regulation: "Regulation", leadership: "Leadership change", ma: "M&A", product: "Product launch", cyber: "Incident / vulnerability", expansion: "Expansion", partner: "Partner growth", hiring: "Hiring", fda: "FDA: recalls and 510(k)", trials: "New clinical studies"};
let discRows = [], dShown = 300;
const companyFromTitle = t => { const m = t.match(/^([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,4})\s+(raises|secures|closes|launches|unveils|acquires|appoints|names|selects|partners|expands|opens|announces|completes|introduces|wins|hires|lands)\b/); return m ? m[1] : ""; };
async function runDiscover() {
  const segs = [...document.querySelectorAll("#d-segs input:checked")].map(i => i.value);
  const sigs = [...document.querySelectorAll("#d-sigs input:checked")].map(i => i.value);
  const days = +$("#d-days").value, reg = $("#d-reg").value, kw = $("#d-kw").value.trim();
  if (!segs.length || !sigs.length) { $("#d-prog").textContent = "Choose at least one segment and one signal type."; return; }
  discRows = []; dShown = 300; const errs = [];
  const add = r => { const k = (norm(r.company) || r.url) + "|" + r.type; if (!discRows.some(x => ((norm(x.company) || x.url) + "|" + x.type) === k)) discRows.push(r); renderDisc(); };
  // 1. local base first
  for (const l of SR.leads) if (!l.news && segs.includes(l.seg) && (!kw || [l.company, l.detail].join(" ").toLowerCase().includes(kw.toLowerCase())))
    add({company: l.company, seg: l.seg, type: l.signal, label: SR.SIG[l.signal] || l.signal, date: l.date, text: l.detail, url: l.url, src: "Radar base", score: l.score});
  $("#d-prog").textContent = "Searching live sources…";
  const kwq = kw ? ` (${kw.split(/[,;]+/).map(s => s.trim()).filter(Boolean).map(s => /\s/.test(s) ? `"${s}"` : s).join(" OR ")})` : "";
  if (segs.includes("healthtech") && sigs.includes("fda")) {
    try { (await fda("recall", "(root_cause_description:software+OR+reason_for_recall:cybersecurity)", days)).forEach(r => add({company: r.recalling_firm, seg: "healthtech", type: "fda_recall", label: "FDA recall (software / cyber)", date: String(r.event_date_initiated || "").replace(/(\d{4})(\d{2})(\d{2})/, "$1-$2-$3"), text: (r.product_description || "").slice(0, 140), url: r.cfres_id ? `https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id=${r.cfres_id}` : "", src: "openFDA"})); } catch (e) { errs.push("openFDA: " + e.message); }
    try { (await fda("510k", "(advisory_committee:RA+OR+device_name:software+OR+device_name:algorithm+OR+device_name:wearable)", days)).forEach(r => add({company: r.applicant, seg: "healthtech", type: "fda_510k", label: "New 510(k)", date: r.decision_date, text: `${r.k_number}: ${r.device_name}`, url: `https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID=${r.k_number}`, src: "openFDA"})); } catch (e) { errs.push("openFDA 510(k): " + e.message); }
  }
  if (segs.includes("healthtech") && sigs.includes("trials")) {
    try { (await ctgov({"filter.advanced": `AREA[StudyFirstPostDate]RANGE[${isoD(daysBack(days))},MAX] AND AREA[LeadSponsorClass]INDUSTRY`, "query.term": kw || "device OR software OR artificial intelligence OR digital"})).map(ctRow).forEach(r => add({company: r.sponsor, seg: "healthtech", type: "trial", label: "New clinical study", date: r.date, text: `${r.nct}: ${r.title}`, url: `https://clinicaltrials.gov/study/${r.nct}`, src: "ClinicalTrials.gov"})); } catch (e) { errs.push("ClinicalTrials.gov: " + e.message); }
  }
  const q = [];
  for (const s of segs) for (const g of sigs) if (TPL[s] && TPL[s][g]) q.push([s, g, TPL[s][g]]);
  let n = 0;
  const NEWSMAP = {funding: ["funding"], platform: ["platform"], regulation: ["regulation"], product: ["product"], partner: ["partner"], expansion: ["expansion"], hiring: ["partner", "hiring"], leadership: ["leadership"], ma: ["ma", "partner"], cyber: ["cyber"]};
  const cutoff = isoD(daysBack(days)), kwl = kw.toLowerCase().split(/[,;]+/).map(x => x.trim()).filter(Boolean);
  for (const l of SR.leads) if (l.news && segs.includes(l.seg) && String(l.date) >= cutoff && sigs.some(g => (NEWSMAP[g] || [g]).includes(l.signal)) && (!kwl.length || kwl.some(k => l.detail.toLowerCase().includes(k))))
    add({company: companyFromTitle(l.detail), seg: l.seg, type: l.signal, label: SIGN[l.signal] || SR.SIG[l.signal] || l.signal, date: l.date, text: l.detail, url: l.url, src: (l.domain || "Google News") + " · server"});
  for (const [s, g, base] of q) {
    if (gdeltDown) break;
    n++; $("#d-prog").textContent = `News: query ${n} of ${q.length}… found ${discRows.length}`;
    try { for (const a of await gdelt(base + kwq, Math.min(days, 90), 40, REGION[reg] || "")) {
      add({company: companyFromTitle(a.title), seg: s, type: g, label: SIGN[g], date: a.date, text: a.title, url: a.url, src: a.domain}); } }
    catch (e) { if (/fetch|network|cors/i.test(e.message)) { gdeltDown = true; } else errs.push("News: " + e.message); }
  }
  $("#d-prog").textContent = `Done: ${discRows.length} results${errs.length ? ". Unavailable: " + [...new Set(errs)].join("; ") : ""}`;
}
function renderDisc() {
  const minS = +$("#d-min").value || 0;
  const rows = discRows.filter(r => !r.score || r.score >= minS).sort((a, b) => String(b.date).localeCompare(String(a.date)));
  $("#d-out").innerHTML = rows.length ? rows.slice(0, dShown).map(r => { const s = SR.SEGS[r.seg] || {};
    return `<div class="cr has" style="--c:${s.c}"><div class="cn">${r.company ? `<button class="lnk" data-card="${esc(r.company)}">${esc(r.company)}</button>` : "Company in headline"} <span class="pill">${esc(s.n || "")}</span> <span class="pill" style="--c:var(--hot)">${esc(r.label)}</span></div>
     <div>${esc(r.text)}</div><div class="m">${esc(r.date)} · ${esc(r.src)} ${safe(r.url) ? `· <a href="${esc(r.url)}" target="_blank" rel="noopener">source ↗</a>` : ""}</div>
     ${r.company ? `<button class="btn sm" data-checkname="${esc(r.company)}">All company signals</button>` : ""}</div>`; }).join("") + (rows.length > dShown ? `<button class="btn" id="d-more">Show more ${Math.min(300, rows.length - dShown)}</button>` : "") : `<div class="empty">Nothing here yet.</div>`;
  $("#d-export").hidden = !rows.length;
}

window.SRcheck = {runCheck, checkOne, serverLink, deepLink, get rows() { return checkRows; }, get research() { return research; }, get serverChecks() { return serverChecks; }};

/* ---------- UI ---------- */
$("#d-sigs").innerHTML = Object.entries(SIGN).map(([k, v]) => `<label class="ck"><input type="checkbox" value="${k}" ${["funding", "platform", "regulation", "fda", "product", "partner"].includes(k) ? "checked" : ""}> ${esc(v)}</label>`).join("");
$("#d-segs").innerHTML = Object.entries(SR.SEGS).map(([k, v]) => `<label class="ck" style="--c:${v.c}"><input type="checkbox" value="${k}" checked> ${esc(v.n)}</label>`).join("");
document.querySelectorAll(".mtab").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll(".mtab").forEach(x => x.setAttribute("aria-selected", x === b));
  $("#m-check").hidden = b.dataset.m !== "check"; $("#m-disc").hidden = b.dataset.m !== "disc"; $("#m-clutch").hidden = b.dataset.m !== "clutch"; }));
$("#c-form").addEventListener("submit", e => { e.preventDefault(); const v = $("#c-q").value.trim(); if (v) runCheck(v.split(/[\n;]+/)); });
$("#c-file").addEventListener("change", async e => { const f = e.target.files[0]; if (!f) return;
  $("#c-prog").textContent = "Reading the file…";
  try { const names = await readFile(f); if (!names.length) { $("#c-prog").textContent = "No company names found in the file."; return; }
    $("#c-prog").textContent = `Found ${names.length} companies${names.length > 1000 ? ", checking the first 1,000" : ""}.`; runCheck(names); }
  catch (err) { $("#c-prog").textContent = "Could not read the file: " + err.message; } e.target.value = ""; });
$("#c-stop").addEventListener("click", () => { stopFlag = true; });
$("#c-srvbtn").addEventListener("click", () => { const names = checkRows.length ? checkRows.map(r => r.name) : $("#c-q").value.split(/[\n;]+/).map(x => x.trim()).filter(Boolean); if (names.length) window.open(serverLink(names), "_blank", "noopener"); else $("#c-prog").textContent = "Enter a company or upload a file first."; });
$("#c-export").addEventListener("click", exportCheck);
$("#c-deepall").addEventListener("click", () => { const names = checkRows.map(r => r.name); if (names.length) window.open(deepLink(names), "_blank", "noopener"); });
$("#d-form").addEventListener("submit", e => { e.preventDefault(); runDiscover(); });
$("#d-min").addEventListener("input", renderDisc);
$("#d-export").addEventListener("click", () => {
  const q = v => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const t = [["company", "segment", "signal", "date", "detail", "source", "url"].join(",")].concat(discRows.map(r => [r.company, SR.SEGS[r.seg]?.n, r.label, r.date, r.text, r.src, r.url].map(q).join(","))).join("\n");
  navigator.clipboard.writeText(t).then(() => $("#d-export").textContent = "Copied").finally(() => setTimeout(() => $("#d-export").textContent = "Export Excel / CSV", 1500)); });
document.addEventListener("click", e => {
  if (e.target.id === "d-more") { dShown += 300; renderDisc(); return; }
  const sv = e.target.closest("[data-srv]"); if (sv) { const c = serverChecks[+sv.dataset.srv]; if (c) { checkRows = c.companies.map(r => ({name: r.name, res: {name: r.name, signals: r.signals.map(x => Object.assign({}, x, {src: x.src + " · server check #" + c.issue})), errs: r.errors || []}})); renderCheck(); } return; }
  const d = e.target.closest("[data-deep]"); if (d) { const r = checkRows[+d.dataset.deep]; if (r) window.open(deepLink([r.name]), "_blank", "noopener"); return; }
  const c = e.target.closest("[data-checkname]"); if (c) { document.querySelector('.mtab[data-m="check"]').click(); $("#c-q").value = c.dataset.checkname; runCheck([c.dataset.checkname]); $("#tool").scrollIntoView(); }
});
}
