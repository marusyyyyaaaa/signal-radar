"""More signal sources and a company-profile enricher for the Signal Radar collector.

Every function takes the collector's helpers (lead, jget, http, log, TODAY) through `ctx`,
so this module stays independent and one failing source never stops the others.
"""
import datetime as dt, json, os, re, time, urllib.parse

# companies too large or too consumer-facing to be CHI leads
SKIP = re.compile(r"\b(microsoft|apple|google|alphabet|amazon|meta|oracle|ibm|cisco|juniper|fortinet|palo alto|vmware|"
                  r"linux|redhat|red hat|debian|ubuntu|mozilla|adobe|sap|intel|amd|nvidia|qualcomm|broadcom|"
                  r"tp-link|d-link|dlink|tenda|netgear|linksys|totolink|zyxel|asus|huawei|zte|xiaomi|hikvision|dahua|"
                  r"wordpress|jenkins|apache|gitlab|github|atlassian|"
                  r"lockheed|booz allen|leidos|accenture|deloitte|saic|caci|general dynamics|northrop|raytheon|rtx|boeing|"
                  r"kpmg|pwc|pricewaterhouse|ernst|mckinsey|bae systems|l3harris|peraton|humana|cerner|epic systems)\b", re.I)


LEGAL = re.compile(r"\b(incorporated|inc|llc|l l c|ltd|limited|gmbh|mbh|co kg|kg|ag|se|sa|s a|sas|sarl|sl|s l|slu|s l u|bv|b v|nv|n v|plc|corp|corporation|co|company|group|holdings?|technologies|lp|l p|llp|oy|oyj|ab|as|a s|aps|asa|spa|s p a|srl|s r l|sro|s r o|kft|zrt|doo|d o o|ad|sp z o o|sp zoo|spolka z ograniczona odpowiedzialnoscia|spolka akcyjna|sp k|sp j|pty|pte|bhd|kk)\b")


def norm(s):
    """Lower-case, no accents or punctuation, legal forms stripped from the END only
    (so "N.V.I. Inc." stays "n v i", not "i")."""
    import unicodedata
    s = (s or "").lower().replace("ł", "l").replace("ø", "o").replace("æ", "ae").replace("ß", "ss")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9а-яёіїєґ]+", " ", s).strip()
    tail = re.compile(r"\s(" + LEGAL.pattern[3:-3] + r")$")
    prev = None
    while prev != s:
        prev, s = s, tail.sub("", s).strip()
    return re.sub(r"\s+", " ", s)


def title(s):
    s = (s or "").strip()
    if s.isupper():
        s = " ".join(w if len(w) <= 3 and w not in {"THE", "AND", "FOR"} else w.capitalize() for w in s.split())
    return s


# ------------------------------------------------------------------ NVD (CVE) firmware / medical vulnerabilities
def nvd(ctx, days=30):
    """Fresh CVEs in firmware, PLCs and medical devices. The vendor comes from the CPE of the affected
    hardware or firmware ('h' / 'o' part), so only analysed CVEs with a named product are used."""
    out, seen = [], set()
    end = dt.datetime.utcnow()
    start = end - dt.timedelta(days=days)
    fmt = "%Y-%m-%dT%H:%M:%S.000"
    for kw, seg, icp, ang, base in [
        ("firmware", "industrial", "IND-1", "Firmware vulnerability: Embedded & CRA review, secure boot, OTA, vulnerability handling", 82),
        ("PLC", "industrial", "IND-1", "PLC / controller vulnerability: embedded audit, patch process, CRA", 84),
        ("SCADA", "industrial", "IND-1", "SCADA/HMI vulnerability: audit, updates, Qt interfaces", 82),
        ("medical", "healthtech", "HLT-1", "Medical product vulnerability: Cyber & Software Gap Review, SBOM, patch process for FDA", 88),
        ("infusion", "healthtech", "HLT-1", "Infusion system vulnerability: cyber audit, SBOM, patch process", 90),
    ]:
        url = ("https://services.nvd.nist.gov/rest/json/cves/2.0?" +
               urllib.parse.urlencode({"keywordSearch": kw, "pubStartDate": start.strftime(fmt),
                                       "pubEndDate": end.strftime(fmt), "resultsPerPage": 500}).replace("pubStartDate", "lastModStartDate").replace("pubEndDate", "lastModEndDate"))
        try:
            data = ctx["jget"](url, timeout=60)
        except Exception as e:
            ctx["log"].append(f"nvd {kw}: {e}")
            time.sleep(7)
            continue
        for v in data.get("vulnerabilities", []):
            c = v.get("cve", {})
            cid = c.get("id", "")
            vendors = set()
            for conf in c.get("configurations", []):
                for node in conf.get("nodes", []):
                    for m in node.get("cpeMatch", []):
                        p = (m.get("criteria") or "").split(":")
                        if len(p) > 4 and p[2] in ("h", "o"):
                            vendors.add(p[3])
            desc = next((d.get("value", "") for d in c.get("descriptions", []) if d.get("lang") == "en"), "")
            for vd in list(vendors)[:2]:
                name = vd.replace("_", " ").strip()
                name = " ".join(w.capitalize() if w.islower() else w for w in name.split())
                if not name or SKIP.search(name) or (name, kw) in seen:
                    continue
                seen.add((name, kw))
                out.append(ctx["lead"]("nvd", seg, icp, name, "cyber", c.get("published", "")[:10],
                                       f"{cid}: {desc[:200]}", f"https://nvd.nist.gov/vuln/detail/{cid}", ang, base))
        time.sleep(7)  # NVD without an API key: 5 requests per 30 seconds
    return out


