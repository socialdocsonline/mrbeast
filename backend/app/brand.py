"""Keeps a Rotate email on brand, whichever AI wrote it.

Models differ in how well they follow instructions, so the sender's colors and facts
are not left to the prompt:

- Colors: the palette is read from the master email. Any other color in the AI's HTML
  is replaced with the closest one from that palette, and text that would be hard to
  read on its background is moved to a palette color that is readable.
- Context: numbers, codes and addresses in the AI's copy must match the master's, and
  the copy may not shrink or grow so much that something was dropped or made up.

Pure functions: no database and no network."""
import html as htmllib
import re

_NAMED = {
    "white": "#ffffff", "black": "#000000", "red": "#ff0000", "green": "#008000",
    "blue": "#0000ff", "yellow": "#ffff00", "orange": "#ffa500", "purple": "#800080",
    "pink": "#ffc0cb", "gray": "#808080", "grey": "#808080", "silver": "#c0c0c0",
    "maroon": "#800000", "navy": "#000080", "teal": "#008080", "gold": "#ffd700",
    "lime": "#00ff00", "aqua": "#00ffff", "cyan": "#00ffff", "magenta": "#ff00ff",
    "fuchsia": "#ff00ff", "olive": "#808000", "brown": "#a52a2a", "beige": "#f5f5dc",
    "ivory": "#fffff0", "coral": "#ff7f50", "crimson": "#dc143c", "indigo": "#4b0082",
    "tomato": "#ff6347", "salmon": "#fa8072", "khaki": "#f0e68c", "lavender": "#e6e6fa",
    "whitesmoke": "#f5f5f5", "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3",
    "darkgray": "#a9a9a9", "darkgrey": "#a9a9a9", "dimgray": "#696969", "dimgrey": "#696969",
    "lightblue": "#add8e6", "skyblue": "#87ceeb", "royalblue": "#4169e1",
    "steelblue": "#4682b4", "darkblue": "#00008b", "darkgreen": "#006400",
    "darkred": "#8b0000", "forestgreen": "#228b22", "seagreen": "#2e8b57",
    "slategray": "#708090", "slategrey": "#708090", "midnightblue": "#191970",
    "aliceblue": "#f0f8ff", "ghostwhite": "#f8f8ff", "snow": "#fffafa", "tan": "#d2b48c",
}
COLOR = re.compile(
    r"#[0-9a-f]{8}\b|#[0-9a-f]{6}\b|#[0-9a-f]{3,4}\b|rgba?\([^)]*\)"
    r"|(?<![\w-])(?:" + "|".join(sorted(_NAMED, key=len, reverse=True)) + r")(?![\w-])",
    re.I,
)
_URL = re.compile(r"url\([^)]*\)", re.I)
_TAG = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)((?:\"[^\"]*\"|'[^']*'|[^'\">])*)>")
_STYLE = re.compile(r"(\bstyle\s*=\s*)(\"[^\"]*\"|'[^']*')", re.I | re.S)
_COLOR_ATTR = re.compile(r"(\b(?:bgcolor|color)\s*=\s*)(\"[^\"]*\"|'[^']*'|[^\s\"'>]+)", re.I)
_STYLE_BLOCK = re.compile(r"(<style[^>]*>)(.*?)(</style>)", re.I | re.S)
_VOID = {"img", "br", "hr", "meta", "link", "input", "col", "wbr", "source"}
_BACKGROUNDS = ("background", "background-color")
_BUTTONS = ("a", "button")
# The fonts of a whole email are usually read at this contrast or better. 4.5 is the
# WCAG AA level for normal text.
MIN_CONTRAST = 4.5


def to_hex(value: str) -> str | None:
    """One CSS color as '#rrggbb', or None when it is fully transparent or not a color."""
    v = value.strip().lower()
    if v in _NAMED:
        return _NAMED[v]
    if v.startswith("#"):
        digits = v[1:]
        if len(digits) in (3, 4):
            digits = "".join(c * 2 for c in digits)
        if len(digits) == 8 and digits[6:] == "00":
            return None
        return "#" + digits[:6] if re.fullmatch(r"[0-9a-f]{6}([0-9a-f]{2})?", digits) else None
    if v.startswith("rgb"):
        parts = re.findall(r"[\d.]+%?", v)
        if len(parts) < 3:
            return None
        try:
            if len(parts) > 3 and float(parts[3].rstrip("%")) == 0:
                return None
            rgb = [float(p[:-1]) * 2.55 if p.endswith("%") else float(p) for p in parts[:3]]
        except ValueError:
            return None
        return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)
    return None


