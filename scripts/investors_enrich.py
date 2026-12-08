"""Enrichment for the investor base.

crawl(items): visits each investor's own website (home page, portfolio page, contact page) and keeps
  - a short description (meta description or first paragraph),
  - IT focus: technology words found on the site, with the words as evidence,
  - portfolio: company names listed on the portfolio page,
  - general contacts published by the firm: role addresses (info@, contact@, pitch@...), office phone, contact page.
  Personal e-mail addresses of named people are not collected.
deals(names): funding and acquisition headlines from Google News ("X raises $20M led by Y", "Y acquires X",
  "Y invests in X"), matched to the investor base, with company, amount, round, date and link.
"""
import concurrent.futures as cf, datetime as dt, re, time, urllib.parse, urllib.request
from html import unescape
from xml.etree import ElementTree as ET

UA = "Mozilla/5.0 (compatible; CHI-SignalRadar/1.0; +https://marusyyyyaaaa.github.io/signal-radar/)"
TECH = re.compile(r"\b(software development|software|saas|b2b|enterprise software|information technology|it services|digital|deep ?tech|artificial intelligence|\bai\b|"
                  r"machine learning|fintech|healthtech|insurtech|cyber ?security|cloud|data|platform|internet|technology|tech|marketplace|"
                  r"developer|devops|automation|iot|robotics|semiconductor|outsourc|engineering services|digital transformation)\b", re.I)
NOT_TECH = re.compile(r"\b(real estate|property|infrastructure fund|mining|oil and gas|agricultur|farmland|timber|hotel|restaurant|"
                      r"bonds?|fixed income|municipal|mortgage|credit fund|hedge fund)\b", re.I)
ROLE_MAIL = re.compile(r"^(info|contact|contacts|hello|hi|office|mail|enquiries|inquiries|ir|investor\.?relations|investors|pitch|deals?|"
                       r"dealflow|startups?|plans|bizdev|partnerships?|press|media|admin|general|team|welcome|reception|portfolio|submissions?|apply)$", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?:tel:|\+)\s?[\d][\d\s().-]{7,18}\d")


def fetch(url, timeout=12, limit=600_000, retry=True):
    try:
        return _fetch(url, timeout, limit)
    except Exception as e:
        if retry and "name resolution" in str(e).lower():  # the runner's resolver throttles bursts: wait and try once more
            time.sleep(3)
            return _fetch(url, timeout, limit)
        raise


def _fetch(url, timeout, limit):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.8", "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if "html" not in (r.headers.get("Content-Type") or "html"):
            return "", r.geturl()
        return r.read(limit).decode("utf-8", "ignore"), r.geturl()


def text_of(html):
    html = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html)
    return re.sub(r"\s+", " ", unescape(re.sub(r"(?s)<[^>]+>", " ", html))).strip()


def links(html, base):
    out = []
    for href, label in re.findall(r'(?is)<a[^>]+href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', html):
        out.append((urllib.parse.urljoin(base, href.strip()), text_of(label)[:80]))
    return out


def meta_desc(html):
    m = re.search(r'(?is)<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\']([^"\']{30,400})', html)
    if m:
        return unescape(m.group(1)).strip()
    p = re.search(r"(?is)<p[^>]*>(.{60,400}?)</p>", html)
    return text_of(p.group(1)) if p else ""


def same_site(u, host):
    h = urllib.parse.urlparse(u).netloc.lower().removeprefix("www.")
    return h == host or h.endswith("." + host)


SKIP_LABEL = re.compile(r"^(home|about|team|people|news|blog|contact|portfolio|companies|careers|jobs|login|privacy|terms|cookies?|"
                        r"read more|learn more|more|view|visit|website|linkedin|twitter|x|facebook|instagram|youtube|en|de|fr|menu|"
                        r"close|next|previous|back|all|filter|search|insights|press|media|legal|imprint|impressum|\d+)$", re.I)


def portfolio_names(html, base, host):
    """Companies on a portfolio page: links that leave the investor's site, named by their text or their logo's alt text."""
    names = []
    for href, inner in re.findall(r'(?is)<a[^>]+href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', html):
        href = urllib.parse.urljoin(base, href.strip())
        if not href.startswith("http") or same_site(href, host):
            continue
        if re.search(r"linkedin|twitter|x\.com|facebook|instagram|youtube|medium\.com|crunchbase|apple\.com|google\.|vimeo|github|wikipedia|cookie|privacy", href, re.I):
            continue
        label = text_of(inner)
        if not label:
            m = re.search(r'(?is)<img[^>]+alt=["\']([^"\']{2,40})["\']', inner)
            label = re.sub(r"\s*(logo|icon|image)$", "", m.group(1).strip(), flags=re.I) if m else ""
        if not label:
            label = urllib.parse.urlparse(href).netloc.lower().removeprefix("www.").split(".")[0].capitalize()
        if 2 <= len(label) <= 40 and not SKIP_LABEL.match(label):
            names.append(label)
    seen, out = set(), []
    for n in names:
        k = n.lower()
        if k not in seen:
            seen.add(k)
            out.append(n)
    return out[:150]


