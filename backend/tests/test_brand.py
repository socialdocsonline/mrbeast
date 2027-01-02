"""Brand colors and message checks. The AI is replaced with canned replies."""
import re
import unittest
from unittest.mock import patch

from app import brand, rotate
from app.brand import apply_palette, context_problem, contrast, palette, to_hex

MASTER = (
    '<div style="background:#fff7ed;padding:30px;font-family:Arial">'
    '<h1 style="color:#7c2d12;font-size:28px;margin:0">Renewal time, {name}</h1>'
    '<p style="color:#431407;font-size:16px;line-height:1.5">Your Gold plan renews soon. '
    'Use code SAVE20 for 20% off, or call 555-0142 with any question you have.</p>'
    '<a href="https://shop.example/renew" style="background:#ea580c;color:#ffffff;padding:12px 24px">'
    'Renew now</a></div>'
)
# A full redesign that ignored the brief's colors.
OFF_BRAND = (
    '<table style="width:100%;background:#0b1d3a"><tr><td style="padding:44px;text-align:center">'
    '<h2 style="color:white;font-size:32px;font-family:Georgia">{name}, it is renewal time</h2>'
    '<p style="color:rgb(216,222,233);line-height:26px">Your Gold plan renews soon. Take 20% off '
    'with code SAVE20, or call 555-0142 if you have any question.</p>'
    '<a href="[[LOCK0]]" style="display:inline-block;background:#d4a640;color:#0b1d3a;'
    'border:2px solid gold;padding:16px 40px">Renew now</a></td></tr></table>'
)
ALLOWED = set(palette(MASTER)["all"])


def reply(html, subject="Time to renew"):
    return f"===SUBJECT===\n{subject}\n===HTML===\n{html}\n===END==="


def colors_of(html):
    return set(palette(html)["all"])


class ColorTests(unittest.TestCase):
    def test_reads_every_way_of_writing_a_color(self):
        for value in ("#FFF", "white", "rgb(255,255,255)", "rgba(255, 255, 255, 0.9)", "#ffffffcc"):
            self.assertEqual(to_hex(value), "#ffffff", value)
        self.assertIsNone(to_hex("transparent"))
        self.assertIsNone(to_hex("rgba(0,0,0,0)"))

    def test_palette_reads_styles_attributes_and_style_blocks(self):
        found = palette('<style>.a{color:#111111}</style><table bgcolor="#222222">'
                        '<font color="red">x</font></table>')
        self.assertEqual(set(found["all"]), {"#111111", "#222222", "#ff0000"})
        self.assertEqual(found["backgrounds"], ["#222222"])

    def test_words_and_links_are_not_mistaken_for_colors(self):
        html = '<a href="https://x.example/red#fff000">Gold plan</a><p>#123456 blue</p>'
        self.assertEqual(palette(html)["all"], [])
        styled = f'<div style="color:#431407">{html}</div>'
        self.assertIn(html, apply_palette(styled, palette(MASTER)))

    def test_only_the_masters_colors_come_out(self):
        self.assertTrue(colors_of(apply_palette(OFF_BRAND, palette(MASTER))) <= ALLOWED)

    def test_a_button_keeps_the_button_color_and_stands_out(self):
        out = apply_palette(OFF_BRAND, palette(MASTER))
        self.assertIn("width:100%;background:#fff7ed", out)
        self.assertIn("background:#ea580c;color:#ffffff", out)
        same = apply_palette('<div style="background:#ea580c"><a style="background:#ff6600">Go</a></div>',
                             palette(MASTER))
        self.assertNotIn('<a style="background:#ea580c', same)

    def test_text_stays_readable_even_when_it_inherits_its_color(self):
        out = apply_palette('<div style="background:#7c2d12;color:#7c2d12"><p>Hi</p></div>'
                            '<div style="background:#000000"><p>Hi</p></div>', palette(MASTER))
        for style in re.findall(r'style="([^"]*)"', out):
            rules = dict(r.split(":", 1) for r in style.split(";"))
            self.assertGreaterEqual(contrast(rules["color"], rules["background"])
                                    if "color" in rules else 21, 4.5, style)

    def test_other_styling_and_image_addresses_are_untouched(self):
        html = '<td style="padding:4px;background:#fff7ed url(https://x.example/a;b/red.png)"><br/></td>'
        self.assertEqual(apply_palette(html, palette(MASTER)).replace(' style="', ' style="'), html)

    def test_a_master_without_colors_leaves_the_design_as_it_is(self):
        self.assertEqual(apply_palette(OFF_BRAND, palette("<p>Hello</p>")), OFF_BRAND)
        self.assertIn("deep navy", rotate.design_brief(0, 0, palette("<p>Hello</p>")))

    def test_the_brief_gives_the_model_the_masters_colors(self):
        for turn in range(12):
            brief = rotate.design_brief(turn, 0, palette(MASTER))
            self.assertIn("#ea580c", brief)
            self.assertEqual(set(re.findall(r"#[0-9a-f]{6}", brief)), ALLOWED)


