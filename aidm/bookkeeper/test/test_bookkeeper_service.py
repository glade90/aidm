"""AIDM-DES-018.2.3 — the Bookkeeper: one authority for light state in every game mode.

Purpose: Prove that exploration, encounter and combat call the SAME typed light operation and only the current mode
         decides permission, action consumption and time cost; that every mutation is atomic and an exact replay is safe;
         that a refuel spends exactly one flask; that a combat opens and closes on the same ledger and clock without
         re-seeding or leaking an allowance; and that the Bookkeeper reads the GameClock and never advances it.
Usage:   python -m pytest aidm/bookkeeper/test/test_bookkeeper_service.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 integration: new.
"""
from __future__ import annotations

import pytest

from aidm.bookkeeper.exploration import ExplorationStandIn
from aidm.bookkeeper.modes import CombatFacts, GameMode
from aidm.bookkeeper.service import Bookkeeper, BookkeeperError, CombatLighting, LightFacts
from aidm.bookkeeper.test.bookkeeper_support import HERE, SIDES, START, cmd, grounded, held, opened, scene_with
from aidm.illumination.geometry import AMBIENT_DAYLIGHT, AMBIENT_DARKNESS
from aidm.illumination.ledger import CommandKind, LightCommand, LightSeed, LightState
from aidm.illumination.runtime import ActorLightFacts
from aidm.illumination.test.lighting_support import reference

IGNITE, EXTINGUISH, DROP, PICK_UP, TRANSFER, REFUEL = (CommandKind.IGNITE, CommandKind.EXTINGUISH, CommandKind.DROP,
                                                       CommandKind.PICK_UP, CommandKind.TRANSFER, CommandKind.REFUEL)
TORCH_SECONDS = reference().light("TORCH").burn_seconds
LANTERN_SECONDS = reference().light("LANTERN").burn_seconds
FOE_SIDES = {**SIDES, "foe": "wild"}


def at(round_index, boundary=True, encounter="enc-1"):
    return CombatFacts(encounter, round_index, boundary)


def in_combat(*seeds, fuel=(), encounter="enc-1", **kwargs):
    bk, expedition = opened(*seeds, fuel=fuel, **kwargs)
    bk.begin_combat(encounter, sides=SIDES)
    return bk, expedition


# ── One operation, three modes ───────────────────────────────────────────────

def test_in_exploration_light_handling_needs_no_boundary_has_no_budget_and_costs_no_time():
    bk, _ = opened(held("t1", state=LightState.UNLIT, remaining=1200))
    before = bk.clock_seconds
    receipts = [bk.light(cmd(kind)) for kind in (IGNITE, EXTINGUISH, IGNITE, DROP)]
    assert [r.accepted for r in receipts] == [True] * 4, "four light actions by one actor in one instant"
    assert {r.mode for r in receipts} == {"EXPLORATION"}
    assert not any(r.consumed_action for r in receipts) and {r.time_cost_seconds for r in receipts} == {0}
    assert bk.clock_seconds == before and {r.clock_seconds for r in receipts} == {before}


def test_an_encounter_before_initiative_is_the_same_free_light_handling():
    bk, _ = opened(held("t1", state=LightState.UNLIT, remaining=1200))
    assert bk.begin_encounter() is GameMode.ENCOUNTER
    first, second = bk.light(cmd(IGNITE)), bk.light(cmd(EXTINGUISH))
    assert (first.accepted, second.accepted, first.mode, first.consumed_action) == (True, True, "ENCOUNTER", False)
    assert bk.end_encounter() is GameMode.EXPLORATION


def test_in_combat_a_light_action_needs_the_round_context_the_boundary_and_the_right_encounter():
    bk, _ = in_combat(held("t1", state=LightState.UNLIT, remaining=1200))
    command = cmd(IGNITE)
    version = bk.ledger.version
    assert bk.light(command).code == "COMBAT_CONTEXT_MISSING"
    assert bk.light(command, combat=at(1, boundary=False)).code == "NOT_AT_DECLARATION_BOUNDARY"
    assert bk.light(command, combat=at(1, encounter="elsewhere")).code == "WRONG_ENCOUNTER"
    assert bk.ledger.version == version and bk.ledger.get("t1").state is LightState.UNLIT, "refusals change nothing"
    done = bk.light(command, combat=at(1))
    assert (done.accepted, done.mode, done.consumed_action, done.time_cost_seconds) == (True, "COMBAT", True, 0)


