"""The design rotation and the check for results that still look like the original.
No database or network is used: the AI is replaced with canned replies."""
import re
import unittest
from unittest.mock import patch

from app import rotate
from app.rotate import (
    _TOO_SIMILAR, copied_styling_ratio, design_brief, is_new_design, lock, rotate_email,
    rotate_preview,
)

MASTER = (
    '<div style="background:#ffffff;padding:40px 20px;font-family:Arial,sans-serif">'
    '<h1 style="color:#1a1a1a;font-size:28px;margin:0 0 16px">Spring offer</h1>'
    '<p style="color:#444444;font-size:16px;line-height:1.5;margin:0 0 20px">'
    'Save 20% until 31 March.</p>'
    '<a href="https://shop.example/booking" style="background:#1a1a1a;color:#ffffff;padding:14px 28px;'
    'text-decoration:none;border-radius:6px">Book now</a></div>'
)


def reply(html, subject="A note for you"):
    return f"===SUBJECT===\n{subject}\n===HTML===\n{html}\n===END==="


def with_rules(rules_changed):
    """The original email with some of its style values changed and nothing else."""
    html = MASTER
    for old, new in rules_changed:
        assert old in html
        html = html.replace(old, new)
    return html


# A model that hands back what it was given, with the locked tokens still in place.
SAME = lock(MASTER)[0]
RECOLORED = with_rules([("background:#ffffff", "background:#f6f0e4"), ("color:#1a1a1a", "color:#0b3d2e")])
# The same light edit as the model sees the original (tokens kept in place).
RECOLORED_AS_SENT = SAME.replace("background:#ffffff", "background:#f6f0e4").replace(
    "color:#1a1a1a", "color:#0b3d2e")
# What a model sends back when it truly rebuilds the email. [[LOCK0]] is the booking
# link and [[LOCK1]] the date, exactly as the master's locked values reach the model.
FRESH = (    '<table role="presentation" width="100%" style="background:#0b1d3a"><tr><td '
    'style="padding:48px 24px;text-align:center;font-family:Georgia,serif">'
    '<p style="color:#d4a640;font-size:12px;letter-spacing:3px;margin:0 0 12px">An invitation</p>'
    '<h2 style="color:#ffffff;font-weight:400;font-size:30px;margin:0 0 20px">Our spring offer</h2>'
    '<p style="color:#d8dee9;font-size:16px;line-height:26px;margin:0 0 28px">'
    'Until [[LOCK1]] you save 20%.</p>'
    '<a href="[[LOCK0]]" style="display:inline-block;background:#d4a640;color:#0b1d3a;'
    'padding:16px 40px;font-weight:bold;text-decoration:none;border:2px solid #d4a640">Book</a>'
    '</td></tr></table>'
)


def design_line(brief: str, label: str) -> str:
    return brief.split(f"{label}: ", 1)[1].split("\n", 1)[0]


class DesignRotationTests(unittest.TestCase):
    def test_the_first_twelve_emails_each_get_a_different_design(self):
        layouts = [design_line(design_brief(turn), "Layout") for turn in range(12)]
        self.assertEqual(len(set(layouts)), 12)

    def test_neighbouring_emails_never_share_a_design_or_a_tone(self):
        for turn in range(200):
            here, nxt = design_brief(turn), design_brief(turn + 1)
            self.assertNotEqual(design_line(here, "Layout"), design_line(nxt, "Layout"))
            self.assertNotEqual(design_line(here, "Tone of the writing").rstrip("."), design_line(nxt, "Tone of the writing").rstrip("."))

    def test_no_design_and_tone_pair_repeats_within_sixty_emails(self):
        briefs = [design_brief(turn) for turn in range(60)]
        self.assertEqual(len(set(briefs)), 60)
        self.assertEqual(design_brief(60), design_brief(0))

    def test_each_campaign_starts_at_a_different_point(self):
        for seed in range(5):
            self.assertNotEqual(design_line(design_brief(0, seed), "Layout"),
                               design_line(design_brief(0, seed + 1), "Layout"))

    def test_brief_tells_the_model_not_to_reuse_the_original_styling(self):
        brief = design_brief(3)
        for label in ("Layout", "Colors", "Typography", "Header and footer",
                      "Call-to-action button", "Extra detail", "Tone of the writing"):
            self.assertIn(f"{label}: ", brief)
        self.assertIn("Do not reuse the master email's layout", brief)


