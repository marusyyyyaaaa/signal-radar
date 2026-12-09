/* Signal Radar: encrypted Clutch base + company card.
   Clutch data sits in data/clutch/*.bin encrypted with AES-GCM (key from a passphrase via PBKDF2);
   it is decrypted only in the browser of someone who enters the passphrase.
   The company card merges everything known about a company and labels the source of each fact. */
{
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const safe = u => typeof u === "string" && u.startsWith("https://") ? u : "";
const LEGAL = /\b(incorporated|inc|llc|l l c|ltd|limited|gmbh|mbh|co kg|kg|ag|se|sa|s a|sas|sarl|sl|s l|slu|s l u|bv|b v|nv|n v|plc|corp|corporation|co|company|group|holdings?|technologies|lp|l p|llp|oy|oyj|ab|as|a s|aps|asa|spa|s p a|srl|s r l|sro|s r o|kft|zrt|doo|d o o|ad|sp z o o|sp zoo|spolka z ograniczona odpowiedzialnoscia|spolka akcyjna|sp k|sp j|pty|pte|bhd|kk)\b/g;
const LEGAL_T = new RegExp("\\s(" + LEGAL.source.slice(3, -3) + ")$");
/* lower-case, no accents or punctuation; legal forms are stripped from the END only, so "N.V.I. Inc." stays "n v i" */
const norm = s => { let x = String(s || "").toLowerCase().replace(/ł/g, "l").replace(/ø/g, "o").replace(/æ/g, "ae").replace(/ß/g, "ss").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9а-яёіїєґ]+/g, " ").trim(), p;
  do { p = x; x = x.replace(LEGAL_T, "").trim(); } while (p !== x); return x; };
/* same company? "exact" | "partial" (the shorter name opens the longer one word by word) | "" */
const sameCo = (a, b) => { const x = norm(a), y = norm(b); if (!x || !y) return ""; if (x === y) return "exact";
  const [s, l] = x.length < y.length ? [x, y] : [y, x], st = s.split(" "), lt = l.split(" ");
  return s.length >= 4 && st.some(w => w.length >= 4) && st.every((w, i) => lt[i] === w) ? "partial" : ""; };
const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const LS = "sr-clutch-pass";

/* ---------------- Clutch ---------------- */
const Clutch = {meta: null, key: null, index: null, cols: null, byName: new Map(), bySite: new Map(), shards: {}, state: "locked"};
async function deriveKey(pass) {
  const m = Clutch.meta || (Clutch.meta = await (await fetch("data/clutch/meta.json")).json());
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pass), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({name: "PBKDF2", salt: b64(m.salt), iterations: m.iterations, hash: "SHA-256"}, base, {name: "AES-GCM", length: 256}, false, ["decrypt"]);
  const ok = new TextDecoder().decode(await crypto.subtle.decrypt({name: "AES-GCM", iv: new Uint8Array(12)}, key, b64(m.check)));
  if (ok !== "signal-radar-ok") throw new Error("bad");
  return key;
}
async function openBin(file) {
  const buf = new Uint8Array(await (await fetch("data/clutch/" + file)).arrayBuffer());
  const plain = await crypto.subtle.decrypt({name: "AES-GCM", iv: buf.slice(0, 12)}, Clutch.key, buf.slice(12));
  const stream = new Blob([plain]).stream().pipeThrough(new DecompressionStream("gzip"));
  return JSON.parse(await new Response(stream).text());
}
Clutch.unlock = async function (pass, remember = true) {
  Clutch.state = "loading"; uiClutch();
  try {
    Clutch.key = await deriveKey(pass);
    const ix = await openBin("index.bin");
    Clutch.cols = Object.fromEntries(ix.fields.map((f, i) => [f, i]));
    Clutch.index = ix.rows;
    for (const r of ix.rows) {
      const n = norm(r[Clutch.cols.name]); if (n && !Clutch.byName.has(n)) Clutch.byName.set(n, r);
      const s = r[Clutch.cols.site]; if (s && !Clutch.bySite.has(s)) Clutch.bySite.set(s, r);
    }
    if (remember) try { localStorage.setItem(LS, pass); } catch (e) {}
    Clutch.state = "ready";
  } catch (e) { Clutch.state = "locked"; Clutch.key = null; uiClutch(e.message === "bad" || /operation/i.test(e.message) ? "Wrong password" : "Could not load the base: " + e.message); return false; }
  uiClutch(); return true;
};
Clutch.lock = () => { try { localStorage.removeItem(LS); } catch (e) {} location.reload(); };
Clutch.find = (name, site) => {
  if (Clutch.state !== "ready") return null;
  const s = String(site || "").toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, "").split("/")[0];
  return (s && Clutch.bySite.get(s)) || Clutch.byName.get(norm(name)) || null;
};
Clutch.detail = async row => {
  const sh = row[Clutch.cols.shard], f = "s" + String(sh).padStart(2, "0") + ".bin";
  if (!Clutch.shards[sh]) Clutch.shards[sh] = await openBin(f);
  const d = Clutch.shards[sh], ci = Object.fromEntries(d.fields.map((x, i) => [x, i]));
  const hit = d.rows.find(r => r[ci.name] === row[Clutch.cols.name] && r[ci.site] === row[Clutch.cols.site]);
  return hit ? Object.fromEntries(d.fields.map((x, i) => [x, hit[i]])) : null;
};
window.Clutch = Clutch;
window.SRprof = {}; window.SRuni = {};
fetch("data/universe.json", {cache: "no-cache"}).then(r => r.ok ? r.json() : {items: []}).then(j => { for (const u of j.items || []) window.SRuni[norm(u.name)] = u; }).catch(() => {});
fetch("data/profiles.json", {cache: "no-cache"}).then(r => r.ok ? r.json() : {}).then(j => window.SRprof = j || {}).catch(() => {});
window.SRcard = {wikidata: (...a) => wikidata(...a), profile: (...a) => gatherProfile(...a), signals: n => signalsFor(n), sameCo};

