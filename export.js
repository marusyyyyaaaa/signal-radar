/* Signal Radar: export leads or check results to Excel / CSV.
   The user picks triggers, segments, period and minimum score; each row carries the signal
   plus what is known about the company (radar DB, Claude research, Clutch if unlocked, optionally Wikidata),
   with the source of the profile named in its own column. */
{
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const norm = s => String(s || "").toLowerCase().replace(/\b(inc|llc|ltd|gmbh|ag|sa|bv|plc|corp|corporation|co|company|limited|group|holdings?|technologies|sp z o o|s r o|srl)\b\.?/g, "").replace(/[^a-z0-9а-яёіїєґ]+/g, " ").trim();
const ls = k => { try { return JSON.parse(localStorage.getItem(k)) || {}; } catch (e) { return {}; } };
const ST = {new: "Новий", qualified: "Кваліфіковано", contacted: "Написали", meeting: "Зустріч", skip: "Не наш"};
const SRC = {openfda: "openFDA", cisa: "CISA", ctgov: "ClinicalTrials.gov", nih: "NIH RePORTER", sec: "SEC EDGAR", ted: "TED (ЄС)",
  news: "Google News", gdelt: "GDELT", careers: "Кар’єрна сторінка", clutch: "Clutch", research: "Дослідження Claude", nvd: "NVD (CVE)",
  usaspending: "USAspending.gov", pma: "openFDA PMA"};
const SITE = location.origin + location.pathname;

let mode = "leads", base = [], PROF = {};
fetch("data/profiles.json", {cache: "no-cache"}).then(r => r.ok ? r.json() : {}).then(j => PROF = j || {}).catch(() => {});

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
      type: "none", label: "Нових сигналів немає", date: "", detail: "", why: "", score: "", src: "", url: "", status: "", prof: known});
    for (const s of r.res.signals) out.push({company: r.name, seg: s.seg || known.seg || "", icp: s.icp || known.icp || "", country: s.country || known.country || "",
      size: s.size || known.size || "", type: s.type || "news", label: s.label, date: s.date || "", detail: s.text || "", why: s.why || "", score: s.score ?? "",
      src: s.src || "", url: s.url || "", status: "", prof: known}); }
  return out;
}

/* ---------- company profile ---------- */
const wdCache = {};
function profile(name, p) {
  const out = {site: "", employees: "", hq: "", founded: "", industry: "", about: "", srcs: new Set()};
  const put = (k, v, s) => { if (v && !out[k]) { out[k] = String(v); out.srcs.add(s); } };
  const research = (window.SRcheck && window.SRcheck.research) || [], n = norm(name);
  const pr = [p, ...window.SR.leads.filter(l => !l.news && norm(l.company) === n), ...research.filter(l => norm(l.company) === n)];
  for (const x of pr) if (x) { const s = x.source === "research" || research.includes(x) ? "Дослідження Claude" : "База радара";
    put("site", x.site, s); put("employees", x.employees, s); put("hq", x.hq, s); put("founded", x.founded, s); put("about", x.about, s); }
  const C = window.Clutch;
  if (C && C.state === "ready" && C.cols) { const r = C.byName.get(n);
    if (r) { put("site", r[C.cols.site], "Clutch"); put("employees", r[C.cols.employees], "Clutch"); put("hq", r[C.cols.country], "Clutch"); put("industry", r[C.cols.topIndustry], "Clutch"); } }
  const sp = PROF[n];
  if (sp && sp.found) { put("site", sp.site, "Wikidata"); put("employees", sp.employees, "Wikidata"); put("hq", sp.hq || sp.country, "Wikidata");
    put("founded", sp.founded, "Wikidata"); put("industry", sp.industry, "Wikidata"); put("about", sp.about, "Wikidata"); }
  const w = wdCache[n];
  if (w) { put("site", w.site, "Wikidata"); put("employees", w.employees, "Wikidata"); put("hq", w.hq || w.country, "Wikidata"); put("founded", w.founded, "Wikidata");
    put("industry", w.industry, "Wikidata"); put("about", w.desc, "Wikidata"); }
  return out;
}
async function enrich(names, prog) {
  const f = window.SRcard && window.SRcard.wikidata; if (!f) return;
  const todo = names.filter(n => !(norm(n) in wdCache) && !(PROF[norm(n)] && PROF[norm(n)].found)).slice(0, 150); let i = 0;
  const worker = async () => { while (i < todo.length) { const n = todo[i++];
    try { wdCache[norm(n)] = await f(n); } catch (e) { wdCache[norm(n)] = null; } prog(`Дотягую профілі з Wikidata: ${Math.min(i, todo.length)} з ${todo.length}`); } };
  await Promise.all([worker(), worker(), worker(), worker()]);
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
  $("#ex-count").textContent = `${rows.filter(r => r.type !== "none").length} сигналів · ${comp.size} компаній`;
  $("#ex-xlsx").disabled = $("#ex-csv").disabled = !rows.length;
}

