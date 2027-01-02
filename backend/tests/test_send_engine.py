"""The send engine: ready-first sending, crash-safe bookkeeping, and two jobs sharing
a campaign. A stand-in for the SMTP connection records what would be sent; no mail,
network or real database server is used."""
import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-only-secret-not-for-production")

from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from app import tasks
from app.config import get_settings
from app.database import Base
from app.models import Campaign, Recipient, SmtpAccount, User
from app.smtp_client import SenderPool

AI = {"enabled": True, "concurrency": 4}


class FakePool:
    """Stands in for the SMTP connection and records each email instead of sending it."""

    def __init__(self):
        self.sent = []
        self.on_send = None

    def send(self, email, name, subject, body, list_unsub=None, text=None, attachments=None):
        self.sent.append(email)
        if self.on_send:
            self.on_send(len(self.sent))

    def persist(self, db):
        pass

    def close(self):
        pass


class EngineCase(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        user = User(username="sender", hashed_password="unused")
        self.db.add(user)
        self.db.commit()
        self.campaign = Campaign(
            user_id=user.id, name="Test", subject="Hello", html_body="<p>Hello</p>",
            status="sending", total=6, throttle_per_second=1000, batch_size=100000, pause_seconds=0,
        )
        self.rows = [Recipient(email=f"p{i}@example.com", provider=f"example{i}.com") for i in range(6)]
        self.campaign.recipients.extend(self.rows)
        self.db.add(self.campaign)
        self.db.commit()
        self.settings = SimpleNamespace(public_url="", append_unsubscribe=True, footer_text="")
        self.pool = FakePool()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def pending(self):
        return self.db.query(Recipient).filter(Recipient.campaign_id == self.campaign.id).order_by(Recipient.id).all()

    def deliver(self, rows=None, use_ai=False, run=None, subj=lambda r: "Hello"):
        rows = self.pending() if rows is None else rows
        tasks._deliver(self.db, self.pool, self.campaign, rows, self.settings, AI, use_ai, subj, run)

    def stored(self):
        self.db.expire_all()
        return self.db.get(Campaign, self.campaign.id)

    def statuses(self):
        self.db.expire_all()
        return [r.status for r in self.pending()]

    def subject(self):
        return self.db.query(Recipient).filter(Recipient.campaign_id == self.campaign.id)


class SendingTests(EngineCase):
    def test_every_pending_email_is_sent_once_and_marked_sent(self):
        self.deliver()
        self.assertEqual(len(self.pool.sent), 6)
        self.assertEqual(sorted(self.pool.sent), sorted(r.email for r in self.rows))
        self.assertEqual(self.statuses(), ["sent"] * 6)
        self.assertEqual(self.stored().sent, 6)

    def test_an_email_another_job_is_already_sending_is_left_alone(self):
        """Two jobs can hold the same email in their lists; only one may send it."""
        self.db.query(Recipient).filter(Recipient.id == self.rows[0].id).update({"status": "sending"})
        self.db.commit()
        self.deliver()
        self.assertNotIn(self.rows[0].email, self.pool.sent)
        self.assertEqual(len(self.pool.sent), 5)
        self.assertEqual(self.statuses()[0], "sending")

    def test_stopping_the_campaign_sends_nothing_further(self):
        self.pool.on_send = lambda n: (
            self.db.execute(update(Campaign).where(Campaign.id == self.campaign.id).values(status="stopped")),
            self.db.commit(),
        )
        self.deliver()
        self.assertEqual(len(self.pool.sent), 1)
        self.assertEqual(self.statuses(), ["sent"] + ["pending"] * 5)

    def test_a_failed_send_is_recorded_and_the_rest_still_go_out(self):
        def flaky(n):
            if n == 3:
                raise ConnectionError("provider closed the connection")
        self.pool.on_send = lambda n: flaky(n)
        self.deliver()
        self.assertEqual(self.statuses(), ["sent", "sent", "failed", "sent", "sent", "sent"])
        self.assertEqual(self.stored().sent, 5)
        self.assertEqual(self.stored().failed, 1)

    def test_a_dry_run_prepares_everything_and_sends_nothing(self):
        self.campaign.dry_run = True
        self.db.commit()
        self.deliver()
        self.assertEqual(self.pool.sent, [])
        self.assertEqual(self.statuses(), ["sent"] * 6)

    def test_suppressed_addresses_are_skipped_and_counted(self):
        from app.models import Suppression
        self.db.add(Suppression(user_id=self.campaign.user_id, email=self.rows[1].email, reason="test"))
        self.db.commit()
        self.deliver()
        self.assertNotIn(self.rows[1].email, self.pool.sent)
        self.assertEqual(self.stored().skipped, 1)
        self.assertEqual(self.statuses()[1], "skipped")


class ReadyFirstTests(EngineCase):
    def test_a_slow_email_does_not_hold_up_the_emails_behind_it(self):
        slow = self.rows[0].email

        def write(ai, subject, html_body, name, turn=None, seed=0):
            # One email is slow to prepare; every other one is immediate.
            if subject == "slow":
                time.sleep(0.6)
            return None

        with patch.object(tasks, "rotate_email", write):
            self.deliver(use_ai=True, subj=lambda r: "slow" if r.email == self.rows[0].email else "fast")
        self.assertEqual(len(self.pool.sent), 6)
        self.assertEqual(self.pool.sent[-1], slow, "the slow email goes last, not first")
        self.assertEqual(self.statuses(), ["sent"] * 6)

    def test_an_email_that_cannot_be_prepared_fails_and_the_rest_go_out(self):
        def write(ai, subject, html_body, name, turn=None, seed=0):
            if subject == "Hello 2":
                raise RuntimeError("could not build this email")
            return None

        with patch.object(tasks, "rotate_email", write):
            self.deliver(use_ai=True, subj=lambda r: f"Hello {r.id % 6}")
        self.assertEqual(self.statuses().count("failed"), 1)
        self.assertEqual(len(self.pool.sent), 5)


class HandoverTests(EngineCase):
    def test_a_job_that_no_longer_has_the_campaign_steps_aside(self):
        run = tasks._claim(self.db, self.campaign)
        # Another job takes the campaign over while this one is mid-send.
        self.pool.on_send = lambda n: (
            self.db.execute(update(Campaign).where(Campaign.id == self.campaign.id).values(run_id="newer-job")),
            self.db.commit(),
        )
        self.deliver(run=run)
        self.assertEqual(len(self.pool.sent), 1)
        self.assertEqual(self.statuses(), ["sent"] + ["pending"] * 5)
        # The email that did go out is saved and counted, without undoing the other job's totals.
        self.assertEqual(self.stored().sent, 1)
        self.assertEqual(self.stored().run_id, "newer-job")

    def test_the_new_job_sends_what_the_old_one_did_not_get_to(self):
        self.db.query(Recipient).filter(Recipient.id == self.rows[0].id).update({"status": "sent"})
        self.db.execute(update(Campaign).where(Campaign.id == self.campaign.id).values(sent=1))
        self.db.commit()
        self.deliver()
        self.assertEqual(len(self.pool.sent), 5)
        self.assertEqual(self.stored().sent, 6)

    def test_the_campaign_is_marked_done_only_by_the_job_in_charge(self):
        run = tasks._claim(self.db, self.campaign)
        self.db.execute(update(Campaign).where(Campaign.id == self.campaign.id).values(run_id="newer-job"))
        self.db.commit()
        tasks._finish(self.db, self.campaign.id, run)
        self.assertNotEqual(self.stored().status, "done")
        self.db.execute(update(Campaign).where(Campaign.id == self.campaign.id).values(run_id=run))
        self.db.commit()
        tasks._finish(self.db, self.campaign.id, run)
        self.assertEqual(self.stored().status, "done")

    def test_a_stopped_campaign_is_not_marked_done(self):
        run = tasks._claim(self.db, self.campaign)
        self.db.execute(update(Campaign).where(Campaign.id == self.campaign.id).values(status="stopped"))
        self.db.commit()
        tasks._finish(self.db, self.campaign.id, run)
        self.assertEqual(self.stored().status, "stopped")

    def test_emails_left_mid_send_are_closed_as_failed(self):
        self.db.query(Recipient).filter(Recipient.id == self.rows[0].id).update({"status": "sending"})
        self.db.commit()
        tasks._close_interrupted(self.db, self.campaign, wait_seconds=0.2)
        self.assertEqual(self.statuses()[0], "failed")
        self.assertIn("Interrupted", self.pending()[0].error)
        self.assertEqual(self.stored().failed, 1)
        self.assertEqual(self.statuses()[1], "pending")

    def test_claiming_a_campaign_gives_the_job_a_new_id_each_time(self):
        first = tasks._claim(self.db, self.campaign)
        second = tasks._claim(self.db, self.campaign)
        self.assertNotEqual(first, second)
        self.assertEqual(self.stored().run_id, second)


class DailyCountTests(EngineCase):
    def test_counts_from_two_campaigns_are_added_together(self):
        account = SmtpAccount(user_id=self.campaign.user_id, label="main", host="smtp.example.com", daily_limit=0)
        self.db.add(account)
        self.db.commit()
        first, second = SenderPool([{"cfg": None, "account": account, "limit": 0}]), SenderPool(
            [{"cfg": None, "account": account, "limit": 0}])
        first.counts[0] = 3
        second.counts[0] = 2
        first.persist(self.db)
        second.persist(self.db)
        self.db.expire_all()
        self.assertEqual(self.db.get(SmtpAccount, account.id).sent_today, 5)
        # Only what was sent since the last save is added again.
        first.counts[0] = 4
        first.persist(self.db)
        self.db.expire_all()
        self.assertEqual(self.db.get(SmtpAccount, account.id).sent_today, 6)

    def test_sends_made_before_the_last_save_are_not_counted_twice(self):
        account = SmtpAccount(user_id=self.campaign.user_id, label="main", host="smtp.example.com", daily_limit=0)
        self.db.add(account)
        self.db.commit()
        pool = SenderPool([{"cfg": None, "account": account, "limit": 0}])
        pool.counts[0] = 2
        pool.persist(self.db)
        pool.persist(self.db)
        self.db.expire_all()
        self.assertEqual(self.db.get(SmtpAccount, account.id).sent_today, 2)


class DefaultsTests(unittest.TestCase):
    def test_new_settings_use_the_faster_pacing(self):
        settings = get_settings()
        self.assertEqual((settings.throttle_per_second, settings.batch_size, settings.pause_seconds), (10, 150, 2))

    def test_new_campaigns_use_the_faster_pacing(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            campaign = Campaign(name="x", subject="s", html_body="<p>x</p>")
            db.add(campaign)
            db.commit()  # the defaults are applied when the row is created
            self.assertEqual((campaign.batch_size, campaign.pause_seconds), (150, 2))
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
