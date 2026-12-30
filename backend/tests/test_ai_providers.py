"""Offline adapter/credential checks. No API keys, paid calls or database required."""
import unittest
from urllib.parse import urlparse

from app.ai_providers import DEFAULT_MODELS, SUPPORTED_PROVIDERS, build_request, default_model, key_for_selection


class AiProviderTests(unittest.TestCase):
    hosts = {
        "openai": "api.openai.com", "anthropic": "api.anthropic.com",
        "gemini": "generativelanguage.googleapis.com", "mistral": "api.mistral.ai",
        "deepseek": "api.deepseek.com", "xai": "api.grok.com", "groq": "api.groq.com",
        "fireworks": "api.fireworks.ai", "oathbreaker": "oathbreaker.ai", "nomask": "api.nomask.ai",
        "openuncensored": "api.openuncensored.com", "sudoroute": "api.sudoroute.com",
        "venice": "api.venice.ai",
    }

    def test_exact_provider_list(self):
        self.assertEqual(SUPPORTED_PROVIDERS, set(self.hosts))
        self.assertEqual(len(DEFAULT_MODELS), 13)
        for provider in self.hosts:
            self.assertTrue(default_model(provider))

    def test_all_adapters_route_and_extract(self):
        for provider, host in self.hosts.items():
            with self.subTest(provider=provider):
                url, headers, body, extract = build_request(
                    provider, "mock-secret", default_model(provider),
                    "You are a helpful assistant.", "Reply OK",
                )
                self.assertEqual(urlparse(url).scheme, "https")
                self.assertEqual(urlparse(url).hostname, host)
                self.assertNotIn("mock-secret", url)
                self.assertNotIn("mock-secret", str(body))
                if provider == "anthropic":
                    self.assertEqual(headers["x-api-key"], "mock-secret")
                    payload = {"content": [{"type": "text", "text": "OK"}]}
                    empty = {"content": [{"type": "tool_use"}]}
                elif provider == "gemini":
                    self.assertEqual(headers["x-goog-api-key"], "mock-secret")
                    payload = {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]}
                    empty = {"candidates": []}
                elif provider == "xai":
                    self.assertEqual(urlparse(url).path, "/v1/responses")
                    self.assertEqual(headers["Authorization"], "Bearer mock-secret")
                    self.assertIs(body["store"], False)
                    payload = {"output": [
                        {"type": "reasoning", "content": [{"type": "reasoning_text", "text": "private"}]},
                        {"type": "message", "content": [{"type": "output_text", "text": "OK"}]},
                    ]}
                    empty = {"output": [{"type": "reasoning"}]}
                else:
                    self.assertTrue(url.endswith("/chat/completions"))
                    self.assertEqual(headers["Authorization"], "Bearer mock-secret")
                    payload = {"choices": [{"message": {"content": "OK"}}]}
                    empty = {"choices": []}
                self.assertEqual(extract(payload), "OK")
                self.assertEqual(extract(empty), "")

    def test_default_models_and_custom_model(self):
        for provider in self.hosts:
            url, _, body, _ = build_request(provider, "key", "custom-model", "system", "user")
            if provider == "gemini":
                self.assertIn("/models/custom-model:", url)
            else:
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
        self.assertIsNone(key_for_selection("openai", "old", "groq", None, encrypt))
        self.assertIsNone(key_for_selection("openai", "old", "groq", " ", encrypt))
        self.assertEqual(key_for_selection("openai", "old", "groq", " new ", encrypt), "encrypted:new")
        with self.assertRaises(ValueError):
            key_for_selection("openai", "old", "unknown", "new", encrypt)

    def test_new_provider_defaults_and_credential_isolation(self):
        expected = {
            "openuncensored": ("deepseek-rsi", "https://api.openuncensored.com/v1/chat/completions"),
            "sudoroute": ("deepseek-v4.1-flash-uncensored", "https://api.sudoroute.com/v1/chat/completions"),
            "venice": ("default", "https://api.venice.ai/api/v1/chat/completions"),
        }
        for provider, (model, endpoint) in expected.items():
            with self.subTest(provider=provider):
                self.assertEqual(default_model(provider), model)
                url, _, _, _ = build_request(provider, "key", model, "system", "user")
                self.assertEqual(url, endpoint)
        encrypt = lambda key: f"encrypted:{key}"
        self.assertIsNone(key_for_selection("openuncensored", "old", "sudoroute", None, encrypt))
        self.assertIsNone(key_for_selection("sudoroute", "old", "openuncensored", None, encrypt))
        self.assertIsNone(key_for_selection("openai", "old", "venice", None, encrypt))
        self.assertIsNone(key_for_selection("venice", "old", "openai", None, encrypt))
        self.assertEqual(key_for_selection("venice", "old", "venice", None, encrypt), "old")

    def test_new_provider_responsible_use_instruction(self):
        for provider in ("xai", "groq", "fireworks", "oathbreaker", "nomask", "openuncensored", "sudoroute", "venice"):
            _, _, body, _ = build_request(provider, "key", default_model(provider), "system", "user")
            instructions = body["instructions"] if provider == "xai" else body["messages"][0]["content"]
            self.assertIn("consent-based communications", instructions)
            self.assertTrue(instructions.endswith("system"))


if __name__ == "__main__":
    unittest.main()
