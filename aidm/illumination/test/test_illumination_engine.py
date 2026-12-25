"""AIDM-DES-018.2.3 — illumination as a combat mechanic: what each combatant can see decides what it can attack.

Purpose: Prove, on the real Combat Engine with real geometry, the GameClock and the Bookkeeper ledger, that a
         combatant cannot attack an opponent it cannot see, at declaration AND at the execution checkpoint; that the
         torch (30 ft) and the Light spell (15 ft) boundaries are exact; that lights move with their bearer, stay where
         dropped, go out and burn down on the GameClock; that hands limit what a combatant can carry and wield; that
         infravision is observer-specific; and that daylight is an independent environmental fact.
Usage:   python -m pytest aidm/illumination/test/test_illumination_engine.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial tests.

Every scene is a generic open room built from exact coordinates; nothing here names a character or species.
Layout rules the scenes follow (they are real engine rules, not test conveniences):
  * a melee attack is only declarable in footprint contact (5 ft between 5 ft footprints) unless the attacker also moves;
  * a creature standing on the line between observer and target blocks line of sight (a separate fact from light),
    so light bearers stand off the line of attack.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from dataclasses import replace

from aidm import illumination
from aidm.combat.dice import FixedRollSource
from aidm.combat.engine import CombatError
from aidm.combat.missile import MissileScene
from aidm.combat.rules_reference import UnsupportedRule
from aidm.combat.session import CombatSessionService
from aidm.combat.state import EquipmentRef
from aidm.combat.test.test_party_plan import NarrationPolicy
from aidm.combat.test.test_target_reassessment import OfferedOptionsTransport
from aidm.illumination.geometry import (
    AMBIENT_DARKNESS, AMBIENT_DAYLIGHT, BASIS_DAYLIGHT, BASIS_INFRAVISION, INFRA_BLOCKED_BY_LIGHT, INFRA_OUT_OF_RANGE,
    NO_LINE_OF_SIGHT,
)
from aidm.illumination.ledger import CommandKind, LightCommand, LightState
from aidm.illumination.test.lighting_support import (
    PARTY_FIRST, declare, equip, lantern, light_spell, lit_engine, lit_fixture, play_round, settle, torch,
)
from aidm.movement import MoveIntent

MISS = 1
SHIELD = EquipmentRef("ordinary-shield", "Ordinary shield", "test.fixture")
AXE = EquipmentRef("battleaxe", "Battleaxe", "test.fixture")


def room(points, *, sources=(), dice=None, **kwargs):
    """A generic open room and its engine at the first declaration boundary (every combatant autonomous)."""
    points = {"wild-1": (80.0, 80.0), **points}
    fixture, allowance = lit_fixture(points, sources=sources, human=(), **kwargs)
    engine, _ = lit_engine(fixture, allowance, dice=dice or (*PARTY_FIRST, *([MISS] * 40)))
    return engine


def attack(engine, attacker="exp-0", target="wild-0"):
    """Declare one attack the way a plan would; the engine decides whether the declaration is legal."""
    declare(engine, {attacker: target})
    return engine


def refused(engine, attacker="exp-0", target="wild-0"):
    with pytest.raises(UnsupportedRule) as caught:
        attack(engine, attacker, target)
    return str(caught.value)


def journal(engine, kind):
    return [e for e in engine.journal() if e.kind == kind]


def sees(engine, observer, target):
    return engine.sight_of(observer, target).visible


def command(kind, command_id, actor, source, **extra):
    return LightCommand(kind, command_id, actor, source, **extra)


def targets_of(engine, actor):
    """The targets the engine would accept for this actor's melee attack right now."""
    member = next(m for m in engine.definition.members if m.encounter_actor_id == actor)
    return engine.legal_intent_targets(engine.preflight_attack(actor, "ATTACK_MELEE", member.selected_weapon_ref,
                                                               provenance="EXPLICIT"))


def party_sees(engine):
    return [a["actor_id"] for a in engine.player_view()["actors"] if a["actor_id"].startswith("wild")]


def authority(engine):
    """The authority diagnostics without the cache counters, which change when anything is merely read."""
    state = engine.lighting_state(scope="authority")
    return {k: v for k, v in state.items() if k != "metrics"}


# ── The torch rim, at declaration ────────────────────────────────────────────

@pytest.mark.parametrize("foe_x,legal", [(30.0, True), (29.99, True), (30.01, False), (45.0, False)])
def test_a_combatant_can_attack_a_target_at_exactly_thirty_feet_from_a_torch_and_not_beyond(foe_x, legal):
    """The bearer stands at the origin; the attacker is in footprint contact (5 ft) in front of the target."""
    engine = room({"exp-0": (foe_x - 5.0, 0.0), "exp-1": (0.0, 0.0), "wild-0": (foe_x, 0.0)},
                  sources=(torch("t1", holder="exp-1"),))
    assert sees(engine, "exp-0", "wild-0") is legal
    if legal:
        attack(engine)
        settle(engine, {"exp-0": "wild-0"})
        assert [e.actor_id for e in journal(engine, "MELEE_RESOLVED")] == ["exp-0"]
    else:
        assert "No legal declared attack target" in refused(engine)


