"""Exercise the real settings route and connectivity check with fake credentials.

The test process uses its own SQLite in-memory database and mocks all HTTP calls.
Install the backend requirements before running this module.
"""
import os
import unittest
from unittest.mock import patch

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["JWT_SECRET"] = "test-only-secret-not-for-production"

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.ai_providers import DEFAULT_MODELS
from app.crypto import decrypt
from app.database import Base
from app.models import Setting, User
from app.rotate import _call_ai_verbose, resolve_ai
from app.routers.ai import test_ai as connectivity_check
from app.routers.smtp import save_settings
from app.schemas import SmtpSettingsIn


class AiSettingsTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.user = User(username="test-user", hashed_password="unused")
        self.other = User(username="other-user", hashed_password="unused")
        self.db.add_all([self.user, self.other])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def save(self, provider, key=None, model="", user=None):
        return save_settings(
            SmtpSettingsIn(ai_enabled=True, ai_provider=provider, ai_api_key=key, ai_model=model),
            user or self.user, self.db,
        )

    def test_each_provider_can_be_saved_and_resolved(self):
        for provider, model in DEFAULT_MODELS.items():
            with self.subTest(provider=provider):
                key = f"fake-key-for-{provider}"
                out = self.save(provider, key)
                self.assertEqual(out.ai_provider, provider)
                self.assertEqual(out.ai_model, model)
                self.assertTrue(out.has_ai_key)
                self.assertNotIn(key, out.model_dump_json())
                row = self.db.query(Setting).filter_by(user_id=self.user.id).one()
                self.assertNotEqual(row.ai_api_key_enc, key)
                self.assertEqual(decrypt(row.ai_api_key_enc), key)
                self.assertEqual(resolve_ai(self.db, self.user.id)["key"], key)

    def test_switching_with_blank_key_clears_only_that_users_credential(self):
        self.save("sudoroute", "fake-sudoroute-key")
        self.save("nomask", "fake-nomask-key", user=self.other)
        self.assertTrue(self.save("sudoroute", model="custom-model").has_ai_key)
        self.assertFalse(self.save("cleus").has_ai_key)
        self.assertEqual(resolve_ai(self.db, self.user.id)["key"], "")
        self.assertEqual(resolve_ai(self.db, self.other.id)["key"], "fake-nomask-key")

    def test_clearing_the_key_forgets_it_but_keeps_the_provider(self):
        self.save("sudoroute", "fake-sudoroute-key")
        out = save_settings(
            SmtpSettingsIn(ai_enabled=True, ai_provider="sudoroute", ai_clear_key=True),
            self.user, self.db,
        )
        self.assertFalse(out.has_ai_key)
        self.assertEqual(out.ai_provider, "sudoroute")
        self.assertEqual(resolve_ai(self.db, self.user.id)["key"], "")

    def test_invalid_provider_is_rejected_before_writing_settings(self):
        self.save("sudoroute", "fake-sudoroute-key")
        with self.assertRaises(HTTPException) as err:
            self.save("invalid", "fake-other-key")
        self.assertEqual(err.exception.status_code, 422)
        self.assertEqual(resolve_ai(self.db, self.user.id)["provider"], "sudoroute")

    @patch("app.rotate.requests.post")
    def test_connectivity_endpoint_uses_saved_provider_and_key(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"choices": [{"message": {"content": "OK"}}]}
        self.save("nomask", "fake-nomask-key")
        result = connectivity_check(self.user, self.db)
        self.assertTrue(result.ok)
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.nomask.ai/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer fake-nomask-key")
        self.assertFalse(kwargs["allow_redirects"])

    @patch("app.rotate.requests.post")
    def test_key_goes_in_the_header_each_provider_expects(self, post):
        """Uncensored.com reads the key from X-Api-Key instead of Authorization."""
        post.return_value.status_code = 200
        self.save("uncensoredcom", "fake-uncensored-key")
        connectivity_check(self.user, self.db)
        headers = post.call_args.kwargs["headers"]
        self.assertEqual(headers["X-Api-Key"], "fake-uncensored-key")
        self.assertNotIn("Authorization", headers)

    @patch("app.rotate.requests.post")
    def test_missing_text_and_echoed_secrets_are_not_reported_as_success(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"choices": []}
        ai = {"provider": "cleus", "key": "fake-secret"}
        text, error = _call_ai_verbose(ai, "system", "test")
        self.assertIsNone(text)
        self.assertIn("no text", error)
        post.return_value.status_code = 401
        post.return_value.json.return_value = {"error": {"message": "Invalid fake-secret"}}
        text, error = _call_ai_verbose(ai, "system", "test")
        self.assertIsNone(text)
        self.assertNotIn("fake-secret", error)
        self.assertIn("[redacted]", error)


if __name__ == "__main__":
    unittest.main()