def test_in_combat_one_light_action_per_actor_per_round_a_drop_is_free_and_the_next_round_is_fresh():
    bk, _ = in_combat(held("a", holder="pc", state=LightState.UNLIT, remaining=900),
                      held("b", holder="ally", state=LightState.UNLIT, remaining=900))
    assert bk.light(cmd(IGNITE, "pc", "a"), combat=at(1)).accepted
    second = bk.light(cmd(EXTINGUISH, "pc", "a"), combat=at(1))
    assert (second.accepted, second.code, second.consumed_action) == (False, "ACTION_ALREADY_USED", False)
    assert bk.light(cmd(IGNITE, "ally", "b"), combat=at(1)).accepted, "the budget is per actor, not per side"
    free = bk.light(cmd(DROP, "pc", "a"), combat=at(1))
    assert (free.accepted, free.consumed_action) == (True, False), "putting a light down never costs the action"
    assert bk.light(cmd(PICK_UP, "pc", "a"), combat=at(1)).code == "ACTION_ALREADY_USED"
    assert bk.light(cmd(PICK_UP, "pc", "a"), combat=at(2)).accepted
    assert bk.actions_used(2) == {"pc": "PICK_UP"}, "round 2 has its own budget"
    assert bk.actions_used(1) == {"pc": "IGNITE", "ally": "IGNITE"}


def test_a_combat_allowance_cannot_leak_into_exploration_after_the_fight():
    """The defect found in UAT: the combat restriction stayed active after exploration time moved on."""
    bk, _ = in_combat(held("t1", state=LightState.UNLIT, remaining=1200))
    assert bk.light(cmd(IGNITE), combat=at(1)).consumed_action
    assert bk.action_used(1, "pc") == "IGNITE"
    closed = bk.end_combat("enc-1", opposition=(), fallen=(), positions=HERE, equipment_hands={"pc": 1, "ally": 1})
    assert closed.mode == "EXPLORATION" and bk.mode is GameMode.EXPLORATION
    assert bk.action_used(1, "pc") is None and bk.actions_used(1) == {}, "the latch died with the combat"
    now = bk.light(cmd(EXTINGUISH))
    assert (now.accepted, now.code, now.consumed_action) == (True, "OK", False)


def test_a_combat_allowance_is_void_once_any_game_time_has_passed():
    bk, expedition = in_combat(held("t1", state=LightState.UNLIT, remaining=1200))
    assert bk.light(cmd(IGNITE), combat=at(1)).accepted
    assert bk.light(cmd(EXTINGUISH), combat=at(1)).code == "ACTION_ALREADY_USED"
    bk.switch_mode(GameMode.EXPLORATION, encounter_id="enc-1")
    assert ExplorationStandIn(expedition).pass_turn("t-1").accepted
    bk.switch_mode(GameMode.COMBAT, encounter_id="enc-1")
    assert bk.action_used(1, "pc") is None, "the allowance was granted at a game second that is gone"
    assert bk.light(cmd(EXTINGUISH), combat=at(1)).accepted


# ── Exactly-once, atomic, replay-safe ────────────────────────────────────────

def test_an_exact_replay_returns_the_original_receipt_with_no_second_effect():
    bk, _ = opened(held("l1", profile="LANTERN", state=LightState.UNLIT, remaining=100), fuel=(("pc", 2),))
    command = cmd(REFUEL, "pc", "l1")
    first = bk.light(command)
    version = bk.ledger.version
    again = bk.light(command)
    assert first.accepted and first.changed and again.replayed and not again.changed
    assert (again.code, again.detail, again.ledger_version) == (first.code, first.detail, first.ledger_version)
    assert bk.ledger.fuel_flasks("pc") == 1 and bk.ledger.version == version, "no second flask, no second version"


