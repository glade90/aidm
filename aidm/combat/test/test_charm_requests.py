"""AIDM-DES-001.4.2 — a character asks things of a creature that is under the influence of his spell.

First the engine and the Bookkeeper: who may ask, who may then fight whom, and that all of it ends with the effect.
Then the whole path from the player's sentence to the creature's own plan, behind the real web app.
"""
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from aidm.combat.batch_modifiers import BatchModifierLedger, target_rule_fact
from aidm.combat.engine import CombatError
from aidm.combat.dice import Die, DiceRoller, FixedRollSource
from aidm.combat.modifiers import RuleBundle
from aidm.combat.morale import MoraleProcessor, MoraleSubject, MoraleSubjectType
from aidm.combat.party_plan import (ASSESSMENT_FIELDS, MovementOrder, Proposal, ask_for_orders, independent_plan, order_dict,
                                     plan_context)
from aidm.combat.session import CombatSessionService
from aidm.combat.spell_lab import SWORD
from aidm.combat.state import Controller
from aidm.combat.test.spell_support import *
from aidm.combat.test.test_read_only_queries import reply as dm_reply
from aidm.combat.test.test_spell_casting import refused
from aidm.combat.test.test_spell_conversation import Planner, Table, also_reported, cast, hold, plan
from aidm.dm.combat_queries import DecisionError, creature_order_variant, ROUND_SCHEMA, validate_decision
from aidm.movement import MoveIntent

HIT, MISS = 20, 1
CHARM_3 = spell("CHARM_PERSON", target_id="orc-3")


def charmed(*dice, where="u01-charm", **options):
    """Round 2 with Orc 3 charmed by Ralt."""
    engine, _, source = battle(where, *PARTY_FIRST, 2, *dice, **options)
    play(engine, {"ralt": CHARM_3})
    assert states(engine, "orc-3") == ["CHARMED"]
    return engine, source


def ask(engine, text="Defend Ralt.", *, by="ralt", creature="orc-3", operation="SET", concerns=("ralt",)):
    engine.instruct_creature(commander_actor_id=by, creature_actor_id=creature, operation=operation,
                             words="Ralt tells Orc 3 to defend him", text=text if operation == "SET" else None,
                             concerns=concerns if operation == "SET" else (), answer="Orc 3 grunts.")


def beside_orc_4(name="u01-charm", *, frail=False):
    """The lab battle with Orc 3 already standing next to Orc 4, one move from Ralt and far from Alho."""
    lab = scene(name, people=(("ralt", "Ralt", "magic-user", 20, 25, *scene(name).people[0][5:]), scene(name).people[1]))
    spots = {"orc-3": (45, 25), "orc-4": (45, 30)}
    return replace(lab, foes=tuple((*f[:3], *spots.get(f[0], f[3:5]), 6 if frail and f[0] == "orc-4" else f[5], *f[6:])
                                   for f in lab.foes))


# ---- who may ask, and what that costs --------------------------------------------------------------------------------------
def test_what_the_creature_agreed_to_is_kept_by_the_bookkeeper_with_the_charm_and_costs_nothing():
    engine, dice = charmed()
    before, side = (dice.cursor, engine.version, engine.effects.now, engine.casting.ready("ralt")), engine._actors["orc-3"].side_id
    assert engine.influence_on("orc-3").instruction is None and engine.influence_on("orc-4") is None
    ask(engine)
    held = engine.influence_on("orc-3")
    assert (held.source_id, held.label, held.instruction.text, held.instruction.concerns) == ("ralt", "CHARMED", "Defend Ralt.", ("ralt",))
    assert "NPC companion" in held.takes_requests and "NPC companion" not in held.rule_text  # the spell reading never sees it
    assert engine.effects.open_effects()[0]["agreed_instruction"] == "Defend Ralt."
    ask(engine, "Attack Orc 4.", concerns=("orc-4",))                                      # the newest one counts
    assert engine.influence_on("orc-3").instruction.text == "Attack Orc 4."
    ask(engine, operation="REFUSED")                                                       # a refusal changes nothing
    assert engine.influence_on("orc-3").instruction.text == "Attack Orc 4."
    ask(engine, operation="CLEAR")
    assert engine.influence_on("orc-3").instruction is None and "agreed_instruction" not in engine.effects.open_effects()[0]
    assert (dice.cursor, engine.version, engine.effects.now, engine.casting.ready("ralt")) == before
    assert engine._actors["orc-3"].side_id == side and engine.awaiting_round_declaration()
    told = events(engine, "CREATURE_INSTRUCTED")
    assert [e.details["operation"] for e in told] == ["SET", "SET", "REFUSED", "CLEAR"]
    assert all(e.public_message is None and e.details["words"] == "Ralt tells Orc 3 to defend him" for e in told)


@pytest.mark.parametrize("wrong", [dict(by="alho"), dict(by="orc-4"), dict(by="nobody"), dict(creature="orc-4"), dict(creature="alho"),
                                   dict(creature="nobody"), dict(text=" "), dict(text="x" * 1001), dict(concerns=("nobody",)),
                                   dict(operation="OBEY")])
def test_only_the_caster_can_ask_and_only_the_creature_he_charmed(wrong):
    engine, _ = charmed()
    with pytest.raises(CombatError):
        ask(engine, **wrong)
    assert engine.influence_on("orc-3").instruction is None and events(engine, "CREATURE_INSTRUCTED") == []


def test_nothing_can_be_asked_through_an_effect_without_a_rule_for_it():
    engine, _, _ = battle("u06-sleep", *PARTY_FIRST, 3, 4, 1, 2, 3, 4)
    play(engine, {"ralt": spell("SLEEP", way="sleep", cover=("goblin-1", "goblin-2", "goblin-3"))})
    assert states(engine, "goblin-1") == ["ASLEEP"] and engine.influence_on("goblin-1") is None
    assert not engine.may_fight("goblin-1", "goblin-2")


# ---- who may fight whom ----------------------------------------------------------------------------------------------------
def test_a_charmed_creature_can_turn_on_its_own_side_which_can_then_fight_back_and_nobody_changes_sides():
    engine, _ = charmed(*PARTY_FIRST, HIT, 3, where=beside_orc_4())
    sides = {a: m.side_id for a, m in engine._actors.items()}
    targets = lambda who: engine.legal_intent_targets(engine.preflight_attack(who, "ATTACK_MELEE", "handaxe"))
    assert targets("orc-3") == ("orc-4",) and targets("orc-4") == ()         # the others do not know it yet
    assert not engine.may_fight("orc-3", "alho") and not engine.may_fight("orc-3", "ralt")     # it is with them now
    assert engine.effect_denial("orc-3", "ATTACK_MELEE", "ralt") and engine.may_fight("alho", "orc-3")
    assert not engine._engaged("orc-3") and not engine._engaged("orc-4")
    ask(engine, "Attack Orc 4.", concerns=("orc-4",))
    play(engine, {"orc-3": attack("orc-4")})
    row, = events(engine, "MELEE_RESOLVED")
    assert (row.actor_id, row.details["target_id"], row.details["hit"]) == ("orc-3", "orc-4", True) and hp(engine, "orc-4") == 5
    assert "Orc 3 hits Orc 4 for 3 damage" in public(engine)
    assert targets("orc-4") == ("orc-3",) and engine._engaged("orc-3") and engine._engaged("orc-4")
    assert engine.may_fight("orc-1", "orc-3") and not engine.may_fight("orc-1", "orc-4") and not engine.has_turned("orc-4")
    assert states(engine, "orc-3") == ["CHARMED"] and {a: m.side_id for a, m in engine._actors.items()} == sides


def test_when_the_caster_attacks_it_and_misses_its_attack_on_a_companion_is_lost_and_everything_is_as_before():
    engine, dice = charmed(*PARTY_FIRST, MISS, where=beside_orc_4())
    ask(engine, "Attack Orc 4.", concerns=("orc-4",))
    play(engine, {"ralt": attack("orc-3"), "orc-3": attack("orc-4")},
         moves=(MoveIntent("ralt", (45.0, 20.0, 0.0), approach_target="orc-3"),))
    ended, = events(engine, "EFFECT_ENDED")
    assert ended.details["reason"] == "IS_ATTACKED" and states(engine, "orc-3") == []
    assert [e.actor_id for e in events(engine, "MELEE_RESOLVED")] == ["ralt"] and dice.cursor == 6
    lost, = events(engine, "NO_LEGAL_MELEE_TARGET")
    assert lost.actor_id == "orc-3" and lost.details["private_unavailable_reason"] == "TARGET_NO_LONGER_AN_OPPONENT"
    assert engine.influence_on("orc-3") is None and not engine.may_fight("orc-3", "orc-4") and hp(engine, "orc-4") == 8
    assert engine.effects._instructions == {}
    with pytest.raises(CombatError):
        ask(engine)