def _rgb(color: str):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio between two colors, 1 (same) to 21 (black on white)."""
    def luminance(color):
        channels = [c / 255 for c in _rgb(color)]
        r, g, b_ = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _distance(a: str, b: str) -> float:
    """How different two colors look ('redmean', a cheap perceptual distance)."""
    (r1, g1, b1), (r2, g2, b2) = _rgb(a), _rgb(b)
    mean = (r1 + r2) / 2
    return ((2 + mean / 256) * (r1 - r2) ** 2 + 4 * (g1 - g2) ** 2
            + (2 + (255 - mean) / 256) * (b1 - b2) ** 2)


def nearest(color: str, options) -> str:
    return min(options, key=lambda option: _distance(color, option))


def _declarations(css: str) -> list:
    """[[property, value], ...] of one style attribute. Semicolons inside url(...) or
    quotes do not split a rule."""
    out = []
    for part in re.findall(r"(?:\([^)]*\)|\"[^\"]*\"|'[^']*'|[^;])+", css):
        prop, colon, value = part.partition(":")
        if colon and value.strip():
            out.append([prop.strip().lower(), value.strip()])
    return out


def _colors_in(value: str) -> list:
    return [c for c in (to_hex(m) for m in COLOR.findall(_URL.sub("", value))) if c]


def _close(stack: list, name: str) -> None:
    """Leave the innermost open element with this name, and anything left open in it."""
    for i in range(len(stack) - 1, 0, -1):
        if stack[i][0] == name:
            del stack[i:]
            return


def palette(master_html: str) -> dict:
    """The master's colors, most used first: 'all', 'text', 'backgrounds' (the page and its
    sections) and 'buttons' (backgrounds of links). 'pairs' holds each (text, background)
    combination the master itself uses, which is always fine to use again."""
    counts = {"backgrounds": {}, "buttons": {}, "text": {}, "all": {}}
    pairs = set()

    def note(prop, value, tag=""):
        for color in _colors_in(value):
            groups = ["all"]
            if prop in _BACKGROUNDS or prop == "bgcolor":
                groups.append("buttons" if tag in _BUTTONS else "backgrounds")
            elif prop == "color":
                groups.append("text")
            for group in groups:
                counts[group][color] = counts[group].get(color, 0) + 1

    for block in _STYLE_BLOCK.finditer(master_html or ""):
        for rules in re.findall(r"\{([^{}]*)\}", block.group(2)):
            for prop, value in _declarations(rules):
                note(prop, value)
    stack = [("", "#ffffff", "#000000")]
    for tag in _TAG.finditer(master_html or ""):
        closing, name, attrs = tag.group(1), tag.group(2).lower(), tag.group(3)
        if closing:
            _close(stack, name)
            continue
        rules = [(a.group(1).split("=")[0].strip().lower(), a.group(2).strip("\"'"))
                 for a in _COLOR_ATTR.finditer(_STYLE.sub("", attrs))]
        for style in _STYLE.finditer(attrs):
            rules += _declarations(style.group(2)[1:-1])
        _, background, text = stack[-1]
        for prop, value in rules:
            note(prop, value, name)
            found = _colors_in(value)
            if found and (prop in _BACKGROUNDS or prop == "bgcolor"):
                background = found[0]
            elif found and prop == "color":
                text = found[0]
        if any(prop == "color" and _colors_in(value) for prop, value in rules):
            pairs.add((text, background))
        if name not in _VOID and not attrs.rstrip().endswith("/"):
            stack.append((name, background, text))
    found = {g: sorted(c, key=lambda color: -c[color]) for g, c in counts.items()}
    found["pairs"] = pairs
    return found


def describe(colors: dict) -> str:
    """The palette as one line of the brief, or '' when the master sets no colors."""
    if not colors["all"]:
        return ""
    parts = []
    if colors["backgrounds"]:
        parts.append("backgrounds " + ", ".join(colors["backgrounds"]))
    if colors["buttons"]:
        parts.append("buttons and accents " + ", ".join(colors["buttons"]))
    if colors["text"]:
        parts.append("text " + ", ".join(colors["text"]))
    used = set(colors["backgrounds"]) | set(colors["buttons"]) | set(colors["text"])
    rest = [c for c in colors["all"] if c not in used]
    if rest:
        parts.append("lines and details " + ", ".join(rest))
    return ("the sender's own brand colors and no others: " + "; ".join(parts)
            + ". Where this brief says 'accent', use the strongest of these colors")


def _readable(color: str, background: str, colors: dict) -> str:
    """`color`, or the closest brand color that can be read on this background. Black or
    white is used only when no brand color can be."""
    def fine(c):
        return contrast(c, background) >= MIN_CONTRAST or (c, background) in colors["pairs"]

    if fine(color):
        return color
    brand = [c for c in colors["all"] if fine(c)]
    if brand:
        return nearest(color, brand)
    return max(("#ffffff", "#000000"), key=lambda c: contrast(c, background))


def apply_palette(new_html: str, colors: dict) -> str:
    """Return the email with every color taken from the master's palette."""
    if not colors["all"]:
        return new_html
    everything = colors["all"]
    # An email with no background of its own sits on white.
    backgrounds = colors["backgrounds"] or ["#ffffff"]
    buttons = colors["buttons"] or everything

    def fill(value, name, around):
        """A background in brand colors. A color the model took from the palette stays
        where the model put it; any other becomes a page color, or a button color on a
        button, which must also stand out from what is behind it."""
        given = set(_colors_in(value))
        if given and given <= set(everything):
            return swap(value, everything)
        if name not in _BUTTONS:
            return swap(value, backgrounds)
        out = swap(value, buttons)
        if around in _colors_in(out):
            return max(everything, key=lambda c: contrast(c, around))
        return out

    stack = [("", "#ffffff", "#000000")]  # (tag, background, text color) around this point

    def swap(value, options):
        kept = []

        def hold(match):
            kept.append(match.group(0))
            return f"url(@{len(kept) - 1}@)"

        def one(match):
            color = to_hex(match.group(0))
            return nearest(color, options) if color else match.group(0)

        out = COLOR.sub(one, _URL.sub(hold, value))
        return re.sub(r"url\(@(\d+)@\)", lambda m: kept[int(m.group(1))], out)

    def fix_tag(match):
        closing, name, attrs = match.group(1), match.group(2).lower(), match.group(3)
        if closing:
            _close(stack, name)
            return match.group(0)
        _, around, text = stack[-1]
        background, wanted = None, None

        # Old-style color attributes (bgcolor="...", <font color="...">).
        styles = []
        bare = _STYLE.sub(lambda m: styles.append(m.group(0)) or f"\x00{len(styles) - 1}\x00", attrs)

        def fix_attr(m):
            nonlocal background, wanted
            is_background = m.group(1).lower().lstrip().startswith("bgcolor")
            value = m.group(2).strip("\"'")
            fixed = fill(value, name, around) if is_background else swap(value, everything)
            if is_background:
                background = to_hex(fixed) or background
            else:
                fixed = _readable(to_hex(fixed), background or around, colors) if to_hex(fixed) else fixed
                wanted = to_hex(fixed) or wanted
            return f'{m.group(1)}"{fixed}"'

        bare = _COLOR_ATTR.sub(fix_attr, bare)
        style = _STYLE.match(styles[0]) if styles else None
        rules = _declarations(style.group(2)[1:-1]) if style else []
        for rule in rules:
            if rule[0] in _BACKGROUNDS:
                rule[1] = fill(rule[1], name, around)
                found = _colors_in(rule[1])
                if found:
                    background = found[0]
            elif rule[0] != "color":
                rule[1] = swap(rule[1], everything)
        on = background or around
        for rule in rules:
            if rule[0] == "color" and to_hex(rule[1].replace("!important", "")):
                chosen = nearest(to_hex(rule[1].replace("!important", "")), everything)
                wanted = _readable(chosen, on, colors)
                rule[1] = wanted + (" !important" if "!important" in rule[1] else "")
        if background and not wanted:
            # A new background under text that only inherits its color: check that too.
            fixed = _readable(text, background, colors)
            if fixed != text:
                wanted = fixed
                rules.append(["color", fixed])
        quote = style.group(2)[0] if style else '"'
        if rules:
            css = ";".join(f"{prop}:{value}" for prop, value in rules)
            if style:
                bare = bare.replace("\x000\x00", f"{style.group(1)}{quote}{css}{quote}", 1)
            else:
                slash = "/" if bare.rstrip().endswith("/") else ""
                bare = f'{bare.rstrip().rstrip("/")} style="{css}"{slash}'
        bare = re.sub("\x00(\\d+)\x00", lambda m: styles[int(m.group(1))], bare)
        if name not in _VOID and not attrs.rstrip().endswith("/"):
            stack.append((name, on, wanted or text))
        return f"<{match.group(2)}{bare}>"

    out = _STYLE_BLOCK.sub(lambda m: m.group(1) + swap(m.group(2), everything) + m.group(3), new_html)
    return _TAG.sub(fix_tag, out)


