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
KEEP_DAYS = 240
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
    a, b = window(240)
    out = []
    for q, sig, ang, base in [
        ("root_cause_description:software", "fda_recall",
         "Software recall: offer the FDA Cyber & Software Gap Review (2 weeks, fixed price)", 92),
        ("reason_for_recall:cybersecurity", "cyber",
         "Device vulnerability: SBOM, threat model, secure boot, OTA", 95),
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
                                f"Recall {r.get('product_res_number','')}: {prod}", link, ang, base))
        except Exception as e:
            log.append(f"openfda recall {q}: {e}")
    return out


def openfda_510k():
    a, b = window(180)
    q = ("(advisory_committee:RA+OR+device_name:software+OR+device_name:algorithm+OR+"
         "device_name:artificial+OR+device_name:wearable+OR+device_name:remote)")
    url = (f"https://api.fda.gov/device/510k.json?search={q}+AND+decision_date:[{a:%Y%m%d}+TO+{b:%Y%m%d}]")
    out = []
    try:
        for r in fda_all(url, 1500):
            k = r.get("k_number", "")
            out.append(lead("openfda", "healthtech", "HLT-1", r.get("applicant", ""), "fda_510k",
                            r.get("decision_date"), f"510(k) {k}: {r.get('device_name','')}",
                            f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID={k}",
                            "After clearance: scale, integrations, companion app, AI validation pack", 82))
    except Exception as e:
        log.append(f"openfda 510k: {e}")
    return out


