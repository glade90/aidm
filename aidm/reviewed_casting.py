"""AIDM-DES-001.4.2 — give the reviewed battles their casters, from the approved database records alone.

Purpose: A trusted startup step, like the reviewed lighting. For each battle in which a character has a prepared spell it
         reads the spells, that character's own spellbook and the creatures' records, and freezes them with the battle.
Usage:   fixtures, lines = attach_reviewed_casting(reader, fixtures, acceptance_test=settings.spell_lab)
Change Log: 2026-12-28 COSTA — first version.
            2027-01-02 COSTA — the five party-of-four test battles draw the caster's spells at random.

Read-only, through the existing allow-listed queries, and only before play. It fails closed: a missing or contradictory
record leaves every battle without casting and one line says why. The prepared spells are the ones the private review names.
A test battle that asks for spells at random (BattleFixture.spells_at_random) gets a test spell book instead: the
character's own, with every spell that can be cast in combat added. Nothing is written anywhere.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace

from aidm.catalogue import CatalogueError, MonsterCatalogue
from aidm.combat.casting import CasterSetup, CastingSetup
from aidm.combat.rules_reference import class_level_parts, effective_ability_score
from aidm.combat.spell_rules import CreatureKind, Ruling
from aidm.combat.state import Origin
from aidm.prompt_registry import is_approved
from aidm.spell_catalogue import Spellbook, SpellbookEntry, SpellCatalogue, planned_combat
from aidm.spell_handoff import PreparedInstance

_GROUP = ("MentzerBECMI", "Magic-User", 1)
_TARGET = "SPELL_MU_L1_"


def spell_rulings(profile) -> tuple[tuple[str, Ruling], ...]:
    """The decisions about these spells that this battle's approved rules profile selects. An unknown kind is refused."""
    found = []
    for d in (d for d in profile.decisions if d.target.startswith(_TARGET)):
        ref, value = f"{d.rule_id}@{d.revision}", d.selected_value
        if d.property_code == "DURATION" and set(value) == {"turns"} and type(value["turns"]) is int:
            ruling = Ruling.lasts(ref, value["turns"])
        elif d.property_code == "AREA_SHAPE" and set(value) == {"shape", "radius_ft"} and value["shape"] == "CIRCLE":
            ruling = Ruling.circle(ref, value["radius_ft"])
        else:
            raise CatalogueError("A selected spell decision cannot be administered")
        found.append((d.target.removeprefix(_TARGET), ruling))
    return tuple(found)


def _character(actor) -> CreatureKind:
    race, cls, level = class_level_parts(actor.class_level_ref)
    who = race if race == cls else f"{race} {cls.lower()}"
    # A first-level character counts as one Hit Die. No other level is reviewed, so the referee must settle it.
    return CreatureKind(actor.encounter_actor_id, f"{who}, level {level}", "1" if level == 1 else None,
                        "An adventurer.", effective_ability_score(actor, "INT")[0])


def _test_book(book: Spellbook, spells) -> Spellbook:
    """The character's own book with these spells added, for one test battle."""
    own = {k.code for k in book.known_keys}
    return replace(book, entries=(*book.entries, *(
        SpellbookEntry(s.key.record_date, book.character, s, "Other", None, None, None, None, "Test battle only")
        for s in spells if s.key.code not in own)))


def casting_setup(reader: Callable, fixture) -> CastingSetup | None:
    """Everything spells need in this battle, or None when nobody in it has a prepared spell."""
    definition = fixture.definition
    casters = tuple(a for a in definition.party.members if a.prepared_spells)
    if not casters:
        return None
    catalogue, monsters = SpellCatalogue(reader), MonsterCatalogue(reader)
    kinds, kind_of, setups = {}, [], []
    for actor in definition.members:
        if actor.origin is Origin.CREATURE:
            _, ruleset, code, version = actor.source_ref.split(":")
            kind = kinds.get(code.casefold())
            if kind is None:
                record = monsters.resolve(ruleset, code, record_date=version)
                kind = CreatureKind(code.casefold(), record.monster_name, record.hit_dice_text,
                                    f"{record.general_description}\n{record.special_attacks_features}")
        else:
            kind = _character(actor)
        kinds[kind.kind_id] = kind
        kind_of.append((actor.encounter_actor_id, kind.kind_id))
    spells = catalogue.active_group(*_GROUP)
    for actor in casters:
        book, ident, codes = catalogue.spellbook(actor.display_name), actor.encounter_actor_id, actor.prepared_spells
        if fixture.spells_at_random:
            castable = tuple(s for s in spells if planned_combat(s.key))
            book, codes = _test_book(book, castable), tuple(s.key.code for s in castable)
        known = {k.code: k for k in book.known_keys if k.logical[:3] == _GROUP}
        if not set(codes) <= set(known):
            raise CatalogueError("A prepared spell is not in the character's spellbook")
        setups.append(CasterSetup(ident, class_level_parts(actor.class_level_ref)[2], book, tuple(
            PreparedInstance(f"{ident}.prepared.{n}", known[c]) for n, c in enumerate(codes, 1)),
            expedition_id=fixture.fixture_id, drawn=fixture.spells_at_random))
    return CastingSetup(spells, tuple(setups), tuple(kinds.values()), tuple(kind_of),
                        spell_rulings(fixture.movement_snapshot.profile))


def attach_reviewed_casting(reader: Callable, fixtures: Iterable, *, acceptance_test: bool) -> tuple[tuple, tuple[str, ...]]:
    """(battles, console lines). Never raises; without approved spell texts or the test opt-in nothing is read."""
    fixtures = tuple(fixtures)
    if not is_approved("CB-11") and not acceptance_test:
        return fixtures, ("SPELLCASTING NOT ACTIVE: the spell texts (CB-11) wait for the owner's approval; "
                          "battles play without casting.",)
    try:
        setups = tuple(casting_setup(reader, f) if f.movement_snapshot is not None else None for f in fixtures)
    except Exception as exc:        # an outage, a missing record or a contradiction: all the same answer
        why = f": {exc}" if isinstance(exc, CatalogueError) else ""
        return fixtures, (f"SPELLCASTING NOT ACTIVE: the spell records could not be used ({type(exc).__name__}{why}); "
                          "battles play without casting.",)
    lines = [f"  {f.fixture_id}: " + ", ".join(
        f"{c.actor_id} ({f'{c.drawn} drawn at each start from ' if c.drawn else ''}{', '.join(p.spell.code for p in c.prepared)})"
        for c in s.casters) for f, s in zip(fixtures, setups) if s is not None]
    head = (f"SPELLCASTING ACTIVE{'' if is_approved('CB-11') else ' FOR ACCEPTANCE TESTING ONLY (AIDM_SPELL_LAB)'}: "
            f"{len(lines)} of {len(fixtures)} battles have a caster")
    return tuple(replace(f, casting=s) if s is not None else f for f, s in zip(fixtures, setups)), (head, *lines)