def test_the_same_command_id_cannot_be_reused_for_a_different_command():
    bk, _ = opened(held("t1", state=LightState.UNLIT, remaining=100))
    command = cmd(IGNITE)
    assert bk.light(command).accepted
    other = LightCommand(EXTINGUISH, command.command_id, "pc", "t1")
    assert bk.light(other).code == "COMMAND_ID_REUSED"
    assert bk.ledger.get("t1").state is LightState.LIT


def test_a_refused_command_is_not_remembered_so_the_same_id_can_be_retried_once_it_is_legal():
    bk, _ = opened(grounded("t1", at=(40.0, 0.0, 0.0), state=LightState.UNLIT, remaining=100))
    command = cmd(IGNITE)
    assert bk.light(command).code == "NO_ACCESS"
    bk.record_positions({"pc": (39.0, 0.0, 0.0)})
    assert bk.light(command).accepted


def test_a_preview_answers_like_light_and_changes_nothing():
    bk, _ = in_combat(held("t1", state=LightState.UNLIT, remaining=600))
    version = bk.ledger.version
    command = cmd(IGNITE)
    seen = bk.preview_light(command, combat=at(1))
    assert seen.accepted and seen.preview and seen.consumed_action and not seen.changed
    assert bk.ledger.version == version and bk.action_used(1, "pc") is None and bk.ledger.get("t1").state is LightState.UNLIT
    assert bk.light(command, combat=at(1)).accepted, "a preview did not use up the command id or the action"
    assert bk.preview_light(cmd(EXTINGUISH), combat=at(1)).code == "ACTION_ALREADY_USED"
    assert bk.preview_light(cmd(EXTINGUISH), combat=at(1, boundary=False)).code == "NOT_AT_DECLARATION_BOUNDARY"


def test_malformed_input_is_an_integration_error_not_a_rule_refusal():
    bk, _ = opened(held("t1"))
    with pytest.raises(BookkeeperError):
        bk.light("extinguish the torch")                                                  # type: ignore[arg-type]
    with pytest.raises(BookkeeperError):
        bk.light(cmd(EXTINGUISH), {"positions": {}})                                      # type: ignore[arg-type]
    with pytest.raises(BookkeeperError):
        bk.light(cmd(EXTINGUISH), combat="round 1")                                       # type: ignore[arg-type]


def test_the_bookkeeper_reads_the_game_clock_and_never_advances_it():
    bk, expedition = in_combat(held("t1", state=LightState.UNLIT, remaining=600), grounded("g1"))
    clock, version = expedition.clock, expedition.clock.read_clock().version
    for command in (cmd(IGNITE), cmd(EXTINGUISH), cmd(DROP)):
        bk.light(command, combat=at(1))
        bk.preview_light(command, combat=at(1))
    bk.sync()
    bk.end_combat("enc-1", opposition=(), fallen=(), positions=HERE, equipment_hands={"pc": 1, "ally": 1})
    assert clock.read_clock().version == version and clock.read_clock().elapsed_game_seconds == START


# ── Refuelling and oil ───────────────────────────────────────────────────────

def test_refuelling_spends_exactly_one_flask_restores_the_full_burn_and_duplicates_nothing():
    bk, _ = opened(held("l1", profile="LANTERN", state=LightState.UNLIT, remaining=100), fuel=(("pc", 2),))
    assert bk.ledger.fuel_flasks("pc") == 2 and bk.ledger.get("l1").remaining_seconds == 100
    receipt = bk.light(cmd(REFUEL, "pc", "l1"))
    assert receipt.accepted and receipt.detail["flasks_left"] == 1
    assert bk.ledger.fuel_flasks("pc") == 1, "exactly one flask of oil is consumed"
    assert bk.ledger.get("l1").remaining_seconds == LANTERN_SECONDS == receipt.detail["remaining_seconds"]
    assert bk.ledger.fuel_flasks("ally") == 0, "and nobody else's stock changes (no duplicated fuel)"
    full = bk.light(cmd(REFUEL, "pc", "l1"))
    assert (full.accepted, full.code) == (False, "ALREADY_FULL") and bk.ledger.fuel_flasks("pc") == 1


