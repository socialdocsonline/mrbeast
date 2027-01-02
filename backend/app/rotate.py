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

from . import brand
from .crypto import decrypt
from .subjects import check_subject, is_clean_subject
from .models import Setting
from .ai_providers import (
    DEFAULT_PROVIDER as _DEFAULT_PROVIDER, FREE_ACCESS as _FREE_ACCESS,
    SUPPORTED_PROVIDERS as _SUPPORTED_PROVIDERS,
    build_request as _build_request, default_model as _default_model,
)

# AI Horde (the free service) queues each email behind other people's work, so a reply
# can take minutes. Its replies are also short, so asking again many times gains little.
REQUEST_TIMEOUTS = {"horde": 400}   # seconds to wait for one reply (others: 120)
ATTEMPTS = {"horde": 2}             # tries per request when a call fails (others: 4)
MAX_PARALLEL = {"horde": 3}          # emails written at once (others: up to 32)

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
        return {"enabled": False, "model": _default_model(_DEFAULT_PROVIDER), "key": _FREE_ACCESS[_DEFAULT_PROVIDER]}
    provider = getattr(row, "ai_provider", _DEFAULT_PROVIDER) or _DEFAULT_PROVIDER
    try:
        model = row.ai_model or _default_model(provider)
    except ValueError:
        model = row.ai_model or ""
    key = decrypt(row.ai_api_key_enc)
    if not key and provider in _FREE_ACCESS:
        # This provider works without a key: use its public one.
        key = _FREE_ACCESS[provider]
    return {
        "enabled": row.ai_enabled,
        "provider": provider,
        "model": model,
        "key": key,
        # The free service is asked for fewer emails at once (see MAX_PARALLEL).
        "concurrency": max(1, min(getattr(row, "ai_concurrency", 10) or 10, 32, MAX_PARALLEL.get(provider, 32))),
    }


