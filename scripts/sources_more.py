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
        ("firmware", "industrial", "IND-1", "Вразливість у прошивці: Embedded & CRA review, secure boot, OTA, vulnerability handling", 82),
        ("PLC", "industrial", "IND-1", "Вразливість у ПЛК / контролері: embedded-аудит, патч-процес, CRA", 84),
        ("SCADA", "industrial", "IND-1", "Вразливість SCADA/HMI: аудит, оновлення, Qt-інтерфейси", 82),
        ("medical", "healthtech", "HLT-1", "Вразливість медичного продукту: Cyber & Software Gap Review, SBOM, патч-процес для FDA", 88),
        ("infusion", "healthtech", "HLT-1", "Вразливість інфузійної системи: кібераудит, SBOM, патч-процес", 90),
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
     "Компанія виграла держконтракт США на розробку ПЗ: запропонувати аутстаф / субпідряд під строки", 74),
    (["334510", "339112", "334516", "334517"], "healthtech", "HLT-1", "award",
     "Виробник медобладнання отримав федеральний контракт: масштаб, embedded, companion app", 76),
    (["334513", "335314", "333249", "334519"], "industrial", "IND-1", "award",
     "Виробник обладнання отримав контракт: embedded, телеметрія, HMI, інтеграції", 74),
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
                                       f"Контракт ${amt:,.0f} від {title(r.get('Awarding Agency') or '')}: {desc}",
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
                               "Оновлення ПЗ у пристрої класу III: розробка, верифікація, кібердокументація для FDA", 80))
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
    PEOPLE = [("P169", "CEO"), ("P1037", "Керівник"), ("P488", "Голова ради"), ("P112", "Засновник")]
    ids = list(dict.fromkeys(v.get("id") for p in ("P159", "P17", "P452") + tuple(x[0] for x in PEOPLE) for v in val(p) if isinstance(v, dict) and v.get("id")))[:50]
    labels = {}
    if ids:
        l = ctx["jget"](api + urllib.parse.urlencode({"action": "wbgetentities", "ids": "|".join(ids), "props": "labels", "languages": "en|uk"}))
        for k, v in l.get("entities", {}).items():
            lb = v.get("labels", {})
            labels[k] = (lb.get("uk") or lb.get("en") or {}).get("value", "")
            labels["en:" + k] = (lb.get("en") or lb.get("uk") or {}).get("value", "")
    emp = [float(v.get("amount", 0)) for v in val("P1128") if isinstance(v, dict)]
    lab = lambda p: ", ".join(filter(None, (labels.get(v.get("id")) for v in val(p) if isinstance(v, dict))))
    d = ent.get("descriptions", {})
    return {"name": name, "site": next((v for v in val("P856") if isinstance(v, str)), ""),
            "employees": int(max(emp)) if emp else "", "hq": lab("P159"), "country": lab("P17"),
            "founded": (next((v.get("time", "") for v in val("P571") if isinstance(v, dict)), "") or "")[1:5],
            "industry": lab("P452"), "about": (d.get("uk") or d.get("en") or {}).get("value", ""),
            "wikidata": "https://www.wikidata.org/wiki/" + ent.get("id", ""),
            "people": [{"name": labels["en:" + v["id"]], "role": role, "src": "Wikidata", "url": "https://www.wikidata.org/wiki/" + v["id"]}
                       for p, role in PEOPLE for v in val(p) if isinstance(v, dict) and labels.get("en:" + str(v.get("id")))]}


def profiles(ctx, names, path, per_run=150, retry_days=30):
    """Keeps data/profiles.json: one Wikidata profile per company (exact-name match only), misses retried after a month."""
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
        if cur is None or (not cur.get("found") and cur.get("checked", "") < cutoff) or (cur.get("found") and "people" not in cur):
            todo.append((k, nm))
    done = 0
    for k, nm in todo[:per_run]:
        try:
            p = wd_profile(ctx, nm)
        except Exception as e:
            ctx["log"].append(f"profiles {nm}: {e}")
            continue
        store[k] = dict(p or {"name": nm}, found=bool(p), checked=today)
        done += 1
        time.sleep(0.3)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, separators=(",", ":"))
    return done, sum(1 for v in store.values() if v.get("found"))