@pytest.mark.parametrize("foe_x,legal", [(15.0, True), (15.01, False), (20.0, False), (30.0, False)])
def test_the_light_spell_lights_fifteen_feet_not_thirty_and_a_torch_would_have_reached_further(foe_x, legal):
    points = {"exp-0": (foe_x - 5.0, 0.0), "exp-1": (0.0, 0.0), "wild-0": (foe_x, 0.0)}
    spell = room(points, sources=(light_spell("s1", anchor="exp-1"),))
    assert sees(spell, "exp-0", "wild-0") is legal
    assert (spell.lighting_state(scope="authority")["sources"][0]["radius_ft"]) == 15
    assert sees(room(points, sources=(torch("t1", holder="exp-1"),)), "exp-0", "wild-0") is (foe_x <= 30.0)


def test_a_lantern_lights_thirty_feet_like_a_torch():
    for foe_x, expected in ((30.0, True), (30.01, False)):
        engine = room({"exp-0": (foe_x - 5.0, 0.0), "exp-1": (0.0, 0.0), "wild-0": (foe_x, 0.0)},
                      sources=(lantern("l1", holder="exp-1"),))
        assert sees(engine, "exp-0", "wild-0") is expected


def test_no_light_means_nobody_sees_anybody_and_no_attack_is_legal():
    engine = room({"exp-0": (0.0, 0.0), "exp-1": (0.0, 20.0), "wild-0": (5.0, 0.0)})
    assert not any(sees(engine, o, "wild-0") for o in ("exp-0", "exp-1"))
    assert "No legal declared attack target" in refused(engine)


def test_an_unlit_torch_gives_no_light():
    engine = room({"exp-0": (0.0, 0.0), "exp-1": (0.0, 20.0), "wild-0": (5.0, 0.0)},
                  sources=(torch("t1", holder="exp-1", state=LightState.UNLIT, remaining=100),))
    assert sees(engine, "exp-0", "wild-0") is False
    assert engine.lighting_state(scope="player")["sources"] == []


def test_several_lights_combine_and_each_target_is_judged_by_the_lights_that_reach_it():
    """Foes sit off the axis between the bearers so that every line of sight (a separate fact) is clear."""
    points = {"exp-0": (0.0, 20.0), "exp-1": (70.0, 20.0), "wild-0": (24.0, 6.0), "wild-1": (35.0, 20.0), "wild-2": (46.0, 34.0)}
    engine = room(points, party=2, foes=3, sources=(torch("a", holder="exp-0"), torch("b", holder="exp-1")))
    # Light is a fact about the target, not about whose torch it is: any observer with a clear line sees a lit target.
    assert [sees(engine, "exp-0", f"wild-{i}") for i in range(3)] == [True, False, True]
    assert [sees(engine, "exp-1", f"wild-{i}") for i in range(3)] == [True, False, True]
    rows = {(r["observer_id"], r["target_id"]): r for r in engine.lighting_state(scope="authority")["sight"]}
    assert rows[("exp-0", "wild-0")]["light_source_ids"] == ["a"]
    assert rows[("exp-1", "wild-2")]["light_source_ids"] == ["b"]
    assert rows[("exp-0", "wild-1")]["visible"] is False and rows[("exp-0", "wild-1")]["light_source_ids"] == []
    assert party_sees(engine) == ["wild-0", "wild-2"], "the dark gap between the lights hides the middle foe"


def test_physical_and_magical_light_cover_the_union_of_both_circles_and_overlap_is_not_double_counted():
    points = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 40.0), "wild-0": (28.0, 0.0), "wild-1": (10.0, 46.0), "wild-2": (0.0, 30.0)}
    engine = room(points, party=2, foes=3, sources=(torch("t1", holder="exp-0"), light_spell("s1", anchor="exp-1")))
    rows = {(r["observer_id"], r["target_id"]): r for r in engine.lighting_state(scope="authority")["sight"]}
    assert rows[("exp-0", "wild-0")]["light_source_ids"] == ["t1"], "28 ft from the torch, 48 ft from the spell"
    assert rows[("exp-1", "wild-1")]["light_source_ids"] == ["s1"], "11.7 ft from the spell, 47 ft from the torch"
    assert rows[("exp-0", "wild-2")]["light_source_ids"] == ["s1", "t1"], "inside both circles"
    assert party_sees(engine) == ["wild-0", "wild-1", "wild-2"]
    emissions = {s["source_id"]: (s["emission"], s["radius_ft"]) for s in engine.lighting_state(scope="player")["sources"]}
    assert emissions == {"t1": ("PHYSICAL", 30), "s1": ("MAGICAL", 15)}


def test_line_of_sight_is_a_separate_fact_from_light():
    """A foe standing right behind another is lit but not seen from where the attacker stands."""
    points = {"exp-0": (0.0, 0.0), "exp-1": (3.0, 20.0), "wild-0": (10.0, 0.0), "wild-1": (16.0, 0.0)}
    engine = room(points, sources=(torch("t1", holder="exp-0"),))
    blocked = engine.sight_of("exp-0", "wild-1")
    assert blocked.visible is False and blocked.reason == NO_LINE_OF_SIGHT
    rows = {(r["observer_id"], r["target_id"]): r for r in engine.lighting_state(scope="authority")["sight"]}
    assert rows[("exp-1", "wild-1")]["visible"] is True and rows[("exp-1", "wild-1")]["light_source_ids"] == ["t1"]