# ------------------------------------------------------------------ USAspending: federal contract awards
NAICS = [
    (["541511", "541512"], "partners", "PRT", "tender_win",
     "The company won a US government software contract: offer outstaffing or subcontracting to meet deadlines", 74),
    (["334510", "339112", "334516", "334517"], "healthtech", "HLT-1", "award",
     "Medical equipment maker won a federal contract: scale, embedded, companion app", 76),
    (["334513", "335314", "333249", "334519"], "industrial", "IND-1", "award",
     "Equipment maker won a contract: embedded, telemetry, HMI, integrations", 74),
]


def usaspending(ctx, days=30, pages=3):
    out = []
    end = ctx["TODAY"]
    start = end - dt.timedelta(days=days)
    for codes, seg, icp, sig, ang, base in NAICS:
        seen = set()
        for page in range(1, pages + 1):
            body = {"filters": {"award_type_codes": ["A", "B", "C", "D"],
                                "time_period": [{"start_date": start.isoformat(), "end_date": end.isoformat()}],
                                "naics_codes": {"require": codes},
                                "award_amounts": [{"lower_bound": 250000}]},
                    "fields": ["Award ID", "Recipient Name", "Award Amount", "Start Date", "Description",
                               "Awarding Agency", "generated_internal_id", "Last Modified Date"],
                    "limit": 100, "page": page, "sort": "Award Amount", "order": "desc"}
            try:
                data = ctx["jget"]("https://api.usaspending.gov/api/v2/search/spending_by_award/", data=body, timeout=60)
            except Exception as e:
                ctx["log"].append(f"usaspending {codes[0]}: {e}")
                break
            res = data.get("results", [])
            for r in res:
                name = title(r.get("Recipient Name") or "")
                if not name or SKIP.search(name) or norm(name) in seen or "MULTIPLE RECIPIENTS" in name.upper():
                    continue
                amt = r.get("Award Amount") or 0
                if amt <= 0:
                    continue
                seen.add(norm(name))
                gid = r.get("generated_internal_id") or ""
                desc = (r.get("Description") or "").strip().capitalize()[:140]
                d = (r.get("Start Date") or "")[:10]
                # an action inside the window can be a $0 administrative change to a contract from years ago:
                # count only contracts whose performance period starts inside the window (a new award)
                if not (start.isoformat() <= d <= (end + dt.timedelta(days=60)).isoformat()):
                    continue
                d = min(d, end.isoformat())
                out.append(ctx["lead"]("usaspending", seg, icp, name, sig, d,
                                       f"Contract ${amt:,.0f} from {title(r.get('Awarding Agency') or '')}: {desc}",
                                       f"https://www.usaspending.gov/award/{urllib.parse.quote(gid)}" if gid else "https://www.usaspending.gov/search",
                                       ang, base))
            if not data.get("page_metadata", {}).get("hasNext"):
                break
    return out