def test_a_refuel_in_combat_costs_the_action_and_a_refuel_without_oil_is_refused():
    bk, _ = in_combat(held("l1", profile="LANTERN", state=LightState.UNLIT, remaining=100), fuel=(("pc", 1),))
    done = bk.light(cmd(REFUEL, "pc", "l1"), combat=at(1))
    assert (done.accepted, done.consumed_action) == (True, True) and bk.ledger.fuel_flasks("pc") == 0
    bk2, _ = opened(held("l1", profile="LANTERN", state=LightState.UNLIT, remaining=100))
    dry = bk2.light(cmd(REFUEL, "pc", "l1"))
    assert (dry.accepted, dry.code) == (False, "NO_FUEL_STOCK") and bk2.ledger.get("l1").remaining_seconds == 100


# ── Positions, equipment and awareness outside combat ────────────────────────

def test_outside_combat_reach_comes_from_the_last_known_placements_and_the_host_may_override():
    bk, _ = opened(grounded("g1", at=(2.0, 0.0, 0.0), state=LightState.UNLIT, remaining=100), placements={})
    assert bk.light(cmd(IGNITE, "pc", "g1")).code == "UNKNOWN_POSITION", "no position, no reach: fail closed"
    bk.record_positions({"pc": (0.0, 0.0, 0.0)})
    assert bk.light(cmd(IGNITE, "pc", "g1"), LightFacts(positions={"pc": (50.0, 0.0, 0.0)})).code == "NO_ACCESS"
    assert bk.light(cmd(IGNITE, "pc", "g1")).accepted


def test_unknown_equipment_occupancy_fails_closed_until_the_host_reports_it():
    bk, _ = opened(grounded("g1", at=(1.0, 0.0, 0.0)), equipment={})
    assert bk.light(cmd(PICK_UP, "pc", "g1")).code == "HANDS_UNKNOWN"
    bk.record_equipment({"pc": 2})
    assert bk.light(cmd(PICK_UP, "pc", "g1")).code == "HANDS_FULL"
    assert bk.light(cmd(PICK_UP, "pc", "g1"), LightFacts(equipment_hands={"pc": 1})).accepted


def test_witnesses_default_to_the_actors_own_side_and_the_host_can_name_more():
    bk, _ = opened(held("a", state=LightState.UNLIT, remaining=100), held("b", holder="ally", state=LightState.UNLIT, remaining=100))
    bk.light(cmd(IGNITE, "pc", "a"))
    bk.light(cmd(IGNITE, "ally", "b"), LightFacts(witness_sides=frozenset({"wild"})))
    assert bk.ledger.get("a").known_to_sides == frozenset({"party"})
    assert bk.ledger.get("b").known_to_sides == frozenset({"party", "wild"})


# ── Combat opens and closes on the same state ────────────────────────────────

def foe_scene(*extra_sources, fuel=(), ambient=AMBIENT_DAYLIGHT):
    """The encounter's own scene: the whole roster, a different ambient and a RE-LISTED party torch in a fresh state."""
    return scene_with(held("t1", state=LightState.UNLIT, remaining=TORCH_SECONDS), *extra_sources, fuel=fuel,
                      sides=FOE_SIDES, ambient=ambient)


def test_a_combat_adopts_the_expeditions_state_and_never_re_seeds_it():
    bk, expedition = opened(held("t1", state=LightState.UNLIT, remaining=TORCH_SECONDS), fuel=(("pc", 1),))
    assert bk.light(cmd(IGNITE)).accepted
    assert ExplorationStandIn(expedition).pass_turn("t-1").accepted and ExplorationStandIn(expedition).pass_turn("t-2").accepted
    burnt = bk.ledger.remaining_at(bk.ledger.get("t1"))
    assert burnt == TORCH_SECONDS - 1200
    entry = bk.begin_combat("enc-1", sides=FOE_SIDES, scene=foe_scene(held("foe-torch", holder="foe"), fuel=(("pc", 5),)))
    assert entry.registered_actors == ("foe",) and entry.admitted_sources == ("foe-torch",)
    assert bk.ledger.get("t1").state is LightState.LIT and bk.ledger.remaining_at(bk.ledger.get("t1")) == burnt, \
        "the torch keeps burning on the SAME budget; the scene's fresh, unlit copy is ignored"
    assert bk.ledger.fuel_flasks("pc") == 1, "oil is never refilled by a new encounter"
    assert bk.runtime.ambient == AMBIENT_DARKNESS, "ambient light belongs to the world, not to the encounter's fixture"
    assert bk.clock_seconds == START + 1200 and bk.mode is GameMode.COMBAT and bk.encounter_id == "enc-1"


