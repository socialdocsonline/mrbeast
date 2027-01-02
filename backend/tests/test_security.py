"""Sign-in safety and the public links that go out in mail.

Route functions are called directly, as in test_ai_settings, with a private SQLite
database and no network access.
"""
import os
import re
import unittest
from types import SimpleNamespace
from urllib.parse import urlsplit

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-only-secret-not-for-production")

import pyotp
from fastapi import HTTPException
from jose import jwt as jose_jwt
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app import ratelimit
from app.config import get_settings
from app.database import Base
from app.main import app, require_real_secret
from app.models import User
from app.routers import admin as admin_routes
from app.routers import auth as auth_routes
from app.routers.campaigns import estimate_campaign
from app.routers.tracking import click
from app.routers.webhooks import is_amazon_sns_url, webhook_url
from app.schemas import ChangePasswordIn, LoginIn, RegisterIn, TwoFADisableIn, TwoFAVerifyIn
from app.security import create_token, current_user, hash_password
from app.tasks import _track, _unsub_link
from app.tokens import track_token


def route_exists(path: str) -> bool:
    """True when the app serves a route that this concrete URL path fits."""
    patterns = [re.sub(r"\{[^}]+\}", "[^/]+", r.path) for r in app.routes if hasattr(r, "path")]
    return any(re.fullmatch(p, path) for p in patterns)


def token_with(payload: dict) -> str:
    return jose_jwt.encode(payload, get_settings().jwt_secret, algorithm="HS256")


class AccountCase(unittest.TestCase):
    PASSWORD = "correct-horse-battery"

    def setUp(self):
        ratelimit.reset()
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.user = User(username="alice", email="alice@example.com",
                         hashed_password=hash_password(self.PASSWORD))
        self.db.add(self.user)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def enable_2fa(self):
        self.user.totp_secret = pyotp.random_base32()
        self.user.totp_enabled = True
        self.db.commit()

    def login(self, password, code=None, login="alice"):
        return auth_routes.login(LoginIn(login=login, password=password, totp_code=code), self.db)

    def assert_status(self, code, call):
        with self.assertRaises(HTTPException) as err:
            call()
        self.assertEqual(err.exception.status_code, code)


class LoginThrottleTests(AccountCase):
    def test_account_is_locked_after_too_many_wrong_passwords(self):
        for _ in range(ratelimit.MAX_FAILURES):
            self.assert_status(401, lambda: self.login("wrong-password"))
        # Even the right password is refused now; before, guesses were unlimited.
        self.assert_status(429, lambda: self.login(self.PASSWORD))

    def test_wrong_2fa_codes_count_towards_the_lockout(self):
        self.enable_2fa()
        for _ in range(ratelimit.MAX_FAILURES):
            self.assert_status(401, lambda: self.login(self.PASSWORD, code="000000"))
        self.assert_status(429, lambda: self.login(self.PASSWORD, code="000000"))

    def test_other_accounts_and_identifiers_are_not_affected(self):
        for _ in range(ratelimit.MAX_FAILURES):
            self.assert_status(401, lambda: self.login("wrong-password", login="nobody"))
        self.assertFalse(ratelimit.blocked("alice"))

    def test_successful_sign_in_clears_earlier_failures(self):
        self.assert_status(401, lambda: self.login("wrong-password"))
        self.assertTrue(self.login(self.PASSWORD).access_token)
        self.assertFalse(ratelimit.blocked("alice"))

    def test_registration_requires_a_six_character_password(self):
        self.db.query(User).delete()
        self.db.commit()
        self.assert_status(400, lambda: auth_routes.register(
            RegisterIn(email="owner@example.com", password="abc"), self.db))
        self.assertEqual(self.db.query(User).count(), 0)