# ------------------------------------------------------------------ openFDA PMA supplements with software changes
def openfda_pma(ctx, days=180):
    a = ctx["TODAY"] - dt.timedelta(days=days)
    url = (f"https://api.fda.gov/device/pma.json?search=decision_date:[{a:%Y%m%d}+TO+{ctx['TODAY']:%Y%m%d}]"
           "+AND+(ao_statement:software+OR+ao_statement:firmware+OR+ao_statement:cybersecurity)")
    out, seen = [], set()
    try:
        rows = ctx["fda_all"](url, 1000)
    except Exception as e:
        ctx["log"].append(f"openfda pma: {e}")
        return out
    for r in sorted(rows, key=lambda r: r.get("decision_date", ""), reverse=True):
        firm = r.get("applicant") or ""
        key = (norm(firm), r.get("trade_name", ""))
        if not firm or key in seen:
            continue
        seen.add(key)
        num = (r.get("pma_number") or "") + (r.get("supplement_number") or "")
        stmt = re.sub(r"\s+", " ", r.get("ao_statement") or "")[:180]
        out.append(ctx["lead"]("pma", "healthtech", "HLT-1", title(firm), "fda_pma", r.get("decision_date"),
                               f"PMA {num} ({r.get('trade_name','')}): {stmt}",
                               f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpma/pma.cfm?id={num}",
                               "Software update in a class III device: development, verification, FDA cyber documentation", 80))
    return out


# ------------------------------------------------------------------ company profiles from Wikidata
ORG = {"Q4830453","Q783794","Q891723","Q6881511","Q1058914","Q43229","Q167037","Q2659904","Q210167","Q18388277","Q1137109","Q15711870","Q658255","Q2085381","Q1589009","Q31855","Q163740","Q15911314","Q13235160","Q1664720","Q206361","Q18127","Q161726","Q1785733","Q22687","Q19644607","Q17377208","Q1331793","Q4287745","Q10689397"}