def test_when_the_charm_ends_after_a_blow_the_former_companions_are_no_opponents_any_more():
    engine, _ = charmed(*PARTY_FIRST, MISS, 19, where=beside_orc_4())
    play(engine, {"orc-3": attack("orc-4")})                                        # nobody asked it to: its own judgement
    assert engine.opposed("orc-1", "orc-3")
    held = engine.influence_on("orc-3")
    assert engine.make_later_save(held.effect_id, "a-month-later").success and states(engine, "orc-3") == []
    assert not engine.opposed("orc-1", "orc-3") and not engine.has_turned("orc-3") and not engine._engaged("orc-4")
    assert engine.legal_intent_targets(engine.preflight_attack("orc-4", "ATTACK_MELEE", "handaxe")) == ()


def bodyguard(*prepared):
    """Orc 3 stands in contact with Ralt and with Alho; nobody else is near."""
    lab = scene("u01-charm", prepared=("CHARM_PERSON", *prepared))
    return replace(lab, foes=tuple((*f[:3], *{"orc-3": (30, 5), "orc-4": (90, -40)}.get(f[0], f[3:5]), *f[5:]) for f in lab.foes))


def test_a_charmed_creature_beside_the_caster_and_his_companion_is_in_melee_with_neither():
    beside_both = MoveIntent("orc-3", (0.0, 5.0, 0.0))
    engine, _, _ = battle(bodyguard("MAGIC_MISSILE"), *PARTY_FIRST, 2, *PARTY_FIRST, *PARTY_FIRST, 4)
    play(engine, {"ralt": CHARM_3})
    play(engine, {}, moves=(beside_both,))
    assert engine._in_contact("orc-3", "alho") and engine._in_contact("orc-3", "ralt")
    assert not any(engine._engaged(a) for a in ("orc-3", "ralt", "alho"))
    play(engine, {"ralt": spell("MAGIC_MISSILE", way="release-at-once", target_id="orc-4")},     # his bodyguard is no hindrance
         moves=(MoveIntent("orc-3", (30.0, 5.0, 0.0)),))                                         # and it can walk away
    assert hp(engine, "orc-4") == 8 - 5 and states(engine, "orc-3") == ["CHARMED"]


def test_a_companion_who_attacks_it_is_in_melee_with_it_and_then_it_cannot_just_walk_away():
    engine, _, _ = battle(bodyguard(), *PARTY_FIRST, 2, *PARTY_FIRST, *PARTY_FIRST, MISS)
    play(engine, {"ralt": CHARM_3})
    play(engine, {}, moves=(MoveIntent("orc-3", (0.0, 5.0, 0.0)),))
    play(engine, {"alho": attack("orc-3")})
    assert states(engine, "orc-3") == ["CHARMED"] and engine._engaging_opponents("orc-3") == ("alho",)
    assert not engine._engaged("ralt") and engine.legal_intent_targets(
        engine.preflight_attack("orc-3", "ATTACK_MELEE", "handaxe")) == ("alho",)
    with pytest.raises(CombatError, match="cannot disengage"):
        play(engine, {}, moves=(MoveIntent("orc-3", (30.0, 5.0, 0.0)),))


def flat(engine):
    """The initiative lanes and the walkers of the last round, in order."""
    last = max(e.round_index for e in engine.journal())
    rows = [e for e in engine.journal() if e.round_index == last]
    return ([(e.details["phase"], tuple(e.details["actor_ids"])) for e in rows if e.kind == "INITIATIVE_LANE_STARTED" and e.details["actor_ids"]],
            [e.actor_id for e in rows if e.kind == "MOVEMENT_RESOLVED"])


@pytest.mark.parametrize("dice, lanes", [
    (PARTY_FIRST, [("ralt", "alho", "orc-3"), ("orc-1", "orc-2", "orc-4", "skeleton-1")]),
    (FOES_FIRST, [("orc-1", "orc-2", "orc-4", "skeleton-1"), ("ralt", "alho", "orc-3")])])
def test_it_acts_on_the_initiative_of_its_friend(dice, lanes):
    engine, _ = charmed(*dice)
    step = lambda who, x, y: MoveIntent(who, (float(x), float(y), 0.0))
    play(engine, {}, moves=(step("orc-3", 40, 25), step("orc-1", 110, 0), step("ralt", 2, 0)))
    held, walked = flat(engine)
    assert [set(ids) for _, ids in held] == [set(ids) for ids in lanes]
    assert (walked.index("orc-3") < walked.index("orc-1")) is (dice is PARTY_FIRST)
    assert engine._actors["orc-3"].side_id == engine._actors["orc-1"].side_id       # on record it is still one of them


def test_the_fight_is_won_when_the_last_one_standing_is_his():
    lab = scene("u01-charm")
    alone = replace(lab, foes=tuple(f for f in lab.foes if f[0] == "orc-3"))
    engine, _, _ = battle(alone, *PARTY_FIRST, 2)
    play(engine, {"ralt": CHARM_3})
    assert engine.outcome == "PARTY_VICTORY" and hp(engine, "orc-3") == 8
    open_effects = events(engine, "EFFECTS_STILL_ACTIVE")[-1].details["effects"]
    assert [(e["label"], e["subject_id"]) for e in open_effects] == [("CHARMED", "orc-3")]                          # handed over with the charm on it


def test_the_fight_goes_on_while_the_last_one_is_fighting_one_of_the_party():
    engine, _, _ = battle(bodyguard(), *PARTY_FIRST, 2, *PARTY_FIRST, *PARTY_FIRST, MISS)
    play(engine, {"ralt": CHARM_3})
    play(engine, {}, moves=(MoveIntent("orc-3", (0.0, 5.0, 0.0)),))
    play(engine, {"alho": attack("orc-3")})
    for ident in ("orc-1", "orc-2", "orc-4", "skeleton-1"):
        engine._hp[ident] = 0
    engine._check_outcome()
    assert engine.outcome is None and not engine._is_with_the_party("orc-3")
    engine._clashes.clear()
    assert engine._is_with_the_party("orc-3")


def test_it_is_lost_to_its_group_and_does_not_flee_with_it():
    engine, _ = charmed()
    group = MoraleSubject("orcs", MoraleSubjectType.MONSTER_GROUP, ("orc-1", "orc-3", "orc-4"), 8, "Rules.Monster.ORC.1983")
    start = tuple(replace(a, statuses=()) for a in engine._morale_facts())
    morale = MoraleProcessor((group,), start, roller=DiceRoller(FixedRollSource((6, 6))),
                             dice=(Die("morale-A", 6, "white"), Die("morale-B", 6, "white")))
    engine._hp["orc-4"] = 0                                                         # two of three are lost: one fell, one is Ralt's
    check, *_, fled = morale.observe("orc-4-fell", engine._morale_facts())
    assert check.details["check_number"] == 2 and fled.details["escaped_actor_ids"] == ["orc-1"]
    assert "orc-3" not in morale.escaped_actor_ids


def test_attack_the_nearest_never_means_the_one_who_fights_for_us():
    beside = MoveIntent("orc-3", (0.0, 5.0, 0.0))
    engine, _, _ = battle(bodyguard(), *PARTY_FIRST, 2, *PARTY_FIRST)
    everybody = ("orc-1", "orc-2", "orc-3", "orc-4", "skeleton-1")
    assert engine.nearest_target("alho", everybody) == "orc-3"
    play(engine, {"ralt": CHARM_3})
    play(engine, {}, moves=(beside,))
    assert engine.nearest_target("alho", everybody) == "skeleton-1"
    assert engine.legal_intent_targets(engine.preflight_attack("alho", "ATTACK_MELEE", engine._actors["alho"].wielded_weapon_ref)) == ("orc-3",)   # when he is named