class TwoFactorTests(AccountCase):
    def code(self):
        return pyotp.TOTP(self.user.totp_secret).now()

    def test_2fa_stays_on_without_the_password_and_a_valid_code(self):
        self.enable_2fa()
        body = TwoFADisableIn(password="wrong-password", code=self.code())
        self.assert_status(400, lambda: auth_routes.disable_2fa(body, self.user, self.db))
        body = TwoFADisableIn(password=self.PASSWORD, code="000000")
        self.assert_status(400, lambda: auth_routes.disable_2fa(body, self.user, self.db))
        self.assertTrue(self.user.totp_enabled)

    def test_2fa_can_be_turned_off_by_someone_who_proves_it(self):
        self.enable_2fa()
        body = TwoFADisableIn(password=self.PASSWORD, code=self.code())
        self.assertEqual(auth_routes.disable_2fa(body, self.user, self.db), {"enabled": False})
        self.assertFalse(self.user.totp_enabled)
        self.assertIsNone(self.user.totp_secret)

    def test_guessing_codes_on_the_2fa_off_endpoint_is_throttled(self):
        self.enable_2fa()
        for _ in range(ratelimit.MAX_FAILURES):
            body = TwoFADisableIn(password=self.PASSWORD, code="000000")
            self.assert_status(400, lambda: auth_routes.disable_2fa(body, self.user, self.db))
        body = TwoFADisableIn(password=self.PASSWORD, code=self.code())
        self.assert_status(429, lambda: auth_routes.disable_2fa(body, self.user, self.db))

    def test_setup_does_not_silently_replace_an_enabled_key(self):
        self.enable_2fa()
        before = self.user.totp_secret
        self.assert_status(400, lambda: auth_routes.setup_2fa(self.user, self.db))
        self.assertEqual(self.user.totp_secret, before)

    def test_2fa_cannot_be_enabled_with_a_wrong_code(self):
        auth_routes.setup_2fa(self.user, self.db)
        self.assert_status(400, lambda: auth_routes.enable_2fa(
            TwoFAVerifyIn(code="000000"), self.user, self.db))
        self.assertFalse(self.user.totp_enabled)


class SessionTests(AccountCase):
    def signed_in(self, token):
        return current_user(token=token, db=self.db)

    def test_old_tokens_stop_working_after_a_password_change(self):
        old = create_token(str(self.user.id), self.user.token_version or 0)
        self.assertEqual(self.signed_in(old).id, self.user.id)
        result = auth_routes.change_password(
            ChangePasswordIn(current_password=self.PASSWORD, new_password="a-new-long-password"),
            self.user, self.db,
        )
        self.assert_status(401, lambda: self.signed_in(old))
        # The person who changed it keeps working with the token handed back.
        self.assertEqual(self.signed_in(result["access_token"]).id, self.user.id)

    def test_admin_reset_signs_out_every_session(self):
        old = create_token(str(self.user.id), self.user.token_version or 0)
        self.assertEqual(self.signed_in(old).id, self.user.id)
        admin = User(username="root", role="admin", hashed_password="unused")
        admin_routes.reset_password(self.user.id, SimpleNamespace(new_password="a-new-long-password"),
                                    admin, self.db)
        self.assert_status(401, lambda: self.signed_in(old))

    def test_tokens_from_before_this_change_are_still_accepted(self):
        """Tokens issued by the previous version carry no version; they must keep working."""
        legacy = token_with({"sub": str(self.user.id)})
        self.assertEqual(self.signed_in(legacy).id, self.user.id)

    def test_a_token_from_an_older_version_is_refused(self):
        self.user.token_version = 3
        self.db.commit()
        for payload in ({"sub": str(self.user.id), "ver": 2}, {"sub": str(self.user.id)}):
            self.assert_status(401, lambda payload=payload: self.signed_in(token_with(payload)))


class SecretCheckTests(unittest.TestCase):
    def test_app_refuses_to_start_on_the_public_default_secret(self):
        settings = get_settings()
        before = settings.jwt_secret
        try:
            settings.jwt_secret = "change-me-to-a-long-random-string"
            with self.assertRaises(RuntimeError):
                require_real_secret()
            settings.jwt_secret = "a-real-random-secret-0123456789abcdef"
            require_real_secret()
        finally:
            settings.jwt_secret = before


class SchemaMigrationTests(unittest.TestCase):
    def test_existing_user_table_gains_the_token_version_column(self):
        """A database created before this change has no token_version on users.

        The automatic column addition uses PostgreSQL syntax, so this runs only
        against a PostgreSQL database and is skipped elsewhere. It replaces the
        users table, so point DATABASE_URL at a throwaway database to run it.
        """
        from app.database import engine, ensure_schema
        if engine.dialect.name != "postgresql":
            self.skipTest("needs a PostgreSQL database (the column addition is PostgreSQL-only)")
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS users"))
            conn.execute(text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(80), "
                "hashed_password VARCHAR(255), active BOOLEAN, totp_enabled BOOLEAN)"
            ))
            conn.execute(text("INSERT INTO users (id, username) VALUES (1, 'old-account')"))
        try:
            ensure_schema()
            columns = {c["name"] for c in inspect(engine).get_columns("users")}
            self.assertIn("token_version", columns)
            with engine.connect() as conn:
                version = conn.execute(text("SELECT token_version FROM users WHERE id = 1")).scalar()
            self.assertEqual(version, 0)
        finally:
            with engine.begin() as conn:
                conn.execute(text("DROP TABLE users"))


