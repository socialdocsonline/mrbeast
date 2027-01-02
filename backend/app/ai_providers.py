"""Supported text-generation providers and their fixed HTTPS request formats.

Every provider listed here offers at least one model in an uncensored form, and the
model named for each provider is an uncensored one. Keep credentials scoped to the
provider selected by the user. This module is deliberately independent of FastAPI
and SQLAlchemy so adapters can be unit-tested without starting the database or
contacting paid services.

The model named for each provider is only the default that fills in the Settings
form; the user can replace it with any model ID that provider offers.
"""

# The provider a new user starts with: it is free and needs no key.
DEFAULT_PROVIDER = "horde"

DEFAULT_MODELS = {
    "horde": "koboldcpp/Qwen3.5-35B-A3B-heretic-v2",
    "oathbreaker": "oathbreaker-qwen4-35b-a3b",
    "openuncensored": "deepseek-rsi",
    "sudoroute": "deepseek-v4.1-flash-uncensored",
    "venice": "deepseek-v4-1-flash-1017-uncensored",
    "featherless": "OpenUncensored/Muse-Glimmer-1.5-30B-Uncensored",
    "abliteration": "abliterated-model-large-flash-v2",
    "uncensoredcom": "deepseek-v4.1-flash-abliterated",
    "cleus": "deepseek-v4.1-flash-abliterated",
    "nanogpt": "dealignai/deepseek-v4.1-flash-1214-uncensored",
    "nomask": "deepseek-v4-1-flash-1214-abliterated",
    "chutes": "dealignai/DeepSeek-V4.1-Flash-1214-UNCENSORED-TEE",
    "arliai": "Qwen3.8-27B-Derestricted",
    "gab": "deepseek-v4-1-flash-abliterated",
    "openrouter": "thedrummer/cydonia-24b-v4.1",
    "naga": "thedrummer/cydonia-24b-v4.1",
}
SUPPORTED_PROVIDERS = frozenset(DEFAULT_MODELS)

# Every provider speaks the OpenAI chat-completions format at this address.
_OPENAI_COMPATIBLE = {
    "horde": "https://oai.aihorde.net/v1",
    "oathbreaker": "https://oathbreaker.ai/v1",
    "openuncensored": "https://api.openuncensored.com/v1",
    "sudoroute": "https://api.sudoroute.com/v1",
    "venice": "https://api.venice.ai/api/v1",
    "featherless": "https://api.featherless.ai/v1",
    "abliteration": "https://api.abliteration.ai/v1",
    "uncensoredcom": "https://api.uncensored.com/api/v1",
    "cleus": "https://api.cleus.ai/v1",
    "nanogpt": "https://api.nano-gpt.com/api/v1",
    "nomask": "https://api.nomask.ai/v1",
    "chutes": "https://llm.chutes.ai/v1",
    "arliai": "https://api.arliai.com/v1",
    "gab": "https://gab.ai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "naga": "https://api.naga.ac/v1",
}

# Providers that take the API key in a header of their own instead of the usual
# "Authorization: Bearer".
_KEY_HEADERS = {
    "uncensoredcom": "X-Api-Key",
}

# AI Horde is a free, community-run service: volunteers run the models. It can be used
# without an account by sending this public key in place of an API key.
FREE_ACCESS = {"horde": "0000000000"}

# Without an account the free service only serves short replies, so a shorter answer
# is requested from it. Other providers are asked for up to 6000 tokens, enough for a fully
# designed email.
REPLY_TOKENS = {"horde": 760}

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


def build_request(provider: str, key: str, model: str, system: str, user: str):
    """Return (url, headers, JSON body, text extractor) for the selected provider."""
    default_model(provider)
    system = _ACCEPTABLE_USE + "\n\n" + system
    headers = {"content-type": "application/json"}
    if provider in _KEY_HEADERS:
        headers[_KEY_HEADERS[provider]] = key
    else:
        headers["Authorization"] = f"Bearer {key}"
    return (
        f"{_OPENAI_COMPATIBLE[provider]}/chat/completions",
        headers,
        {
            "model": model, "max_tokens": REPLY_TOKENS.get(provider, 6000),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        },
        _chat_text,
    )
