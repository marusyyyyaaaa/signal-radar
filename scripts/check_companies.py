#!/usr/bin/env python3
"""Server-side company check, run by the "Check companies" workflow when someone opens an issue
titled "Check: ...". Reads company names from the issue body (one per line, "- " bullets allowed),
finds every current signal per company (Google News, openFDA recalls and 510(k), ClinicalTrials.gov,
plus what the radar already knows), writes data/checks/issue-<n>.json, updates data/checks/index.json
and prints a Markdown summary for the issue comment."""
import json, os, re, sys, time, urllib.parse, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect as C
import sources_extra as X

ROOT = C.ROOT
LABEL = {"funding": "Раунд", "ma": "M&A", "leadership": "Зміна керівництва", "fda_recall": "Відкликання", "cyber": "Інцидент / вразливість",
         "regulation": "Регуляторика", "product": "Запуск продукту", "partner": "Партнерство", "platform": "Зміна платформи",
         "expansion": "Розширення", "hiring": "Найм", "layoffs": "Скорочення", "warning": "Попередження регулятора", "breach": "Витік / злам", "outage": "Збій сервісу", "ipo": "IPO", "sunset": "Закриття платформи", "market_entry": "Вихід на новий ринок", "fda_510k": "Новий 510(k)", "trial": "Нове клін. дослідження"}


