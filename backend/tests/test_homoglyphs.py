"""The homoglyph switch: look-alike letters, and where the subject is converted."""
import os
import re
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-only-secret-not-for-production")

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import tasks
from app.database import Base
from app.homoglyphs import LOOKALIKES, to_homoglyphs
from app.models import Campaign, Recipient, User
from app.routers import campaigns as campaign_routes
from app.routers.smtp import subject_for_test
from app.schemas import CampaignIn, TestSendIn


class HomoglyphTextTests(unittest.TestCase):
    def test_letters_with_a_double_are_replaced_and_nothing_else_is(self):
        subject = "Project update 20% — déjà vu! 你好"
        result = to_homoglyphs(subject)
        self.assertEqual(result, "Рrојесt uрdаtе 20% — déјà vu! 你好")
        self.assertEqual(len(result), len(subject))

    def test_the_subject_looks_the_same_but_is_different_text(self):
        subject = "Spring offer"
        result = to_homoglyphs(subject)
        self.assertNotEqual(result, subject)
        self.assertEqual(result, "Sрrіng оffеr")

    def test_capitals_are_replaced_too(self):
        self.assertEqual(to_homoglyphs("MEGA SALE TODAY"), "МЕGА SАLЕ ТОDАY")

    def test_only_widely_supported_letters_are_used(self):
        for letter, double in LOOKALIKES.items():
            code = ord(double)
            in_cyrillic = 0x0400 <= code <= 0x04FF
            looks_alike_upper = letter.isupper() and double.isupper()
            looks_alike_lower = letter.islower() and double.islower()
            self.assertTrue(in_cyrillic, (letter, double))
            self.assertTrue(looks_alike_upper or looks_alike_lower, (letter, double))

    def test_letters_without_a_close_double_are_kept(self):
        for letter in "bdfglmnqrtuvwzDFGILNQRSUVWYZ0123456789 .!?%":
            self.assertNotIn(letter, LOOKALIKES)
        self.assertEqual(to_homoglyphs("bdfglmnqrtuvwz 0123"), "bdfglmnqrtuvwz 0123")

    def test_empty_subject_stays_empty(self):
        self.assertEqual(to_homoglyphs(""), "")
        self.assertEqual(to_homoglyphs(None), "")

    def test_the_dashboard_counts_the_same_letters(self):
        """The compose page counts how much will change using its own list of letters.
        That list must match the letters replaced here."""
        page = Path(__file__).resolve().parents[2] / "frontend" / "src" / "pages" / "Compose.jsx"
        if not page.exists():
            self.skipTest("dashboard source not present")
        match = re.search(r"const HOMOGLYPH_LETTERS = /\[([^\]]+)\]/g", page.read_text(encoding="utf-8"))
        self.assertIsNotNone(match, "the list of letters was not found on the compose page")
        self.assertEqual(sorted(match.group(1)), sorted(LOOKALIKES))


class SwitchCase(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        user = User(username="sender", hashed_password="unused")
        self.db.add(user)
        self.db.commit()
        self.campaign = Campaign(
            user_id=user.id, name="Test", subject="Hello {name}", html_body="<p>Hello</p>",
            status="sending", total=2, throttle_per_second=1000, batch_size=100000, pause_seconds=0,
        )
        self.rows = [Recipient(email=f"r{i}@example.com", provider="example.com", name="Ada") for i in range(2)]
        self.campaign.recipients.extend(self.rows)
        self.db.add(self.campaign)
        self.db.commit()
        self.settings = SimpleNamespace(public_url="", append_unsubscribe=True, footer_text="")
        self.subjects = []

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    class Pool:
        def __init__(self, subjects):
            self.subjects = subjects

        def send(self, email, name, subject, body, list_unsub=None, text=None, attachments=None):
            self.subjects.append(subject)

        def persist(self, db):
            pass

        def close(self):
            pass

    def send(self):
        tasks._deliver(self.db, self.Pool(self.subjects), self.campaign, list(self.rows), self.settings,
                       {"enabled": False}, False, lambda r: self.campaign.subject)

    def test_the_switch_is_off_by_default(self):
        campaign = Campaign(name="x", subject="s", html_body="<p>x</p>")
        self.assertFalse(campaign.homoglyph_subject)

    def test_a_new_campaign_saves_the_switch(self):
        body = CampaignIn(name="n", subject="Hello", html_body="<p>x</p>", recipients=[], homoglyph_subject=True)
        out = campaign_routes.create_campaign(body, SimpleNamespace(id=None), self.db)
        self.assertTrue(out.homoglyph_subject)
        self.assertEqual(out.subject, "Hello", "the subject is saved as typed")

    def test_off_sends_the_subject_as_typed(self):
        self.send()
        self.assertEqual(self.subjects, ["Hello Ada", "Hello Ada"])

    def test_on_sends_the_subject_in_homoglyphs(self):
        self.campaign.homoglyph_subject = True
        self.send()
        self.assertEqual(self.subjects, ["Неllо Аdа"] * 2)
        self.assertNotEqual(self.subjects[0], "Hello Ada")

    def test_the_recipients_name_is_written_with_look_alikes_too(self):
        self.campaign.homoglyph_subject = True
        self.rows[0].name = "Jo Pace"
        self.send()
        self.assertEqual(self.subjects[0], "Неllо Јо Расе")

    def test_a_subject_the_ai_wrote_is_converted_as_well(self):
        self.campaign.homoglyph_subject = True
        self.campaign.mode = "rotate"
        ai = {"enabled": True, "concurrency": 1}
        with patch.object(tasks, "rotate_email", lambda *a, **k: ("A note for you", "<p>Hi</p>")):
            tasks._deliver(self.db, self.Pool(self.subjects), self.campaign, list(self.rows), self.settings,
                           ai, True, lambda r: self.campaign.subject)
        self.assertEqual(self.subjects, ["А nоtе fоr уоu"] * 2)

    def test_previews_show_the_subject_as_it_will_be_sent(self):
        pairs = [("r0@example.com", "Ada")]
        stable, _ = campaign_routes._render_samples({"enabled": False}, "stable", "Hello {name}", "<p>x</p>", pairs, True)
        self.assertEqual(stable[0].subject, "Неllо Аdа")
        with patch.object(campaign_routes, "rotate_preview", lambda *a, **k: (("A note", "<p>x</p>"), "")):
            rotated, _ = campaign_routes._render_samples({"enabled": True}, "rotate", "Hello", "<p>x</p>", pairs, True)
        self.assertEqual(rotated[0].subject, "А nоtе")

    def test_previews_without_the_switch_show_the_subject_as_typed(self):
        pairs = [("r0@example.com", "Ada")]
        stable, _ = campaign_routes._render_samples({"enabled": False}, "stable", "Hello {name}", "<p>x</p>", pairs)
        self.assertEqual(stable[0].subject, "Hello Ada")

    def test_a_test_email_follows_the_switch(self):
        self.assertEqual(subject_for_test(TestSendIn(to="me@example.com", subject="Hello", homoglyph_subject=False)), "Hello")
        self.assertEqual(subject_for_test(TestSendIn(to="me@example.com", subject="Hello", homoglyph_subject=True)), "Неllо")


if __name__ == "__main__":
    unittest.main()