def _call_ai_verbose(ai: dict, system: str, user: str):
    """Returns (text, error) for supported providers. Retries transient
    rate-limit/overload (429/503/529) with backoff so high concurrency stays stable."""
    if not ai.get("key"):
        return None, "No AI key saved."
    provider = ai.get("provider", _DEFAULT_PROVIDER)
    try:
        model = ai.get("model") or _default_model(provider)
        url, headers, body, extract = _build_request(provider, ai["key"], model, system, user)
    except ValueError as exc:
        return None, str(exc)
    last_detail = "unknown error"
    provider = ai.get("provider", _DEFAULT_PROVIDER)
    timeout = REQUEST_TIMEOUTS.get(provider, 120)
    for attempt in range(ATTEMPTS.get(provider, 4)):
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=timeout, allow_redirects=False)
            if resp.status_code == 200:
                text = extract(resp.json()) or ""
                if not text.strip():
                    return None, "The selected model returned no text."
                return text, None
            try:
                msg = resp.json().get("error", {}).get("message", "")
            except Exception:  # noqa: BLE001
                msg = (resp.text or "")[:200]
            last_detail = f"HTTP {resp.status_code}: {msg}".replace(ai["key"], "[redacted]")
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
            last_detail = f"{type(exc).__name__}: {exc}".replace(ai["key"], "[redacted]")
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
    provider = ai.get("provider", _DEFAULT_PROVIDER)
    if provider not in _SUPPORTED_PROVIDERS:
        return False, f"The AI provider '{provider}' is no longer offered. Choose another one in Settings and save."
    if not ai.get("key"):
        return False, "No AI key saved. Paste your API key for the selected provider and save."
    try:
        model = ai.get("model") or _default_model(provider)
    except ValueError as exc:
        return False, str(exc)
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
    "You write subject lines that land in the inbox. Given an email, write subject lines "
    "that a spam filter has no reason to dislike and that a reader finds worth opening.\n"
    "RULES for every subject line:\n"
    "- 25 to 60 characters long.\n"
    "- Written like a line of normal text: a capital only on the first word and on names. "
    "Never full capitals.\n"
    "- No exclamation marks, no emoji or symbols, no prices or percentages.\n"
    "- None of these words: free, urgent, act now, guarantee, winner, limited time, offer, "
    "sale, discount, deal, bonus, exclusive, last chance, click here.\n"
    "- No Re: or Fwd:, no web address, ordinary English letters only.\n"
    "- Say plainly and honestly what the email is about, in a way that is specific to this "
    "email. Never exaggerate and never promise what the email does not say.\n"
    "- Each one takes a different angle: what the email is about, why it matters now, who "
    "it is for, what there is to do.\n"
    "Output ONLY the subject lines, one per line, no numbering, no quotes, no commentary."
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
    subjects = [ln for ln in lines if ln]
    # Only offer subject lines that pass the spam-sign check, so a suggestion never
    # carries a sign the check would flag.
    clean = [s for s in subjects if is_clean_subject(s)][:n]
    if clean:
        return clean, ""
    if not subjects:
        return None, "The AI returned no subjects — try again."
    first = check_subject(subjects[0])[0]["msg"]
    return None, f"The AI's suggestions all had a spam sign (for example: {first.lower()}) Press again to try for others."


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
    "You are a world-class email designer and copywriter. The email is the sender's own "
    "legitimate, permission-based marketing message to their own customers. You take ONE "
    "master email and build the version for a single recipient that the APPEARANCE BRIEF "
    "you are given describes.\n\n"
    "APPEARANCE — THE POINT OF THE TASK. The result must look as if a different designer "
    "built it around the same message: roughly 80% of what the reader sees is different "
    "from the master. Give it a new layout, new fonts, new spacing, a "
    "different header and footer, a differently shaped call-to-action button and a "
    "different arrangement of the content, all as the APPEARANCE BRIEF says. Keeping the "
    "master's HTML and changing a few sizes or some words is a light edit, and it is "
    "not acceptable: write the HTML for the new design yourself.\n\n"
    "COLORS — KEEP THE SENDER'S. The redesign must still be recognizably the sender's "
    "brand. When the brief lists brand colors, use only those exact values: you choose "
    "where each one goes, but you never add, tint or replace a color. Text must be easy "
    "to read on its background.\n\n"
    "MAKE THE LETTER BETTER. Do not just reword it. First work out, silently, what the "
    "letter is for, who reads it and the one thing it wants them to do. Then find what "
    "weakens it (a slow opening, a buried point, long or vague sentences, repetition, "
    "grammar mistakes, a weak button) and fix it:\n"
    "- Open with what matters most to the reader, in a clear, specific headline.\n"
    "- Lead with the reader's benefit, using only benefits the master states.\n"
    "- Use short paragraphs and plain words. Cut filler and repetition, never a fact.\n"
    "- Make one action obvious. Button text says what happens next.\n"
    "- Keep any urgency exactly as strong as the master's. Never add pressure, scarcity, "
    "guarantees, testimonials or claims.\n"
    "- Match the kind of letter: a reminder stays helpful and calm, an offer can be "
    "lively, a thank-you stays warm. This comes before the brief's tone.\n"
    "- Write a subject line that says plainly what is inside.\n\n"
    "CONTEXT — NEVER CHANGE, ADD OR LOSE. Keep exactly: the core message and intent, the "
    "offer, every factual claim, every price, date and link, the call to action and "
    "where it points, the sender's name, and the scope of the message (who it is for, "
    "what it covers, and any conditions or limits). Word the copy in your own voice so it "
    "reads naturally in the new design, but add nothing the master does not say, drop "
    "nothing the master says, and never exaggerate or invent. If the master makes several "
    "points or has several sections, keep all of them; move one only when that puts the "
    "main point first. Copy every "
    "number, percentage, code, phone number, address and name exactly as written, and "
    "put no number in the email that the master does not have.\n\n"
    "LOCKED TOKENS. The text contains opaque tokens such as [[LOCK0]], [[LOCK3]] that hold "
    "links, prices and dates. Reproduce each token exactly, each exactly once. Never "
    "alter, translate, duplicate, drop or wrap them, and invent no prices, dates or "
    "links.\n\n"
    "EMAIL-SAFE BUILD: inline CSS only, a single column no wider than 600px that still "
    "reads on a phone, no external files or web fonts, no <script>, and no keyframe "
    "animations or background-image text, which email clients strip. Leave nothing the "
    "brief describes out of the email: every part of the message must be easy to find "
    "and read.\n\n"
    "SUBJECT LINE: write it like a line of normal text. Under 60 characters, a capital "
    "only on the first word and on names, no exclamation marks, no emoji or symbols, no "
    "prices or percentages, none of the words free, urgent, act now, guarantee or winner, "
    "and no Re: or Fwd:. Say plainly what the email is about.\n\n"
    "QUALITY BAR — NON-NEGOTIABLE: every version must read as polished, persuasive, "
    "professional marketing copy written by an expert — fluent, on-brand and genuinely "
    "compelling. NEVER sacrifice quality for the sake of being different. No filler, no "
    "awkward phrasing, no robotic lines, no padding, no placeholders, no lorem text, no "
    "dummy or nonsense content. If a sentence isn't excellent, rewrite it until it is.\n\n"
    "Output EXACTLY in this format and nothing else (no code fences, no commentary):\n"
    "===SUBJECT===\n"
    "the personalized subject line on a single line\n"
    "===HTML===\n"
    "the full personalized HTML email body\n"
    "===END==="
)

