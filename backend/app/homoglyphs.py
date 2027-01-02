"""Turn a subject line into homoglyphs: the same look, written with letters from other
alphabets.

Several Cyrillic and a few Greek letters are drawn exactly like ordinary Latin ones.
Replacing the matching letters makes a subject that looks unchanged to the reader but
is different text underneath, so a filter that looks for certain words in plain Latin
letters no longer sees them.

Only letters with a very close double are replaced, and every character used here is
from the Cyrillic block or the Greek block that all common fonts cover. The other
letters are kept as they are.
"""

# The ordinary letters that have a double, and the character each one becomes.
LOOKALIKES = {
    "a": "а",  # Cyrillic
    "c": "с",
    "e": "е",
    "h": "һ",
    "i": "і",
    "j": "ј",
    "o": "о",
    "p": "р",
    "s": "ѕ",
    "x": "х",
    "y": "у",
    "A": "А",
    "B": "В",
    "C": "С",
    "E": "Е",
    "H": "Н",
    "J": "Ј",
    "K": "К",
    "M": "М",
    "O": "О",
    "P": "Р",
    "T": "Т",
    "X": "Х",
}

_TABLE = str.maketrans(LOOKALIKES)


def to_homoglyphs(text: str) -> str:
    """The text with every letter that has a double swapped for it. Other characters,
    including spaces, digits, punctuation and characters outside A to Z, are kept."""
    return (text or "").translate(_TABLE)