# ── Execution checkpoint: sight is judged again when the attack is carried out ─

def test_a_target_that_leaves_the_light_before_the_attack_is_lost_not_attacked_blind():
    """The torch bearer walks away after the attack was declared: at execution the target is dark."""
    points = {"exp-0": (33.0, 0.0), "exp-1": (10.0, 0.0), "wild-0": (38.0, 0.0)}
    engine = room(points, sources=(torch("t1", holder="exp-1"),))
    assert sees(engine, "exp-0", "wild-0") is True                 # 28 ft from the torch at declaration
    declare(engine, {"exp-0": "wild-0"}, moves=(MoveIntent("exp-1", destination=(-2.0, 0.0, 0.0)),))
    settle(engine, {"exp-0": "wild-0"})
    lost = journal(engine, "NO_LEGAL_MELEE_TARGET")
    assert [e.actor_id for e in lost] == ["exp-0"]
    assert lost[0].details["private_unavailable_reason"] == "TARGET_NOT_VISIBLE"
    assert lost[0].details["dice_consumed"] is False
    assert not journal(engine, "MELEE_RESOLVED"), "no blind attack was resolved"
    public = (lost[0].public_message or "").lower()
    assert "wild" not in public and "visible" not in public and "dark" not in public, public


def test_the_same_move_leaves_the_attack_intact_when_the_torch_stays_within_range():
    points = {"exp-0": (33.0, 0.0), "exp-1": (10.0, 0.0), "wild-0": (38.0, 0.0)}
    engine = room(points, sources=(torch("t1", holder="exp-1"),))
    declare(engine, {"exp-0": "wild-0"}, moves=(MoveIntent("exp-1", destination=(12.0, 0.0, 0.0)),))   # 26 ft
    settle(engine, {"exp-0": "wild-0"})
    assert [e.actor_id for e in journal(engine, "MELEE_RESOLVED")] == ["exp-0"]
    assert not journal(engine, "NO_LEGAL_MELEE_TARGET")


def test_an_autonomous_attacker_whose_target_goes_dark_takes_a_visible_substitute_never_an_unseen_one():
    """A fixed Light spell keeps the second foe lit after the torch leaves; only that foe can be substituted."""
    points = {"exp-0": (33.0, 0.0), "exp-1": (10.0, 0.0), "wild-0": (38.0, 0.0), "wild-1": (33.0, 5.0)}
    engine = room(points, sources=(torch("t1", holder="exp-1"), light_spell("s1", position=(33.0, 17.0, 0.0))))
    assert sees(engine, "exp-0", "wild-0") and sees(engine, "exp-0", "wild-1")
    declare(engine, {"exp-0": "wild-0"}, moves=(MoveIntent("exp-1", destination=(-2.0, 0.0, 0.0)),))
    settle(engine, {"exp-0": "wild-0"})
    swap = journal(engine, "TARGET_REASSESSED")
    assert len(swap) == 1
    assert swap[0].details["reason"] == "TARGET_NOT_VISIBLE"
    assert (swap[0].details["original_target_id"], swap[0].details["replacement_target_id"]) == ("wild-0", "wild-1")
    assert [c["target_id"] for c in swap[0].details["candidates"]] == ["wild-1"], "the dark foe is not a candidate"
    assert sees(engine, "exp-0", "wild-0") is False and sees(engine, "exp-0", "wild-1") is True
    assert not journal(engine, "NO_LEGAL_MELEE_TARGET")


def test_a_dropped_torch_stays_where_it_was_dropped_and_keeps_the_target_lit():
    points = {"exp-0": (33.0, 0.0), "exp-1": (10.0, 0.0), "wild-0": (38.0, 0.0)}
    engine = room(points, sources=(torch("t1", holder="exp-1"),))
    dropped = engine.light_command(command(CommandKind.DROP, "drop-1", "exp-1", "t1"))
    assert dropped.accepted and dropped.consumed_action is False
    declare(engine, {"exp-0": "wild-0"}, moves=(MoveIntent("exp-1", destination=(-2.0, 0.0, 0.0)),))
    settle(engine, {"exp-0": "wild-0"})
    assert [e.actor_id for e in journal(engine, "MELEE_RESOLVED")] == ["exp-0"], "the light stayed at (10, 0)"
    ground = next(s for s in engine.lighting_state(scope="authority")["sources"] if s["source_id"] == "t1")
    assert ground["holder_id"] is None and ground["point_ft"] == [10.0, 0.0, 0.0] and ground["state"] == "LIT"
    assert ground["grounded"] is True


def test_a_torch_carried_by_a_moving_bearer_moves_the_lit_area_with_it():
    points = {"exp-0": (0.0, 20.0), "exp-1": (10.0, 0.0), "wild-0": (45.0, 0.0)}
    engine = room(points, sources=(torch("t1", holder="exp-1"),))
    assert sees(engine, "exp-0", "wild-0") is False                # 35 ft from the torch
    declare(engine, {}, moves=(MoveIntent("exp-1", destination=(25.0, 0.0, 0.0)),))
    settle(engine, {})
    assert sees(engine, "exp-0", "wild-0") is True                 # the torch is now 20 ft from the target
    source = engine.lighting_state(scope="authority")["sources"][0]
    assert source["point_ft"] == [25.0, 0.0, 0.0] and source["bearer_id"] == "exp-1"