def norm(s):
    s = re.sub(r"\b(inc|llc|ltd|gmbh|ag|sa|bv|plc|corp|corporation|co|company|limited|holdings?|group)\b\.?", "", (s or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def names_from(body):
    out = []
    for line in (body or "").splitlines():
        line = re.sub(r"^\s*[-*•\d.)]+\s*", "", line).strip()
        if not line or len(line) > 80 or line.lower().startswith(("сделай", "период", "зроби", "період", "перевір", "check", "проверь", "please")):
            continue
        out.extend([p.strip() for p in line.split(";") if p.strip()])
    return list(dict.fromkeys(out))[:150]


def known(name):
    n, out = norm(name), []
    for f in ("auto.json", "curated.json", "research.json"):
        try:
            for it in json.load(open(os.path.join(ROOT, "data", f), encoding="utf-8")).get("items", []):
                m = norm(it.get("company"))
                if m and n and (m == n or n in m or (len(n) > 4 and m in n)) and not it.get("news"):
                    out.append({"type": it.get("signal"), "label": LABEL.get(it.get("signal"), it.get("signal")), "date": it.get("date"),
                                "text": it.get("detail"), "url": it.get("url"), "src": "База радара"})
        except Exception:
            pass
    return out


def check(name, days):
    sig, errs = known(name), []
    a = (C.TODAY - dt.timedelta(days=days))
    q = urllib.parse.quote('"' + name.replace('"', "") + '"')
    try:
        seen = set()
        keys = [w for w in norm(name).split() if len(w) >= 3] or [norm(name)]
        for n in C.gnews(f'"{name}"', days=min(days, 365), limit=60):
            k = n["title"].lower()[:70]
            t = C.classify(n["title"])
            if k in seen or t == "news" or keys[0] not in n["title"].lower():
                continue
            seen.add(k)
            sig.append({"type": t, "label": LABEL.get(t, t), "date": n["date"], "text": n["title"], "url": n["url"], "src": n["source"] or "Google News"})
    except Exception as e:
        errs.append(f"Новини: {e}")
    for kind, field, fld in (("recall", "recalling_firm", "event_date_initiated"), ("510k", "applicant", "decision_date")):
        try:
            url = f"https://api.fda.gov/device/{kind}.json?search={field}:{q}+AND+{fld}:[{a:%Y%m%d}+TO+{C.TODAY:%Y%m%d}]&limit=50"
            for r in C.jget(url).get("results", []):
                if kind == "recall":
                    sig.append({"type": "fda_recall", "label": "Відкликання FDA", "date": C.iso(r.get("event_date_initiated")),
                                "text": f"{r.get('product_res_number','')}: {(r.get('reason_for_recall') or '')[:200]}",
                                "url": f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id={r.get('cfres_id','')}", "src": "openFDA"})
                else:
                    sig.append({"type": "fda_510k", "label": "Новий 510(k)", "date": C.iso(r.get("decision_date")),
                                "text": f"{r.get('k_number')}: {r.get('device_name')}",
                                "url": f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID={r.get('k_number')}", "src": "openFDA"})
        except Exception as e:
            errs.append(f"openFDA {kind}: {e}")
    try:
        params = {"query.spons": name, "filter.advanced": f"AREA[StudyFirstPostDate]RANGE[{a.isoformat()},MAX]", "pageSize": "30",
                  "fields": "NCTId,BriefTitle,LeadSponsorName,StudyFirstPostDate"}
        for s in C.jget("https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(params)).get("studies", []):
            p = s.get("protocolSection", {})
            nct = p.get("identificationModule", {}).get("nctId", "")
            sig.append({"type": "trial", "label": "Нове клін. дослідження", "date": p.get("statusModule", {}).get("studyFirstPostDateStruct", {}).get("date", ""),
                        "text": f"{nct}: {p.get('identificationModule', {}).get('briefTitle', '')}", "url": f"https://clinicaltrials.gov/study/{nct}", "src": "ClinicalTrials.gov"})
    except Exception as e:
        errs.append(f"ClinicalTrials.gov: {e}")
    try:
        j = X.ats_jobs(name)
        if j:
            sig.append({"type": "hiring", "label": "Найм", "date": C.TODAY.isoformat(), "text": X.hiring_text(j), "url": j["url"], "src": f"Кар'єрна сторінка ({j['ats']})"})
    except Exception as e:
        errs.append(f"Вакансії: {e}")
    try:
        nws = X.site_news(name)
        if nws:
            for h in nws["headlines"][:4]:
                t = C.classify(h)
                sig.append({"type": t if t != "news" else "news", "label": LABEL.get(t, "Новина на сайті компанії"), "date": C.TODAY.isoformat(), "text": h, "url": nws["page"], "src": "Сайт компанії"})
    except Exception as e:
        errs.append(f"Сайт компанії: {e}")
    uniq, seen = [], set()
    for s in sorted(sig, key=lambda x: str(x.get("date")), reverse=True):
        k = (s["type"], str(s["text"])[:50].lower())
        if k not in seen:
            seen.add(k)
            uniq.append(s)
    return {"name": name, "signals": uniq, "errors": errs}


def main():
    num = os.environ.get("ISSUE_NUMBER", "0")
    body = os.environ.get("ISSUE_BODY", "")
    title = os.environ.get("ISSUE_TITLE", "")
    m = re.search(r"(?:последние|останні) (\d+)", body)
    days = int(m.group(1)) if m else 90
    names = names_from(body)
    if not names and ":" in title:
        names = [p.strip() for p in title.split(":", 1)[1].split(";") if p.strip()]
    res = []
    for n in names:
        res.append(check(n, days))
        time.sleep(3)
    os.makedirs(os.path.join(ROOT, "data", "checks"), exist_ok=True)
    doc = {"issue": int(num), "created": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "days": days, "companies": res}
    json.dump(doc, open(os.path.join(ROOT, "data", "checks", f"issue-{num}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    idx_p = os.path.join(ROOT, "data", "checks", "index.json")
    try:
        idx = json.load(open(idx_p, encoding="utf-8"))
    except Exception:
        idx = {"checks": []}
    idx["checks"] = [c for c in idx["checks"] if c["issue"] != int(num)]
    idx["checks"].insert(0, {"issue": int(num), "created": doc["created"], "file": f"data/checks/issue-{num}.json",
                             "companies": [r["name"] for r in res], "withSignals": sum(1 for r in res if r["signals"])})
    idx["checks"] = idx["checks"][:60]
    json.dump(idx, open(idx_p, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    lines = [f"**Signal Radar: перевірено {len(res)} компаній за останні {days} днів.** Результати також на сайті: https://marusyyyyaaaa.github.io/signal-radar/#tool", ""]
    for r in res:
        if not r["signals"]:
            lines.append(f"- **{r['name']}**: нових сигналів немає")
            continue
        lines.append(f"- **{r['name']}**: {len(r['signals'])} сигналів")
        for s in r["signals"][:6]:
            lines.append(f"  - {s['label']} · {s['date']} · [{str(s['text'])[:110]}]({s['url']})")
        if r["errors"]:
            lines.append(f"  - _недоступно: {'; '.join(r['errors'])}_")
    open(os.path.join(ROOT, "check-summary.md"), "w", encoding="utf-8").write("\n".join(lines)[:60000])


if __name__ == "__main__":
    main()