def test_an_area_spell_spares_the_one_who_fights_for_us_unless_the_player_says_otherwise():
    lab = bodyguard("SLEEP")
    lab = replace(lab, foes=tuple((*f[:3], *{"orc-3": (30, 5), "orc-4": (32, 12)}.get(f[0], f[3:5]), *f[5:]) for f in lab.foes))
    engine, _, dice = battle(lab, *PARTY_FIRST, 2)
    at_both = spell("SLEEP", way="sleep", point_ft=(31.0, 8.0))
    engine.casting.check(at_both)                                                    # both are foes: nothing to ask
    play(engine, {"ralt": CHARM_3})
    assert "also reaches Orc 3" in refused(engine, at_both, "REACHES_OWN_SIDE").text


def test_what_it_was_about_to_do_to_the_party_when_the_charm_took_hold_is_lost():
    lab = bodyguard()
    lab = replace(lab, foes=tuple((*f[:3], *{"orc-3": (5, 10)}.get(f[0], f[3:5]), *f[5:]) for f in lab.foes))    # beside Alho
    engine, _, dice = battle(lab, *PARTY_FIRST, 2)
    play(engine, {"ralt": CHARM_3, "orc-3": attack("alho")})
    lost, = events(engine, "NO_LEGAL_MELEE_TARGET")
    assert lost.details["private_unavailable_reason"] == "TARGET_NO_LONGER_AN_OPPONENT"
    assert hp(engine, "alho") == 30 and dice.cursor == 3


def test_its_blow_never_lands_on_somebody_else_instead():
    """A target that falls first is not replaced by the nearest one: not by another companion, and not by Alho."""
    lab = beside_orc_4()
    lab = replace(lab, people=(lab.people[0], (*lab.people[1][:3], 50, 30, *lab.people[1][5:])))    # Alho beside Orc 4 too
    engine, dice = charmed(*PARTY_FIRST, HIT, 8, where=lab)          # Alho's sword does 8
    ask(engine, "Attack Orc 4.", concerns=("orc-4",))
    play(engine, {"alho": attack("orc-4"), "orc-3": attack("orc-4")})
    assert hp(engine, "orc-4") == 0 and [e.actor_id for e in events(engine, "MELEE_RESOLVED")] == ["alho"] and dice.cursor == 7
    assert events(engine, "TARGET_REASSESSED") == [] and hp(engine, "alho") == 30


def test_an_orc_charmed_while_it_was_attacking_does_not_strike_a_companion_in_its_place():
    """Its order was given before the charm. The charm forbids that target, and no companion beside it is struck instead."""
    lab = beside_orc_4()
    engine, _, dice = battle(lab, *PARTY_FIRST, 2)
    play(engine, {"ralt": CHARM_3, "orc-3": attack("ralt")}, moves=(MoveIntent("orc-3", (41.0, 25.0, 0.0), approach_target="ralt"),))
    assert states(engine, "orc-3") == ["CHARMED"] and events(engine, "MELEE_RESOLVED") == [] and dice.cursor == 3
    assert hp(engine, "orc-4") == 8 and hp(engine, "ralt") == 30


def test_the_creature_that_carries_it_out_is_not_one_of_those_the_instruction_is_about():
    engine, _ = charmed()
    ask(engine, "Orc 3 attacks Orc 4.", concerns=("orc-3", "orc-4"))
    assert engine.influence_on("orc-3").instruction.concerns == ("orc-4",)
    assert events(engine, "CREATURE_INSTRUCTED")[-1].details["concerns"] == ["orc-4"]


def around(engine):
    """What Orc 3 is told about its friend's situation, by opponent, and the rest."""
    told = plan_context(engine, ("orc-3",), human=False)["actors"][0]["influence"].get("around_friend")
    return told and {row["actor_id"]: row for row in told["opponents_nearest_to_friend_first"]}, told


def test_it_sees_who_comes_at_its_friend_and_who_has_struck_at_him_and_is_told_no_more_than_that():
    engine, _ = charmed(*PARTY_FIRST, *PARTY_FIRST, MISS)
    ask(engine)
    near, told = around(engine)
    assert [r["actor_id"] for r in told["opponents_nearest_to_friend_first"]] == ["orc-4", "skeleton-1", "orc-1", "orc-2"]
    assert near["skeleton-1"] == {"actor_id": "skeleton-1", "gap_to_friend_ft": 45.0, "in_melee_with_friend": False,
                                  "came_closer_to_friend_last_round_ft": 0.0, "attacked_friend_last_round": False}
    play(engine, {}, moves=(MoveIntent("skeleton-1", (16.0, -12.0, 0.0)),))
    near, _ = around(engine)
    assert near["skeleton-1"]["gap_to_friend_ft"] == 15.0 and near["skeleton-1"]["came_closer_to_friend_last_round_ft"] == 30.0
    play(engine, {"skeleton-1": attack("ralt")}, moves=(MoveIntent("skeleton-1", (4.0, -3.0, 0.0)),))
    near, _ = around(engine)
    assert near["skeleton-1"] == {"actor_id": "skeleton-1", "gap_to_friend_ft": 0.0, "in_melee_with_friend": True,
                                  "came_closer_to_friend_last_round_ft": 15.0, "attacked_friend_last_round": True}
    assert not near["orc-4"]["attacked_friend_last_round"] and "alho" not in near


def test_the_way_to_its_friend_is_one_the_referee_accepts_even_when_it_is_copied_with_fewer_digits():
    engine, _ = charmed(*PARTY_FIRST)
    _, told = around(engine)
    way = told["way_to_friend_this_round"]
    assert told["own_gap_to_friend_ft"] == 39.7 and way["distance_ft"] == 29.9 and way["gap_then_left_ft"] == 9.8
    assert way["destination"][:2] == [round(x, 1) for x in way["destination"][:2]]
    play(engine, {}, moves=(MoveIntent("orc-3", tuple(way["destination"])),))
    assert around(engine)[1]["own_gap_to_friend_ft"] == 9.8


def test_it_is_told_nothing_about_a_friend_whom_it_cannot_see(monkeypatch):
    engine, _ = charmed()
    sees = type(engine).actor_observes
    monkeypatch.setattr(type(engine), "actor_observes", lambda self, a, b: b != "ralt" and sees(self, a, b))
    monkeypatch.setattr(type(engine), "side_observes", lambda self, a, b: b != "ralt")
    row = plan_context(engine, ("orc-3",), human=False)["actors"][0]["influence"]
    assert row["friend_in_sight"] is False and "around_friend" not in row


def test_two_creatures_won_over_for_the_same_side_are_no_opponents_of_each_other():
    lab = beside_orc_4()
    engine, _, _ = battle(replace(lab, prepared=("CHARM_PERSON", "CHARM_PERSON")), *PARTY_FIRST, 2, *PARTY_FIRST, 2)
    play(engine, {"ralt": CHARM_3})
    assert engine.may_fight("orc-3", "orc-4")
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-4")})
    assert states(engine, "orc-3") == states(engine, "orc-4") == ["CHARMED"]
    assert engine.at_peace("orc-3", "orc-4") and not engine.may_fight("orc-3", "orc-4") and not engine.may_fight("orc-4", "orc-3")
    row = plan_context(engine, ("orc-3",), human=False)["actors"][0]
    assert "orc-4" in row["influence"]["friends_companions_ids"] and "orc-4" not in row["influence"]["former_ally_ids"]
    assert {v["actor_id"]: v["relationship"] for v in row["movement"]["visible_actor_positions"]}["orc-4"] == "COMPANION_OF_FRIEND"
    assert "orc-4" not in {t for o in row["options"] for t in o["targets"]}


class Tactician:
    """Plans one group at a time as the live model does; keeps what each group was told. Everybody holds."""
    collective_enabled = True

    def __init__(self):
        self.told = []

    def propose_plan(self, *, operation, text, context, repair_reason, trace_id):
        self.told.append(context)
        thoughts = dict.fromkeys(ASSESSMENT_FIELDS, "Keeps watch.") if "collective_tactics" in context else None
        return Proposal("PLAN", tuple(MovementOrder(a["actor_id"], "HOLD", None, None, "AGENT", None, None, tactical_reason="Waits.")
                                      for a in context["actors"]), assessment=thoughts)