# ── Extinguishing and expiry recalculate sight at once ───────────────────────

def test_putting_the_light_out_changes_every_sighting_immediately_and_bumps_the_version():
    points = {"exp-0": (15.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)}
    engine = room(points, sources=(torch("t1", holder="exp-1"),))
    assert sees(engine, "exp-0", "wild-0") and targets_of(engine, "exp-0") == ("wild-0",)
    assert party_sees(engine) == ["wild-0"]
    before = engine.version
    snuffed = engine.light_command(command(CommandKind.EXTINGUISH, "out-1", "exp-1", "t1"))
    assert snuffed.accepted and snuffed.consumed_action
    assert engine.version > before
    assert sees(engine, "exp-0", "wild-0") is False and sees(engine, "exp-1", "wild-0") is False
    assert targets_of(engine, "exp-0") == ()
    assert party_sees(engine) == []
    assert engine.lighting_state(scope="player")["sources"] == []
    kept = engine.lighting_state(scope="authority")["sources"][0]
    assert (kept["state"], kept["remaining_seconds"]) == ("UNLIT", 3600), "putting it out pauses the burn budget"
    assert "No legal declared attack target" in refused(engine, "exp-0")


def test_a_refused_light_command_changes_nothing_and_does_not_bump_the_version():
    points = {"exp-0": (0.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)}
    engine = room(points, sources=(torch("t1", holder="exp-1"),))
    before, state = engine.version, authority(engine)
    refusal = engine.light_command(command(CommandKind.EXTINGUISH, "x", "exp-0", "t1"))   # not its torch, not in reach
    assert refusal.accepted is False and refusal.code == "NO_ACCESS"
    assert engine.version == before and authority(engine) == state


def test_a_foe_can_put_out_a_torch_lying_within_its_reach_but_never_one_that_is_carried():
    points = {"exp-0": (0.0, 0.0), "exp-1": (6.0, 0.0), "wild-0": (4.0, 0.0)}
    sources = (torch("held", holder="exp-1"), torch("ground", position=(2.0, 0.0, 0.0)))
    engine = room(points, sources=sources)
    carried = engine.light_command(command(CommandKind.EXTINGUISH, "f1", "wild-0", "held"))   # bearer is 2 ft away
    assert (carried.accepted, carried.code) == (False, "NO_ACCESS")
    near = engine.light_command(command(CommandKind.EXTINGUISH, "f2", "wild-0", "ground"))
    assert near.accepted and near.consumed_action
    states = {s["source_id"]: s["state"] for s in engine.lighting_state(scope="authority")["sources"]}
    assert states == {"held": "LIT", "ground": "UNLIT"}
    far = room({"exp-0": (0.0, 0.0), "exp-1": (6.0, 0.0), "wild-0": (30.0, 0.0)}, sources=sources)
    assert far.light_command(command(CommandKind.EXTINGUISH, "f3", "wild-0", "ground")).code == "NO_ACCESS"


def test_a_combatant_has_one_light_action_per_round():
    points = {"exp-0": (0.0, 0.0), "exp-1": (6.0, 0.0), "wild-0": (4.0, 0.0)}
    engine = room(points, sources=(torch("g1", position=(2.0, 0.0, 0.0)), torch("g2", position=(3.0, 0.0, 0.0))))
    assert engine.light_command(command(CommandKind.EXTINGUISH, "a", "wild-0", "g1")).accepted
    second = engine.light_command(command(CommandKind.EXTINGUISH, "b", "wild-0", "g2"))
    assert (second.accepted, second.code) == (False, "ACTION_ALREADY_USED")
    assert engine.light_command(command(CommandKind.EXTINGUISH, "c", "exp-0", "g2")).accepted, "a different combatant still can"


def test_a_torch_burns_out_on_the_game_clock_and_the_target_goes_dark_exactly_then():
    """25 s of torch: lit through rounds 1 and 2 (10 s each), out at the end of round 3."""
    points = {"exp-0": (33.0, 0.0), "exp-1": (10.0, 0.0), "wild-0": (38.0, 0.0)}
    engine = room(points, sources=(torch("t1", holder="exp-1", remaining=25),))
    start = engine.lighting_state(scope="authority")["clock_seconds"]
    for completed in (1, 2):
        assert sees(engine, "exp-0", "wild-0") is True
        play_round(engine, {})
        state = engine.lighting_state(scope="authority")
        assert state["clock_seconds"] == start + 10 * completed
        assert state["sources"][0]["state"] == "LIT"
    assert engine.lighting_state(scope="authority")["sources"][0]["remaining_seconds"] == 5
    assert sees(engine, "exp-0", "wild-0") is True               # still lit going into round 3
    play_round(engine, {})
    spent = engine.lighting_state(scope="authority")["sources"][0]
    assert (spent["state"], spent["remaining_seconds"]) == ("EXHAUSTED", 0)
    assert engine.lighting_state(scope="authority")["clock_seconds"] == start + 30
    assert sees(engine, "exp-0", "wild-0") is False
    assert "No legal declared attack target" in refused(engine)


