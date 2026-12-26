"""AIDM-DES-018.2.3 — a combatant who falls in a fight puts its light on the ground where it fell, still burning.

Purpose: Prove, on the real Combat Engine, GeoGraph facts and Bookkeeper ledger, the 23 Dec UAT correction (BON, S20): when
         a carrier falls the Bookkeeper stops naming it as the carrier AT ONCE (not when the fight ends), the source
         lies at the fallen combatant's last position, keeps its burn deadline and its identity (no duplicate), costs
         no action, is journaled once and privately, can be picked up by whoever can reach it, and a combatant that
         is still on its feet keeps its grip. Single and tied-initiative resolution and the party's own lantern bearer
         are covered, and the end of the fight does not drop the same source a second time.
Usage:   python -m pytest aidm/illumination/test/test_fallen_carrier.py -q
Change Log: 2026-12-23 COSTA — AIDM-DES-018.2.3 final integration corrections, item 3: new.

Every scene is a generic open room built from exact coordinates; nothing here names a character or species.
"""
from __future__ import annotations

from aidm.combat.engine import CombatCommand
from aidm.combat.session import CombatSessionService
from aidm.illumination.lab import LightingLab
from aidm.illumination.ledger import CommandKind, LightCommand
from aidm.illumination.test.lighting_support import (
    FOES_FIRST, PARTY_FIRST, TIE, declare, lantern, lit_fixture, lit_service, settle, torch,
)

HIT, DMG1, DMG6, MISS = 20, 1, 6, 1
# exp-0 stands in contact with wild-0; exp-1 (the party's other torch bearer) is a little way off to the side
POINTS = {"exp-0": (33.0, 0.0), "exp-1": (30.0, 12.0), "wild-0": (38.0, 0.0), "wild-1": (80.0, 80.0)}
KILL_WILD_0 = (*PARTY_FIRST, HIT, DMG1, *([MISS] * 40))     # the first attack hits for 1 damage, every later one misses


def fight(dice, *, sources, hp=None, points=None, **kwargs):
    """An open room, every combatant autonomous, at its first declaration boundary."""
    fixture, allowance = lit_fixture(points or POINTS, sources=sources, human=(), hp=hp or {"wild-0": 1}, **kwargs)
    svc, _ = lit_service(fixture, allowance, dice=dice)
    return svc._fresh_encounter("fallen-test", fixture.fixture_id).engine


def sources_of(engine):
    return {s["source_id"]: s for s in engine.lighting_state(scope="authority")["sources"]}


def events(engine, name):
    return [e for e in engine.journal() if e.kind == name]


def strike(engine, attacker="exp-0", target="wild-0"):
    declare(engine, {attacker: target})
    settle(engine, {attacker: target})


# ── The carrier falls: the torch goes to the ground at once ──────────────────

def test_a_fallen_carriers_torch_lies_where_it_fell_burning_on_the_same_deadline_with_no_carrier():
    engine = fight(KILL_WILD_0, sources=(torch("t1", holder="wild-0", remaining=600), torch("mine", holder="exp-1")))
    before = sources_of(engine)["t1"]
    assert (before["holder_id"], before["bearer_id"], before["grounded"]) == ("wild-0", "wild-0", False)
    strike(engine)
    assert engine.snapshot()["hp"]["wild-0"] == 0
    fell = sources_of(engine)["t1"]
    assert (fell["holder_id"], fell["bearer_id"], fell["grounded"], fell["state"]) == (None, None, True, "LIT")
    assert fell["point_ft"] == [38.0, 0.0, 0.0], "at the combatant's last position"
    assert fell["expires_at"] == before["expires_at"], "the same burn deadline: nothing was added or lost"
    now = engine.lighting_state(scope="authority")["clock_seconds"]
    assert fell["remaining_seconds"] == fell["expires_at"] - now, "only the game clock spends the burn"
    assert sources_of(engine)["mine"]["holder_id"] == "exp-1", "the party's own torch is not disturbed"


def test_the_release_is_journaled_once_privately_after_the_blow_and_is_not_a_light_action():
    engine = fight(KILL_WILD_0, sources=(torch("t1", holder="wild-0", remaining=600),))
    strike(engine)
    released = events(engine, "LIGHT_DROPPED_BY_FALLEN")
    assert len(released) == 1, "exactly one release for one fall (no duplicate notification)"
    event = released[0]
    assert event.actor_id == "wild-0" and event.public_message is None and event.details["player_visible"] is False
    assert [(x["source_id"], x["position_ft"], x["state"]) for x in event.details["lights"]] == [
        ("t1", [38.0, 0.0, 0.0], "LIT")]
    kinds = [e.kind for e in engine.journal()]
    assert kinds.index("LIGHT_DROPPED_BY_FALLEN") > kinds.index("MELEE_RESOLVED"), "the blow comes first"
    assert engine.bookkeeper.action_used(1, "wild-0") is None, "nobody chose it: no light action was spent"


def test_a_combatant_still_on_its_feet_keeps_hold_of_its_light():
    engine = fight(KILL_WILD_0, sources=(torch("t1", holder="wild-0", remaining=600),), hp={"wild-0": 5})
    strike(engine)
    assert engine.snapshot()["hp"]["wild-0"] == 4
    assert sources_of(engine)["t1"]["holder_id"] == "wild-0"
    assert events(engine, "LIGHT_DROPPED_BY_FALLEN") == []


# ── Tied initiative: all hit points change together, then the lights go down ─

