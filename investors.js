/* Signal Radar: investors tab. The base is encrypted (AES-GCM, key from the passphrase with PBKDF2-SHA256)
   and is decrypted only in the viewer's browser. */
{
const $ = s => document.querySelector(s);
const root = $("#inv-root");
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const LS = "sr-inv-pass";
let meta = null, key = null, data = null, shown = 100;
const st = {q: "", region: "", type: "", country: "", focus: "", reg: "", fund: false, it: true, sort: "aum", has: new Set(), aumMin: "", aumMax: "", yMin: "", yMax: ""};
/* "has" filters: one per field of the investor card */
const HAS = [
  ["contact", "Є куди писати (пошта, телефон, форма або сторінка контактів)", r => { const w = r.web || {}; return !!((w.emails || []).length || (w.phones || []).length || w.form_url || w.pitch_url || w.contact_url); }],
  ["email", "Є загальна пошта", r => !!(r.web?.emails || []).length],
  ["phone", "Є телефон офісу", r => !!(r.web?.phones || []).length],
  ["form", "Є форма зворотного зв’язку", r => !!r.web?.form_url],
  ["pitch", "Є форма для пітчу / заявки", r => !!r.web?.pitch_url],
  ["contactpage", "Є сторінка контактів", r => !!r.web?.contact_url],
  ["linkedin", "Є LinkedIn компанії", r => !!(r.web?.social || []).some(u => u.includes("linkedin"))],
  ["site", "Є сайт", r => !!r.site],
  ["desc", "Є опис", r => !!r.web?.desc],
  ["deals", "Є угоди з новин", r => !!(r.deals || []).length],
  ["portfolio", "Є портфель на сайті", r => !!(r.web?.portfolio || []).length],
  ["fund", "Є свіжий фонд (Form D)", r => !!(r.funds || []).length],
  ["services", "Інвестує в IT-послуги", r => !!r.services_focus],
  ["aum", "Відомі активи", r => !!r.aum_usd_m],
  ["lei", "Є LEI", r => !!r.lei],
];

async function loadMeta() {
  try { const r = await fetch("data/investors/meta.json", {cache: "no-cache"}); if (!r.ok) return null; return await r.json(); } catch (e) { return null; }
}
async function derive(pass) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pass), "PBKDF2", false, ["deriveKey"]);
  const k = await crypto.subtle.deriveKey({name: "PBKDF2", salt: b64(meta.salt), iterations: meta.iterations, hash: "SHA-256"}, base, {name: "AES-GCM", length: 256}, false, ["decrypt"]);
  const ok = new TextDecoder().decode(await crypto.subtle.decrypt({name: "AES-GCM", iv: new Uint8Array(12)}, k, b64(meta.check)));
  if (ok !== "signal-radar-ok") throw new Error("bad");
  return k;
}
async function open(pass, remember) {
  const msg = $("#inv-msg"); if (msg) msg.textContent = "Розшифровую базу…";
  try {
    key = await derive(pass);
    const buf = new Uint8Array(await (await fetch("data/investors/data.bin?v=" + encodeURIComponent(meta.built || ""))).arrayBuffer());
    const plain = await crypto.subtle.decrypt({name: "AES-GCM", iv: buf.slice(0, 12)}, key, buf.slice(12));
    const stream = new Blob([plain]).stream().pipeThrough(new DecompressionStream("gzip"));
    data = JSON.parse(await new Response(stream).text());
    if (remember) try { localStorage.setItem(LS, pass); } catch (e) {}
    render();
  } catch (e) {
    try { localStorage.removeItem(LS); } catch (er) {}
    locked(e.message === "bad" || e.name === "OperationError" ? "Пароль не підходить." : "Не вдалося відкрити базу: " + e.message);
  }
}
function locked(err) {
  root.innerHTML = `<form id="inv-form" class="frm" autocomplete="off">
      <input type="password" id="inv-pass" placeholder="Пароль розділу" aria-label="Пароль розділу" style="max-width:320px">
      <button class="btn p" type="submit">Відкрити</button>
      <label class="chk" style="margin:0"><input type="checkbox" id="inv-rem" checked> Запам’ятати в цьому браузері</label></form>
    <p class="m" id="inv-msg">${esc(err || `У базі ${meta.total ? meta.total.toLocaleString("uk-UA") + " інвесторів" : "інвестори"}; оновлено ${esc(meta.built || "")}.`)}</p>`;
}
function filtered() {
  const q = st.q.trim().toLowerCase();
  let v = data.items.filter(r => (!st.region || r.region === st.region) && (!st.type || r.type === st.type) && (!st.country || r.country === st.country)
    && (!st.fund || (r.funds && r.funds.length) || (r.deals && r.deals.length))
    && (!st.it || !r.focus || r.focus !== "Інше або невідомо")
    && (!st.focus || r.focus === st.focus) && (!st.reg || r.regulator === st.reg)
    && [...st.has].every(k => HAS.find(h => h[0] === k)[2](r))
    && (st.aumMin === "" || (+r.aum_usd_m || 0) >= +st.aumMin) && (st.aumMax === "" || ((+r.aum_usd_m || 0) <= +st.aumMax && r.aum_usd_m))
    && (st.yMin === "" || (+r.founded || 0) >= +st.yMin) && (st.yMax === "" || ((+r.founded || 9999) <= +st.yMax))
    && (!q || [r.name, r.city, r.site, r.country, r.type].join(" ").toLowerCase().includes(q)));
  if (st.sort === "aum") v.sort((a, b) => (+b.aum_usd_m || 0) - (+a.aum_usd_m || 0) || a.name.localeCompare(b.name));
  else if (st.sort === "fund") v.sort((a, b) => String(last(b)).localeCompare(String(last(a))));
  else if (st.sort === "port") v.sort((a, b) => ((b.deals || []).length * 5 + (b.web?.portfolio || []).length) - ((a.deals || []).length * 5 + (a.web?.portfolio || []).length));
  else v.sort((a, b) => a.name.localeCompare(b.name));
  return v;
}
const uniq = f => [...new Set(data.items.map(r => r[f]).filter(Boolean))].sort((a, b) => a.localeCompare(b));
const money = m => !m ? "" : m >= 1000 ? `$${(m / 1000).toLocaleString("uk-UA", {maximumFractionDigits: 1})} млрд` : `$${Math.round(m).toLocaleString("uk-UA")} млн`;
function render() {
  const c = data.counts || {};
  root.innerHTML = `<div class="frm" style="margin:0 0 12px">
      <input id="inv-q" type="search" placeholder="Назва, місто, сайт" aria-label="Пошук" value="${esc(st.q)}">
      <select id="inv-region" aria-label="Регіон"><option value="">США і ЄС</option>${uniq("region").map(x => `<option${st.region === x ? " selected" : ""}>${esc(x)}</option>`).join("")}</select>
      <select id="inv-type" aria-label="Тип"><option value="">Усі типи</option>${uniq("type").map(x => `<option${st.type === x ? " selected" : ""}>${esc(x)}</option>`).join("")}</select>
      <select id="inv-country" aria-label="Країна"><option value="">Усі країни</option>${uniq("country").map(x => `<option${st.country === x ? " selected" : ""}>${esc(x)}</option>`).join("")}</select>
      <select id="inv-sort" aria-label="Сортування"><option value="aum"${st.sort === "aum" ? " selected" : ""}>За активами</option><option value="fund"${st.sort === "fund" ? " selected" : ""}>Спершу свіжі фонди</option><option value="port"${st.sort === "port" ? " selected" : ""}>За кількістю угод і портфелем</option><option value="name"${st.sort === "name" ? " selected" : ""}>За назвою</option></select>
      <label class="chk" style="margin:0"><input type="checkbox" id="inv-it"${st.it ? " checked" : ""}> Лише ті, хто інвестує в IT і технології</label>
      <label class="chk" style="margin:0"><input type="checkbox" id="inv-fund"${st.fund ? " checked" : ""}> Лише зі свіжим фондом або угодою</label>
    </div>
    <details class="invf"${st.has.size || st.focus || st.reg || st.aumMin || st.aumMax || st.yMin || st.yMax ? " open" : ""}><summary>Усі фільтри картки${st.has.size ? ` · обрано ${st.has.size}` : ""}</summary>
      <div class="chips">${HAS.map(([k, l]) => `<label class="chip"><input type="checkbox" data-has="${k}"${st.has.has(k) ? " checked" : ""}><span>${esc(l)}</span><i data-cnt="${k}"></i></label>`).join("")}</div>
      <div class="exgrid" style="margin-top:12px">
        <label>Фокус<select id="inv-focus"><option value="">Будь-який</option>${uniq("focus").map(x => `<option${st.focus === x ? " selected" : ""}>${esc(x)}</option>`).join("")}</select></label>
        <label>Регулятор (ЄС)<select id="inv-reg"><option value="">Будь-який</option>${uniq("regulator").map(x => `<option${st.reg === x ? " selected" : ""}>${esc(x)}</option>`).join("")}</select></label>
        <label>Активи від, $ млн<input id="inv-amin" type="number" min="0" value="${esc(st.aumMin)}"></label>
        <label>Активи до, $ млн<input id="inv-amax" type="number" min="0" value="${esc(st.aumMax)}"></label>
        <label>Заснована від (рік)<input id="inv-ymin" type="number" min="1800" max="2030" value="${esc(st.yMin)}"></label>
        <label>Заснована до (рік)<input id="inv-ymax" type="number" min="1800" max="2030" value="${esc(st.yMax)}"></label>
      </div>
      <p class="m"><button class="lnk sm" id="inv-reset">Скинути всі фільтри</button></p>
    </details>
    <div class="frm" style="margin:0 0 8px"><span class="m" id="inv-count"></span><span style="flex:1"></span>
      <button class="btn" id="inv-csv">CSV</button><button class="btn p" id="inv-xlsx">Завантажити Excel</button><button class="btn" id="inv-lock">Закрити розділ</button></div>
    <div id="inv-list" class="inv-list"></div>
    <p class="m">Джерела: SEC Form ADV — ${(c["SEC Form ADV"] || 0).toLocaleString("uk-UA")}, реєстр ESMA — ${(c["ESMA register"] || 0).toLocaleString("uk-UA")}, Wikidata — ${(c.Wikidata || 0).toLocaleString("uk-UA")}. Оновлено ${esc(data.built)}; база оновлюється щотижня.</p>`;
  list();
}
function list() {
  const v = filtered();
  $("#inv-count").textContent = `${v.length.toLocaleString("uk-UA")} з ${data.items.length.toLocaleString("uk-UA")} інвесторів`;
  for (const [k, , f] of HAS) { const el = document.querySelector(`[data-cnt="${k}"]`); if (el) el.textContent = v.filter(f).length.toLocaleString("uk-UA"); }
  $("#inv-list").innerHTML = v.slice(0, shown).map(r => {
    const site = r.site ? `<a href="https://${esc(r.site)}" target="_blank" rel="noopener">${esc(r.site)}</a>` : "";
    const fund = (r.funds || [])[0];
    const nd = (r.deals || []).length, np = (r.web?.portfolio || []).length;
    return `<div class="inv-row"><div><button class="lnk inv-open" data-inv="${esc(r.name)}"><b>${esc(r.name)}</b></button>${fund ? ` <span class="multi" title="${esc(fund.detail)}">свіжий фонд ${esc(fund.date)}</span>` : ""}
      <div class="m">${esc(r.type)}${r.focus && r.focus !== "Інше або невідомо" ? ` · <span class="tagit">${esc(r.focus)}</span>` : ""}${r.services_focus ? ` · <span class="tagit">IT-послуги</span>` : ""}</div>
      ${nd || np ? `<div class="m">${nd ? `угод: ${nd}` : ""}${nd && np ? " · " : ""}${np ? `у портфелі на сайті: ${np}` : ""}</div>` : ""}</div>
      <div><span>${esc([r.city, r.country].filter(Boolean).join(", "))}</span><div class="m">${site}</div></div>
      <div class="num">${esc(money(r.aum_usd_m))}${r.founded ? `<div class="m">з ${esc(r.founded)}</div>` : ""}</div>
      <div class="m">${(r.sources || []).map(s => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.src)} ↗</a>`).join(" · ")}${fund ? ` · <a href="${esc(fund.url)}" target="_blank" rel="noopener">Form D ↗</a>` : ""}</div></div>`;
  }).join("") + (v.length > shown ? `<button class="btn" id="inv-more" style="margin-top:12px">Показати ще ${Math.min(500, v.length - shown)}</button>` : "");
}
const last = r => [...(r.deals || []).map(d => d.date), ...(r.funds || []).map(f => f.date)].sort().pop() || "";
const fld = (k, v, src, href) => v ? `<div class="fld${String(v).length > 60 ? " wide" : ""}"><div class="m">${esc(k)}</div><div>${href ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(v)}</a>` : esc(v)}</div>${src ? `<span class="srcl">${esc(src)}</span>` : ""}</div>` : "";
const gs = q => "https://www.google.com/search?q=" + encodeURIComponent(q);
function card(name) {
  const r = data.items.find(x => x.name === name); if (!r) return;
  const w = r.web || {}, src0 = (r.sources || [])[0]?.src || "";
  const deals = [...(r.deals || [])].sort((a, b) => String(b.date).localeCompare(String(a.date)));
  const li = (w.social || []).find(u => u.includes("linkedin"));
  const plain = r.name.replace(/[,.]?\s+(llc|l\.?p\.?|inc\.?|ltd\.?|gmbh|ag|sa|s\.a\.|sarl|s\.à r\.l\.|bv|b\.v\.|ab|as|oy|plc)\.?$/i, "");
  $("#inv-card-body").innerHTML = `<div class="ch"><div><h3>${esc(r.name)}</h3><p class="m">${esc(r.type)}${r.focus ? ` · ${esc(r.focus)}` : ""}${r.services_focus ? " · інвестує в IT-послуги" : ""}</p></div></div>
    ${w.desc ? `<p class="desc">${esc(w.desc)} <span class="srcl">сайт компанії</span></p>` : ""}
    <h4>Профіль</h4><div class="fgrid">
      ${fld("Сайт", r.site, "", r.site ? "https://" + r.site : "")}
      ${fld("Офіс", r.address || [r.city, r.country].filter(Boolean).join(", "), src0)}
      ${fld("Країна", r.country, src0)}
      ${fld("Активи під управлінням", money(r.aum_usd_m), "SEC Form ADV")}
      ${fld("Заснована", r.founded, "Wikidata")}
      ${fld("Регулятор", r.regulator, "ESMA")}
      ${fld("LEI", r.lei, "ESMA", r.lei ? "https://search.gleif.org/#/record/" + r.lei : "")}
      ${fld("Ознаки фокусу на сайті", (r.evidence || []).join(", "), "сайт компанії")}
    </div>
    <h4>Угоди з новин <span class="m">(${deals.length})</span></h4>
    ${deals.length ? `<table class="tbl"><thead><tr><th>Дата</th><th>Компанія</th><th>Раунд / тип</th><th>Сума</th><th>Джерело</th></tr></thead><tbody>${deals.map(d => `<tr><td>${esc(d.date)}</td><td>${esc(d.company)}</td><td>${esc(d.round)}</td><td class="num">${esc(d.amount)}</td><td><a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.src || "новина")} ↗</a></td></tr>`).join("")}</tbody></table>`
      : `<p class="m">Угод у новинах поки не знайдено: радар додає їх щотижня із заголовків про раунди й купівлі («… led by …», «… acquires …»).</p>`}
    <p class="m"><a href="${gs(`"${plain}" ("led by" OR "invests in" OR acquires OR "investment from")`)}" target="_blank" rel="noopener">Знайти всі угоди в Google ↗</a> · <a href="${gs(`"${plain}" portfolio site:crunchbase.com OR site:pitchbook.com OR site:dealroom.co`)}" target="_blank" rel="noopener">Профіль у Crunchbase / PitchBook / Dealroom ↗</a></p>
    ${(r.funds || []).length ? `<h4>Свіжі фонди (SEC Form D)</h4><ul class="sl">${r.funds.map(f => `<li><b>${esc(f.name)}</b> <span class="m">· ${esc(f.date)}</span><br>${esc(f.detail)} <a class="m" href="${esc(f.url)}" target="_blank" rel="noopener">відкрити ↗</a></li>`).join("")}</ul>` : ""}
    <h4>Портфель із сайту <span class="m">(${(w.portfolio || []).length})</span></h4>
    ${(w.portfolio || []).length ? `<div class="roles">${w.portfolio.map(n => `<span class="chip">${esc(n)}</span>`).join("")}</div>` : `<p class="m">${w.checked ? "Сторінку портфеля на сайті не знайдено." : "Сайт ще не перевірено: це відбувається під час щотижневого оновлення."}</p>`}
    ${w.portfolio_url ? `<p class="m"><a href="${esc(w.portfolio_url)}" target="_blank" rel="noopener">Сторінка портфеля ↗</a> · назви взято з посилань і логотипів, без років і сум</p>` : ""}
    <h4>Контакти</h4><div class="fgrid">
      ${fld("Загальна пошта", (w.emails || []).join(", "), "сайт компанії")}
      ${fld("Телефон офісу", (w.phones || []).join(", "), "сайт компанії")}
      ${fld("Форма зворотного зв’язку", w.form_url ? "відкрити форму" : "", "сайт компанії", w.form_url)}
      ${fld("Форма для пітчу / заявки", w.pitch_url ? "подати заявку" : "", "сайт компанії", w.pitch_url)}
      ${fld("Сторінка контактів", w.contact_url ? "відкрити" : "", "сайт компанії", w.contact_url)}
      ${fld("LinkedIn компанії", li ? "відкрити" : "", "сайт компанії", li)}
    </div>
    <div class="roles" style="margin-top:10px"><a href="${gs(`site:linkedin.com/in "${plain}" (Partner OR "Managing Director" OR Principal OR "Investment Director")`)}" target="_blank" rel="noopener">Знайти партнерів у LinkedIn ↗</a>
      <a href="${gs(`site:linkedin.com/in "${plain}" ("Head of Platform" OR "Portfolio Operations" OR "Operating Partner")`)}" target="_blank" rel="noopener">Хто працює з портфелем ↗</a></div>
    <p class="m">Публікуємо лише загальні адреси й телефон, які фірма сама розмістила на своєму сайті. Особисті пошти людей не збираємо: для партнерів — пошук LinkedIn.</p>
    <h4>Джерела</h4><p class="m">${(r.sources || []).map(s => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.src)} ↗</a>`).join(" · ")}${w.checked ? ` · сайт перевірено ${esc(w.checked)}` : ""}</p>`;
  $("#inv-card").hidden = false; document.body.style.overflow = "hidden";
  if (!r.site) siteLookup(plain).then(d => { if (d && $("#inv-card-body h3")?.textContent === r.name)
    $("#inv-card-body .fgrid").insertAdjacentHTML("afterbegin", fld("Сайт", d, "Clearbit (точний збіг назви)", "https://" + d)); });
}
async function siteLookup(name) {
  try {
    const n = name.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
    const j = await (await fetch("https://autocomplete.clearbit.com/v1/companies/suggest?" + new URLSearchParams({query: name}))).json();
    const doms = [...new Set((j || []).filter(x => x.domain && x.name.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim() === n).map(x => x.domain))];
    return doms.length === 1 ? doms[0] : "";
  } catch (e) { return ""; }
}
document.body.insertAdjacentHTML("beforeend", `<div id="inv-card" hidden role="dialog" aria-modal="true" aria-label="Картка інвестора"><div class="cbox"><button class="xbtn" id="inv-card-x" aria-label="Закрити">×</button><div id="inv-card-body"></div></div></div>`);
document.addEventListener("click", e => {
  if (e.target.id === "inv-card" || e.target.id === "inv-card-x") { $("#inv-card").hidden = true; document.body.style.overflow = ""; }
});
document.addEventListener("keydown", e => { if (e.key === "Escape" && !$("#inv-card").hidden) { $("#inv-card").hidden = true; document.body.style.overflow = ""; } });
function rows() {
  return [["Назва", "Тип", "Фокус", "IT-послуги", "Регіон", "Країна", "Місто / адреса", "Сайт", "Опис", "Активи, $ млн", "Заснована", "Регулятор", "LEI",
    "Угоди (дата · компанія · раунд · сума)", "Портфель із сайту", "Сторінка портфеля", "Загальна пошта", "Телефон офісу", "Форма зв’язку", "Форма пітчу", "Сторінка контактів", "LinkedIn компанії", "Свіжий фонд", "Дата фонду", "Джерела"]]
    .concat(filtered().map(r => { const f = (r.funds || [])[0] || {}, w = r.web || {};
      return [r.name, r.type, r.focus || "", (r.services_focus || []).join(", "), r.region, r.country, r.address || r.city || "", r.site ? "https://" + r.site : "", w.desc || "", r.aum_usd_m || "", r.founded || "", r.regulator || "", r.lei || "",
        (r.deals || []).map(d => [d.date, d.company, d.round, d.amount].filter(Boolean).join(" · ")).join("\n"), (w.portfolio || []).join(", "), w.portfolio_url || "",
        (w.emails || []).join(", "), (w.phones || []).join(", "), w.form_url || "", w.pitch_url || "", w.contact_url || "", (w.social || []).find(u => u.includes("linkedin")) || "", f.name || "", f.date || "", (r.sources || []).map(s => `${s.src}: ${s.url}`).join("\n")]; }));
}
function save(blob, name) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000); }
async function exportFile(fmt) {
  const t = rows(), name = `signal-radar-investors-${new Date().toISOString().slice(0, 10)}`;
  if (fmt === "csv") { const q = v => { v = String(v ?? ""); return /[",\n;]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v; };
    return save(new Blob(["﻿" + t.map(r => r.map(q).join(",")).join("\r\n")], {type: "text/csv;charset=utf-8"}), name + ".csv"); }
  if (!window.XLSX || !window.XLSX.writeFile) await new Promise((ok, no) => { const s = document.createElement("script"); s.src = "https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"; s.onload = ok; s.onerror = no; document.head.appendChild(s); });
  const X = window.XLSX, ws = X.utils.aoa_to_sheet(t);
  ws["!cols"] = t[0].map(h => ({wch: /Назва|Свіжий фонд|Джерела/.test(h) ? 40 : /Сайт|Тип/.test(h) ? 30 : 14}));
  ws["!autofilter"] = {ref: X.utils.encode_range({s: {r: 0, c: 0}, e: {r: t.length - 1, c: t[0].length - 1}})};
  const wb = X.utils.book_new(); X.utils.book_append_sheet(wb, ws, "Інвестори"); X.writeFile(wb, name + ".xlsx", {compression: true});
}

root.addEventListener("submit", e => { if (e.target.id === "inv-form") { e.preventDefault(); const p = $("#inv-pass").value.trim(); if (p) open(p, $("#inv-rem").checked); } });
root.addEventListener("input", e => {
  const id = e.target.id, map = {"inv-q": "q", "inv-amin": "aumMin", "inv-amax": "aumMax", "inv-ymin": "yMin", "inv-ymax": "yMax"};
  if (map[id]) { st[map[id]] = e.target.value; shown = 100; list(); }
});
root.addEventListener("change", e => {
  const id = e.target.id;
  if (id === "inv-region") st.region = e.target.value; else if (id === "inv-type") st.type = e.target.value;
  else if (id === "inv-country") st.country = e.target.value; else if (id === "inv-sort") st.sort = e.target.value;
  else if (id === "inv-fund") st.fund = e.target.checked; else if (id === "inv-it") st.it = e.target.checked;
  else if (id === "inv-focus") st.focus = e.target.value; else if (id === "inv-reg") st.reg = e.target.value;
  else if (e.target.dataset.has) { e.target.checked ? st.has.add(e.target.dataset.has) : st.has.delete(e.target.dataset.has); }
  else return;
  shown = 100; list();
});
root.addEventListener("click", e => {
  const id = e.target.id;
  const o = e.target.closest(".inv-open"); if (o) { card(o.dataset.inv); return; }
  if (id === "inv-more") { shown += 500; list(); }
  else if (id === "inv-reset") { e.preventDefault(); Object.assign(st, {q: "", region: "", type: "", country: "", focus: "", reg: "", fund: false, it: false, has: new Set(), aumMin: "", aumMax: "", yMin: "", yMax: ""}); shown = 100; render(); }
  else if (id === "inv-csv") exportFile("csv");
  else if (id === "inv-xlsx") exportFile("xlsx").catch(er => $("#inv-count").textContent = "Не вдалося створити Excel: " + er.message);
  else if (id === "inv-lock") { try { localStorage.removeItem(LS); } catch (er) {} data = null; key = null; locked(); }
});
(async () => {
  meta = await loadMeta();
  if (!meta) { root.innerHTML = `<p class="m">База інвесторів ще формується: вона з’явиться тут після першого зашифрованого оновлення.</p>`; return; }
  let p = ""; try { p = localStorage.getItem(LS) || ""; } catch (e) {}
  if (p) open(p, true); else locked();
})();
}
