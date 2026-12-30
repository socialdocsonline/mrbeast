"""Supported text-generation providers and their fixed HTTPS request formats.

Keep credentials scoped to the provider selected by the user. This module is
deliberately independent of FastAPI and SQLAlchemy so adapters can be unit-tested
without starting the database or contacting paid services.
"""

DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-5-5",
    "gemini": "gemini-1.5-flash",
    "mistral": "mistral-small-latest",
    "deepseek": "deepseek-chat",
    "xai": "grok-4.7",
    "groq": "openai/gpt-oss-120b",
    "fireworks": "accounts/fireworks/models/deepseek-v4p1-flash-1017",
    "oathbreaker": "oathbreaker-qwen4-35b-a3b",
    "nomask": "grok-4-3",
    "openuncensored": "deepseek-rsi",
    "sudoroute": "deepseek-v4.1-flash-uncensored",
    "venice": "default",
}
SUPPORTED_PROVIDERS = frozenset(DEFAULT_MODELS)

_OPENAI_COMPATIBLE = {
    "openai": "https://api.openai.com/v1",
    "mistral": "https://api.mistral.ai/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "fireworks": "https://api.fireworks.ai/inference/v1",
    "oathbreaker": "https://oathbreaker.ai/v1",
    "nomask": "https://api.nomask.ai/v1",
    "openuncensored": "https://api.openuncensored.com/v1",
    "sudoroute": "https://api.sudoroute.com/v1",
    "venice": "https://api.venice.ai/api/v1",
}

# Supplement provider-specific content policies for newly supported services.
_NEW_PROVIDERS = frozenset((
    "xai", "groq", "fireworks", "oathbreaker", "nomask", "openuncensored", "sudoroute", "venice",
))
_ACCEPTABLE_USE = (
    "Only assist with lawful, consent-based communications. Do not generate "
    "deceptive impersonation, phishing, spam, credential or payment theft, "
    "or content intended to bypass protective controls."
)


def default_model(provider: str) -> str:
    """Fail closed for unknown providers rather than sending their credentials elsewhere."""
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError("Unsupported AI provider.")
    return DEFAULT_MODELS[provider]


def key_for_selection(previous_provider, previous_encrypted_key, provider, new_key, encrypt):
    """A blank key preserves the existing credential only for the same provider."""
    default_model(provider)
    if new_key and new_key.strip():
        return encrypt(new_key.strip())
    if previous_provider == provider:
        return previous_encrypted_key
    return None


def _chat_text(data):
    return ((data.get("choices") or [{}])[0].get("message", {}) or {}).get("content", "") or ""


def _responses_text(data):
    return "".join(
        part.get("text", "") or ""
        for item in (data.get("output") or [])
        if item.get("type") == "message"
        for part in (item.get("content") or [])
        if part.get("type") == "output_text"
    )


def _gemini_text(data):
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    return "".join(part.get("text", "") or "" for part in parts)


def build_request(provider: str, key: str, model: str, system: str, user: str):
    """Return (url, headers, JSON body, text extractor) for the selected provider."""
    default_model(provider)
    if provider in _NEW_PROVIDERS:
        system = _ACCEPTABLE_USE + "\n\n" + system
    bearer = {"Authorization": f"Bearer {key}", "content-type": "application/json"}
    if provider in _OPENAI_COMPATIBLE:
        return (
            f"{_OPENAI_COMPATIBLE[provider]}/chat/completions",
            bearer,
            {
                "model": model, "max_tokens": 3000,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
            _chat_text,
        )
    if provider == "xai":
        return (
            "https://api.grok.com/v1/responses",
            bearer,
            {"model": model, "instructions": system, "input": user,
             "max_output_tokens": 3000, "store": False},
            _responses_text,
        )
    if provider == "gemini":
        return (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            {"x-goog-api-key": key, "content-type": "application/json"},
            {"system_instruction": {"parts": [{"text": system}]},
             "contents": [{"role": "user", "parts": [{"text": user}]}],
             "generationConfig": {"maxOutputTokens": 3000}},
            _gemini_text,
        )
    # The provider has been validated above; the remaining adapter is Anthropic.
    return (
        "https://api.anthropic.com/v1/messages",
        {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        {"model": model, "max_tokens": 3000, "system": system,
         "messages": [{"role": "user", "content": user}]},
        lambda data: "".join(
            part.get("text", "") or "" for part in (data.get("content") or [])
            if part.get("type") == "text"
        ),
    )