def crawl_one(site):
    host = re.sub(r"^(https?://)?(www\.)?", "", (site or "").strip().lower()).split("/")[0]
    res = {"checked": dt.date.today().isoformat(), "forms_v": 1}
    try:
        html, final = fetch("https://" + host)
    except Exception:
        try:
            html, final = fetch("http://" + host)
        except Exception as e:
            res["error"] = str(e)[:80]
            return res
    host = urllib.parse.urlparse(final).netloc.lower().removeprefix("www.") or host
    text = text_of(html)
    res["desc"] = meta_desc(html)[:400]
    lk = links(html, final)
    port = next((u for u, l in lk if same_site(u, host) and re.search(r"portfolio|companies|investments|our-companies|portefeuille|beteiligungen", u + " " + l, re.I)), None)
    cont = next((u for u, l in lk if same_site(u, host) and re.search(r"contact|kontakt|get-in-touch|reach", u + " " + l, re.I)), None)
    pages = [(html, final)]
    if port:
        try:
            ph, pu = fetch(port)
            pages.append((ph, pu))
            res["portfolio_url"] = pu
            res["portfolio"] = portfolio_names(ph, pu, host)
        except Exception:
            pass
    if cont:
        try:
            pages.append(fetch(cont))
            res["contact_url"] = cont
        except Exception:
            pass
    words, mails, phones = set(), set(), set()
    for h, u in pages:  # a contact or pitch form: a <form> with a message box or an e-mail field
        if re.search(r"(?is)<form\b.*?(<textarea|type=[\"']?email|name=[\"']?(message|email))", h) and not re.search(r"(?is)<form\b[^>]*(search|newsletter|subscribe|login)", h):
            res["form_url"] = u
            break
    for m in re.findall(r'(?is)<a[^>]+href=["\']([^"\']+)["\'][^>]*>[^<]{0,40}(pitch|submit (your|a) (deck|startup|company)|apply for funding|get funded)', html):
        res.setdefault("pitch_url", urllib.parse.urljoin(final, m[0]))
    for h, _ in pages:
        t = text_of(h)
        words.update(w.lower() for w in TECH.findall(t[:60000]))
        for m in EMAIL.findall(h):
            local, dom = m.lower().split("@", 1)
            if (dom == host or dom.endswith("." + host)) and ROLE_MAIL.match(local):
                mails.add(m.lower())
        for p in PHONE.findall(h):
            p = re.sub(r"^tel:", "", p).strip()
            if len(re.sub(r"\D", "", p)) >= 9:
                phones.add(p)
    nontech = set(w.lower() for w in NOT_TECH.findall(text[:60000]))
    res["tech_words"] = sorted(words)[:12]
    res["nontech_words"] = sorted(nontech)[:8]
    res["emails"] = sorted(mails)[:5]
    res["phones"] = sorted(phones)[:2]
    for s in ("linkedin.com/company/", "twitter.com/", "x.com/"):
        u = next((u for u, _ in lk if s in u), None)
        if u:
            res.setdefault("social", []).append(u)
    return res


def crawl(items, prev, budget_s=3000, workers=8):
    """Crawl investors with a site; reuse results younger than 28 days from the previous base."""
    t0, todo = time.time(), []
    cutoff = (dt.date.today() - dt.timedelta(days=28)).isoformat()
    for r in items:
        old = prev.get(r["name"])
        if old and old.get("web", {}).get("checked", "") >= cutoff and not old["web"].get("error") and "forms_v" in old["web"]:
            r["web"] = old["web"]
        elif r.get("site"):
            todo.append(r)
    # venture and Wikidata-listed firms first: most likely to back IT companies
    todo.sort(key=lambda r: (0 if "VC" in r["type"] else 1 if "Private equity" in r["type"] else 2))
    done = 0
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {}
        it = iter(todo)
        for r in it:
            futs[ex.submit(crawl_one, r["site"])] = r
            if len(futs) >= workers * 2:
                break
        while futs:
            fin, _ = cf.wait(futs, return_when=cf.FIRST_COMPLETED)
            for f in fin:
                r = futs.pop(f)
                try:
                    r["web"] = f.result()
                except Exception as e:
                    r["web"] = {"error": str(e)[:80], "checked": dt.date.today().isoformat()}
                done += 1
                if time.time() - t0 < budget_s:
                    nxt = next(it, None)
                    if nxt:
                        futs[ex.submit(crawl_one, nxt["site"])] = nxt
    return done, len(todo)