def test_its_side_plans_together_without_it_and_knows_it_as_a_foe_only_after_it_has_struck():
    engine, _ = charmed(*PARTY_FIRST, HIT, 3, where=beside_orc_4())
    everybody = ("orc-1", "orc-2", "orc-3", "orc-4", "skeleton-1")
    others = tuple(a for a in everybody if a != "orc-3")

    def relation(context):
        row = next(a for a in context["collective_tactics"]["actors"] if a["actor_id"] == "orc-3")
        return row["relationship"], row.get("turned_on_its_own_side", False)
    before = Tactician()
    orders = independent_plan(engine, everybody, bundles=(), agent=before, trace_id="t").orders
    assert {o.actor_id for o in orders} == set(everybody)
    side, own = before.told
    assert [a["actor_id"] for a in side["actors"]] == list(others) and [a["actor_id"] for a in own["actors"]] == ["orc-3"]
    assert "collective_tactics" in side and "collective_tactics" not in own and relation(side) == ("ALLY", False)
    assert "active_effects_contract" not in side and "INFLUENCE" in own["active_effects_contract"]

    play(engine, {"orc-3": attack("orc-4")})
    after = Tactician()
    independent_plan(engine, everybody, bundles=(), agent=after, trace_id="t")
    side, own = after.told
    assert relation(side) == ("OPPONENT", True) and "turned_on_its_own_side" in side["active_effects_contract"]
    assert ["orc-4", "orc-3"] in side["collective_tactics"]["contact_pairs"]
    offered = [next(o["targets"] for a in told["actors"] if a["actor_id"] == "orc-4" for o in a["options"] if o["targets"])
               for told in (before.told[0], side)]
    assert "orc-3" not in offered[0] and "orc-3" in offered[1]


def test_a_rule_about_the_companion_it_attacks_is_looked_at_as_for_any_other_target():
    engine, _ = charmed(where=beside_orc_4())
    rules = (RuleBundle("orc", "v1", "Orcs fight.", ("orc-1", "orc-2", "orc-3")), RuleBundle("slippery", "v1", "Hard to hit.", ("orc-4",)))
    ledger = BatchModifierLedger(engine, SimpleNamespace(bundles=rules, facts={}, roles={}, scene=""), None)
    looked_at = lambda target: ledger._subject("orc-3", "ROUND", "ATTACK_MELEE", "handaxe", target)
    assert [d.encounter_actor_id for d in looked_at("alho").defenders] == ["ralt", "alho"]
    at_orc_4 = looked_at("orc-4")
    assert [d.encounter_actor_id for d in at_orc_4.defenders] == ["ralt", "alho", "orc-4"]
    assert "slippery" in [b.source_id for b in at_orc_4.bundles] and at_orc_4.facts[target_rule_fact("slippery")] is True


def test_the_attack_doctrine_of_hostile_creatures_is_not_given_to_one_that_has_a_friend_among_us():
    engine, _ = charmed()
    for ident in ("orc-1", "orc-3"):
        engine._actors[ident] = replace(engine._actors[ident], tactical_source_ref=engine._actors[ident].source_ref,
                                        tactical_alignment="Chaotic", tactical_description="Aggressive.")
    engine.current_movement_grants()
    engine._reviewed_movement = SimpleNamespace(profile=SimpleNamespace(selected=lambda *_: (SimpleNamespace(
        selected_value={"alignment": "CHAOTIC"}, rule_id="HR-010", revision="v1.0"),)))
    told = Tactician()
    independent_plan(engine, ("orc-1", "orc-3"), bundles=(), agent=told, trace_id="t")
    orc_1, orc_3 = (context["actors"][0] for context in told.told)
    assert "selected_attack_doctrine" in orc_1 and "selected_attack_doctrine" not in orc_3


def test_the_partys_own_autonomous_companion_is_told_who_is_a_friend_of_ours():
    engine, _ = charmed()
    ask(engine)
    engine._actors["alho"] = replace(engine._actors["alho"], controller=Controller.AGENT)
    context = plan_context(engine, ("alho",), human=False)
    assert context["under_our_influence"] == [{"actor_id": "orc-3", "friend_id": "ralt", "agreed_instruction": "Defend Ralt."}]


# ---- from the player's sentence to the creature's own plan -----------------------------------------------------------------
class CreaturePlanner(Planner):
    """As the shared one, but Orc 3 follows these rows, one for each round it plans, and holds afterwards."""

    def __init__(self, plans, *creature):
        super().__init__(plans)
        self.creature = list(creature)

    def __call__(self, body, key, timeout):
        reply = super().__call__(body, key, timeout)
        ctx = self.contexts[-1]
        if [a["actor_id"] for a in ctx.get("actors", ())] == ["orc-3"] and "influence" in ctx["actors"][0] and self.creature:
            part = reply["output"][0]["content"][0]
            answer = json.loads(part["text"])
            answer["orders"] = [self.creature.pop(0)]
            part["text"] = json.dumps(answer)
        return reply


def strikes(target, *, reason="Ralt asked it to.", **fields):
    row = order_dict(MovementOrder("orc-3", "ATTACK_MELEE", "handaxe", target, "AGENT", None, None, approach=True,
                                   tactical_reason=reason), movement_enabled=True)
    return {**row, **fields}


def request(quote, orders=None, *, operation="SET", about=(), answer="Orc 3 nods.", also=(), creature="orc-3", **fields):
    """The DM's reply to a sentence that asks something of a creature. `also` are the party's own orders in it."""
    return {**dm_reply("ACTION" if also else "NPC_ORDER"), "answer": answer, "light_commands": [], "intent_updates": list(also),
            "npc_order": {"npc_actor_id": creature, "operation": operation, "quote": quote, "orders": orders,
                          "referenced_actor_ids": list(about)}, **fields}


def spoken(*names, text):
    return {**dm_reply("ACTION"), "light_commands": [], "intent_updates": [also_reported(a, text) for a in names]}


def table(plans, replies, *creature, where="u01-charm", dice=()):
    """Round 1: Ralt charms Orc 3. The scripted DM replies start with round 2."""
    first = "Ralt casts Charm Person at Orc 3. Alho holds."
    made = Table(where, [plan(cast("CHARM_PERSON", "charm", "orc-3"), hold()), *plans],
                 dm=[spoken("ralt", "alho", text=first), *replies], dice=(2, *dice))
    made.planner = CreaturePlanner(made.planner.plans, *creature)
    made.svc._party_plan_agent = made.svc._party_agent = made.planner.agent()
    made.first = first
    return made


BOTH_HOLD = plan(hold("ralt"), hold())
DEFEND = "Ralt tells the charmed Orc 3 to defend him."