def test_a_lantern_outlasts_a_torch_on_the_same_clock_and_each_starts_with_its_own_budget():
    points = {"exp-0": (0.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)}
    fresh = room(points, sources=(torch("t1", holder="exp-0"), lantern("l1", holder="exp-1")))
    budgets = {s["source_id"]: s["remaining_seconds"] for s in fresh.lighting_state(scope="authority")["sources"]}
    assert budgets == {"t1": 3600, "l1": 14400}, "6 turns of torch, 24 turns (one flask) of lantern"
    engine = room(points, sources=(torch("t1", holder="exp-0", remaining=15), lantern("l1", holder="exp-1", remaining=45)))
    play_round(engine, {})
    play_round(engine, {})
    states = {s["source_id"]: (s["state"], s["remaining_seconds"]) for s in engine.lighting_state(scope="authority")["sources"]}
    assert states == {"t1": ("EXHAUSTED", 0), "l1": ("LIT", 25)}
    assert sees(engine, "exp-0", "wild-0") is True, "the lantern still lights the target after the torch is spent"


def test_illumination_never_reads_the_wall_clock():
    """Elapsed time is the GameClock's; the only wall-time import is the metrics stopwatch in the runtime."""
    for path in sorted(Path(illumination.__file__).parent.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not {a.name.split(".")[0] for a in node.names} & {"time", "datetime", "sched"}, path.name
            if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in {"time", "datetime", "sched"}:
                assert path.name == "runtime.py" and [a.name for a in node.names] == ["perf_counter_ns"], (path.name, node.module)
            if isinstance(node, ast.Attribute) and node.attr in {"now", "utcnow", "time", "monotonic", "sleep"}:
                owner = getattr(node.value, "id", "")
                assert owner not in {"time", "datetime"}, (path.name, node.attr)


# ── Missile attacks are held to the same sight ───────────────────────────────

BOW = EquipmentRef("shortbow", "Shortbow", "test.fixture")


def missile_room(points, *, sources=(), archers=("exp-0",), **kwargs):
    """An open room where the named combatants carry a shortbow with 4 arrows (session composition, as in play)."""
    points = {"wild-1": (80.0, 80.0), **points}
    fixture, allowance = lit_fixture(points, sources=sources, human=(), **kwargs)
    fixture = replace(fixture, profile=replace(fixture.profile, missile_enabled=True))
    for archer in archers:
        fixture = equip(fixture, archer, BOW, replace_items=True)
    scene = MissileScene(tuple((a, "shortbow", 4) for a in archers), ())
    service = CombatSessionService(
        whole_party=True, party_plan_agent=OfferedOptionsTransport().agent(), intent_policy=NarrationPolicy(),
        roll_source_factory=lambda: FixedRollSource((*PARTY_FIRST, *([MISS] * 40))), battle_fixtures=(fixture,),
        movement_allowance_factory=allowance, fixture_target_immobile=lambda r, t: False,
        missile_context_factory=lambda definition, fixture_id: (None, scene))
    return service._fresh_encounter("missile-test", fixture.fixture_id).engine


def volley(engine, archer="exp-0", target="wild-0", moves=()):
    intents = tuple(
        engine.preflight_attack(a.encounter_actor_id, "ATTACK_MISSILE" if a.encounter_actor_id == archer else "HOLD",
                                "shortbow" if a.encounter_actor_id == archer else None, provenance="AGENT")
        for a in engine.definition.members)
    engine.accept_managed_round(
        intents, {a.encounter_actor_id: (target if a.encounter_actor_id == archer else None) for a in engine.definition.members},
        original_text="volley", correlation_id="volley", moves=moves)


@pytest.mark.parametrize("bearer_y,legal", [(30.0, True), (30.01, False)])
def test_a_missile_attack_needs_the_target_inside_the_torch_rim_exactly_like_a_melee_attack(bearer_y, legal):
    """The archer stands in the dark; the torch is carried 30.0 or 30.01 ft beyond the target, off the line of fire."""
    engine = missile_room({"exp-0": (0.0, 0.0), "exp-1": (40.0, bearer_y), "wild-0": (40.0, 0.0)},
                          sources=(torch("t1", holder="exp-1"),))
    assert sees(engine, "exp-0", "wild-0") is legal
    if legal:
        volley(engine)
        settle(engine, {"exp-0": "wild-0"})
        assert [e.actor_id for e in journal(engine, "MISSILE_RESOLVED")] == ["exp-0"]
        assert engine.ammunition_snapshot()[("exp-0", "shortbow")] == 3
    else:
        with pytest.raises(UnsupportedRule, match="No legal declared attack target"):
            volley(engine)
        assert engine.ammunition_snapshot()[("exp-0", "shortbow")] == 4, "no arrow is spent on a target nobody can see"
        assert not journal(engine, "MISSILE_RESOLVED")


def test_a_missile_target_that_leaves_the_light_before_the_shot_is_lost_and_no_arrow_is_spent():
    """The execution checkpoint holds for arrows as it does for swords: the torch bearer walks away after the declaration."""
    points = {"exp-0": (20.0, 0.0), "exp-1": (10.0, 0.0), "wild-0": (38.0, 0.0)}
    engine = missile_room(points, sources=(torch("t1", holder="exp-1"),))
    assert sees(engine, "exp-0", "wild-0") is True                 # 28 ft from the torch at declaration
    volley(engine, moves=(MoveIntent("exp-1", destination=(-2.0, 0.0, 0.0)),))
    settle(engine, {"exp-0": "wild-0"})
    assert not journal(engine, "MISSILE_RESOLVED"), "no blind shot was resolved"
    assert engine.ammunition_snapshot()[("exp-0", "shortbow")] == 4, "and no arrow was spent on it"
    lost = journal(engine, "NO_LEGAL_MISSILE_TARGET")
    assert [e.actor_id for e in lost] == ["exp-0"] and lost[0].details["dice_consumed"] is False


def test_the_same_walk_leaves_the_shot_intact_when_the_torch_stays_within_range():
    points = {"exp-0": (20.0, 0.0), "exp-1": (10.0, 0.0), "wild-0": (38.0, 0.0)}
    engine = missile_room(points, sources=(torch("t1", holder="exp-1"),))
    volley(engine, moves=(MoveIntent("exp-1", destination=(12.0, 0.0, 0.0)),))      # 26 ft from the target
    settle(engine, {"exp-0": "wild-0"})
    assert [e.actor_id for e in journal(engine, "MISSILE_RESOLVED")] == ["exp-0"]
    assert engine.ammunition_snapshot()[("exp-0", "shortbow")] == 3


def test_a_missile_archer_with_infravision_shoots_the_unlit_target_that_a_human_archer_cannot():
    points = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 12.0), "wild-0": (40.0, 0.0)}
    dwarf = missile_room(points, archers=("exp-0", "exp-1"), vision={"exp-0": "DWARF", "exp-1": "HUMAN"})
    volley(dwarf, "exp-0")
    settle(dwarf, {"exp-0": "wild-0"})
    assert [e.actor_id for e in journal(dwarf, "MISSILE_RESOLVED")] == ["exp-0"]
    human = missile_room(points, archers=("exp-0", "exp-1"), vision={"exp-0": "DWARF", "exp-1": "HUMAN"})
    with pytest.raises(UnsupportedRule, match="No legal declared attack target"):
        volley(human, "exp-1")