/* ---------------- Clutch partner search (tab 3) ---------------- */
let clutchHits = [], picked = new Set(), clShown = 300;
function uiClutch(msg) {
  const lock = $("#cl-lock"), ui = $("#cl-ui"); if (!lock) return;
  lock.hidden = Clutch.state === "ready"; ui.hidden = Clutch.state !== "ready";
  $("#cl-msg").textContent = msg || (Clutch.state === "loading" ? "Decrypting the base… (a few seconds)" : "");
  if (Clutch.state === "ready" && !$("#cl-reg").options.length) {
    const c = Clutch.cols, uniq = i => [...new Set(Clutch.index.map(r => r[i]).filter(Boolean))].sort();
    $("#cl-reg").innerHTML = `<option value="">Any region</option>` + uniq(c.region).map(v => `<option>${esc(v)}</option>`).join("");
    $("#cl-grp").innerHTML = `<option value="">Any services</option>` + uniq(c.group).map(v => `<option>${esc(v)}</option>`).join("");
    const sizes = ["2 - 9", "10 - 49", "50 - 249", "250 - 999", "1,000 - 9,999", "10,000+"];
    $("#cl-size").innerHTML = `<option value="">Any size</option>` + sizes.map(v => `<option>${esc(v)}</option>`).join("");
    $("#cl-count").textContent = `${Clutch.index.length.toLocaleString("ru")} IT companies, priority A among them: ${Clutch.meta.priorityA.toLocaleString("ru")}`;
  }
}
function clutchSearch() {
  const c = Clutch.cols, reg = $("#cl-reg").value, grp = $("#cl-grp").value, size = $("#cl-size").value, pr = $("#cl-pr").value;
  const country = $("#cl-country").value.trim().toLowerCase(), ind = $("#cl-ind").value.trim().toLowerCase(), kw = $("#cl-kw").value.trim().toLowerCase();
  clutchHits = Clutch.index.filter(r => (!reg || r[c.region] === reg) && (!grp || r[c.group] === grp) && (!size || r[c.employees] === size) &&
    (!pr || (pr === "AB" ? ["A", "B"].includes(r[c.priority]) : r[c.priority] === pr)) && (!country || String(r[c.country]).toLowerCase().includes(country)) &&
    (!ind || String(r[c.topIndustry]).toLowerCase().includes(ind)) && (!kw || (r[c.name] + " " + r[c.mainService] + " " + r[c.site]).toLowerCase().includes(kw)));
  const rank = {A: 0, B: 1, C: 2, "": 3}; clutchHits.sort((a, b) => rank[a[c.priority]] - rank[b[c.priority]]);
  picked.clear(); clShown = 300; renderClutch();
}
function renderClutch() {
  const c = Clutch.cols;
  $("#cl-prog").textContent = `Found ${clutchHits.length.toLocaleString("ru")}, showing ${Math.min(clShown, clutchHits.length).toLocaleString("ru")}. Selected: ${picked.size}`;
  $("#cl-out").innerHTML = clutchHits.length ? `<div class="scroll"><table class="cltab"><thead><tr><th></th><th>Pr.</th><th>Company</th><th>Country</th><th>Headcount</th><th>Main service</th><th>Industry</th><th>Rate</th></tr></thead><tbody>${clutchHits.slice(0, clShown).map((r, i) =>
    `<tr><td><input type="checkbox" data-pick="${i}" ${picked.has(i) ? "checked" : ""} aria-label="Select"></td><td><b>${esc(r[c.priority] || "—")}</b></td><td><button class="lnk" data-card-clutch="${i}">${esc(r[c.name])}</button><div class="m">${esc(r[c.site])}</div></td><td>${esc(r[c.country])}</td><td class="nw">${esc(r[c.employees])}</td><td>${esc(r[c.mainService])}</td><td>${esc(r[c.topIndustry])}</td><td class="nw">${esc(r[c.rate])}</td></tr>`).join("")}</tbody></table></div>${clutchHits.length > clShown ? `<button class="btn" id="cl-more">Show more ${Math.min(300, clutchHits.length - clShown)}</button>` : ""}` : `<div class="empty">Nothing found.</div>`;
}