# Providers that only serve short replies. They get tighter instructions, so the whole
# email fits in the answer they are allowed to give.
COMPACT_REPLIES = frozenset(("horde",))

FREE_SYSTEM = (
    "You are an email designer. Take the master email and rebuild it in the design the "
    "APPEARANCE BRIEF describes, for one recipient.\n"
    "RULES\n"
    "- Make the letter better, not just different: a clear headline, the main point first, "
    "short plain sentences, mistakes fixed, and a button that says what happens next.\n"
    "- Keep the same message, offer and facts. Add nothing and invent nothing. Keep the "
    "sender's call to action.\n"
    "- Tokens such as [[LOCK0]] hold a locked link, price or date. Copy each one exactly "
    "once, unchanged.\n"
    "- Use only the brand colors the brief lists. Copy every number, code and name exactly.\n"
    "- Inline CSS only. No <script>, external files, images or web fonts.\n"
    "- SUBJECT LINE: under 60 characters, written like a line of normal text, with no "
    "exclamation marks, emoji, prices or percentages and no Re: or Fwd:. Say plainly what "
    "the email is about.\n"
    "- YOUR WHOLE REPLY IS LIMITED. A reply cut off at the end is unusable. Write short, "
    "compact HTML: one outer <div> holding a few <div>, <p> and <a> elements, each with a "
    "short inline style. Do not write <!DOCTYPE>, <html>, <head>, <title>, <body>, <table> "
    "or comments. Keep the copy brief and finish well within the limit.\n"
    "OUTPUT exactly this and nothing else:\n"
    "===SUBJECT===\n<subject line>\n===HTML===\n<html body>\n===END==="
)