def test_ralt_tells_the_charmed_orc_to_defend_him_and_its_own_plan_follows():
    t = table([BOTH_HOLD], [request(DEFEND, "Defend Ralt.", about=("ralt",), answer="Orc 3 bares its tusks and nods."),
                            spoken("ralt", "alho", text="Both hold.")],
              strikes("orc-4", reason="Orc 4 threatens Ralt."), dice=PARTY_FIRST)
    with t.open():
        t.say(t.first)
        rolled, version = t.dice.cursor, t.engine.version
        out = t.say(DEFEND)
        assert out["message"].startswith("Orc 3 bares its tusks and nods.")
        assert "declare round 2 intentions for Ralt, Alho" in out["message"]            # speaking took nobody's action
        assert (t.dice.cursor, t.engine.version, t.engine.round_index) == (rolled, version, 2)
        assert t.engine.influence_on("orc-3").instruction.text == "Defend Ralt."
        creature, = t.facts()["creature_order_context"]["creatures"]
        assert (creature["name"], creature["kind"], creature["created_by_name"], creature["effect"]) == ("Orc 3", "Orc", "Ralt", "CHARMED")
        assert "Orc" in creature["languages_of_created_by"] and creature["agreed_instruction"] is None
        assert "armour" not in json.dumps(creature).casefold() and "hp" not in creature and "hit_points" not in creature
        assert t.facts()["influence_contract"].startswith("SPEAKING TO A CREATURE")
        assert t.facts()["opponents"]["fighting_for_the_party_now"] == ["Orc 3"] and t.facts()["opponents"]["remaining_count"] == 4

        t.say("Both hold.")
        assert t.facts()["creature_order_context"]["creatures"][0]["agreed_instruction"] == "Defend Ralt."
        own, others = (next(c for c in reversed(t.planner.asked("INDEPENDENT")) if ("orc-3" in [a["actor_id"] for a in c["actors"]]) is who)
                       for who in (True, False))
        assert [a["actor_id"] for a in own["actors"]] == ["orc-3"] and "collective_tactics" not in own
        row, = own["actors"]
        assert row["influence"]["friend_id"] == "ralt" and row["influence"]["friends_companions_ids"] == ["alho"]
        assert set(row["influence"]["former_ally_ids"]) == {"orc-1", "orc-2", "orc-4", "skeleton-1"}
        assert row["influence"]["agreed_instruction"] == {"text": "Defend Ralt.", "about": [{"actor_id": "ralt", "name": "Ralt"}]}
        seen = {v["actor_id"]: v["relationship"] for v in row["movement"]["visible_actor_positions"]}
        assert (seen["ralt"], seen["alho"], seen["orc-4"]) == ("FRIEND", "COMPANION_OF_FRIEND", "FORMER_ALLY")
        assert (own["target_names"]["ralt"], own["target_names"]["alho"]) == ("Ralt", "Companion of Ralt")
        assert others["target_names"]["ralt"] == "Observed opponent"
        melee = next(o for o in row["options"] if o["action"] == "ATTACK_MELEE")
        assert "orc-4" in melee["engagement_target_ids"] and "ralt" not in melee["engagement_target_ids"]
        assert "INFLUENCE" in own["active_effects_contract"] and "selected_attack_doctrine" not in row
        assert "Defend Ralt" not in json.dumps(others) and "influence" not in json.dumps(others["actors"])   # they did not hear it
        accepted = events(t.engine, "ROUND_INTENTIONS_ACCEPTED")[-1].details
        order = next(i for i in accepted["intents"] if i["actor_id"] == "orc-3")
        assert (order["target_preference"], order["target_only"], order["tactical_reason"]) == ("orc-4", True, "Orc 4 threatens Ralt.")
        assert next(m for m in accepted["movement_intentions"] if m["actor_id"] == "orc-3")["approach_target"] == "orc-4"


def test_an_order_to_attack_a_former_companion_goes_together_with_the_partys_own_orders():
    words = "Ralt commands Orc 3 to attack Orc 4."
    said = f"{words} Alho holds."
    t = table([plan(hold(), ask=("ralt", "What does Ralt do?")), plan(hold("ralt"), hold()), BOTH_HOLD],
              [request(words, "Attack Orc 4.", about=("orc-4",), answer="Orc 3 growls and lifts its axe.",
                       also=[also_reported("alho", "Alho holds.")]),
               spoken("ralt", text="Ralt holds."), spoken("ralt", "alho", text="Both hold.")],
              strikes("orc-4"), where=beside_orc_4(frail=True), dice=(*PARTY_FIRST, HIT, 6, 1, 1))
    with t.open():
        t.say(t.first)
        out = t.say(said)
        assert out["message"].startswith("Orc 3 growls and lifts its axe.") and "What does Ralt do?" in out["message"]
        asked = t.planner.asked()[-1]
        assert asked["under_our_influence"] == [{"actor_id": "orc-3", "friend_id": "ralt", "agreed_instruction": "Attack Orc 4."}]
        assert "under_our_influence lists" in asked["active_effects_contract"]
        assert asked["request"]["original_player_text"] == "Alho holds." and [a["actor_id"] for a in asked["actors"]] == ["ralt", "alho"]
        out = t.say("Ralt holds.")
        assert "Orc 3 growls" not in out["message"]                                     # told once
        assert "Orc 3 hits Orc 4" in out["message"] and "Orc 4 falls" in out["message"]
        assert t.engine._actors["orc-3"].side_id == t.engine._actors["orc-1"].side_id


AT_ONCE = "Ralt tells Orc 3 to attack Orc 4 and attacks Orc 4 with his dagger."
MIXED = "Ralt tells Orc 3 to attack Orc 4. Alho attacks Orc 4 with his sword."


@pytest.mark.parametrize("said, quote, own, read, who", [
    # BON's sentence, quoted as it should be: only Alho's part is left for the party's planner.
    (MIXED, "Ralt tells Orc 3 to attack Orc 4.", {"alho": "Alho attacks Orc 4 with his sword."}, "Alho attacks Orc 4 with his sword.", ["alho"]),
    # The request was quoted too widely, over Alho's order: nothing of the message may get lost.
    (MIXED, MIXED, {"alho": "Alho attacks Orc 4 with his sword."}, MIXED, ["alho"]),
    # The one who asks acts as well, in the same sentence: it stays clear who attacks.
    (AT_ONCE, "Ralt tells Orc 3 to attack Orc 4", {"ralt": "attacks Orc 4 with his dagger"},
     "Ralt speaks to Orc 3 and attacks Orc 4 with his dagger.", ["ralt"]),
    (AT_ONCE, "Ralt tells Orc 3 to attack Orc 4", {"ralt": AT_ONCE}, "Ralt speaks to Orc 3 and attacks Orc 4 with his dagger.", ["ralt"]),
    ("Ralt tells Orc 3 to attack Orc 4. Ralt and Alho hold.", "Ralt tells Orc 3 to attack Orc 4.",
     {"ralt": "Ralt and Alho hold.", "alho": "Ralt and Alho hold."}, "Ralt speaks to Orc 3. Ralt and Alho hold.", ["alho", "ralt"])])
def test_one_message_may_hold_an_order_for_the_creature_and_the_partys_own_orders(said, quote, own, read, who):
    t = table([plan(hold(), ask=("ralt", "What does Ralt do?"))],
              [request(quote, "Orc 3 attacks Orc 4.", about=("orc-3", "orc-4"), answer="Orc 3 growls.",
                       also=[also_reported(a, words) for a, words in own.items()])])
    with t.open():
        t.say(t.first)
        out = t.say(said)
        assert out["message"].startswith("Orc 3 growls.")
        assert t.engine.influence_on("orc-3").instruction.concerns == ("orc-4",)
        asked = t.planner.asked()[-1]
        assert asked["request"]["original_player_text"] == read
        assert sorted(asked["addressed_actor_ids"]) == who


def test_a_light_order_in_the_same_message_is_not_lost_either():
    engine, _ = charmed()
    said = "Ralt tells Orc 3 to guard him. Alho drops the torch."
    left = lambda quote: CombatSessionService._without_the_request(engine, said, SimpleNamespace(
        npc_order=SimpleNamespace(npc_actor_id="orc-3", quote=quote), intent_updates=None,
        light_commands=(SimpleNamespace(quote="Alho drops the torch"),)))
    assert left("Ralt tells Orc 3 to guard him.") == "Alho drops the torch." and left(said) == said


def test_after_bons_sentence_only_ralt_is_asked_and_everything_said_before_is_carried_out():
    t = table([plan({**hold(), "action": "ATTACK_MELEE", "weapon_ref": None, "target_id": "orc-4", "approach": True},
                    ask=("ralt", "What does Ralt do?")), plan(hold("ralt"))],
              [request("Ralt tells Orc 3 to attack Orc 4.", "Orc 3 attacks Orc 4.", about=("orc-3", "orc-4"),
                       answer="Orc 3 bares its teeth.", also=[also_reported("alho", "Alho attacks Orc 4 with his sword.")]),
               spoken("ralt", text="Ralt holds.")],
              strikes("orc-4"), dice=(*PARTY_FIRST, MISS, MISS))
    with t.open():
        t.say(t.first)
        row = t.planner.plans[0]["orders"][0]
        row["weapon_ref"] = t.engine._wielded_refs["alho"]
        out = t.say(MIXED)
        assert out["message"].startswith("Orc 3 bares its teeth.") and "What does Ralt do?" in out["message"]
        assert [o.actor_id for o in t.svc._sessions["s1"].round_draft] == ["alho"]
        t.say("Ralt holds.")
        accepted = events(t.engine, "ROUND_INTENTIONS_ACCEPTED")[-1].details
        assert {i["actor_id"]: i["target_preference"] for i in accepted["intents"] if i["actor_id"] in ("ralt", "alho", "orc-3")} == {
            "ralt": None, "alho": "orc-4", "orc-3": "orc-4"}