def cisa():
    out = []
    feeds = [
        ("https://www.cisa.gov/cybersecurity-advisories/ics-medical-advisories.xml", "healthtech", "HLT-1",
         "Public vulnerability in a medical device: gap review, SBOM, patch process for FDA", 94),
        ("https://www.cisa.gov/cybersecurity-advisories/ics-advisories.xml", "industrial", "IND-1",
         "Public firmware vulnerability: Embedded & CRA review, secure boot, OTA, vulnerability handling", 88),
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
    a, _ = window(60)
    out = []
    for term, icp, seg_ang in [
        ("AREA[InterventionType]DEVICE", "HLT-1", "New device study: data, companion app, remote monitoring"),
        ("(artificial intelligence OR machine learning OR digital OR software)", "HLT-3",
         "Digital/AI study: data platform, workflow automation, portals"),
    ]:
        params = {
            "filter.advanced": f"AREA[StudyFirstPostDate]RANGE[{a.isoformat()},MAX] AND AREA[LeadSponsorClass]INDUSTRY",
            "query.term": term, "pageSize": "100",
            "fields": "NCTId,BriefTitle,LeadSponsorName,StudyFirstPostDate",
        }
        try:
            studies, token = [], None
            for _ in range(8):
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
    a, b = window(180)
    body = {
        "criteria": {
            "award_notice_date": {"from_date": a.isoformat(), "to_date": b.isoformat()},
            "activity_codes": ["R43", "R44", "R41", "R42", "U44", "SB1"],
            "advanced_text_search": {"operator": "or", "search_field": "projecttitle,terms",
                                     "search_text": "software artificial intelligence machine learning device wearable platform"},
        },
        "include_fields": ["Organization", "ProjectTitle", "AwardAmount", "AwardNoticeDate", "ApplId"],
        "limit": 500,
    }
    out = []
    try:
        for r in jget("https://api.reporter.nih.gov/v2/projects/search", data=body).get("results", []):
            org = (r.get("organization") or {}).get("org_name", "")
            amt = r.get("award_amount") or 0
            out.append(lead("nih", "healthtech", "HLT-3", org.title(), "grant", r.get("award_notice_date"),
                            f"NIH SBIR/STTR ${amt:,.0f}: {r.get('project_title','')}",
                            f"https://reporter.nih.gov/project-details/{r.get('appl_id','')}",
                            "Small company with a development grant: needs an engineering team for the project", 78))
    except Exception as e:
        log.append(f"nih: {e}")
    return out


FORM_D_MAP = {
    "Biotechnology": ("healthtech", "HLT-3"), "Pharmaceuticals": ("healthtech", "HLT-3"),
    "Other Health Care": ("healthtech", "HLT-1"), "Hospitals and Physicians": ("healthtech", "HLT-1"),
    "Health Insurance": ("healthtech", "HLT-1"),
    "Commercial Banking": ("fintech", "FIN-2"), "Investment Banking": ("fintech", "FIN-1"),
    "Other Banking and Financial Services": ("fintech", "FIN-1"), "Insurance": ("fintech", "FIN-1"),
    "Investing": ("fintech", "FIN-1"),
    "Manufacturing": ("industrial", "IND-1"), "Electric Utilities": ("industrial", "IND-1"),
    "Energy Conservation": ("industrial", "IND-1"), "Other Energy": ("industrial", "IND-1"),
    "Environmental Services": ("industrial", "IND-1"),
    "Computers": ("partners", "PRT"), "Telecommunications": ("partners", "PRT"),
    "Other Technology": ("partners", "PRT"),
}


def sec_form_d(max_docs=900):
    out, seen = [], 0
    for back in range(1, 11):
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
            time.sleep(0.12)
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
                ang = "New venture fund: portfolio companies need teams after rounds. Partner with the fund"
                base = 70
            elif ind in FORM_D_MAP:
                if amount < 2e6:
                    continue
                seg, icp = FORM_D_MAP[ind]
                ang = {"partners": "Fresh money in a tech company: outstaffing or a dedicated team",
                       "fintech": "Fresh round: platform, data, modernisation",
                       "healthtech": "Fresh round: an engineering team for the product",
                       "industrial": "Fresh round: embedded, IoT, equipment data"}[seg]
                base = 76
            else:
                continue
            amt = f"${amount/1e6:,.1f}M" if amount else "amount not disclosed"
            city = g(".//primaryIssuer/issuerAddress/city")
            yinc = g(".//primaryIssuer/yearOfInc/value")
            out.append(lead("sec", seg, icp, name.title() if name.isupper() else name, "funding",
                            day.isoformat(), f"SEC Form D: {ind}{' / ' + fund if fund else ''}, {amt}, {country}",
                            f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=D",
                            ang, base))
            out[-1].update({"hq": ", ".join(x.title() for x in (city, country) if x), "founded": yinc})
            if not fund:  # officers of operating companies, as filed with the SEC (name and role only)
                ppl = []
                for rp in x.findall(".//relatedPersonsList/relatedPersonInfo"):
                    fn = (rp.findtext("relatedPersonName/firstName") or "").strip()
                    ln = (rp.findtext("relatedPersonName/lastName") or "").strip()
                    rel = [r.text for r in rp.findall("relatedPersonRelationshipList/relationship") if r.text]
                    clar = (rp.findtext("relationshipClarification") or "").strip()
                    if not ln or "Promoter" in rel and len(rel) == 1:
                        continue
                    role = clar or " / ".join(rel)
                    ppl.append({"name": " ".join(w.capitalize() if w.isupper() else w for w in f"{fn} {ln}".split()),
                                "role": role, "src": "SEC Form D", "url": out[-1]["url"]})
                if ppl:
                    out[-1]["people"] = ppl[:8]
    return out


def ted_awards():
    """EU contract awards for IT services: winners are agencies that just got work -> partner / outstaff."""
    a, _ = window(30)
    q = (f"classification-cpv IN (72000000 72200000 72212000 48000000) AND publication-date>={a:%Y%m%d} "
         f"AND notice-type IN (can-standard can-social can-modif)")
    out = []
    for fields in (["publication-number", "notice-title", "buyer-name", "winner-name", "publication-date",
                    "buyer-country", "total-value"],
                   ["publication-number", "notice-title", "buyer-name", "winner-name", "publication-date"]):
        try:
            data = {"notices": []}
            for page in range(1, 7):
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
                            f"Won an EU public contract: {title[:120]} (buyer: {buyer[:60]})",
                            f"https://ted.europa.eu/en/notice/-/detail/{pub}",
                            "The agency just won a contract: offer outstaffing or subcontracting to meet deadlines", 74))
    return out