def wd_profile(ctx, name):
    api = "https://www.wikidata.org/w/api.php?format=json&"
    s = ctx["jget"](api + urllib.parse.urlencode({"action": "wbsearchentities", "search": name, "language": "en",
                                                   "type": "item", "limit": 5}))
    n = norm(name)
    cands = [x for x in s.get("search", []) if norm(x.get("label")) == n or norm((x.get("match") or {}).get("text")) == n]
    if not cands:
        return None
    e = ctx["jget"](api + urllib.parse.urlencode({"action": "wbgetentities", "ids": "|".join(x["id"] for x in cands),
                                                  "props": "claims|labels|descriptions", "languages": "uk|en"}))
    ent = None
    for x in cands:
        en = e.get("entities", {}).get(x["id"], {})
        cl = en.get("claims", {})
        kinds = {c.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id") for c in cl.get("P31", [])}
        if kinds & ORG or "P1128" in cl:
            ent = en
            break
    if not ent:
        return None
    cl = ent.get("claims", {})
    val = lambda p: [c.get("mainsnak", {}).get("datavalue", {}).get("value") for c in cl.get(p, []) if c.get("mainsnak", {}).get("datavalue")]
    PEOPLE = [("P169", "CEO"), ("P1037", "Director"), ("P488", "Board chair"), ("P112", "Founder")]
    ids = list(dict.fromkeys(v.get("id") for p in ("P159", "P17", "P452") + tuple(x[0] for x in PEOPLE) for v in val(p) if isinstance(v, dict) and v.get("id")))[:50]
    labels = {}
    if ids:
        l = ctx["jget"](api + urllib.parse.urlencode({"action": "wbgetentities", "ids": "|".join(ids), "props": "labels", "languages": "en|uk"}))
        for k, v in l.get("entities", {}).items():
            lb = v.get("labels", {})
            labels[k] = (lb.get("en") or lb.get("uk") or {}).get("value", "")
            labels["en:" + k] = (lb.get("en") or lb.get("uk") or {}).get("value", "")
    emp = [float(v.get("amount", 0)) for v in val("P1128") if isinstance(v, dict)]
    lab = lambda p: ", ".join(filter(None, (labels.get(v.get("id")) for v in val(p) if isinstance(v, dict))))
    d = ent.get("descriptions", {})
    return {"name": name, "site": next((v for v in val("P856") if isinstance(v, str)), ""),
            "employees": int(max(emp)) if emp else "", "hq": lab("P159"), "country": lab("P17"),
            "founded": (next((v.get("time", "") for v in val("P571") if isinstance(v, dict)), "") or "")[1:5],
            "industry": lab("P452"), "about": (d.get("en") or d.get("uk") or {}).get("value", ""), "lang": "en",
            "wikidata": "https://www.wikidata.org/wiki/" + ent.get("id", ""),
            "people": [{"name": labels["en:" + v["id"]], "role": role, "src": "Wikidata", "url": "https://www.wikidata.org/wiki/" + v["id"]}
                       for p, role in PEOPLE for v in val(p) if isinstance(v, dict) and labels.get("en:" + str(v.get("id")))]}


def clearbit_domain(ctx, name):
    """Company domain from Clearbit's public autocomplete: exact name match with a single domain only."""
    n = norm(name)
    if len(n) < 3:
        return ""
    try:
        j = ctx["jget"]("https://autocomplete.clearbit.com/v1/companies/suggest?" + urllib.parse.urlencode({"query": n}), timeout=20)
    except Exception:
        return ""
    plain = lambda x: re.sub(r"[^a-z0-9]+", " ", (x or "").lower()).strip()
    hits = [x for x in (j or []) if x.get("domain") and norm(x.get("name")) == n]
    if len({h["domain"].lower() for h in hits}) > 1:
        hits = [x for x in hits if plain(x.get("name")) == n]
    doms = {h["domain"].lower() for h in hits}
    return doms.pop() if len(doms) == 1 else ""


def site_links(ctx, domain):
    """The company's LinkedIn page and description, read from its own home page."""
    out = {}
    try:
        html = ctx["http"]("https://" + domain, timeout=15, headers={"Accept": "text/html,*/*"})[:800000]
    except Exception:
        try:
            html = ctx["http"]("https://www." + domain, timeout=15, headers={"Accept": "text/html,*/*"})[:800000]
        except Exception as e:
            out["site_error"] = str(e)[:60]
            return out
    m = re.search(r'https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:company|showcase|school)/[A-Za-z0-9_%.\-]+', html)
    if m:
        out["linkedin"] = m.group(0).split("?")[0].rstrip("/").replace("http://", "https://")
    d = re.search(r'(?is)<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\']([^"\']{30,400})', html)
    if d:
        out["site_desc"] = re.sub(r"\s+", " ", d.group(1)).strip()
    return out


def bare_site(u):
    return re.sub(r"^(https?://)?(www\.)?", "", (u or "").strip().lower()).split("/")[0]


def profiles(ctx, names, path, per_run=150, retry_days=30, sites=None):
    """Keeps data/profiles.json: Wikidata profile (exact-name match only), the company domain (known site,
    Wikidata or an exact Clearbit match) and its LinkedIn page read from the company's own site."""
    sites = sites or {}
    try:
        with open(path, encoding="utf-8") as f:
            store = json.load(f)
    except Exception:
        store = {}
    today = ctx["TODAY"].isoformat()
    cutoff = (ctx["TODAY"] - dt.timedelta(days=retry_days)).isoformat()
    todo, seen = [], set()
    for nm in names:
        k = norm(nm)
        if not k or k in seen or len(k) < 3:
            continue
        seen.add(k)
        cur = store.get(k)
        if cur is None or cur.get("web_v", 0) < 2 or (cur.get("found") and cur.get("lang") != "en") or (not cur.get("found") and cur.get("checked", "") < cutoff):
            todo.append((k, nm))
    done = 0
    for k, nm in todo[:per_run]:
        cur = store.get(k) or {}
        try:
            p = wd_profile(ctx, nm) if not cur.get("found") or "people" not in cur or cur.get("lang") != "en" else {x: v for x, v in cur.items() if x not in ("found", "checked", "lang", "site_error", "linkedin", "site_desc", "domain", "domain_src", "web_v")}
        except Exception as e:
            ctx["log"].append(f"profiles {nm}: {e}")
            p = None
        rec = dict(p or {"name": nm}, found=bool(p), checked=today, web_v=2)
        dom = bare_site(sites.get(k) or (p or {}).get("site") or "")
        dom_src = "known" if sites.get(k) else "Wikidata" if dom else ""
        if not dom:
            dom = clearbit_domain(ctx, nm)
            dom_src = "Clearbit" if dom else ""
        if dom:
            rec["domain"], rec["domain_src"] = dom, dom_src
            rec.update(site_links(ctx, dom))
        store[k] = rec
        done += 1
        time.sleep(0.2)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, separators=(",", ":"))
    return done, sum(1 for v in store.values() if v.get("found"))