def test_in_a_tied_exchange_the_light_goes_down_when_the_hit_points_commit_and_not_before():
    engine = fight((*TIE, HIT, DMG1, *([MISS] * 40)),
                   sources=(torch("t1", holder="wild-0", remaining=600), torch("mine", holder="exp-1")))
    targets = {"exp-0": "wild-0", "wild-0": "exp-0"}
    declare(engine, targets)
    carried_while_staged = []
    while (decision := engine.next_decision()) is not None:
        carried_while_staged.append(sources_of(engine)["t1"]["holder_id"])
        target = decision.resolved_target_id or targets.get(decision.actor_id)
        engine.submit(CombatCommand(f"c{decision.version}-{decision.actor_id}", engine.session_id, decision.actor_id,
                                    decision.version, decision.token, engine.declared_action(decision.actor_id), target))
    assert engine.snapshot()["hp"]["wild-0"] == 0
    assert carried_while_staged and set(carried_while_staged) == {"wild-0"}, "still carried while the exchange is staged"
    assert sources_of(engine)["t1"]["holder_id"] is None and sources_of(engine)["t1"]["point_ft"] == [38.0, 0.0, 0.0]
    assert len(events(engine, "LIGHT_DROPPED_BY_FALLEN")) == 1


# ── The party's own bearer falls too ─────────────────────────────────────────

def test_the_party_lantern_bearer_who_falls_leaves_the_lantern_burning_on_the_ground():
    points = {"exp-0": (24.0, 0.0), "exp-1": (30.0, 0.0), "wild-0": (35.0, 0.0), "wild-1": (80.0, 80.0)}
    engine = fight((*FOES_FIRST, HIT, DMG6, *([MISS] * 40)), sources=(lantern("l1", holder="exp-1", remaining=9000),),
                   hp={"exp-1": 1}, points=points)
    strike(engine, "wild-0", "exp-1")
    assert engine.snapshot()["hp"]["exp-1"] == 0
    fell = sources_of(engine)["l1"]
    assert (fell["holder_id"], fell["bearer_id"], fell["grounded"], fell["state"]) == (None, None, True, "LIT")
    assert fell["point_ft"] == [30.0, 0.0, 0.0]
    assert [e.actor_id for e in events(engine, "LIGHT_DROPPED_BY_FALLEN")] == ["exp-1"]


def test_whoever_can_reach_a_fallen_carriers_torch_can_pick_it_up_at_the_next_boundary():
    points = {"exp-0": (33.0, 0.0), "exp-1": (36.0, 12.0), "wild-0": (38.0, 0.0), "wild-1": (38.0, 5.0)}
    engine = fight(KILL_WILD_0, sources=(torch("t1", holder="wild-0", remaining=600),), hp={"wild-0": 1, "wild-1": 5},
                   points=points)
    strike(engine)
    assert engine.outcome is None, "wild-1 is still fighting, so the combat is open and the boundary rules apply"
    assert engine.next_decision() is None
    receipt = engine.light_command(LightCommand(CommandKind.PICK_UP, "take-1", "exp-0", "t1"))
    assert (receipt.accepted, receipt.consumed_action) == (True, True)
    taken = sources_of(engine)["t1"]
    assert taken["holder_id"] == "exp-0" and taken["grounded"] is False


# ── The fight ends: nothing is dropped twice ─────────────────────────────────

def test_when_the_fight_ends_a_light_already_released_is_not_dropped_again_and_stays_where_it_fell():
    dice = (*PARTY_FIRST, HIT, DMG1, HIT, DMG1, *([MISS] * 40))                   # both foes fall to one blow each
    engine = fight(dice, sources=(torch("t1", holder="wild-0", remaining=600),),
                   hp={"wild-0": 1, "wild-1": 1}, points={**POINTS, "wild-1": (30.0, 17.0)})
    strike_both = {"exp-0": "wild-0", "exp-1": "wild-1"}
    declare(engine, strike_both)
    settle(engine, strike_both)
    assert engine.outcome == "PARTY_VICTORY" and engine.bookkeeper.encounter_id is None, "the combat is closed"
    ids = [s["source_id"] for s in engine.lighting_state(scope="authority")["sources"]]
    assert ids == ["t1"], "one record for the source, before and after"
    assert sources_of(engine)["t1"]["holder_id"] is None and len(events(engine, "LIGHT_DROPPED_BY_FALLEN")) == 1
    assert events(engine, "LIGHTS_LEFT_WHERE_THEY_FELL") == [], "the end of the fight had nothing left to put down"
    assert sources_of(engine)["t1"]["point_ft"] == [38.0, 0.0, 0.0]


def test_nothing_about_the_release_reaches_the_player_projection_as_a_carrier_or_a_log_line():
    engine = fight(KILL_WILD_0, sources=(torch("t1", holder="wild-0", remaining=600),))
    strike(engine)
    public, _ = CombatSessionService._public_events(engine, 0)
    assert not any(item["kind"] == "LIGHT_DROPPED_BY_FALLEN" for item in public)
    player = engine.lighting_state(scope="player")["sources"]
    assert [row["source_id"] for row in player] == ["t1"] and player[0]["grounded"] is True
    assert player[0]["bearer_id"] is None


def test_the_referee_panel_stops_naming_the_fallen_combatant_as_the_carrier_and_shows_the_light_on_the_ground():
    engine = fight(KILL_WILD_0, sources=(torch("t1", holder="wild-0", remaining=600),))
    panel = LightingLab(engine).state()
    assert [(s["source_id"], s["where"]) for s in panel["sources"]] == [("t1", "carried by Creature 0")]
    strike(engine)
    panel = LightingLab(engine).state()
    (row,) = panel["sources"]
    assert (row["where"], row["point_ft"], row["state"]) == ("on the ground", [38.0, 0.0], "LIT")
    assert all(c["carried"] == [] for c in panel["combatants"]), "nobody is shown carrying it"
    assert panel["audit"]["clean"], "the authority diagnostics agree with the ledger after the release"
