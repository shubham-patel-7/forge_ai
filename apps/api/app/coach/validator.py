"""Output validator (SRS COA-1): every number in an LLM reply must come from the turn's tool
results or the user's own message. Anything else is treated as invented and the reply is
replaced by the rules coach's answer."""

import re
from collections.abc import Iterable
from typing import Any

VALIDATOR_VERSION = "numbers-1"

# Thousands separators are removed first, so "2,350" reads as 2350.
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}\b)")
# Small counts ("one next step", list numbering) carry no user data.
FREE = frozenset({0.0, 1.0, 2.0, 3.0})


def numbers_in(text: str) -> list[float]:
    return [float(m) for m in _NUMBER.findall(_THOUSANDS.sub("", text))]


def _walk(value: Any) -> Iterable[float]:
    if isinstance(value, bool):
        return
    if isinstance(value, int | float):
        yield float(value)
    elif isinstance(value, str):
        yield from numbers_in(value)
    elif isinstance(value, dict):
        for v in value.values():
            yield from _walk(v)
    elif isinstance(value, list | tuple):
        for v in value:
            yield from _walk(v)


def allowed(sources: Iterable[Any]) -> set[float]:
    """Each source number, plus its whole and one-decimal roundings."""
    out: set[float] = set(FREE)
    for n in (n for s in sources for n in _walk(s)):
        out |= {n, float(round(n)), round(n, 1)}
    return out


def check(reply: str, sources: Iterable[Any]) -> list[float]:
    """Numbers in the reply that no source supports. Empty means the reply passes."""
    ok = allowed(sources)
    return [n for n in numbers_in(reply) if n not in ok]
