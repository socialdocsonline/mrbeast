"""Offline adapter/credential checks. No API keys, paid calls or database required."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlparse

# Set before the app is imported, because this file is loaded first and the app reads
# its database address once, when imported.
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-only-secret-not-for-production")

from app import rotate
from app.ai_providers import DEFAULT_MODELS, SUPPORTED_PROVIDERS, build_request, default_model, key_for_selection


class AiProviderTests(unittest.TestCase):
    hosts = {
        "horde": "oai.aihorde.net", "oathbreaker": "oathbreaker.ai",
        "openuncensored": "api.openuncensored.com", "sudoroute": "api.sudoroute.com",
        "venice": "api.venice.ai", "featherless": "api.featherless.ai",
        "abliteration": "api.abliteration.ai", "uncensoredcom": "api.uncensored.com",
        "cleus": "api.cleus.ai", "nanogpt": "api.nano-gpt.com", "nomask": "api.nomask.ai",
        "chutes": "llm.chutes.ai", "arliai": "api.arliai.com", "gab": "gab.ai",
        "openrouter": "openrouter.ai", "naga": "api.naga.ac",
    }
    endpoints = {
        "horde": "https://oai.aihorde.net/v1/chat/completions",
        "oathbreaker": "https://oathbreaker.ai/v1/chat/completions",
        "openuncensored": "https://api.openuncensored.com/v1/chat/completions",
        "sudoroute": "https://api.sudoroute.com/v1/chat/completions",
        "venice": "https://api.venice.ai/api/v1/chat/completions",
        "featherless": "https://api.featherless.ai/v1/chat/completions",
        "abliteration": "https://api.abliteration.ai/v1/chat/completions",
        "uncensoredcom": "https://api.uncensored.com/api/v1/chat/completions",
        "cleus": "https://api.cleus.ai/v1/chat/completions",
        "nanogpt": "https://api.nano-gpt.com/api/v1/chat/completions",
        "nomask": "https://api.nomask.ai/v1/chat/completions",
        "chutes": "https://llm.chutes.ai/v1/chat/completions",
        "arliai": "https://api.arliai.com/v1/chat/completions",
        "gab": "https://gab.ai/v1/chat/completions",
        "openrouter": "https://openrouter.ai/api/v1/chat/completions",
        "naga": "https://api.naga.ac/v1/chat/completions",
    }
    # These providers take the key in a header of their own rather than "Bearer".
    key_headers = {"uncensoredcom": "X-Api-Key"}
    # Providers that only offer their standard, censored models are not offered.
    removed = ("openai", "anthropic", "deepseek")

    def test_exact_provider_list(self):
        self.assertEqual(SUPPORTED_PROVIDERS, set(self.hosts))
        self.assertEqual(set(self.endpoints), set(self.hosts))
        self.assertEqual(len(DEFAULT_MODELS), 16)
        for provider in self.hosts:
            self.assertTrue(default_model(provider))

    def test_every_provider_gets_its_own_uncensored_default_model(self):
        named = {
            "horde": "koboldcpp/Qwen3.5-35B-A3B-heretic-v2",
            "venice": "deepseek-v4-1-flash-1017-uncensored",
            "featherless": "OpenUncensored/Muse-Glimmer-1.5-30B-Uncensored",
            "nanogpt": "dealignai/deepseek-v4.1-flash-1214-uncensored",
            "sudoroute": "deepseek-v4.1-flash-uncensored",
            "nomask": "deepseek-v4-1-flash-1214-abliterated",
            "openrouter": "thedrummer/cydonia-24b-v4.1",
            "naga": "thedrummer/cydonia-24b-v4.1",
        }
        for provider, model in named.items():
            with self.subTest(provider=provider):
                self.assertEqual(default_model(provider), model)

    def test_all_adapters_route_and_extract(self):
        for provider, host in self.hosts.items():
            with self.subTest(provider=provider):
                url, headers, body, extract = build_request(
                    provider, "mock-secret", default_model(provider),
                    "You are a helpful assistant.", "Reply OK",
                )
                self.assertEqual(url, self.endpoints[provider])
                self.assertEqual(urlparse(url).scheme, "https")
                self.assertEqual(urlparse(url).hostname, host)
                self.assertNotIn("mock-secret", url)
                self.assertNotIn("mock-secret", str(body))
                self.assertTrue(url.endswith("/chat/completions"))
                if provider in self.key_headers:
                    self.assertEqual(headers[self.key_headers[provider]], "mock-secret")
                    self.assertNotIn("Authorization", headers)
                else:
                    self.assertEqual(headers["Authorization"], "Bearer mock-secret")
                self.assertEqual(extract({"choices": [{"message": {"content": "OK"}}]}), "OK")
                self.assertEqual(extract({"choices": []}), "")

    def test_custom_model_is_sent_as_given(self):
        for provider in self.hosts:
            url, _, body, _ = build_request(provider, "key", "custom-model", "system", "user")
            self.assertEqual(body["model"], "custom-model")

    def test_reject_unsupported_provider(self):
        with self.assertRaises(ValueError):
            build_request("other", "mock-secret", "x", "s", "u")
        with self.assertRaises(ValueError):
            default_model("other")

    def test_providers_that_only_offer_censored_models_are_no_longer_offered(self):
        for provider in self.removed:
            with self.subTest(provider=provider), self.assertRaises(ValueError):
                default_model(provider)

    def test_new_settings_start_on_the_free_provider(self):
        from app import ai_providers, models
        self.assertEqual(ai_providers.DEFAULT_PROVIDER, "horde")
        self.assertEqual(ai_providers.DEFAULT_MODELS[ai_providers.DEFAULT_PROVIDER],
                         models.Setting.__table__.columns["ai_model"].default.arg)

    def test_key_retained_only_for_same_provider(self):
        encrypt = lambda key: f"encrypted:{key}"
        self.assertEqual(key_for_selection("sudoroute", "old", "sudoroute", None, encrypt), "old")
        self.assertEqual(key_for_selection("sudoroute", "old", "sudoroute", "  ", encrypt), "old")
        self.assertIsNone(key_for_selection("sudoroute", "old", "nomask", None, encrypt))
        self.assertIsNone(key_for_selection("sudoroute", "old", "nomask", " ", encrypt))
        self.assertEqual(key_for_selection("sudoroute", "old", "nomask", " new ", encrypt), "encrypted:new")
        with self.assertRaises(ValueError):
            key_for_selection("sudoroute", "old", "unknown", "new", encrypt)

    def test_providers_do_not_share_credentials(self):
        encrypt = lambda key: f"encrypted:{key}"
        for provider in ("sudoroute", "featherless", "abliteration", "uncensoredcom", "cleus", "nanogpt", "nomask", "chutes", "arliai", "gab", "openrouter", "naga"):
            with self.subTest(provider=provider):
                self.assertIsNone(key_for_selection("oathbreaker", "old", provider, None, encrypt))
                self.assertIsNone(key_for_selection(provider, "old", "oathbreaker", None, encrypt))
                self.assertEqual(key_for_selection(provider, "old", provider, None, encrypt), "old")

    def test_responsible_use_instruction(self):
        for provider in self.hosts:
            with self.subTest(provider=provider):
                _, _, body, _ = build_request(provider, "key", default_model(provider), "system", "user")
                instructions = body["messages"][0]["content"]
                self.assertIn("consent-based communications", instructions)
                self.assertTrue(instructions.endswith("system"))


    def test_an_account_left_on_a_provider_that_is_no_longer_offered_is_told_so(self):
        for provider in self.removed:
            with self.subTest(provider=provider):
                ok, detail = rotate.ai_diagnostics({"enabled": True, "provider": provider, "key": "", "model": ""})
                self.assertFalse(ok)
                self.assertIn("no longer offered", detail)
                self.assertIn("Settings", detail)

class FreeProviderTests(unittest.TestCase):
    """AI Horde needs no API key, so it must work for a user who has saved none."""

    def settings(self, saved_key):
        row = SimpleNamespace(ai_enabled=True, ai_provider="horde", ai_model="",
                              ai_api_key_enc=saved_key, ai_concurrency=10)

        class DB:
            def query(self, *a):
                return self

            def filter(self, *a):
                return self

            def first(self):
                return row

        with patch.object(rotate, "decrypt", lambda value: "" if value is None else "my-own-horde-key"):
            return rotate.resolve_ai(DB(), 1)

    def test_the_public_key_is_used_when_no_key_is_saved(self):
        self.assertEqual(self.settings(None)["key"], "0000000000")

    def test_a_saved_key_is_kept_for_a_registered_account(self):
        self.assertEqual(self.settings("stored")["key"], "my-own-horde-key")

    def test_the_free_service_is_not_asked_for_many_emails_at_once(self):
        self.assertEqual(self.settings(None)["concurrency"], rotate.MAX_PARALLEL["horde"])

    def test_the_free_service_is_asked_for_a_short_reply(self):
        _, _, body, _ = build_request("horde", "0000000000", "m", "system", "user")
        self.assertEqual(body["max_tokens"], 760)
        _, _, body, _ = build_request("nanogpt", "k", "m", "system", "user")
        self.assertEqual(body["max_tokens"], 6000)

    def test_the_free_service_waits_longer_and_tries_less(self):
        self.assertEqual(rotate.REQUEST_TIMEOUTS["horde"], 400)
        self.assertEqual(rotate.ATTEMPTS["horde"], 2)
        self.assertLess(rotate.MAX_PARALLEL["horde"], rotate.MAX_PARALLEL.get("nanogpt", 32))
