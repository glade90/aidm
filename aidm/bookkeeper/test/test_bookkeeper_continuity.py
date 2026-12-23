"""AIDM-DES-018.2.3 — light state survives combat start and end: ONE ledger, ONE clock, no re-seeding.

Purpose: Prove, on the real Combat Engine, real Geometry and a real GameClock, that a combat fought inside an expedition
         adopts that expedition's clock and Bookkeeper as they are (burn budgets, holders, fuel, ground positions),
         that the combat calls the Bookkeeper for every light operation, that what the fight leaves behind is what
         exploration continues with, and that no combat allowance leaks into exploration. The harness drives the same
         engine the web session drives; only the dice are fixed.
Usage:   python -m pytest aidm/bookkeeper/test/test_bookkeeper_continuity.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 integration: new.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import aidm.combat.engine as engine_module
from aidm.bookkeeper.exploration import Expedition, ExplorationStandIn
from aidm.bookkeeper.modes import GameMode
from aidm.bookkeeper.service import Bookkeeper
from aidm.combat.engine import CombatError
from aidm.combat.rules_reference import UnsupportedRule
from aidm.illumination.lab import LightingLab
from aidm.illumination.ledger import CommandKind, LightCommand, LightState
from aidm.illumination.runtime import LightingScene, LightingSetup
from aidm.illumination.test.lighting_support import (
    FOES, PARTY, PARTY_FIRST, declare, lantern, lit_fixture, lit_service, play_round, reference, settle, torch,
)
from aidm.timekeeping.clock import ClockEventAuthority, GameClock, MENTZER_BASIC_1983

START = 12600
TORCH_SECONDS = reference().light("TORCH").burn_seconds
LANTERN_SECONDS = reference().light("LANTERN").burn_seconds
POINTS = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 10.0), "wild-0": (5.0, 0.0), "wild-1": (5.0, 10.0)}
# Every attack hits (a natural 20) for 1 damage, and each foe has 1 hit point. The foes only hold: a declaration names
# who attacks, so each round consumes the initiative faces and exactly one attack (attack roll, damage roll).
FIGHT = (*PARTY_FIRST, 20, 1, *PARTY_FIRST, 20, 1, *([20, 1] * 20))


def command(kind, actor, source, serial, to=None):
    return LightCommand(kind, f"cont-{serial}", actor, source, to)


def party_only(scene: LightingScene) -> LightingScene:
    """The expedition's opening scene: only the party, its lights and its oil (the foes arrive with the encounter)."""
    members = {a.actor_id for a in scene.actors if a.actor_id.startswith("exp")}
    return LightingScene("CONTINUITY-EXPEDITION", scene.ambient, tuple(s for s in scene.sources if s.holder_id in members),
                         tuple(r for r in scene.fuel_flasks if r[0] in members),
                         tuple(a for a in scene.actors if a.actor_id in members), "TEST_FIXTURE")


def expedition_for(fixture, *, start=START):
    authority = ClockEventAuthority()
    clock = GameClock.create_clock("continuity-camp", MENTZER_BASIC_1983, authority, initial_game_seconds=start)
    members = {a.encounter_actor_id: a.side_id for a in fixture.definition.members if a.side_id == PARTY}
    bookkeeper = Bookkeeper.open(
        LightingSetup(party_only(fixture.lighting.scene), fixture.lighting.reference), clock=clock,
        actor_sides=members, party_side=PARTY, placements={k: (*v, 0.0) for k, v in POINTS.items() if k in members},
        equipment_hands={a: 1 for a in members})
    return Expedition(bookkeeper, authority)


def battle(dice=FIGHT):
    fixture, allowance = lit_fixture(
        POINTS, hp={"wild-0": 1, "wild-1": 1}, human=(), fuel=(("exp-1", 2),),
        sources=(torch("t-party", holder="exp-0", state=LightState.UNLIT),
                 lantern("l-party", holder="exp-1", state=LightState.UNLIT, remaining=100),
                 torch("t-foe", holder="wild-0")))
    service, source = lit_service(fixture, allowance, dice=dice)
    return fixture, service


def now(expedition):
    return expedition.clock.read_clock().elapsed_game_seconds


