"""DES-001.7.14 immutable versioned monster attack reference; no SQL or LLM."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from types import MappingProxyType
from typing import Mapping
import re

from .hit_chart_fixture import TEST_ONLY_ROWS

BAND_LABELS = ("up to 1", "1+ to 2", "2+ to 3", "3+ to 4", "4+ to 5",
               "5+ to 6", "6+ to 7", "7+ to 8", "8+ to 9", "9+ to 11",
               "11+ to 13", "13+ to 15", "15+ to 17", "17+ and up")
_UPPER = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 13, 15, 17)
RULESET = "MentzerBECMI"
KEYS = frozenset((b, ac) for b in range(1, 15) for ac in range(-6, 10))
SOURCE_VERSION = "2026-11-29"
_HD = re.compile(r"([1-9][0-9]{0,5})(?:\s*([+-])\s*([1-9][0-9]{0,5}))?\Z")
_FRACTION = re.compile(r"([1-9][0-9]{0,5})\s*/\s*([1-9][0-9]{0,5})\Z")


class HitChartError(ValueError):
    """Safe validation/lookup failure."""


def normalize_hit_dice(value: str | None) -> int:
    """Integer HD is inclusive; positive pips move above that integer boundary.
    Negative pips remain below that boundary; pips are not whole dice.
    Proper fractions are up to 1; ranges, HP-only and unknown notation fail.
    Trailing asterisks are printed special-ability/XP annotations, not HD.
    Ignore them ONLY in this lookup; the original encounter HD expression,
    special-ability metadata and separate mechanics gates are not modified.
    Legacy owner.HD1..4 are explicit synthetic fixture notation aliases.
    """
    if not isinstance(value, str) or len(value) > 40:
        raise HitChartError("Missing or invalid monster Hit Dice")
    text = value.strip().replace("−", "-")
    # Compatibility for the four owner-authored legacy test HD tokens.
    # The number is supplied by the encounter, never derived from species.
    if re.fullmatch(r"owner\.HD[1-4]", text):
        text = text.removeprefix("owner.HD")
    else:
        # Remove only a contiguous trailing star suffix from the local
        # lookup text. The complete base expression must still match the
        # existing numeric grammar; embedded stars or other prose fail.
        text = re.sub(r"\s*\*+\Z", "", text)
    fraction = _FRACTION.fullmatch(text)
    if fraction:
        numerator, denominator = map(int, fraction.groups())
        if numerator < denominator:
            return 1
        raise HitChartError("Unsupported fractional Hit Dice")
    match = _HD.fullmatch(text)
    if not match:
        raise HitChartError("Unsupported monster Hit Dice notation")
    whole = int(match[1])
    sign = match[2]
    if sign == "-" and int(match[3]) >= whole * 8:
        raise HitChartError("Nonpositive monster Hit Dice maximum")
    boundary = whole + (1 if sign == "+" else 0)
    return next((i for i, upper in enumerate(_UPPER, 1) if boundary <= upper), 14)


def version_date(value: object) -> str:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise HitChartError("Invalid chart RecordDate")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise HitChartError("Invalid chart RecordDate") from None


@dataclass(frozen=True, slots=True)
class MonsterHitChart:
    record_date: str
    source_reference: str
    rolls: Mapping[tuple[int, int], int]
    approved: bool

    def __post_init__(self) -> None:
        if not isinstance(self.record_date, str) or version_date(self.record_date) != self.record_date:
            raise HitChartError("Invalid chart version")
        if (not isinstance(self.source_reference, str) or not self.source_reference.strip()
                or len(self.source_reference) > 300 or type(self.approved) is not bool
                or not isinstance(self.rolls, Mapping)):
            raise HitChartError("Invalid chart metadata")
        if (set(self.rolls) != KEYS or any(
                type(b) is not int or type(ac) is not int or type(v) is not int or not 2 <= v <= 20
                for (b, ac), v in self.rolls.items())):
            raise HitChartError("Incomplete or malformed monster attack chart")
        object.__setattr__(self, "rolls", MappingProxyType(dict(self.rolls)))

    def lookup(self, hd: str | None, ac: int) -> tuple[int, str]:
        if type(ac) is not int or not -6 <= ac <= 9:
            raise HitChartError("Defender AC outside published monster chart")
        band = normalize_hit_dice(hd)
        origin = "APPROVED" if self.approved else "TEST_ONLY"
        return self.rolls[(band, ac)], f"BASIC83-MONSTER-HIT:{self.record_date}:{origin}:B{band:02d}"

    def supports(self, hd: str | None) -> bool:
        try:
            self.lookup(hd, 9)
            return True
        except HitChartError:
            return False


@lru_cache(maxsize=1)
def synthetic_hit_chart() -> MonsterHitChart:
    """Explicit synthetic harness reference, never a failed-live-load fallback."""
    return MonsterHitChart(
        SOURCE_VERSION, "TEST_ONLY owner image transcription 2026-11-29",
        {(b, 9-i): roll for b, row in enumerate(TEST_ONLY_ROWS, 1)
         for i, roll in enumerate(row)}, False,
    )
