#!/usr/bin/env python3
"""Signal Radar collector.

Runs in GitHub Actions every few hours. Pulls fresh buying signals from free,
official sources, scores them against CHI's ICP matrix and upserts them into
data/auto.json. Every source is independent: one failing source never stops
the others. Standard library only.
"""
import json, os, re, sys, time, gzip, datetime as dt, urllib.request, urllib.parse, urllib.error
import xml.etree.ElementTree as ET
from html import unescape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUTO = os.path.join(ROOT, "data", "auto.json")
UA = "Mozilla/5.0 (compatible; SignalRadar/1.0; +https://marusyyyyaaaa.github.io/signal-radar/)"
SEC_UA = os.environ.get("SEC_UA") or "CHI Software Signal Radar marusyyyyaaaa@users.noreply.github.com"
TODAY = dt.date.today()
KEEP_DAYS = 120
log = []


def http(url, data=None, headers=None, timeout=40, empty_on_404=None, retries=1):
    h = {"User-Agent": UA, "Accept": "application/json, text/xml, */*", "Accept-Encoding": "gzip"}
    if "sec.gov" in url:
        h.update({"User-Agent": SEC_UA, "Host": urllib.parse.urlparse(url).netloc})
    h.update(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=body, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404 and empty_on_404 is not None:
                return empty_on_404  # openFDA answers 404 when nothing matches
            if e.code in (429, 502, 503) and attempt < retries:
                time.sleep(25)
                continue
            raise


def jget(url, **kw):
    if "api.fda.gov" in url:
        kw.setdefault("empty_on_404", '{"results": []}')
    return json.loads(http(url, **kw))


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s[:60] or "x"


def iso(d):
    """Accepts YYYYMMDD / YYYY-MM-DD / RFC822, returns YYYY-MM-DD or ''."""
    if not d:
        return ""
    d = str(d).strip()
    if re.fullmatch(r"\d{8}", d):
        return f"{d[:4]}-{d[4:6]}-{d[6:]}"
    if re.match(r"\d{4}-\d{2}-\d{2}", d):
        return d[:10]
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z", "%Y%m%dT%H%M%SZ"):
        try:
            return dt.datetime.strptime(d, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def fresh(date_s, base, half_life=30):
    try:
        age = (TODAY - dt.date.fromisoformat(date_s)).days
    except Exception:
        age = 30
    return max(5, round(base * (0.5 ** (max(age, 0) / half_life))))


BIG = re.compile(r"\b(philips|siemens|medtronic|ge |general electric|abbott|baxter|boston scientific|"
                 r"johnson|stryker|canon|fujifilm|samsung|lg |mindray|united imaging|roche|novartis|pfizer|"
                 r"bosch|schneider|abb|honeywell|rockwell|emerson|jpmorgan|goldman|morgan stanley|ubs|blackrock)", re.I)


def size_hint(name):
    return "enterprise" if BIG.search(name or "") else ""


def lead(src, seg, icp, company, signal, date, detail, url, angle, base):
    date = iso(date) or TODAY.isoformat()
    sz = size_hint(company)
    score = fresh(date, base) - (18 if sz == "enterprise" else 0)
    return {
        "id": f"{src}:{slug(company)}:{slug(detail)[:30]}",
        "company": company.strip(), "seg": seg, "icp": icp, "signal": signal,
        "date": date, "detail": detail.strip()[:300], "url": url, "angle": angle,
        "score": max(1, min(99, score)), "size": sz, "source": src, "auto": True,
    }


def fda_all(url, cap=1000):
    """openFDA returns at most 100 rows per call; page with skip."""
    out, skip = [], 0
    while skip < cap:
        rows = jget(f"{url}&limit=100&skip={skip}").get("results", [])
        out += rows
        if len(rows) < 100:
            break
        skip += 100
    return out


def window(days):
    return (TODAY - dt.timedelta(days=days)), TODAY


# ---------------------------------------------------------------- sources

def openfda_recalls():
    a, b = window(120)
    out = []
    for q, sig, ang, base in [
        ("root_cause_description:software", "fda_recall",
         "Отзыв из-за ПО: предложить FDA Cyber & Software Gap Review (2 недели, fix price)", 92),
        ("reason_for_recall:cybersecurity", "cyber",
         "Киберуязвимость устройства: SBOM, threat model, secure boot, OTA", 95),
    ]:
        url = ("https://api.fda.gov/device/recall.json?search=" + q +
               f"+AND+event_date_initiated:[{a:%Y%m%d}+TO+{b:%Y%m%d}]")
        try:
            for r in fda_all(url):
                firm = r.get("recalling_firm") or ""
                if not firm:
                    continue
                cid = r.get("cfres_id") or ""
                link = (f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm?id={cid}"
                        if cid else "https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfRES/res.cfm")
                prod = (r.get("product_description") or "").split("\n")[0][:140]
                out.append(lead("openfda", "healthtech", "HLT-1", firm, sig, r.get("event_date_initiated"),
                                f"Отзыв {r.get('product_res_number','')}: {prod}", link, ang, base))
        except Exception as e:
            log.append(f"openfda recall {q}: {e}")
    return out


def openfda_510k():
    a, b = window(90)
    q = ("(advisory_committee:RA+OR+device_name:software+OR+device_name:algorithm+OR+"
         "device_name:artificial+OR+device_name:wearable+OR+device_name:remote)")
    url = (f"https://api.fda.gov/device/510k.json?search={q}+AND+decision_date:[{a:%Y%m%d}+TO+{b:%Y%m%d}]")
    out = []
    try:
        for r in fda_all(url, 600):
            k = r.get("k_number", "")
            out.append(lead("openfda", "healthtech", "HLT-1", r.get("applicant", ""), "fda_510k",
                            r.get("decision_date"), f"510(k) {k}: {r.get('device_name','')}",
                            f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID={k}",
                            "После клиранса: масштаб, интеграции, companion app, пакет валидации AI", 82))
    except Exception as e:
        log.append(f"openfda 510k: {e}")
    return out


def cisa():
    out = []
    feeds = [
        ("https://www.cisa.gov/cybersecurity-advisories/ics-medical-advisories.xml", "healthtech", "HLT-1",
         "Публичная уязвимость в медустройстве: gap review, SBOM, патч-процесс для FDA", 94),
        ("https://www.cisa.gov/cybersecurity-advisories/ics-advisories.xml", "industrial", "IND-1",
         "Публичная уязвимость в прошивке: Embedded & CRA review, secure boot, OTA, vulnerability handling", 88),
    ]
    for url, seg, icp, ang, base in feeds:
        try:
            root = ET.fromstring(http(url))
            for it in root.iter("item"):
                title = unescape(it.findtext("title") or "")
                desc = unescape(re.sub("<[^>]+>", " ", it.findtext("description") or ""))
                m = re.search(r"Vendor:\s*([^\n\r]+?)\s{2,}|Vendor:\s*([A-Za-z0-9&.,' -]{2,60})", desc)
                vendor = (m.group(1) or m.group(2)).strip() if m else title.split(" ")[0]
                out.append(lead("cisa", seg, icp, vendor, "cyber", it.findtext("pubDate"),
                                f"CISA advisory: {title}", it.findtext("link") or url, ang, base))
        except Exception as e:
            log.append(f"cisa {url}: {e}")
    return out


def clinicaltrials():
    a, _ = window(21)
    out = []
    for term, icp, seg_ang in [
        ("AREA[InterventionType]DEVICE", "HLT-1", "Новое исследование устройства: данные, companion app, удалённый мониторинг"),
        ("(artificial intelligence OR machine learning OR digital OR software)", "HLT-3",
         "Цифровое/AI-исследование: data platform, workflow automation, порталы"),
    ]:
        params = {
            "filter.advanced": f"AREA[StudyFirstPostDate]RANGE[{a.isoformat()},MAX] AND AREA[LeadSponsorClass]INDUSTRY",
            "query.term": term, "pageSize": "100",
            "fields": "NCTId,BriefTitle,LeadSponsorName,StudyFirstPostDate",
        }
        try:
            studies, token = [], None
            for _ in range(4):
                if token:
                    params["pageToken"] = token
                data = jget("https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(params))
                studies += data.get("studies", [])
                token = data.get("nextPageToken")
                if not token:
                    break
            for s in studies:
                p = s.get("protocolSection", {})
                sp = p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", "")
                nct = p.get("identificationModule", {}).get("nctId", "")
                ttl = p.get("identificationModule", {}).get("briefTitle", "")
                d = p.get("statusModule", {}).get("studyFirstPostDateStruct", {}).get("date", "")
                out.append(lead("ctgov", "healthtech", icp, sp, "trial", d, f"{nct}: {ttl}",
                                f"https://clinicaltrials.gov/study/{nct}", seg_ang, 64))
        except Exception as e:
            log.append(f"clinicaltrials {icp}: {e}")
    return out


def nih_sbir():
    a, b = window(60)
    body = {
        "criteria": {
            "award_notice_date": {"from_date": a.isoformat(), "to_date": b.isoformat()},
            "activity_codes": ["R43", "R44", "R41", "R42", "U44", "SB1"],
            "advanced_text_search": {"operator": "or", "search_field": "projecttitle,terms",
                                     "search_text": "software artificial intelligence machine learning device wearable platform"},
        },
        "include_fields": ["Organization", "ProjectTitle", "AwardAmount", "AwardNoticeDate", "ApplId"],
        "limit": 250,
    }
    out = []
    try:
        for r in jget("https://api.reporter.nih.gov/v2/projects/search", data=body).get("results", []):
            org = (r.get("organization") or {}).get("org_name", "")
            amt = r.get("award_amount") or 0
            out.append(lead("nih", "healthtech", "HLT-3", org.title(), "grant", r.get("award_notice_date"),
                            f"NIH SBIR/STTR ${amt:,.0f}: {r.get('project_title','')}",
                            f"https://reporter.nih.gov/project-details/{r.get('appl_id','')}",
                            "Малая компания с грантом на разработку: нужна инженерная команда под проект", 78))
    except Exception as e:
        log.append(f"nih: {e}")
    return out


FORM_D_MAP = {
    "Biotechnology": ("healthtech", "HLT-3"), "Pharmaceuticals": ("healthtech", "HLT-3"),
    "Other Health Care": ("healthtech", "HLT-1"), "Hospitals and Physicians": ("healthtech", "HLT-1"),
    "Health Insurance": ("healthtech", "HLT-1"),
    "Commercial Banking": ("fintech", "FIN-1"), "Investment Banking": ("fintech", "FIN-1"),
    "Other Banking and Financial Services": ("fintech", "FIN-1"), "Insurance": ("fintech", "FIN-1"),
    "Investing": ("fintech", "FIN-1"),
    "Manufacturing": ("industrial", "IND-1"), "Electric Utilities": ("industrial", "IND-1"),
    "Energy Conservation": ("industrial", "IND-1"), "Other Energy": ("industrial", "IND-1"),
    "Environmental Services": ("industrial", "IND-1"),
    "Computers": ("partners", "PRT"), "Telecommunications": ("partners", "PRT"),
    "Other Technology": ("partners", "PRT"),
}


def sec_form_d(max_docs=220):
    out, seen = [], 0
    for back in range(0, 5):
        day = TODAY - dt.timedelta(days=back)
        if day.weekday() >= 5:
            continue
        q = (day.month - 1) // 3 + 1
        idx = f"https://www.sec.gov/Archives/edgar/daily-index/{day.year}/QTR{q}/form.{day:%Y%m%d}.idx"
        try:
            text = http(idx)
        except Exception as e:
            log.append(f"sec idx {day}: {e}")
            continue
        for line in text.splitlines():
            if not line.startswith("D ") or line.startswith("D/A"):
                continue
            m = re.search(r"edgar/data/(\d+)/(\d{10}-\d{2}-\d{6})\.txt", line)
            if not m or seen >= max_docs:
                continue
            cik, acc = m.group(1), m.group(2)
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/primary_doc.xml"
            seen += 1
            time.sleep(0.15)
            try:
                x = ET.fromstring(http(url))
            except Exception:
                continue
            g = lambda p: (x.findtext(p) or "").strip()
            name = g(".//primaryIssuer/entityName")
            ind = g(".//industryGroup/industryGroupType")
            fund = g(".//industryGroup/investmentFundInfo/investmentFundType")
            total = g(".//offeringSalesAmounts/totalOfferingAmount")
            sold = g(".//offeringSalesAmounts/totalAmountSold")
            country = g(".//primaryIssuer/issuerAddress/stateOrCountryDescription")
            try:
                amount = float(total) if total and total.lower() != "indefinite" else float(sold or 0)
            except ValueError:
                amount = 0
            if ind == "Pooled Investment Fund":
                if fund != "Venture Capital Fund" or amount < 20e6:
                    continue
                seg, icp = "partners", "PRT"
                ang = "Новый венчурный фонд: портфелю после раундов нужны команды. Партнёрство с фондом"
                base = 70
            elif ind in FORM_D_MAP:
                if amount < 2e6:
                    continue
                seg, icp = FORM_D_MAP[ind]
                ang = {"partners": "Свежие деньги у tech-компании: аутстафф или выделенная команда",
                       "fintech": "Свежий раунд: платформа, данные, модернизация",
                       "healthtech": "Свежий раунд: инженерная команда под продукт",
                       "industrial": "Свежий раунд: embedded, IoT, данные с оборудования"}[seg]
                base = 76
            else:
                continue
            amt = f"${amount/1e6:,.1f}M" if amount else "сумма не указана"
            out.append(lead("sec", seg, icp, name.title() if name.isupper() else name, "funding",
                            day.isoformat(), f"SEC Form D: {ind}{' / ' + fund if fund else ''}, {amt}, {country}",
                            f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=D",
                            ang, base))
    return out


def ted_awards():
    """EU contract awards for IT services: winners are agencies that just got work -> partner / outstaff."""
    a, _ = window(10)
    q = (f"classification-cpv IN (72000000 72200000 72212000 48000000) AND publication-date>={a:%Y%m%d} "
         f"AND notice-type IN (can-standard can-social can-modif)")
    out = []
    for fields in (["publication-number", "notice-title", "buyer-name", "winner-name", "publication-date",
                    "buyer-country", "total-value"],
                   ["publication-number", "notice-title", "buyer-name", "winner-name", "publication-date"]):
        try:
            data = {"notices": []}
            for page in range(1, 4):
                part = jget("https://api.ted.europa.eu/v3/notices/search",
                            data={"query": q, "fields": fields, "limit": 100, "page": page,
                                  "scope": "ACTIVE", "paginationMode": "PAGE_NUMBER"})
                data["notices"] += part.get("notices", [])
                if len(part.get("notices", [])) < 100:
                    break
            break
        except Exception as e:
            log.append(f"ted ({len(fields)} fields): {e}")
            data = None
    if not data:
        return out

    def first(v):
        if isinstance(v, dict):
            v = v.get("eng") or v.get("ENG") or next(iter(v.values()), "")
        if isinstance(v, list):
            v = v[0] if v else ""
        return str(v or "")

    for n in data.get("notices", []):
        winners = n.get("winner-name") or []
        if isinstance(winners, dict):
            winners = [w for vals in winners.values() for w in (vals if isinstance(vals, list) else [vals])]
        pub = first(n.get("publication-number"))
        title = first(n.get("notice-title"))
        buyer = first(n.get("buyer-name"))
        for w in list(dict.fromkeys(winners))[:3]:
            out.append(lead("ted", "partners", "PRT", str(w), "tender_win", n.get("publication-date"),
                            f"Выиграл госконтракт ЕС: {title[:120]} (заказчик: {buyer[:60]})",
                            f"https://ted.europa.eu/en/notice/-/detail/{pub}",
                            "Агентство только что выиграло контракт: предложить аутстафф / субподряд под сроки", 74))
    return out


GDELT_QUERIES = [
    ("fintech", "FIN-1", "platform", '("core banking" OR "wealth platform" OR custodian) (migration OR "selects" OR replaces)',
     "Смена платформы: Wealth Platform Health Check и миграция без простоя"),
    ("fintech", "FIN-1", "regulation", '("T+1" OR DORA OR MiCA OR "PSD3") (bank OR "asset manager" OR broker) deadline',
     "Регуляторный дедлайн: модернизация, интеграции, аудит"),
    ("fintech", "FIN-1", "funding", '(fintech OR wealthtech OR insurtech) ("Series A" OR "Series B" OR "Series C") raises',
     "Свежий раунд: платформа, данные, ускорение роадмапа"),
    ("healthtech", "HLT-1", "funding", '("medical device" OR medtech OR "digital health") ("Series A" OR "Series B") raises',
     "Свежий раунд медтеха: embedded, companion app, FDA-киберпакет"),
    ("healthtech", "HLT-1", "regulation", '("FDA clearance" OR "CE mark" OR "De Novo") software device',
     "Новый допуск: масштаб, интеграции, валидация"),
    ("healthtech", "HLT-3", "funding", '(biotech OR "drug discovery" OR "multi-omics") ("Series A" OR "Series B" OR seed) raises',
     "Раунд в life sciences: data platform, пайплайны, workflow automation"),
    ("industrial", "IND-1", "regulation", '"Cyber Resilience Act" manufacturer',
     "CRA: Embedded & CRA review (SBOM, vulnerability handling, secure updates)"),
    ("industrial", "IND-1", "product", '(launches OR unveils) (connected OR IoT OR "condition monitoring") (machine OR equipment OR appliance)',
     "Новый connected-продукт: firmware, Qt-экраны, OTA, fleet telemetry"),
    ("industrial", "IND-1", "expansion", '(manufacturer OR OEM) ("new factory" OR "opens plant" OR "expands production") Europe',
     "Расширение производства: данные с оборудования, MES/ERP-интеграции, Odoo"),
    ("partners", "PRT", "funding", '("venture capital" OR VC) ("closes fund" OR "final close" OR "new fund")',
     "Новый фонд: партнёрство по командам для портфеля"),
    ("partners", "PRT", "partner", '("software development" OR "digital agency" OR consultancy) (acquires OR "wins contract" OR "expands team")',
     "Агентство растёт быстрее штата: аутстафф и white-label команда"),
    ("partners", "PRT", "partner", '("Databricks partner" OR "Microsoft partner" OR "Salesforce partner") (expands OR acquires OR launches)',
     "Партнёр вендора: усиление проектов нашими инженерами"),
    ("fintech", "FIN-1", "leadership", '(bank OR "wealth manager" OR "asset manager" OR fintech) (appoints OR names) ("chief technology officer" OR CTO OR CIO OR "chief digital officer")',
     "Новый CTO/CIO: первые 100 дней, ревизия платформы и подрядчиков"),
    ("fintech", "FIN-1", "ma", '("wealth manager" OR RIA OR "asset manager" OR fintech) (acquires OR acquisition OR merger)',
     "M&A: интеграция платформ и данных, Health Check"),
    ("fintech", "FIN-1", "outage", '(bank OR broker OR "trading platform" OR fintech) (outage OR "system failure" OR downtime)',
     "Сбой: аудит устойчивости и модернизация"),
    ("fintech", "FIN-1", "market_entry", '(fintech OR "wealth platform" OR neobank) ("launches in" OR "expands to" OR "enters") (Europe OR UK OR "United States")',
     "Выход на рынок: локализация, интеграции, команда"),
    ("healthtech", "HLT-1", "warning", '"FDA warning letter" (software OR device OR cybersecurity)',
     "Предупреждение FDA: gap review процессов ПО"),
    ("healthtech", "HLT-1", "breach", '(hospital OR "medical device" OR "health system") ("data breach" OR ransomware OR cyberattack)',
     "Инцидент: кибер-аудит, SBOM, патч-процесс"),
    ("healthtech", "HLT-1", "leadership", '(medtech OR "medical device" OR "digital health") (appoints OR names) (CTO OR "chief technology officer" OR "VP of engineering")',
     "Новый технический лидер: ревизия роадмапа"),
    ("healthtech", "HLT-1", "market_entry", '(medtech OR "medical device") ("FDA clearance" OR "US launch" OR "enters US market")',
     "Выход в США: FDA-кибер, интеграции, масштаб"),
    ("healthtech", "HLT-3", "ai_launch", '(pharma OR biotech OR CRO) (launches OR deploys) ("AI platform" OR "data platform" OR "generative AI")',
     "AI-инициатива в life sciences: data platform, workflow"),
    ("industrial", "IND-1", "leadership", '(manufacturer OR industrial OR OEM) (appoints OR names) (CTO OR "chief digital officer" OR "head of R&D")',
     "Новый CTO/CDO: программа цифровизации"),
    ("industrial", "IND-1", "fda_recall", '(appliance OR equipment OR device) recall (software OR firmware)',
     "Отзыв из-за прошивки: embedded review, OTA"),
    ("industrial", "IND-1", "ma", '(manufacturer OR "industrial automation" OR IoT) (acquires OR acquisition)',
     "M&A: интеграция продуктов и прошивок"),
    ("partners", "PRT", "layoffs", '("software house" OR "IT services" OR agency OR consultancy) (layoffs OR restructuring)',
     "Сокращения у агентства: замена людей под текущие проекты"),
    ("partners", "PRT", "office", '("software development" OR "IT services") ("delivery center" OR nearshore OR "new office") (Poland OR Romania OR Ukraine OR Portugal OR Spain)',
     "Новый delivery-центр: усиление командой до найма"),
    ("partners", "PRT", "award", '("digital agency" OR "software company" OR "IT services") ("wins contract" OR "selected by" OR "awarded")',
     "Новый крупный контракт: аутстафф под сроки"),
    ("partners", "PRT", "ai_launch", '(consultancy OR "systems integrator") (launches OR expands) ("AI practice" OR "data practice")',
     "Новая практика AI/данных: инженеры под ключевых клиентов"),
]



def gdelt(per_run=4):
    out = []
    slot = (dt.datetime.utcnow().hour // 4) % ((len(GDELT_QUERIES) + per_run - 1) // per_run)
    for seg, icp, sig, q, ang in GDELT_QUERIES[slot * per_run:(slot + 1) * per_run]:
        params = {"query": q + " sourcelang:english", "mode": "artlist", "format": "json",
                  "maxrecords": "60", "timespan": "1w", "sort": "datedesc"}
        try:
            txt = http("https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode(params), retries=2)
            data = json.loads(txt) if txt.strip().startswith("{") else {"articles": []}
        except Exception as e:
            log.append(f"gdelt {sig}/{seg}: {e}")
            time.sleep(6)
            continue
        for a in data.get("articles", [])[:25]:
            title = (a.get("title") or "").strip()
            if not title:
                continue
            item = lead("news", seg, icp, a.get("domain", ""), sig, a.get("seendate"), title,
                        a.get("url", ""), ang, 55)
            item["news"] = True
            item["company"] = ""
            item["id"] = "news:" + slug(a.get("url", ""))[:80]
            out.append(item)
        time.sleep(12)  # GDELT asks for one request every 5 seconds; runner IPs are shared
    return out


NEWS_RULES = [
    ("warning", r"\bwarning letter\b"),
    ("breach", r"\b(data breach|ransomware|cyberattack|hacked)\b"),
    ("outage", r"\b(outage|downtime|system failure)\b"),
    ("ipo", r"\b(ipo|files to go public|listing on)\b"),
    ("layoffs", r"\b(layoffs?|lays off|cuts? jobs|job cuts)\b"),
    ("sunset", r"\b(sunset|discontinu|winding down|shuts down)\b"),
    ("market_entry", r"\b(enters|expands (in)?to|launches in) (the )?(us|u\.s\.|uk|europe|germany|united states)\b"),
    ("funding", r"\b(raises?|raised|funding|series [a-e]|seed round|secures \$|closes \$|financing)\b"),
    ("ma", r"\b(acquires?|acquired|acquisition|merger|merges|to buy|takeover)\b"),
    ("leadership", r"\b(appoints?|names .* (cto|cio|ceo|chief)|new (cto|cio|ceo)|chief (technology|information|digital|product) officer)\b"),
    ("fda_recall", r"\brecall"),
    ("cyber", r"\b(breach|ransomware|cyberattack|vulnerabilit|outage|hacked)\b"),
    ("regulation", r"\b(fda|clearance|510\(k\)|ce mark|approval|cyber resilience|dora|mica|t\+1)\b"),
    ("product", r"\b(launch(es|ed)?|unveils?|introduces?|rolls out|debuts?)\b"),
    ("partner", r"\b(partners? with|partnership|collaborat|alliance|teams up)\b"),
    ("platform", r"\b(migrat|moderniz|selects?|switch(es)? to|goes live)\b"),
    ("expansion", r"\b(expands?|expansion|new (plant|factory|facility|office|hub)|opens)\b"),
    ("hiring", r"\b(hiring|to hire|recruit)\b"),
    ("layoffs", r"\b(layoffs?|cuts? jobs|restructur)\b"),
]


def classify(title):
    for k, rx in NEWS_RULES:
        if re.search(rx, title, re.I):
            return k
    return "news"


def gnews(query, days=7, limit=40):
    """Google News RSS: free, server-side. Returns [{title, url, date, source}]."""
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": f"{query} when:{days}d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
    root = ET.fromstring(http(url, retries=1))
    out = []
    for it in list(root.iter("item"))[:limit]:
        t = unescape(it.findtext("title") or "")
        src = it.find("source")
        src_name = src.text if src is not None and src.text else ""
        if src_name and t.endswith(" - " + src_name):
            t = t[: -len(src_name) - 3]
        out.append({"title": t, "url": it.findtext("link") or "", "date": iso(it.findtext("pubDate")), "source": src_name})
    return out


def news(per_run=10):
    """Google News throttles shared runner IPs: rotate 10 queries per run (all 28 every ~12h), stop on 503."""
    out = []
    n = len(GDELT_QUERIES)
    start = ((TODAY.toordinal() * 6 + dt.datetime.utcnow().hour // 4) * per_run) % n
    batch = [GDELT_QUERIES[(start + i) % n] for i in range(per_run)]
    fails = 0
    for seg, icp, sig, q, ang in batch:
        if fails >= 2:
            log.append("google news: сервис ограничил запросы, остаток перенесён на следующий прогон")
            break
        try:
            for a in gnews(q, days=7, limit=60):
                item = lead("news", seg, icp, "", sig, a["date"], a["title"], a["url"], ang, 55)
                item.update({"news": True, "company": "", "domain": a["source"], "id": "news:" + slug(a["title"])[:80]})
                out.append(item)
        except Exception as e:
            fails += 1
            log.append(f"google news {sig}/{seg}: {e}")
            time.sleep(20)
        time.sleep(4)
    return out


def clutch_partners(per_run=35):
    """Partner monitoring: rotate through priority-A companies of the encrypted Clutch base and look for
    growth / capacity signals in Google News. Needs the repository secret CLUTCH_PASS; skipped without it."""
    pw = os.environ.get("CLUTCH_PASS", "")
    if not pw:
        log.append("Clutch partners: секрет CLUTCH_PASS не задан, мониторинг партнёров пропущен")
        return []
    import base64, hashlib as _h
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    d = os.path.join(ROOT, "data", "clutch")
    meta = json.load(open(os.path.join(d, "meta.json")))
    key = _h.pbkdf2_hmac("sha256", pw.encode(), base64.b64decode(meta["salt"]), meta["iterations"], 32)
    raw = open(os.path.join(d, "index.bin"), "rb").read()
    ix = json.loads(gzip.decompress(AESGCM(key).decrypt(raw[:12], raw[12:], None)))
    c = {f: i for i, f in enumerate(ix["fields"])}
    pool = sorted([r for r in ix["rows"] if r[c["priority"]] == "A"], key=lambda r: r[c["name"]])
    slot = (TODAY.toordinal() * 6 + dt.datetime.utcnow().hour // 4) % max(1, (len(pool) + per_run - 1) // per_run)
    growth = re.compile(r"(acquir|merger|raises|funding|invest|opens|new office|delivery cent|expands|hiring|partner|wins|contract|selected|launch|appoint|layoff|restructur)", re.I)
    out = []
    for r in pool[slot * per_run:(slot + 1) * per_run]:
        name = r[c["name"]].split("|")[0].strip()
        try:
            for n in gnews(f'"{name}"', days=30, limit=10):
                if name.split()[0].lower() not in n["title"].lower() or not growth.search(n["title"]):
                    continue
                sig = classify(n["title"])
                out.append(lead("clutch", "partners", "PRT", name, sig if sig != "news" else "partner", n["date"], n["title"], n["url"],
                                f"Партнёр из базы Clutch (приоритет A, {r[c['country']]}, {r[c['employees']]}): предложить аутстафф или white-label команду", 72))
        except Exception as e:
            log.append(f"clutch partner {name}: {e}")
        time.sleep(3)
    return out


SOURCES = [("openFDA recalls", openfda_recalls), ("openFDA 510(k)", openfda_510k), ("CISA ICS", cisa),
           ("ClinicalTrials.gov", clinicaltrials), ("NIH SBIR", nih_sbir), ("SEC Form D", sec_form_d),
           ("TED awards", ted_awards), ("Google News", news), ("Clutch partners", clutch_partners)]


def main():
    try:
        with open(AUTO, encoding="utf-8") as f:
            store = json.load(f)
    except Exception:
        store = {"items": [], "sources": {}}
    items = {i["id"]: i for i in store.get("items", [])}
    status = {}
    for name, fn in SOURCES:
        before = len(log)
        try:
            got = fn()
        except Exception as e:
            got = []
            log.append(f"{name}: {e}")
        added = 0
        for it in got:
            if not it.get("url", "").startswith("https://"):
                continue
            if it["id"] not in items:
                added += 1
                it["firstSeen"] = TODAY.isoformat()
            else:
                it["firstSeen"] = items[it["id"]].get("firstSeen", TODAY.isoformat())
            items[it["id"]] = it
        status[name] = {"found": len(got), "new": added, "ok": len(log) == before,
                        "checked": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")}
        print(f"{name}: {len(got)} found, {added} new", file=sys.stderr)
    cutoff = (TODAY - dt.timedelta(days=KEEP_DAYS)).isoformat()
    kept = [i for i in items.values() if i.get("date", "") >= cutoff]
    kept.sort(key=lambda i: (-i.get("score", 0), i.get("date", "")))
    store = {"updated": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "sources": status,
             "errors": log[-30:], "items": kept[:8000]}
    with open(AUTO, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, indent=0)
    for line in log:
        print("WARN", line, file=sys.stderr)


if __name__ == "__main__":
    main()