# ------------------------------------------------------------------ deals from funding news
DEAL_QUERIES = [
    '"led by" (software OR SaaS OR "IT services") raises', '"Series A" "led by" software', '"Series B" "led by" (SaaS OR software)',
    '"Series C" "led by" technology', '"seed round" "led by" (AI OR software)', '"growth investment" ("software development" OR "IT services")',
    '"private equity" acquires ("IT services" OR "software development" OR "digital engineering")',
    '"invests in" ("software development company" OR "IT services provider" OR "digital agency")',
    '"strategic investment" ("software company" OR "IT services")', '"majority stake" ("IT services" OR "software" OR "digital transformation")',
    '"backed by" "raises" fintech', '"led by" healthtech raises', '"led by" (cybersecurity OR "data platform") raises',
    '"acquired by" ("nearshore" OR "offshore development" OR "software outsourcing")',
]
AMT = re.compile(r"(?:\$|€|£|US\$)\s?\d[\d.,]*\s?(?:million|billion|bn|m|mn|k)?\b|\d[\d.,]*\s?(?:million|billion)\s?(?:dollars|euros)", re.I)
ROUND = re.compile(r"\b(pre-seed|seed|series [a-f]|growth|bridge|majority stake|minority stake|strategic investment|acquisition|acquires|buyout)\b", re.I)


def gnews(q, days=30):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": f"{q} when:{days}d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        root = ET.fromstring(r.read())
    out = []
    for it in root.iter("item"):
        t = unescape(it.findtext("title") or "")
        src = it.find("source")
        if src is not None and src.text and t.endswith(" - " + src.text):
            t = t[: -len(src.text) - 3]
        d = it.findtext("pubDate") or ""
        try:
            d = dt.datetime.strptime(d[:16], "%a, %d %b %Y").date().isoformat()
        except ValueError:
            d = ""
        out.append({"title": t, "url": it.findtext("link") or "", "date": d, "source": src.text if src is not None else ""})
    return out


def parse_deal(title):
    """Company and investors from a headline: 'Acme raises $20M Series A led by X and Y', 'X acquires Acme', 'X invests in Acme'."""
    t = title
    m = re.match(r"^(.{2,60}?)\s+(?:raises|secures|lands|closes|nabs|gets|announces)\b.*?(?:led by|from|backed by|with participation from)\s+(.+)$", t, re.I)
    if m:
        return m.group(1), re.split(r",\s*|\s+and\s+|\s*&\s*", m.group(2))
    m = re.match(r"^(.{2,60}?)\s+(?:acquires|to acquire|buys|invests in|backs|takes (?:a )?(?:majority|minority) stake in)\s+(.{2,80}?)(?:[,:;(]|\s+to\s|\s+for\s|$)", t, re.I)
    if m:
        return m.group(2), [m.group(1)]
    m = re.match(r"^(.{2,60}?)\s+(?:receives|gets|secures)\s+(?:strategic |growth |majority )?investment from\s+(.+)$", t, re.I)
    if m:
        return m.group(1), re.split(r",\s*|\s+and\s+", m.group(2))
    return None, []


def deals(index_norm, norm, budget=len(DEAL_QUERIES)):
    """index_norm: {normalised investor name: investor name}. Returns {investor name: [deal, ...]}."""
    out, fails = {}, 0
    for q in DEAL_QUERIES[:budget]:
        if fails >= 3:
            break
        try:
            arts = gnews(q)
        except Exception:
            fails += 1
            time.sleep(8)
            continue
        for a in arts:
            company, invs = parse_deal(a["title"])
            if not company:
                continue
            for inv in invs:
                inv = re.sub(r"\s+(?:in|at|for|to|with)\s.*$", "", inv).strip(" .'\"")
                k = norm(inv)
                if len(k) < 4 or k not in index_norm:
                    continue
                amt = AMT.search(a["title"])
                rnd = ROUND.search(a["title"])
                company = re.sub(r"^(?:[\w-]+\s){0,3}?(?:startup|start-up|firm|company|platform|maker|provider|developer|unicorn|scaleup)\s+", "", company.strip(" '\""), flags=re.I)
                out.setdefault(index_norm[k], []).append({"company": company, "amount": amt.group(0) if amt else "",
                                                          "round": rnd.group(0) if rnd else "", "date": a["date"], "title": a["title"],
                                                          "url": a["url"], "src": a.get("source") or "Google News"})
        time.sleep(3)
    return out