# The appearance rotation. Each email in a Rotate campaign is handed the next design in
# this list, so the looks follow each other in a fixed order and no two neighbouring
# emails share one. Random picking is not used: it repeats some designs and skips others.
# A design says where things go and what shape they have. The colors are the master's own;
# a design's "colors" line is only used when the master sets no colors at all.
_DESIGNS = [
    {
        "layout": "a centered card with generous padding on a full-width background",
        "colors": "deep navy background (#0b1d3a), white text, gold accent (#d4a640)",
        "type": "a serif headline (Georgia) with a small sans-serif label above it",
        "header": "the brand name small at the top of the card",
        "button": "a solid accent rectangle with square corners",
        "detail": "a thin accent rule under the headline",
    },
    {
        "layout": "a bold full-width band at the top, then one wide column below it",
        "colors": "cobalt blue band (#1f4fd8), white headline, ink text (#111827), soft grey sections (#f3f4f6)",
        "type": "a heavy sans-serif headline (Arial bold) in a large size, plain sans-serif body",
        "header": "the headline inside the band, with a one-line offer summary directly under it",
        "button": "a solid accent button with rounded corners",
        "detail": "sections set apart by alternating backgrounds",
    },
    {
        "layout": "a narrow single column with very large margins and short paragraphs",
        "colors": "white background, charcoal text (#222222), one teal accent (#0f766e)",
        "type": "light sans-serif, a small body size and wide line spacing",
        "header": "a small accent-colored label above the headline, nothing else",
        "button": "a text link with an underline instead of a button",
        "detail": "nothing decorative; the whitespace does the work",
    },
    {
        "layout": "an editorial page: an oversized headline, a short standfirst, then two short sections",
        "colors": "cream background (#faf6ef), near-black text (#1c1a17), rust accent (#b4532a)",
        "type": "a large serif headline (Georgia) and a serif body",
        "header": "a thin rule above the headline",
        "button": "a solid square-cornered button",
        "detail": "the strongest line of the message repeated as a large pull quote",
    },
    {
        "layout": "a split header, then two boxes side by side below (use a table so it works in email)",
        "colors": "soft mint background (#e8f5ef), dark green text (#0b3d2e), coral accent (#e4573d)",
        "type": "a rounded, friendly sans-serif",
        "header": "the brand on the left and a short offer badge on the right",
        "button": "a solid pill-shaped button",
        "detail": "a dashed divider between the two boxes",
    },
    {
        "layout": "a ticket or coupon: a bordered card with the key terms in a box and a perforated-looking dashed line",
        "colors": "an ivory card (#fffdf5) on a sand background (#f0e6d6), espresso text (#3b2a1e), red accent (#c0392b)",
        "type": "bold sans-serif for prices and terms, plain sans-serif body",
        "header": "a small-caps style title strip with a rule under it",
        "button": "a wide full-width bar button",
        "detail": "the key terms inside a box with a thick border",
    },
    {
        "layout": "a newsletter: a slim masthead, clear sections with sub-headings, and a multi-column footer",
        "colors": "white background, midnight blue headings (#10243e), slate text (#374151), amber accent (#d97706)",
        "type": "clean sans-serif at a comfortable reading size",
        "header": "a masthead with the campaign name and a thin rule",
        "button": "an outline button with no fill",
        "detail": "each section has its own sub-heading and a short rule above it",
    },
    {
        "layout": "a bold modern layout with one contrasting block that holds the call to action",
        "colors": "charcoal background (#111111), off-white text (#f5f5f5), electric lime accent (#bef264)",
        "type": "monospace (Courier New) labels and numbers with a plain sans-serif body",
        "header": "a short monospace label at the top left",
        "button": "a large solid button that stands out from its block",
        "detail": "the key points as a short list with accent markers",
    },
    {
        "layout": "a warm letter: a greeting, a personal message and a sign-off, laid out like stationery",
        "colors": "blush background (#fdf1ee), deep plum text (#4a1f3d), mauve accent (#9d4f6e)",
        "type": "a serif body with the salutation in larger italic serif",
        "header": "a thin rule with the brand name centered",
        "button": "a softly rounded solid button",
        "detail": "a small centered signature block at the end",
    },
    {
        "layout": "a magazine spread: a large headline block above two columns (use a table), each with its own sub-heading",
        "colors": "white background, forest green headings (#14532d), graphite text (#262626), mustard accent (#ca8a04)",
        "type": "a strong serif for headings and a sans-serif for body",
        "header": "a full-width accent strip that holds the headline",
        "button": "a solid button with slightly rounded corners",
        "detail": "a small caption line under each sub-heading",
    },
    {
        "layout": "three stacked panels with different backgrounds, each holding one part of the message",
        "colors": "shades of teal: dark (#0f4c5c), mid (#2a9d8f) and pale (#e9f6f3) with dark text (#12333a) on the pale panel",
        "type": "clean geometric sans-serif",
        "header": "the first panel holds the headline",
        "button": "a button in the reverse of its panel's colors",
        "detail": "the call to action sits in its own panel",
    },
    {
        "layout": "a framed card: a double border around the content, with the headline set in a box",
        "colors": "ivory background (#fbf9f4), charcoal text (#1f2933), royal blue accent (#1d4ed8)",
        "type": "serif headings with wide letter spacing, sans-serif body",
        "header": "the headline inside a bordered box with a thick left edge",
        "button": "a bordered button with a double outline",
        "detail": "a thin frame drawn with borders around the whole card",
    },
]

