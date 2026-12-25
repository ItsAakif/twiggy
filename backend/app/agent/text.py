"""One text normalizer for every deterministic matcher in the agent.

Why one module: the confirmation matcher and the suggestion classifier both read the same
customer message, and when each carried its own copy of "lowercase, strip punctuation, drop
politeness" they disagreed on real inputs (a trailing "thank you bhai" made one of them see
seven words where the other saw four). Two normalizers that are supposed to agree but are
maintained apart is a bug waiting for the sentence nobody tested, so the implementation lives
here and both matchers import it. Nothing else about a matcher is shared: the tables stay with
the matcher that owns them.

Why this module is neutral: it imports nothing from the agent package, so both
app.agent.router and app.agent.timeofday can depend on it without an import cycle.
"""

from __future__ import annotations

PUNCTUATION = ",.!?;:\"'`()[]{}"
# Trailing politeness that carries no meaning for a decision. Held as tuples because a word by
# word pop can never match the two word "thank you", so the longest match wins.
POLITE_SUFFIXES: tuple[tuple[str, ...], ...] = (
    ("thank", "you"),
    ("thanks",),
    ("please",),
    ("bhai",),
    ("bro",),
    ("yaar",),
    ("sir",),
    ("madam",),
)


def normalize(text: str) -> str:
    """Lowercase, drop apostrophes, turn other punctuation into spaces, collapse runs.

    Why apostrophes vanish rather than split: "don't" must read as "dont" so one table entry
    covers what a phone keyboard produces, while "yes, please" must split into two words so
    the politeness stripper can see them.
    """
    cleaned = str(text or "").lower().replace("'", "").replace("\u2019", "")
    for character in PUNCTUATION:
        cleaned = cleaned.replace(character, " ")
    return " ".join(cleaned.split())


def strip_politeness(words: list[str]) -> list[str]:
    """Remove trailing politeness, repeatedly, never emptying the list.

    Why never empty: a message that is nothing but "please" still has to be a message, and a
    decision that receives no words cannot be explained.
    """
    remaining = list(words)
    changed = True
    while changed and remaining:
        changed = False
        for suffix in POLITE_SUFFIXES:
            size = len(suffix)
            if len(remaining) > size and tuple(remaining[-size:]) == suffix:
                del remaining[-size:]
                changed = True
                break
    return remaining


def normalize_phrase(text: str) -> str:
    """The matcher form of a message: normalized, with trailing politeness removed."""
    return " ".join(strip_politeness(normalize(text).split()))


def tokens(text: str) -> list[str]:
    """Normalized words, with no politeness, the form every table lookup walks."""
    return strip_politeness(normalize(text).split())
