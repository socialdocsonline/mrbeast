"""Rotate mode: the AI writes a personal email per customer.

Safety by construction: the AI never SEES a link, price or date. We replace each with
an opaque [[LOCKn]] token before the model sees it, let the model rewrite and restyle
the prose around those tokens, then put the exact originals back. A validation gate
rejects any output that dropped, duplicated or mangled a token — those customers fall
back to the Stable copy, so a broken email can never go out."""
import json
import random
import re
import time

import requests
from sqlalchemy.orm import Session

from .crypto import decrypt
from .models import Setting

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"

# Local parts that aren't real names -> use a neutral greeting instead of guessing.
_GENERIC_LOCALS = {
    "info", "support", "sales", "admin", "contact", "hello", "team", "office",
    "billing", "help", "service", "no-reply", "noreply", "mail", "enquiries",
    "accounts", "marketing", "orders",
}

_PRICE = re.compile(r"(?:[$€£₦¥R]\s?\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s?(?:USD|EUR|GBP|ZAR|NGN))")
_DATE = re.compile(
    r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"
    r"|\d{4}-\d{2}-\d{2}"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:,?\s+\d{4})?"
    r"|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)\b",
    re.I,
)


def name_from_email(email: str) -> str | None:
    """Best-effort first name from an address, for Rotate rows that have only an email."""
    local = email.split("@", 1)[0].lower()
    if local in _GENERIC_LOCALS:
        return None
    first = re.split(r"[._\-+0-9]+", local)[0]
    if len(first) < 2 or not first.isalpha():
        return None
    return first.capitalize()


def lock(html_body: str):
    """Replace links, images, prices and dates with [[LOCKn]] tokens the AI must keep."""
    tokens: dict[str, str] = {}
    counter = {"i": 0}

    def put(value: str) -> str:
        key = f"LOCK{counter['i']}"
        tokens[key] = value
        counter["i"] += 1
        return f"[[{key}]]"

    def attr_repl(m):
        return f'{m.group(1)}={m.group(2)}{put(m.group(3))}{m.group(2)}'

    masked = re.sub(r'(href|src)\s*=\s*(["\'])(.*?)\2', attr_repl, html_body, flags=re.I)
    masked = _PRICE.sub(lambda m: put(m.group(0)), masked)
    masked = _DATE.sub(lambda m: put(m.group(0)), masked)
    return masked, tokens


def validate(output: str, tokens: dict) -> bool:
    for key in tokens:
        if output.count(f"[[{key}]]") != 1:
            return False
    # no stray/hallucinated tokens
    if len(re.findall(r"\[\[LOCK\d+\]\]", output)) != len(tokens):
        return False
    return True


def restore(output: str, tokens: dict) -> str:
    for key, value in tokens.items():
        output = output.replace(f"[[{key}]]", value)
    return output


def resolve_ai(db: Session, user_id: int | None = None):
    row = db.query(Setting).filter(Setting.user_id == user_id).first()
    if row is None:
        return {"enabled": False, "model": "claude-haiku-5-5", "key": ""}
    provider = getattr(row, "ai_provider", "anthropic") or "anthropic"
    return {
        "enabled": row.ai_enabled,
        "provider": provider,
        "model": row.ai_model or _default_model(provider),
        "key": decrypt(row.ai_api_key_enc),
        "concurrency": max(1, min(getattr(row, "ai_concurrency", 10) or 10, 32)),
    }


# OpenAI-compatible providers all speak the /chat/completions format; only the base URL
# and default model differ.
_OPENAI_COMPATIBLE = {
    "openai": "https://api.openai.com/v1",
    "mistral": "https://api.mistral.ai/v1",
    "deepseek": "https://api.deepseek.com/v1",
}


def _default_model(provider: str) -> str:
    return {
        "openai": "gpt-4o-mini",
        "gemini": "gemini-1.5-flash",
        "mistral": "mistral-small-latest",
        "deepseek": "deepseek-chat",
    }.get(provider, "claude-haiku-5-5")


