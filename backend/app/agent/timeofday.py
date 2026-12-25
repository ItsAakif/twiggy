"""Time-of-day suggestions: the bucket a vague request is answered from.

Why a module of its own: the mapping is data with boundaries, and a frozen clock in tests
has to drive it, so it belongs in one pure function instead of prompt prose a model would
have to interpret. The result is advisory only. It never overrides diet, allergens, budget,
distance or opening state: those stay guardrails and tool facts, and a suggestion that
conflicts with one is refused by the same code that refuses any other dish.

The decision rule, stated once: a message counts as a suggestion request only when its whole
normalized form is one of the strings in SUGGESTION_PHRASES. There are no veto tables and no
"contains" test, because the only thing that must never happen is injecting a seasonal search
into a message where the customer already said what they wanted, and an exact allowlist makes
that impossible by construction rather than by a list of words to exclude.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Final

from app.agent.text import tokens as matcher_text
from app.core import clock as service_clock

# Every city the catalogue carries is in India and keeps IST, so this mapping is one offset
# repeated on purpose: it documents that the profile's city is a timezone input, and it is
# the place a second offset would go if the catalogue ever leaves India. A profile whose
# city the catalogue does not know, and a profile with no city at all, fall back to the same
# offset because the catalogue it searches is Indian food in Indian cities.
IST: Final[dt.timedelta] = dt.timedelta(hours=5, minutes=30)
CITY_UTC_OFFSETS: Final[dict[str, dt.timedelta]] = {
    "bengaluru": IST,
    "mumbai": IST,
    "delhi": IST,
    "hyderabad": IST,
    "chennai": IST,
    "pune": IST,
}
# The documented fallback, matching the commerce layer's default centre.
DEFAULT_UTC_OFFSET: Final[dt.timedelta] = IST

MORNING: Final = "morning"
AFTERNOON: Final = "afternoon"
EVENING: Final = "evening"
NIGHT: Final = "night"

# What a bucket leans towards, in the words the catalogue uses for those dishes. Kept short:
# this text is paid for on every suggestion turn, and the model only needs a direction.
BUCKET_LEANINGS: Final[dict[str, tuple[str, ...]]] = {
    MORNING: ("breakfast", "poha", "idli", "upma", "paratha", "dosa"),
    AFTERNOON: ("lunch", "thali", "biryani", "rice bowl"),
    EVENING: ("snacks", "chaat", "pakora", "rolls"),
    NIGHT: ("dinner", "curry", "biryani", "dosa"),
}


def bucket_for_hour(hour: int) -> str:
    """Map a local 24 hour hour to its bucket.

    Why these edges: breakfast ends when lunch service starts (11), lunch runs to the
    afternoon snack window (16), snacks run to when dinner service starts (21), and the rest
    is dinner and late night, which in this catalogue are the same dishes.
    """
    if 5 <= hour < 11:
        return MORNING
    if 11 <= hour < 16:
        return AFTERNOON
    if 16 <= hour < 21:
        return EVENING
    return NIGHT


def utc_offset_for(city: str | None) -> dt.timedelta:
    """Offset for a profile city, insensitive to case and spacing, defaulting to IST."""
    key = " ".join(str(city or "").split()).lower()
    return CITY_UTC_OFFSETS.get(key, DEFAULT_UTC_OFFSET)


def local_moment(now: dt.datetime, city: str | None) -> dt.datetime:
    """The caller's local time, from the service clock's UTC instant and their city."""
    return now.astimezone(dt.timezone.utc) + utc_offset_for(city)


def time_of_day(
    city: str | None, now: dt.datetime | None = None
) -> dict[str, Any]:
    """The prompt context for suggestions, from the installed clock and the profile city.

    Why the clock is read here and not by a caller: every module in this service reads time
    through app.core.clock, so a frozen clock in a test reaches the prompt context with no
    extra plumbing, and production reads the same source the order simulator does. Letting a
    caller pass an instant stays available for a direct unit test.
    """
    moment = local_moment(now or service_clock.now(), city)
    bucket = bucket_for_hour(moment.hour)
    return {
        "local_time": moment.strftime("%H:%M"),
        "bucket": bucket,
        "leaning": list(BUCKET_LEANINGS[bucket]),
    }


# Search terms a bucket may seed into a catalogue search. Separate from BUCKET_LEANINGS on
# purpose: the leaning list is prose for a model, while these are the exact words dish names
# in this dataset use, and the search they reach is a single substring match per call.
BUCKET_SEARCH_TERMS: Final[dict[str, tuple[str, ...]]] = {
    MORNING: ("poha", "idli", "upma", "paratha", "dosa"),
    AFTERNOON: ("thali", "biryani", "rice"),
    EVENING: ("chaat", "pakora", "roll"),
    NIGHT: ("biryani", "curry", "dosa"),
}

# The allowed suggestion requests, as complete normalized messages. Matching is exact: a
# message is a suggestion request only if, after lowercasing, punctuation removal and trailing
# politeness stripping (app.agent.text), the whole thing is one of these strings. Why exact and
# not "contains": a contains test classified "something nice with paneer" as a suggestion and
# seeded a seasonal dish search into a customer who had just named an ingredient, which is the
# expensive direction. Under exact matching every addition to this set is a deliberate product
# decision instead of a side effect of a substring.
SUGGESTION_PHRASES: Final[frozenset[str]] = frozenset(
    {
        "something nice",
        "something good",
        "something tasty",
        "anything good",
        "anything nice",
        "surprise me",
        "suggest something",
        "suggest something to eat",
        "suggest something to order",
        "suggest food",
        "suggest me something",
        "suggest me something to eat",
        "recommend something",
        "recommend me something",
        "what do you recommend",
        "what do you recommend to eat",
        "what would you suggest",
        "what should i eat",
        "anything you recommend",
        "whats good",
        "kuch acha",
        "kuch achha",
        "kuch acha batao",
        "kuch achha batao",
        "kuch tasty",
        "kuch bhi",
        "kuch suggest karo",
        "mujhe kuch suggest karo",
        "kya acha hai",
        "kya achha hai",
        "aaj kya khaun",
        "aaj kya khau",
        "mujhe kuch chahiye",
    }
)

# Terms tried before the unseeded call. Why three: every probe is a catalogue query, and the
# bound has to be visible in one place. With the final unseeded call, one suggestion search
# costs at most four tool executions instead of one.
SUGGESTION_PROBE_LIMIT: Final = 3


def is_vague_suggestion(text: str) -> bool:
    """True only when the whole message is one of the allowed suggestion requests.

    Why the whole message: the classification decides whether a seasonal search term is
    injected, so a false positive narrows a catalogue the customer had already steered. An
    exact match against SUGGESTION_PHRASES can only fire on a message that was written, in
    full, as a request for a suggestion, and everything else - every specific request, every
    question of another shape, every message this table has never seen - fails closed to
    "change nothing". Politeness is stripped first, so "suggest something to eat please"
    reaches the same entry as "suggest something to eat".
    """
    return " ".join(matcher_text(text)) in SUGGESTION_PHRASES



def suggestion_terms_for(text: str, context: dict[str, Any]) -> tuple[str, ...]:
    """The ordered terms a vague suggestion turn may seed, from an already built context.

    Why the context is passed in: a turn can straddle a bucket boundary, and the terms must
    describe the same moment the prompt does. One context per turn is captured at turn
    creation and reused everywhere, so this function never reads the clock.
    """
    if not is_vague_suggestion(text):
        return ()
    return BUCKET_SEARCH_TERMS[context["bucket"]]


def suggestion_terms(
    text: str, city: str | None, now: dt.datetime | None = None
) -> tuple[str, ...]:
    """Convenience form for a single call that has no turn context to reuse."""
    return suggestion_terms_for(text, time_of_day(city, now))