def test_a_combat_is_fought_inside_the_expedition_and_nothing_is_re_seeded():
    fixture, service = battle()
    expedition = expedition_for(fixture)
    bookkeeper, host = expedition.bookkeeper, ExplorationStandIn(expedition, expedition_id="continuity-camp")
    assert bookkeeper.mode is GameMode.EXPLORATION
    # Exploring: light the torch, top up and light the lantern (two actions in one instant: no combat budget here).
    assert bookkeeper.light(command(CommandKind.IGNITE, "exp-0", "t-party", 1)).accepted
    refuel = bookkeeper.light(command(CommandKind.REFUEL, "exp-1", "l-party", 2))
    assert refuel.accepted and refuel.detail["flasks_left"] == 1
    assert bookkeeper.light(command(CommandKind.IGNITE, "exp-1", "l-party", 3)).accepted
    assert host.pass_turn("turn-1").accepted and host.pass_turn("turn-2").accepted
    torch_left = bookkeeper.ledger.remaining_at(bookkeeper.ledger.get("t-party"))
    assert now(expedition) == START + 1200 and torch_left == TORCH_SECONDS - 1200

    active = service._fresh_encounter("continuity", fixture.fixture_id, expedition=expedition)
    engine = active.engine
    assert engine.bookkeeper is bookkeeper and active.bookkeeper is bookkeeper
    assert engine.clock_runtime.clock is expedition.clock, "the combat adopts the expedition's GameClock"
    clock = engine.clock_runtime.player_clock()
    assert (clock["elapsed_game_seconds"], clock["encounter_initial_game_seconds"], clock["completed_combat_rounds"]) == (
        START + 1200, START + 1200, 0), "the combat clock starts where exploration left it, not at the fixture's hour"
    ledger = bookkeeper.ledger
    assert bookkeeper.mode is GameMode.COMBAT and bookkeeper.encounter_id == engine.definition.encounter_id
    assert ledger.get("t-party").state is LightState.LIT and ledger.remaining_at(ledger.get("t-party")) == torch_left, \
        "the fixture lists this torch UNLIT with a full budget; the expedition's burning torch wins"
    assert ledger.get("l-party").state is LightState.LIT and ledger.remaining_at(ledger.get("l-party")) == LANTERN_SECONDS - 1200
    assert ledger.fuel_flasks("exp-1") == 1, "the oil spent while exploring is not refilled"
    assert sorted(bookkeeper.runtime.actor_sides) == ["exp-0", "exp-1", "wild-0", "wild-1"]
    assert ledger.get("t-foe").holder_id == "wild-0", "the encounter's own light was admitted"
    assert [e.kind for e in engine.journal() if e.kind == "ILLUMINATION_ENABLED"] == ["ILLUMINATION_ENABLED"]


def test_what_a_fight_leaves_behind_is_what_exploration_continues_with():
    fixture, service = battle()
    expedition = expedition_for(fixture)
    bookkeeper, host = expedition.bookkeeper, ExplorationStandIn(expedition, expedition_id="continuity-camp")
    bookkeeper.light(command(CommandKind.IGNITE, "exp-0", "t-party", 1))
    bookkeeper.light(command(CommandKind.IGNITE, "exp-1", "l-party", 2))
    engine = service._fresh_encounter("continuity", fixture.fixture_id, expedition=expedition).engine

    # Round 1: exp-1 puts its lantern out (its action for the round), so it cannot also attack; exp-0 drops wild-0.
    out = engine.light_command(command(CommandKind.EXTINGUISH, "exp-1", "l-party", 3))
    assert (out.accepted, out.mode, out.consumed_action) == (True, "COMBAT", True)
    with pytest.raises(UnsupportedRule, match="used its action"):
        declare(engine, {"exp-1": "wild-1"})
    play_round(engine, {"exp-0": "wild-0"})
    assert engine.outcome is None and engine.round_index == 2
    spent = [e for e in engine.journal() if e.kind == "LIGHT_SOURCE_EXTINGUISHED"]
    assert [(e.actor_id, e.details["consumed_action"], e.details["mode"]) for e in spent] == [("exp-1", True, "COMBAT")]
    assert bookkeeper.action_used(1, "exp-1") is None, "the round ended and the clock moved: that allowance is void"
    # Round 2: the allowance of round 1 is gone, exp-1 attacks and the last foe falls.
    play_round(engine, {"exp-1": "wild-1"})
    assert engine.outcome == "PARTY_VICTORY"
    assert bookkeeper.mode is GameMode.EXPLORATION and bookkeeper.encounter_id is None, "the combat handed the state back"
    fell = [e for e in engine.journal() if e.kind == "LIGHT_DROPPED_BY_FALLEN"]
    assert [(e.actor_id, e.round_index) for e in fell] == [("wild-0", 1)], "put down in round 1, the moment wild-0 fell"
    assert [e for e in engine.journal() if e.kind == "LIGHTS_LEFT_WHERE_THEY_FELL"] == [], "so none was left for the end"

    ledger = bookkeeper.ledger
    foe_torch = ledger.get("t-foe")
    assert foe_torch.state is LightState.LIT and foe_torch.holder_id is None and foe_torch.position == (5.0, 0.0, 0.0)
    assert ledger.get("t-party").holder_id == "exp-0" and ledger.get("t-party").state is LightState.LIT
    assert ledger.get("l-party").holder_id == "exp-1" and ledger.get("l-party").state is LightState.UNLIT
    assert bookkeeper.placements()["exp-0"] == (0.0, 0.0, 0.0) and bookkeeper.placements()["wild-0"] == (5.0, 0.0, 0.0)

    # The same actor that spent its action in round 1 is not restricted any more: this is exploration again.
    assert bookkeeper.action_used(1, "exp-1") is None
    relit = bookkeeper.light(command(CommandKind.IGNITE, "exp-1", "l-party", 4))
    assert (relit.accepted, relit.code, relit.mode, relit.consumed_action) == (True, "OK", "EXPLORATION", False)
    # Combat accounting moved the one clock; exploration time then passes on that same clock.
    elapsed = now(expedition)
    assert elapsed > START
    assert host.pass_turn("after-the-fight").accepted and now(expedition) == elapsed + 600
    assert ledger.remaining_at(ledger.get("t-party")) == TORCH_SECONDS - (now(expedition) - START), \
        "one continuous burn from the first light to now: the fight never reset or doubled it"
    # The engine no longer takes light commands for a finished encounter; the Bookkeeper does, as exploration.
    assert engine.light_command(command(CommandKind.EXTINGUISH, "exp-1", "l-party", 5)).code == "ENCOUNTER_NOT_ACTIVE"
    pick_up = bookkeeper.light(command(CommandKind.PICK_UP, "exp-0", "t-foe", 6),
                               facts=None)
    assert pick_up.code in {"NO_ACCESS", "HANDS_FULL"}, "the foe's torch lies 5 ft+ away or the hand is full: honest refusals"