def test_beginning_a_combat_is_idempotent_for_its_own_encounter_and_refused_for_another():
    bk, _ = opened(held("t1"))
    bk.begin_combat("enc-1", sides=SIDES)
    assert bk.begin_combat("enc-1", sides=SIDES).registered_actors == ()
    with pytest.raises(BookkeeperError):
        bk.begin_combat("enc-2", sides=SIDES)
    with pytest.raises(BookkeeperError):
        bk.begin_encounter()


def test_a_combat_needs_vision_facts_for_every_new_combatant_and_a_refusal_leaves_everything_as_it_was():
    bk, _ = opened(held("t1"))
    before = (bk.ledger.snapshot(), bk.runtime.actor_sides, bk.mode, bk.encounter_id)
    with pytest.raises(BookkeeperError):
        bk.begin_combat("enc-1", sides=FOE_SIDES)                                         # no scene for the new foe
    broken = scene_with(held("foe-torch", holder="nobody"), sides=FOE_SIDES)
    with pytest.raises(BookkeeperError):
        bk.begin_combat("enc-1", sides=FOE_SIDES, scene=broken)                           # a light held by no one known
    wrong_side = {"pc": "wild", "ally": "party"}
    with pytest.raises(BookkeeperError):
        bk.begin_combat("enc-1", sides=wrong_side)                                        # a combatant cannot change side
    with pytest.raises(BookkeeperError):
        bk.begin_combat("enc-1", sides={"foe": "wild"}, scene=foe_scene())                # the party is not in this combat
    assert (bk.ledger.snapshot(), bk.runtime.actor_sides, bk.mode, bk.encounter_id) == before


def test_ending_a_combat_keeps_the_party_lights_and_leaves_the_opposition_lights_burning_where_they_stood():
    bk, _ = opened(held("mine"), held("fallen-torch", holder="ally"))
    bk.begin_combat("enc-1", sides=FOE_SIDES, scene=scene_with(held("foe-torch", holder="foe"), sides=FOE_SIDES))
    positions = {"pc": (0.0, 0.0, 0.0), "ally": (4.0, 6.0, 0.0), "foe": (20.0, 5.0, 0.0)}
    closed = bk.end_combat("enc-1", opposition=("foe",), fallen=("ally",), positions=positions,
                           equipment_hands={"pc": 1, "ally": 1, "foe": 1})
    assert closed.dropped_sources == ("fallen-torch", "foe-torch") and bk.mode is GameMode.EXPLORATION
    mine, theirs, fell = (bk.ledger.get(s) for s in ("mine", "foe-torch", "fallen-torch"))
    assert mine.holder_id == "pc" and mine.state is LightState.LIT
    assert (theirs.position, theirs.state, theirs.holder_id) == ((20.0, 5.0, 0.0), LightState.LIT, None)
    assert fell.position == (4.0, 6.0, 0.0) and "party" in theirs.known_to_sides, "the party was there and knows of it"
    assert bk.placements()["foe"] == (20.0, 5.0, 0.0) and bk.equipment_hands()["pc"] == 1
    with pytest.raises(BookkeeperError):
        bk.end_combat("enc-1", opposition=(), fallen=(), positions=positions, equipment_hands={})   # already closed
    with pytest.raises(BookkeeperError):
        bk.end_combat("elsewhere", opposition=(), fallen=(), positions=positions, equipment_hands={})


# ── A combatant who falls cannot keep hold of a light ────────────────────────

FALL_AT = {"pc": (0.0, 0.0, 0.0), "ally": (4.0, 6.0, 0.0), "foe": (20.0, 5.0, 0.0)}
FOE_HANDS = {"pc": 1, "ally": 1, "foe": 1}