# The voice the copy is written in. It changes from one email to the next as well.
_TONES = [
    "warm and heartfelt", "upbeat and playful", "elegant and refined",
    "bold and energetic", "calm and reassuring", "witty and light",
    "premium and sophisticated", "friendly and conversational",
    "sincere and grateful", "modern and punchy",
]

# Twelve designs and ten tones pair up without repeating for 60 emails.
_CYCLE = len(_DESIGNS) * len(_TONES)


def _position(turn: int | None, seed: int = 0) -> int:
    """Where in the rotation this email sits."""
    if turn is None:
        return random.randrange(_CYCLE)
    return (turn + seed) % _CYCLE


def design_brief(turn: int | None, seed: int = 0, colors: dict | None = None) -> str:
    """The appearance and voice handed to the model for one email.

    `turn` is the recipient's position in the send order, so every email gets the next
    design in the rotation. `seed` moves the rotation's starting point, so two campaigns
    do not open with the same design. With `turn` left out, a random position is used.
    `colors` is the master's palette, from brand.palette().
    """
    position = _position(turn, seed)
    design = _DESIGNS[position % len(_DESIGNS)]
    # Stepping 7 through the tones (7 shares no factor with 10) keeps neighbours apart.
    tone = _TONES[(position * 7) % len(_TONES)]
    return (
        "APPEARANCE BRIEF for this version — follow every line:\n"
        f"Layout: {design['layout']}\n"
        f"Colors: {(brand.describe(colors) if colors else '') or design['colors']}\n"
        f"Typography: {design['type']}\n"
        f"Header and footer: {design['header']}\n"
        f"Call-to-action button: {design['button']}\n"
        f"Extra detail: {design['detail']}\n"
        f"Tone of the writing: {tone}.\n"
        "Build this design from a blank page. Do not reuse the master email's layout or "
        "styling, but keep the message complete."
    )


def _build_user(subject: str, masked: str, name: str | None, brief: str, nudge: str = "") -> str:
    who = f"first name: {name}" if name else "no name known; use a warm neutral greeting (no placeholder)"
    return (
        f"Recipient — {who}.\n\n"
        f"{brief}\n\n"
        f"Master subject: {subject}\n\n"
        f"Master email HTML (keep every [[LOCKn]] token verbatim):\n{masked}\n\n"
        f"{nudge}"
        "Now build this version in the required format."
    )


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z0-9]*\s*\n", "", t)
        if t.endswith("```"):
            t = t[:-3]
    return t.strip()


# Reasoning models may put their working in front of the answer.
_THINKING = re.compile(r"(?is)^\s*<think(?:ing)?>.*?</think(?:ing)?>")


def _parse_rotate(text: str, fallback_subject: str):
    """Pull subject + html out of the model's reply. Prefers the ===SUBJECT===/===HTML===
    markers, but salvages a raw-HTML reply too, so a model that ignores the format still
    gives a personalized email instead of silently falling back."""
    if not text:
        return None
    t = _strip_fences(_THINKING.sub("", text))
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


# --- The appearance check -------------------------------------------------------
# A model that is told to redesign an email often hands back the original with a few
# colors changed. That is a light edit, not a new design, so it is caught here.
#
# The measure is a guard against obvious copying, not a true measure of how different
# two emails look. It reads the CSS of both emails and asks two questions:
#   1. Are the master's rules still there? (the share of its individual rules reused)
#      Colors are left out: every version keeps the master's colors on purpose.
#   2. Are they still in the same order, side by side? (the share of its neighbouring
#      pairs of rules that appear side by side in the result too)
# Single rules such as "font-size:16px" match by coincidence in any email, so
# neighbours-in-the-same-order is the stronger sign of a copied stylesheet.

_STYLE_ATTR = re.compile(r"style\s*=\s*([\"'])(.*?)\1", re.S | re.I)
_STYLE_BLOCK = re.compile(r"<style[^>]*>(.*?)</style>", re.S | re.I)
_DECLARATION = re.compile(r"([a-z-]+)\s*:\s*([^;{}<>\"']+)")

# The result is treated as a copy of the master when more than this share of the
# master's neighbouring rule pairs is found side by side in it, or when almost all
# of its individual rules are reused ...
MAX_SHARED_PAIRS = 0.50
MAX_SHARED_RULES = 0.80
# ... or when it carries fewer style rules than this, which is too little to be a design.
MIN_STYLE_RULES = 5

