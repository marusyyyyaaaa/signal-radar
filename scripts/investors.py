"""Investor base for Signal Radar: firms that invest in other companies, US and EU.

Sources (all public, no registration):
- SEC Form ADV monthly reports: exempt reporting advisers (venture capital and small private fund advisers)
  and registered advisers that manage private funds (PE, VC, growth, hedge).
- ESMA register: EU alternative investment fund managers (AIFM) and EuVECA venture capital managers.
- Wikidata: venture capital and private equity firms in the US and Europe (website, founded, HQ).
- SEC Form D pooled venture funds already collected by the radar: attached as "new fund" to the matching firm.

Writes investors.json (plain) to the path given as argv[1]. The workflow encrypts it with the INVESTORS_PASS
secret; plain data is never committed.
"""
import csv, datetime as dt, io, json, os, re, sys, time, urllib.parse, urllib.request, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = os.environ.get("SEC_UA") or "CHI Software Signal Radar research@chisw.com"
LOG = []

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sources_more import norm  # same company-name normalisation as the radar


def get(url, data=None, timeout=120, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


EU = {"AUSTRIA": "Австрія", "BELGIUM": "Бельгія", "BULGARIA": "Болгарія", "CROATIA": "Хорватія", "CYPRUS": "Кіпр",
      "CZECH REPUBLIC": "Чехія", "CZECHIA": "Чехія", "DENMARK": "Данія", "ESTONIA": "Естонія", "FINLAND": "Фінляндія",
      "FRANCE": "Франція", "GERMANY": "Німеччина", "GREECE": "Греція", "HUNGARY": "Угорщина", "IRELAND": "Ірландія",
      "ITALY": "Італія", "LATVIA": "Латвія", "LITHUANIA": "Литва", "LUXEMBOURG": "Люксембург", "MALTA": "Мальта",
      "NETHERLANDS": "Нідерланди", "POLAND": "Польща", "PORTUGAL": "Португалія", "ROMANIA": "Румунія", "SLOVAKIA": "Словаччина",
      "SLOVENIA": "Словенія", "SPAIN": "Іспанія", "SWEDEN": "Швеція", "LIECHTENSTEIN": "Ліхтенштейн", "NORWAY": "Норвегія",
      "ICELAND": "Ісландія"}


# ------------------------------------------------------------------ SEC Form ADV
def sec_zip_urls():
    page = get("https://www.sec.gov/data-research/sec-markets-data/information-about-registered-investment-advisers-exempt-reporting-advisers").decode("utf-8", "ignore")
    links = re.findall(r'href="([^"]+?/ia\d{6}(?:-exempt)?\.zip)"', page)
    links = [urllib.parse.urljoin("https://www.sec.gov", l) for l in links]
    ria = next((l for l in links if not l.endswith("-exempt.zip")), None)
    era = next((l for l in links if l.endswith("-exempt.zip")), None)
    return ria, era


def sheet_rows(zbytes):
    z = zipfile.ZipFile(io.BytesIO(zbytes))
    name = next(n for n in z.namelist() if re.search(r"\.(xlsx|csv|txt)$", n, re.I))
    raw = z.read(name)
    if name.lower().endswith(".xlsx"):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        ws.reset_dimensions()  # some SEC files declare a wrong sheet size and would be cut short
        it = ws.iter_rows(values_only=True)
        head = [str(h or "").strip() for h in next(it)]
        for r in it:
            yield dict(zip(head, ["" if v is None else str(v).strip() for v in r]))
    else:
        text = raw.decode("latin-1")
        for r in csv.DictReader(io.StringIO(text), delimiter="|" if text.count("|") > text.count(",") else ","):
            yield {k.strip(): (v or "").strip() for k, v in r.items() if k}


def col(head, *pats):
    for p in pats:
        for h in head:
            if re.search(p, h, re.I):
                return h
    return None


def sec_adv():
    out = []
    ria, era = sec_zip_urls()
    LOG.append(f"SEC ADV files: {ria} | {era}")
    for url, kind in ((era, "era"), (ria, "ria")):
        if not url:
            continue
        rows = sheet_rows(get(url))
        first = next(rows)
        head = list(first.keys())
        LOG.append(f"{kind} columns ({len(head)}): " + " | ".join(head[:60]))
        c = {"name": col(head, r"^Primary Business Name$", r"Primary Business Name", r"^1A$", r"Business Name"),
             "legal": col(head, r"^Legal Name$", r"Legal Name"),
             "city": col(head, r"Main Office City", r"^1F1-City$", r"City"),
             "state": col(head, r"Main Office State", r"^1F1-State$", r"State"),
             "country": col(head, r"Main Office Country", r"^1F1-Country$", r"Country"),
             "site": col(head, r"Website", r"^1I", r"Web"),
             "crd": col(head, r"Organization CRD", r"CRD"),
             "vc": col(head, r"2B\(1\)", r"^2B1"), "pf": col(head, r"2B\(2\)", r"^2B2"),
             "aum": col(head, r"5F\(2\)\(c\)", r"5F2c"), "pfund": col(head, r"^7B$", r"7B\b", r"^7B\(")}
        LOG.append(f"{kind} mapped: {c}")
        n_rows = 0
        for r in [first] + list(rows):
            n_rows += 1
            name = r.get(c["name"] or "", "") or r.get(c["legal"] or "", "")
            if not name:
                continue
            g = lambda k: r.get(c[k] or "", "")
            if kind == "era":
                vc = g("vc").upper().startswith("Y")
                typ = "VC-фонд (SEC, exempt venture capital adviser)" if vc else "Менеджер приватних фондів (SEC, exempt)"
            else:
                if c["pfund"] and not g("pfund").upper().startswith("Y"):
                    continue  # registered adviser without private funds: wealth/retail, not an investor in companies
                typ = "Менеджер приватних фондів PE/VC/growth/hedge (SEC, registered)"
            try:
                aum = round(float(re.sub(r"[^\d.]", "", g("aum")) or 0) / 1e6, 1)
            except ValueError:
                aum = 0
            ctry = g("country").upper()
            if ctry and ctry not in ("UNITED STATES", "US", "USA"):
                continue  # US file: keep US firms; EU firms come from ESMA
            social = re.compile(r"linkedin|twitter|x\.com|facebook|youtube|instagram|vimeo|medium\.com|github|crunchbase|bloomberg", re.I)
            site = next((u for u in re.split(r"[\s,;|]+", g("site")) if u and "." in u and not social.search(u)), "")
            crd = g("crd")
            out.append({"name": title(name), "type": typ, "region": "США", "country": "США",
                        "city": ", ".join(x for x in (title(g("city")), g("state")) if x), "site": site.lower(),
                        "aum_usd_m": aum or "", "src": "SEC Form ADV",
                        "url": f"https://adviserinfo.sec.gov/firm/summary/{crd}" if crd else "https://adviserinfo.sec.gov/"})
        LOG.append(f"{kind}: {n_rows} rows read, {len(out)} kept so far")
    return out


def title(s):
    s = (s or "").strip()
    if s.isupper():
        s = " ".join(w if len(w) <= 3 and w.isalpha() and w in {"LLC", "LP", "LLP", "INC", "II", "III", "IV", "USA", "AG", "SA", "BV"} else w.capitalize() for w in s.split())
    return s


# ------------------------------------------------------------------ ESMA register (EU)
def esma():
    out = []
    for code, typ in (("evc", "VC-фонд (EuVECA, реєстр ESMA)"), ("aif", "Менеджер альтернативних фондів PE/VC (AIFM, реєстр ESMA)")):
        start = 0
        while True:
            q = urllib.parse.urlencode({"q": f"entity_type:ae AND ae_entityTypeCode:{code}", "wt": "json", "rows": 1000, "start": start})
            d = json.loads(get("https://registers.esma.europa.eu/solr/esma_registers_upreg/select?" + q))
            docs = d.get("response", {}).get("docs", [])
            for x in docs:
                if (x.get("ae_status") or "").lower() != "active":
                    continue
                if x.get("ae_officeType") and x["ae_officeType"] != "Head office":
                    continue
                st = (x.get("ae_homeMemberState") or "").upper()
                out.append({"name": x.get("ae_entityName", ""), "type": typ, "region": "ЄС",
                            "country": EU.get(st, st.title()), "city": address_city(x.get("ae_headOfficeAddress") or ""),
                            "address": x.get("ae_headOfficeAddress") or "", "site": (x.get("ae_website") or "").lower(),
                            "lei": x.get("ae_lei") or "", "regulator": x.get("ae_competentAuthority") or "",
                            "src": "ESMA register", "url": f"https://registers.esma.europa.eu/publication/searchRegister?core=esma_registers_upreg"})
            start += len(docs)
            if not docs or start >= d.get("response", {}).get("numFound", 0):
                break
    return out


def address_city(a):
    m = re.search(r"\b\d{4,5}\s+([A-Za-zÀ-ÿ\-. ]{2,40})$", a.strip())
    return m.group(1).strip() if m else ""


# ------------------------------------------------------------------ Wikidata VC / PE firms
WD_COUNTRIES = {"Q30": ("США", "США"), "Q183": ("Німеччина", "ЄС"), "Q142": ("Франція", "ЄС"), "Q29": ("Іспанія", "ЄС"),
                "Q38": ("Італія", "ЄС"), "Q55": ("Нідерланди", "ЄС"), "Q34": ("Швеція", "ЄС"), "Q35": ("Данія", "ЄС"),
                "Q33": ("Фінляндія", "ЄС"), "Q27": ("Ірландія", "ЄС"), "Q31": ("Бельгія", "ЄС"), "Q40": ("Австрія", "ЄС"),
                "Q36": ("Польща", "ЄС"), "Q32": ("Люксембург", "ЄС"), "Q45": ("Португалія", "ЄС"), "Q213": ("Чехія", "ЄС"),
                "Q191": ("Естонія", "ЄС"), "Q211": ("Латвія", "ЄС"), "Q37": ("Литва", "ЄС"), "Q218": ("Румунія", "ЄС"),
                "Q28": ("Угорщина", "ЄС"), "Q41": ("Греція", "ЄС"), "Q20": ("Норвегія", "ЄС"), "Q39": ("Швейцарія", "ЄС"),
                "Q145": ("Велика Британія", "ЄС")}


def wikidata():
    vals = " ".join("wd:" + k for k in WD_COUNTRIES)
    out = []
    for kind, pat in (("VC", "wdt:P31 wd:Q3487908"), ("VC", "wdt:P452 wd:Q219409"), ("PE", "wdt:P31 wd:Q5418962"), ("PE", "wdt:P452 wd:Q476115")):
        q = f"""SELECT ?x ?xLabel ?c ?site ?founded ?hqLabel WHERE {{ ?x {pat}; wdt:P17 ?c. VALUES ?c {{ {vals} }}
          OPTIONAL {{ ?x wdt:P856 ?site }} OPTIONAL {{ ?x wdt:P571 ?founded }} OPTIONAL {{ ?x wdt:P159 ?hq }}
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }} }}"""
        try:
            d = json.loads(get("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"}), timeout=90))
        except Exception as e:
            LOG.append(f"wikidata {pat}: {e}")
            continue
        for b in d["results"]["bindings"]:
            name = b["xLabel"]["value"]
            if re.match(r"^Q\d+$", name):
                continue
            ctry, reg = WD_COUNTRIES[b["c"]["value"].split("/")[-1]]
            out.append({"name": name, "type": "VC-фонд" if kind == "VC" else "Private equity", "region": "США" if reg == "США" else "ЄС",
                        "country": ctry, "city": b.get("hqLabel", {}).get("value", ""), "site": b.get("site", {}).get("value", ""),
                        "founded": b.get("founded", {}).get("value", "")[:4], "src": "Wikidata", "url": b["x"]["value"]})
        time.sleep(2)
    return out