def test_the_burn_of_a_light_spans_exploration_combat_and_exploration_without_a_second_clock():
    fixture, service = battle()
    expedition = expedition_for(fixture)
    bookkeeper = expedition.bookkeeper
    bookkeeper.light(command(CommandKind.IGNITE, "exp-0", "t-party", 1))
    engine = service._fresh_encounter("continuity", fixture.fixture_id, expedition=expedition).engine
    play_round(engine, {"exp-0": "wild-0"})
    play_round(engine, {"exp-1": "wild-1"})
    assert engine.outcome == "PARTY_VICTORY"
    clocks = {id(engine.clock_runtime.clock), id(bookkeeper.clock), id(expedition.clock)}
    assert len(clocks) == 1
    ledger = bookkeeper.ledger
    assert ledger.now == now(expedition)
    assert ledger.remaining_at(ledger.get("t-party")) == TORCH_SECONDS - (now(expedition) - START)


def test_the_referee_chooses_the_mode_before_the_first_round_and_the_first_round_makes_it_combat():
    fixture, service = battle()
    active = service._fresh_encounter("referee", fixture.fixture_id)
    engine, bookkeeper = active.engine, active.bookkeeper
    assert bookkeeper.mode is GameMode.COMBAT and active.exploration is not None
    assert engine.set_lighting_mode("COMBAT") == "COMBAT"
    out = engine.light_command(command(CommandKind.IGNITE, "exp-0", "t-party", 1))
    assert out.consumed_action and engine.light_command(command(CommandKind.EXTINGUISH, "exp-0", "t-party", 2)).code == "ACTION_ALREADY_USED"
    # Stand down: exploration rules, free light handling, and time may pass.
    assert engine.set_lighting_mode("EXPLORATION") == "EXPLORATION"
    free = engine.light_command(command(CommandKind.EXTINGUISH, "exp-0", "t-party", 3))
    assert (free.accepted, free.mode, free.consumed_action) == (True, "EXPLORATION", False)
    assert active.exploration.pass_turn("referee-turn").accepted
    # Back to combat: the allowance spent at a game second that has gone is void (the UAT leak, closed).
    assert engine.set_lighting_mode("COMBAT") == "COMBAT"
    assert bookkeeper.action_used(1, "exp-0") is None
    again = engine.light_command(command(CommandKind.IGNITE, "exp-0", "t-party", 4))
    assert (again.accepted, again.mode, again.consumed_action) == (True, "COMBAT", True)
    # An encounter (no initiative yet) is free light handling and passes no time.
    assert engine.set_lighting_mode("ENCOUNTER") == "ENCOUNTER"
    assert active.exploration.pass_turn("not-now").code == "TIME_NOT_ALLOWED_IN_MODE"
    # The first accepted round is combat, whatever the referee left selected (exp-0 spent its action; exp-1 attacks).
    declare(engine, {"exp-1": "wild-1"})
    assert bookkeeper.mode is GameMode.COMBAT
    with pytest.raises(CombatError, match="before the first round"):
        engine.set_lighting_mode("EXPLORATION")
    with pytest.raises(CombatError):
        engine.set_lighting_mode("DAYDREAM")


