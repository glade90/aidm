"""AIDM-DES-018.2.3 — light composed into the allied-awareness observation rule (DES-004.3.13, PR #115).

Purpose: Prove that `CombatEngine.actor_observes` — the single observer's current verified perception that the
         allied-awareness projection is built on — now requires the observer's own sight (light, daylight or
         infravision) as well as geometric line of sight; that the party still shares what any member observes; and
         that the model's planning packet therefore labels a sighting DIRECT only for the actor that makes it, lists an
         ally standing in the dark as UNOBSERVED rather than seen, and never reports a sight the observer cannot have.
Usage:   python -m pytest aidm/illumination/test/test_illumination_awareness.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial tests (written after main took PR #115).

Names are generic ("Explorer N" for the party, "Creature N" for the opposition). Layout: one party torch at the origin
(30 ft); a lit foe and a lit ally close to it; a second ally (a darkvision-capable dwarf) and a second foe in the dark
with clear lines of sight, so every difference below is the light and never the geometry.
"""
from __future__ import annotations

from aidm.combat.party_plan import plan_context
from aidm.illumination.geometry import BASIS_INFRAVISION
from aidm.illumination.test.lighting_support import torch
from aidm.illumination.test.test_illumination_engine import room

POINTS = {
    "exp-0": (0.0, 0.0),      # the torch bearer (human vision)
    "exp-1": (50.0, 10.0),    # an ally in the dark, 50 ft from the torch, with infravision
    "exp-2": (20.0, 20.0),    # an ally inside the torch light (28.3 ft), human vision
    "wild-0": (10.0, -10.0),  # a foe inside the torch light (14.1 ft)
    "wild-1": (70.0, 30.0),   # a foe in the dark (76 ft from the torch), 28.3 ft from the dwarf
}


def dark_room():
    engine = room(POINTS, sources=(torch("t1", holder="exp-0"),), party=3, vision={"exp-1": "DWARF"})
    # The scene must not hide the contrast behind geometry: every pair below has a clear line of sight.
    facts = engine.spatial_provider.get_facts
    for observer, target in (("exp-0", "wild-1"), ("exp-0", "exp-1"), ("exp-1", "wild-1"), ("exp-2", "exp-1")):
        assert facts(observer, target).has_line_of_sight is True, (observer, target)
    return engine


def test_an_observer_observes_only_what_it_can_see_by_light_or_infravision_not_by_line_of_sight_alone():
    engine = dark_room()
    # Lit target, clear line: observed.  Dark target, clear line, human observer: not observed.
    assert engine.actor_observes("exp-0", "wild-0") is True
    assert engine.actor_observes("exp-0", "wild-1") is False
    # The dwarf in the dark sees the warm foe in the dark by infravision, and the torch bearer by the torch's light.
    assert engine.actor_observes("exp-1", "wild-1") is True
    assert engine.actor_observes("exp-1", "exp-0") is True
    # An ally standing in the dark is not observed by a human who has no light on it.
    assert engine.actor_observes("exp-0", "exp-1") is False
    assert engine.actor_observes("exp-2", "exp-1") is False
    assert engine.actor_observes("exp-0", "exp-0") is False, "an actor never observes itself"


def test_the_party_still_shares_what_any_member_observes_and_nothing_nobody_observes():
    engine = dark_room()
    # exp-0 cannot see the dark foe itself, but the dwarf can, and the party shares observations.
    assert engine.actor_observes("exp-0", "wild-1") is False
    assert engine.side_observes("exp-0", "wild-1") is True
    assert engine.side_observes("exp-2", "wild-1") is True
    # Nobody on the party side sees the dwarf ally, so nobody on the side observes it: it is not shared knowledge.
    assert not any(engine.actor_observes(i, "exp-1") for i in ("exp-0", "exp-2"))
    assert engine.side_observes("exp-0", "exp-1") is False


def test_the_planning_packet_labels_a_sighting_direct_only_for_the_actor_that_makes_it():
    engine = dark_room()
    before = (engine.snapshot(), engine.journal(), engine.clock_runtime.player_clock())
    rows = {row["actor_id"]: row for row in plan_context(engine, ("exp-0", "exp-1"), human=False)["actors"]}
    seen_by = {ident: {v["actor_id"]: v for v in row["movement"]["visible_actor_positions"]} for ident, row in rows.items()}

    # exp-0 sees the lit foe itself; it only knows the dark foe because the dwarf sees it.
    assert seen_by["exp-0"]["wild-0"]["observation"] == "DIRECT"
    assert seen_by["exp-0"]["wild-1"]["observation"] == "OWN_SIDE"
    assert "sight_basis" not in seen_by["exp-0"]["wild-1"], "no basis is claimed for a sight this actor does not have"
    assert "apparent_wielded_weapon" not in seen_by["exp-0"]["wild-1"]
    # The dwarf sees the dark foe itself, by infravision, and says so.
    assert seen_by["exp-1"]["wild-1"]["observation"] == "DIRECT"
    assert seen_by["exp-1"]["wild-1"]["sight_basis"] == BASIS_INFRAVISION
    # The packet never reads or changes the encounter.
    assert (engine.snapshot(), engine.journal(), engine.clock_runtime.player_clock()) == before


def test_an_ally_in_the_dark_is_listed_unobserved_with_no_position_and_a_lit_ally_is_observed():
    engine = dark_room()
    row = plan_context(engine, ("exp-0",), human=False)["actors"][0]
    visible = {v["actor_id"] for v in row["movement"]["visible_actor_positions"]}
    allies = {a["actor_id"]: a for a in row["allied_awareness"]["known_allies"]}

    assert "exp-2" in visible and allies["exp-2"]["observation"] == "DIRECT"
    assert allies["exp-2"]["apparent_status"] == "NOT_DOWN"
    # The dwarf is a known party member (identity), but its current position is not observed and none was ever seen.
    assert "exp-1" not in visible
    assert allies["exp-1"] == {"actor_id": "exp-1", "name": "Explorer 1", "observation": "UNOBSERVED"}


def test_a_light_going_out_changes_who_sees_the_foe_in_the_next_packet_at_once():
    from aidm.illumination.ledger import CommandKind, LightCommand

    engine = dark_room()
    lit = {v["actor_id"]: v for v in plan_context(engine, ("exp-0",), human=False)["actors"][0]["movement"]["visible_actor_positions"]}
    assert lit["wild-0"]["observation"] == "DIRECT" and engine.actor_observes("exp-0", "wild-0") is True

    # The bearer puts the torch out (the reviewed lab command; it costs the bearer's action, as the rules state).
    receipt = engine.light_command(LightCommand(CommandKind.EXTINGUISH, "c-out", "exp-0", "t1"))
    assert receipt.accepted, receipt
    assert engine.actor_observes("exp-0", "wild-0") is False, "the bearer no longer sees the now-dark foe"

    rows = {row["actor_id"]: row for row in plan_context(engine, ("exp-0", "exp-1"), human=False)["actors"]}
    after = {ident: {v["actor_id"]: v for v in row["movement"]["visible_actor_positions"]} for ident, row in rows.items()}
    # The human bearer no longer sees it; the party still knows it, because the dwarf's infravision does (44.7 ft, in the
    # dark, warm), and the dwarf's own packet says so.
    assert after["exp-0"]["wild-0"]["observation"] == "OWN_SIDE"
    assert after["exp-1"]["wild-0"]["observation"] == "DIRECT"
    assert after["exp-1"]["wild-0"]["sight_basis"] == BASIS_INFRAVISION