class NewDesignCheckTests(unittest.TestCase):
    def test_an_unchanged_copy_is_not_a_new_design(self):
        self.assertEqual(copied_styling_ratio(MASTER, MASTER), 1.0)
        self.assertFalse(is_new_design(MASTER, MASTER))

    def test_a_recolored_copy_is_not_a_new_design(self):
        self.assertFalse(is_new_design(MASTER, RECOLORED))

    def test_a_copy_with_a_few_values_changed_is_not_a_new_design(self):
        changed = [("background:#ffffff", "background:#f6f0e4"), ("color:#1a1a1a", "color:#0b3d2e"),
                   ("font-size:28px", "font-size:26px")]
        self.assertFalse(is_new_design(MASTER, with_rules(changed)))

    def test_a_new_design_passes(self):
        self.assertTrue(is_new_design(MASTER, FRESH))

    def test_a_new_design_may_share_a_few_common_rules_with_the_original(self):
        """A short original has rules any email might use; that alone is not a copy."""
        small = (
            '<h1 style="font-family:Arial;margin:0">Spring offer</h1>'
            '<p style="font-size:16px;color:#333333">Save 20% until 31 March.</p>'
            '<a href="https://shop.example/booking" style="background:#1a1a1a;color:#ffffff;'
            'text-decoration:none;padding:12px 24px">Book</a>'
        )
        redesign = (
            '<table style="background:#0b1d3a"><tr><td style="padding:48px;text-align:center">'
            '<p style="color:#d4a640;font-size:12px;letter-spacing:3px;margin:0">An invitation</p>'
            '<h2 style="color:#ffffff;font-family:Georgia;font-weight:400">Our spring offer</h2>'
            '<p style="color:#d8dee9;font-size:16px;line-height:26px">Until [[LOCK1]] you save 20%.</p>'
            '<a href="[[LOCK0]]" style="display:inline-block;background:#d4a640;color:#0b1d3a;'
            'text-decoration:none;padding:16px 40px;border:2px solid #d4a640">Book</a></td></tr></table>'
        )
        self.assertTrue(is_new_design(small, redesign))
        # ...while a recolored copy of that same short original is still caught.
        recolored = small.replace("#1a1a1a", "#0b3d2e").replace("#333333", "#222222")
        self.assertFalse(is_new_design(small, recolored))

    def test_writing_the_same_rules_differently_still_counts_as_reused(self):
        rewritten = MASTER.replace("background:#ffffff", "BACKGROUND : #FFFFFF").replace(
            "padding:40px 20px", "padding:40px  20px")
        self.assertFalse(is_new_design(MASTER, rewritten))

    def test_a_result_with_almost_no_styling_is_not_a_design(self):
        bare = "<p>Spring offer</p><p style=\"color:#222\">Save 20% until 31 March</p>"
        self.assertFalse(is_new_design(MASTER, bare))

    def test_original_without_styling(self):
        plain = "<p>Spring offer</p><p>Save 20% until 31 March</p>"
        self.assertEqual(copied_styling_ratio(plain, FRESH), 0.0)
        self.assertTrue(is_new_design(plain, FRESH))

    def test_rules_from_separate_tags_are_never_glued_together(self):
        """The last rule in a style attribute usually has no semicolon after it, so the
        first rule of the next tag must not be joined onto it."""
        rules = rotate._style_rules(MASTER)
        # Three rules in the outer div, three in the heading, four in the paragraph,
        # five on the button, less the five that are only a color.
        self.assertEqual(len(rules), 10)
        self.assertEqual(len(rotate._style_rules(MASTER, with_colors=True)), 15)
        for rule in rules:
            self.assertIsNone(re.search(r"\s[a-z-]+\s*:", rule.split(":", 1)[1]), rule)


