/* Signal Radar: watchlist with "new since last visit", score breakdown, who to contact, notes, share links. */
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
const ls = {get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch (e) { return d; } }, set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }};

/* last visit: the previous visit date stays fixed for this session */
const prevVisit = ls.get("sr-lastvisit", null);
setTimeout(() => ls.set("sr-lastvisit", new Date().toISOString().slice(0, 10)), 4000);

/* ---------- watchlist ---------- */
let watch = ls.get("sr-watch", {});
const SRW = window.SRW = {
  has: n => !!watch[norm(n)],
  toggle(n) { const k = norm(n); if (watch[k]) delete watch[k]; else watch[k] = {name: n, added: new Date().toISOString().slice(0, 10)}; ls.set("sr-watch", watch); refresh(); },
};
function signalsOf(name) {
  // the card's matcher: exact or partial name, with partial / contradicting signals marked review
  return window.SRcard && window.SRcard.signals ? window.SRcard.signals(name) : [];
}
const isNew = s => prevVisit && String(s.seen || s.date) > prevVisit;
function renderWatch() {
  const el = $("#watch-list"); if (!el) return;
  const items = Object.values(watch);
  let totalNew = 0;
  if (window.SR && prevVisit) for (const l of window.SR.leads) if (!l.news && String(l.firstSeen || "") > prevVisit) totalNew++;
  const sub = document.querySelector("#watch .sub");
  if (sub) sub.textContent = prevVisit ? `Since your last visit (${prevVisit}) the base gained ${totalNew} new signals. The companies you watch are below.` : "Press “Watch” on any lead or card: the company appears here, and new signals are marked “new”.";
  if (!items.length) { el.innerHTML = `<div class="wempty">You are not watching anyone yet. Add a company with “Watch” in the lead list or in a company card.</div>`; return; }
  el.innerHTML = items.map(w => {
    const s = signalsOf(w.name), nw = s.filter(isNew).length, last = s[0];
    const seg = s.find(x => x.seg), S = seg && window.SR.SEGS[seg.seg];
    return `<div class="wcard"><div class="top"><div><button class="lnk" data-card="${esc(w.name)}">${esc(w.name)}</button>${nw ? `<span class="new">${nw} new</span>` : ""}<div class="m">${S ? `<span class="pill" style="--c:${S.c}">${esc(S.n)}</span>` : ""}${s.length} signal(s)</div></div></div>
      <div class="last">${last ? `<b>${esc(last.label)}</b> · ${esc(last.date)}<br>${esc(String(last.text).slice(0, 140))}` : "No signals yet. Press “Check”."}</div>
      <div class="foot"><button class="btn sm" data-card="${esc(w.name)}">Card</button><button class="btn sm" data-wcheck="${esc(w.name)}">Check</button><button class="btn sm" data-watch="${esc(w.name)}">Unwatch</button></div></div>`;
  }).join("");
}
function refresh() {
  renderWatch();
  if (window.SR && window.SR.rerender) window.SR.rerender();
  document.querySelectorAll('#card [data-watch]').forEach(b => { const on = SRW.has(b.dataset.watch); b.setAttribute("aria-pressed", on); b.textContent = on ? "Watching" : "Watch"; });
}

/* ---------- card enhancements ---------- */
/* Who to write to, chosen by the strongest signal rather than by segment.
   roles: what to look for; why: the reason this person owns the problem now; re: matches job titles of known people. */