# ------------------------------------------------------------------ banking (FIN-2): FDIC + Wikidata universe, account news
FIN2_ANG = {
    "loan_growth": "The loan book is growing faster than any downturn has tested it: Risk & Opportunity Radar (shock and risk forecasts on the bank's own portfolio, 12-week pilot)",
    "credit_risk": "Bad loans are rising: Risk & Opportunity Radar — warnings 3–6 months before default, a pilot on the bank's own data",
    "ma": "Bank merger: two banks' systems and data must be brought together — Talk to Your Data (one AI data layer, 8-week Proof of Value)",
}


def _fdic(ctx, path, **params):
    q = urllib.parse.urlencode(dict(params, format="json"))
    return ctx["jget"](f"https://api.fdic.gov/banks/{path}?{q}", timeout=60)


def fdic_banks(ctx, lo=1_000_000, hi=50_000_000):
    """US banks with $1-50bn assets: universe (name, site, city) and three signals from call reports:
    loan book up 25%+ in a year, noncurrent loans up sharply, and mergers processed in the last 120 days."""
    out, uni = [], []
    inst = _fdic(ctx, "institutions", filters=f"ACTIVE:1 AND ASSET:[{lo} TO {hi}]",
                 fields="NAME,CITY,STALP,ASSET,WEBADDR,CERT,REPDTE", limit=10000).get("data", [])
    banks = {}
    for d in inst:
        b = d["data"]
        banks[b["CERT"]] = b
        uni.append({"name": b["NAME"], "seg": "fintech", "icp": "FIN-2", "country": "US", "site": (b.get("WEBADDR") or "").strip(),
                    "hq": f"{(b.get('CITY') or '').title()}, {b.get('STALP', '')}", "assets_usd_m": round((b.get("ASSET") or 0) / 1000),
                    "src": "FDIC BankFind", "url": f"https://banks.data.fdic.gov/bankfind-suite/bankfind/details/{b['CERT']}"})
    if not banks:
        return out, uni
    rep = max(b.get("REPDTE", "") for b in banks.values())  # MM/DD/YYYY
    m, d_, y = rep.split("/")
    now, prev = f"{y}{m}{d_}", f"{int(y) - 1}{m}{d_}"
    fin = {}
    for r in (now, prev):
        rows = _fdic(ctx, "financials", filters=f"REPDTE:{r} AND ASSET:[{int(lo * 0.7)} TO {hi * 2}]",
                     fields="CERT,REPDTE,LNLSNET,NCLNLSR,ASSET", limit=10000).get("data", [])
        for x in rows:
            fin[(x["data"]["CERT"], r)] = x["data"]
    date = f"{y}-{m}-{d_}"
    for cert, b in banks.items():
        a, p = fin.get((cert, now)), fin.get((cert, prev))
        if not a or not p or not p.get("LNLSNET"):
            continue
        g = (a["LNLSNET"] - p["LNLSNET"]) / p["LNLSNET"]
        url = f"https://banks.data.fdic.gov/bankfind-suite/bankfind/details/{cert}"
        if g >= 0.25:
            out.append(ctx["lead"]("fdic", "fintech", "FIN-2", b["NAME"], "loan_growth", date,
                                   f"Loans +{g:.0%} in a year (to ${a['LNLSNET'] / 1e6:,.2f}bn), assets ${a['ASSET'] / 1e6:,.1f}bn — FDIC call report {date}",
                                   url, FIN2_ANG["loan_growth"], 78))
        nc, ncp = a.get("NCLNLSR") or 0, p.get("NCLNLSR") or 0
        if nc >= 1.5 and nc - ncp >= 0.75:
            out.append(ctx["lead"]("fdic", "fintech", "FIN-2", b["NAME"], "credit_risk", date,
                                   f"Noncurrent loans {nc:.2f}% of the book (a year ago {ncp:.2f}%) — FDIC call report {date}",
                                   url, FIN2_ANG["credit_risk"], 82))
    since = (ctx["TODAY"] - dt.timedelta(days=120)).isoformat()
    hist = _fdic(ctx, "history", filters=f"PROCDATE:[{since} TO *]",
                 fields="INSTNAME,CHANGECODE_DESC,EFFDATE,ACQ_INSTNAME,OUT_INSTNAME,CERT,ACQ_CERT", limit=10000).get("data", [])
    seen = set()
    for x in hist:
        h = x["data"]
        desc = h.get("CHANGECODE_DESC") or ""
        if not re.search(r"merg|acqui|absorb|purchase", desc, re.I) or "Branch" in desc:
            continue
        acq = h.get("ACQ_INSTNAME") or h.get("INSTNAME") or ""
        tgt = h.get("OUT_INSTNAME") or ""
        if not acq or acq == tgt or (acq, tgt) in seen:
            continue
        seen.add((acq, tgt))
        out.append(ctx["lead"]("fdic", "fintech", "FIN-2", acq, "ma", (h.get("EFFDATE") or "")[:10],
                               f"{desc}: {tgt or 'another institution'} (FDIC)",
                               f"https://banks.data.fdic.gov/bankfind-suite/bankfind/details/{h.get('ACQ_CERT') or h.get('CERT')}",
                               FIN2_ANG["ma"], 80))
    return out, uni


