import re
"""Extra signal sources that need a server (no CORS): public job boards of applicant tracking systems
and the company's own news / press page. Standard library only."""
import json, re, urllib.request, urllib.parse
from html import unescape
import xml.etree.ElementTree as ET

UA = "Mozilla/5.0 (compatible; SignalRadar/1.0; +https://marusyyyyaaaa.github.io/signal-radar/)"
ENG = re.compile(r"(engineer|developer|firmware|embedded|software|devops|\bdata\b|\bqa\b|test automation|architect|programmer|\bsre\b|machine learning|\bml\b|\bai\b|platform)", re.I)
EMB = re.compile(r"(firmware|embedded|rtos|yocto|hardware|electronics|fpga|linux kernel)", re.I)
DATA = re.compile(r"(\bdata\b|machine learning|\bml\b|\bai\b|analytics|databricks|snowflake)", re.I)
LEGACY = re.compile(r"(\.net|c#|java\b|cobol|mainframe|modernization|migration)", re.I)


def _get(url, timeout=12, as_json=True):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/html, */*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(3_000_000).decode("utf-8", "replace")
    return json.loads(raw) if as_json else raw


def slugs(name, site=""):
    base = re.sub(r"\b(inc|llc|ltd|gmbh|ag|sa|bv|plc|corp|corporation|co|company|limited|group|holdings?|technologies|technology)\b\.?", "", name.lower())
    words = re.findall(r"[a-z0-9]+", base)
    out = []
    if site:
        out.append(re.sub(r"^www\.", "", site.lower()).split(".")[0])
    if words:
        # exact-name slugs only: the first word alone matches other companies' boards too often
        out += ["".join(words), "-".join(words)]
    return [s for s in dict.fromkeys(out) if len(s) >= 3][:3]


def ats_jobs(name, site=""):
    """Try the public job-board APIs; return the first board found with its titles."""
    for s in slugs(name, site):
        tries = [
            ("Greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{s}/jobs", lambda j: [(x.get("title", ""), x.get("absolute_url", "")) for x in j.get("jobs", [])], f"https://boards.greenhouse.io/{s}"),
            ("Lever", f"https://api.lever.co/v0/postings/{s}?mode=json", lambda j: [(x.get("text", ""), x.get("hostedUrl", "")) for x in (j if isinstance(j, list) else [])], f"https://jobs.lever.co/{s}"),
            ("Ashby", f"https://api.ashbyhq.com/posting-api/job-board/{s}", lambda j: [(x.get("title", ""), x.get("jobUrl", "")) for x in j.get("jobs", [])], f"https://jobs.ashbyhq.com/{s}"),
            ("Workable", f"https://apply.workable.com/api/v1/widget/accounts/{s}", lambda j: [(x.get("title", ""), x.get("url", "")) for x in j.get("jobs", [])], f"https://apply.workable.com/{s}/"),
            ("SmartRecruiters", f"https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=100", lambda j: [(x.get("name", ""), "") for x in j.get("content", [])], f"https://jobs.smartrecruiters.com/{s}"),
            ("Recruitee", f"https://{s}.recruitee.com/api/offers/", lambda j: [(x.get("title", ""), x.get("careers_url", "")) for x in j.get("offers", [])], f"https://{s}.recruitee.com/"),
        ]
        for ats, url, parse, board in tries:
            try:
                jobs = parse(_get(url))
            except Exception:
                continue
            if jobs:
                return summarize(ats, board, jobs)
        try:  # Personio (common in DACH) publishes XML
            root = ET.fromstring(_get(f"https://{s}.jobs.personio.de/xml", as_json=False))
            jobs = [(p.findtext("name") or "", "") for p in root.iter("position")]
            if jobs:
                return summarize("Personio", f"https://{s}.jobs.personio.de/", jobs)
        except Exception:
            pass
    return None


def summarize(ats, board, jobs):
    titles = [unescape(t) for t, _ in jobs if t]
    intern = re.compile(r"\b(intern|internship|trainee|working student|werkstudent|praktikant|stagiaire|apprentice)\b", re.I)
    eng_all = [t for t in titles if ENG.search(t)]
    eng = [t for t in eng_all if not intern.search(t)]   # internships do not show a capacity gap
    return {"ats": ats, "url": board, "total": len(titles), "eng": len(eng), "interns": len(eng_all) - len(eng),
            "embedded": sum(1 for t in titles if EMB.search(t)), "data": sum(1 for t in titles if DATA.search(t)),
            "legacy": sum(1 for t in titles if LEGACY.search(t)), "sample": eng[:5] or titles[:5],
            "all": [t for t in titles if not intern.search(t)]}


def hiring_text(j):
    parts = [f"engineering: {j['eng']}"]
    if j["embedded"]:
        parts.append(f"embedded/firmware: {j['embedded']}")
    if j["data"]:
        parts.append(f"data/AI: {j['data']}")
    if j["legacy"]:
        parts.append(f".NET/Java/migration: {j['legacy']}")
    if j.get("interns"):
        parts.append(f"internships (not counted): {j['interns']}")
    return f"{j['total']} open roles ({', '.join(parts)}) on {j['ats']}. E.g.: {'; '.join(j['sample'][:3])}"


def website(name):
    """Official website from Wikidata (P856)."""
    api = "https://www.wikidata.org/w/api.php?"
    s = _get(api + urllib.parse.urlencode({"action": "wbsearchentities", "search": name, "language": "en", "type": "item", "limit": "3", "format": "json"}))
    ids = "|".join(x["id"] for x in s.get("search", []))
    if not ids:
        return ""
    e = _get(api + urllib.parse.urlencode({"action": "wbgetentities", "ids": ids, "props": "claims", "format": "json"}))
    for ent in e.get("entities", {}).values():
        for c in ent.get("claims", {}).get("P856", []):
            v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
            if v:
                return v
    return ""


def site_news(name, site=""):
    """Headlines from the company's own news / press page."""
    home = site if site.startswith("http") else ("https://" + site if site else website(name))
    if not home:
        return None
    html = _get(home, as_json=False)
    links = re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', html, re.S | re.I)
    page = next((urllib.parse.urljoin(home, h) for h, t in links
                 if re.search(r"/(news|press|newsroom|media|press-releases|blog|insights|updates)/?$", h, re.I)), None)
    if not page:
        return None
    html2 = _get(page, as_json=False)
    heads = []
    for h, t in re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', html2, re.S | re.I):
        text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", t))).strip()
        if 30 <= len(text) <= 160 and re.search(r"/(news|press|blog|media|insights)/[^/]+", h, re.I) and text not in heads:
            heads.append(text)
        if len(heads) >= 5:
            break
    return {"page": page, "headlines": heads} if heads else None