const WHO = {
  fda_recall: {roles: ["VP Quality / Regulatory Affairs", "Head of Software Engineering"], why: "Software recall: quality and regulatory run the CAPA and resubmission, the software team makes the fix.", re: /quality|regulat|software|engineering|r&d|cto|chief tech/i},
  warning: {roles: ["VP Quality / Regulatory Affairs", "Head of Software Engineering"], why: "Regulator warning: quality and regulatory respond, engineering fixes.", re: /quality|regulat|software|engineering|cto/i},
  fda_pma: {roles: ["Director of R&D", "Head of Software"], why: "Software changes in a class III device: verification and documentation fall on R&D and software.", re: /r&d|research|software|engineering|cto|chief tech/i},
  fda_510k: {roles: ["VP Engineering", "Head of Product"], why: "After clearance: product scaling, app, integrations — decided by engineering and product.", re: /engineering|product|cto|chief tech|r&d/i},
  cyber: {roles: ["Product Security Officer / CISO", "VP Engineering"], why: "Public vulnerability: patch, SBOM and vulnerability handling belong to product security.", re: /security|ciso|engineering|cto|chief tech/i},
  breach: {roles: ["CISO", "CTO"], why: "Breach: security and the CTO run the investigation and hardening.", re: /security|ciso|cto|chief tech/i},
  funding: {roles: ["CTO / VP Engineering", "CEO (under 50 people)"], why: "Fresh money: the technical leader decides hiring and the 12–18-month roadmap; in small companies, the CEO.", re: /cto|chief tech|engineering|ceo|chief exec|founder|president/i},
  grant: {roles: ["CEO / founder", "CSO / Principal Investigator"], why: "SBIR grant: the founder or principal investigator commissions the development.", re: /ceo|chief exec|founder|president|scien|cso|research/i},
  trial: {roles: ["Head of Clinical Data", "VP Clinical Operations"], why: "New study: clinical data capture and processing — the data team and clinical operations.", re: /clinical|data|medical|cso|scien/i},
  tender_win: {roles: ["Head of Delivery / Project Director", "COO"], why: "The contract is won and must be delivered on time: the delivery lead is staffing it.", re: /deliver|project|program|operat|coo|ceo|president/i},
  award: {roles: ["Head of Delivery / Program Manager", "COO"], why: "Large contract: the delivery lead or COO staffs the work.", re: /deliver|program|project|operat|coo|ceo|president/i},
  platform: {roles: ["CTO / CIO", "Head of Platform"], why: "Platform migration: architecture and budget sit with the CTO or CIO.", re: /cto|cio|chief tech|chief info|platform|architect|engineering/i},
  sunset: {roles: ["CTO / CIO", "Head of Platform"], why: "The vendor is sunsetting the platform: the CTO or CIO runs the migration against the deadline.", re: /cto|cio|chief tech|chief info|platform|engineering/i},
  leadership: {roles: ["The new leader named in the signal"], why: "A new CTO or CIO reviews vendors and teams in the first 90 days: write to them.", re: /cto|cio|chief|vp|head/i},
  ma: {roles: ["CTO", "Head of Integration / PMO"], why: "After the deal, systems and products must be integrated: the CTO and the integration office.", re: /cto|chief tech|integrat|engineering|coo|ceo/i},
  hiring: {roles: ["VP Engineering / Engineering Manager", "Head of Talent"], why: "More openings than they can fill: outstaffing fills them faster.", re: /engineering|cto|chief tech|talent|people|hr/i},
  layoffs: {roles: ["CTO", "VP Engineering"], why: "Headcount was cut but the roadmap stayed: a flexible team instead of hiring.", re: /cto|chief tech|engineering/i},
  product: {roles: ["Head of Product", "VP Engineering"], why: "Product launch: follow-up work and scaling — product and engineering.", re: /product|engineering|cto|chief tech/i},
  ai_launch: {roles: ["Head of AI / Data", "CTO"], why: "AI initiative: it needs data and ML engineers.", re: /ai|data|machine|cto|chief tech/i},
  regulation: {roles: ["Head of Compliance", "CTO"], why: "Regulatory deadline: compliance sets the requirements, the technical team implements.", re: /complian|regulat|risk|cto|chief tech/i},
  expansion: {roles: ["COO", "VP Engineering"], why: "Expansion: new lines and sites need automation and integrations.", re: /coo|operat|engineering|cto/i},
  office: {roles: ["COO", "VP Engineering"], why: "New office or hub: the team is growing; some roles can be filled with outstaffing.", re: /coo|operat|engineering|cto/i},
  market_entry: {roles: ["COO", "Head of Product"], why: "New market entry: localisation and integrations for new requirements.", re: /coo|operat|product|cto/i},
  partner: {roles: ["CEO", "Head of Delivery / Partnerships"], why: "The partner is growing faster than headcount: a white-label team or outstaffing.", re: /ceo|chief exec|founder|deliver|partner|president/i},
  outage: {roles: ["CTO", "VP Engineering / SRE"], why: "Service outage: reliability and refactoring — the CTO and engineering.", re: /cto|chief tech|engineering|reliab|sre/i},
  ipo: {roles: ["CTO", "CFO"], why: "IPO: reporting and system scale requirements.", re: /cto|cfo|chief tech|chief fin/i},
};
Object.assign(WHO, {
  loan_growth: {roles: ["Chief Risk Officer", "CFO / CEO"], why: "Loans are growing faster than any downturn has tested them: portfolio risk forecasting sits with the CRO, the budget with the CFO or CEO.", re: /risk|cro|cfo|financ|ceo|chief exec|president/i},
  credit_risk: {roles: ["Chief Risk Officer / Head of Credit Risk", "CEO"], why: "Bad loans are rising: early warning for the CRO and the board.", re: /risk|credit|cro|ceo|chief exec|president/i},
  recall: {roles: ["VP Engineering / Head of Hardware", "Head of Quality"], why: "Electronics recall: engineering finds the cause (firmware, power), quality owns the process.", re: /engineering|hardware|firmware|quality|cto|chief tech/i},
});
const WHO_DEF = {roles: ["CTO", "VP Engineering"], why: "Technical decisions and vendor choice sit with the CTO or VP Engineering.", re: /cto|chief tech|engineering|ceo/i};
const gsearch = q => "https://www.google.com/search?q=" + encodeURIComponent(q);
const plainName = n => String(n || "").replace(/[,.]?\s+(inc|incorporated|llc|l\.l\.c|ltd|limited|corp|corporation|co|gmbh|ag|sa|s\.a|sas|srl|s\.r\.l|spa|s\.p\.a|bv|b\.v|nv|plc|oy|ab|as|a\/s|kft|d\.o\.o|s\.r\.o|sp\. z o\.o|sp z o\.o|l\.p|lp|llp)\.?$/i, "").replace(/[,.]?\s+(inc|llc|ltd|corp)\.?$/i, "").trim();
const GENERIC = /\s+(global|group|holdings?|systems|solutions|software|technologies|technology|tech|labs?|health|healthcare|medical|capital|partners|digital|consulting|services|international|worldwide|ai)$/i;
const coVariants = n => { const a = plainName(n), b = a.replace(GENERIC, "").trim(); return b && b !== a && b.length >= 3 ? `("${a}" OR "${b}")` : `"${a}"`; };
const TITLE_SYN = [[/^CTO\b|Chief Technology/i, '"Chief Technology Officer" OR CTO'], [/VP Engineering|Head of Engineering|Engineering Manager/i, '"VP Engineering" OR "Vice President of Engineering" OR "Head of Engineering" OR "Director of Engineering"'],
  [/^CEO\b|засновник|founder/i, 'CEO OR "Chief Executive Officer" OR Founder OR "Co-founder"'], [/CIO/i, 'CIO OR "Chief Information Officer" OR CTO'], [/CISO|Product Security/i, 'CISO OR "Chief Information Security Officer" OR "Product Security" OR "Head of Security"'],
  [/Quality|Regulatory/i, '"VP Quality" OR "Head of Quality" OR "Regulatory Affairs" OR "VP Regulatory"'], [/Head of Software/i, '"Head of Software" OR "Director of Software" OR "Software Engineering Manager"'],
  [/R&D/i, '"Director of R&D" OR "VP R&D" OR "Head of R&D"'], [/Delivery|Project Director|Program/i, '"Head of Delivery" OR "Delivery Director" OR "Program Manager" OR "Project Director"'],
  [/COO/i, 'COO OR "Chief Operating Officer"'], [/Product/i, '"Head of Product" OR "VP Product" OR "Chief Product Officer"'], [/Platform/i, '"Head of Platform" OR "Platform Engineering"'],
  [/Talent/i, '"Head of Talent" OR "Talent Acquisition"'], [/Clinical/i, '"Clinical Data" OR "Clinical Operations"'], [/Compliance/i, '"Head of Compliance" OR "Chief Compliance Officer"'],
  [/AI|Data/i, '"Head of AI" OR "Head of Data" OR "Chief Data Officer"'], [/Integration|PMO/i, '"Integration" OR PMO'], [/Partnership/i, '"Head of Partnerships" OR "Partnerships"'], [/CFO/i, 'CFO OR "Chief Financial Officer"'], [/SRE/i, 'SRE OR "Site Reliability"']];
