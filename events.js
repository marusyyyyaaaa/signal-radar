/* Signal Radar: conferences 2027 + who took part in past editions (exhibitors, sponsors, speakers). */
{
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const norm = s => String(s || "").toLowerCase().replace(/\b(inc|llc|ltd|gmbh|ag|sa|bv|plc|corp|corporation|co|company|limited|group|se|s\.?p\.?a|oy|ab|as)\b\.?/g, "").replace(/[^a-z0-9а-яёіїєґ]+/g, " ").trim();
const IND = {"Healthtech": "var(--hlt)", "Fintech": "var(--fin)", "Embedded": "var(--ind)", "IoT": "var(--ind)", "AI": "var(--prt)", "General/Tech": "var(--mute)", "Mobile/App": "var(--mute)"};
const ROLE = {exhibitor: "експонент", sponsor: "спонсор", partner: "партнер", speaker: "спікер", startup: "стартап", investor: "інвестор", participant: "учасник"};
let EV = [], IDX = {}, FILES = {}, cur = null, evShown = 500;
const UA_M = {January: "Січень", February: "Лютий", March: "Березень", April: "Квітень", May: "Травень", June: "Червень", July: "Липень", August: "Серпень", September: "Вересень", October: "Жовтень", November: "Листопад", December: "Грудень"};

const ready = Promise.all([
  fetch("data/events.json?v=" + Date.now()).then(r => r.json()).then(j => EV = j.events || []).catch(() => {}),
  fetch("data/events/index.json?v=" + Date.now()).then(r => r.ok ? r.json() : {}).then(j => IDX = j).catch(() => {}),
]);
async function file(f) { if (!FILES[f]) FILES[f] = await (await fetch(f + "?v=" + Date.now())).json(); return FILES[f]; }

function render() {
  const ind = $("#ev-ind").value, goal = $("#ev-goal").checked, q = $("#ev-q").value.trim().toLowerCase();
  const list = EV.filter(e => (!ind || e.industry === ind) && (!goal || e.goal) && (!q || (e.name + " " + e.city).toLowerCase().includes(q)));
  let month = "", out = "";
  for (const e of list) {
    if (e.month !== month) { month = e.month; out += `<h3 class="evm">${esc(UA_M[month] || month)}</h3>`; }
    const yrs = (IDX[e.id] || []).sort((a, b) => b.year - a.year);
    const part = yrs.map(y => `<button class="btn sm" data-ev="${esc(e.id)}" data-year="${y.year}">${y.year}: ${Object.entries(y.counts).map(([r, n]) => `${n} ${ROLE[r] || r}`).join(", ")}</button>`).join(" ");
    out += `<div class="evc" style="--c:${IND[e.industry] || "var(--mute)"}">
      <div class="evd">${esc(e.dates)}</div>
      <div><div class="co">${esc(e.name)} ${e.goal ? `<span class="pill" style="--c:var(--hot)">ціль продажів</span>` : ""}</div>
        <div class="m"><span class="pill">${esc(e.industry)}</span>${esc(e.city)}${e.size ? " · " + esc(e.size) + " учасників" : ""}${e.price ? " · " + esc(e.price) : ""}</div>
        <div class="evp">${part || `<span class="m">Учасників минулих років ще не зібрано</span>`}</div></div>
      <div>${e.site ? `<a class="m" href="https://${esc(e.site.replace(/^https?:\/\//, ""))}" target="_blank" rel="noopener">сайт ↗</a>` : ""}</div></div>`;
  }
  $("#ev-list").innerHTML = out || `<div class="empty">Нічого не знайдено.</div>`;
  const have = Object.keys(IDX).length;
  $("#ev-stat").textContent = `${list.length} конференцій · учасників зібрано по ${have} з ${EV.length}`;
}

async function openEvent(id, year) {
  const e = EV.find(x => x.id === id), meta = (IDX[id] || []).find(y => y.year === +year);
  if (!meta) return;
  const d = await file(meta.file);
  cur = {e, d, year}; evShown = 500;
  const dlg = $("#card"); dlg.hidden = false; document.body.style.overflow = "hidden";
  $("#card-body").innerHTML = `<h3>${esc(e.name)} ${esc(year)}</h3><div class="m">${esc(e.city)} · ${d.participants.length} записів · джерела: ${(d.sources || []).map(u => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(new URL(u).hostname)}</a>`).join(", ")}</div>
    <div class="frm" style="margin:14px 0"><input type="search" class="grow" id="evp-q" placeholder="Пошук компанії або спікера" aria-label="Пошук серед учасників">
    <select id="evp-role" aria-label="Роль"><option value="">Усі ролі</option>${[...new Set(d.participants.map(p => p.role))].map(r => `<option value="${esc(r)}">${esc(ROLE[r] || r)}</option>`).join("")}</select>
    <label class="ck"><input type="checkbox" id="evp-cl"> лише є в Clutch</label></div>
    <div class="frm"><button class="btn p sm" id="evp-check">Перевірити сигнали всіх у видачі (до 1000)</button><button class="btn sm" id="evp-srv">Новини по них на сервері</button><span class="m" id="evp-n"></span></div>
    <div id="evp-list"></div>`;
  renderPeople();
}
function people() {
  const q = ($("#evp-q")?.value || "").toLowerCase(), role = $("#evp-role")?.value || "", cl = $("#evp-cl")?.checked;
  return cur.d.participants.filter(p => (!role || p.role === role) && (!q || [p.company, p.name, p.title, p.talk].join(" ").toLowerCase().includes(q)) && (!cl || (window.Clutch && window.Clutch.find(p.company))));
}
function renderPeople() {
  const ps = people(), C = window.Clutch;
  $("#evp-n").textContent = `Показано ${Math.min(ps.length, evShown)} з ${ps.length}`;
  $("#evp-list").innerHTML = `<ul class="sl">${ps.slice(0, evShown).map(p => {
    const c = C && C.state === "ready" ? C.find(p.company) : null;
    return `<li>${p.company ? `<button class="lnk" data-card="${esc(p.company)}">${esc(p.company)}</button>` : ""} <span class="m">· ${esc(ROLE[p.role] || p.role)}${p.booth ? " · стенд " + esc(p.booth) : ""}</span>
      ${p.name ? `<div>${esc(p.name)}${p.title ? ", " + esc(p.title) : ""}${p.talk ? ` <span class="m">— «${esc(p.talk)}»</span>` : ""}</div>` : ""}
      ${c ? `<span class="pill" style="--c:var(--prt)">Clutch ${esc(c[C.cols.priority] || "")} · ${esc(c[C.cols.country])} · ${esc(c[C.cols.employees])}</span>` : ""}</li>`; }).join("")}</ul>${ps.length > evShown ? `<button class="btn" id="evp-more">Показати ще ${Math.min(500, ps.length - evShown)}</button>` : ""}`;
}

/* find a company in all collected events (for the company card) */
async function eventsFor(name) {
  await ready;
  const n = norm(name), out = [];
  if (!n) return out;
  for (const [id, yrs] of Object.entries(IDX)) for (const y of yrs) {
    const d = await file(y.file).catch(() => null); if (!d) continue;
    const e = EV.find(x => x.id === id) || {name: id};
    for (const p of d.participants) { const m = norm(p.company); if (m && (m === n || (n.length > 4 && (m.includes(n) || n.includes(m))))) {
      out.push({label: "Учасник конференції", date: String(y.year), text: `${e.name} ${y.year}: ${ROLE[p.role] || p.role}${p.booth ? ", стенд " + p.booth : ""}${p.name ? ", " + p.name + (p.title ? " (" + p.title + ")" : "") : ""}${p.talk ? ", доповідь «" + p.talk + "»" : ""}`,
        why: e.dates ? `Наступна зустріч: ${e.name} ${e.dates} 2027, ${e.city}. Призначте зустріч заздалегідь.` : "", url: (d.sources || [])[0] || "", src: "Каталог конференції"}); } }
  }
  return out;
}
window.SREvents = {eventsFor};

ready.then(() => {
  $("#ev-ind").innerHTML = `<option value="">Усі індустрії</option>` + [...new Set(EV.map(e => e.industry))].sort().map(i => `<option>${esc(i)}</option>`).join("");
  render();
});
document.addEventListener("input", e => { if (["ev-q"].includes(e.target.id)) render(); if (["evp-q"].includes(e.target.id)) { evShown = 500; renderPeople(); } });
document.addEventListener("click", e => { if (e.target.id === "evp-more") { evShown += 500; renderPeople(); } });
document.addEventListener("change", e => { if (["ev-ind", "ev-goal"].includes(e.target.id)) render(); if (["evp-role", "evp-cl"].includes(e.target.id)) renderPeople(); });
document.addEventListener("click", e => {
  const t = e.target.closest("[data-ev],#evp-check,#evp-srv"); if (!t) return;
  if (t.dataset.ev) openEvent(t.dataset.ev, t.dataset.year);
  else {
    const names = [...new Set(people().map(p => p.company).filter(Boolean))].slice(0, 1000);
    if (t.id === "evp-srv") window.open(window.SRcheck.serverLink(names.slice(0, 150)), "_blank", "noopener");
    else { $("#card").hidden = true; document.body.style.overflow = ""; document.querySelector('.mtab[data-m="check"]').click(); window.SRcheck.runCheck(names); $("#tool").scrollIntoView(); }
  }
});
}