# --- Context -------------------------------------------------------------------

_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*%?")
_CODE = re.compile(r"\b(?=[A-Z0-9-]*[A-Z])(?=[A-Z0-9-]*\d)[A-Z0-9][A-Z0-9-]{3,}\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PLACEHOLDER = re.compile(
    r"\[(?:your|first|last|customer|recipient|company|brand|sender|insert)?[ _-]?"
    r"(?:name|company|brand|address|date|link|text|title|number)[^\]]*\]|lorem ipsum", re.I)


def visible_text(html: str) -> str:
    """What a reader sees, with the locked values left out (they are checked apart)."""
    t = re.sub(r"(?is)<(style|script|head|title)\b[^>]*>.*?</\1>|<!--.*?-->", " ", html or "")
    t = htmllib.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", re.sub(r"\[\[LOCK\d+\]\]", " ", t)).strip()


def context_problem(master: str, new: str, master_subject: str = "", new_subject: str = "") -> str:
    """What the new copy got wrong about the master's facts, or '' when they match.
    Both emails are compared with their locked tokens still in place."""
    before, after = visible_text(master), visible_text(new)
    allowed = before + " " + master_subject
    for pattern, label in ((_EMAIL, "address"), (_CODE, "code"), (_NUMBER, "number")):
        known = set(pattern.findall(allowed))
        missing = [x for x in dict.fromkeys(pattern.findall(before)) if x not in pattern.findall(after)]
        if missing:
            return f"it left out the {label} {missing[0]}"
        added = [x for x in pattern.findall(f"{after} {new_subject}") if x not in known]
        if added:
            return f"it added the {label} {added[0]}, which is not in your email"
    found = _PLACEHOLDER.search(f"{after} {new_subject}")
    if found and not _PLACEHOLDER.search(allowed):
        return f"it left the placeholder {found.group(0)} in"
    words_before, words_after = len(before.split()), len(after.split())
    if words_before >= 20 and words_after < words_before * 0.5:
        return "it dropped part of your message"
    if words_after > words_before * 2 + 40:
        return "it added too much to your message"
    return ""
