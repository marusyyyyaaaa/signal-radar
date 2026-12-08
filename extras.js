/* Signal Radar: watchlist with "new since last visit", score breakdown, who to contact, notes, share links. */
{
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const safe = u => typeof u === "string" && u.startsWith("https://") ? u : "";
const norm = s => String(s || "").toLowerCase().replace(/\b(inc|llc|ltd|gmbh|ag|sa|bv|plc|corp|corporation|co|company|limited|group)\b\.?/g, "").replace(/[^a-z0-9а-яёіїєґ]+/g, " ").trim();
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
  const n = norm(name), m = c => { const x = norm(c); return x && n && (x === n || x.includes(n) || (n.length > 4 && n.includes(x))); };
  const out = [];
  for (const l of (window.SR ? window.SR.leads : [])) if (!l.news && m(l.company)) out.push({date: l.date, seen: l.firstSeen || l.date, label: window.SR.SIG[l.signal] || l.signal, text: l.detail, url: l.url, score: l.score, seg: l.seg, icp: l.icp, size: l.size, signal: l.signal});
  const C = window.SRcheck || {};
  for (const l of (C.research || [])) if (m(l.company)) out.push({date: l.date, seen: l.date, label: window.SR.SIG[l.signal] || l.signal, text: l.detail, url: l.url, signal: l.signal});
  for (const c of (C.serverChecks || [])) for (const r of c.companies || []) if (m(r.name)) for (const x of r.signals || []) out.push({date: x.date, seen: (c.created || "").slice(0, 10), label: x.label, text: x.text, url: x.url, signal: x.type});
  return out.sort((a, b) => String(b.date).localeCompare(String(a.date)));
}
const isNew = s => prevVisit && String(s.seen || s.date) > prevVisit;
function renderWatch() {
  const el = $("#watch-list"); if (!el) return;
  const items = Object.values(watch);
  let totalNew = 0;
  if (window.SR && prevVisit) for (const l of window.SR.leads) if (!l.news && String(l.firstSeen || "") > prevVisit) totalNew++;
  const sub = document.querySelector("#watch .sub");
  if (sub) sub.textContent = prevVisit ? `З вашого останнього візиту (${prevVisit}) у базі з’явилося ${totalNew} нових сигналів. Компанії, за якими ви стежите, — нижче.` : "Натисніть «Стежити» в будь-якому ліді чи картці — компанія з’явиться тут, а нові сигнали будуть позначені як «нове».";
  if (!items.length) { el.innerHTML = `<div class="wempty">Ви ще ні за ким не стежите. Додайте компанію кнопкою «Стежити» в списку лідів або в картці компанії.</div>`; return; }
  el.innerHTML = items.map(w => {
    const s = signalsOf(w.name), nw = s.filter(isNew).length, last = s[0];
    const seg = s.find(x => x.seg), S = seg && window.SR.SEGS[seg.seg];
    return `<div class="wcard"><div class="top"><div><button class="lnk" data-card="${esc(w.name)}">${esc(w.name)}</button>${nw ? `<span class="new">${nw} нове</span>` : ""}<div class="m">${S ? `<span class="pill" style="--c:${S.c}">${esc(S.n)}</span>` : ""}${s.length} сигнал(ів)</div></div></div>
      <div class="last">${last ? `<b>${esc(last.label)}</b> · ${esc(last.date)}<br>${esc(String(last.text).slice(0, 140))}` : "Сигналів поки немає. Натисніть «Перевірити»."}</div>
      <div class="foot"><button class="btn sm" data-card="${esc(w.name)}">Картка</button><button class="btn sm" data-wcheck="${esc(w.name)}">Перевірити</button><button class="btn sm" data-watch="${esc(w.name)}">Не стежити</button></div></div>`;
  }).join("");
}
function refresh() {
  renderWatch();
  if (window.SR && window.SR.rerender) window.SR.rerender();
  document.querySelectorAll('#card [data-watch]').forEach(b => { const on = SRW.has(b.dataset.watch); b.setAttribute("aria-pressed", on); b.textContent = on ? "Відстежується" : "Стежити"; });
}

