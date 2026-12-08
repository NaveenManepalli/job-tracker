"""Free job-link extractor: no LLM, no API key. Uses JSON-LD, meta tags and regex."""
import json, re, unicodedata, requests
from urllib.parse import urlparse, parse_qs, unquote
from bs4 import BeautifulSoup

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
NUM = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"
UNIT = r"(?:\s?(?:k|m|lpa|lakhs?|crores?|cr)\b)?"
CUR = r"(?:[$€£₹]|\b(?:usd|inr|rs\.?|jpy|eur|gbp)\b\.?\s?)"
PER = r"(?:\s?(?:/|per\s|a\s)\s?(?:month|mo|year|yr|annum|hour|hr)\b)?"
SALARY = re.compile(
    rf"(?:up to\s*)?{CUR}\s?(?:{NUM}){UNIT}(?:\s?(?:-|–|to)\s?{CUR}?\s?(?:{NUM}){UNIT})?{PER}"
    rf"|\b\d+(?:\.\d+)?\s?(?:-|–|to)\s?\d+(?:\.\d+)?\s?(?:lpa|lakhs?)\b", re.I)
ROLE_WORDS = r"(engineer|developer|analyst|designer|manager|scientist|architect|intern|sde|consultant|lead)"

URL = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
SHORT = ("lnkd.in", "lnk.in", "bit.ly", "tinyurl.com", "t.co", "forms.gle", "rb.gy", "cutt.ly")
SKIP = ("linkedin.com", "vercel.app", "github.io", "netlify.app", "medium.com", "linktr.ee", "github.com/", "linkedin.com/in/", "linkedin.com/company/", "linkedin.com/feed", "linkedin.com/posts", "linkedin.com/help",
        "linkedin.com/legal", "linkedin.com/signup", "linkedin.com/login", "linkedin.com/hashtag", "linkedin.com/pulse",
        "policy.linkedin", "licdn.com", "w3.org", "schema.org")
JOBHINT = ("apply", "career", "job", "greenhouse", "lever.co", "workday", "ashby", "smartrecruiters", "forms", "form", "recruit", "hire", "naukri", "wellfound", "instahyre")

def _clean(u):
    u = u.rstrip(".,;:!?")
    p = urlparse(u)
    if "linkedin.com" in p.netloc and ("redir" in p.path or "safety/go" in p.path):  # LinkedIn external-link wrapper
        t = parse_qs(p.query).get("url")
        if t: return unquote(t[0])
    return u

def _resolve(u):
    if any(urlparse(u).netloc.endswith(d) for d in SHORT):
        try:
            r = requests.get(u, headers={"User-Agent": UA}, timeout=10, allow_redirects=True, stream=True)
            r.close(); return _clean(r.url)
        except Exception:
            return u
    return u

def find_apply_links(text, soup=None):
    # post text first; page body/comments only as a fallback and only for short/job-looking links
    """Return external links from a post (apply forms, careers pages, short links resolved)."""
    cands = list(URL.findall(text))
    seen, out = set(), []
    for u in cands:
        u = _clean(u)
        if not u.startswith("http") or any(k in u.lower() for k in SKIP): continue
        u = _resolve(u)
        if any(k in u.lower() for k in SKIP) or u in seen: continue
        seen.add(u); out.append(u)
    out.sort(key=lambda u: not any(h in u.lower() for h in JOBHINT))  # job-looking links first
    return out

def fetch(url):
    r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
                     timeout=20, allow_redirects=True)
    r.raise_for_status()
    return r.url, r.text

def _jobposting(soup):
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except Exception:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        for it in items:
            if isinstance(it, dict) and it.get("@type") == "JobPosting":
                return it
    return None

