"""AIDM-DES-018.2.3 — shared builders for the illumination tests (not a test module).

Purpose: Build small, exact, deterministic lit battles on the existing generic combat scaffolding, so each test states
         only the positions, lights and equipment it is about.
Usage:   fixture, allowance = lit_fixture(points, sources=(torch("t1", holder="exp-1"),))
         engine, source = lit_engine(fixture, allowance, targets, dice)
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial helpers.
"""
from __future__ import annotations

from dataclasses import replace

from aidm.combat.dice import FixedRollSource
from aidm.combat.engine import CombatCommand
from aidm.combat.session import CombatSessionService
from aidm.combat.state import Controller, EquipmentRef
from aidm.combat.test.test_party_plan import NarrationPolicy
from aidm.combat.test.test_target_reassessment import (OfferedOptionsTransport, PARTY_FIRST, FOES_FIRST, TIE, melee_scene)
from aidm.illumination.geometry import AMBIENT_DARKNESS
from aidm.illumination.ledger import LightSeed, LightState
from aidm.illumination.reference import LightingReference, migration_seed_reference
from aidm.illumination.runtime import ActorLightFacts, LightingScene, LightingSetup

__all__ = ["FOES_FIRST", "PARTY_FIRST", "TIE", "reference", "torch", "lantern", "light_spell", "lit_fixture", "lit_engine",
           "lit_service",
           "settle", "declare", "play_round", "rounds", "equip", "PARTY", "FOES"]

PARTY, FOES = "expedition", "wild-force"
_REFERENCE: LightingReference | None = None


def reference() -> LightingReference:
    """The reference built from the committed migration seed (TEST_ONLY origin, never a database read)."""
    global _REFERENCE
    if _REFERENCE is None:
        _REFERENCE = migration_seed_reference()
    return _REFERENCE


def torch(source_id="torch-1", *, holder=None, position=None, anchor=None, state=LightState.LIT, remaining=None,
          known=True, label="Torch"):
    return LightSeed(source_id, "TORCH", label, state, remaining, holder, anchor, position,
                     frozenset({PARTY}) if known else frozenset())


def lantern(source_id="lantern-1", *, holder=None, position=None, state=LightState.LIT, remaining=None, known=True):
    return LightSeed(source_id, "LANTERN", "Lantern", state, remaining, holder, None, position,
                     frozenset({PARTY}) if known else frozenset())


def light_spell(source_id="light-1", *, anchor=None, position=None, remaining=None, known=True):
    return LightSeed(source_id, "LIGHT_SPELL_CLERIC", "Light spell", LightState.LIT, remaining, None, anchor, position,
                     frozenset({PARTY}) if known else frozenset())


def equip(fixture, actor_id, *items, replace_items=False):
    """Add (or replace) equipped items for one actor, e.g. a shield or a two-handed weapon."""
    d = fixture.definition
    def patch(member):
        if member.encounter_actor_id != actor_id:
            return member
        kept = () if replace_items else member.equipped_items
        selected = next((i.item_ref for i in items if i.item_ref != "ordinary-shield"), member.selected_weapon_ref)
        return replace(member, equipped_items=kept + tuple(items),
                       **({"wielded_weapon_ref": selected} if selected != member.selected_weapon_ref else {}))
    party = replace(d.party, side=replace(d.party.side, members=tuple(patch(m) for m in d.party.side.members)))
    force = d.opposing_forces[0]
    force = replace(force, side=replace(force.side, members=tuple(patch(m) for m in force.side.members)))
    return replace(fixture, definition=replace(d, party=party, opposing_forces=(force,)))


