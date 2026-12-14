"""Trigger sources added in Dec 2026 (LeadGen deck): official SEC filings that name a company and a trigger.

- 8-K Item 5.02: new CTO / CIO / CDO / CISO / COO at US-listed companies (leadership, the strongest outbound trigger)
- 8-K Item 1.05: material cybersecurity incident (breach)
- 10-K / 10-Q / 8-K: material weakness in IT general controls (compliance / modernisation need)

Uses SEC EDGAR full-text search (efts.sec.gov), standard library only. The segment comes from the filer's SIC code;
filers outside CHI's industries are skipped. Every item links to the filing index on sec.gov.
"""
import datetime as dt
import json
import re
import time
import urllib.parse

FTS = "https://efts.sec.gov/LATEST/search-index?"

# SIC code ranges -> (seg, icp, practice)
SIC_MAP = [
    ((6020, 6036), ("fintech", "FIN-2", "modern")),
    ((6099, 6099), ("fintech", "FIN-1", "modern")),
    ((6141, 6163), ("fintech", "FIN-2", "data_ai")),
    ((6199, 6289), ("fintech", "FIN-1", "modern")),
    ((6311, 6411), ("insurance", "INS-1", "modern")),
    ((6500, 6553), ("proptech", "PRP-1", "product")),
    ((6798, 6798), ("proptech", "PRP-1", "enterprise")),
    ((4011, 4789), ("logistics", "LOG-1", "enterprise")),
    ((5200, 5999), ("retail", "RTL-1", "data_ai")),
    ((3841, 3845), ("healthtech", "HLT-1", "embedded")),
    ((8731, 8734), ("healthtech", "HLT-3", "data_ai")),
    ((3500, 3699), ("industrial", "IND-1", "embedded")),
    ((3711, 3829), ("industrial", "IND-1", "embedded")),
]

TECH_ROLE = re.compile(r"chief (technology|information|digital|data|product|operating|information security|ai|artificial intelligence) officer|"
                       r"\b(cto|cio|cdo|ciso|coo)\b", re.I)


def seg_for(sics):
    for s in sics or []:
        try:
            n = int(s)
        except (TypeError, ValueError):
            continue
        for (lo, hi), v in SIC_MAP:
            if lo <= n <= hi:
                return v
    return None


def clean_name(display):
    # "ACME Bancorp, Inc.  (ACMB)  (CIK 0000123456)" -> "ACME Bancorp, Inc."
    return re.sub(r"\s*\((CIK \d+|[A-Z0-9.\-, ]{1,12})\)", "", display or "").strip()


def search(ctx, q, forms, days, pages=2):
    end = ctx["TODAY"]
    start = end - dt.timedelta(days=days)
    hits = []
    for p in range(pages):
        params = {"q": q, "forms": forms, "dateRange": "custom", "startdt": start.isoformat(), "enddt": end.isoformat(), "from": str(p * 100)}
        try:
            j = json.loads(ctx["http"](FTS + urllib.parse.urlencode(params), retries=1))
        except Exception as e:
            ctx["log"].append(f"sec fts '{q[:40]}': {e}")
            break
        got = (j.get("hits") or {}).get("hits") or []
        hits += got
        if len(got) < 100:
            break
        time.sleep(0.5)
    return hits


def _items(ctx, hits, need_item, signal, detail_fn, angle_fn, score):
    out, seen = [], set()
    for h in hits:
        s = h.get("_source") or {}
        items = [str(x) for x in (s.get("items") or [])]
        if need_item and need_item not in items:
            continue
        seg = seg_for(s.get("sics"))
        if not seg:
            continue
        name = clean_name((s.get("display_names") or [""])[0])
        cik = str((s.get("ciks") or [""])[0]).lstrip("0")
        adsh = s.get("adsh") or (h.get("_id") or "").split(":")[0]
        if not name or not cik or not adsh or (name, signal) in seen:
            continue
        seen.add((name, signal))
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{adsh}-index.htm"
        loc = ", ".join(s.get("biz_locations") or [])
        it = ctx["lead"]("sec_fts", seg[0], seg[1], name, signal, s.get("file_date", ""), detail_fn(s, loc), url, angle_fn(seg), score)
        it["practice"] = seg[2]
        it["country"] = "United States"
        if loc:
            it["hq"] = loc
        out.append(it)
    return out


def sec_leaders(ctx, days=10):
    hits = []  # one phrase per request: OR-queries make the full-text search answer 500
    for q in ('"Chief Technology Officer"', '"Chief Information Officer"', '"Chief Digital Officer"', '"Chief Data Officer"', '"Chief Information Security Officer"'):
        hits += search(ctx, q, "8-K", days, pages=2)
        time.sleep(0.5)
    return _items(ctx, hits, "5.02", "leadership",
                  lambda s, loc: f"8-K Item 5.02 filed {s.get('file_date', '')}: officer change naming a technology, data or information leader (see filing)",
                  lambda seg: "New technology leader (SEC 8-K): congratulate first, then ask about priorities for the first 100 days",
                  72)


def sec_incidents(ctx, days=30):
    hits = search(ctx, '"material cybersecurity incident"', "8-K", days)
    return _items(ctx, hits, "1.05", "breach",
                  lambda s, loc: f"8-K Item 1.05 filed {s.get('file_date', '')}: material cybersecurity incident disclosed",
                  lambda seg: "Disclosed cyber incident: remediation, resilience and modernisation of affected systems",
                  70)


def sec_material_weakness(ctx, days=30):
    hits = search(ctx, '"material weakness" "information technology general controls"', "10-Q,10-K,8-K", days)
    return _items(ctx, hits, "", "material_weakness",
                  lambda s, loc: f"{s.get('form') or s.get('file_type') or 'Filing'} filed {s.get('file_date', '')}: material weakness in IT general controls reported",
                  lambda seg: "IT control weakness to remediate: access, change management and system integration work with a clear deadline",
                  66)


def all_sec(ctx):
    out = []
    for fn in (sec_leaders, sec_incidents, sec_material_weakness):
        try:
            out += fn(ctx)
        except Exception as e:
            ctx["log"].append(f"{fn.__name__}: {e}")
        time.sleep(1)
    return out