const roleQuery = r => r.split(/\s*\/\s*/).map(x => (TITLE_SYN.find(([re]) => re.test(x)) || [0, `"${x.replace(/\s*\(.*\)$/, "")}"`])[1]).join(" OR ");
const INTRO = /^(director|board|non-executive|голова ради|chair)/i;
function whoFor(s) { const top = [...s.filter(x => !x.review)].sort((a, b) => (+b.score || 0) - (+a.score || 0))[0] || {}; return Object.assign({sig: top.label || ""}, WHO[top.signal] || WHO_DEF); }
function peopleHtml(name, people, w) {
  if (!people || !people.length) return `<p class="m">No named people in these roles in open sources (SEC, Wikidata, Claude research). The searches below look for these roles at this company.</p>`;
  const kind = p => INTRO.test(p.role) && !/executive|officer|ceo|cto|president/i.test(p.role) ? "intro" : w.re.test(p.role) ? "fit" : "";
  const rank = {fit: 2, "": 1, intro: 0}, sorted = [...people].sort((a, b) => rank[kind(b)] - rank[kind(a)]);
  return `<div class="ppl">${sorted.slice(0, 8).map(p => `<div class="pp ${kind(p)}"><b>${esc(p.name)}</b><span>${esc(p.role)}${p.why ? " · " + esc(p.why) : ""}${kind(p) === "fit" ? " · the right contact for this signal" : kind(p) === "intro" ? " · board member: can introduce, not the main contact" : ""}</span>
    <span class="m"><a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.src)} ↗</a> · <a href="${window.SRli.people(p.name + " " + plainName(name))}" target="_blank" rel="noopener">LinkedIn ↗</a> · <a href="${window.SRli.snPeople(p.name + " " + plainName(name))}" target="_blank" rel="noopener">Sales Navigator ↗</a> · <a href="${gsearch(`site:linkedin.com/in "${p.name}" ${coVariants(name)}`)}" target="_blank" rel="noopener">Google ↗</a></span></div>`).join("")}</div>`;
}
function people(name, ppl) {
  const el = $("#who-people"); if (!el || el.dataset.name !== name) return;
  el.innerHTML = peopleHtml(name, ppl, whoFor(signalsOf(name)));
}

