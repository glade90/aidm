"""AIDM-DES-001.7.3: shared deterministic saving throw resolution.

Only the trusted caller decides that a saving throw is required. No spell,
monster, trap, condition, HP or time mutations occur here.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
from threading import RLock
from types import MappingProxyType
from typing import Callable
from uuid import uuid4

from aidm.combat.dice import DiceRoller, Die, RawDieResult


class SaveError(ValueError):
    """Fail closed; do not substitute a different profile, roll or effect."""


class SaveCategory(str, Enum):
    DEATH_RAY_POISON = "DEATH_RAY_POISON"
    MAGIC_WANDS = "MAGIC_WANDS"
    PARALYSIS_TURN_TO_STONE = "PARALYSIS_TURN_TO_STONE"
    DRAGON_BREATH = "DRAGON_BREATH"
    RODS_STAVES_SPELLS = "RODS_STAVES_SPELLS"


SAVE_TABLE_REF = "mentzer-basic-1983.dmrb.p49.saves.v1"
SAVE_BASE_RULES = "mentzer-basic-1983"
# Numeric facts transcribed from owner-held Mentzer Basic DMRB printed p49
# (combined PDF p119), cross-checked at starting level against PM p36.
# Order follows SaveCategory. No extrapolation beyond printed ranges.
# NM spells: DMRB p49=18 governs over PM p36=17 (owner RI-001 v1.0).
# 30 Nov 2026: owner confirms DMRB precedence over Players Manual.
_ROWS = MappingProxyType({
    "CLERIC": ((1, 4, (11, 12, 14, 16, 15)),),
    "DWARF": ((1, 3, (8, 9, 10, 13, 12)),),
    "ELF": ((1, 3, (12, 13, 13, 15, 15)),),
    "FIGHTER": ((1, 3, (12, 13, 14, 15, 16)),
                (4, 6, (10, 11, 12, 13, 14)),
                (7, 9, (8, 9, 10, 11, 12)),
                (10, 12, (6, 7, 8, 9, 10))),
    "HALFLING": ((1, 3, (8, 9, 10, 13, 12)),),
    "MAGIC_USER": ((1, 5, (13, 14, 13, 16, 15)),),
    "THIEF": ((1, 4, (13, 14, 13, 16, 15)),),
    "NORMAL_MAN": ((0, 0, (14, 15, 16, 17, 18)),),
})
_CLASSES = MappingProxyType({
    "C": "CLERIC", "CLERIC": "CLERIC", "D": "DWARF", "DWARF": "DWARF",
    "E": "ELF", "ELF": "ELF", "F": "FIGHTER", "FIGHTER": "FIGHTER",
    "H": "HALFLING", "HALFLING": "HALFLING", "M": "MAGIC_USER",
    "MU": "MAGIC_USER", "MAGICUSER": "MAGIC_USER", "T": "THIEF", "THIEF": "THIEF",
})


def _label(value, field, limit=128):
    if type(value) is not str or not value.strip() or len(value) > limit:
        raise SaveError(f"Invalid {field}")


@dataclass(frozen=True, slots=True)
class SaveProfile:
    class_id: str
    level: int
    original_ref: str


def normalize_save_profile(ref: str) -> SaveProfile:
    _label(ref, "save profile")
    # Existing catalogue F1/T1/NM; owner.SaveF1 and human.fighter.1 fixture
    # notation. Never derive save level from hit dice.
    value = ref.strip().upper()
    if value.startswith("OWNER.SAVE"):
        value = value[len("OWNER.SAVE"):]
    if value.startswith("HUMAN."):
        value = value[len("HUMAN."):]
    if value in ("NM", "NORMAL MAN", "NORMAL_MAN", "NORMAL.MAN", "NORMALMAN"):
        return SaveProfile("NORMAL_MAN", 0, ref)
    # Only explicit aliases and a positive level. Never strip a sign or a
    # monster HD modifier: F-1/F1-1 must not silently become F1/F11.
    match = re.fullmatch(r"([A-Z]+(?:[-_ .][A-Z]+)?)[ .]?([1-9][0-9]?)", value)
    if match is None:
        raise SaveError("Unsupported or missing save profile")
    name = re.sub(r"[-_ .]", "", match[1])
    if name not in _CLASSES:
        raise SaveError("Unsupported or missing save profile")
    return SaveProfile(_CLASSES[name], int(match[2]), ref)


@dataclass(frozen=True, slots=True)
class SaveThreshold:
    profile: SaveProfile
    category: SaveCategory
    target: int
    level_band: tuple[int, int]
    table_ref: str = SAVE_TABLE_REF
    interpretation_ref: str | None = None
    source_conflict_refs: tuple[str, ...] = ()


def lookup_save(profile_ref: str, category: SaveCategory) -> SaveThreshold:
    if not isinstance(category, SaveCategory):
        raise SaveError("Unsupported saving throw category")
    profile = normalize_save_profile(profile_ref)
    for lo, hi, values in _ROWS[profile.class_id]:
        if lo <= profile.level <= hi:
            target = values[tuple(SaveCategory).index(category)]
            if profile.class_id == "NORMAL_MAN" and category is SaveCategory.RODS_STAVES_SPELLS:
                return SaveThreshold(profile, category, target, (lo, hi),
                    interpretation_ref="RI-001-v1.0",
                    source_conflict_refs=("Mentzer Basic DMRB p49: 18 (governing)",
                                          "Mentzer Basic Players Manual p36: 17 (superseded)"))
            return SaveThreshold(profile, category, target, (lo, hi))
    raise SaveError("Save level outside reviewed printed table")


@dataclass(frozen=True, slots=True)
class SaveActor:
    actor_id: str
    save_profile_ref: str
    facts: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        _label(self.actor_id, "actor ID")
        _label(self.save_profile_ref, "save profile")
        _validate_facts(self.facts)


def _validate_facts(facts):
    if not isinstance(facts, tuple) or len(facts) > 64:
        raise SaveError("Expected immutable bounded facts")
    keys = set()
    for item in facts:
        if not isinstance(item, tuple) or len(item) != 2:
            raise SaveError("Invalid fact")
        key, value = item
        _label(key, "fact name")
        _label(value, "fact value", 1000)
        if key in keys:
            raise SaveError("Duplicate fact")
        keys.add(key)


@dataclass(frozen=True, slots=True)
class SaveGuidance:
    source_id: str
    text: str

    def __post_init__(self):
        _label(self.source_id, "rule source ID", 240)
        _label(self.text, "approved rule guidance", 8000)


@dataclass(frozen=True, slots=True)
class SaveContext:
    """Server-composed snapshot for a single potential save event.

    Distinct saves (including a later save against the same spell) need distinct
    request IDs. Replays must retain the original immutable context.
    """
    scope_id: str
    request_id: str
    correlation_id: str
    rules_profile_ref: str
    state_version: int
    event: str
    actors: tuple[SaveActor, ...]
    guidance: tuple[SaveGuidance, ...]
    facts: tuple[tuple[str, str], ...] = ()
    round_index: int | None = None
    base_rules: str = SAVE_BASE_RULES

    def __post_init__(self):
        _label(self.scope_id, "scope_id", 320)
        for name in ("request_id", "correlation_id", "rules_profile_ref"):
            _label(getattr(self, name), name)
        _label(self.event, "event", 2000)
        if self.base_rules != SAVE_BASE_RULES:
            raise SaveError("Unsupported saving throw ruleset")
        if (type(self.state_version) is not int or self.state_version < 0
                or (self.round_index is not None and
                    (type(self.round_index) is not int or self.round_index < 1))):
            raise SaveError("Invalid snapshot version or round")
        if (not isinstance(self.actors, tuple) or not 1 <= len(self.actors) <= 32
                or any(not isinstance(a, SaveActor) for a in self.actors)
                or len({a.actor_id for a in self.actors}) != len(self.actors)):
            raise SaveError("Invalid permitted saving throw actors")
        if (not isinstance(self.guidance, tuple) or not 1 <= len(self.guidance) <= 16
                or any(not isinstance(g, SaveGuidance) for g in self.guidance)
                or len({g.source_id for g in self.guidance}) != len(self.guidance)):
            raise SaveError("Invalid approved rule sources")
        _validate_facts(self.facts)

    @property
    def key(self):
        return self.scope_id, self.request_id


@dataclass(frozen=True, slots=True)
class SaveModifier:
    amount: int
    source_id: str
    reason: str

    def __post_init__(self):
        if type(self.amount) is not int or not -20 <= self.amount <= 20 or self.amount == 0:
            raise SaveError("Expected bounded nonzero signed integer modifier")
        _label(self.source_id, "modifier source", 240)
        _label(self.reason, "modifier reason", 500)


@dataclass(frozen=True, slots=True)
class SaveRequest:
    context: SaveContext
    actor_id: str
    save_profile_ref: str
    category: SaveCategory
    source_rule_ref: str
    reason: str
    modifiers: tuple[SaveModifier, ...] = ()

    def __post_init__(self):
        if not isinstance(self.context, SaveContext):
            raise SaveError("Expected approved save context")
        _label(self.actor_id, "target actor")
        _label(self.save_profile_ref, "target save profile")
        _label(self.reason, "save rationale", 500)
        actor = next((a for a in self.context.actors if a.actor_id == self.actor_id), None)
        if actor is None or actor.save_profile_ref != self.save_profile_ref:
            raise SaveError("Save target or profile is not authorised")
        if not isinstance(self.category, SaveCategory):
            raise SaveError("Unsupported saving throw category")
        sources = {g.source_id for g in self.context.guidance}
        if type(self.source_rule_ref) is not str or self.source_rule_ref not in sources:
            raise SaveError("Unknown saving throw source")
        if (not isinstance(self.modifiers, tuple) or len(self.modifiers) > 8
                or any(not isinstance(m, SaveModifier) or m.source_id not in sources
                       for m in self.modifiers)
                or len({m.source_id for m in self.modifiers}) != len(self.modifiers)):
            raise SaveError("Unknown or duplicate saving throw modifier")


@dataclass(frozen=True, slots=True)
class SaveReceipt:
    request: SaveRequest
    threshold: SaveThreshold
    raw_roll: RawDieResult
    modifier_total: int
    modified_total: int
    success: bool


class SavingThrowTool:
    """Deterministic shared tool, independent of the Combat Agent or model.

    Inject the existing raw DiceRoller and a trusted actor-to-d20 selector.
    A failed/uncertain dice attempt is never automatically rerolled.
    """
    def __init__(self, roller: DiceRoller, die_for_actor: Callable[[str], Die]):
        if not isinstance(roller, DiceRoller) or not callable(die_for_actor):
            raise SaveError("Explicit raw roller and d20 selector required")
        self._roller = roller
        self._die_for_actor = die_for_actor
        self._lock = RLock()
        self._attempts: dict[tuple[str, str], SaveRequest] = {}
        self._receipts: dict[tuple[str, str], SaveReceipt] = {}

    def resolve(self, request: SaveRequest) -> SaveReceipt:
        if not isinstance(request, SaveRequest):
            raise SaveError("Expected typed save request")
        key = request.context.key
        with self._lock:
            if key in self._attempts:
                if self._attempts[key] != request:
                    raise SaveError("Conflicting save replay")
                if key not in self._receipts:
                    raise SaveError("Previous dice attempt uncertain; investigate")
                return self._receipts[key]
            threshold = lookup_save(request.save_profile_ref, request.category)
            try:
                die = self._die_for_actor(request.actor_id)
            except Exception:
                raise SaveError("No approved saving throw die") from None
            if not isinstance(die, Die) or die.sides != 20:
                raise SaveError("Saving throw requires selected d20")
            total = sum(m.amount for m in request.modifiers)
            self._attempts[key] = request
            try:
                raw = self._roller.roll(die, roll_id=f"save-{uuid4().hex}",
                                        correlation_id=request.context.correlation_id)
            except Exception:
                raise SaveError("Saving throw dice attempt failed; investigate") from None
            modified = raw.face + total
            # PM p23: equal or greater succeeds. No invented natural-roll rule.
            receipt = SaveReceipt(request, threshold, raw, total, modified,
                                  modified >= threshold.target)
            self._receipts[key] = receipt
            return receipt

    def journal(self) -> tuple[SaveReceipt, ...]:
        with self._lock:
            return tuple(self._receipts.values())