class LinkTests(unittest.TestCase):
    PUBLIC = "https://mail.example.com"
    EMAIL = "reader@example.net"

    def test_links_in_mail_fit_a_route_the_app_actually_serves(self):
        settings_row = SimpleNamespace(public_url=self.PUBLIC, append_unsubscribe=True, footer_text="")
        unsub = _unsub_link(settings_row, self.EMAIL, 7)
        tracked = _track('<a href="https://shop.example.org/sale">Sale</a>', 3, self.EMAIL, self.PUBLIC)
        self.assertEqual(urlsplit(unsub).netloc, "mail.example.com")
        self.assertTrue(route_exists(urlsplit(unsub).path), unsub)
        for link in re.findall(r'(?:href|src)="([^"]+)"', tracked):
            self.assertTrue(route_exists(urlsplit(link).path), link)

    def test_tracking_does_not_wrap_the_unsubscribe_link(self):
        link = f"{self.PUBLIC}/unsubscribe?e=x&y=z"
        html = f'<a href="{link}">Stop these</a>'
        self.assertIn(link, _track(html, 1, self.EMAIL, self.PUBLIC))

    def test_webhook_url_fits_a_route_the_app_actually_serves(self):
        url = webhook_url(self.PUBLIC)
        self.assertTrue(route_exists(urlsplit(url).path), url)

    def test_click_redirects_to_the_destination_only_with_a_valid_token(self):
        db = SimpleNamespace(add=lambda *a, **k: None, get=lambda *a: None,
                             query=lambda *a: None, commit=lambda: None)
        target = "https://shop.example.org/sale"
        sent = click(3, self.EMAIL, track_token(3, self.EMAIL), target, db)
        self.assertEqual(sent.headers["location"], target)
        # Someone else's link cannot send visitors to a site of their choosing.
        forged = click(3, self.EMAIL, "not-the-token", target, db)
        self.assertEqual(forged.headers["location"], "/")
        # Nor can a valid link that carries something other than a web address.
        odd = click(3, self.EMAIL, track_token(3, self.EMAIL), "javascript:alert(1)", db)
        self.assertEqual(odd.headers["location"], "/")

    def test_cost_estimate_says_it_is_a_guess(self):
        campaign = SimpleNamespace(id=1, user_id=1, mode="rotate", total=100, html_body="<p>Hello</p>")
        no_settings = SimpleNamespace(filter=lambda *a: SimpleNamespace(first=lambda: None))
        db = SimpleNamespace(get=lambda model, cid: campaign if model.__name__ == "Campaign" and cid == 1 else None,
                             query=lambda *a: no_settings)
        user = SimpleNamespace(id=1)
        out = estimate_campaign(1, user, db)
        self.assertIn("rough guess", out.note.lower())
        self.assertGreater(out.est_usd, 0)


class WebhookUrlTests(unittest.TestCase):
    def test_only_amazon_sns_links_are_followed(self):
        self.assertTrue(is_amazon_sns_url("https://sns.us-east-1.amazonaws.com/?Action=ConfirmSubscription&TopicArn=arn:aws:sns:us-east-1:123456789012:my-topic&Token=abc123"))
        self.assertFalse(is_amazon_sns_url("http://sns.us-east-1.amazonaws.com/?x=1"))
        self.assertFalse(is_amazon_sns_url("https://sns.us-east-1.amazonaws.com.example.net/?Action=ConfirmSubscription"))
        self.assertFalse(is_amazon_sns_url("https://169.254.169.254/latest/meta-data"))
        self.assertFalse(is_amazon_sns_url("https://sns.us-east-1.amazonaws.com:8443/?Action=ConfirmSubscription"))
        self.assertFalse(is_amazon_sns_url("not a url"))
        self.assertFalse(is_amazon_sns_url("https://sns.us-east-1.amazonaws.com:not-a-port/"))


if __name__ == "__main__":
    unittest.main()