const BASE = {credit_risk: 82, loan_growth: 78, recall: 78, cyber: 95, fda_recall: 92, warning: 90, breach: 88, sunset: 88, platform: 86, leadership: 84, fda_510k: 82, fda_pma: 80, funding: 80, ma: 80, tender_win: 76, award: 76, regulation: 74, product: 72, market_entry: 72, expansion: 70, office: 70, hiring: 70, layoffs: 68, partner: 66, ai_launch: 66, trial: 64, grant: 78, outage: 82, ipo: 74};
function scoreBreak(all) {
  const s = all.filter(x => !x.review), top = [...s].sort((a, b) => (+b.score || 0) - (+a.score || 0))[0]; if (!top) return "";
  const size = top.size || (s.find(x => x.size) || {}).size || "";
  const emp = (s.map(x => String(x.text).match(/(\d[\d,\s]*)\+?\s*(працівник|співробітник|employees|people|staff)/i)).find(Boolean) || [])[1];
  const age = Math.max(0, (Date.now() - Date.parse(String(top.date).slice(0, 10))) / 864e5) || 30;
  const strength = BASE[top.signal] || 60, fresh = Math.round(100 * Math.pow(.5, age / 30));
  const fit = size === "enterprise" ? 55 : size === "mid" ? 85 : size === "startup" ? 90 : 75;
  const kinds = new Set(s.map(x => x.signal)).size, stack = Math.min(100, kinds * 34);
  const row = (n, v, t) => `<span>${n}</span><i style="--w:${v}%"></i><span class="m">${t}</span>`;
  return `<h4>Why this score${top.score ? ` · ${top.score}` : ""}</h4><div class="sheet"><div class="score-break">
    ${row("Signal strength", strength, esc(top.label))}${row("Freshness", fresh, isFinite(age) ? Math.round(age) + " days ago" : "—")}
    ${row("ICP fit", fit, (size === "enterprise" ? "large corporation" : size || "size unknown") + (emp ? ` · ${emp.replace(/\s/g, "")}+ employees` : ""))}${row("Multiple signals", stack, kinds + " type(s)")}</div>
    ${all.length > s.length ? `<p class="m" style="margin:8px 0 0">Not counted: ${all.length - s.length} signal(s) to verify — see the signal list.</p>` : ""}
    <p class="m" style="margin:10px 0 0">The score is a guide: signal strength times freshness (halved every 30 days), minus for large corporations, plus for different signals at one company.</p></div>`;
}
function enhance(name, sigs, top) {
  const box = $("#card-body"); if (!box) return;
  const s = signalsOf(name), icp = (top && top.icp) || (s.find(x => x.icp) || {}).icp || "";
  const w = whoFor(s);
  const notes = ls.get("sr-notes", {}), key = norm(name);
  const html = `<div class="frm" style="margin:10px 0 0"><button class="star" data-watch="${esc(name)}" aria-pressed="${SRW.has(name)}">${SRW.has(name) ? "Watching" : "Watch"}</button><button class="btn sm" id="card-share">Copy card link</button></div>
    ${scoreBreak(s)}
    <h4>Who to contact</h4><div class="sheet who">
      <p><b>${esc(w.roles.join(" · "))}</b></p><p class="m">Why: ${esc(w.why)}${w.sig ? ` Signal: ${esc(w.sig)}.` : ""}</p>
      <div id="who-people" data-name="${esc(name)}"><p class="m">Looking for names in SEC, Wikidata and Claude research…</p></div>
      <div class="whor">${w.roles.map(r => { const t = r.split(/\s*[\/(]\s*/)[0].trim(), q = plainName(name) + " " + t;
        return `<div class="wr"><b>${esc(r)}</b><span><a href="${window.SRli.people(q)}" target="_blank" rel="noopener">LinkedIn ↗</a> · <a href="${window.SRli.snPeople(q)}" target="_blank" rel="noopener">Sales Navigator ↗</a> · <a href="${gsearch(`site:linkedin.com/in ${coVariants(name)} (${roleQuery(r)})`)}" target="_blank" rel="noopener">Google ↗</a></span></div>`; }).join("")}</div>
      <div class="roles">
      <a href="#" data-who-research="${esc(name)}">Ask Claude to find people ↗</a></div></div>
    <h4>Notes</h4><textarea id="card-notes" placeholder="What is known, who you spoke to, next step…" aria-label="Notes">${esc(notes[key] || "")}</textarea><p class="m">Notes are kept in this browser.</p>`;
  const anchor = box.querySelector(".ch");
  if (anchor) anchor.insertAdjacentHTML("afterend", `<div id="card-extra-top"></div>`);
  $("#card-extra-top").innerHTML = html.split("<h4>Why")[0];
  box.insertAdjacentHTML("beforeend", `<div id="card-extra">${"<h4>Why" + html.split("<h4>Why")[1]}</div>`);
  const ta = $("#card-notes"); let t;
  ta.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => { const n = ls.get("sr-notes", {}); n[key] = ta.value; ls.set("sr-notes", n); }, 400); });
  try { history.replaceState(null, "", "#company=" + encodeURIComponent(name)); } catch (e) {}
}
window.SRX = {enhance, people, whoFor};