def lit_fixture(points, *, sources=(), ambient=AMBIENT_DARKNESS, party=2, foes=2, human=("exp-0",), vision=None,
                hands=None, fuel=(), rates=(20, 15), diameters=None, hp=None, scene_ref="TEST-LIGHT"):
    """A generic open room with exact positions plus a reviewed lighting scene.

    vision maps actor id -> vision profile code (default HUMAN for the party, GOBLIN for the foes);
    hands maps actor id -> hands available (default 2 for everyone).
    """
    fixture, allowance = melee_scene(party, foes, points, human=human, rates=rates, diameters=diameters, hp=hp)
    vision = vision or {}
    hands = hands or {}
    facts = tuple(ActorLightFacts(a.encounter_actor_id,
                                  vision.get(a.encounter_actor_id, "HUMAN" if a.side_id == PARTY else "GOBLIN"),
                                  hands.get(a.encounter_actor_id, 2))
                  for a in fixture.definition.members)
    scene = LightingScene(scene_ref, ambient, tuple(sources), tuple(fuel), facts, "TEST_FIXTURE")
    return replace(fixture, lighting=LightingSetup(scene, reference())), allowance


def lit_service(fixture, allowance, *, dice=(*PARTY_FIRST, *([10] * 40)), **service_options):
    """The combat session service for one lit fixture, and its fixed roll source.

    service_options replace or add constructor arguments, e.g. conversation_agent=... for natural-language tests.
    """
    source = FixedRollSource(dice)
    options = {"whole_party": True, "party_plan_agent": OfferedOptionsTransport().agent(),
               "intent_policy": NarrationPolicy(), "roll_source_factory": lambda: source,
               "battle_fixtures": (fixture,), "movement_allowance_factory": allowance, **service_options}
    return CombatSessionService(**options), source


def lit_engine(fixture, allowance, *, dice=(*PARTY_FIRST, *([10] * 40)), session="lit-test"):
    """A fresh encounter engine at its first declaration boundary (no round accepted yet)."""
    svc, source = lit_service(fixture, allowance, dice=dice)
    return svc._fresh_encounter(session, fixture.fixture_id).engine, source


def settle(engine, targets, *, limit=40):
    """Run the accepted round's decisions as the session does until the round ends or the engine pauses."""
    decisions = []
    for i in range(limit):
        d = engine.next_decision()
        if d is None:
            return decisions
        target = d.resolved_target_id or targets.get(d.actor_id)
        assert target is None or target in d.allowed_targets, (d, target)
        engine.submit(CombatCommand(f"c{d.version}-{i}-{d.actor_id}", engine.session_id, d.actor_id, d.version, d.token,
                                    engine.declared_action(d.actor_id), target))
        decisions.append(d)
    raise AssertionError("the round did not settle")


def declare(engine, targets, *, moves=(), delayed=(), target_only=(), light_commands=(), light_dropped=()):
    """Accept one whole-party round: attack the named target, or HOLD when the target is None/absent.

    light_commands / light_dropped are what the autonomous planner hands the engine (typed LightProposals; see
    CombatEngine.accept_managed_round).
    """
    intents = tuple(
        engine.preflight_attack(
            a.encounter_actor_id, "ATTACK_MELEE" if targets.get(a.encounter_actor_id) else "HOLD",
            a.selected_weapon_ref if targets.get(a.encounter_actor_id) else None,
            delay_source="test.approved.inherent-delay" if a.encounter_actor_id in delayed else None,
            provenance="EXPLICIT" if a.controller is Controller.HUMAN else "AGENT")
        for a in engine.definition.members)
    engine.accept_managed_round(
        intents, {a.encounter_actor_id: targets.get(a.encounter_actor_id) for a in engine.definition.members},
        original_text="lighting test", correlation_id="lighting-test", moves=tuple(moves),
        target_only=frozenset(target_only), light_commands=tuple(light_commands), light_dropped=tuple(light_dropped))


def play_round(engine, targets, *, moves=(), target_only=()):
    """Declare and run one whole round to its end (or until the engine pauses). Returns the decisions taken."""
    declare(engine, targets, moves=moves, target_only=target_only)
    return settle(engine, targets)


def rounds(n):
    """Initiative faces for n rounds in which the party acts first (attack dice follow where a test needs them)."""
    return tuple(PARTY_FIRST for _ in range(n))