GDELT_QUERIES = [
    # --- Trigger library v2 (Dec 2026): vendor selections, carve-outs, PE buyouts, licences, regulation in scope, grants, hubs ---
    ("retail", "RTL-1", "vendor_select", '(selects OR "goes live with" OR chooses) (commercetools OR "Salesforce Commerce Cloud" OR VTEX OR "Manhattan Active" OR "Blue Yonder" OR Akeneo OR Bloomreach)',
     "Selected a commerce platform: implementation, integrations and data migration need engineers"),
    ("insurance", "INS-1", "vendor_select", '(insurer OR MGA OR insurance) (selects OR "goes live" OR chooses) (Guidewire OR "Duck Creek" OR Sapiens OR Majesco OR Insurity OR EIS)',
     "Selected a core insurance platform: integration, data migration and testing capacity"),
    ("fintech", "FIN-2", "vendor_select", '(bank OR "credit union") (selects OR "goes live" OR chooses) (Temenos OR Mambu OR "Thought Machine" OR nCino OR Finastra OR "Jack Henry" OR FIS OR Fiserv)',
     "Bank selected a core or lending platform: Core & Integration Modernisation Assessment"),
    ("logistics", "LOG-1", "vendor_select", '(logistics OR 3PL OR carrier OR forwarder) (selects OR deploys OR "goes live") ("Manhattan" OR "Blue Yonder" OR Descartes OR "Kinaxis" OR "e2open" OR Samsara)',
     "Selected a logistics platform: integrations, device data and cloud"),
    ("industrial", "IND-1", "vendor_select", '(manufacturer OR OEM) (selects OR deploys) (Databricks OR Snowflake OR "Azure IoT" OR "AWS IoT" OR Odoo)',
     "Data or IoT platform selected: SCADA-to-cloud pipelines, condition monitoring, Odoo"),
    ("insurance", "INS-1", "carveout", '(carve-out OR divests OR "spin-off" OR "sells its") (insurance OR insurer OR broker)',
     "Carve-out: systems separation and TSA exit on a fixed timeline"),
    ("retail", "RTL-1", "carveout", '(carve-out OR divests OR "spin-off") (retailer OR brand OR "e-commerce")',
     "Carve-out: separate storefront, ERP and data from the former parent"),
    ("logistics", "LOG-1", "pe_buyout", '("private equity" OR "acquired by" OR "investment from") (logistics OR 3PL OR freight OR "supply chain")',
     "New private-equity owner: 100-day plan, systems consolidation, add-on integrations"),
    ("industrial", "IND-1", "pe_buyout", '("private equity" OR "acquired by") (manufacturer OR "industrial technology" OR electronics) (platform OR "add-on")',
     "PE platform or add-on: product and firmware integration, carve-out of shared systems"),
    ("proptech", "PRP-1", "pe_buyout", '("private equity" OR "growth investment" OR "acquired by") (proptech OR "property management software" OR "real estate software")',
     "New owner of a property software company: roadmap acceleration, platform consolidation"),
    ("fintech", "FIN-1", "license", '("receives licence" OR "granted a licence" OR "obtains license" OR "authorised by the FCA" OR "MiCA licence" OR "banking licence")',
     "Fresh licence: build-out of platform, reporting and compliance under regulator scrutiny"),
    ("insurance", "INS-1", "license", '(MGA OR insurtech OR insurer) ("receives licence" OR "authorised by" OR "launches in" OR "new carrier")',
     "New licence or carrier: policy, claims and data platform build-out"),
    ("retail", "RTL-1", "compliance", '"European Accessibility Act" (retailer OR "e-commerce" OR website)',
     "EAA in force since June 2025: accessible storefronts and apps"),
    ("industrial", "IND-1", "compliance", '"EU Data Act" (manufacturer OR "connected products" OR IoT)',
     "EU Data Act: data access for connected products, APIs and device data"),
    ("logistics", "LOG-1", "compliance", '(NIS2 OR eFTI OR "e-CMR") (logistics OR transport OR carrier)',
     "NIS2 / eFTI deadline: security, digital transport documents and integrations"),
    ("industrial", "IND-1", "grant", '("Innovate UK" OR "EIC Accelerator" OR "Horizon Europe") (awarded OR grant OR funding) (manufacturer OR robotics OR IoT OR hardware)',
     "Grant to spend on development: engineering capacity for the funded project"),
    ("healthtech", "HLT-1", "grant", '("Innovate UK" OR "EIC Accelerator" OR "Horizon Europe") (awarded OR grant) ("medical device" OR medtech OR "digital health")',
     "Grant for a device or digital-health project: software, embedded, data"),
    ("partners", "PRT", "office", '("opens" OR "new") ("technology hub" OR "engineering centre" OR "tech centre" OR "innovation hub") (UK OR Germany OR Poland OR Netherlands OR Sweden OR "United States")',
     "New tech hub: ramp-up capacity before local hiring catches up"),
    # New tech leaders: the strongest outbound trigger (LeadGen deck, Dec 2026)
    ("retail", "RTL-1", "leadership", '(retailer OR "e-commerce" OR "consumer brand") (appoints OR names) ("chief technology officer" OR CTO OR CIO OR "chief digital officer")',
     "New tech leader in retail: congratulate, then talk priorities (data & AI, replatforming, cloud)"),
    ("insurance", "INS-1", "leadership", '(insurer OR insurance OR insurtech OR MGA) (appoints OR names) ("chief technology officer" OR CTO OR CIO OR "chief data officer")',
     "New tech leader at an insurer: congratulate, then talk priorities (core modernisation, data, AI claims)"),
    ("logistics", "LOG-1", "leadership", '(logistics OR "supply chain" OR freight OR 3PL) (appoints OR names) ("chief technology officer" OR CTO OR CIO OR "chief digital officer")',
     "New tech leader in logistics: congratulate, then talk priorities (TMS/WMS integration, IoT, data)"),
    ("proptech", "PRP-1", "leadership", '(proptech OR "real estate" OR "property management") (appoints OR names) ("chief technology officer" OR CTO OR CPO OR "chief digital officer")',
     "New tech leader in real estate: congratulate, then talk priorities (platform, integrations, data)"),
    ("fintech", "FIN-1", "leadership", '(fintech OR "asset manager" OR bank) (appoints OR names) ("chief data officer" OR "head of AI" OR "VP of engineering" OR "chief product officer")',
     "New data, AI or product leader: congratulate, then talk priorities"),
    ("retail", "RTL-1", "platform", '(retailer OR "e-commerce") (replatform OR "commerce platform" OR "order management") (selects OR migration OR "goes live")',
     "Commerce replatforming: modernisation and integration capacity"),
    ("insurance", "INS-1", "platform", '(insurer OR insurance) ("policy administration" OR "claims system" OR "core system") (selects OR replaces OR migration)',
     "Core insurance system change: integration, data migration, modernisation"),
    ("logistics", "LOG-1", "platform", '(logistics OR 3PL OR carrier) (TMS OR WMS OR telematics) (selects OR deploys OR replaces)',
     "Logistics platform change: integrations, device data, cloud"),
    ("fintech", "FIN-1", "platform", '("core banking" OR "wealth platform" OR custodian) (migration OR "selects" OR replaces)',
     "Platform change: Wealth Platform Health Check and a zero-downtime migration"),
    ("fintech", "FIN-1", "regulation", '("T+1" OR DORA OR MiCA OR "PSD3") (bank OR "asset manager" OR broker) deadline',
     "Regulatory deadline: modernisation, integrations, audit"),
    ("fintech", "FIN-1", "funding", '(fintech OR wealthtech OR insurtech) ("Series A" OR "Series B" OR "Series C") raises',
     "Fresh round: platform, data, faster roadmap"),
    ("healthtech", "HLT-1", "funding", '("medical device" OR medtech OR "digital health") ("Series A" OR "Series B") raises',
     "Fresh medtech round: embedded, companion app, FDA cyber pack"),
    ("healthtech", "HLT-1", "regulation", '("software recall" OR "cybersecurity" OR "warning letter") "medical device"',
     "New clearance: scale, integrations, validation"),
    ("healthtech", "HLT-3", "funding", '(biotech OR "drug discovery" OR "multi-omics") ("Series A" OR "Series B" OR seed) raises',
     "Life sciences round: data platform, pipelines, workflow automation"),
    ("industrial", "IND-1", "regulation", '"Cyber Resilience Act" manufacturer',
     "CRA: Embedded & CRA review (SBOM, vulnerability handling, secure updates)"),
    ("industrial", "IND-1", "product", '(launches OR unveils) (connected OR IoT OR "condition monitoring") (machine OR equipment OR appliance)',
     "New connected product: firmware, Qt screens, OTA, fleet telemetry"),
    ("industrial", "IND-1", "expansion", '(manufacturer OR OEM) ("new factory" OR "opens plant" OR "expands production") Europe',
     "Production expansion: equipment data, MES/ERP integrations, Odoo"),
    ("partners", "PRT", "funding", '("venture capital" OR VC) ("closes fund" OR "final close" OR "new fund")',
     "New fund: partnership on teams for the portfolio"),
    ("partners", "PRT", "partner", '("software development" OR "digital agency" OR consultancy) (acquires OR "wins contract" OR "expands team")',
     "Agency growing faster than headcount: outstaffing and a white-label team"),
    ("partners", "PRT", "partner", '("Databricks partner" OR "Microsoft partner" OR "Salesforce partner") (expands OR acquires OR launches)',
     "Vendor partner: reinforce projects with our engineers"),
    ("fintech", "FIN-1", "leadership", '(bank OR "wealth manager" OR "asset manager" OR fintech) (appoints OR names) ("chief technology officer" OR CTO OR CIO OR "chief digital officer")',
     "New CTO/CIO: first 100 days, platform and vendor review"),
    ("fintech", "FIN-1", "ma", '("wealth manager" OR RIA OR "asset manager" OR fintech) (acquires OR acquisition OR merger)',
     "M&A: platform and data integration, Health Check"),
    ("fintech", "FIN-1", "outage", '(bank OR broker OR "trading platform" OR fintech) (outage OR "system failure" OR downtime)',
     "Outage: resilience audit and modernisation"),
    ("fintech", "FIN-1", "market_entry", '(fintech OR "wealth platform" OR neobank) ("launches in" OR "expands to" OR "enters") (Europe OR UK OR "United States")',
     "Market entry: localisation, integrations, team"),
    ("healthtech", "HLT-1", "warning", '"FDA warning letter" (software OR device OR cybersecurity)',
     "FDA warning: gap review of software processes"),
    ("healthtech", "HLT-1", "breach", '(hospital OR "medical device" OR "health system") ("data breach" OR ransomware OR cyberattack)',
     "Incident: cyber audit, SBOM, patch process"),
    ("healthtech", "HLT-1", "leadership", '(medtech OR "medical device" OR "digital health") (appoints OR names) (CTO OR "chief technology officer" OR "VP of engineering")',
     "New technical leader: roadmap review"),
    ("healthtech", "HLT-1", "market_entry", '(medtech OR "medical device") ("FDA clearance" OR "US launch" OR "enters US market")',
     "US entry: FDA cyber, integrations, scale"),
    ("healthtech", "HLT-3", "ai_launch", '(pharma OR biotech OR CRO) (launches OR deploys) ("AI platform" OR "data platform" OR "generative AI")',
     "AI initiative in life sciences: data platform, workflow"),
    ("industrial", "IND-1", "leadership", '(manufacturer OR industrial OR OEM) (appoints OR names) (CTO OR "chief digital officer" OR "head of R&D")',
     "New CTO/CDO: digitisation programme"),
    ("industrial", "IND-1", "fda_recall", '(appliance OR equipment OR device) recall (software OR firmware)',
     "Firmware recall: embedded review, OTA"),
    ("industrial", "IND-1", "ma", '(manufacturer OR "industrial automation" OR IoT) (acquires OR acquisition)',
     "M&A: product and firmware integration"),
    ("partners", "PRT", "layoffs", '("software house" OR "IT services" OR agency OR consultancy) (layoffs OR restructuring)',
     "Agency layoffs: replacing people on current projects"),
    ("partners", "PRT", "office", '("software development" OR "IT services") ("delivery center" OR nearshore OR "new office") (Poland OR Romania OR Ukraine OR Portugal OR Spain)',
     "New delivery centre: reinforce with a team before hiring"),
    ("partners", "PRT", "award", '("digital agency" OR "software company" OR "IT services") ("wins contract" OR "selected by" OR "awarded")',
     "New large contract: outstaffing to meet deadlines"),
    ("partners", "PRT", "ai_launch", '(consultancy OR "systems integrator") (launches OR expands) ("AI practice" OR "data practice")',
     "New AI/data practice: engineers for key clients"),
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
            log.append("google news: rate-limited, the rest moves to the next run")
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
        log.append("Clutch partners: CLUTCH_PASS secret not set, partner monitoring skipped")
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
                                f"Clutch partner (priority A, {r[c['country']]}, {r[c['employees']]}): offer outstaffing or a white-label team", 72))
        except Exception as e:
            log.append(f"clutch partner {name}: {e}")
        time.sleep(3)
    return out