/* ---------- table ---------- */
const HEAD_SIG = ["Компанія", "Сегмент", "ICP", "Країна", "Розмір", "Сайт", "Працівників", "Штаб-квартира / офіс", "Заснована", "Галузь", "Про компанію", "Джерела профілю",
  "Тригер", "Дата сигналу", "Що сталося", "Чому зараз / кут заходу", "Оцінка", "Джерело сигналу", "Посилання на джерело", "Сигналів у компанії", "Статус", "Нотатка", "LinkedIn", "Картка в радарі"];
const HEAD_CO = ["Компанія", "Сегмент", "ICP", "Країна", "Розмір", "Сайт", "Працівників", "Штаб-квартира / офіс", "Заснована", "Галузь", "Про компанію", "Джерела профілю",
  "Тригери", "Сигналів", "Найвища оцінка", "Останній сигнал", "Найсильніший сигнал", "Чому зараз / кут заходу", "Усі сигнали", "Посилання на джерела", "Статус", "Нотатка", "LinkedIn", "Картка в радарі"];
function table(rows, perCompany) {
  const notes = ls("sr-notes"), SEGS = window.SR.SEGS, groups = new Map();
  for (const r of base) { const k = norm(r.company); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); }
  const all = new Map();
  for (const l of window.SR.leads) if (!l.news) { const k = norm(l.company); if (!all.has(k)) all.set(k, []); all.get(k).push(l); }
  const coal = (r, f) => r[f] || ((groups.get(norm(r.company)) || []).find(x => x[f]) || {})[f] || ((all.get(norm(r.company)) || []).find(x => x[f]) || {})[f] || "";
  const head = r => { const p = profile(r.company, r.prof), sp = PROF[norm(r.company)] || {};
    return [r.company, SEGS[coal(r, "seg")]?.n || coal(r, "seg"), coal(r, "icp"), coal(r, "country") || (sp.found ? sp.country : ""), coal(r, "size"), p.site, p.employees, p.hq, p.founded, p.industry, p.about, [...p.srcs].join(", ")]; };
  const tail = r => { const k = norm(r.company);
    return [notes[k] || "", "https://www.linkedin.com/search/results/companies/?keywords=" + encodeURIComponent(r.company), SITE + "#company=" + encodeURIComponent(r.company)]; };
  if (!perCompany) return [HEAD_SIG, ...rows.sort((a, b) => (+b.score || 0) - (+a.score || 0) || String(b.date).localeCompare(String(a.date)))
    .map(r => [...head(r), r.label, r.date, r.detail, r.why, r.score === "" ? "" : +r.score, r.src, r.url, (groups.get(norm(r.company)) || []).filter(x => x.type !== "none").length, r.status, ...tail(r)])];
  const out = [];
  const sel = new Map();
  for (const r of rows) { const k = norm(r.company); if (!sel.has(k)) sel.set(k, []); sel.get(k).push(r); }
  for (const g of sel.values()) {
    const s = g.filter(x => x.type !== "none").sort((a, b) => (+b.score || 0) - (+a.score || 0)), top = s[0] || g[0];
    const byDate = [...s].sort((a, b) => String(b.date).localeCompare(String(a.date)));
    out.push([...head(top), [...new Set(s.map(x => x.label))].join("; ") || "Нових сигналів немає", s.length, top.score === "" ? "" : +top.score, byDate[0]?.date || "",
      s.length ? `${top.label}: ${top.detail}` : "", top.why, byDate.map(x => `${x.date} · ${x.label}: ${x.detail}`).join("\n"),
      [...new Set(byDate.map(x => x.url).filter(Boolean))].join("\n"), top.status, ...tail(top)]);
  }
  out.sort((a, b) => (+b[14] || 0) - (+a[14] || 0));
  return [HEAD_CO, ...out];
}
function fname(ext) { return `signal-radar-${mode === "leads" ? "leads" : "check"}-${new Date().toISOString().slice(0, 10)}.${ext}`; }
function save(blob, name) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000); }
async function loadXLSX() {
  if (window.XLSX && window.XLSX.writeFile) return;
  await new Promise((ok, no) => { const s = document.createElement("script"); s.src = "https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"; s.onload = ok; s.onerror = () => no(new Error("Не вдалося завантажити модуль Excel")); document.head.appendChild(s); });
}
async function run(fmt) {
  const msg = $("#ex-msg"), rows = selection(), per = $("#ex-group").value === "co";
  if (!rows.length) return;
  try {
    if ($("#ex-wd").checked) await enrich([...new Set(rows.map(r => r.company))], t => msg.textContent = t);
    msg.textContent = "Формую файл…";
    const t = table(rows, per);
    if (fmt === "csv") {
      const q = v => { v = String(v ?? ""); return /[",\n;]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v; };
      save(new Blob(["﻿" + t.map(r => r.map(q).join(",")).join("\r\n")], {type: "text/csv;charset=utf-8"}), fname("csv"));
    } else {
      await loadXLSX();
      const X = window.XLSX, ws = X.utils.aoa_to_sheet(t), H = t[0];
      ws["!cols"] = H.map(h => ({wch: /Про компанію|Що сталося|Чому|Усі сигнали|Найсильніший/.test(h) ? 60 : /Посилання|LinkedIn|Картка/.test(h) ? 40 : /Компанія|Тригер|Сайт|Штаб/.test(h) ? 24 : 14}));
      ws["!autofilter"] = {ref: X.utils.encode_range({s: {r: 0, c: 0}, e: {r: t.length - 1, c: H.length - 1}})};
      ws["!freeze"] = {xSplit: 1, ySplit: 1};
      H.forEach((h, c) => { if (!/Посилання|LinkedIn|Картка|Сайт/.test(h)) return;
        for (let r = 1; r < t.length; r++) { const ref = X.utils.encode_cell({r, c}), v = String(t[r][c] || "").split("\n")[0];
          if (!v) continue; const u = /^https?:/.test(v) ? v : (h === "Сайт" ? "https://" + v : ""); if (u && ws[ref]) ws[ref].l = {Target: u}; } });
      const about = [["Signal Radar · CHI Software"], ["Вивантажено", new Date().toLocaleString("uk-UA")], ["Режим", mode === "leads" ? "Ліди радара" : "Результати перевірки списку"],
        ["Рядки", per ? "Одна компанія — один рядок" : "Один сигнал — один рядок"], ["Тригери", picked("t").map(k => window.SR.SIG[k] || k).join("; ")],
        ...(mode === "leads" ? [["Сегменти", picked("s").map(k => window.SR.SEGS[k]?.n || k).join("; ")]] : []),
        ["Період", $("#ex-days").selectedOptions[0].textContent], ["Мінімальна оцінка", $("#ex-min").value || "0"], [],
        ["Оцінка", "80+ гарячий: писати зараз; 60–79 теплий; до 60 стежити"],
        ["Джерела профілю", "База радара і Дослідження Claude — з сайту радара; Clutch — з зашифрованої бази (якщо відкрита); Wikidata — відкриті дані"],
        ["Перед контактом", "Перевірте сигнал за посиланням на джерело: дати й суми беруться з першоджерела"]];
      const wb = X.utils.book_new(); X.utils.book_append_sheet(wb, ws, per ? "Компанії" : "Сигнали");
      const ws2 = X.utils.aoa_to_sheet(about); ws2["!cols"] = [{wch: 22}, {wch: 90}]; X.utils.book_append_sheet(wb, ws2, "Про вивантаження");
      X.writeFile(wb, fname("xlsx"), {compression: true});
    }
    msg.textContent = `Готово: ${t.length - 1} рядків.`;
  } catch (e) { msg.textContent = "Помилка: " + e.message; }
}

/* ---------- dialog ---------- */
function open(m) {
  mode = m; base = m === "leads" ? fromLeads() : fromCheck();
  const R = window.SR, cnt = {}, segc = {};
  for (const r of base) { cnt[r.type] = (cnt[r.type] || 0) + 1; segc[r.seg] = (segc[r.seg] || 0) + 1; }
  const curSig = m === "leads" ? $("#sig").value : "", curSeg = m === "leads" ? (document.querySelector('#tabs .tab[aria-pressed="true"]')?.dataset.seg || "") : "";
  const types = Object.keys(cnt).sort((a, b) => cnt[b] - cnt[a]);
  $("#ex-body").innerHTML = `<h3>Вивантажити ${m === "leads" ? "ліди" : "результати перевірки"}</h3>
    <p class="m">Оберіть тригери й фільтри. У файлі для кожної компанії: сегмент, країна, розмір, сайт, штат, офіс, опис і звідки ці дані, плюс сигнал з датою, поясненням і посиланням на джерело.</p>
    <h4>Тригери <button class="lnk sm" data-all="t">усі</button> · <button class="lnk sm" data-none="t">жодного</button></h4>
    <div class="chips">${types.map(k => `<label class="chip"><input type="checkbox" name="t" value="${esc(k)}" ${!curSig || curSig === k ? "checked" : ""}><span>${esc(k === "none" ? "Нових сигналів немає" : (R.SIG[k] || k))}</span><i>${cnt[k]}</i></label>`).join("")}</div>
    ${m === "leads" ? `<h4>Сегменти</h4><div class="chips">${Object.entries(R.SEGS).map(([k, s]) => `<label class="chip" style="--c:${s.c}"><input type="checkbox" name="s" value="${k}" ${!curSeg || curSeg === k ? "checked" : ""}><span>${esc(s.n)}</span><i>${segc[k] || 0}</i></label>`).join("")}</div>` : ""}
    <h4>Параметри</h4>
    <div class="exgrid">
      <label>Період<select id="ex-days"><option value="0">Увесь час</option><option value="7">Останні 7 днів</option><option value="30">Останні 30 днів</option><option value="90">Останні 90 днів</option></select></label>
      <label>Мінімальна оцінка<input id="ex-min" type="number" min="0" max="99" step="5" value="0"></label>
      <label>Рядки у файлі<select id="ex-group"><option value="sig">Сигнал на рядок</option><option value="co">Компанія на рядок</option></select></label>
    </div>
    <label class="chk"><input type="checkbox" id="ex-wd"> Дотягнути профіль з Wikidata зараз для компаній, яких ще немає в базі профілів (до 150, близько хвилини). Решту профілів сервер оновлює сам кожні 4 години</label>
    <div class="exbar"><span class="m" id="ex-count"></span><button class="btn" id="ex-csv">CSV</button><button class="btn p" id="ex-xlsx">Завантажити Excel</button></div>
    <p class="m" id="ex-msg" aria-live="polite"></p>`;
  $("#ex").hidden = false; document.body.style.overflow = "hidden"; counts();
}
function close() { $("#ex").hidden = true; document.body.style.overflow = ""; }

document.body.insertAdjacentHTML("beforeend", `<div id="ex" hidden role="dialog" aria-modal="true" aria-label="Вивантаження"><div class="cbox exbox"><button class="xbtn" id="ex-close" aria-label="Закрити">×</button><div id="ex-body"></div></div></div>`);
document.addEventListener("click", e => {
  const t = e.target;
  if (t.closest("#csv")) { e.preventDefault(); e.stopImmediatePropagation(); open("leads"); return; }
  if (t.closest("#c-export")) { e.preventDefault(); e.stopImmediatePropagation(); open("check"); return; }
  if (!t.closest("#ex")) return;
  if (t.id === "ex" || t.id === "ex-close") return close();
  if (t.dataset.all || t.dataset.none) { document.querySelectorAll(`#ex input[name="${t.dataset.all || t.dataset.none}"]`).forEach(x => x.checked = !!t.dataset.all); counts(); }
  if (t.id === "ex-xlsx") run("xlsx");
  if (t.id === "ex-csv") run("csv");
}, true);
document.addEventListener("change", e => { if (e.target.closest("#ex")) counts(); });
document.addEventListener("input", e => { if (e.target.id === "ex-min") counts(); });
document.addEventListener("keydown", e => { if (e.key === "Escape" && !$("#ex").hidden) close(); });
}