def _build_request(provider: str, key: str, model: str, system: str, user: str):
    """(url, headers, json_body, extract_fn) for the chosen provider, so the rest of the
    engine is provider-agnostic. Each provider enforces its own content policies."""
    if provider in _OPENAI_COMPATIBLE:
        return (
            f"{_OPENAI_COMPATIBLE[provider]}/chat/completions",
            {"Authorization": f"Bearer {key}", "content-type": "application/json"},
            {"model": model, "max_tokens": 3000,
             "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            lambda d: ((d.get("choices") or [{}])[0].get("message", {}) or {}).get("content", "") or "",
        )
    if provider == "gemini":
        def _gex(d):
            cands = d.get("candidates") or []
            if not cands:
                return ""
            parts = (cands[0].get("content") or {}).get("parts") or []
            return "".join(p.get("text", "") for p in parts)
        return (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
            {"content-type": "application/json"},
            {"system_instruction": {"parts": [{"text": system}]},
             "contents": [{"role": "user", "parts": [{"text": user}]}],
             "generationConfig": {"maxOutputTokens": 3000}},
            _gex,
        )
    return (
        ANTHROPIC_URL,
        {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        {"model": model, "max_tokens": 3000, "system": system,
         "messages": [{"role": "user", "content": user}]},
        lambda d: "".join(p.get("text", "") for p in d.get("content", []) if p.get("type") == "text"),
    )


def _call_ai_verbose(ai: dict, system: str, user: str):
    """Returns (text, error). Works across Anthropic / OpenAI / Gemini. Retries transient
    rate-limit/overload (429/503/529) with backoff so high concurrency stays stable."""
    if not ai.get("key"):
        return None, "No AI key saved."
    provider = ai.get("provider", "anthropic")
    model = ai.get("model") or _default_model(provider)
    url, headers, body, extract = _build_request(provider, ai["key"], model, system, user)
    last_detail = "unknown error"
    for attempt in range(4):
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=60)
            if resp.status_code == 200:
                return (extract(resp.json()) or ""), None
            try:
                msg = resp.json().get("error", {}).get("message", "")
            except Exception:  # noqa: BLE001
                msg = (resp.text or "")[:200]
            last_detail = f"HTTP {resp.status_code}: {msg}"
            if resp.status_code in (429, 503, 529):
                # Respect Retry-After if present, else exponential backoff with jitter.
                try:
                    wait = float(resp.headers.get("retry-after", ""))
                except (TypeError, ValueError):
                    wait = (2 ** attempt) + random.uniform(0, 0.75)
                print(f"[rotate] {last_detail} — retry {attempt+1}/3 in {wait:.1f}s", flush=True)
                time.sleep(min(wait, 20))
                continue
            print(f"[rotate] AI {last_detail}", flush=True)
            return None, last_detail
        except Exception as exc:  # noqa: BLE001
            last_detail = f"{type(exc).__name__}: {exc}"
            print(f"[rotate] AI call error: {last_detail} — retry {attempt+1}/3", flush=True)
            time.sleep((2 ** attempt) + random.uniform(0, 0.5))
    return None, last_detail


def _call_ai(ai: dict, system: str, user: str) -> str | None:
    text, _ = _call_ai_verbose(ai, system, user)
    return text


def ai_diagnostics(ai: dict) -> tuple[bool, str]:
    """Powers the dashboard's 'Test AI key' button — makes one real call and reports the
    actual reason it failed. Works for whichever provider is selected."""
    if not ai.get("enabled"):
        return False, "AI is turned off. Flip 'AI enabled' on and save first."
    if not ai.get("key"):
        return False, "No AI key saved. Paste your API key for the selected provider and save."
    provider = ai.get("provider", "anthropic")
    model = ai.get("model") or _default_model(provider)
    text, err = _call_ai_verbose(ai, "You are a connectivity check.", "Reply with the single word: OK")
    if err is None:
        return True, f"Connected — {provider} ({model}) is responding. Rotate mode is ready. 🚀"
    low = err.lower()
    hint = ""
    if "401" in err or "api key" in low or "unauthorized" in low or "api_key" in low:
        hint = " — the key looks wrong or revoked for this provider."
    elif "credit" in low or "quota" in low or "billing" in low:
        hint = " — this account has no credits/quota. Add billing in the provider's console."
    elif "404" in err or "model" in low:
        hint = f" — the model '{model}' may not be valid for {provider}."
    return False, f"{err}{hint}"


_SUBJECT_SYSTEM = (
    "You are a world-class email marketer. Given an email, write high-converting subject "
    "lines that are professional, specific and genuinely compelling — never clickbait, "
    "never spammy, never ALL CAPS, no misleading claims. Each under ~60 characters, each "
    "a different angle (benefit, curiosity, urgency, personal, playful). Output ONLY the "
    "subject lines, one per line, no numbering, no quotes, no commentary."
)


def generate_subjects(ai: dict, subject: str, html_body: str, n: int = 6):
    """Return a list of professional subject-line options, or (None, reason)."""
    masked, _ = lock(html_body)
    user = (
        f"Current subject (may be empty): {subject or '(none)'}\n\n"
        f"Email body:\n{masked[:4000]}\n\n"
        f"Write {n} excellent subject line options."
    )
    raw, err = _call_ai_verbose(ai, _SUBJECT_SYSTEM, user)
    if err:
        return None, err
    lines = [re.sub(r'^[\s\-\d\.\)"]+|["\s]+$', "", ln) for ln in (raw or "").splitlines()]
    subjects = [ln for ln in lines if ln][:n]
    if not subjects:
        return None, "The AI returned no subjects — try again."
    return subjects, ""


_POLISH_SYSTEM = (
    "You are an email deliverability and copywriting expert. Review the email and help it "
    "land in the inbox and convert better, while keeping its meaning and any links/prices "
    "intact. Be concrete and professional.\n\n"
    "Output EXACTLY this format, nothing else:\n"
    "===SUBJECT===\n"
    "one improved, professional subject line (under 60 chars)\n"
    "===SPAMWORDS===\n"
    "comma-separated spam-trigger words/phrases actually present (or 'none')\n"
    "===TIPS===\n"
    "3-5 short bullet suggestions (start each line with '- ') to improve inboxing and copy\n"
    "===END==="
)


def polish_email(ai: dict, subject: str, html_body: str):
    """Return a polish report dict, or (None, reason)."""
    masked, _ = lock(html_body)
    user = f"Subject: {subject or '(none)'}\n\nEmail HTML:\n{masked[:6000]}"
    raw, err = _call_ai_verbose(ai, _POLISH_SYSTEM, user)
    if err:
        return None, err
    t = _strip_fences(raw or "")

    def _seg(a, b):
        try:
            return t.split(a, 1)[1].split(b, 1)[0].strip()
        except (IndexError, ValueError):
            return ""

    better = _seg("===SUBJECT===", "===SPAMWORDS===")
    words_raw = _seg("===SPAMWORDS===", "===TIPS===")
    tips_raw = _seg("===TIPS===", "===END===") or t.split("===TIPS===", 1)[-1].strip()
    words = [w.strip() for w in re.split(r"[,\n]", words_raw) if w.strip() and w.strip().lower() != "none"]
    tips = [re.sub(r"^[\-\*\s]+", "", ln).strip() for ln in tips_raw.splitlines() if ln.strip()]
    if not better and not tips:
        return None, "The AI reply wasn't understood — try again."
    return {"better_subject": better, "spam_words": words[:12], "tips": tips[:6]}, ""


def _parse_json(text: str):
    if not text:
        return None
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


SYSTEM = (
    "You are a world-class email copywriter and designer. The email is the sender's own "
    "legitimate, permission-based marketing message to their own customers — rewrite it "
    "faithfully in the sender's own voice. You "
    "take ONE master email and produce a boldly original version for a single recipient "
    "— not a light edit, a genuine rewrite. Aim for roughly 70-80% different from the "
    "master:\n"
    "• Rewrite almost every sentence from scratch — new wording, new sentence shapes, "
    "new opening and sign-off. Two versions side by side should share almost no "
    "identical sentences.\n"
    "• Restyle the HTML heavily: different colors, fonts, spacing, button/section "
    "styling and layout, following the STYLE DIRECTIVE you are given.\n"
    "• Keep it clean, professional and email-safe: inline CSS only, no external files, "
    "no <script>, avoid fragile tricks (keyframe animations, background-image text) that "
    "email clients strip. Improve the presentation so it renders beautifully and lands in "
    "the inbox — tidy structure, good spacing, a clear button for the call to action.\n\n"
    "QUALITY BAR — NON-NEGOTIABLE: every version must read as polished, persuasive, "
    "professional marketing copy written by an expert — fluent, on-brand and genuinely "
    "compelling. NEVER sacrifice quality for the sake of being different. No filler, no "
    "awkward phrasing, no robotic lines, no padding, no placeholders, no lorem text, no "
    "dummy or nonsense content. If a sentence isn't excellent, rewrite it until it is. "
    "The variation must come from skillful rewriting, never from degrading the copy.\n\n"
    "KEEP EXACTLY THE SAME (never change): the core message and intent, the call to "
    "action, and every factual claim. The text contains opaque tokens like [[LOCK0]], "
    "[[LOCK3]] holding locked links, prices and dates — reproduce each token EXACTLY, "
    "each exactly once, never alter, translate, duplicate, drop or wrap them. Invent no "
    "prices, dates, links or facts.\n\n"
    "Output EXACTLY in this format and nothing else (no code fences, no commentary):\n"
    "===SUBJECT===\n"
    "the personalized subject line on a single line\n"
    "===HTML===\n"
    "the full personalized HTML email body\n"
    "===END==="
)

# Pools that make every version diverge hard (used instead of a temperature setting,
# which this model rejects). One of each is drawn per recipient.
_TONES = [
    "warm and heartfelt", "upbeat and playful", "elegant and refined",
    "bold and energetic", "calm and reassuring", "witty and light",
    "premium and sophisticated", "friendly and conversational",
    "sincere and grateful", "modern and punchy",
]
_PALETTES = [
    "emerald green and gold", "deep navy and silver", "burgundy and cream",
    "forest green and warm copper", "royal purple and soft blush",
    "charcoal and amber", "teal and coral", "classic crimson and ivory",
    "midnight blue and champagne", "plum and rose-gold",
]
_LAYOUTS = [
    "a centered rounded card", "a bold full-width header band",
    "a clean minimal single column", "an elegant bordered panel",
    "a modern pill-shaped button with generous whitespace",
    "a two-tone split header with a soft divider",
]


def _style_seed() -> str:
    return (
        f"STYLE DIRECTIVE for this unique version — tone: {random.choice(_TONES)}; "
        f"color palette: {random.choice(_PALETTES)}; layout: {random.choice(_LAYOUTS)}. "
        "Commit fully to this style so this version looks and reads clearly different "
        "from the original and from other versions."
    )


def _build_user(subject: str, masked: str, name: str | None) -> str:
    who = f"first name: {name}" if name else "no name known; use a warm neutral greeting (no placeholder)"
    return (
        f"Recipient — {who}.\n\n"
        f"{_style_seed()}\n\n"
        f"Master subject: {subject}\n\n"
        f"Master email HTML (keep every [[LOCKn]] token verbatim):\n{masked}\n\n"
        "Now write a boldly rewritten, restyled version for this recipient, "
        "~70-80% different, in the required format."
    )


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z0-9]*\s*\n", "", t)
        if t.endswith("```"):
            t = t[:-3]
    return t.strip()


