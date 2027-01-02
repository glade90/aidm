"""DES-001.4.1 — immutable source-backed spell and known-book read boundary.
No cast, preparation, SQL mutation or independent spell catalogue lives here.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Mapping

from aidm.catalogue import (
    CatalogueError, RowReader, SPELL_GROUP_SQL, SPELL_VERSION_SQL,
    SPELL_CHARACTER_SQL, SPELL_BOOK_SQL, _SPELL_COLS, _BOOK_COLS,
    _bit, _date, _fields, _id, _int, _text, _character_name, _spell_class,
)


@dataclass(frozen=True, slots=True)
class SpellKey:
    record_date: str
    ruleset: str
    spell_class: str
    level: int
    code: str

    def __post_init__(self):
        if self.record_date != _date(self.record_date):
            raise CatalogueError("Invalid spell version")
        _id(self.ruleset, "RulesetCode")
        _spell_class(self.spell_class)
        _int(self.level, "SpellLevel", minimum=1, maximum=9)
        _id(self.code, "SpellCode")

    @property
    def logical(self):
        return self.ruleset, self.spell_class, self.level, self.code


@dataclass(frozen=True, slots=True)
class SpellDefinition:
    key: SpellKey
    active: bool
    name: str
    list_position: int
    range_text: str
    range_feet: int | None
    duration_text: str
    duration_turns: int | None
    duration_rounds: int | None
    effect_text: str
    damage_healing_text: str | None
    saving_throw_text: str | None
    reversible_in_expert: bool
    rules_markdown: str
    source_reference: str


@dataclass(frozen=True, slots=True)
class CharacterKey:
    name: str
    record_date: str

    def __post_init__(self):
        _character_name(self.name)
        if self.record_date != _date(self.record_date):
            raise CatalogueError("Invalid character version")


@dataclass(frozen=True, slots=True)
class SpellbookEntry:
    record_date: str
    character: CharacterKey
    definition: SpellDefinition
    acquisition_method: str
    learned_on: str | None
    adventure_code: str | None
    expedition_number: int | None
    description: str | None
    notes_markdown: str | None


@dataclass(frozen=True, slots=True)
class Spellbook:
    character: CharacterKey
    entries: tuple[SpellbookEntry, ...]

    @property
    def known_keys(self) -> frozenset[SpellKey]:
        return frozenset(e.definition.key for e in self.entries)


def _definition(row: Mapping[str, Any]) -> SpellDefinition:
    _fields(row, _SPELL_COLS)
    key = SpellKey(_date(row["RecordDate"]), row["RulesetCode"],
                   row["SpellClass"], row["SpellLevel"], row["SpellCode"])
    def opt_int(name, minimum):
        return None if row[name] is None else _int(row[name], name, minimum=minimum, maximum=32767)
    def opt_text(name):
        return _text(row[name], name, nullable=True)
    return SpellDefinition(
        key, _bit(row["Active"], "Active"), _text(row["SpellName"], "SpellName"),
        _int(row["ListPosition"], "ListPosition", minimum=1, maximum=99),
        _text(row["RangeText"], "RangeText"), opt_int("RangeFeet", 0),
        _text(row["DurationText"], "DurationText"), opt_int("DurationTurns", 1),
        opt_int("DurationRounds", 1), _text(row["EffectText"], "EffectText"),
        opt_text("DamageHealingText"), opt_text("SavingThrowText"),
        _bit(row["ReversibleInExpert"], "ReversibleInExpert"),
        _text(row["RulesMarkdown"], "RulesMarkdown"),
        _text(row["SourceReference"], "SourceReference"),
    )


class SpellCatalogue:
    def __init__(self, query: RowReader, *, rulesets=frozenset({"MentzerBECMI"})):
        if not callable(query) or not rulesets:
            raise CatalogueError("Missing spell provider")
        self._query, self._rulesets = query, frozenset(rulesets)

    def active_group(self, ruleset: str, spell_class: str, level: int) -> tuple[SpellDefinition, ...]:
        _id(ruleset, "RulesetCode")
        _spell_class(spell_class)
        _int(level, "SpellLevel", minimum=1, maximum=9)
        if ruleset not in self._rulesets:
            raise CatalogueError("Unsupported spell ruleset")
        group = tuple(_definition(row) for row in self._query(SPELL_GROUP_SQL, (ruleset, spell_class, level)))
        if not group or len(group) > 99:
            raise CatalogueError("Spell group missing or invalid")
        if (any(not s.active or s.key.logical[:3] != (ruleset, spell_class, level) for s in group)
                or len({s.key.logical for s in group}) != len(group)
                or len({s.list_position for s in group}) != len(group)):
            raise CatalogueError("Ambiguous or inconsistent spell group")
        return tuple(sorted(group, key=lambda s: s.list_position))

    def resolve(self, key: SpellKey) -> SpellDefinition:
        if not isinstance(key, SpellKey):
            raise CatalogueError("Explicit spell version required")
        # Verify uniqueness of the active logical key before the exact pinned read.
        matches = [s for s in self.active_group(*key.logical[:3]) if s.key == key]
        if len(matches) != 1:
            raise CatalogueError("Spell version missing or inactive")
        rows = self._query(SPELL_VERSION_SQL, (*key.logical, key.record_date))
        if len(rows) != 1 or _definition(rows[0]) != matches[0]:
            raise CatalogueError("Spell version changed or inconsistent")
        return matches[0]

    def spellbook(self, character_name: str) -> Spellbook:
        name = _character_name(character_name)
        rows = self._query(SPELL_CHARACTER_SQL, (name,))
        if len(rows) != 1:
            raise CatalogueError("Character missing or ambiguous")
        row = rows[0]
        _fields(row, ("RecordDate", "CharacterName", "Active"))
        if row["CharacterName"] != name or not _bit(row["Active"], "Active"):
            raise CatalogueError("Wrong active character")
        character = CharacterKey(name, _date(row["RecordDate"]))
        book = []
        seen = set()
        for entry in self._query(SPELL_BOOK_SQL, (name,)):
            _fields(entry, _BOOK_COLS + ("VerifiedCharacterName", "VerifiedCharacterRecordDate"))
            if (entry["CharacterName"] != name or not _bit(entry["Active"], "Active")
                    or entry["VerifiedCharacterName"] != name
                    or _date(entry["VerifiedCharacterRecordDate"]) != _date(entry["CharacterRecordDate"])):
                raise CatalogueError("Wrong or unverified spellbook character")
            key = SpellKey(_date(entry["SpellRecordDate"]), entry["RulesetCode"],
                           entry["SpellClass"], entry["SpellLevel"], entry["SpellCode"])
            if key.logical in seen:
                raise CatalogueError("Duplicate active spellbook membership")
            seen.add(key.logical)
            acquisition = entry["AcquisitionMethod"]
            if acquisition not in ("StartingTeacher", "LevelTeacher", "CopiedScroll", "DMGranted", "Other"):
                raise CatalogueError("Invalid acquisition method")
            adventure = _text(entry["AcquisitionAdventureCode"], "Adventure", nullable=True)
            expedition = entry["AcquisitionExpeditionNumber"]
            if expedition is not None:
                _int(expedition, "Expedition", minimum=1, maximum=2147483647)
                if not adventure:
                    raise CatalogueError("Missing acquisition adventure")
            book.append(SpellbookEntry(
                _date(entry["RecordDate"]), CharacterKey(name, _date(entry["CharacterRecordDate"])),
                self.resolve(key), acquisition,
                None if entry["LearnedOn"] is None else _date(entry["LearnedOn"]),
                adventure, expedition,
                _text(entry["SpellbookDescription"], "Description", nullable=True),
                _text(entry["NotesMarkdown"], "NotesMarkdown", nullable=True),
            ))
        return Spellbook(character, tuple(sorted(book, key=lambda e: e.definition.key.logical)))


_SEED = Path(__file__).resolve().parents[1] / "Database/tables/inserts/Spells_Mentzer_Basic_L1_Insert.sql"
_SEED_VALUE = re.compile(r"\s*(?:N'((?:[^']|'')*)'|(NULL|\d+))\s*(,|\))")


def seed_definitions(spell_class: str = "Magic-User") -> tuple[SpellDefinition, ...]:
    """The committed, approved catalogue seed as definitions. TEST ONLY: a reviewed battle reads PEQUOD instead."""
    text = _SEED.read_text(encoding="utf-8-sig")
    created = re.search(r"^Created\s*:\s*(\d{4}-\d\d-\d\d)", text, re.MULTILINE)[1]
    rows = []
    for start in re.finditer(r"\(N'" + re.escape(spell_class) + r"', \d", text):
        at, values = start.start() + 1, []
        while True:
            found = _SEED_VALUE.match(text, at)
            quoted, plain, end = found.groups()
            values.append(quoted.replace("''", "'") if quoted is not None else None if plain == "NULL" else int(plain))
            at = found.end()
            if end == ")":
                break
        cls, position, code, name, reach, feet, lasts, turns, rounds, effect, damage, save, reverse, rules, source = values
        rows.append(SpellDefinition(SpellKey(created, "MentzerBECMI", cls, 1, code), True, name, position, reach, feet,
                                    lasts, turns, rounds, effect, damage, save, bool(reverse), rules, source))
    return tuple(sorted(rows, key=lambda s: s.list_position))


# Capability metadata, NOT a second spell catalogue or effect implementation.
# Only this reviewed first increment is eligible for synthetic Combat input.
PLANNED_COMBAT_CODES = frozenset({
    "CHARM_PERSON", "LIGHT", "MAGIC_MISSILE", "PROTECTION_FROM_EVIL", "SHIELD", "SLEEP",
})


def planned_combat(key: SpellKey) -> bool:
    return key.logical[:3] == ("MentzerBECMI", "Magic-User", 1) and key.code in PLANNED_COMBAT_CODES


@dataclass(frozen=True, slots=True)
class SelectedSpellRules:
    definition: SpellDefinition
    interpretation_ref: str | None = None
    selected_duration_turns: int | None = None
    base_square_feet: tuple[int, int] | None = None
    overlay_ref: str | None = None
    selected_radius_feet: float | None = None


def select_rules(definition: SpellDefinition, *, sleep_circle: bool = False) -> SelectedSpellRules:
    """Separate owner-approved ruling/overlay; never edit the SQL source DTO."""
    key = definition.key
    if key.logical == ("MentzerBECMI", "Magic-User", 1, "MAGIC_MISSILE"):
        if definition.duration_rounds != 1 or "1 turn" not in definition.duration_text:
            raise CatalogueError("Magic Missile source conflict requires review")
        return SelectedSpellRules(definition, "DES-001.4.1:OWNER-2026-11-21:MISSILE-TURN-v1", 1)
    if key.logical == ("MentzerBECMI", "Magic-User", 1, "SLEEP"):
        if definition.range_feet != 240 or "40' x 40'" not in definition.effect_text:
            raise CatalogueError("Sleep source footprint requires review")
        return SelectedSpellRules(definition, base_square_feet=(40,40),
                                  overlay_ref="HR-001:v1:OWNER-2026-11-21" if sleep_circle else None,
                                  selected_radius_feet=22.5 if sleep_circle else None)
    return SelectedSpellRules(definition)