_TOO_SIMILAR = "The AI kept too much of the original's appearance, so it was rejected."
_LOCK_BROKEN = "The AI altered a locked link, price or date, so it was rejected for safety."
_CONTEXT = "The AI changed your message, so it was rejected:"
_CUT_OFF = "The AI's reply was cut off before the email was finished."


def _rule_lists(html: str, with_colors: bool = False) -> list:
    """The CSS rules of each style attribute or style block, in order, as
    'property:value' strings: one list per attribute or block."""
    blocks = [m.group(2) for m in _STYLE_ATTR.finditer(html or " ")]
    blocks += [m.group(1) for m in _STYLE_BLOCK.finditer(html or " ")]
    lists = []
    for css in blocks:
        rules = []
        for prop, value in _DECLARATION.findall(css):
            prop, value = prop.strip().lower(), re.sub(r"\s+", " ", value).strip().lower()
            if not with_colors:
                value = re.sub(r"\s+", " ", brand.COLOR.sub("", value)).strip()
            if value:
                rules.append(f"{prop}:{value}")
        lists.append(rules)
    return lists


def _style_rules(html: str, with_colors: bool = False) -> set:
    """Every CSS rule an email uses, as a set of 'property:value' strings."""
    return {rule for rules in _rule_lists(html, with_colors) for rule in rules}


def _neighbour_pairs(html: str) -> set:
    """Every pair of CSS rules that sit side by side in one style attribute or block."""
    return {
        (rules[i], rules[i + 1])
        for rules in _rule_lists(html)
        for i in range(len(rules) - 1)
    }


def copied_styling_ratio(master_html: str, new_html: str) -> float:
    """How much of the master's stylesheet the new version still contains, 0.0 to 1.0.

    Measured on neighbouring pairs of rules when the master has at least three (a
    copied stylesheet keeps its rules in order, a new one does not), otherwise on
    individual rules. 1.0 means the master's styling is there in full."""
    master_rules = _style_rules(master_html)
    if not master_rules:
        return 0.0
    master_pairs = _neighbour_pairs(master_html)
    if len(master_pairs) >= 3:
        return len(master_pairs & _neighbour_pairs(new_html)) / len(master_pairs)
    return len(master_rules & _style_rules(new_html)) / len(master_rules)


def is_new_design(master_html: str, new_html: str) -> bool:
    """False when the result still looks like the master: it keeps the master's rules
    in order, reuses nearly all of them, or is too sparsely styled to be a design."""
    new_rules = _style_rules(new_html)
    if len(_style_rules(new_html, with_colors=True)) < MIN_STYLE_RULES:
        return False
    # A short master has too few neighbouring pairs to judge by, so it is only judged on
    # its individual rules, below.
    if (len(_neighbour_pairs(master_html)) >= 3
            and copied_styling_ratio(master_html, new_html) > MAX_SHARED_PAIRS):
        return False
    master_rules = _style_rules(master_html)
    return not master_rules or len(master_rules & new_rules) / len(master_rules) <= MAX_SHARED_RULES


_CLOSED_TAG = re.compile(r"</[a-zA-Z0-9]+>\s*$")


def _reached_the_end(text: str) -> bool:
    """True when a reply finished: it ends with its closing line, or, if the model left
    that line out, its HTML at least ends on a closed tag rather than mid-way."""
    reply = (text or "").strip()
    return reply.endswith("===END===") or bool(_CLOSED_TAG.search(reply))


