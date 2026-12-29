"""Deliverability cockpit: DNS auth checks, a spam-score analyzer, and list health.
All local and instant — no third-party service."""
import re

import dns.resolver

_RESOLVER = dns.resolver.Resolver()
_RESOLVER.nameservers = ["1.1.1.1", "8.8.8.8"]
_RESOLVER.timeout = 4
_RESOLVER.lifetime = 6


def _txt(name: str) -> list[str]:
    try:
        ans = _RESOLVER.resolve(name, "TXT")
        return ["".join(s.decode() if isinstance(s, bytes) else s for s in r.strings) for r in ans]
    except Exception:  # noqa: BLE001
        return []


def _has_cname_or_txt(name: str) -> bool:
    for rtype in ("CNAME", "TXT"):
        try:
            if _RESOLVER.resolve(name, rtype):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def check_dns(domain: str, dkim_selector: str = "") -> dict:
    domain = domain.strip().lower().lstrip("@")
    # SPF
    spf_vals = [v for v in _txt(domain) if v.lower().startswith("v=spf1")]
    spf = {
        "ok": bool(spf_vals),
        "value": spf_vals[0] if spf_vals else "",
        "note": "SPF record found." if spf_vals else "No SPF record — add a TXT with v=spf1 authorizing your sender.",
    }
    # DMARC
    dmarc_vals = [v for v in _txt(f"_dmarc.{domain}") if v.lower().startswith("v=dmarc1")]
    dmarc = {
        "ok": bool(dmarc_vals),
        "value": dmarc_vals[0] if dmarc_vals else "",
        "note": "DMARC record found." if dmarc_vals else "No DMARC record — add a TXT at _dmarc with v=DMARC1; p=none.",
    }
    # DKIM (needs a selector)
    sel = dkim_selector.strip()
    if sel:
        found = _has_cname_or_txt(f"{sel}._domainkey.{domain}")
        dkim = {"ok": found, "value": f"{sel}._domainkey.{domain}",
                "note": "DKIM selector resolves." if found else "That DKIM selector didn't resolve — check the CNAME in DNS."}
    else:
        dkim = {"ok": None, "value": "", "note": "Enter your DKIM selector (e.g. the token before ._domainkey) to check it."}
    return {"domain": domain, "spf": spf, "dmarc": dmarc, "dkim": dkim}


_SPAM_WORDS = [
    "free", "winner", "congratulations", "act now", "click here", "buy now", "limited time",
    "guarantee", "no cost", "risk free", "cash", "cheap", "order now", "urgent", "100%",
    "double your", "earn", "income", "investment", "viagra", "casino", "weight loss",
]


def spam_score(subject: str, html: str) -> dict:
    issues = []
    score = 0
    text = re.sub(r"<[^>]+>", " ", html or "")
    blob = f"{subject} {text}".lower()

    hits = sorted({w for w in _SPAM_WORDS if w in blob})
    if hits:
        score += min(len(hits), 5)
        issues.append({"sev": "warn", "msg": f"Spam-trigger words: {', '.join(hits[:6])}"})

    letters = [c for c in (subject or "") if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6 and len(letters) > 4:
        score += 2; issues.append({"sev": "warn", "msg": "Subject is mostly CAPS — filters dislike this."})

    if (subject or "").count("!") + (text.count("!")) > 4:
        score += 1; issues.append({"sev": "warn", "msg": "Lots of exclamation marks."})

    imgs = len(re.findall(r"<img", html or "", re.I))
    words = len(text.split())
    if imgs > 0 and words < 30:
        score += 2; issues.append({"sev": "bad", "msg": "Very little text vs images — image-heavy emails get filtered."})

    links = len(re.findall(r"href=", html or "", re.I))
    if links > 15:
        score += 1; issues.append({"sev": "warn", "msg": f"{links} links — trim if you can."})

    if "{unsubscribe}" not in (html or "") and "unsubscribe" not in blob:
        score += 2; issues.append({"sev": "bad", "msg": "No unsubscribe link — required for marketing mail."})

    if words < 15:
        score += 1; issues.append({"sev": "warn", "msg": "Email body is very short."})

    if len(subject or "") > 70:
        score += 1; issues.append({"sev": "warn", "msg": "Subject is long — keep it under ~60 characters."})

    if not issues:
        issues.append({"sev": "ok", "msg": "No obvious spam signals — looks clean."})
    return {"score": min(score, 10), "issues": issues}


_ROLE = {"info", "admin", "support", "sales", "contact", "hello", "team", "billing", "help",
         "noreply", "no-reply", "office", "accounts", "marketing", "orders", "service"}
_DISPOSABLE = {"mailinator.com", "tempmail.com", "guerrillamail.com", "10minutemail.com",
               "trashmail.com", "yopmail.com", "throwawaymail.com"}
_TYPOS = {"gmial.com", "gmai.com", "gmail.co", "gnail.com", "hotmial.com", "yahooo.com",
          "outlok.com", "gmail.con", "yaho.com", "hotmai.com"}


def list_health(emails: list[str], suppressed: set[str]) -> dict:
    seen, dups, roles, disp, typos, supp = set(), 0, 0, 0, 0, 0
    examples = {"role": [], "typo": [], "disposable": []}
    for raw in emails:
        e = raw.strip().lower()
        if not e or "@" not in e:
            continue
        if e in seen:
            dups += 1; continue
        seen.add(e)
        local, _, domain = e.partition("@")
        if local in _ROLE:
            roles += 1
            if len(examples["role"]) < 3: examples["role"].append(e)
        if domain in _DISPOSABLE:
            disp += 1
            if len(examples["disposable"]) < 3: examples["disposable"].append(e)
        if domain in _TYPOS:
            typos += 1
            if len(examples["typo"]) < 3: examples["typo"].append(e)
        if e in suppressed:
            supp += 1
    return {
        "total": len(seen), "duplicates": dups, "role": roles, "disposable": disp,
        "typos": typos, "suppressed": supp, "examples": examples,
    }