def _loc(jp):
    loc = jp.get("jobLocation")
    if isinstance(loc, list): loc = loc[0] if loc else None
    parts = []
    if isinstance(loc, dict):
        a = loc.get("address", {})
        if isinstance(a, dict):
            parts = [a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry") if isinstance(a.get("addressCountry"), str) else None]
    s = ", ".join(p for p in parts if p)
    if jp.get("jobLocationType") == "TELECOMMUTE": s = ("Remote " + s).strip()
    return s

def _salary(jp):
    b = jp.get("baseSalary")
    if isinstance(b, dict):
        v = b.get("value", {})
        if isinstance(v, dict):
            lo, hi, cur = v.get("minValue"), v.get("maxValue"), b.get("currency", "")
            if lo or hi: return f"{cur} {lo or ''}-{hi or ''} /{v.get('unitText','')}".strip()
    return ""

def extract(url, pasted=None):
    final, html = (url, "<html></html>") if pasted else fetch(url)
    soup = BeautifulSoup(html, "lxml")
    meta = lambda k: (soup.find("meta", attrs={"property": k}) or soup.find("meta", attrs={"name": k}) or {}).get("content", "") or ""
    out = dict(apply_link="", other_links=[], company="", role="", location="", salary="", contact="", notes="", final_url=final)
    jp = _jobposting(soup)
    N = lambda t: unicodedata.normalize("NFKC", t)
    post = N(pasted or meta("og:description") or meta("description"))
    text = " ".join([N(meta("og:title")), post])
    # LinkedIn post pages hold the post text in the body
    body = N(soup.get_text(" ", strip=True)[:6000])
    blob = text + " " + body
    if jp:
        org = jp.get("hiringOrganization")
        out["company"] = (org.get("name") if isinstance(org, dict) else org) or ""
        out["role"] = jp.get("title", "")
        out["location"] = _loc(jp)
        out["salary"] = _salary(jp)
    title = (soup.title.string or "").strip() if soup.title else ""
    og = N(meta("og:title") or title)
    if pasted and not og: og = pasted.strip().splitlines()[0][:100]
    for key, pat in (("role", r"(?:position|role|job title|opening)\s*[:\-]\s*([^\n|]{3,80})"),
                     ("company", r"(?:company|organi[sz]ation)\s*[:\-]\s*([^\n|]{2,60})"),
                     ("location", r"(?:location|work location)\s*[:\-]\s*([^\n|]{2,60})")):
        m = re.search(pat, post, re.I)
        if m and not out[key]: out[key] = m.group(1).strip(" .*")
    if not out["role"]:
        m = re.search(r"hiring\s*[:\-|]\s*([^\n|#]{3,80})", post, re.I)
        if m: out["role"] = m.group(1).strip(" .*")
    if not out["role"]:
        m = re.search(r"(.+?)\s+(?:hiring|is hiring)\s+(.+?)(?:\s+in\s+(.+?))?(?:\s*\|.*)?$", og, re.I)
        if m:
            out["company"] = out["company"] or m.group(1).strip()
            out["role"] = m.group(2).strip()
            out["location"] = out["location"] or (m.group(3) or "")
        else:
            m = re.search(rf"([A-Za-z0-9+/&.\- ]{{0,40}}{ROLE_WORDS}[A-Za-z0-9+/&.()\- ]{{0,30}})", blob, re.I)
            r_ = (m.group(1).strip() if m else og)[:120]
            out["role"] = r_ if " " in r_ or "/" in r_ else (og if " " in og else r_)
            if "#" in out["role"] or "|" in out["role"]: out["role"] = re.split(r"[#|]", out["role"])[0].strip()
    if not out["salary"]:
        m = SALARY.search(blob)
        out["salary"] = m.group(0).strip() if m else ""
    low = blob.lower()
    if not out["location"]:
        for kw, label in (("fully remote", "Remote"), ("remote", "Remote"), ("hybrid", "Hybrid"), ("work from office", "On-site"), ("on-site", "On-site"), ("onsite", "On-site")):
            if kw in low: out["location"] = label; break
    emails = [e for e in dict.fromkeys(EMAIL.findall(post) or EMAIL.findall(blob)) if not e.lower().endswith(("linkedin.com", "example.com"))]
    out["contact"] = ", ".join(emails[:2])
    if "sign in" in low and "linkedin" in final: out["notes"] = "Partly login-walled - verify details on the page."
    if not out["company"] and out["contact"]:
        dom = out["contact"].split(",")[0].split("@")[1].split(".")[-2]
        if dom not in ("gmail", "yahoo", "outlook", "hotmail"): out["company"] = dom.title() + " (from email)"
    links = find_apply_links(post)
    if not links:  # post text was truncated: look in the page body, but only for obvious job/short links
        links = [u for u in find_apply_links(body) if any(h in u.lower() for h in JOBHINT) or urlparse(u).netloc.endswith(SHORT)]
    out["apply_link"] = links[0] if links else ""
    out["other_links"] = links[1:4]
    out["notes"] = (out["notes"] + " " + re.sub(r"\s+", " ", post)[:220]).strip()
    return out
