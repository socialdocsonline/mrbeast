"""Rotate mode: the AI writes a personal email per customer.

Safety by construction: the AI never SEES a link, price or date. We replace each with
an opaque [[LOCKn]] token before the model sees it, let the model rewrite and restyle
the prose around those tokens, then put the exact originals back. A validation gate
rejects any output that dropped, duplicated or mangled a token — those customers fall
back to the Stable copy, so a broken email can never go out."""
import json
import re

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
    return {
        "enabled": row.ai_enabled,
        "model": row.ai_model or "claude-haiku-5-5",
        "key": decrypt(row.ai_api_key_enc),
    }


def _call_ai_verbose(ai: dict, system: str, user: str):
    """Returns (text, error). text is the model's reply on success; error is a short
    human reason on failure (so the dashboard can show WHY Rotate fell back)."""
    if not ai.get("key"):
        return None, "No AI key saved."
    try:
        resp = requests.post(
            ANTHROPIC_URL,
            headers={
                "x-api-key": ai["key"],
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": ai["model"],
                "max_tokens": 3000,
                "temperature": 0.8,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            timeout=60,
        )
        if resp.status_code != 200:
            try:
                msg = resp.json().get("error", {}).get("message", "")
            except Exception:  # noqa: BLE001
                msg = (resp.text or "")[:200]
            detail = f"HTTP {resp.status_code}: {msg}"
            print(f"[rotate] AI {detail}", flush=True)
            return None, detail
        parts = resp.json().get("content", [])
        return "".join(p.get("text", "") for p in parts if p.get("type") == "text"), None
    except Exception as exc:  # noqa: BLE001 — any failure => fallback to Stable
        detail = f"{type(exc).__name__}: {exc}"
        print(f"[rotate] AI call error: {detail}", flush=True)
        return None, detail


def _call_ai(ai: dict, system: str, user: str) -> str | None:
    text, _ = _call_ai_verbose(ai, system, user)
    return text


def ai_diagnostics(ai: dict) -> tuple[bool, str]:
    """Powers the dashboard's 'Test AI key' button — makes one real call and reports
    the actual reason it failed, instead of silently falling back to Stable."""
    if not ai.get("enabled"):
        return False, "AI is turned off. Flip 'AI enabled' on and save first."
    if not ai.get("key"):
        return False, "No AI key saved. Paste your Anthropic key (sk-ant-…) and save."
    try:
        resp = requests.post(
            ANTHROPIC_URL,
            headers={
                "x-api-key": ai["key"],
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": ai["model"],
                "max_tokens": 16,
                "messages": [{"role": "user", "content": "Reply with the single word: OK"}],
            },
            timeout=30,
        )
        if resp.status_code == 200:
            return True, f"Connected — {ai['model']} is responding. Rotate mode is ready. 🚀"
        # Surface Anthropic's own error message so the cause is obvious.
        try:
            msg = resp.json().get("error", {}).get("message", "")
        except Exception:  # noqa: BLE001
            msg = (resp.text or "")[:200]
        hint = ""
        if resp.status_code == 401:
            hint = " — the key is wrong or revoked. Create a fresh key in the Anthropic Console."
        elif resp.status_code == 400 and "credit" in msg.lower():
            hint = " — your Anthropic account has no credits. Add billing in the Console."
        elif resp.status_code == 404:
            hint = f" — the model '{ai['model']}' isn't available on this key. Try 'claude-haiku-5-5'."
        elif resp.status_code == 429:
            hint = " — rate limited. Wait a moment and try again."
        return False, f"HTTP {resp.status_code}: {msg}{hint}"
    except Exception as exc:  # noqa: BLE001
        return False, f"Couldn't reach the AI API: {type(exc).__name__}: {exc}"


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
    "You are an expert email copywriter and designer. You rewrite a master marketing "
    "email so it feels written personally for one recipient: vary the wording, tone and "
    "HTML styling (fonts, colors, layout) while keeping the meaning and the call to "
    "action identical. CRITICAL: the text contains opaque tokens like [[LOCK0]], "
    "[[LOCK3]]. Keep every token EXACTLY as written, each exactly once, never alter, "
    "translate, duplicate or drop one — they hold locked links, prices and dates. Do "
    "not invent facts, prices or dates.\n\n"
    "Output EXACTLY in this format and nothing else (no code fences, no commentary):\n"
    "===SUBJECT===\n"
    "the personalized subject line on a single line\n"
    "===HTML===\n"
    "the full personalized HTML email body\n"
    "===END==="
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
    who = f"first name: {name}" if name else "no name known; use a warm neutral greeting"
    user = (
        f"Recipient — {who}.\n\n"
        f"Master subject: {subject}\n\n"
        f"Master email HTML (keep every [[LOCKn]] token verbatim):\n{masked}\n\n"
        "Rewrite and restyle it personally for this recipient, in the required format."
    )
    raw = _call_ai(ai, SYSTEM, user)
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
    who = f"first name: {name}" if name else "no name known; use a warm neutral greeting"
    user = (
        f"Recipient — {who}.\n\n"
        f"Master subject: {subject}\n\n"
        f"Master email HTML (keep every [[LOCKn]] token verbatim):\n{masked}\n\n"
        "Rewrite and restyle it personally for this recipient, in the required format."
    )
    raw, err = _call_ai_verbose(ai, SYSTEM, user)
    if err:
        return None, err
    parsed = _parse_rotate(raw, subject)
    if not parsed:
        return None, f"AI reply not understood. It sent: {repr((raw or '')[:120])}"
    new_subject, new_html = parsed
    if not validate(new_html, tokens):
        return None, "AI altered a locked link/price/date, so it was rejected for safety."
    return (new_subject, restore(new_html, tokens)), ""