def test_the_referee_lab_keeps_driving_the_same_bookkeeper_after_the_fight():
    fixture, service = battle()
    active = service._fresh_encounter("lab-after", fixture.fixture_id)
    lab, engine = LightingLab(active.engine, active.exploration), active.engine
    assert lab.state()["mode"]["current"] == "COMBAT"
    play_round(engine, {"exp-0": "wild-0"})
    play_round(engine, {"exp-1": "wild-1"})
    assert engine.outcome == "PARTY_VICTORY"
    shown = lab.state()
    assert shown["mode"]["current"] == "EXPLORATION" and shown["controls"]["exploration_turn_enabled"] is True
    assert {s["source_id"]: s["where"] for s in shown["sources"]}["t-foe"] == "on the ground", "the foe's light stayed lit"
    lit = lab.execute({"op": "LIGHT", "kind": "IGNITE", "actor_id": "exp-0", "source_id": "t-party"})
    assert (lit["accepted"], lit["code"], lit["consumed_action"]) == (True, "OK", False), "exploration rules after the fight"
    before = active.bookkeeper.clock_seconds
    assert lab.execute({"op": "EXPLORATION_TURN"})["accepted"] is True
    assert active.bookkeeper.clock_seconds == before + 600
    assert lab.execute({"op": "AMBIENT", "ambient": "DAYLIGHT"})["accepted"] is True
    assert lab.state()["environment"]["ambient"] == "DAYLIGHT"
    assert lab.execute({"op": "MODE", "mode": "COMBAT"})["code"] == "MODE_REFUSED", "no fight is open any more"


def test_the_session_hands_the_engine_its_own_bookkeeper_and_a_reset_opens_a_fresh_one():
    fixture, service = battle()
    first = service._fresh_encounter("one", fixture.fixture_id)
    second = service._fresh_encounter("two", fixture.fixture_id)
    assert first.engine.bookkeeper is first.bookkeeper and second.engine.bookkeeper is second.bookkeeper
    assert first.bookkeeper is not second.bookkeeper and first.bookkeeper.clock is not second.bookkeeper.clock
    assert first.bookkeeper.runtime.ledger is not second.bookkeeper.runtime.ledger
    first.engine.light_command(command(CommandKind.IGNITE, "exp-0", "t-party", 1))
    assert second.bookkeeper.ledger.get("t-party").state is LightState.UNLIT, "encounters share nothing by accident"


def test_a_bookkeeper_on_another_clock_cannot_join_a_combat(monkeypatch):
    """The session cannot build this by itself; a mismatch is forced here to prove the engine still refuses it."""
    fixture, service = battle()
    expedition = expedition_for(fixture)
    other_clock = GameClock.create_clock("someone-else", MENTZER_BASIC_1983, ClockEventAuthority(), initial_game_seconds=START)
    monkeypatch.setattr(Expedition, "clock", property(lambda self: other_clock))
    with pytest.raises(CombatError, match="share one GameClock"):
        service._fresh_encounter("continuity", fixture.fixture_id, expedition=expedition)


def test_the_combat_engine_only_asks_and_never_mutates_light_state():
    """Single authority, enforced in code: the engine has no path to the ledger's mutators."""
    source = Path(engine_module.__file__).read_text(encoding="utf-8")
    for forbidden in (r"ledger\.execute\(", r"ledger\.preview\(", r"\.advance_to\(", r"\.add_source\(", r"\.add_fuel\(",
                      r"runtime\.set_ambient\(", r"\._actions\b", r"action_used\(\w+,\s*self\._round\)"):
        assert re.search(forbidden, source) is None, forbidden
    assert source.count("self._bookkeeper.light(") == 1 and source.count("self._bookkeeper.preview_light(") == 1
    assert source.count("self._bookkeeper.legal_actions(") == 1, "the menu of legal commands is the Bookkeeper's"