def foe_combat(*foe_seeds):
    """A combat against one foe carrying the given lights, opened on a party that holds one torch."""
    bk, expedition = opened(held("mine"))
    bk.begin_combat("enc-1", sides=FOE_SIDES, scene=scene_with(*foe_seeds, sides=FOE_SIDES),
                    equipment_hands=FOE_HANDS, positions=FALL_AT)
    return bk, expedition


def fall(bk, actor="foe", round_index=2, positions=FALL_AT):
    return bk.release_fallen("enc-1", actor, round_index=round_index, positions=positions, witness_sides={"party"})


def test_a_fallen_carrier_puts_the_light_on_the_ground_where_it_fell_and_it_keeps_its_remaining_burn():
    bk, _ = foe_combat(held("foe-torch", holder="foe", remaining=600))
    version, deadline = bk.ledger.version, bk.ledger.get("foe-torch").expires_at
    released = fall(bk)
    assert [(f.source_id, f.holder_id, f.position, f.state, f.remaining_seconds) for f in released] == [
        ("foe-torch", "foe", (20.0, 5.0, 0.0), "LIT", 600)]
    source = bk.ledger.get("foe-torch")
    assert (source.holder_id, source.anchor_id, source.position, source.state) == (None, None, (20.0, 5.0, 0.0),
                                                                                 LightState.LIT)
    assert source.expires_at == deadline, "the same burn deadline: nothing was added or lost"
    assert bk.ledger.held_by("foe") == () and source.grounded
    assert {"wild", "party"} <= set(source.known_to_sides), "the owner's side and the witnesses know where it lies"
    assert bk.ledger.version == version + 1, "one atomic transition"
    assert bk.mode is GameMode.COMBAT and bk.action_used(2, "foe") is None, "nobody chose this: no action is spent"


def test_the_ground_light_keeps_burning_down_on_the_game_clock_after_its_carrier_fell():
    bk, expedition = foe_combat(held("foe-torch", holder="foe", remaining=1500))
    fall(bk)
    bk.switch_mode(GameMode.EXPLORATION, encounter_id="enc-1")
    assert bk.ledger.remaining_at(bk.ledger.get("foe-torch")) == 1500
    assert ExplorationStandIn(expedition).pass_turn("t-1").accepted
    after = bk.ledger.get("foe-torch")
    assert after.holder_id is None and after.state is LightState.LIT and 0 < bk.ledger.remaining_at(after) < 1500


def test_releasing_is_idempotent_and_a_second_call_changes_nothing():
    bk, _ = foe_combat(held("foe-torch", holder="foe"))
    fall(bk)
    version, snapshot = bk.ledger.version, bk.ledger.snapshot()
    assert fall(bk) == () and bk.ledger.version == version and bk.ledger.snapshot() == snapshot


def test_every_light_the_fallen_carried_goes_down_once_and_other_lights_are_untouched():
    bk, _ = foe_combat(held("foe-torch", holder="foe"), held("foe-lantern", holder="foe", profile="LANTERN"))
    assert [f.source_id for f in fall(bk, round_index=3)] == ["foe-lantern", "foe-torch"], "both, once, stable order"
    assert bk.ledger.get("mine").holder_id == "pc", "the party's own torch is not affected"
    assert sorted(s.source_id for s in bk.ledger.lit_sources()) == ["foe-lantern", "foe-torch", "mine"], "no duplicate"


def test_a_light_lying_where_a_carrier_fell_can_be_picked_up_in_reach_and_not_out_of_it():
    bk, _ = foe_combat(held("foe-torch", holder="foe"))
    fall(bk)
    far = bk.light(cmd(PICK_UP, "ally", "foe-torch"), LightFacts(positions=FALL_AT), combat=at(2))
    assert (far.accepted, far.code) == (False, "NO_ACCESS"), "the torch lies far from the nearest reach"
    near = {**FALL_AT, "ally": (21.0, 5.0, 0.0)}
    taken = bk.light(cmd(PICK_UP, "ally", "foe-torch"), LightFacts(positions=near), combat=at(2))
    assert (taken.accepted, taken.consumed_action) == (True, True) and bk.ledger.get("foe-torch").holder_id == "ally"