/* ---------------- Wikidata (free, CORS-enabled) ---------------- */
async function wikidata(name) {
  const api = "https://www.wikidata.org/w/api.php?origin=*&format=json&";
  const s = await (await fetch(api + new URLSearchParams({action: "wbsearchentities", search: name, language: "en", type: "item", limit: "5"}))).json();
  const nn = norm(name), cands = (s.search || []).filter(x => !/(disambiguation|family name|given name|film|album|song)/i.test(x.description || "") && (norm(x.label) === nn || norm(x.match?.text) === nn));
  if (!cands.length) return null;
  const ids = cands.map(x => x.id).join("|");
  const e = await (await fetch(api + new URLSearchParams({action: "wbgetentities", ids, props: "claims|labels|descriptions|sitelinks", languages: "en|ru"}))).json();
  const ORG = ["Q4830453","Q783794","Q891723","Q6881511","Q1058914","Q43229","Q167037","Q2659904","Q210167","Q18388277","Q1137109","Q15711870","Q658255","Q2085381","Q1589009","Q31855","Q163740","Q15911314","Q13235160","Q1664720","Q206361","Q18127","Q161726","Q1785733","Q22687","Q19644607","Q17377208","Q1331793","Q4287745","Q10689397"];
  const isOrg = en => (en.claims?.P31 || []).some(c => ORG.includes(c.mainsnak?.datavalue?.value?.id)) || en.claims?.P1128;
  const ent = cands.map(c => e.entities[c.id]).find(isOrg);
  if (!ent) return null;
  const val = p => ent.claims?.[p]?.map(c => c.mainsnak?.datavalue?.value).filter(Boolean) || [];
  const PEOPLE = [["P169", "CEO"], ["P1037", "Director"], ["P488", "Board chair"], ["P112", "Founder"]];
  const pids = PEOPLE.flatMap(([p]) => val(p).map(v => v.id)).filter(Boolean);
  const ids2 = [...val("P159"), ...val("P17"), ...val("P452"), ...pids].map(v => v.id || v).filter(Boolean);
  let labels = {}, labelsEn = {};
  if (ids2.length) { const l = await (await fetch(api + new URLSearchParams({action: "wbgetentities", ids: [...new Set(ids2)].slice(0, 40).join("|"), props: "labels", languages: "en|uk"}))).json();
    for (const [k, v] of Object.entries(l.entities || {})) { labels[k] = v.labels?.en?.value || v.labels?.uk?.value || k; labelsEn[k] = v.labels?.en?.value || labels[k]; } }
  const emp = val("P1128").map(v => +v.amount).filter(Boolean);
  return {id: ent.id, label: ent.labels?.en?.value, desc: ent.descriptions?.en?.value || "",
    site: (val("P856")[0] || ""), employees: emp.length ? Math.max(...emp) : "", hq: val("P159").map(v => labels[v.id]).filter(Boolean).join(", "),
    country: val("P17").map(v => labels[v.id]).filter(Boolean).join(", "), founded: (val("P571")[0]?.time || "").slice(1, 5),
    industry: val("P452").map(v => labels[v.id]).filter(Boolean).slice(0, 4).join(", "),
    wiki: ent.sitelinks?.enwiki ? "https://en.wikipedia.org/wiki/" + encodeURIComponent(ent.sitelinks.enwiki.title.replace(/ /g, "_")) : "",
    url: "https://www.wikidata.org/wiki/" + ent.id,
    people: PEOPLE.flatMap(([p, role]) => val(p).map(v => labelsEn[v.id] && labelsEn[v.id] !== v.id ? {name: labelsEn[v.id], role, src: "Wikidata", url: "https://www.wikidata.org/wiki/" + v.id} : null)).filter(Boolean)};
}
async function gleif(name) {
  try {
    const j = await (await fetch("https://api.gleif.org/api/v1/lei-records?" + new URLSearchParams({"filter[fulltext]": name, "page[size]": "3"}))).json();
    const n = norm(name), rec = (j.data || []).find(r => norm(r.attributes?.entity?.legalName?.name) === n || (r.attributes?.entity?.otherNames || []).some(o => norm(o.name) === n));
    if (!rec) return null;
    const e = rec.attributes.entity, a = e.headquartersAddress || e.legalAddress || {};
    return {legal: e.legalName?.name, lei: rec.attributes.lei, status: e.status, form: e.legalForm?.other || "",
      address: [...(a.addressLines || []), a.city, a.postalCode, a.country].filter(Boolean).join(", "), url: "https://search.gleif.org/#/record/" + rec.attributes.lei};
  } catch (e) { return null; }
}
/* Company domain from Clearbit's public autocomplete: only an exact name match with a single domain counts. */
async function clearbit(name) {
  try {
    const n = norm(name); if (n.length < 3) return null;
    const j = await (await fetch("https://autocomplete.clearbit.com/v1/companies/suggest?" + new URLSearchParams({query: n}))).json();
    const plain = x => String(x || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
    let hits = (j || []).filter(x => x.domain && norm(x.name) === n);
    if (new Set(hits.map(x => x.domain.toLowerCase())).size > 1) hits = hits.filter(x => plain(x.name) === n);
    const doms = [...new Set(hits.map(x => x.domain.toLowerCase()))];
    return doms.length === 1 ? {domain: doms[0], name: hits[0].name} : null;
  } catch (e) { return null; }
}
const bare = d => String(d || "").toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, "").split("/")[0];
async function fdaFirm(name) {
  try {
    const q = encodeURIComponent('"' + name.replace(/"/g, "") + '"');
    const j = await (await fetch(`https://api.fda.gov/device/registrationlisting.json?search=registration.name:${q}&limit=1`)).json();
    const r = j.results?.[0]?.registration; if (!r) return null;
    return {address: [r.address_line_1, r.city, r.state_code, r.zip_code, r.iso_country_code].filter(Boolean).join(", "), fei: r.fei_number || "", reg: r.registration_number || ""};
  } catch (e) { return null; }
}

/* ---------------- company card ---------------- */
const US = /США|Сполучені Штати|United States|USA|Соединённые Штаты/i;
/* All signals for a company. A signal that only partly matches the name, or whose country contradicts
   the company's, is kept but marked review: it is shown greyed with the reason and does not count in the score. */
const signalsFor = name => {
  const out = [], C = window.SRcheck || {};
  const push = (x, matched, l) => { const m = sameCo(name, matched); if (!m) return;
    out.push(Object.assign(x, {review: m === "partial" ? `Name matches only partly: “${matched}»` : "", _src: l && l.source})); };
  for (const l of window.SR.leads) if (!l.news) push({label: window.SR.SIG[l.signal] || l.signal, signal: l.signal, date: l.date, seen: l.firstSeen || l.date, text: l.detail, why: l.angle, url: l.url, src: l.source === "research" ? "Claude research" : sourceName(l.source), score: l.score, seg: l.seg, icp: l.icp, country: l.country, size: l.size, people: l.people}, l.company, l);
  for (const l of (C.research || [])) push({label: window.SR.SIG[l.signal] || l.signal, signal: l.signal, date: l.date, seen: l.date, text: l.detail, why: l.angle, url: l.url, src: "Claude research", country: l.country, size: l.size}, l.company, l);
  for (const c of (C.serverChecks || [])) for (const r of c.companies || []) for (const x of r.signals || []) push(Object.assign({}, x, {signal: x.type, seen: (c.created || "").slice(0, 10), src: (x.src || "") + " · server check #" + c.issue}), r.name, null);
  const home = (out.find(x => !x.review && x.country) || {}).country || "";
  for (const x of out) if (!x.review) {
    if (x._src === "usaspending" && home && !US.test(home)) x.review = `The contract recipient is registered in the US, but the company is in ${home}. Check whether it has a US legal entity`;
    else if (x.country && home && x.country !== home) x.review = `Country in the signal: ${x.country}, at the company: ${home}`;
  }
  const seen = new Set();
  return out.filter(x => { const k = String(x.text).toLowerCase().slice(0, 60); if (seen.has(k)) return false; seen.add(k); return true; })
    .sort((a, b) => (a.review ? 1 : 0) - (b.review ? 1 : 0) || String(b.date).localeCompare(String(a.date)));
};
const sourceName = s => ({fdic: "FDIC (bank call report)", news_co: "Company news", cpsc: "CPSC", openfda: "openFDA", cisa: "CISA", ctgov: "ClinicalTrials.gov", nih: "NIH RePORTER", sec: "SEC EDGAR", ted: "TED (EU)", news: "Google News", research: "Claude research", careers: "Careers page", nvd: "NVD (CVE)", usaspending: "USAspending.gov", pma: "openFDA PMA", clutch: "Google News (Clutch partner)"}[s] || s || "");
const field = (label, value, src, href) => value ? `<div class="fld${String(value).length > 60 ? " wide" : ""}"><div class="m">${esc(label)}</div><div>${href && safe(href) ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(value)}</a>` : esc(value)}</div><span class="srcl">${esc(src)}</span></div>` : "";
let cardName = "";
/* Everything the card knows about a company, with the source of each fact. Used by the card and by the export. */
async function gatherProfile(name, dom, top) {
  top = top || {};
  const fields = [], add = (label, value, src, href) => { if (value !== "" && value != null && !fields.some(f => f.label === label)) fields.push({label, value: String(value), src, href: href || ""}); };
  let logo = "";
  const sigs = signalsFor(name);
  const C2 = window.SRcheck || {}, nn = norm(name);
  const prof0 = [...window.SR.leads, ...(C2.research || [])].find(l => norm(l.company) === nn && (l.site || l.employees || l.hq || l.about));
  if (prof0) { add("Website", prof0.site, "Claude research", prof0.site && !/^https?:/.test(prof0.site) ? "https://" + prof0.site : prof0.site); add("Employees", prof0.employees, "Claude research");
    add("Headquarters", prof0.hq, "Claude research"); add("Founded", prof0.founded, "Claude research"); }
  if (top.country) add("Country", top.country, "Radar base");
  if (top.size) add("Size (estimate)", top.size, "Radar base");
  let desc = prof0 && prof0.about ? {text: prof0.about, src: "Claude research"} : null;
  const un = window.SRuni[norm(name)];
  if (un) { if (un.site) add("Website", bare(un.site), un.src, /^https?:/.test(un.site) ? un.site : "https://" + bare(un.site));
    add("Headquarters", un.hq, un.src); add("Country", un.country, un.src);
    if (un.assets_usd_m) add("Assets", `$${(un.assets_usd_m / 1000).toFixed(1)} bn`, un.src, un.url); }
  const spw = (window.SRprof || {})[norm(name)] || {};
  if (spw.domain) add("Website", spw.domain, spw.domain_src === "Clearbit" ? "Clearbit (exact name match)" : spw.domain_src === "Wikidata" ? "Wikidata" : "Radar base", "https://" + spw.domain);
  if (spw.linkedin) add("LinkedIn", spw.linkedin.replace(/^https:\/\/(www\.)?/, ""), "company website", spw.linkedin);
  if (!desc && spw.site_desc) desc = {text: spw.site_desc, src: "company website"};
  const known = fields.find(f => f.label === "Website");
  const cb = dom || known ? null : await clearbit(name);
  const site = bare(dom || (known && (known.href || known.value)) || (cb && cb.domain));
  if (cb) add("Website", cb.domain, "Clearbit (exact name match)", "https://" + cb.domain);
  let cl = Clutch.find(name, site), clNote = "Clutch";
  if (cl) { const cs = bare(cl[Clutch.cols.site]);
    if (site && cs && cs !== site) cl = null;          // a different company with the same name
    else if (!site || !cs) clNote = "Clutch (name match only — verify)"; }
  if (cl) {
    try { const d = await Clutch.detail(cl); if (d) {
      add("Website", d.site, clNote, "https://" + d.site); add("Headcount", d.employees, clNote); add("Office", [d.city, d.country].filter(Boolean).join(", "), clNote);
      add("Offices", d.offices, clNote); add("Rate", d.rate, clNote); add("Min. project", d.minProject, clNote); add("Main service", d.mainService, clNote);
      add("Industries", d.industries, clNote); add("Clients", [d.small && `small ${d.small}%`, d.mid && `mid ${d.mid}%`, d.enterprise && `enterprise ${d.enterprise}%`].filter(Boolean).join(" · "), clNote);
      add("ICP_CEE priority", d.priority, "Clutch research"); add("Clutch profile", "clutch.co/profile/" + d.clutch, clNote, "https://clutch.co/profile/" + d.clutch);
      desc = (d.tagline || d.description) ? {text: [d.tagline, d.description].filter(Boolean).join("\n"), src: clNote} : desc;
    } } catch (e) {}
  }
  const sp = (window.SRprof || {})[nn];
  let [wd, fda, lei] = await Promise.all([sp && sp.found && sp.people ? Promise.resolve({site: sp.site, employees: sp.employees, hq: sp.hq, country: sp.country, founded: sp.founded, industry: sp.industry, desc: sp.about, id: (sp.wikidata || "").split("/").pop(), url: sp.wikidata, wiki: "", people: sp.people || []}) : wikidata(name).catch(() => null), (top.seg === "healthtech" || sigs.some(s => /FDA|510/.test(s.label))) ? fdaFirm(name) : null, gleif(name)]);
  if (wd) {  // a namesake in another country or with another website is a different company
    const knownSite = bare((fields.find(f => f.label === "Website") || {}).href || (fields.find(f => f.label === "Website") || {}).value || "");
    const knownCountry = (fields.find(f => f.label === "Country") || {}).value || top.country || "";
    const sameCountry = (a, b) => { const x = String(a).toLowerCase(), y = String(b).toLowerCase(); return !x || !y || x.includes(y) || y.includes(x) || (US.test(a) && US.test(b)); };
    const root = d => d.split(".").slice(-2).join(".");
    if ((knownSite && wd.site && root(bare(wd.site)) !== root(knownSite)) || (knownCountry && wd.country && !sameCountry(knownCountry, wd.country))) wd = null;
  }
  if (wd) {
    if (wd.site) add("Website", wd.site.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, ""), "Wikidata", wd.site);
    add("Employees", wd.employees ? Number(wd.employees).toLocaleString("ru") : "", "Wikidata"); add("Headquarters", wd.hq, "Wikidata");
    add("Country", top.country ? "" : wd.country, "Wikidata"); add("Founded", wd.founded, "Wikidata"); add("Industry", wd.industry, "Wikidata");
    add("Wikipedia", wd.wiki ? "article" : "", "Wikipedia", wd.wiki); add("Wikidata record", wd.id, "Wikidata", wd.url);
    if (!desc && wd.desc) desc = {text: wd.desc, src: "Wikidata"};
    if (wd.site) logo = wd.site.replace(/^https?:\/\/(www\.)?/, "").split("/")[0];
  }
  if (fda) { add("FDA registration address", fda.address, "openFDA"); add("FDA registration", fda.reg, "openFDA"); }
  if (lei) { add("Legal name", lei.legal, "GLEIF (LEI register)", lei.url); add("Legal address / HQ", lei.address, "GLEIF (LEI register)"); add("Entity status", lei.status === "ACTIVE" ? "active" : lei.status, "GLEIF (LEI register)"); }
  const people = [], seenP = new Set();
  for (const l of [...window.SR.leads, ...((window.SRcheck || {}).research || [])]) if (sameCo(l.company, name) === "exact") for (const p of (l.people || [])) if (p && p.name) people.push(Object.assign({}, p, {role: p.role || p.title || "", src: p.src || (l.source === "research" ? "Claude research" : "source"), why: p.why || ""}));
  if (wd && wd.people) people.push(...wd.people);
  const uniq = people.filter(p => { const k = norm(p.name); if (!k || seenP.has(k)) return false; seenP.add(k); return true; });
  return {fields, desc, logo, people: uniq, linkedin: spw.linkedin || ""};
}
/* Site, LinkedIn and Sales Navigator for every company: the real page when known, a precise search otherwise. */
const LI = {
  company: n => "https://www.linkedin.com/search/results/companies/?keywords=" + encodeURIComponent(n),
  people: q => "https://www.linkedin.com/search/results/people/?keywords=" + encodeURIComponent(q),
  snCompany: n => "https://www.linkedin.com/sales/search/company?query=" + encodeURIComponent(`(keywords:${String(n).replace(/[(),:"]/g, " ")})`),
  snPeople: q => "https://www.linkedin.com/sales/search/people?query=" + encodeURIComponent(`(keywords:${String(q).replace(/[(),:"]/g, " ")})`),
};
const plainCo = n => String(n || "").replace(/[,.]?\s+(inc|incorporated|llc|l\.l\.c|ltd|limited|corp|corporation|co|gmbh|ag|sa|s\.a|sas|srl|spa|bv|b\.v|nv|plc|oy|ab|as|a\/s|kft|lp|l\.p|llp|n\.a)\.?$/i, "").trim();
window.SRli = LI; window.SRplainCo = plainCo;
function companyLinks(name, P) {
  const n = plainCo(name), site = (P.fields.find(f => f.label === "Website") || {});
  const href = site.href || (site.value ? "https://" + bare(site.value) : "");
  const a = (u, t, cls) => `<a class="cl${cls ? " " + cls : ""}" href="${esc(u)}" target="_blank" rel="noopener">${t}</a>`;
  return [href ? a(href, "Website ↗") : a("https://www.google.com/search?q=" + encodeURIComponent(`"${n}" official site`), "Find website ↗", "ghost"),
    P.linkedin ? a(P.linkedin, "Company LinkedIn ↗") : a(LI.company(n), "LinkedIn: find company ↗", "ghost"),
    a(LI.people(n), "Company people on LinkedIn ↗"),
    a(LI.snCompany(n), "Sales Navigator: account ↗"),
    a(LI.snPeople(n), "Sales Navigator: people ↗")].join("");
}
async function openCard(name, site) {
  cardName = name;
  const dlg = $("#card"); dlg.hidden = false; document.body.style.overflow = "hidden";
  const sigs = signalsFor(name), ok = sigs.filter(s => !s.review), top = [...ok].sort((a, b) => (+b.score || 0) - (+a.score || 0)).find(s => s.seg) || ok.find(s => s.seg) || {};
  const dom = String(site || "").replace(/^https?:\/\//, "").replace(/^www\./, "").split("/")[0];
  $("#card-body").innerHTML = `<div class="ch"><div class="logo">${dom ? `<img alt="" src="https://icons.duckduckgo.com/ip3/${esc(dom)}.ico" onerror="this.remove()">` : ""}<span>${esc((name || "?").slice(0, 1))}</span></div>
    <div><h3>${esc(name)}</h3><div class="m" id="card-sub">${top.seg ? esc(window.SR.SEGS[top.seg]?.n || "") + " · " + esc(top.icp || "") : ""}</div></div></div>
    <div class="clinks" id="card-links"></div>
    <h4>Company profile</h4><div class="fgrid" id="card-prof"><div class="m">Gathering data: radar base, Clutch, Wikidata, openFDA…</div></div>
    <div id="card-desc"></div>
    <h4>Signals <span class="m">(${ok.length}${sigs.length > ok.length ? ` + ${sigs.length - ok.length} to verify` : ""})</span></h4><div id="card-sigs">${sigList(sigs)}</div>

    ${top.why ? `<h4>Approach angle</h4><p class="why">${esc(top.why)}</p>` : ""}
    <div class="frm" style="margin-top:16px"><button class="btn p" id="card-check">Check signals now</button><button class="btn" id="card-srv">News on server</button><button class="btn" id="card-deep">Deep research by Claude</button></div>`;
  if (window.SRX) try { window.SRX.enhance(name, sigs, top); } catch (e) {}
  const P = await gatherProfile(name, dom, top);
  if (P.logo && !dom) $(".logo").insertAdjacentHTML("afterbegin", `<img alt="" src="https://icons.duckduckgo.com/ip3/${esc(P.logo)}.ico" onerror="this.remove()">`);
  if (window.SRX && window.SRX.people) try { window.SRX.people(name, P.people, P.fields); } catch (e) {}
  if (cardName === name) $("#card-links").innerHTML = companyLinks(name, P);
  const prof = P.fields.map(f => field(f.label, f.value, f.src, f.href));
  const desc = P.desc ? `<p class="desc">${esc(P.desc.text).replace(/\n/g, "<br>")} <span class="srcl">${esc(P.desc.src)}</span></p>` : "";
  if (cardName !== name) return;
  $("#card-prof").innerHTML = prof.join("") || `<div class="m">No open data about this company. Use “Deep research by Claude” to build the profile by hand.</div>`;
  $("#card-desc").innerHTML = desc;
}
const sigList = s => s.length ? `<ul class="sl">${s.map(x => `<li${x.review ? ` class="rev"` : ""}>${x.review ? `<div class="revn">Not counted in the score: ${esc(x.review)}</div>` : ""}<b>${esc(x.label)}</b> <span class="m">· ${esc(x.date)} · source: ${esc(x.src)}</span><br>${esc(x.text)}${x.why ? `<div class="why">${esc(x.why)}</div>` : ""}${safe(x.url) ? ` <a class="m" href="${esc(x.url)}" target="_blank" rel="noopener">open ↗</a>` : ""}</li>`).join("")}</ul>` : `<p class="none">No signals yet. Press “Check signals now”.</p>`;
function closeCard() { $("#card").hidden = true; document.body.style.overflow = ""; cardName = ""; }

/* ---------------- events ---------------- */
document.addEventListener("click", async e => {
  if (e.target.id === "cl-more") { clShown += 300; renderClutch(); return; }
  const t = e.target.closest("[data-card],[data-card-clutch],[data-pick],#card-close,#card-check,#card-srv,#card-deep,#cl-go,#cl-check,#cl-srv,#cl-unlock,#cl-lockbtn");
  if (!t) { if (e.target.id === "card") closeCard(); return; }
  if (t.dataset.card !== undefined) { e.preventDefault(); openCard(t.dataset.card, t.dataset.site || ""); }
  else if (t.dataset.cardClutch !== undefined) { const r = clutchHits[+t.dataset.cardClutch]; openCard(r[Clutch.cols.name], r[Clutch.cols.site]); }
  else if (t.dataset.pick !== undefined) { const i = +t.dataset.pick; t.checked ? picked.add(i) : picked.delete(i); $("#cl-prog").textContent = $("#cl-prog").textContent.replace(/Selected: \d+/, "Selected: " + picked.size); }
  else if (t.id === "card-close") closeCard();
  else if (t.id === "card-check") { t.disabled = true; t.textContent = "Searching…"; const r = await window.SRcheck.checkOne(cardName, 180, {fda: true, ct: true, news: true});
    const merged = signalsFor(cardName).concat(r.signals.map(x => Object.assign({}, x, {label: x.label, src: x.src}))); const seen = new Set();
    const uniq = merged.filter(x => { const k = String(x.text).toLowerCase().slice(0, 60); if (seen.has(k)) return false; seen.add(k); return true; }).sort((a, b) => String(b.date).localeCompare(String(a.date)));
    $("#card-sigs").innerHTML = sigList(uniq) + (r.errs.length ? `<p class="m bad">Unavailable: ${esc(r.errs.join("; "))}</p>` : ""); t.textContent = "Done"; }
  else if (t.id === "card-srv") window.open(window.SRcheck.serverLink([cardName]), "_blank", "noopener");
  else if (t.id === "card-deep") window.open(window.SRcheck.deepLink([cardName]), "_blank", "noopener");
  else if (t.id === "cl-unlock") Clutch.unlock($("#cl-pass").value.trim());
  else if (t.id === "cl-lockbtn") Clutch.lock();
  else if (t.id === "cl-go") clutchSearch();
  else if (t.id === "cl-check" || t.id === "cl-srv") {
    const list = (picked.size ? [...picked] : clutchHits.slice(0, t.id === "cl-srv" ? 150 : 1000).map((_, i) => i)).map(i => clutchHits[i][Clutch.cols.name]);
    if (!list.length) return;
    if (t.id === "cl-srv") window.open(window.SRcheck.serverLink(list), "_blank", "noopener");
    else { document.querySelector('.mtab[data-m="check"]').click(); window.SRcheck.runCheck(list); $("#tool").scrollIntoView(); }
  }
});
document.addEventListener("keydown", e => { if (e.key === "Escape" && !$("#card").hidden) closeCard(); });
document.addEventListener("submit", e => { if (e.target.id === "cl-form") { e.preventDefault(); clutchSearch(); } if (e.target.id === "cl-lockform") { e.preventDefault(); Clutch.unlock($("#cl-pass").value.trim()); } });
(async () => { let p = ""; try { p = localStorage.getItem(LS) || ""; } catch (e) {} uiClutch(); if (p) Clutch.unlock(p, false); })();
}
