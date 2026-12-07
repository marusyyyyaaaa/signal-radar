#!/usr/bin/env python3
"""Pull official participant lists of conferences that publish them as files (PDF guides, catalogues)
and save them as data/events/<event>-<year>.json. Sources that need a person to read the site
(speaker pages, partner logos) are added by Claude's daily research into the same files."""
import io, json, os, re, sys, urllib.request, datetime as dt
from pypdf import PdfReader

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = "Mozilla/5.0 (compatible; SignalRadar/1.0; +https://marusyyyyaaaa.github.io/signal-radar/)"
NM = "https://edge.sitecorecloud.io/nurnbergmes0e18-nmmultisite6e34-prod50da-6065/media/Project/NuernbergMesse/embedded-world/PDFs/"
SOURCES = [
    {"event": "embedded-world", "year": 2026, "kind": "pdf_booths", "role": "exhibitor",
     "url": NM + "embedded-en-20260220-pdf-guide-visitors.pdf", "start": "List of exhibitors", "stop": "jobs@embedded"},
    {"event": "embedded-world", "year": 2025, "kind": "pdf_booths", "role": "exhibitor",
     "url": NM + "embedded-world-pdf-exhibition-guide-2025.pdf", "start": "List of exhibitors", "stop": "jobs@embedded"},
]
BOOTH = re.compile(r"(\S.*?)\s+((?:\d{1,2}A?|[A-Z]\d?)-\d{1,4}[a-z]?(?:\s*/\s*\d{1,4}[a-z]?)?)\s*$")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()


def pdf_booths(src):
    reader = PdfReader(io.BytesIO(get(src["url"])))
    on, out = False, []
    for page in reader.pages:
        text = page.extract_text() or ""
        if not on and src["start"].lower() in text.lower() and BOOTH.search(text.split("\n")[-1] if text else ""):
            on = True
        elif not on and src["start"].lower() in text.lower():
            on = True
        if not on:
            continue
        if src["stop"].lower() in text.lower() and out:
            break
        for line in text.split("\n"):
            m = BOOTH.match(line.strip())
            if m and len(m.group(1)) > 1 and not m.group(1).lower().startswith(("hall", "halle", "page")):
                out.append({"company": m.group(1).strip(" .·"), "role": src["role"], "booth": m.group(2)})
    seen, uniq = set(), []
    for o in out:
        k = o["company"].lower()
        if k not in seen:
            seen.add(k)
            uniq.append(o)
    return uniq


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    for src in SOURCES:
        if only and src["event"] != only:
            continue
        path = os.path.join(ROOT, "data", "events", f"{src['event']}-{src['year']}.json")
        try:
            people = pdf_booths(src) if src["kind"] == "pdf_booths" else []
        except Exception as e:
            print("FAIL", src["event"], src["year"], e, file=sys.stderr)
            continue
        try:
            doc = json.load(open(path, encoding="utf-8"))
        except Exception:
            doc = {"event": src["event"], "year": src["year"], "participants": [], "sources": []}
        keep = [p for p in doc["participants"] if p.get("role") != src["role"] or p.get("manual")]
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
