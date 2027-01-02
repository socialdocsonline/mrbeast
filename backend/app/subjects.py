"""Checking a subject line for signs that commonly get an email treated as spam.

The rules here are the ones shared by widely used spam filters and by the advice the large
mailbox providers publish: shouty capitals, repeated punctuation, pressure words, money
amounts, misleading "Re:" prefixes, and symbols or letters outside plain English. They
are applied without AI, so they are instant and need no key.

A subject with no "bad" or "warn" finding is treated as clean. This cannot promise that
an email lands in the inbox: that also depends on the sender's reputation and other
things a subject line cannot change.
"""
import re
import unicodedata

# Counted only as whole words or phrases (so "free" does not match "freedom").
STRONG_SIGNALS = [
    "free", "winner", "winning", "congratulations", "act now", "click here", "buy now",
    "order now", "limited time", "limited offer", "guarantee", "guaranteed", "no cost",
    "no risk", "risk free", "risk-free", "cash", "cheap", "cheapest", "urgent",
    "urgently", "instantly", "double your", "earn", "income", "investment", "lottery",
    "prize", "make money", "bitcoin", "crypto", "viagra", "casino", "weight loss",
    "you have been selected", "you've been selected", "dear friend", "last chance",
    "expires today", "don't miss", "do not miss", "secret", "exclusive deal", "bonus",
    "no credit check", "work from home", "extra cash", "100%", "percent off",
]

# Ordinary sales words. One or two are fine; several together read like an advertisement.
SALES_WORDS = ["sale", "discount", "deal", "offer", "savings", "save big", "lowest price",
               "best price", "clearance", "promo", "coupon", "off today"]

# Scripts other than Latin whose letters look like or replace ordinary ones.
OTHER_SCRIPTS = ("CYRILLIC", "GREEK", "ARMENIAN", "GEORGIAN")

_SPACES = re.compile(r"\s{2,}")
_PERCENT = re.compile(r"\d+\s?%")
_MONEY = re.compile(r"[$€£₦¥₹]\s?\d")
_URL = re.compile(r"https?://|www\.", re.I)


def _text(subject: str) -> str:
    return " ".join((subject or "").split()).lower()


def check_subject(subject: str) -> list[dict]:
    """Every finding about a subject line, most serious first.

    Each finding is {"sev": "bad" | "warn", "msg": "..."}. "bad" means the subject
    should not be sent as it is; "warn" means it has a common spam sign."""
    raw = subject or ""
    stripped = raw.strip()
    text = _text(raw)
    findings = []

    if not stripped:
        return [{"sev": "bad", "msg": "The subject is empty."}]

    letters = [c for c in stripped if c.isalpha()]
    if not letters:
        findings.append({"sev": "bad", "msg": "The subject has no words in it."})

    strong = sorted({s for s in STRONG_SIGNALS if re.search(rf"\b{re.escape(s)}\b", text)})
    if strong:
        findings.append({"sev": "warn", "msg": f"Spam-trigger words: {', '.join(strong[:5])}."})

    sales = sorted({w for w in SALES_WORDS if re.search(rf"\b{re.escape(w)}\b", text)})
    if len(sales) >= 3:
        findings.append({"sev": "warn", "msg": f"Several sales words together: {', '.join(sales[:5])}."})

    if _MONEY.search(stripped):
        findings.append({"sev": "warn", "msg": "An amount of money in the subject is a common spam sign."})
    if _PERCENT.search(stripped):
        findings.append({"sev": "warn", "msg": "A percentage in the subject is a common spam sign."})

    if letters and len(letters) > 4 and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        findings.append({"sev": "warn", "msg": "The subject is mostly capital letters."})
    else:
        shouty = [w for w in stripped.split() if len(w) > 3 and w.isupper() and w.isalpha()]
        if shouty:
            findings.append({"sev": "warn", "msg": f"Words in full capitals: {', '.join(shouty[:3])}."})

    if stripped.count("!") > 1:
        findings.append({"sev": "warn", "msg": f"{stripped.count('!')} exclamation marks. Use at most one."})
    if re.search(r"([!?])\1+|\.{3,}", stripped):
        findings.append({"sev": "warn", "msg": "Repeated punctuation (!!, ??, ...)."})

    if re.match(r"^(re|fw|fwd)\s*[:(\[]", stripped, re.I):
        findings.append({"sev": "warn", "msg": "Starts with Re: or Fwd:, which reads as a reply that is not one."})
    if _URL.search(stripped):
        findings.append({"sev": "warn", "msg": "Contains a web address."})

    odd = _odd_characters(stripped)
    if odd["script"]:
        findings.append({"sev": "warn", "msg": "Contains letters from another alphabet that look like ordinary ones. Some spam filters score these."})
    if odd["symbol"]:
        findings.append({"sev": "warn", "msg": "Contains emoji or symbols, which some spam filters score."})

    if len(stripped) > 70:
        findings.append({"sev": "warn", "msg": f"{len(stripped)} characters. Long subjects are cut off on phones; keep it under about 60."})

    if raw != stripped or _SPACES.search(raw):
        findings.append({"sev": "warn", "msg": "Extra spaces at the ends or between the words."})
    return findings


def _odd_characters(text: str) -> dict:
    script = symbol = False
    for ch in text:
        if ch.isascii():
            continue
        name = unicodedata.name(ch, "")
        if name.startswith(OTHER_SCRIPTS):
            script = True
        elif unicodedata.category(ch).startswith("S") or name.startswith("EMODIFIER") or unicodedata.category(ch) == "So":
            symbol = True
    return {"script": script, "symbol": symbol}


def is_clean_subject(subject: str) -> bool:
    """True when the subject has no spam signs at all."""
    return not check_subject(subject)