/* ---------- card enhancements ---------- */
const ROLES = {
  "HLT-1": ["VP Engineering", "Head of Software", "Director of R&D", "Product Security", "Head of Regulatory Affairs", "CTO"],
  "HLT-3": ["Head of Data", "Head of Bioinformatics", "VP R&D IT", "Head of Data Science", "CIO", "CTO"],
  "IND-1": ["Head of Embedded", "Firmware Manager", "VP Engineering", "Product Security Officer", "Head of R&D", "CTO"],
  "FIN-1": ["CTO", "CIO", "Head of Platform", "Head of Data", "COO", "Head of Engineering"],
  "PRT": ["CEO", "Head of Delivery", "VP Engineering", "Partnerships Manager", "Resource Manager", "COO"],
};
const BASE = {cyber: 95, fda_recall: 92, warning: 90, breach: 88, sunset: 88, platform: 86, leadership: 84, fda_510k: 82, fda_pma: 80, funding: 80, ma: 80, tender_win: 76, award: 76, regulation: 74, product: 72, market_entry: 72, expansion: 70, office: 70, hiring: 70, layoffs: 68, partner: 66, ai_launch: 66, trial: 64, grant: 78, outage: 82, ipo: 74};
function scoreBreak(s) {
  const top = s.find(x => x.score) || s[0]; if (!top) return "";
  const age = Math.max(0, (Date.now() - Date.parse(String(top.date).slice(0, 10))) / 864e5) || 30;
  const strength = BASE[top.signal] || 60, fresh = Math.round(100 * Math.pow(.5, age / 30));
  const fit = top.size === "enterprise" ? 55 : top.size === "mid" ? 85 : top.size === "startup" ? 90 : 75;
  const kinds = new Set(s.map(x => x.signal)).size, stack = Math.min(100, kinds * 34);
  const row = (n, v, t) => `<span>${n}</span><i style="--w:${v}%"></i><span class="m">${t}</span>`;
  return `<h4>Чому така оцінка${top.score ? ` · ${top.score}` : ""}</h4><div class="sheet"><div class="score-break">
    ${row("Сила сигналу", strength, esc(top.label))}${row("Свіжість", fresh, isFinite(age) ? Math.round(age) + " дн. тому" : "—")}
    ${row("Відповідність ICP", fit, top.size === "enterprise" ? "велика корпорація" : top.size ? top.size : "розмір невідомий")}${row("Кілька сигналів", stack, kinds + " тип(и)")}</div>
    <p class="m" style="margin:10px 0 0">Оцінка — орієнтир: сила сигналу, помножена на свіжість (вдвічі менше кожні 30 днів), мінус для великих корпорацій, плюс за різні сигнали в однієї компанії.</p></div>`;
}
function enhance(name, sigs, top) {
  const box = $("#card-body"); if (!box) return;
  const s = signalsOf(name), icp = (top && top.icp) || (s.find(x => x.icp) || {}).icp || "";
  const roles = ROLES[icp] || ROLES["FIN-1"];
  const notes = ls.get("sr-notes", {}), key = norm(name);
  const html = `<div class="frm" style="margin:10px 0 0"><button class="star" data-watch="${esc(name)}" aria-pressed="${SRW.has(name)}">${SRW.has(name) ? "Відстежується" : "Стежити"}</button><button class="btn sm" id="card-share">Скопіювати посилання на картку</button></div>
    ${scoreBreak(s)}
    <h4>Кому писати</h4><div class="roles">${roles.map(r => `<a href="https://www.linkedin.com/search/results/people/?keywords=${encodeURIComponent(name + " " + r)}" target="_blank" rel="noopener">${esc(r)} ↗</a>`).join("")}</div>
    <p class="m">Посилання відкривають пошук LinkedIn за компанією та роллю. Ролі підібрані під сегмент ${esc(icp || "")}.</p>
    <h4>Нотатки</h4><textarea id="card-notes" placeholder="Що вже відомо, з ким говорили, наступний крок…" aria-label="Нотатки">${esc(notes[key] || "")}</textarea><p class="m">Нотатки зберігаються в цьому браузері.</p>`;
  const anchor = box.querySelector(".ch");
  if (anchor) anchor.insertAdjacentHTML("afterend", `<div id="card-extra-top"></div>`);
  $("#card-extra-top").innerHTML = html.split("<h4>Чому")[0];
  box.insertAdjacentHTML("beforeend", `<div id="card-extra">${"<h4>Чому" + html.split("<h4>Чому")[1]}</div>`);
  const ta = $("#card-notes"); let t;
  ta.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => { const n = ls.get("sr-notes", {}); n[key] = ta.value; ls.set("sr-notes", n); }, 400); });
  try { history.replaceState(null, "", "#company=" + encodeURIComponent(name)); } catch (e) {}
}
window.SRX = {enhance};

/* ---------- events ---------- */
document.addEventListener("click", e => {
  const w = e.target.closest("[data-watch]"); if (w) { e.preventDefault(); SRW.toggle(w.dataset.watch); return; }
  const c = e.target.closest("[data-wcheck]"); if (c) { document.querySelector('.mtab[data-m="check"]').click(); window.SRcheck.runCheck([c.dataset.wcheck]); $("#tool").scrollIntoView(); return; }
  if (e.target.id === "card-share") { const u = location.origin + location.pathname + location.hash; navigator.clipboard.writeText(u).then(() => e.target.textContent = "Посилання скопійовано", () => e.target.textContent = u); }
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
