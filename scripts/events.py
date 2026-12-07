#!/usr/bin/env python3
# parser rev 6
"""Pull official participant lists of conferences that publish them as files (PDF guides, catalogues)
and save them as data/events/<event>-<year>.json. Sources that need a person to read the site
(speaker pages, partner logos) are added by Claude's daily research into the same files."""
import io, json, os, re, sys, urllib.request, datetime as dt
from pypdf import PdfReader
import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = "Mozilla/5.0 (compatible; SignalRadar/1.0; +https://marusyyyyaaaa.github.io/signal-radar/)"
NM = "https://edge.sitecorecloud.io/nurnbergmes0e18-nmmultisite6e34-prod50da-6065/media/Project/NuernbergMesse/embedded-world/PDFs/"
SOURCES = [
    {"event": "embedded-world", "year": 2026, "kind": "pdf_booths", "role": "exhibitor",
     "url": NM + "embedded-en-20260220-pdf-guide-visitors.pdf", "start": "List of exhibitors", "stop": "jobs@embedded"},
    {"event": "embedded-world", "year": 2025, "kind": "pdf_booths", "role": "exhibitor",
     "url": NM + "embedded-world-pdf-exhibition-guide-2025.pdf", "start": "List of exhibitors", "stop": "jobs@embedded"},
    {"event": "productronica", "year": 2025, "kind": "xlsx", "role": "exhibitor",
     "url": "https://exhibitors.productronica.com/download/informationmaterial/xls_productronica_Export_2025_en/productronica_export_2025_en.xlsx"},
    {"event": "productronica", "year": 2023, "kind": "xlsx", "role": "exhibitor",
     "url": "https://exhibitors.productronica.com/download/informationmaterial/xls_productronica_Export_2023_en/productronica_export_2023_en.xlsx"},
    {"event": "medteclive", "year": 2026, "kind": "pdf_booths", "role": "exhibitor",
     "url": "https://www.medteclive.com/media/raw/4999d0c917ce78d8ed9fdd560b1caaac351103f90dacad9695c920010ed4e264/2026-05-05_MedtecLIVE%202026_Ausstellerliste_Exhibitor%20list.pdf"},
]
BOOTH = re.compile(r"(\S.*?)\s+((?:\d{1,2}A?|[A-Z]\d?)-\d{1,4}[a-z]?(?:\s*/\s*\d{1,4}[a-z]?)?)\s*$")


def good_name(n):
    n = n.strip()
    return (len(n) > 1 and re.search(r"[A-Za-z]{2,}", n) and not re.match(r"^[TF]?\s*\+", n)
            and not re.search(r"\d{1,2}A?-\d{2,4}", n) and not n.lower().startswith(("hall", "halle", "page", "tel", "fax")))


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()


def pdf_booths(src):
    reader = PdfReader(io.BytesIO(get(src["url"])))
    out = []
    for page in reader.pages:
        lines = [l.strip() for l in (page.extract_text() or "").split("\n")]
        hits = [BOOTH.match(l) for l in lines]
        hits = [m for m in hits if m and good_name(m.group(1))]
        if len(hits) < 12:  # exhibitor-list pages carry dozens of "Company  hall-booth" lines; skip TOC and floor plans
            continue
        for m in hits:
            n = m.group(1).strip(" .·")
            sp = re.match(r"^(.+?),\s*(.+?),$", n)
            person_like = sp and all(re.fullmatch(r"[A-ZÄÖÜ][a-zäöüéè]+(?:[ -][A-ZÄÖÜ][A-Za-zäöüéè'.-]+){1,3}", x)
                                     for x in re.split(r"\s*&\s*", sp.group(1)))
            if sp and person_like:  # expert-panel lines read "Person, Company,"
                for person in re.split(r"\s*&\s*", sp.group(1)):
                    out.append({"company": sp.group(2).replace("\ufb01", "fi"), "role": "speaker", "name": person, "booth": m.group(2)})
            else:
                cc = re.match(r"^(.*\S)\s+([A-Z]{2})$", n)  # lists like "Company GmbH DE 3-216"
                if cc:
                    out.append({"company": cc.group(1), "country": cc.group(2), "role": src["role"], "booth": m.group(2)})
                else:
                    out.append({"company": n, "role": src["role"], "booth": m.group(2)})
    seen, uniq = set(), []
    for o in out:
        k = (o["company"] + "|" + o.get("name", "")).lower()
        if k not in seen:
            seen.add(k)
            uniq.append(o)
    return uniq


def xlsx(src):
    wb = openpyxl.load_workbook(io.BytesIO(get(src["url"])), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    hi = next(i for i, r in enumerate(rows[:15]) if r and any(isinstance(c, str) and re.search(r"(company|exhibitor|firma|aussteller|name)", c, re.I) for c in r))
    head = [str(c or "").strip().lower() for c in rows[hi]]
    def col(*keys):
        for k in keys:
            for i, h in enumerate(head):
                if k in h:
                    return i
        return None
    c_name = col("company", "exhibitor", "firma", "aussteller", "name")
    c_country = col("country", "land")
    c_city = col("city", "ort", "town")
    c_web = col("web", "internet", "url", "homepage")
    c_booth = col("stand", "booth", "hall")
    out = []
    for r in rows[hi + 1:]:
        if not r or c_name is None or not r[c_name]:
            continue
        g = lambda i: (str(r[i]).strip() if i is not None and r[i] is not None else "")
        out.append({k: v for k, v in {"company": g(c_name), "country": g(c_country), "city": g(c_city), "site": g(c_web).replace("https://", "").replace("http://", "").strip("/"),
                    "booth": g(c_booth), "role": src["role"]}.items() if v})
    return out


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    for src in SOURCES:
        if only and src["event"] != only:
            continue
        path = os.path.join(ROOT, "data", "events", f"{src['event']}-{src['year']}.json")
        try:
            people = pdf_booths(src) if src["kind"] == "pdf_booths" else xlsx(src) if src["kind"] == "xlsx" else []
        except Exception as e:
            print("FAIL", src["event"], src["year"], e, file=sys.stderr)
            continue
        try:
            doc = json.load(open(path, encoding="utf-8"))
        except Exception:
            doc = {"event": src["event"], "year": src["year"], "participants": [], "sources": []}
        keep = [p for p in doc["participants"] if p.get("manual")]
        doc["participants"] = keep + people
        doc["sources"] = sorted(set(doc.get("sources", []) + [src["url"]]))
        doc["updated"] = dt.date.today().isoformat()
        json.dump(doc, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
        print(src["event"], src["year"], len(people), "participants")
    # index of what we have
    idx = {}
    for f in sorted(os.listdir(os.path.join(ROOT, "data", "events"))):
        if f.endswith(".json") and f != "index.json":
            d = json.load(open(os.path.join(ROOT, "data", "events", f), encoding="utf-8"))
            roles = {}
            for p in d.get("participants", []):
                roles[p.get("role", "participant")] = roles.get(p.get("role", "participant"), 0) + 1
            idx.setdefault(d["event"], []).append({"year": d["year"], "file": f"data/events/{f}", "counts": roles})
    json.dump(idx, open(os.path.join(ROOT, "data", "events", "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)


if __name__ == "__main__":
    main()