STACK = re.compile(r"(migration|moderni[sz]|legacy|cobol|mainframe|angularjs|\.net framework|java 8|qt ?6|qt ?5|yocto|"
                   r"databricks|snowflake|guidewire|duck creek|temenos|mambu|commercetools|salesforce commerce|odoo|dynamics 365|"
                   r"kubernetes migration|cloud migration|replatform)", re.I)


def careers(per_run=40):
    """Hiring scan: open roles of companies already on the radar (curated + research), rotating."""
    import sources_extra as X
    names = []
    for f in ("curated.json", "research.json"):
        try:
            for it in json.load(open(os.path.join(ROOT, "data", f), encoding="utf-8")).get("items", []):
                if it.get("company") and it.get("signal") != "none":
                    names.append((it["company"], it.get("seg", "partners"), it.get("icp", "PRT"), it.get("site", "")))
        except Exception:
            pass
    names = list({n[0].lower(): n for n in names}.values())
    if not names:
        return []
    names.sort()
    slot = (TODAY.toordinal() * 6 + dt.datetime.utcnow().hour // 4) % max(1, (len(names) + per_run - 1) // per_run)
    angle = {"HLT-1": "Hiring device engineers: offer 1–2 embedded/QA engineers or the FDA Cyber & Software Gap Review",
             "HLT-3": "Hiring data/AI: offer a team for the data platform and pipelines",
             "IND-1": "Hiring embedded: offer 1–2 embedded specialists, CRA review",
             "FIN-1": "Hiring for modernisation: offer the Wealth Platform Health Check and a .NET/Java team",
             "PRT": "The partner is hiring actively: offer outstaffing or a white-label team"}
    out = []
    for name, seg, icp, site in names[slot * per_run:(slot + 1) * per_run]:
        try:
            j = X.ats_jobs(name, site)
        except Exception as e:
            log.append(f"careers {name}: {e}")
            continue
        st = [t for t in j.get("all", []) if STACK.search(t)] if j else []
        if st:
            out.append(lead("careers", seg, icp, name, "tech_stack", TODAY.isoformat(),
                            f"Vacancies show a stack in transition ({len(st)}): " + "; ".join(st[:3]), j["url"],
                            "Stack change visible in hiring: modernisation or migration capacity while they recruit", 62 + min(15, 3 * len(st))))
        if j and j["eng"] >= 3:
            out.append(lead("careers", seg, icp, name, "hiring", TODAY.isoformat(), X.hiring_text(j), j["url"],
                            angle.get(icp, angle["PRT"]), 70 + min(20, j["eng"])))
        time.sleep(0.5)
    return out


import sources_more as SM
import sources_triggers as ST
CTX = lambda: {"lead": lead, "jget": jget, "http": http, "log": log, "TODAY": TODAY, "fda_all": fda_all}
UNIVERSE = []


def banks_fdic():
    leads, uni = SM.fdic_banks(CTX())
    UNIVERSE.extend(uni)
    for l in leads:
        l["country"] = "US"
    return leads


def banks_hubs():
    UNIVERSE.extend(SM.wiki_banks(CTX()))
    return []


def save_universe():
    path = os.path.join(ROOT, "data", "universe.json")
    if not UNIVERSE:  # sources failed: keep the previous file
        return
    seen, items = set(), []
    for u in UNIVERSE:
        k = SM.norm(u["name"])
        if k and k not in seen:
            seen.add(k)
            items.append(u)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"updated": TODAY.isoformat(), "items": items}, f, ensure_ascii=False, separators=(",", ":"))