def test_a_release_needs_the_open_combat_a_known_place_and_a_known_combatant_and_failure_changes_nothing():
    bk, _ = foe_combat(held("foe-torch", holder="foe"))
    before = (bk.ledger.snapshot(), bk.ledger.version)
    with pytest.raises(BookkeeperError):
        fall(bk, actor="nobody")
    with pytest.raises(BookkeeperError):
        bk.release_fallen("elsewhere", "foe", round_index=1, positions=FALL_AT, witness_sides={"party"})
    assert (bk.ledger.snapshot(), bk.ledger.version) == before
    unplaced, _ = opened(held("mine"))
    unplaced.begin_combat("enc-1", sides=FOE_SIDES, scene=scene_with(held("foe-torch", holder="foe"), sides=FOE_SIDES))
    with pytest.raises(BookkeeperError):
        fall(unplaced, positions={"pc": (0.0, 0.0, 0.0)})                                 # nowhere to put it down
    assert unplaced.ledger.get("foe-torch").holder_id == "foe"
    bk.end_combat("enc-1", opposition=("foe",), fallen=(), positions=FALL_AT, equipment_hands=FOE_HANDS)
    with pytest.raises(BookkeeperError):
        fall(bk)                                                                          # the combat is closed


def test_ending_the_combat_does_not_drop_a_light_that_was_already_released_when_its_carrier_fell():
    bk, _ = foe_combat(held("foe-torch", holder="foe"))
    fall(bk)
    closed = bk.end_combat("enc-1", opposition=("foe",), fallen=("foe",), positions=FALL_AT, equipment_hands=FOE_HANDS)
    assert closed.dropped_sources == (), "nothing left in its hands, so the end of the fight drops nothing twice"
    assert bk.ledger.get("foe-torch").position == (20.0, 5.0, 0.0)


def test_the_party_can_pick_up_what_a_fight_left_lying_in_reach_during_exploration():
    bk, _ = opened(held("mine", holder="ally"))
    bk.begin_combat("enc-1", sides=FOE_SIDES, scene=scene_with(held("foe-torch", holder="foe"), sides=FOE_SIDES))
    bk.end_combat("enc-1", opposition=("foe",), fallen=(), positions={"pc": (18.0, 5.0, 0.0), "ally": (3.0, 0.0, 0.0),
                                                                     "foe": (20.0, 5.0, 0.0)},
                  equipment_hands={"pc": 1, "ally": 1, "foe": 1})
    taken = bk.light(cmd(PICK_UP, "pc", "foe-torch"))
    assert (taken.accepted, taken.mode, taken.consumed_action) == (True, "EXPLORATION", False)
    assert bk.ledger.get("foe-torch").holder_id == "pc"


# ── Time ─────────────────────────────────────────────────────────────────────

def test_burn_outs_follow_the_game_clock_are_journaled_once_and_read_by_cursor():
    bk, expedition = opened(held("short", remaining=300), held("long", holder="ally", remaining=900))
    start = bk.expiry_cursor
    host = ExplorationStandIn(expedition)
    first = host.pass_turn("t-1")                                  # 600 s: the short torch (300 s) is spent
    assert first.accepted and [e.source_id for e in first.expired] == ["short"]
    assert bk.ledger.get("short").state is LightState.EXHAUSTED and bk.ledger.get("long").state is LightState.LIT
    assert bk.sync() == () and bk.expiry_cursor == start + 1, "a second sync finds nothing new"
    middle = bk.expiry_cursor
    second = host.pass_turn("t-2")
    assert [e.source_id for e in second.expired] == ["long"]
    assert [e.receipt.source_id for e in bk.expiries_since(start)] == ["short", "long"]
    assert [e.receipt.source_id for e in bk.expiries_since(middle)] == ["long"]
    with pytest.raises(BookkeeperError):
        bk.expiries_since(99)


def test_ambient_light_is_a_mode_gated_environment_change():
    bk, _ = opened(held("t1"))
    assert bk.set_ambient(AMBIENT_DAYLIGHT) is True and bk.set_ambient(AMBIENT_DAYLIGHT) is False
    with pytest.raises(BookkeeperError):
        bk.set_ambient("moonbeam")
    bk.begin_combat("enc-1", sides=SIDES)
    with pytest.raises(BookkeeperError):
        bk.set_ambient(AMBIENT_DARKNESS)                                                  # no combat context at all
    with pytest.raises(BookkeeperError):
        bk.set_ambient(AMBIENT_DARKNESS, combat=at(1, boundary=False))
    assert bk.set_ambient(AMBIENT_DARKNESS, combat=at(1)) is True