# ---- BON's browser test of 30 December: every clear order is kept, and the DM asks plainly for the one that is missing --------
TOLD = "Ralt tells Orc 3 to attack Orc 4. Alho attacks Orc 4 with her sword."
HERS = "Alho attacks Orc 4 with her sword."


def plain(actor, words, target, **fields):
    """The DM's reading of a plain attack that names nothing special: the host makes the order itself."""
    return {**also_reported(actor, words), "ordinary_attack": True, "target_id": target, **fields}


def swings(target, actor="alho", weapon=None, **fields):
    return {**hold(actor), "action": "ATTACK_MELEE", "weapon_ref": weapon, "target_id": target, "approach": True, **fields}


def told(also, *plans, then=("ralt",), said="Ralt holds position.", dice=(*PARTY_FIRST, MISS, MISS)):
    return table(list(plans), [request("Ralt tells Orc 3 to attack Orc 4.", "Orc 3 attacks Orc 4.", about=("orc-3", "orc-4"),
                                       answer="Orc 3 nods grimly.", also=also), spoken(*then, text=said)], strikes("orc-4"), dice=dice)


def tries(t):
    return [(c["request"].get("repair_reason") or {}).get("code") for c in t.planner.asked()][1:]      # without round 1


@pytest.mark.parametrize("also, first", [
    ([plain("alho", HERS, "orc-4")], []),                                       # as that evening: the host needs no planner for it
    ([also_reported("alho", HERS)], [plan(swings("orc-4"))]),                   # the planner reads it, and has nothing for Ralt
    ([also_reported("alho", HERS)], [plan(swings("orc-4"), ask=("ralt", "What does Ralt do?"))])])
def test_a_request_and_a_companions_order_leave_only_ralts_own_action_to_ask_for(also, first):
    t = told(also, *first, plan(hold("ralt")))
    with t.open():
        t.say(t.first)
        rolled = t.dice.cursor
        out = t.say(TOLD)
        assert out["message"].startswith("Orc 3 nods grimly.") and "INCOMPLETE" not in out["message"]
        assert out["message"].endswith("What does Ralt do this round?" if not first or first[0]["status"] == "PLAN" else "What does Ralt do?")
        assert t.dice.cursor == rolled and len(tries(t)) == len(first)
        draft, = t.svc._sessions["s1"].round_draft
        assert (draft.actor_id, draft.target_id) == ("alho", "orc-4")
        out = t.say("Ralt holds position.")
        assert "using Longsword" in out["message"] and "✋ Ralt holds position." in out["message"] and t.engine.round_index == 3
        accepted = events(t.engine, "ROUND_INTENTIONS_ACCEPTED")[-1].details
        assert {i["actor_id"]: i["target_preference"] for i in accepted["intents"] if i["actor_id"] in ("ralt", "alho", "orc-3")} == {
            "ralt": None, "alho": "orc-4", "orc-3": "orc-4"}


def test_the_charmed_creature_reaches_its_target_although_a_companion_has_stepped_into_its_view():
    """Alho goes first and then stands between them. The orc used to stay where it was: it saw Orc 4 no longer with its own eyes."""
    t = beside([plan(hold("ralt"))], [request("Ralt tells Orc 3 to attack Orc 4.", "Attack Orc 4.", about=("orc-4",),
                                              also=[plain("alho", HERS, "orc-4")]), spoken("ralt", text="Ralt holds position.")],
               MISS, HIT, 3, creature=[strikes("orc-4")])
    with t.open():
        t.say(TOLD)
        out = t.say("Ralt holds position.")
        assert "💨 Alho misses Orc 4 using Longsword." in out["message"] and "⚔️ Orc 3 hits Orc 4 for 3 damage using Handaxe." in out["message"]


def test_whom_a_creature_shares_its_eyes_with_follows_the_side_it_acts_with():
    # In one line: Orc 4, Alho, Orc 3, the skeleton, Orc 1. Everybody hides whoever is behind him; Ralt stands beside the line.
    spots = {"orc-3": (20, 10), "orc-4": (-20, 10), "skeleton-1": (60, 10), "orc-1": (100, 10)}
    lab = scene("u01-charm")
    lab = replace(lab, foes=tuple((*f[:3], *spots[f[0]], *f[5:]) for f in lab.foes if f[0] in spots))
    engine, _, _ = battle(lab, *PARTY_FIRST, 2, 19)
    own = engine.actor_observes
    assert not own("orc-3", "orc-4") and own("ralt", "orc-4") and not own("alho", "skeleton-1") and own("orc-3", "skeleton-1")
    assert not engine.side_observes("orc-3", "orc-4") and "orc-3" in engine._lookouts("orc-1")            # before the charm
    assert not own("orc-1", "orc-3") and not engine.side_observes("orc-1", "orc-3")
    play(engine, {"ralt": CHARM_3})
    assert states(engine, "orc-3") == ["CHARMED"]
    assert engine.side_observes("orc-3", "orc-4") and engine._side_sees("orc-3", "orc-4")                  # its friend sees Orc 4
    assert {"ralt", "alho", "orc-3"} == set(engine._lookouts("orc-3"))
    assert "orc-3" not in engine._lookouts("orc-1") and "orc-3" not in engine._lookouts("alho")            # it reports to nobody
    assert engine.side_observes("orc-1", "orc-3")                          # the skeleton sees it, and it is one of the others now
    assert engine.make_later_save(engine.influence_on("orc-3").effect_id, "a-month-later").success         # and after it
    assert not engine.side_observes("orc-3", "orc-4") and "orc-3" in engine._lookouts("orc-1")
    alone, _, _ = battle(replace(lab, foes=tuple(f for f in lab.foes if f[0] in ("orc-3", "orc-4"))), *PARTY_FIRST, 2)
    assert alone._side_sees("orc-4", "orc-3")                              # nobody needs to see one of his own...
    play(alone, {"ralt": CHARM_3})
    assert not alone._side_sees("orc-4", "orc-3") and not alone.side_observes("orc-4", "orc-3")            # ...until it is not


def test_one_characters_order_alone_is_kept_and_the_other_is_asked_for():
    t = table([plan(hold("ralt")), plan(hold())], [spoken("ralt", text="Ralt holds position."), spoken("alho", text="So does Alho.")],
              dice=PARTY_FIRST)
    with t.open():
        t.say(t.first)
        out = t.say("Ralt holds position.")
        assert out["message"].endswith("What does Alho do this round?") and tries(t) == [None]
        assert [o.actor_id for o in t.svc._sessions["s1"].round_draft] == ["ralt"]
        t.say("So does Alho.")
        assert t.engine.round_index == 3


THREE = replace(scene("u01-charm"), people=(*scene("u01-charm").people, ("sho", "Sho", "fighter", -10, 0, 30, 4, SWORD)))


def test_several_characters_without_an_order_are_asked_for_in_one_question_to_the_party():
    t = Table(THREE, [plan(hold("ralt"), hold("sho"))], dm=[
        {**spoken(text=HERS), "intent_updates": [plain("alho", HERS, "orc-4")]}, spoken("ralt", "sho", text="Both hold.")], dice=(MISS,))
    with t.open():
        out = t.say(HERS)
        assert out["message"].endswith("What do Ralt and Sho do this round?") and t.planner.asked() == []
        asked = t.view["next_decision"]
        assert (asked["actor_id"], asked["input_kind"], asked["input_label"]) == (None, "PARTY_CLARIFICATION", "Party:")
        assert "✋ Sho holds position." in t.say("Both hold.")["message"] and t.engine.round_index == 2


@pytest.mark.parametrize("done, left", [((), "What do Ralt and Sho do this round?"), (("ralt",), "What does Sho do this round?"),
                                        (("ralt", "sho"), None)])
def test_a_question_to_the_party_leaves_out_whoever_has_already_acted(done, left):
    engine, _, _ = battle(THREE)
    row = lambda who: MovementOrder(who, "HOLD", None, None, "EXPLICIT", None, None)
    asked, settled = CombatSessionService._ask_who_is_left(engine, ("ralt", "alho", "sho"), ask_for_orders(
        engine, ["ralt", "sho"], (row("alho"),)), {i: row(i) for i in done})
    assert (asked.status, asked.message) == (("PLAN", None) if left is None else ("CLARIFY", left)) and set(settled) == set(done)
    assert [o.actor_id for o in asked.orders] == ["alho"]