def account_news():
    if not UNIVERSE:
        try:
            with open(os.path.join(ROOT, "data", "universe.json"), encoding="utf-8") as f:
                UNIVERSE.extend(json.load(f)["items"])
        except Exception:
            pass
    return SM.account_news(CTX(), UNIVERSE, gnews)


SOURCES = [("FDIC (US banks)", banks_fdic), ("Banks in financial centres (Wikidata)", banks_hubs),
           ("Company news from the base", account_news), ("CPSC electronics recalls", lambda: SM.cpsc(CTX())),
           ("openFDA recalls", openfda_recalls), ("openFDA PMA (software)", lambda: SM.openfda_pma(CTX())),
           ("NVD (CVE)", lambda: SM.nvd(CTX())), ("USAspending (US contracts)", lambda: SM.usaspending(CTX())), ("openFDA 510(k)", openfda_510k), ("CISA ICS", cisa),
           ("ClinicalTrials.gov", clinicaltrials), ("NIH SBIR", nih_sbir), ("SEC Form D", sec_form_d),
           ("TED awards", ted_awards), ("Google News", news), ("Clutch partners", clutch_partners), ("Company job openings", careers),
           ("SEC filings: leaders, incidents, IT control weaknesses", lambda: ST.all_sec(CTX()))]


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
    try:
        save_universe()
    except Exception as e:
        print("WARN universe:", e, file=sys.stderr)
    cutoff = (TODAY - dt.timedelta(days=KEEP_DAYS)).isoformat()
    import relevance
    kept = [t for t in (relevance.tune(i) for i in items.values() if i.get("date", "") >= cutoff) if t]
    kept.sort(key=lambda i: (-i.get("score", 0), i.get("date", "")))
    store = {"updated": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "sources": status,
             "errors": log[-30:], "items": kept[:8000]}
    with open(AUTO, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, indent=0)
    try:
        cur = []
        for fn in ("curated.json", "research.json"):
            try:
                with open(os.path.join(ROOT, "data", fn), encoding="utf-8") as f:
                    d = json.load(f)
                cur += [i.get("company", "") for i in (d.get("items", []) if isinstance(d, dict) else d)]
            except Exception:
                pass
        names = cur + [i["company"] for i in kept if not i.get("news")]
        sites = {}
        for fn in ("curated.json", "research.json", "universe.json"):
            try:
                with open(os.path.join(ROOT, "data", fn), encoding="utf-8") as f:
                    d = json.load(f)
                for i in (d.get("items", []) if isinstance(d, dict) else d):
                    if i.get("site"):
                        sites[SM.norm(i.get("company") or i.get("name"))] = i["site"]
            except Exception:
                pass
        done, found = SM.profiles(CTX(), names, os.path.join(ROOT, "data", "profiles.json"), per_run=300, sites=sites)
        print(f"Profiles: {done} checked, {found} with data", file=sys.stderr)
    except Exception as e:
        print("WARN profiles:", e, file=sys.stderr)
    for line in log:
        print("WARN", line, file=sys.stderr)


if __name__ == "__main__":
    main()