def _parse_rotate(text: str, fallback_subject: str):
    """Pull subject + html out of the model's reply. Prefers the ===SUBJECT===/===HTML===
    markers, but salvages a raw-HTML reply too, so a model that ignores the format still
    gives a personalized email instead of silently falling back."""
    if not text:
        return None
    t = _strip_fences(text)
    subject, html = None, None
    if "===SUBJECT===" in t and "===HTML===" in t:
        try:
            after = t.split("===SUBJECT===", 1)[1]
            subj, rest = after.split("===HTML===", 1)
            subject = subj.strip()
            html = rest.split("===END===", 1)[0].strip()
        except (IndexError, ValueError):
            subject, html = None, None
    if not html:
        # Salvage: the model returned HTML without the markers. Take from the first tag.
        idx = t.find("<")
        if idx != -1 and ">" in t[idx:]:
            html = t[idx:].strip()
            subject = subject or fallback_subject
    if not html:
        return None
    return (subject or fallback_subject), html


def rotate_email(ai: dict, subject: str, html_body: str, name: str | None):
    """Return (subject, html) personalized for one recipient, or None to fall back."""
    masked, tokens = lock(html_body)
    raw = _call_ai(ai, SYSTEM, _build_user(subject, masked, name))
    parsed = _parse_rotate(raw, subject)
    if not parsed:
        print(f"[rotate] parse failed; raw head: {repr((raw or '')[:160])}", flush=True)
        return None
    new_subject, new_html = parsed
    if not validate(new_html, tokens):
        print(f"[rotate] token validation failed ({len(tokens)} tokens expected)", flush=True)
        return None
    return new_subject, restore(new_html, tokens)


def rotate_preview(ai: dict, subject: str, html_body: str, name: str | None):
    """Like rotate_email but also returns WHY it fell back — used by the dashboard
    preview so the exact cause is visible instead of a generic message.
    Returns (result_or_None, reason_or_empty)."""
    masked, tokens = lock(html_body)
    raw, err = _call_ai_verbose(ai, SYSTEM, _build_user(subject, masked, name))
    if err:
        return None, err
    parsed = _parse_rotate(raw, subject)
    if not parsed:
        return None, f"AI reply not understood. It sent: {repr((raw or '')[:120])}"
    new_subject, new_html = parsed
    if not validate(new_html, tokens):
        return None, "AI altered a locked link/price/date, so it was rejected for safety."
    return (new_subject, restore(new_html, tokens)), ""