def test_an_order_the_player_did_give_is_looked_for_again_and_then_asked_for_in_plain_words():
    words = "Alho does something clever. Ralt holds."
    t = table([plan(hold("ralt"))] * 3, [spoken("ralt", "alho", text=words)])
    with t.open():
        t.say(t.first)
        out = t.say(words)
        assert tries(t) == [None, "INCOMPLETE_PLAN", "INCOMPLETE_PLAN"]
        assert t.planner.asked()[-1]["request"]["repair_reason"]["actor_id"] == "alho"
        assert out["message"] == ("The round has not started.\n\nThat is still not clear to me; your other answers are retained. "
                                  "What does Alho do this round?")
        assert [o.actor_id for o in t.svc._sessions["s1"].round_draft] == ["ralt"]


@pytest.mark.parametrize("again", [plan(swings("orc-4"), ask=("ralt", "Does Ralt hold?")), plan(ask=("ralt", "Does Ralt hold?"))])
def test_a_question_about_one_character_does_not_cost_the_other_his_order(again):
    words = "Ralt waits, perhaps. Alho attacks Orc 4 with her sword."
    t = table([plan(ask=("ralt", "Does Ralt hold?")), again], [spoken("ralt", "alho", text=words)])
    with t.open():
        t.say(t.first)
        out = t.say(words)
        assert out["message"].endswith("Does Ralt hold?") and tries(t) == [None, "INCOMPLETE_PLAN"]        # looked for once, not for ever
        assert [o.actor_id for o in t.svc._sessions["s1"].round_draft] == [o["actor_id"] for o in again["orders"]]


@pytest.mark.parametrize("words", ["Alho attacks Orc 4 and Ralt keeps out of it.", "Alho attacks Orc 4 while her friend waits."])
def test_words_the_dm_found_no_order_in_are_still_read_by_the_planner(words):
    said = [plain("alho", "Alho attacks Orc 4", "orc-4")]
    t = table([plan(hold("ralt"))], [{**spoken(text=words), "intent_updates": said}], dice=(*PARTY_FIRST, MISS))
    with t.open():
        t.say(t.first)
        assert "✋ Ralt holds position." in t.say(words)["message"] and t.engine.round_index == 3


# ---- an attack on the charmed creature itself ---------------------------------------------------------------------------------
BESIDE = "u01-charmed"
AT_HIM = "Alho moves towards Orc 3 and attacks him with her longsword. Ralt holds."


def beside(plans, replies, *dice, creature=()):
    """The lab battle that begins with Orc 3 charmed: its saving throw is a 6, then the party wins the initiative."""
    made = Table(BESIDE, plans, dm=replies, dice=(1, *dice))
    made.planner = CreaturePlanner(made.planner.plans, *creature)
    made.svc._party_plan_agent = made.svc._party_agent = made.planner.agent()
    return made


def test_the_battle_beside_a_charmed_orc_always_begins_with_it_charmed():
    engine, _, dice = battle(BESIDE, 20, 19, 2)                                     # two saving throws that succeed do not count
    assert states(engine, "orc-3") == ["CHARMED"] and dice.cursor == 3 and engine.casting.ready("ralt") == ()
    assert engine.influence_on("orc-3").source_id == "ralt" and engine.round_index == 1 and engine.awaiting_round_declaration()


@pytest.mark.parametrize("reading", ["PLANNER", "HOST"])
def test_a_companion_may_attack_a_charmed_creature_by_name_and_the_charm_stays(reading):
    own = [also_reported("alho", AT_HIM) if reading == "PLANNER" else plain("alho", AT_HIM.partition(" Ralt")[0], "orc-3"),
           also_reported("ralt", "Ralt holds.")]
    t = beside([plan(swings("orc-3"), hold("ralt")) if reading == "PLANNER" else plan(hold("ralt"))],
               [{**spoken(text=AT_HIM), "intent_updates": own}], HIT, 3)
    with t.open():
        assert states(t.engine, "orc-3") == ["CHARMED"] and t.engine.nearest_target("alho", ("orc-3", "orc-4")) == "orc-4"
        out = t.say(AT_HIM)
        assert "⚔️ Alho hits Orc 3 for 3 damage using Longsword." in out["message"] and "ILLEGAL_TARGET" not in out["message"]
        assert states(t.engine, "orc-3") == ["CHARMED"] and events(t.engine, "EFFECT_ENDED") == []         # only its friend can break it
        assert "orc-3" in t.view["next_decision"]["allowed_targets"]
        assert t.engine.may_fight("orc-3", "alho") and not t.engine.may_fight("orc-3", "ralt")            # it defends itself against her


def test_the_caster_who_attacks_it_breaks_his_own_charm():
    words = "Ralt attacks Orc 3 with his dagger. Alho holds."
    t = beside([plan(swings("orc-3", "ralt"), hold())], [spoken("ralt", "alho", text=words)], MISS)
    with t.open():
        out = t.say(words)
        assert "💨 Ralt misses Orc 3 using Dagger." in out["message"] and states(t.engine, "orc-3") == []
        assert [e.details["reason"] for e in events(t.engine, "EFFECT_ENDED")] == ["IS_ATTACKED"]


@pytest.mark.parametrize("own, first", [(plain("alho", "Alho attacks the nearest enemy.", None), plan(hold("ralt"))),
                                        (also_reported("alho", "Alho attacks the nearest enemy."), plan(swings(None), hold("ralt")))])
def test_the_nearest_enemy_is_never_the_charmed_one_although_it_stands_closest(own, first):
    words = "Alho attacks the nearest enemy. Ralt holds."
    t = beside([first], [{**spoken(text=words), "intent_updates": [own, also_reported("ralt", "Ralt holds.")]}], HIT, 3)
    with t.open():
        far = {a: t.engine.spatial_provider.get_facts("alho", a).distance_ft for a in ("orc-3", "orc-4")}
        assert far == {"orc-3": 10.0, "orc-4": 30.0}
        out = t.say(words)
        assert "⚔️ Alho hits Orc 4 for 3 damage using Longsword." in out["message"] and "Alho hits Orc 3" not in out["message"]


# ---- why somebody cannot be attacked --------------------------------------------------------------------------------------------
def refusal(where, target, *dice, before=lambda e: None, words="Alho attacks it. Ralt holds.", said=None):
    """(the DM's question, the game) after an order whose target cannot be attacked now."""
    t = Table(where, [plan(swings(target, **(said or {})), hold("ralt"))], dice=dice)
    with t.open():
        before(t.engine)
        rolled, version = t.dice.cursor, t.engine.version
        out = t.say(words)
        assert out["status"] == "NEEDS_PLAYER_INPUT" and out["error"] is None and len(t.planner.asked()) == 1
        assert (t.dice.cursor, t.engine.version) == (rolled, version) and t.engine.awaiting_round_declaration()
        assert [o.actor_id for o in t.svc._sessions["s1"].round_draft] == ["ralt"]                        # his order is kept
        return out["message"].removeprefix("The round has not started.\n\n"), t


def fell(who):
    def strike(engine):
        engine._hp[who] = 0
        engine._refresh_dead_occupancy()
    return strike


@pytest.mark.parametrize("where, target, how, says", [
    ("u01-charm", "orc-4", dict(before=fell("orc-4")), "Orc 4 has fallen."),
    ("u01-charm", "ralt", {}, "Ralt is on Alho's own side."),
    ("u01-charm", "alho", {}, "Alho is on Alho's own side."),
    # Never seen by anybody: the answer is the same whether or not there is such a creature.
    ("u06-sleep", "goblin-4", dict(words="Alho attacks Goblin 4. Ralt holds."), "Nobody in the party can see that target now."),
    ("u06-sleep", "goblin-9", dict(words="Alho attacks Goblin 9. Ralt holds."), "Nobody in the party can see that target now."),
    ("u01-charm", "orc-1", dict(said=dict(approach=False)), "Orc 1 is not within Alho's reach.")])
def test_the_player_is_told_why_a_target_cannot_be_attacked_and_asked_again(where, target, how, says):
    message, _ = refusal(where, target, **how)
    assert message == f"{says} What does Alho do instead?"