# ── Modes ────────────────────────────────────────────────────────────────────

def test_mode_transitions_are_explicit_and_only_exploration_lets_time_pass():
    bk, _ = opened(held("t1"))
    assert bk.mode is GameMode.EXPLORATION and bk.time_may_pass
    bk.begin_encounter()
    assert bk.mode is GameMode.ENCOUNTER and not bk.time_may_pass
    with pytest.raises(BookkeeperError):
        bk.begin_encounter()
    bk.end_encounter()
    with pytest.raises(BookkeeperError):
        bk.end_encounter()
    bk.begin_combat("enc-1", sides=SIDES)
    assert bk.mode is GameMode.COMBAT and not bk.time_may_pass
    assert bk.switch_mode(GameMode.EXPLORATION, encounter_id="enc-1") is GameMode.EXPLORATION and bk.time_may_pass
    with pytest.raises(BookkeeperError):
        bk.switch_mode(GameMode.COMBAT, encounter_id="another")
    with pytest.raises(BookkeeperError):
        bk.switch_mode("COMBAT", encounter_id="enc-1")                                    # type: ignore[arg-type]


def test_a_bookkeeper_cannot_be_opened_in_combat_mode_or_without_the_real_clock():
    with pytest.raises(BookkeeperError):
        opened(held("t1"), mode=GameMode.COMBAT)
    bk, _ = opened(held("t1"))
    with pytest.raises(BookkeeperError):
        Bookkeeper(bk.runtime, object())                                                  # type: ignore[arg-type]
    with pytest.raises(BookkeeperError):
        CombatLighting("not a bookkeeper")                                                # type: ignore[arg-type]


# ── The exploration stand-in ─────────────────────────────────────────────────

def test_the_stand_in_passes_a_verified_exploration_turn_only_in_exploration_mode():
    bk, expedition = opened(held("t1", state=LightState.UNLIT, remaining=600))
    host = ExplorationStandIn(expedition, expedition_id="camp")
    seen = host.pass_turn(preview=True)
    assert seen.accepted and seen.preview and bk.clock_seconds == START
    passed = host.pass_turn("turn-1")
    assert (passed.accepted, passed.turn_id, passed.clock_seconds) == (True, "turn-1", START + 600)
    repeat = host.pass_turn("turn-1")
    assert (repeat.accepted, repeat.code) == (False, "CLOCK_REFUSED") and bk.clock_seconds == START + 600
    bk.begin_encounter()
    refused = host.pass_turn("turn-2")
    assert (refused.accepted, refused.code) == (False, "TIME_NOT_ALLOWED_IN_MODE") and bk.clock_seconds == START + 600
    bk.end_encounter()
    bk.begin_combat("enc-1", sides=SIDES)
    assert host.pass_turn("turn-3").code == "TIME_NOT_ALLOWED_IN_MODE"


def test_the_game_clock_still_has_the_last_word_on_unresolved_combat():
    bk, expedition = opened(held("t1"))
    bk.begin_combat("enc-1", sides=SIDES)
    bk.switch_mode(GameMode.EXPLORATION, encounter_id="enc-1")
    host = ExplorationStandIn(expedition)
    assert host.pass_turn("early").accepted, "no round has been accounted yet, so the clock has no unfinished combat"
    from aidm.timekeeping.clock import ClockCommand, ClockRoundCompleted
    clock, authority = expedition.clock, expedition.clock_authority
    envelope = ClockCommand(clock.clock_id, "COMBAT", "e1:clock", "e1", clock.read_clock().version, clock.profile.ref, "e1")
    clock.complete_combat_round(ClockRoundCompleted(envelope, "enc-1", 1, authority.completed_round(clock.clock_id, "e1", "enc-1", 1)))
    refused = host.pass_turn("late")
    assert (refused.accepted, refused.code) == (False, "CLOCK_REFUSED")
    assert "unresolved combat" in refused.message