HUBS = {"Q228": "Andorra", "Q235": "Monaco", "Q32": "Luxembourg", "Q347": "Liechtenstein", "Q39": "Switzerland",
        "Q334": "Singapore", "Q424": "Cambodia"}


def wiki_banks(ctx):
    """Banks in the wealth hubs and target markets (Lucid Wealth, Talk to Your Data, Risk Radar) from Wikidata."""
    q = ("SELECT ?b ?bLabel ?site ?c WHERE { ?b wdt:P31/wdt:P279* wd:Q22687; wdt:P17 ?c. VALUES ?c {"
         + " ".join("wd:" + k for k in HUBS) + "} OPTIONAL{?b wdt:P856 ?site} FILTER NOT EXISTS {?b wdt:P576 ?d} "
         'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }')
    data = ctx["jget"]("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"}), timeout=90)
    uni, seen = [], set()
    for b in data.get("results", {}).get("bindings", []):
        name = b["bLabel"]["value"]
        if re.match(r"^Q\d+$", name) or norm(name) in seen:
            continue
        seen.add(norm(name))
        uni.append({"name": name, "seg": "fintech", "icp": "FIN-2", "country": HUBS[b["c"]["value"].split("/")[-1]],
                    "site": b.get("site", {}).get("value", ""), "src": "Wikidata", "url": b["b"]["value"]})
    return uni


NEWS_KIND = [
    (r"\b(appoints?|names?|hires?|new (ceo|cto|cio|chief))\b", "leadership"),
    (r"\b(acquir|merger|merge|takeover|to buy)\w*", "ma"),
    (r"\b(core banking|platform|migrat|selects|goes live|moderni[sz])\w*", "platform"),
    (r"\b(fined?|penalt|sanction|enforcement|regulator)\w*", "warning"),
    (r"\b(launch|unveil|introduc)\w*", "product"),
    (r"\b(expands?|opens?|new office|enters)\b", "expansion"),
    (r"\b(outage|breach|hack|cyber ?attack|ransomware)\w*", "breach"),
    (r"\b(raises|funding|investment round|series [a-d])\b", "funding"),
]