def test_a_missile_archer_inside_its_own_torchlight_loses_the_infravision_that_would_have_shown_the_target():
    points = {"exp-0": (0.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (45.0, 0.0)}
    engine = missile_room(points, vision={"exp-0": "DWARF"}, sources=(torch("t1", holder="exp-1"),))
    assert engine.sight_of("exp-0", "wild-0").reason == INFRA_BLOCKED_BY_LIGHT
    with pytest.raises(UnsupportedRule, match="No legal declared attack target"):
        volley(engine)


# ── Hands ────────────────────────────────────────────────────────────────────

CARRIER = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 12.0), "wild-0": (5.0, 0.0)}


def carrier_room(*, weapon_items=(), light="torch", hands=None, replace_items=False):
    sources = {"torch": (torch("t1", holder="exp-0"),), "lantern": (lantern("l1", holder="exp-0"),),
               "spell": (light_spell("s1", anchor="exp-0"),), "none": (torch("lit", holder="exp-1"),)}[light]
    fixture, allowance = lit_fixture({**CARRIER, "wild-1": (80.0, 80.0)}, sources=sources, human=(), hands=hands)
    if weapon_items:
        fixture = equip(fixture, "exp-0", *weapon_items, replace_items=replace_items)
    return lit_engine(fixture, allowance, dice=(*PARTY_FIRST, *([MISS] * 40)))[0]


def test_a_sword_and_a_lit_torch_fill_two_hands_and_the_attack_is_legal():
    engine = attack(carrier_room())
    settle(engine, {"exp-0": "wild-0"})
    assert [e.actor_id for e in journal(engine, "MELEE_RESOLVED")] == ["exp-0"]


@pytest.mark.parametrize("light", ["torch", "lantern"])
def test_a_sword_a_shield_and_a_carried_light_need_three_hands_and_are_refused(light):
    message = refused(carrier_room(weapon_items=(SHIELD,), light=light))
    assert message.startswith("Hand occupancy") and "1 hand(s)" in message and "of 2 hands" in message


def test_a_two_handed_weapon_and_a_carried_torch_are_refused_but_the_axe_alone_is_fine():
    assert refused(carrier_room(weapon_items=(AXE,), replace_items=True)).startswith("Hand occupancy")
    engine = attack(carrier_room(weapon_items=(AXE,), replace_items=True, light="none"))
    settle(engine, {"exp-0": "wild-0"})
    assert [e.actor_id for e in journal(engine, "MELEE_RESOLVED")] == ["exp-0"]


def test_a_sword_and_shield_are_fine_when_the_light_is_magical_because_magic_takes_no_hand():
    engine = attack(carrier_room(weapon_items=(SHIELD,), light="spell"))
    settle(engine, {"exp-0": "wild-0"})
    assert [e.actor_id for e in journal(engine, "MELEE_RESOLVED")] == ["exp-0"]