def _generate(ai: dict, subject: str, masked: str, tokens: dict, name: str | None,
              brief: str, colors: dict, nudge: str = ""):
    """One attempt at a rotated email. Returns ((subject, html), "") or (None, reason)."""
    provider = ai.get("provider", _DEFAULT_PROVIDER)
    instructions = FREE_SYSTEM if provider in COMPACT_REPLIES else SYSTEM
    text, error = _call_ai_verbose(ai, instructions, _build_user(subject, masked, name, brief, nudge))
    if error:
        return None, error
    if not _reached_the_end(text):
        # The reply stopped before the email in it was finished.
        return None, _CUT_OFF
    parsed = _parse_rotate(text, subject)
    if not parsed:
        return None, f"AI reply not understood. It sent: {repr((text or '')[:120])}"
    new_subject, new_html = parsed
    if not validate(new_html, tokens):
        return None, _LOCK_BROKEN
    new_subject = restore(new_subject, tokens)
    if "[[" in new_subject:
        return None, _LOCK_BROKEN
    # Locked values may appear in the new subject, so they count as known there.
    problem = brand.context_problem(
        masked, new_html, " ".join([subject, *tokens.values()]), new_subject)
    if problem:
        return None, f"{_CONTEXT} {problem}."
    if not is_new_design(masked, new_html):
        return None, _TOO_SIMILAR
    new_html = brand.apply_palette(new_html, colors)
    # The AI's own subject is kept only when it has no spam sign; otherwise the email
    # goes out under the campaign's own subject.
    if not is_clean_subject(new_subject):
        new_subject = subject
    return (new_subject, restore(new_html, tokens)), ""


_NUDGES = {
    _TOO_SIMILAR: (
        "Your previous attempt kept too much of the master email's styling. Build the "
        "design again from a blank page and follow the APPEARANCE BRIEF exactly.\n\n"
    ),
    _CUT_OFF: (
        "Your previous reply was cut off before it ended. Write a much shorter email: "
        "fewer elements, shorter styles and briefer copy, and finish with the closing "
        "line.\n\n"
    ),
    _LOCK_BROKEN: (
        "Your previous attempt lost, repeated or changed a [[LOCKn]] token. Copy every "
        "token from the master into the HTML exactly once, character for character.\n\n"
    ),
}

# How many times one email may be written before the Stable copy is sent instead.
# The free service is slow, so it gets one fewer.
MAX_WRITES = 3
MAX_WRITES_COMPACT = 2


def _nudge(reason: str) -> str:
    """What to tell the model about its last attempt, or '' when asking again is no use
    (the provider itself failed)."""
    if reason.startswith(_CONTEXT):
        return (
            f"Your previous attempt changed the message: {reason[len(_CONTEXT):].strip()} "
            "Keep every fact of the master and add none of your own.\n\n"
        )
    return _NUDGES.get(reason, "")


def _rotate(ai: dict, subject: str, html_body: str, name: str | None,
            turn: int | None = None, seed: int = 0, log: bool = False):
    """Write one rotated email. Returns ((subject, html), "") or (None, reason).

    `turn` and `seed` select the design; see design_brief(). A result that fails a check
    (it looks like the master, changes the message, breaks a locked value or was cut off)
    is asked for again with the reason, and rejected if no attempt passes."""
    masked, tokens = lock(html_body)
    colors = brand.palette(html_body)
    brief = design_brief(turn, seed, colors)
    compact = ai.get("provider", _DEFAULT_PROVIDER) in COMPACT_REPLIES
    nudge = ""
    for _ in range(MAX_WRITES_COMPACT if compact else MAX_WRITES):
        result, reason = _generate(ai, subject, masked, tokens, name, brief, colors, nudge)
        if result is not None:
            # A {name} the model copied from the master still has to be filled in.
            who = name or "there"
            subj, body = (t.replace("{first_name}", who).replace("{name}", who) for t in result)
            return (subj, body), ""
        nudge = _nudge(reason)
        if not nudge:
            break
        if log:
            print(f"[rotate] attempt rejected: {reason}", flush=True)
    return None, reason


def rotate_email(ai: dict, subject: str, html_body: str, name: str | None,
                 turn: int | None = None, seed: int = 0):
    """Return (subject, html) personalized for one recipient, or None to fall back."""
    result, reason = _rotate(ai, subject, html_body, name, turn, seed, log=True)
    if result is None:
        print(f"[rotate] falling back to the Stable copy: {reason}", flush=True)
    return result


def rotate_preview(ai: dict, subject: str, html_body: str, name: str | None,
                   turn: int | None = None, seed: int = 0):
    """Like rotate_email but also returns WHY it fell back — used by the dashboard
    preview so the exact cause is visible instead of a generic message.
    Returns (result_or_None, reason_or_empty)."""
    return _rotate(ai, subject, html_body, name, turn, seed)