def account_news(ctx, universe, gnews, per_run=10):
    """Named-company news: rotate through the universe, keep only headlines that carry the company's own name."""
    out = []
    if not universe:
        return out
    pool = sorted(universe, key=lambda u: (u.get("icp") != "FIN-2" or u.get("country") == "US", u["name"]))
    n = len(pool)
    start = ((ctx["TODAY"].toordinal() * 6 + dt.datetime.utcnow().hour // 4) * per_run) % n
    fails = 0
    for u in (pool[(start + i) % n] for i in range(min(per_run, n))):
        if fails >= 2:
            ctx["log"].append("account news: Google News rate-limited")
            break
        base = re.sub(r"\s+(AG|SA|S\.A\.|Ltd|Limited|plc|Inc\.?|N\.A\.|Bank AG)$", "", u["name"]).strip()
        try:
            arts = gnews(f'"{base}"', days=30, limit=30)
        except Exception as e:
            fails += 1
            ctx["log"].append(f"account news {base}: {e}")
            time.sleep(5)
            continue
        rx = re.compile(r"(?<![\w-])" + re.escape(base) + r"(?![\w-])", re.I)
        for a in arts:
            t = a["title"]
            if not rx.search(t):  # the company's own name, as written, not words scattered across the headline
                continue
            kind = next((k for rx, k in NEWS_KIND if re.search(rx, t, re.I)), None)
            if not kind:
                continue
            ang = {"FIN-2": {"leadership": "New leader at the bank: first 100 days — Talk to Your Data or Risk & Opportunity Radar as a quick win",
                             "ma": FIN2_ANG["ma"], "platform": "Bank platform change: data integration and reporting — Talk to Your Data",
                             "warning": "Sanctions or a regulator fine: Risk & Opportunity Radar — a compliance review before the event hits",
                             "product": "New bank product: client portal and RM cockpit — Lucid Wealth",
                             "expansion": "New market or booking centre: consolidated reporting and data — Talk to Your Data / Lucid Wealth",
                             "breach": "Security incident: audit and modernisation", "funding": "New money: platform and data modernisation"}}
            out.append(ctx["lead"]("news_co", u["seg"], u["icp"], u["name"], kind, a["date"], t, a["url"],
                                   ang.get(u["icp"], {}).get(kind, "Company event: verify it and write about it"), 70))
            out[-1]["country"] = u.get("country", "")
        time.sleep(2)
    return out


# ------------------------------------------------------------------ CPSC product recalls (consumer electronics, IND-1)
EMB = re.compile(r"firmware|software|wi-?fi|bluetooth|smart (home|plug|watch|lock|thermostat)|connected|electronic|charger|charging|"
                 r"batter(y|ies)|power (bank|station|supply)|e-?bikes?|scooters?|thermostats?|sensors?|controllers?|speakers?|headphones?|"
                 r"cameras?|lithium|lamps?|led|monitors?|routers?|drones?", re.I)


def cpsc(ctx, days=60):
    start = (ctx["TODAY"] - dt.timedelta(days=days)).isoformat()
    rows = ctx["jget"]("https://www.saferproducts.gov/RestWebServices/Recall?" + urllib.parse.urlencode(
        {"format": "json", "RecallDateStart": start}), timeout=60)
    out = []
    for r in rows or []:
        title = r.get("Title") or ""
        if not EMB.search(title) or re.search(r"\b(fall|choking|drowning|entrapment|tip-?over|laceration)\b", title, re.I):
            continue  # the product itself must be electronic; mechanical hazards are not embedded work
        mf = [m.get("Name") for m in (r.get("Manufacturers") or []) if m.get("Name")]
        m = re.match(r"^(.+?)\s+(Recalls|Recall of|Announces Recall)\b", title)
        name = re.split(r",\s+of\s+", (mf[0] if mf else (m.group(1) if m else "")))[0].strip()
        if not name or len(name) > 80:
            continue
        hz = "; ".join(h.get("Name", "") for h in (r.get("Hazards") or []))[:120]
        out.append(ctx["lead"]("cpsc", "industrial", "IND-1", name, "recall", r.get("RecallDate", "")[:10],
                               f"CPSC recall: {title[:180]}" + (f" (hazard: {hz})" if hz else ""), r.get("URL") or "https://www.cpsc.gov/Recalls",
                               "Electronic product recall: firmware, power and test review — Embedded & CRA review or 1–2 embedded specialists", 78))
    return out