class ContextTests(unittest.TestCase):
    def test_a_faithful_rewrite_passes(self):
        self.assertEqual(context_problem(MASTER, OFF_BRAND), "")

    def test_changed_facts_are_caught(self):
        for old, new, expected in (
            ("SAVE20", "SAVE30", "SAVE20"), ("20% off", "a discount", "20%"),
            ("555-0142", "us", "555"), ("renews soon", "renews in 3 days", "number 3"),
        ):
            self.assertIn(expected, context_problem(MASTER, OFF_BRAND.replace(old, new)), new)

    def test_a_made_up_number_in_the_subject_is_caught(self):
        self.assertIn("50%", context_problem(MASTER, OFF_BRAND, "Renew", "Get 50% off"))

    def test_placeholders_and_dropped_text_are_caught(self):
        self.assertIn("placeholder", context_problem(MASTER, OFF_BRAND + "<p>[Your Name]</p>"))
        self.assertIn("dropped", context_problem(MASTER, "<p>SAVE20 20% 555-0142</p>"))


class WholeRotateTests(unittest.TestCase):
    def run_rotate(self, provider, replies):
        calls = []

        def fake(ai, system, user):
            calls.append(user)
            return replies[min(len(calls), len(replies)) - 1], None

        ai = {"provider": provider, "key": "k", "model": "m", "enabled": True}
        with patch.object(rotate, "_call_ai_verbose", fake):
            return rotate.rotate_preview(ai, "Renewal", MASTER, "Ada", turn=0), calls

    def test_every_provider_ends_up_on_brand(self):
        from app.ai_providers import SUPPORTED_PROVIDERS
        for provider in SUPPORTED_PROVIDERS:
            (result, reason), _ = self.run_rotate(provider, [reply(OFF_BRAND)])
            self.assertEqual(reason, "", provider)
            self.assertTrue(colors_of(result[1]) <= ALLOWED, provider)
            self.assertIn('href="https://shop.example/renew"', result[1])
            self.assertIn("Ada, it is renewal time", result[1])

    def test_every_model_is_asked_to_improve_the_letter(self):
        for instructions in (rotate.SYSTEM, rotate.FREE_SYSTEM):
            self.assertIn("better", instructions.lower())
            self.assertIn("fact", instructions)

    def test_a_tighter_better_letter_passes_the_checks(self):
        better = OFF_BRAND.replace("Your Gold plan renews soon. Take 20% off with code SAVE20, or call "
            "555-0142 if you have any question.", "Keep your Gold plan going and save 20% with code "
            "SAVE20. Questions? Call 555-0142.")
        self.assertNotEqual(better, OFF_BRAND)
        (result, reason), _ = self.run_rotate("sudoroute", [reply(better, "Your Gold plan renews soon")])
        self.assertEqual(reason, "")
        self.assertIn("Keep your Gold plan going", result[1])

    def test_the_model_is_told_what_it_got_wrong(self):
        bad = reply(OFF_BRAND.replace("SAVE20", "SAVE30"))
        (result, reason), calls = self.run_rotate("sudoroute", [bad, reply(OFF_BRAND)])
        self.assertEqual(reason, "")
        self.assertIn("left out the code SAVE20", calls[1])

    def test_a_version_that_never_passes_is_not_sent(self):
        bad = reply(OFF_BRAND.replace("SAVE20", "SAVE30"))
        (result, reason), calls = self.run_rotate("sudoroute", [bad])
        self.assertIsNone(result)
        self.assertEqual(len(calls), rotate.MAX_WRITES)
        self.assertIn("SAVE20", reason)

    def test_a_models_visible_thinking_is_not_sent(self):
        (result, _), _ = self.run_rotate("sudoroute", ["<think><b>plan</b></think>" + reply(OFF_BRAND)])
        self.assertNotIn("think", result[1])


if __name__ == "__main__":
    unittest.main()