class FreeModeTests(unittest.TestCase):
    """The free provider: compact instructions, and one more try when cut off."""

    AI = {"provider": "horde", "key": "0000000000", "model": "m", "enabled": True}

    def replies(self, texts):
        calls = []

        def fake(ai, system, user):
            calls.append((system, user))
            return texts[len(calls) - 1], None

        with patch.object(rotate, "_call_ai_verbose", fake):
            result = rotate.rotate_preview(self.AI, "Spring offer", MASTER, "Ada", turn=0)
        return result, calls

    def test_the_shorter_instructions_are_used_for_the_free_provider(self):
        result, calls = self.replies([reply(FRESH)])
        self.assertEqual(result[1], "")
        self.assertIs(calls[0][0], rotate.FREE_SYSTEM)
        self.assertIn("YOUR WHOLE REPLY IS LIMITED", calls[0][0])

    def test_a_reply_cut_off_is_asked_for_again_more_shortly(self):
        cut = reply(FRESH).split("</td>")[0] + "</table><tr><td>More text that never"
        result, calls = self.replies([cut, reply(FRESH)])
        self.assertEqual(result[1], "")
        self.assertEqual(len(calls), 2)
        self.assertIn("cut off", calls[1][1])
        self.assertIn("much shorter", calls[1][1])

    def test_a_reply_cut_off_twice_is_rejected_with_that_reason(self):
        cut = reply(FRESH).split("</td>")[0] + "</table><tr><td>More text that never"
        result, calls = self.replies([cut, cut])
        self.assertIsNone(result[0])
        self.assertEqual(result[1], rotate._CUT_OFF)

    def test_a_reply_that_ends_on_a_closed_tag_counts_as_finished(self):
        """Models sometimes leave the closing line out; a complete email must still pass."""
        whole = reply(FRESH).replace("\n===END===", "")
        result, calls = self.replies([whole])
        self.assertEqual(result[1], "")
        self.assertEqual(len(calls), 1)

    def test_paid_providers_keep_the_full_instructions(self):
        paid = dict(self.AI, provider="sudoroute", key="k")
        calls = []

        def fake(ai, system, user):
            calls.append(system)
            return reply(FRESH), None

        with patch.object(rotate, "_call_ai_verbose", fake):
            result, _ = rotate.rotate_preview(paid, "Spring offer", MASTER, "Ada", turn=0)
        self.assertIs(calls[0], rotate.SYSTEM)


class RotateAttemptTests(unittest.TestCase):
    AI = {"provider": "sudoroute", "key": "fake", "model": "m", "enabled": True}

    def run_rotate(self, replies, master=MASTER):
        calls = []

        def fake(ai, system, user):
            calls.append(user)
            return replies[len(calls) - 1], None

        with patch.object(rotate, "_call_ai_verbose", fake):
            # rotate_email uses the same path; it only drops the reason.
            result = rotate_preview(self.AI, "Spring offer", master, "Ada", turn=0, seed=0)
        return result, calls

    def test_a_fresh_design_is_accepted_on_the_first_try(self):
        (result, reason), calls = self.run_rotate([reply(FRESH)])
        self.assertEqual(reason, "")
        self.assertEqual(len(calls), 1)
        self.assertIn('href="https://shop.example/booking"', result[1])
        self.assertIn("Until 31 March", result[1])
        self.assertNotIn("[[LOCK", result[1])
        self.assertEqual(result[0], "A note for you")

    def test_a_result_like_the_original_is_asked_for_again_and_kept_if_better(self):
        (result, reason), calls = self.run_rotate([reply(SAME), reply(FRESH)])
        self.assertEqual(reason, "")
        self.assertEqual(len(calls), 2)
        self.assertEqual(design_line(calls[0], "Layout"), design_line(calls[1], "Layout"))
        self.assertIn("previous attempt kept too much", calls[1])
        self.assertNotIn("previous attempt kept too much", calls[0])
        self.assertIn("Until 31 March", result[1])

    def test_a_result_still_like_the_original_is_rejected(self):
        (result, reason), calls = self.run_rotate([reply(SAME), reply(RECOLORED_AS_SENT), reply(SAME)])
        self.assertIsNone(result)
        self.assertEqual(reason, _TOO_SIMILAR)
        self.assertEqual(len(calls), 3)

    def test_the_send_falls_back_when_the_result_stays_too_similar(self):
        with patch.object(rotate, "_call_ai_verbose", lambda ai, system, user: (reply(SAME), None)):
            self.assertIsNone(rotate_email(self.AI, "Spring offer", MASTER, "Ada"))

    def test_a_dropped_link_is_asked_for_again_and_never_sent(self):
        missing = reply(FRESH.replace('<a href="[[LOCK0]]"', "<a"))
        (result, reason), calls = self.run_rotate([missing] * 3)
        self.assertIsNone(result)
        self.assertIn("locked link", reason)
        self.assertEqual(len(calls), 3)
        self.assertIn("exactly once", calls[1])

    def test_every_provider_gets_the_same_instructions(self):
        """The brief, the locked link and the recipient all reach the model."""
        (_, _), calls = self.run_rotate([reply(FRESH)])
        self.assertIn("APPEARANCE BRIEF", calls[0])
        self.assertIn("first name: Ada", calls[0])
        masked, tokens = lock(MASTER)
        # The link and the date reach the model as tokens, never as their real values.
        self.assertEqual(sorted(tokens.values()), ["31 March", "https://shop.example/booking"])
        self.assertNotIn("https://shop.example/booking", calls[0])
        for key in tokens:
            self.assertIn(f"[[{key}]]", calls[0])


if __name__ == "__main__":
    unittest.main()