def test_a_combatant_whose_hands_are_not_established_is_refused_while_carrying_a_light():
    assert "Hands available are not established" in refused(carrier_room(hands={"exp-0": None}))


def test_putting_the_light_down_frees_the_hand_so_the_shield_stays_and_no_weapon_is_switched():
    engine = carrier_room(weapon_items=(SHIELD,))
    member = next(m for m in engine.definition.members if m.encounter_actor_id == "exp-0")
    equipment = (member.equipped_items, member.selected_weapon_ref)
    assert refused(engine).startswith("Hand occupancy")
    dropped = engine.light_command(command(CommandKind.DROP, "drop", "exp-0", "t1"))
    assert dropped.accepted and dropped.consumed_action is False, "putting a light down costs no action"
    attack(engine)                                               # the same weapon and the same shield: nothing swapped
    settle(engine, {"exp-0": "wild-0"})
    after = next(m for m in engine.definition.members if m.encounter_actor_id == "exp-0")
    assert (after.equipped_items, after.selected_weapon_ref) == equipment
    resolved = journal(engine, "MELEE_RESOLVED")
    assert [e.actor_id for e in resolved] == ["exp-0"]
    ground = engine.lighting_state(scope="authority")["sources"][0]
    assert ground["grounded"] is True and ground["state"] == "LIT", "the dropped torch keeps lighting from the floor"


def test_lighting_a_torch_costs_the_round_action_so_the_same_combatant_cannot_also_attack():
    fixture, allowance = lit_fixture({**CARRIER, "wild-1": (80.0, 80.0)}, human=(), sources=(
        torch("t1", holder="exp-0", state=LightState.UNLIT, remaining=600), torch("lit", holder="exp-1")))
    engine = lit_engine(fixture, allowance)[0]
    lit = engine.light_command(command(CommandKind.IGNITE, "ignite", "exp-0", "t1"))
    assert lit.accepted and lit.consumed_action
    assert "used its action this round" in refused(engine)
    assert engine.light_command(command(CommandKind.DROP, "drop", "exp-0", "t1")).accepted, "putting it down is still free"


def test_picking_up_a_light_with_full_hands_is_refused_and_nothing_is_silently_unequipped():
    fixture, allowance = lit_fixture({**CARRIER, "wild-1": (80.0, 80.0)}, human=(),
                                     sources=(torch("t1", position=(1.0, 0.0, 0.0)),))
    engine = lit_engine(equip(fixture, "exp-0", SHIELD), allowance)[0]
    result = engine.light_command(command(CommandKind.PICK_UP, "pickup", "exp-0", "t1"))
    assert (result.accepted, result.code) == (False, "HANDS_FULL")
    member = next(m for m in engine.definition.members if m.encounter_actor_id == "exp-0")
    assert any(i.item_ref == "ordinary-shield" for i in member.equipped_items), "the shield stayed in hand"
    ground = engine.lighting_state(scope="authority")["sources"][0]
    assert ground["grounded"] is True and ground["holder_id"] is None


def test_a_sword_alone_leaves_a_hand_free_to_pick_up_a_torch_at_the_declaration_boundary():
    fixture, allowance = lit_fixture({**CARRIER, "wild-1": (80.0, 80.0)}, human=(),
                                     sources=(torch("t1", position=(1.0, 0.0, 0.0)),))
    engine = lit_engine(fixture, allowance)[0]
    taken = engine.light_command(command(CommandKind.PICK_UP, "pickup", "exp-0", "t1"))
    assert taken.accepted and taken.consumed_action
    assert "used its action this round" in refused(engine)


def test_light_handling_is_only_legal_at_the_declaration_boundary():
    engine = room({"exp-0": (15.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)}, sources=(torch("t1", holder="exp-1"),))
    attack(engine)
    late = engine.light_command(command(CommandKind.DROP, "late", "exp-1", "t1"))
    assert (late.accepted, late.code) == (False, "NOT_AT_DECLARATION_BOUNDARY")
    settle(engine, {"exp-0": "wild-0"})
    after = engine.light_command(command(CommandKind.DROP, "later", "exp-1", "t1"))
    assert after.accepted, "the next declaration boundary opens again once the round is over"


# ── Infravision is observer-specific ─────────────────────────────────────────

def dark_room_with_a_dwarf_and_a_human():
    """The dwarf stands in contact with the foe on one side, the human on the other; there is no light at all."""
    points = {"exp-0": (50.0, 5.0), "exp-1": (45.0, 0.0), "wild-0": (50.0, 0.0)}
    return room(points, vision={"exp-0": "HUMAN", "exp-1": "DWARF"})


def test_a_dwarf_sees_an_unlit_goblin_in_the_dark_that_a_human_standing_beside_it_cannot():
    engine = dark_room_with_a_dwarf_and_a_human()
    assert sees(engine, "exp-1", "wild-0") is True and sees(engine, "exp-0", "wild-0") is False
    assert engine.sight_of("exp-1", "wild-0").basis == BASIS_INFRAVISION
    assert engine.sight_of("exp-0", "wild-0").visible is False
    assert party_sees(engine) == ["wild-0"], "the party collectively sees what any one of its members sees"
    assert targets_of(engine, "exp-1") == ("wild-0",) and targets_of(engine, "exp-0") == ()