def test_when_there_is_nobody_to_attack_the_player_is_told_so_and_no_more():
    message, t = refusal(scene("u06-sleep", foes=scene("u06-sleep").foes[-1:]), None)      # the one goblin that nobody can see
    assert message == "Alho sees nobody to attack now. What does Alho do instead?" and "Goblin" not in json.dumps(t.view)


def test_whoever_has_gone_out_of_sight_is_named_and_the_planner_knows_whom_the_player_means(monkeypatch):
    t = Table("u01-charm", [plan(swings("orc-3"), hold("ralt")), plan(cast("CHARM_PERSON", "charm", "orc-3"), hold())])
    with t.open():
        see = type(t.engine)._party_sees
        assert t.engine.out_of_sight() == {}
        monkeypatch.setattr(type(t.engine), "_party_sees", lambda self, who: who != "orc-3" and see(self, who))
        out = t.say("Alho attacks Orc 3. Ralt holds.")
        assert out["message"].endswith("Nobody in the party can see Orc 3 now. What does Alho do instead?")
        asked = t.planner.asked()[-1]
        assert asked["seen_earlier_and_out_of_sight_now"] == {"orc-3": "Orc 3"} and "orc-3" not in asked["target_names"]
        assert "position_ft" in json.dumps(asked) and json.dumps(asked).count("orc-3") == 1           # its name, not its place


def test_the_fallen_hide_nobody_and_stand_in_nobodys_way():
    """HR-009 v1.1. In the lab battles they did, so behind the fallen Orc 4 nobody saw Orc 3 any more (BON, 30 December)."""
    engine, _, _ = battle(replace(scene("u01-charm"), foes=(*scene("u01-charm").foes[:2], (*scene("u01-charm").foes[2][:3], 10, 10,
                          *scene("u01-charm").foes[2][5:]), scene("u01-charm").foes[3])))
    assert not engine._observer_sees("alho", "orc-3")                    # the living do hide whoever stands behind them
    fell("orc-4")(engine)
    assert engine._observer_sees("alho", "orc-3")
    way = engine.spatial_provider.best_approach("alho", "orc-3", engine.current_movement_grants(), round_index=engine.round_index,
                                                expected_version=engine.spatial_provider.snapshot().graph_snapshot_version)
    assert way.destination == (5.0, 10.0, 0.0)                           # where Orc 4 lies


def test_a_fallen_friend_is_no_longer_one_of_those_who_fight_for_us():
    engine, _ = charmed()
    assert plan_context(engine, ("alho",))["under_our_influence"][0]["actor_id"] == "orc-3"
    fell("orc-3")(engine)
    assert "under_our_influence" not in plan_context(engine, ("alho",))


@pytest.mark.parametrize("words, answer", [
    ("Ralt tells Orc 3 to cut its own throat.", "Orc 3 stares at Ralt and laughs. It will do much for a friend, but not that."),
    ("Ralt tells Orc 3 to fly over to Orc 1.", "Orc 3 looks at its arms and then at Ralt, puzzled. Orcs cannot fly.")])
def test_what_it_will_not_or_cannot_do_is_answered_and_changes_nothing(words, answer):
    t = table([BOTH_HOLD], [request(DEFEND, "Defend Ralt.", about=("ralt",)), request(words, operation="REFUSED", answer=answer)])
    with t.open():
        t.say(t.first)
        t.say(DEFEND)
        out = t.say(words)
        assert out["message"].startswith(answer) and out["status"] == "NEEDS_PLAYER_INPUT" and out["error"] is None
        assert t.engine.influence_on("orc-3").instruction.text == "Defend Ralt."
        last = events(t.engine, "CREATURE_INSTRUCTED")[-1].details
        assert (last["operation"], last["words"], last["private_answer"], last["instruction"]) == ("REFUSED", words, answer, None)


def test_only_the_casters_own_player_can_ask_even_if_the_model_lets_somebody_else():
    words = "Orc 3, defend me!"
    t = table([], [request(words, "Defend Alho.", about=("alho",)), request(words, "Defend Ralt.", about=("ralt",))])
    with t.open():
        t.say(t.first)
        out = t.say(words, speaker="alho")
        assert "Nothing has changed" in out["message"] and t.engine.influence_on("orc-3").instruction is None
        t.say(words, speaker="ralt")
        assert t.engine.influence_on("orc-3").instruction.text == "Defend Ralt."


def test_it_must_name_whom_it_attacks_and_say_why():
    t = table([BOTH_HOLD], [spoken("ralt", "alho", text="Both hold.")],
              strikes(None), strikes("orc-4", reason=None), strikes("orc-4", reason="It hates Orc 4."), dice=PARTY_FIRST)
    with t.open():
        t.say(t.first)
        t.say("Both hold.")
        tries = [c for c in t.planner.asked("INDEPENDENT") if "influence" in c["actors"][0]]
        assert [c["request"].get("repair_reason", {}) and c["request"]["repair_reason"]["code"] for c in tries] == [
            {}, "INFLUENCED_ACTOR_NAMES_ITS_TARGET", "NPC_MANDATE_REASON_REQUIRED"]
        assert t.engine.round_index == 3


def test_after_the_charm_has_ended_nobody_can_ask_and_it_is_planned_with_its_side_again():
    t = table([BOTH_HOLD], [spoken("ralt", "alho", text="Both hold.")], dice=(19, *PARTY_FIRST))
    with t.open():
        t.say(t.first)
        ask(t.engine)
        held = t.engine.influence_on("orc-3")
        assert t.engine.make_later_save(held.effect_id, "a-month-later").success
        t.say("Both hold.")
        assert "creature_order_context" not in t.facts() and "influence_contract" not in t.facts()
        last = t.planner.asked("INDEPENDENT")[-1]
        assert "orc-3" in [a["actor_id"] for a in last["actors"]] and len(last["actors"]) == 5 and "influence" not in json.dumps(last)


# ---- the typed proposal ----------------------------------------------------------------------------------------------------
FACTS = {"lighting": {"known_source_ids": [], "directable_actor_ids": [], "party_actor_ids": []},
         "creature_order_context": {"creatures": [{"actor_id": "orc-3"}], "known_actor_ids": ["ralt", "alho", "orc-3", "orc-4"]}}


def test_a_request_is_accepted_alone_or_beside_the_partys_orders():
    alone = validate_decision(json.dumps(request(DEFEND, "Defend Ralt.", about=("ralt",))), FACTS)
    assert (alone.route, alone.answer, alone.npc_order.operation, alone.npc_order.referenced_actor_ids) == (
        "NPC_ORDER", "Orc 3 nods.", "SET", ("ralt",))
    row = {k: v for k, v in also_reported("alho", "Alho holds.").items() if k not in ("weapon_choice_purpose", "round_action_quote")}
    beside = validate_decision(json.dumps(request(DEFEND, "Defend Ralt.", also=[row])), FACTS)
    assert (beside.route, beside.answer, beside.npc_order.orders, [u.actor_id for u in beside.intent_updates]) == (
        "ACTION", "Orc 3 nods.", "Defend Ralt.", ["alho"])


@pytest.mark.parametrize("fault", [
    dict(operation="OBEY"), dict(orders=None), dict(orders=" "), dict(orders="x" * 801), dict(about=("nobody",)),
    dict(about=("ralt", "ralt")), dict(operation="CLEAR"), dict(operation="REFUSED"), dict(answer=""), dict(quote=" "),
    dict(creature="orc-4"), dict(reply_actor_id="orc-3"), dict(route="INFORMATION")])
def test_a_malformed_request_is_never_carried_out(fault):
    kwargs = {**dict(quote=DEFEND, orders="Defend Ralt.", about=("ralt",)), **fault}
    with pytest.raises(DecisionError):
        validate_decision(json.dumps(request(**kwargs)), FACTS)


def test_without_such_a_creature_the_schema_and_the_checks_are_the_old_ones():
    with pytest.raises(DecisionError):
        validate_decision(json.dumps(request(DEFEND, "Defend Ralt.")), {})
    wider = creature_order_variant(ROUND_SCHEMA)
    assert "npc_order" not in ROUND_SCHEMA["properties"] and "NPC_ORDER" not in ROUND_SCHEMA["properties"]["route"]["enum"]
    assert wider["properties"]["npc_order"]["anyOf"][1]["properties"]["operation"]["enum"] == ["SET", "CLEAR", "REFUSED"]
