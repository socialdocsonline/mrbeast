"""Offline adapter/credential checks. No API keys, paid calls or database required."""
import unittest
from urllib.parse import urlparse

from app.ai_providers import DEFAULT_MODELS, SUPPORTED_PROVIDERS, build_request, default_model, key_for_selection


class AiProviderTests(unittest.TestCase):
    hosts = {
        "openai": "api.openai.com", "anthropic": "api.anthropic.com",
        "deepseek": "api.deepseek.com", "oathbreaker": "oathbreaker.ai",
        "openuncensored": "api.openuncensored.com", "sudoroute": "api.sudoroute.com",
        "venice": "api.venice.ai", "featherless": "api.featherless.ai",
        "abliteration": "api.abliteration.ai", "uncensoredcom": "api.uncensored.com",
        "cleus": "api.cleus.ai", "nanogpt": "api.nano-gpt.com", "nomask": "api.nomask.ai",
        "chutes": "llm.chutes.ai", "arliai": "api.arliai.com", "gab": "gab.ai",
        "openrouter": "openrouter.ai", "naga": "api.naga.ac",
    }
    endpoints = {
        "openai": "https://api.openai.com/v1/chat/completions",
        "anthropic": "https://api.anthropic.com/v1/messages",
        "deepseek": "https://api.deepseek.com/v1/chat/completions",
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
    key_headers = {"anthropic": "x-api-key", "uncensoredcom": "X-Api-Key"}

    def test_exact_provider_list(self):
        self.assertEqual(SUPPORTED_PROVIDERS, set(self.hosts))
        self.assertEqual(set(self.endpoints), set(self.hosts))
        self.assertEqual(len(DEFAULT_MODELS), 18)
        for provider in self.hosts:
            self.assertTrue(default_model(provider))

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
                self.assertEqual(headers[self.key_headers.get(provider, "Authorization")],
                                 "mock-secret" if provider in self.key_headers else "Bearer mock-secret")
                if provider == "anthropic":
                    payload = {"content": [{"type": "text", "text": "OK"}]}
                    empty = {"content": [{"type": "tool_use"}]}
                else:
                    self.assertTrue(url.endswith("/chat/completions"))
                    payload = {"choices": [{"message": {"content": "OK"}}]}
                    empty = {"choices": []}
                self.assertEqual(extract(payload), "OK")
                self.assertEqual(extract(empty), "")

    def test_removed_providers_are_no_longer_accepted(self):
        for provider in ("gemini", "mistral", "xai", "groq", "fireworks"):
            with self.subTest(provider=provider), self.assertRaises(ValueError):
                default_model(provider)

    def test_default_models_and_custom_model(self):
        for provider in self.hosts:
            url, _, body, _ = build_request(provider, "key", "custom-model", "system", "user")
            self.assertEqual(body["model"], "custom-model")

    def test_reject_unsupported_provider(self):
        with self.assertRaises(ValueError):
            build_request("other", "mock-secret", "x", "s", "u")
        with self.assertRaises(ValueError):
            default_model("other")

    def test_key_retained_only_for_same_provider(self):
        encrypt = lambda key: f"encrypted:{key}"
        self.assertEqual(key_for_selection("openai", "old", "openai", None, encrypt), "old")
        self.assertEqual(key_for_selection("openai", "old", "openai", "  ", encrypt), "old")
        self.assertIsNone(key_for_selection("openai", "old", "nomask", None, encrypt))
        self.assertIsNone(key_for_selection("openai", "old", "nomask", " ", encrypt))
        self.assertEqual(key_for_selection("openai", "old", "nomask", " new ", encrypt), "encrypted:new")
        with self.assertRaises(ValueError):
            key_for_selection("openai", "old", "unknown", "new", encrypt)

    def test_new_providers_do_not_share_credentials(self):
        encrypt = lambda key: f"encrypted:{key}"
        added = ("featherless", "abliteration", "uncensoredcom", "cleus", "nanogpt", "nomask")
        for provider in added:
            with self.subTest(provider=provider):
                self.assertIsNone(key_for_selection("openai", "old", provider, None, encrypt))
                self.assertIsNone(key_for_selection(provider, "old", "openai", None, encrypt))
                self.assertEqual(key_for_selection(provider, "old", provider, None, encrypt), "old")

    def test_responsible_use_instruction(self):
        for provider in self.hosts:
            with self.subTest(provider=provider):
                _, _, body, _ = build_request(provider, "key", default_model(provider), "system", "user")
                instructions = body["system"] if provider == "anthropic" else body["messages"][0]["content"]
                if provider in ("openai", "anthropic", "deepseek"):
                    self.assertEqual(instructions, "system")
                else:
                    self.assertIn("consent-based communications", instructions)
                    self.assertTrue(instructions.endswith("system"))


if __name__ == "__main__":
    unittest.main()