# ------------------------------------------------------------------ merge
def bare(u):
    return re.sub(r"^(https?://)?(www\.)?", "", (u or "").lower()).split("/")[0]


def previous():
    """The last published base, decrypted with the team passphrase, so crawl results and deal history carry over."""
    pw = os.environ.get("INVESTORS_PASS")
    if not pw:
        return {}
    try:
        import base64, gzip
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
        from cryptography.hazmat.primitives import hashes
        m = json.load(open(os.path.join(ROOT, "data", "investors", "meta.json")))
        k = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=base64.b64decode(m["salt"]), iterations=m["iterations"]).derive(pw.encode())
        b = open(os.path.join(ROOT, "data", "investors", "data.bin"), "rb").read()
        d = json.loads(gzip.decompress(AESGCM(k).decrypt(b[:12], b[12:], None)))
        return {r["name"]: r for r in d.get("items", [])}
    except Exception as e:
        LOG.append(f"previous base: {e}")
        return {}


def it_focus(r):
    w = r.get("web") or {}
    if w.get("error"):
        w = {}
    tech, non = set(w.get("tech_words") or []), set(w.get("nontech_words") or [])
    services = sorted(tech & {"it services", "outsourc", "engineering services", "digital transformation", "software development"})
    is_vc = r["type"].startswith("VC")  # venture funds back technology by default
    if r.get("deals") or (len(tech) >= 3 and len(non) <= 1) or (is_vc and not non and (tech or not w)):
        r["focus"] = "IT і технології"
    elif tech and len(tech) > len(non):
        r["focus"] = "Частково технології"
    else:
        r["focus"] = "Інше або невідомо"
    if services:
        r["services_focus"] = services  # backs IT services / engineering firms: closest to CHI
    r["evidence"] = sorted(tech)[:8]


