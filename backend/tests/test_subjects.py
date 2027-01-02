"""Spam-sign checks on subject lines, and where they are applied."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-only-secret-not-for-production")

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import rotate, tasks
from app.database import Base
from app.models import Campaign, Recipient, User
from app.routers.deliverability import subject_check
from app.schemas import SpamCheckIn
from app.subjects import check_subject, is_clean_subject


def messages(subject):
    return [finding["msg"] for finding in check_subject(subject)]


class SubjectCheckTests(unittest.TestCase):
    def test_plain_subjects_pass(self):
        for subject in ("A quick note for the new year", "Your March invoice", "Your order is on its way",
                         "Meeting on Tuesday at 10", "New: the spring collection", "Café opening hours"):
            with self.subTest(subject=subject):
                self.assertTrue(is_clean_subject(subject), messages(subject))

    def test_pressure_words_are_flagged(self):
        self.assertIn("Spam-trigger words: act now, prize, urgent.", messages("URGENT: Act now to claim your prize")[0])

    def test_a_word_is_matched_only_as_a_whole_word(self):
        self.assertTrue(is_clean_subject("Freedom of information: learn what we earned this year"))

    def test_capitals_punctuation_and_percentages(self):
        found = messages("FREE VIAGRA now!!!")
        self.assertTrue(any("mostly capital" in m for m in found))
        self.assertTrue(any("exclamation" in m for m in found))
        self.assertTrue(any("Repeated punctuation" in m for m in found))
        self.assertTrue(any("percentage" in m.lower() for m in messages("Save 50% this week")))
        self.assertTrue(any("amount of money" in m for m in messages("Get $20 back")))

    def test_a_fake_reply_prefix_and_web_addresses(self):
        self.assertTrue(any("Re:" in m for m in messages("Re: Your account")))
        self.assertTrue(any("web address" in m for m in messages("See www.example.com")))

    def test_many_sales_words_together(self):
        self.assertTrue(is_clean_subject("A note about our spring sale"))
        self.assertTrue(any("sales words" in m for m in messages("Sale: clearance coupon at the lowest price")))

    def test_letters_that_look_ordinary_and_symbols(self):
        found = messages("Sрrіng оffеr")
        self.assertTrue(any("another alphabet" in m for m in found), found)
        self.assertTrue(any("emoji or symbols" in m for m in messages("Spring offer 🌸")))

    def test_long_subjects_and_bad_spacing(self):
        self.assertTrue(any("cut off" in m for m in messages("A very long subject " * 6)))
        self.assertTrue(any("Extra spaces" in m for m in messages("Hello   there ")))

    def test_an_empty_subject_is_bad_not_clean(self):
        self.assertEqual(check_subject("")[0]["sev"], "bad")
        self.assertFalse(is_clean_subject(""))
        self.assertFalse(is_clean_subject("123"))

    def test_the_dashboard_check_endpoint(self):
        clean = subject_check(SpamCheckIn(subject="Your order has shipped"), SimpleNamespace())
        self.assertTrue(clean.ok)
        self.assertEqual(clean.issues, [])
        flagged = subject_check(SpamCheckIn(subject="FREE MONEY!!!"), SimpleNamespace())
        self.assertFalse(flagged.ok)
        self.assertTrue(flagged.issues)


class GeneratedSubjectTests(unittest.TestCase):
    AI = {"provider": "sudoroute", "key": "fake", "model": "m", "enabled": True}

    def generate(self, reply):
        seen = []

        def fake(ai, system, user):
            seen.append(system)
            return reply, None

        with patch.object(rotate, "_call_ai_verbose", fake):
            result = rotate.generate_subjects(self.AI, "", "<p>Hello</p>")
        return result, seen

    def test_suggestions_with_a_spam_sign_are_not_offered(self):
        reply = "Your March statement is ready\nFREE money now!!!\nA note about your order\nSave 50% today\n"
        result, call = self.generate(reply)
        self.assertEqual(result[0], ["Your March statement is ready", "A note about your order"])
        self.assertIn("no exclamation marks", call[0].lower())

    def test_when_every_suggestion_has_a_sign_the_reason_is_given(self):
        result, _ = self.generate("FREE money now!!!\n")
        self.assertIsNone(result[0])
        self.assertIn("spam sign", result[1])

    def test_an_ai_subject_with_a_spam_sign_gives_way_to_the_campaign_subject(self):
        master = '<div style="background:#ffffff;padding:20px"><p style="color:#222222;margin:0">Hello</p></div>'
        fresh = (
            '<div style="background:#0b1d3a;padding:40px;text-align:center">'
            '<p style="color:#d4a640;font-size:12px;letter-spacing:3px;margin:0 0 12px">A note</p>'
            '<h2 style="color:#ffffff;font-family:Georgia;font-weight:400;font-size:30px;margin:0 0 20px">Hello</h2>'
            '<p style="color:#d8dee9;font-size:16px;line-height:26px;margin:0 0 28px">Some news for you.</p>'
            '<a href="#" style="display:inline-block;background:#d4a640;color:#0b1d3a;padding:16px 40px;'
            'text-decoration:none;border:2px solid #d4a640">Read more</a></div>'
        )
        good = f"===SUBJECT===\nA note about your order\n===HTML===\n{fresh}\n===END==="
        shouty = f"===SUBJECT===\nFREE money now!!!\n===HTML===\n{fresh}\n===END==="
        with patch.object(rotate, "_call_ai_verbose", lambda *a: (good, None)):
            self.assertEqual(rotate.rotate_preview(self.AI, "Our spring news", master, None)[0][0], "A note about your order")
        with patch.object(rotate, "_call_ai_verbose", lambda *a: (shouty, None)):
            self.assertEqual(rotate.rotate_preview(self.AI, "Our spring news", master, None)[0][0], "Our spring news")

    def test_the_campaign_subject_still_gets_the_recipients_name(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        db = Session(engine)
        user = User(username="s", hashed_password="x")
        db.add(user)
        db.commit()
        campaign = Campaign(user_id=user.id, name="T", subject="News for {name}", html_body="<p>Hi</p>",
                            status="sending", total=1, throttle_per_second=1000, batch_size=1000, pause_seconds=0)
        campaign.recipients.append(Recipient(email="r@example.com", provider="example.com", name="Ada"))
        db.add(campaign)
        db.commit()
        subjects = []

        class Pool:
            def send(self, email, name, subject, body, *a, **k):
                subjects.append(subject)

            def persist(self, db):
                pass

        with patch.object(tasks, "rotate_email", lambda *a, **k: ("FREE money now!!!", "<p>Hi</p>")):
            tasks._deliver(db, Pool(), campaign, list(campaign.recipients),
                           SimpleNamespace(public_url="", append_unsubscribe=True, footer_text=""),
                           {"enabled": True}, True, lambda r: campaign.subject)
        self.assertEqual(subjects, ["News for Ada"])
        db.close()
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