/* ---------- events ---------- */
document.addEventListener("click", e => {
  const w = e.target.closest("[data-watch]"); if (w) { e.preventDefault(); SRW.toggle(w.dataset.watch); return; }
  const c = e.target.closest("[data-wcheck]"); if (c) { document.querySelector('.mtab[data-m="check"]').click(); window.SRcheck.runCheck([c.dataset.wcheck]); $("#tool").scrollIntoView(); return; }
  const wr = e.target.closest("[data-who-research]");
  if (wr) { e.preventDefault(); const n = wr.dataset.whoResearch, w = whoFor(signalsOf(n));
    const body = `Find who to contact at ${n}.\n\nSignal: ${w.sig}. Roles needed: ${w.roles.join(", ")}.\nFor each person: name, title, the source (company website, press release, register, news) and a link. Only people who work there now; no personal contact details (e-mail, phone).`;
    window.open("https://github.com/marusyyyyaaaa/signal-radar/issues/new?" + new URLSearchParams({title: "Research: " + n + " — who to contact", body, labels: "research"}), "_blank", "noopener"); return; }
  if (e.target.id === "card-share") { const u = location.origin + location.pathname + location.hash; navigator.clipboard.writeText(u).then(() => e.target.textContent = "Link copied", () => e.target.textContent = u); }
  if (e.target.id === "card-close" || e.target.id === "card") { try { history.replaceState(null, "", location.pathname); } catch (er) {} }
});
/* open a shared card: #company=Name */
(function openShared(tries = 0) {
  const m = location.hash.match(/^#company=(.+)$/); if (!m) return;
  if (!window.SR || !window.SR.leads.length) { if (tries < 40) setTimeout(() => openShared(tries + 1), 250); return; }
  const b = document.createElement("button"); b.dataset.card = decodeURIComponent(m[1]); b.hidden = true; document.body.appendChild(b); b.click(); b.remove();
})();
(function waitData(tries = 0) { if (window.SR && window.SR.leads.length) renderWatch(); else if (tries < 60) setTimeout(() => waitData(tries + 1), 250); })();
renderWatch();
}