def main(path):
    import investors_enrich as E
    found, counts = [], {}
    for name, fn in (("SEC Form ADV", sec_adv), ("ESMA register", esma), ("Wikidata", wikidata)):
        try:
            got = fn()
        except Exception as e:
            got = []
            LOG.append(f"{name}: {e}")
        counts[name] = len(got)
        found += got
        print(f"{name}: {len(got)}", file=sys.stderr)
    by = {}
    for r in found:
        k = norm(r["name"])
        if not k:
            continue
        cur = by.get(k)
        if not cur:
            r["sources"] = [{"src": r.pop("src"), "url": r.pop("url")}]
            by[k] = r
            continue
        cur["sources"].append({"src": r["src"], "url": r["url"]})
        for f, v in r.items():
            if f not in ("src", "url", "sources") and v and not cur.get(f):
                cur[f] = v
        if r["src"] == "Wikidata" and r.get("type"):
            cur["type"] = cur["type"] if "VC" in cur["type"] else cur["type"]
    # fresh venture funds from SEC Form D (radar data): attach to the firm whose name opens the fund's name
    try:
        auto = json.load(open(os.path.join(ROOT, "data", "auto.json"), encoding="utf-8"))["items"]
    except Exception:
        auto = []
    names = sorted(by.keys(), key=len, reverse=True)
    for it in auto:
        if it.get("source") != "sec" or "Venture Capital Fund" not in it.get("detail", ""):
            continue
        fn = norm(it["company"])
        hit = next((k for k in names if len(k) >= 5 and (fn == k or fn.startswith(k + " "))), None)
        if hit:
            by[hit].setdefault("funds", []).append({"name": it["company"], "date": it["date"], "detail": it["detail"], "url": it["url"]})
    prev = previous()
    for r in by.values():  # carry over deals and older crawl results
        old = prev.get(r["name"])
        if old:
            if old.get("deals"):
                seen = set()
                r["deals"] = [d for d in old["deals"] if not ((d["company"].lower(), d["date"]) in seen or seen.add((d["company"].lower(), d["date"])))]
            if old.get("web") and not old["web"].get("error"):
                r["web"] = old["web"]
    done, todo = E.crawl(list(by.values()), {}, budget_s=int(os.environ.get("CRAWL_SECONDS", "3600")))
    counts["Сайти перевірено"] = done
    LOG.append(f"crawl: {done} of {todo} sites")
    idx = {k: v["name"] for k, v in by.items() if len(k) >= 5}
    got = E.deals(idx, norm)
    nd = 0
    for name, ds in got.items():
        r = by[norm(name)]
        have = {(d["company"].lower(), d["date"]) for d in r.get("deals", [])} | {d["url"] for d in r.get("deals", [])}
        for d in ds:
            if d["url"] not in have and (d["company"].lower(), d["date"]) not in have:
                have.add((d["company"].lower(), d["date"]))
                r.setdefault("deals", []).append(d)
                nd += 1
    counts["Нові угоди з новин"] = nd
    for r in by.values():
        it_focus(r)
    items = sorted(by.values(), key=lambda r: (-(r.get("aum_usd_m") or 0) if isinstance(r.get("aum_usd_m"), (int, float)) else 0, r["name"]))
    for r in items:
        if r.get("site"):
            r["site"] = bare(r["site"])
    data = {"built": dt.date.today().isoformat(), "counts": counts, "total": len(items), "log": LOG[-20:], "items": items}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("investors:", len(items), counts, file=sys.stderr)
    for l in LOG:
        print("LOG", l[:600], file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1])
