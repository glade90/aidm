"""AIDM-DES-018.2.3 — game-mode policy: what exploration, encounter and combat permit, consume and cost.

Purpose: Prove the mode rules are DATA (one table, immutable, flagged HOUSE_ASSUMPTION until the rules owner signs them
         off), that only combat has a declaration boundary and a per-round action budget, that a drop is free, that no
         mode charges clock time, and that a combat allowance can never outlive the game second it was granted.
Usage:   python -m pytest aidm/bookkeeper/test/test_bookkeeper_modes.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 integration: new.
"""
from __future__ import annotations

import pytest

from aidm.bookkeeper.modes import (
    MODE_RULES, CombatFacts, GameMode, RoundLatch, charge, consumes_action, permit,
)
from aidm.illumination.ledger import CommandKind

COMBAT = MODE_RULES[GameMode.COMBAT]
EXPLORING = MODE_RULES[GameMode.EXPLORATION]
ENCOUNTER = MODE_RULES[GameMode.ENCOUNTER]
BOUNDARY = CombatFacts("enc-1", 1, True)


def test_every_game_mode_has_its_rules_as_immutable_data_and_none_charges_clock_time():
    assert set(MODE_RULES) == set(GameMode)
    assert {r.time_cost_seconds for r in MODE_RULES.values()} == {0}, "the GameClock moves only on verified events"
    assert {r.basis for r in MODE_RULES.values()} == {"HOUSE_ASSUMPTION"}
    with pytest.raises(TypeError):
        MODE_RULES[GameMode.COMBAT] = EXPLORING                                          # type: ignore[index]
    with pytest.raises(AttributeError):
        COMBAT.one_action_per_round = False                                              # type: ignore[misc]


def test_only_combat_has_a_declaration_boundary_and_a_per_round_action_budget():
    assert [r.requires_declaration_boundary for r in (EXPLORING, ENCOUNTER, COMBAT)] == [False, False, True]
    assert [r.one_action_per_round for r in (EXPLORING, ENCOUNTER, COMBAT)] == [False, False, True]
    assert [r.time_may_pass for r in (EXPLORING, ENCOUNTER, COMBAT)] == [True, False, False]
    assert COMBAT.free_kinds == frozenset({CommandKind.DROP})
    assert all(r.summary for r in MODE_RULES.values())


def test_permission_in_combat_needs_the_round_context_the_boundary_and_the_right_encounter():
    latch = RoundLatch("enc-1")
    assert permit(COMBAT, None, latch).code == "COMBAT_CONTEXT_MISSING"
    assert permit(COMBAT, BOUNDARY, None).code == "COMBAT_CONTEXT_MISSING"
    assert permit(COMBAT, CombatFacts("enc-2", 1, True), latch).code == "WRONG_ENCOUNTER"
    refused = permit(COMBAT, CombatFacts("enc-1", 1, False), latch)
    assert (refused.allowed, refused.code) == (False, "NOT_AT_DECLARATION_BOUNDARY")
    assert permit(COMBAT, BOUNDARY, latch).allowed


@pytest.mark.parametrize("rules", [EXPLORING, ENCOUNTER])
def test_outside_combat_nothing_needs_a_boundary_a_latch_or_a_round(rules):
    assert permit(rules, None, None).allowed
    assert charge(rules, None, None, CommandKind.IGNITE, "pc", 100).allowed
    assert not any(consumes_action(rules, kind) for kind in CommandKind)


def test_in_combat_every_kind_but_a_drop_consumes_the_actors_action():
    assert {kind for kind in CommandKind if consumes_action(COMBAT, kind)} == {
        CommandKind.IGNITE, CommandKind.EXTINGUISH, CommandKind.PICK_UP, CommandKind.TRANSFER, CommandKind.REFUEL}


def test_the_budget_is_charged_per_actor_and_per_round_and_a_drop_is_free():
    latch = RoundLatch("enc-1")
    assert charge(COMBAT, BOUNDARY, latch, CommandKind.IGNITE, "pc", 100).allowed
    latch.spend(1, "pc", "IGNITE", 100)
    again = charge(COMBAT, BOUNDARY, latch, CommandKind.EXTINGUISH, "pc", 100)
    assert (again.allowed, again.code) == (False, "ACTION_ALREADY_USED")
    assert charge(COMBAT, BOUNDARY, latch, CommandKind.DROP, "pc", 100).allowed, "a voluntary drop is free"
    assert charge(COMBAT, BOUNDARY, latch, CommandKind.IGNITE, "ally", 100).allowed, "per actor, not per side"
    assert charge(COMBAT, CombatFacts("enc-1", 2, True), latch, CommandKind.IGNITE, "pc", 100).allowed, "next round"
    assert latch.used_in_round(1, 100) == {"pc": "IGNITE"} and latch.used_in_round(2, 100) == {}


def test_an_allowance_never_outlives_the_game_second_it_was_granted():
    latch = RoundLatch("enc-1")
    latch.spend(1, "pc", "IGNITE", 100)
    assert latch.used(1, "pc", 100) == "IGNITE"
    assert latch.used(1, "pc", 101) is None, "any game time that passes voids the allowance"
    assert charge(COMBAT, BOUNDARY, latch, CommandKind.EXTINGUISH, "pc", 700).allowed
    assert latch.entries() == ((1, "pc", "IGNITE", 100),)
    latch.clear()
    assert latch.entries() == ()


@pytest.mark.parametrize("args", [("", 1, True), ("enc", 0, True), ("enc", 1.5, True), ("enc", 1, "yes"), (None, 1, True)])
def test_combat_facts_are_validated(args):
    with pytest.raises(ValueError):
        CombatFacts(*args)


def test_a_latch_needs_an_encounter():
    with pytest.raises(ValueError):
        RoundLatch("")