def test_the_human_beside_the_dwarf_cannot_declare_an_attack_the_dwarf_can():
    assert "No legal declared attack target" in refused(dark_room_with_a_dwarf_and_a_human(), "exp-0")
    engine = attack(dark_room_with_a_dwarf_and_a_human(), "exp-1")
    settle(engine, {"exp-1": "wild-0"})
    assert [e.actor_id for e in journal(engine, "MELEE_RESOLVED")] == ["exp-1"]


def test_a_torch_in_the_dwarfs_own_light_suppresses_infravision_for_targets_beyond_the_light():
    points = {"exp-0": (0.0, 0.0), "exp-1": (3.0, 0.0), "wild-0": (50.0, 0.0)}
    engine = room(points, vision={"exp-1": "DWARF"}, sources=(torch("t1", holder="exp-0"),))
    assert sees(engine, "exp-1", "wild-0") is False
    assert engine.sight_of("exp-1", "wild-0").reason == INFRA_BLOCKED_BY_LIGHT
    snuffed = engine.light_command(command(CommandKind.EXTINGUISH, "out", "exp-0", "t1"))
    assert snuffed.accepted
    assert sees(engine, "exp-1", "wild-0") is True               # the light is gone, so infravision works again


def test_infravision_has_a_range_and_the_goblins_own_infravision_is_its_own_fact():
    near = room({"exp-0": (0.0, 0.0), "exp-1": (0.0, 5.0), "wild-0": (60.0, 0.0)}, vision={"exp-0": "DWARF"})
    far = room({"exp-0": (0.0, 0.0), "exp-1": (0.0, 5.0), "wild-0": (60.01, 0.0)}, vision={"exp-0": "DWARF"})
    assert sees(near, "exp-0", "wild-0") is True and sees(far, "exp-0", "wild-0") is False
    assert near.sight_of("wild-0", "exp-0").basis == BASIS_INFRAVISION, "the goblin profile sees the warm dwarf too"
    assert far.sight_of("exp-0", "wild-0").reason == INFRA_OUT_OF_RANGE


def test_infravision_does_not_read_and_does_not_light_anything_for_other_observers():
    engine = dark_room_with_a_dwarf_and_a_human()
    assert engine.lighting_state(scope="player")["sources"] == [], "infravision is not a light source"
    assert engine.sight_of("exp-0", "wild-0").visible is False, "the human beside the dwarf gains nothing from its sight"


# ── Daylight is an independent environmental fact ────────────────────────────

def test_daylight_lights_everything_with_no_torch_and_torches_never_make_daylight():
    points = {"exp-0": (0.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (70.0, 0.0)}
    day = room(points, ambient=AMBIENT_DAYLIGHT)
    assert sees(day, "exp-0", "wild-0") is True and day.sight_of("exp-0", "wild-0").basis == BASIS_DAYLIGHT
    assert dict(day.lighting_environment_facts()) == {"FULL_DAYLIGHT": True}
    night = room(points, sources=(torch("t1", holder="exp-0"), light_spell("s1", anchor="exp-1")))
    assert dict(night.lighting_environment_facts()) == {"FULL_DAYLIGHT": False}, "torch and magic are not daylight"
    assert sees(night, "exp-0", "wild-0") is False


def test_toggling_the_ambient_light_is_a_boundary_event_that_recomputes_sight_and_bumps_the_version():
    engine = room({"exp-0": (0.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (70.0, 0.0)})
    before = engine.version
    assert sees(engine, "exp-0", "wild-0") is False
    assert engine.set_ambient_light(AMBIENT_DAYLIGHT) is True
    assert engine.version > before and sees(engine, "exp-0", "wild-0") is True
    assert dict(engine.lighting_environment_facts()) == {"FULL_DAYLIGHT": True}
    assert engine.set_ambient_light(AMBIENT_DAYLIGHT) is False, "no change, no new version"
    assert engine.set_ambient_light(AMBIENT_DARKNESS) is True and sees(engine, "exp-0", "wild-0") is False
    with pytest.raises(CombatError):
        engine.set_ambient_light("TWILIGHT")


def test_daylight_with_every_light_out_is_still_daylight():
    engine = room({"exp-0": (0.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)}, ambient=AMBIENT_DAYLIGHT,
                  sources=(torch("t1", holder="exp-0"),))
    assert engine.light_command(command(CommandKind.EXTINGUISH, "out", "exp-0", "t1")).accepted
    assert dict(engine.lighting_environment_facts()) == {"FULL_DAYLIGHT": True} and sees(engine, "exp-1", "wild-0") is True


def test_daylight_is_not_a_light_source_and_draws_no_emitters():
    engine = room({"exp-0": (0.0, 0.0), "exp-1": (3.0, 12.0), "wild-0": (20.0, 0.0)}, ambient=AMBIENT_DAYLIGHT)
    assert engine.lighting_state(scope="player")["sources"] == []
    assert engine.lighting_state(scope="player")["ambient"] == AMBIENT_DAYLIGHT
