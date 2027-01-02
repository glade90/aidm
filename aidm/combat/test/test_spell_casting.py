"""AIDM-DES-001.4.2 — U01 to U07 against the real engine: rules, dice, clock, places, light and prepared spells.

Each suite uses its own lab preparation (aidm.combat.spell_lab), the same one BON plays in the browser. The model is a
double that answers from the reviewed readings; everything after the reading is the production code.
"""
from dataclasses import replace
import pytest

from aidm.battle_registry import NotPlayable
from aidm.combat.engine import CombatCommand, CombatError
from aidm.combat.rules_reference import UnsupportedRule
from aidm.combat.spell_lab import SILENT_ROOM
from aidm.combat.spell_rules import Lasts, SpellError
from aidm.combat.test.spell_support import *
from aidm.combat.test import spell_support as support
from aidm.evaluation.spells import settled
from aidm.movement import MoveIntent
from aidm.saving_throws import SaveCategory

HIT, MISS = 20, 1


def near(name, **changes):
    """The lab battle with Orc 1 and a statue one move away, so that a foe can close in on Ralt in the round he casts."""
    lab = support.scene(name, **changes)
    spots = {"orc-1": (30, 0), "statue-1": (0, -30)}
    return replace(lab, foes=tuple((*f[:3], *spots.get(f[0], f[3:5]), *f[5:]) for f in lab.foes))


def beside_alho(name, **changes):
    """The lab battle with Orc 1 in melee with Alho, and Ralt out of it."""
    lab = support.scene(name, **changes)
    return replace(lab, foes=tuple((*f[:3], 5, 10, *f[5:]) if f[0] == "orc-1" else f for f in lab.foes))


def closes_in(*foes, only_walks=()):
    """These foes step up to Ralt: to strike him, or only to stand there."""
    spots = {"orc-1": (5.0, 0.0, 0.0), "statue-1": (0.0, -5.0, 0.0)}
    return (*(MoveIntent(f, spots[f], approach_target="ralt") for f in foes), *(MoveIntent(f, spots[f]) for f in only_walks))
FOES = ("goblin-1", "goblin-2", "goblin-3")
everything, wait, kept = support.everything, support.wait, support.kept


def refused(engine, order, code, *, source=None):
    """The order is refused before the round: same state, no die, no spell lost. Returns the refusal."""
    before = everything(engine)
    found = engine.cast_refusal(order)
    assert found is not None and found.code == code, found
    with pytest.raises(UnsupportedRule):
        declare(engine, {order.actor_id: order})
    assert everything(engine) == before and (source is None or source.cursor == 0)
    return found


# ---- U01 Charm Person ------------------------------------------------------------------------------------------------------
def test_u01_a_failed_save_charms_one_orc_and_spends_one_spell():
    engine, _, dice = battle("u01-charm", *PARTY_FIRST, 15)                 # F1 saves against spells on 16
    side, at = engine._actors["orc-1"].side_id, engine.point_facts("ralt", "orc-1")
    assert at["distance_ft"] == 120.0
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-1")})
    cast, = events(engine, "SPELL_CAST")
    row, = events(engine, "SPELL_RESOLVED")
    save = row.details["saving_throw"]
    assert (save["category"], save["needed"], save["face"], save["success"]) == ("RODS_STAVES_SPELLS", 16, 15, False)
    assert states(engine, "orc-1") == ["CHARMED"] and engine._actors["orc-1"].side_id == side
    held, = engine.effects.conditions.get_active("orc-1").active
    assert held.source_actor_id == "ralt" and held.expiry_at_game_seconds is None
    assert dict(held.parameters)["saves_again_after"] == "MONTH" and held.next_check_at_game_seconds is None
    assert cast.details["spend_receipt"]["command"]["instance_id"] == "ralt.prepared.1"
    assert engine.casting.ready("ralt") == () and dice.cursor == 3
    assert "Ralt casts Charm Person at Orc 1" in public(engine) and "Orc 1: Charmed takes effect" in public(engine)


def test_u01_a_successful_save_leaves_nothing_but_the_spell_is_gone():
    engine, _, dice = battle("u01-charm", *PARTY_FIRST, 16)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-1")})
    assert states(engine, "orc-1") == [] and engine.casting.ready("ralt") == () and dice.cursor == 3
    assert "Orc 1 withstands Charm Person" in public(engine)
    refused(engine, spell("CHARM_PERSON", target_id="orc-1"), "SPELL_NOT_PREPARED")


@pytest.mark.parametrize("target, code, words", [
    ("orc-2", "OUT_OF_RANGE", "just over 120 ft away; Charm Person reaches 120 ft"),
    ("alho", "TARGET_IS_ALLY", "own side"), ("ralt", "TARGET_NOT_SEEN", "no such creature"),
    ("nobody", "TARGET_NOT_SEEN", "no such creature"), (None, "TARGET_REQUIRED", "Which creature")])
def test_u01_an_illegal_target_costs_nothing(target, code, words):
    engine, _, dice = battle("u01-charm", *PARTY_FIRST)
    found = refused(engine, spell("CHARM_PERSON", target_id=target), code, source=dice)
    assert words in found.text and found.asks is (target is None)
    assert engine.casting.ready("ralt") == ("Charm Person",) and engine.awaiting_round_declaration()


def test_u01_a_creature_the_spell_cannot_affect_may_be_aimed_at_and_the_spell_is_spent_on_it():
    engine, _, dice = battle("u01-charm", *PARTY_FIRST)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="skeleton-1")})
    cast, = events(engine, "SPELL_CAST")
    row, = events(engine, "SPELL_RESOLVED")
    assert engine.casting.ready("ralt") == () and dice.cursor == 2              # spent, and no saving throw is rolled
    assert cast.details["affected"] == [] and cast.details["not_affected"] == [["skeleton-1", "CANNOT_BE_AFFECTED"]]
    assert (row.details["saving_throw"], row.details["hit"], row.details["states"]) == (None, False, [])
    assert states(engine, "skeleton-1") == [] and not events(engine, "EFFECT_APPLIED")
    lines = "\n".join(public(engine))
    assert "Ralt casts Charm Person at Skeleton 1" in lines and "Charm Person has no effect on Skeleton 1" in lines
    why = row.details["private_why"]                                            # why it failed stays with the referee
    assert why and why not in lines and "undead" not in lines.lower() and "immune" not in lines.lower()


def test_an_attempt_against_a_creature_it_cannot_affect_is_an_attack_and_spends_a_kept_missile_too():
    def nothing_touches_the_statue(packet, answer):
        for row in answer["creatures"]:
            if row["kind_id"] == "living-statue":
                row["can_be_affected"] = False
    scene = support.scene("u04-protection", prepared=("PROTECTION_FROM_EVIL", "MAGIC_MISSILE"))
    engine, _, dice = battle(scene, *PARTY_FIRST, *PARTY_FIRST, *PARTY_FIRST, model=RulesModel(change=nothing_touches_the_statue))
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")})
    assert engine.effect_denial("statue-1", "ATTACK_MELEE", "ralt") is not None
    play(engine, {"ralt": spell("MAGIC_MISSILE", way="keep-ready")})
    assert engine.effect_denial("statue-1", "ATTACK_MELEE", "ralt") is not None
    play(engine, {"ralt": spell("MAGIC_MISSILE", release=True, target_id="statue-1")})
    assert engine.casting.kept("ralt") == () and hp(engine, "statue-1") == 24 and dice.cursor == 6
    assert "Magic Missile has no effect on Living statue 1" in public(engine)
    assert engine.effect_denial("statue-1", "ATTACK_MELEE", "ralt") is None     # he attacked: the protection text answers


def test_u02_light_at_the_eyes_of_a_creature_it_cannot_blind_shines_behind_it():
    def eyeless(packet, answer):
        for row in answer["creatures"]:
            row["can_be_affected"] = False
    engine, _, dice = battle("u02-light", *PARTY_FIRST, model=RulesModel(change=eyeless))
    play(engine, {"ralt": spell("LIGHT", way="at-the-eyes", target_id="orc-1")})
    assert states(engine, "orc-1") == [] and dice.cursor == 2 and len(magic_lights(engine)) == 1
    assert "Light has no effect on Orc 1; it appears behind" in public(engine)


def test_u01_the_charmed_orc_spares_the_caster_and_an_ally_does_not_break_the_charm():
    engine, _, _ = battle("u01-charm", *PARTY_FIRST, 2, *PARTY_FIRST, HIT, 3, *PARTY_FIRST, MISS)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-4")})
    assert engine.effect_denial("orc-4", "ATTACK_MELEE", "ralt") and engine.effect_denial("orc-4", "ATTACK_MISSILE", "ralt")
    assert engine.effect_denial("orc-4", "ATTACK_MELEE", "alho") is None      # friendly to the caster only
    told, = engine.effects.briefing("orc-4")
    assert told["created_by"] == "ralt" and told["source_described_as"] == ["the caster"]
    assert told["conduct_to_follow"][0].startswith("The charmed person takes the caster for a trusted friend")
    play(engine, {"alho": attack("orc-4")})                                     # an ally's blow, and it lands
    assert states(engine, "orc-4") == ["CHARMED"] and hp(engine, "orc-4") < 8
    play(engine, {"ralt": attack("orc-4")}, moves=(MoveIntent("ralt", (5.0, 5.0, 0.0), approach_target="orc-4"),))
    ended, = events(engine, "EFFECT_ENDED")
    assert states(engine, "orc-4") == [] and ended.details["reason"] == "IS_ATTACKED"      # even a miss


def test_u01_harmful_magic_from_the_caster_breaks_the_charm_too():
    engine, _, _ = battle(support.scene("u01-charm", prepared=("CHARM_PERSON", "MAGIC_MISSILE")), *PARTY_FIRST, 2,
                          *PARTY_FIRST, 1)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-1")})
    play(engine, {"ralt": spell("MAGIC_MISSILE", way="release-at-once", target_id="orc-1")})
    assert states(engine, "orc-1") == [] and hp(engine, "orc-1") == 8 - 2


def test_u01_only_harmful_magic_counts_as_an_attack():
    def harmless(packet, answer):
        for way in answer["ways"] if packet["spell"]["code"] == "MAGIC_MISSILE" else ():
            way["harmful"] = False
    engine, _, _ = battle(support.scene("u01-charm", prepared=("CHARM_PERSON", "MAGIC_MISSILE")), *PARTY_FIRST, 2,
                          *PARTY_FIRST, 1, model=RulesModel(change=harmless))
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-1")})
    play(engine, {"ralt": spell("MAGIC_MISSILE", way="release-at-once", target_id="orc-1")})
    assert states(engine, "orc-1") == ["CHARMED"]           # the reading says it, not the spell's name or its damage


def test_u01_a_charmed_person_is_not_charmed_again_and_an_unsettled_kind_needs_a_ruling():
    engine, _, _ = battle(support.scene("u01-charm", prepared=("CHARM_PERSON", "CHARM_PERSON")), *PARTY_FIRST, 2)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-1")})
    assert "already under Charm Person" in refused(engine, spell("CHARM_PERSON", target_id="orc-1"), "ALREADY_IN_EFFECT").text

    def unsettled(packet, answer):
        next(k for k in answer["creatures"] if k["kind_id"] == "orc").update(can_be_affected=None, saves_again=None)
    engine, _, dice = battle("u01-charm", *PARTY_FIRST, model=RulesModel(change=unsettled))
    assert "needs a ruling" in refused(engine, spell("CHARM_PERSON", target_id="orc-1"), "SPELL_NEEDS_RULING", source=dice).text


@pytest.mark.parametrize("kind, interval, seconds", [("rival", "DAY", 86400), ("goblin", "WEEK", 604800), ("orc", "MONTH", None)])
def test_u01_the_next_saving_throw_is_due_after_a_day_a_week_or_an_uncounted_month(kind, interval, seconds):
    lab = support.scene("u01-charm")
    foes = tuple((i, n, kind, *rest) if i == "orc-1" else (i, n, k, *rest) for i, n, k, *rest in lab.foes)
    engine, _, _ = battle(replace(lab, foes=foes), *PARTY_FIRST, 2)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-1")})
    held, = engine.effects.conditions.get_active("orc-1").active
    assert dict(held.parameters)["saves_again_after"] == interval and held.expiry_at_game_seconds is None
    assert held.next_check_at_game_seconds == (None if seconds is None else held.applied_at_game_seconds + seconds)


def test_u01_each_due_save_is_made_once_and_a_success_ends_only_that_charm(monkeypatch):
    monkeypatch.setitem(__import__("aidm.combat.casting", fromlist=["x"])._INTERVAL_SECONDS, "DAY", 20)
    lab = support.scene("u01-charm", prepared=("CHARM_PERSON", "CHARM_PERSON"))
    foes = tuple((i, n, "rival" if i in ("orc-1", "orc-3") else k, *rest) for i, n, k, *rest in lab.foes)
    # round 1 charms orc-1, round 2 orc-3; orc-1 saves again (fails, then succeeds) while orc-3 stays charmed
    engine, _, dice = battle(replace(lab, foes=foes), *PARTY_FIRST, 2, *PARTY_FIRST, 2, 3, *PARTY_FIRST, 4, *PARTY_FIRST, 20)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-1")})
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-3")})
    wait(engine, 2)
    repeated = events(engine, "SPELL_SAVE_REPEATED")
    assert [(e.actor_id, e.details["saving_throw"]["face"], e.details["saving_throw"]["success"]) for e in repeated] == [
        ("orc-1", 3, False), ("orc-3", 4, False), ("orc-1", 20, True)]
    assert states(engine, "orc-1") == [] and states(engine, "orc-3") == ["CHARMED"] and dice.cursor == 13
    assert not any(e.public_message for e in repeated)          # when a charm is tested is not the players' knowledge


def test_u01_a_monthly_save_is_made_only_when_the_host_says_the_month_has_passed():
    engine, _, dice = battle("u01-charm", *PARTY_FIRST, 2, 3, 17)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-1")})
    held, = engine.effects.conditions.get_active("orc-1").active
    assert engine.effects.checks_due() == ()
    assert engine.make_later_save(held.instance_id, "month-1").success is False and states(engine, "orc-1") == ["CHARMED"]
    assert engine.make_later_save(held.instance_id, "month-2").success is True and states(engine, "orc-1") == []


# ---- U02 Light -------------------------------------------------------------------------------------------------------------
def seen(engine, target):
    return engine._player_visible(engine._actors[target])


def magic_lights(engine):
    return [s for s in engine.bookkeeper.ledger.lit_sources() if s.profile_code != "TORCH"]


def test_u02_a_light_at_a_spot_shines_exactly_fifteen_feet_and_burns_seven_turns():
    engine, _, dice = battle("u02-light", *PARTY_FIRST)
    assert not seen(engine, "orc-4") and not seen(engine, "orc-5")
    before = engine.effects.now
    play(engine, {"ralt": spell("LIGHT", way="at-a-place", point_ft=(75.0, 2.0))})
    assert engine.point_facts("ralt", (87.0, -7.0, 0.0))["visible"] and seen(engine, "orc-4") and not seen(engine, "orc-5")
    light, = engine.effects.conditions.active_effects()
    assert (light.code, light.applied_at_game_seconds, light.expiry_at_game_seconds) == ("MAGIC LIGHT", before, before + 4200)
    source, = magic_lights(engine)
    assert source.position == (75.0, 2.0, 0.0) and dice.cursor == 2          # no saving throw for a place
    assert "Ralt casts Light at a spot 75 ft away" in public(engine)


def test_u02_a_light_on_a_carried_thing_goes_where_its_bearer_goes():
    lab = support.scene("u02-light")
    engine, _, _ = battle(replace(lab, foes=(lab.foes[0], (*lab.foes[4][:3], 10.9953125, -24.00625, *lab.foes[4][5:]))),
                          *PARTY_FIRST, *PARTY_FIRST)
    play(engine, {"ralt": spell("LIGHT", way="on-an-object", target_id="ralt")})
    assert not seen(engine, "orc-5")
    source, = magic_lights(engine)
    play(engine, {}, moves=(MoveIntent("ralt", (0.0, -20.0, 0.0)),))
    assert engine._light_positions()[source.anchor_id][:2] == (0.0, -20.0) and seen(engine, "orc-5")


def test_u02_a_light_in_the_eyes_blinds_after_a_failed_save_and_shines_behind_after_a_success():
    engine, _, dice = battle("u02-light", *PARTY_FIRST, 15)
    at_eyes = spell("LIGHT", way="at-the-eyes", target_id="orc-2")
    assert engine.point_facts("ralt", "orc-2")["distance_ft"] == 120.0
    play(engine, {"ralt": at_eyes})
    assert states(engine, "orc-2") == ["BLINDED", "MAGIC LIGHT"] and dice.cursor == 3
    assert engine.effect_denial("orc-2", "ATTACK_MELEE", "alho") and engine.effect_denial("orc-2", "ATTACK_MISSILE", "alho")
    assert engine.effect_denial("orc-2", "MOVE") and engine.effect_denial("orc-2", "OBSERVE")
    source, = magic_lights(engine)                          # the owner's interpretation: a light in the eyes still shines
    assert source.anchor_id == "orc-2" and engine._light_positions()["orc-2"][:2] == (120.0, 0.0)
    held = engine.effects.conditions.get_active("orc-2").active
    assert [e.expiry_at_game_seconds - e.applied_at_game_seconds for e in held] == [4200, 4200]

    engine, _, dice = battle("u02-light", *PARTY_FIRST, 16)
    play(engine, {"ralt": at_eyes})
    assert states(engine, "orc-2") == []
    source, = magic_lights(engine)
    assert source.position == (122.5, 0.0, 0.0)             # the far edge of its own space, straight behind it
    assert "Orc 2 withstands Light; it appears behind" in public(engine)


def test_u02_a_creature_with_light_in_its_eyes_shows_what_is_within_fifteen_feet_of_it():
    dark = support.scene("u02-light")
    spots = {"orc-1": (22, -4), "orc-4": (22, -19), "orc-5": (37.0078125, -4)}        # only the first stands in Alho's torchlight
    engine, _, _ = battle(replace(dark, foes=tuple((*f[:3], *spots[f[0]], *f[5:]) for f in dark.foes if f[0] in spots)),
                          *PARTY_FIRST, 15)
    assert not seen(engine, "orc-4") and not seen(engine, "orc-5")
    play(engine, {"ralt": spell("LIGHT", way="at-the-eyes", target_id="orc-1")})
    assert seen(engine, "orc-4") and not seen(engine, "orc-5")                          # exactly 15 ft away, and a hair further


def test_u02_light_and_blindness_end_after_seven_turns_and_the_dark_returns():
    engine, _, _ = battle("u02-light", *PARTY_FIRST, *PARTY_FIRST, 15, *(PARTY_FIRST * 420))
    play(engine, {"ralt": spell("LIGHT", way="at-a-place", point_ft=(75.0, 2.0))})
    play(engine, {"ralt": spell("LIGHT", way="at-the-eyes", target_id="orc-2")})
    wait(engine, 417)
    assert len(magic_lights(engine)) == 2 and seen(engine, "orc-4") and states(engine, "orc-2") == ["BLINDED", "MAGIC LIGHT"]
    wait(engine, 1)                                         # the first light has burned 4200 seconds, the second spell 4190
    assert [s.anchor_id for s in magic_lights(engine)] == ["orc-2"] and not seen(engine, "orc-4") and seen(engine, "orc-2")
    wait(engine, 1)
    assert states(engine, "orc-2") == [] and engine.effect_denial("orc-2", "ATTACK_MELEE", "alho") is None
    assert not magic_lights(engine) and not seen(engine, "orc-2")                       # the torches have burned out by now


def test_u02_a_higher_level_makes_it_burn_longer_and_a_round_is_shorter_than_a_turn():
    fixture = support.build(support.scene("u02-light"))
    caster, = fixture.casting.casters
    fixture = replace(fixture, casting=replace(fixture.casting, casters=(replace(caster, level=3),)))
    engine, _, _ = battle("u02-light", *PARTY_FIRST, fixture=fixture)
    play(engine, {"ralt": spell("LIGHT", way="at-a-place", point_ft=(75.0, 2.0))})
    light, = engine.effects.conditions.active_effects()
    assert light.expiry_at_game_seconds - light.applied_at_game_seconds == (6 + 3) * 600
    assert engine.casting._seconds(Lasts(3, 1, 0, 0, "ROUND"), 2, None) == ((3 + 2) * 10, ())


def test_u02_a_destination_behind_something_is_refused_for_every_kind_of_aim(monkeypatch):
    engine, _, dice = battle("u02-light", *PARTY_FIRST)
    real = engine.point_facts
    monkeypatch.setattr(engine, "point_facts", lambda *a: {**real(*a), "line_of_sight": False})
    for order in (dict(way="at-the-eyes", target_id="orc-1"), dict(way="at-a-place", point_ft=(20.0, 4.0)),
                  dict(way="on-an-object", target_id="alho")):
        found = engine.cast_refusal(spell("LIGHT", **order))
        assert found.code == "DESTINATION_BLOCKED" and "no clear line of sight" in found.text and dice.cursor == 0


@pytest.mark.parametrize("order, code", [
    (dict(way="at-the-eyes", target_id="orc-3"), "OUT_OF_RANGE"),
    (dict(way="at-the-eyes", target_id="orc-4"), "TARGET_NOT_SEEN"),
    (dict(way="at-a-place", point_ft=(32.0, -21.0)), "DESTINATION_NOT_SEEN"),        # R3: an unlit spot is not seen
    (dict(way="at-a-place", point_ft=(900.0, 0.0)), "PLACE_OUTSIDE"),
    (dict(way="at-a-place"), "PLACE_REQUIRED"), (dict(way="on-an-object"), "TARGET_REQUIRED"),
    (dict(way="on-an-object", target_id="orc-1"), "OBJECT_NOT_AT_HAND"),
    (dict(), "WAY_REQUIRED"), (dict(way="sideways"), "WAY_REQUIRED")])
def test_u02_what_the_rules_do_not_allow_costs_nothing(order, code):
    engine, _, dice = battle("u02-light", *PARTY_FIRST)
    found = refused(engine, spell("LIGHT", **order), code, source=dice)
    assert found.asks is code.endswith("_REQUIRED")
    assert "Orc 4" not in found.text                        # who stands in the dark is not told


# ---- U03 Magic Missile -----------------------------------------------------------------------------------------------------
NOW, KEEP = dict(way="release-at-once"), dict(way="keep-ready")


def test_u03_a_missile_released_at_once_hits_without_an_attack_roll():
    engine, _, dice = battle("u03-missile", *PARTY_FIRST, 4)
    assert engine.point_facts("ralt", "orc-1")["distance_ft"] == 150.0
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW)})
    row, = events(engine, "SPELL_RESOLVED")
    assert (row.details["damage"], row.details["hp_before"], row.details["hp_after"]) == (5, 8, 3)
    assert hp(engine, "orc-1") == 3 and dice.cursor == 3 and engine.casting.ready("ralt") == ("Magic Missile",)
    assert "Magic Missile hits Orc 1 for 5 damage" in public(engine)


def test_u03_a_kept_missile_is_released_in_a_later_round_as_the_whole_action():
    engine, _, dice = battle("u03-missile", *PARTY_FIRST, *PARTY_FIRST, 4)
    play(engine, {"ralt": spell("MAGIC_MISSILE", **KEEP)})
    assert kept(engine) == [("MAGIC_MISSILE", 1)] and dice.cursor == 2
    assert "Ralt casts Magic Missile and keeps it ready" in public(engine)
    play(engine, {"ralt": spell("MAGIC_MISSILE", release=True, target_id="orc-1")})
    assert hp(engine, "orc-1") == 3 and kept(engine) == [] and dice.cursor == 5
    assert engine.casting.ready("ralt") == ("Magic Missile",)                   # no second spell was spent
    let_go, = events(engine, "SPELL_RELEASED")
    assert let_go.details["spend_receipt"] is None and "Ralt releases Magic Missile at Orc 1" in public(engine)
    refused(engine, spell("MAGIC_MISSILE", release=True, target_id="orc-1"), "NOTHING_KEPT")


def test_u03_a_kept_missile_is_gone_after_one_turn_and_does_no_harm():
    engine, _, dice = battle("u03-missile", *(PARTY_FIRST * 61))
    play(engine, {"ralt": spell("MAGIC_MISSILE", **KEEP)})
    held, = engine.casting.kept("ralt")
    assert held.expiry_at_game_seconds - held.applied_at_game_seconds == 600
    wait(engine, 58)
    assert kept(engine) == [("MAGIC_MISSILE", 1)] and engine.effects.now == held.applied_at_game_seconds + 590
    wait(engine, 1)
    assert kept(engine) == [] and engine.effects.now == held.expiry_at_game_seconds
    refused(engine, spell("MAGIC_MISSILE", release=True, target_id="orc-1"), "NOTHING_KEPT")
    assert hp(engine, "orc-1") == 8 and dice.cursor == 120


@pytest.mark.parametrize("faces, damage, line", [((14, 4), 5, "Magic Missile hits Rival for 5 damage"),
                                                 ((15,), 0, "Rival's protection stops Magic Missile")])
def test_u03_a_shielded_target_saves_against_the_missile(faces, damage, line):
    engine, _, dice = battle("u03-missile", *PARTY_FIRST, *faces)
    assert states(engine, "rival") == ["SHIELDED"] and engine.casting.ready("rival") == ()       # cast before the battle
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="rival", **NOW)})
    row, = events(engine, "SPELL_RESOLVED")
    save, = row.details["protection_saves"]
    assert (save["needed"], save["face"], save["success"]) == (15, faces[0], damage == 0)
    assert hp(engine, "rival") == 20 - damage and dice.cursor == 2 + len(faces) and line in public(engine)
    assert row.details["missiles_stopped"] == (damage == 0) and engine.casting.ready("ralt") == ("Magic Missile",)


def test_u03_a_blow_before_the_release_neither_stops_it_nor_costs_the_other_missile():
    """Only a casting can be interrupted. What is already cast and kept is let go, and nothing else is lost."""
    engine, _, dice = battle("u07-rules", *PARTY_FIRST, *FOES_FIRST, HIT, 1, 4)
    play(engine, {"ralt": spell("MAGIC_MISSILE", **KEEP)}, moves=closes_in(only_walks=("orc-1",)))
    play(engine, {"ralt": spell("MAGIC_MISSILE", release=True, target_id="orc-1"), "orc-1": attack("ralt")})   # in melee, too
    assert events(engine, "MELEE_RESOLVED")[0].details["hit"] and events(engine, "SPELL_SPOILED") == []
    assert hp(engine, "orc-1") == 16 - 5 and engine.casting.ready("ralt") == ("Sleep", "Magic Missile")


def test_u03_from_an_unseen_caster_the_party_learns_only_who_was_hurt():
    from aidm.combat.casting import CasterSetup
    from aidm.combat.spell_lab import prepared, spellbook
    fixture = support.build(support.scene("u02-light"))
    casters = (*fixture.casting.casters, CasterSetup("orc-4", 1, spellbook("Orc 4"), prepared("orc-4", ("MAGIC_MISSILE",))))
    engine, _, _ = battle("u02-light", *PARTY_FIRST, 4, fixture=replace(fixture, casting=replace(fixture.casting, casters=casters)))
    assert not seen(engine, "orc-4")                            # he stands in the dark; Ralt stands in the torchlight
    play(engine, {"orc-4": spell("MAGIC_MISSILE", by="orc-4", target_id="ralt", **NOW)})
    assert hp(engine, "ralt") == 30 - 5 and "An unseen attacker hits Ralt for 5 damage" in public(engine)
    assert not any("Orc 4" in line or "Magic Missile" in line for line in public(engine))


def test_u03_without_the_owners_interpretation_a_kept_missile_lasts_the_printed_round():
    fixture = support.build(support.scene("u03-missile"))
    fixture = replace(fixture, casting=replace(fixture.casting, rulings=()))        # RI-002 not selected
    engine, _, _ = battle("u03-missile", *PARTY_FIRST, fixture=fixture)
    play(engine, {"ralt": spell("MAGIC_MISSILE", **KEEP)})
    ready, = [e for e in engine.journal() if e.kind == "SPELL_CAST"]
    assert ready.details["lasting"][0]["seconds"] == 10 and kept(engine) == []


def test_u03_what_is_out_of_reach_or_behind_somebody_is_refused_before_the_round():
    engine, _, dice = battle("u03-missile", *PARTY_FIRST)
    assert "just over 150 ft away; Magic Missile reaches 150 ft" in refused(
        engine, spell("MAGIC_MISSILE", target_id="orc-2", **NOW), "OUT_OF_RANGE", source=dice).text


def test_u03_every_missile_of_a_higher_level_is_rolled_and_stopped_on_its_own():
    def three(packet, answer):
        for way in answer["ways"] if packet["spell"]["code"] == "MAGIC_MISSILE" else ():
            for result in way["results"]:
                result["missiles"] = 3
    engine, _, dice = battle("u03-missile", *PARTY_FIRST, 15, 14, 4, 13, 6, model=RulesModel(change=three))
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="rival", **NOW)})
    row, = events(engine, "SPELL_RESOLVED")
    assert (row.details["missiles"], row.details["missiles_stopped"], row.details["damage"]) == (3, 1, 5 + 7)
    assert hp(engine, "rival") == 8 and dice.cursor == 7


# ---- U04 Protection from Evil ----------------------------------------------------------------------------------------------
STATUE_BLOW = "statue-1", "ralt"


def test_u04_enemies_hit_less_and_the_caster_saves_better_and_nothing_else_changes():
    engine, _, _ = battle(near("u04-protection"), *PARTY_FIRST, 10, 1)
    play(engine, {"orc-1": attack("ralt")}, moves=closes_in("orc-1"))
    before = events(engine, "MELEE_RESOLVED")[0].details
    engine, _, _ = battle(near("u04-protection"), *PARTY_FIRST, 10, 12)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL"), "orc-1": attack("ralt")}, moves=closes_in("orc-1"))
    after = events(engine, "MELEE_RESOLVED")[0].details
    assert (before["modified_hit"], before["needed_hit"], before["hit"]) == (10, 10, True)
    assert (after["modified_hit"], after["needed_hit"], after["hit"]) == (9, 10, False)      # the same die now misses
    assert after["hit_roll"]["face"] == 10 and [x["amount"] for x in after["effect_adjustments"]] == [-1]
    save = engine.casting.save("ralt", SaveCategory.RODS_STAVES_SPELLS, "test.trap", "A trap needs a saving throw.", None, "t-1")
    assert [(m.amount, m.source_id) for m in save.request.modifiers] == [(1, "casting-guidance.protected")]


def test_u04_an_enchanted_creature_cannot_strike_until_the_caster_attacks_anything():
    engine, _, dice = battle(near("u04-protection"), *PARTY_FIRST, *PARTY_FIRST, MISS, 9, 1)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL"), "statue-1": attack("ralt")},
         moves=closes_in("statue-1", only_walks=("orc-1",)))
    assert engine.effect_denial(STATUE_BLOW[0], "ATTACK_MELEE", "ralt") and dice.cursor == 2       # its blow was stopped, unrolled
    assert engine.effect_denial("orc-1", "ATTACK_MELEE", "ralt") is None                          # the orc is not enchanted
    assert engine.effect_denial("statue-1", "ATTACK_MISSILE", "ralt") is None and engine.effect_denial("statue-1", "ATTACK_MELEE", "alho") is None
    with pytest.raises(UnsupportedRule):
        declare(engine, {"statue-1": attack("ralt")})
    play(engine, {"ralt": attack("orc-1")})                                                        # he attacks the orc, and misses
    assert engine.effect_denial("statue-1", "ATTACK_MELEE", "ralt") is None                       # the barrier is down for every one
    assert [a.amount for a in engine.effects.adjustments("statue-1", "ralt", "ATTACK_MELEE")] == [-1]   # the numbers stay
    assert states(engine, "ralt") == ["PROTECTED FROM EVIL"]


def test_u04_it_lasts_six_turns_and_does_not_stop_a_magic_missile():
    engine, _, dice = battle(support.scene("u04-protection", prepared=("PROTECTION_FROM_EVIL",)), *PARTY_FIRST, *PARTY_FIRST, 5,
                             fixture=rival_caster("u04-protection", "MAGIC_MISSILE"))
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")})
    held, = engine.effects.conditions.get_active("ralt").active
    assert held.expiry_at_game_seconds - held.applied_at_game_seconds == 3600
    play(engine, {"orc-1": spell("MAGIC_MISSILE", by="orc-1", target_id="ralt", **NOW)})
    row = events(engine, "SPELL_RESOLVED")[-1]
    assert (row.details["damage"], row.details["protection_saves"], dice.cursor) == (6, [], 5)
    refused(engine, spell("PROTECTION_FROM_EVIL"), "SPELL_NOT_PREPARED")


def test_u04_after_six_turns_the_dice_and_the_barrier_are_as_before():
    engine, _, _ = battle("u04-protection", *(PARTY_FIRST * 361))
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")})
    wait(engine, 358)
    assert engine.effect_denial("statue-1", "ATTACK_MELEE", "ralt")
    assert [a.amount for a in engine.effects.adjustments("orc-1", "ralt", "ATTACK_MELEE")] == [-1]
    wait(engine, 1)
    assert states(engine, "ralt") == [] and engine.effect_denial("statue-1", "ATTACK_MELEE", "ralt") is None
    assert engine.effects.adjustments("orc-1", "ralt", "ATTACK_MELEE") == ()
    assert engine.casting.save("ralt", SaveCategory.RODS_STAVES_SPELLS, "test.trap", "A trap.", None, "t-9").request.modifiers == ()


def test_u04_what_is_verified_about_a_creature_is_never_changed_by_a_later_reading():
    engine, _, _ = battle("u04-protection", *PARTY_FIRST)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")})
    enchanted = {a: a == "statue-1" for a in engine._actors}
    engine.effects.classify("ENCHANTED", enchanted)                               # the same again is no contradiction
    with pytest.raises(UnsupportedRule, match="already established differently"):
        engine.effects.classify("ENCHANTED", {**enchanted, "orc-1": True})
    with pytest.raises(UnsupportedRule, match="covers every combatant"):
        engine.effects.classify("GIANT", {"orc-1": True})


# ---- U05 Shield ------------------------------------------------------------------------------------------------------------
def rival_caster(name, *codes):
    """The lab battle with Orc 1 made a caster of these spells, so that magic can also come at Ralt."""
    from aidm.combat.casting import CasterSetup
    from aidm.combat.spell_lab import build, prepared, spellbook
    fixture = build(support.scene(name) if isinstance(name, str) else name)
    casters = (*fixture.casting.casters, CasterSetup("orc-1", 1, spellbook("Orc 1"), prepared("orc-1", codes)))
    return replace(fixture, casting=replace(fixture.casting, casters=casters))


def test_u05_the_shield_gives_armour_class_two_against_arrows_and_four_against_blows():
    foes = {"goblin-1": shoot("ralt"), "orc-1": attack("ralt")}
    bare, _, _ = battle(near("archer"), *PARTY_FIRST, 12, 1, 12, 1)
    play(bare, foes, moves=closes_in("orc-1"))
    engine, _, _ = battle(near("archer"), *PARTY_FIRST, 12, 12, *PARTY_FIRST, 17, 1, 15, 1)
    play(engine, {"ralt": spell("SHIELD"), **foes}, moves=closes_in("orc-1"))
    play(engine, foes)
    arrows, blows = (events(bare, k) + events(engine, k) for k in ("MISSILE_RESOLVED", "MELEE_RESOLVED"))
    assert [e.details["defender_ac"] for e in arrows] == [9, 2, 2] and [e.details["defender_ac"] for e in blows] == [9, 4, 4]
    assert [e.details["hit"] for e in arrows] == [True, False, True] and [e.details["hit"] for e in blows] == [True, False, True]
    assert engine._actors["ralt"].armor_class_source == 9                         # nothing was written over
    held, = engine.effects.conditions.get_active("ralt").active
    assert held.expiry_at_game_seconds - held.applied_at_game_seconds == 1200


def test_u05_a_better_armour_class_is_kept_and_the_shield_ends_after_two_turns():
    lab = support.scene("archer")
    ralt = (*lab.people[0][:6], 3, *lab.people[0][7:])                              # armour class 3
    engine, _, _ = battle(replace(lab, people=(ralt, *lab.people[1:])), *(PARTY_FIRST * 120))
    play(engine, {"ralt": spell("SHIELD")})
    target = engine._actors["ralt"]
    assert engine.defence_against(target, "orc-1", "ATTACK_MELEE")[0] == 3         # better than 4
    assert engine.defence_against(target, "goblin-1", "ATTACK_MISSILE")[0] == 2
    wait(engine, 118)
    assert states(engine, "ralt") == ["SHIELDED"]
    wait(engine, 1)
    assert states(engine, "ralt") == [] and engine.defence_against(target, "goblin-1", "ATTACK_MISSILE")[0] == 3
    assert "Ralt: Shielded ends" in public(engine)


@pytest.mark.parametrize("face, damage", [(13, 5), (14, 0)])                       # MU1 needs 15; Protection from Evil adds 1
def test_u05_the_shielded_caster_saves_against_each_magic_missile_with_every_other_protection(face, damage):
    fixture = rival_caster("u05-shield", "MAGIC_MISSILE")
    ralt = replace(fixture.casting.casters[0], prepared=support.build(support.scene(
        "u05-shield", prepared=("SHIELD", "PROTECTION_FROM_EVIL"))).casting.casters[0].prepared)
    fixture = replace(fixture, casting=replace(fixture.casting, casters=(ralt, *fixture.casting.casters[1:])))
    engine, _, dice = battle("u05-shield", *PARTY_FIRST, *PARTY_FIRST, *PARTY_FIRST, face, 4, fixture=fixture)
    play(engine, {"ralt": spell("SHIELD")})
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")})
    assert states(engine, "ralt") == ["PROTECTED FROM EVIL", "SHIELDED"]
    play(engine, {"orc-1": spell("MAGIC_MISSILE", by="orc-1", target_id="ralt", **NOW)})
    row, = events(engine, "SPELL_RESOLVED")[-1:]
    save, = row.details["protection_saves"]
    assert (save["needed"], save["total"], save["success"]) == (15, face + 1, damage == 0)
    assert hp(engine, "ralt") == 30 - damage and dice.cursor == (8 if damage else 7)


def test_u05_the_same_protection_is_not_cast_twice_at_once():
    engine, _, _ = battle(support.scene("u05-shield", prepared=("SHIELD", "SHIELD")), *PARTY_FIRST)
    play(engine, {"ralt": spell("SHIELD")})
    assert "already has Shield" in refused(engine, spell("SHIELD"), "ALREADY_IN_EFFECT").text
    assert engine.casting.ready("ralt") == ("Shield",)


# ---- U06 Sleep -------------------------------------------------------------------------------------------------------------
def test_u06_the_smallest_fall_asleep_first_and_nobody_partly():
    """7 Hit Dice: four goblins (1-1 counts 1), one of them unseen; the ogre (4+1 counts 4) would need more than is left."""
    engine, _, dice = battle("u06-sleep", *PARTY_FIRST, 3, 4, 1, 2, 3, 4)
    play(engine, {"ralt": spell("SLEEP", cover=FOES)})
    cast, = events(engine, "SPELL_CAST")
    assert set(cast.details["in_area"]) == {*FOES, "goblin-4", "ogre-1", "skeleton-1"} and cast.details["area_radius_ft"] == 22.5
    assert set(cast.details["affected"]) == {*FOES, "goblin-4"} and cast.details["hit_dice_total"] == 7
    assert sorted(cast.details["not_affected"]) == [["ogre-1", "NOT_ENOUGH_HIT_DICE_LEFT"], ["skeleton-1", "CANNOT_BE_AFFECTED"]]
    assert all(r.details["saving_throw"] is None for r in events(engine, "SPELL_RESOLVED")) and dice.cursor == 8
    held = [c for i in (*FOES, "goblin-4") for c in engine.effects.conditions.get_active(i).active]
    assert {c.code for c in held} == {"ASLEEP"} and {c.expiry_at_game_seconds - c.applied_at_game_seconds for c in held} == {6000}
    for i in FOES:
        assert engine.effect_denial(i, "MOVE") and engine.effect_denial(i, "ATTACK_MELEE", "alho") and not engine.can_declare(i)


@pytest.mark.parametrize("keep, rolls", [((3,), (1, 1)), ((3, 5), (1, 1, 1, 1, 1, 1))])      # the ogre; with the unseen goblin
def test_u06_the_same_words_when_nobody_falls_asleep_and_when_nobody_sees_who_did(keep, rolls):
    foes = support.scene("u06-sleep").foes
    engine, _, dice = battle(support.scene("u06-sleep", foes=tuple(foes[n] for n in keep)), *PARTY_FIRST, *rolls)
    play(engine, {"ralt": spell("SLEEP", point_ft=(70.0, 5.0))})
    assert states(engine, "ogre-1") == [] and dice.cursor == 2 + len(rolls)
    assert "Sleep has no effect that anyone can see" in public(engine) and "Asleep" not in " ".join(public(engine))


def test_u06_the_ogre_sleeps_when_enough_is_left_for_all_of_it():
    engine, _, _ = battle("u06-sleep", *PARTY_FIRST, 4, 4, 1, 1, 1, 1)
    play(engine, {"ralt": spell("SLEEP", cover=FOES)})
    assert states(engine, "ogre-1") == ["ASLEEP"]


def test_u06_the_players_are_never_told_of_somebody_nobody_sees():
    engine, _, _ = battle("u06-sleep", *PARTY_FIRST, 3, 4, 1, 1, 1, 1)
    assert not seen(engine, "goblin-4")
    play(engine, {"ralt": spell("SLEEP", cover=FOES)})
    assert states(engine, "goblin-4") == ["ASLEEP"]
    assert not any("Goblin 4" in line for line in public(engine))
    told = [e for e in engine.journal() if e.details.get("player_visible") and "goblin-4" in str((e.actor_id, e.details.get("subject_id")))]
    assert told == []


def test_u06_the_end_of_an_unseen_sleep_is_not_told_either():
    """240 rounds later all wake at once: the three goblins in the light are named, the one in the dark is not."""
    engine, _, _ = battle("u06-sleep", *PARTY_FIRST, 3, 4, 1, 1, 1, 1, *(PARTY_FIRST * 240))
    play(engine, {"ralt": spell("SLEEP", cover=FOES)})
    wait(engine, 238)
    assert states(engine, "goblin-4") == ["ASLEEP"]
    wait(engine, 1)
    assert all(states(engine, i) == [] for i in (*FOES, "goblin-4"))
    assert [line for line in public(engine) if "Asleep ends" in line] == [f"Goblin {n}: Asleep ends" for n in (1, 2, 3)]


def test_u06_without_the_owners_circle_the_printed_square_is_never_replaced_by_one():
    """HR-001 not selected: the reading that still says 22.5 ft is refused, because no text it was given says so."""
    fixture = support.build(support.scene("u06-sleep"))
    fixture = replace(fixture, casting=replace(fixture.casting, rulings=()))
    engine, model, dice = battle("u06-sleep", *PARTY_FIRST, fixture=fixture)
    refused(engine, spell("SLEEP", cover=FOES), "SPELL_NEEDS_RULING", source=dice)
    assert model.requests[0]["rulings"] == []
    assert "area: the passage is not copied exactly from one supplied text" in model.requests[1]["corrections_needed"]
    assert engine.casting.ready("ralt") == ("Sleep",)


def far_scene(*foes):
    """An open, daylit field: Ralt at one end and the sleepers around the spot (240, 0)."""
    return support.scene("u06-sleep", lights=(), foes=foes, bounds=((-40, -60), (300, 110)))


def test_u06_the_edge_of_the_area_and_the_reach_are_exact():
    foes = tuple((f"goblin-{n}", f"Goblin {n}", "goblin", x, y, 5, 6, *support.scene("u06-sleep").foes[0][7:])
                 for n, (x, y) in enumerate(((262.5, 0), (240, 22.5078125), (240, -22.5)), 1))
    engine, _, dice = battle(far_scene(*foes), *PARTY_FIRST, 8, 8, 1, 1, 1, 1)
    assert "just over 240 ft away; Sleep reaches 240 ft" in refused(
        engine, spell("SLEEP", point_ft=(240.0078125, 0.0)), "OUT_OF_RANGE", source=dice).text
    assert "That spot is 250.0 ft away; Sleep reaches 240 ft" in refused(
        engine, spell("SLEEP", point_ft=(250.0, 0.0)), "OUT_OF_RANGE", source=dice).text
    play(engine, {"ralt": spell("SLEEP", point_ft=(240.0, 0.0))})
    assert [states(engine, f"goblin-{n}") for n in (1, 2, 3)] == [["ASLEEP"], [], ["ASLEEP"]]


def test_u06_equal_hit_dice_are_taken_from_the_centre_outwards_and_sleepers_are_not_counted_again():
    foes = tuple((f"orc-{n}", f"Orc {n}", "orc", x, y, 8, 6, *support.scene("u06-sleep").foes[0][7:])
                 for n, (x, y) in enumerate(((110, 8), (104, -6), (100, 6), (92, -8)), 1))
    engine, _, _ = battle(replace(far_scene(*foes), prepared=("SLEEP", "SLEEP")), *PARTY_FIRST, 1, 1, 2, 2, 2, 2,
                          *PARTY_FIRST, 1, 1, 1, 1, 1, 1)
    play(engine, {"ralt": spell("SLEEP", point_ft=(100.0, 0.0))})
    assert events(engine, "SPELL_CAST")[0].details["affected"] == ["orc-3", "orc-2"]
    play(engine, {"ralt": spell("SLEEP", point_ft=(100.0, 0.0))})
    second = events(engine, "SPELL_CAST")[1].details
    assert second["affected"] == ["orc-4", "orc-1"]
    assert sorted(second["not_affected"]) == [["orc-2", "ALREADY_IN_EFFECT"], ["orc-3", "ALREADY_IN_EFFECT"]]


def test_u06_creatures_at_the_same_distance_are_taken_in_the_order_of_the_encounter():
    foes = tuple((f"orc-{n}", f"Orc {n}", "orc", 100, y, 8, 6, *support.scene("u06-sleep").foes[0][7:]) for n, y in ((1, 8), (2, -8)))
    engine, _, _ = battle(far_scene(*foes), *PARTY_FIRST, 1, 1, 1, 1, 1, 1)
    monkey = engine.casting._judged
    engine.casting._judged = lambda reading, actor: replace(monkey(reading, actor), hit_dice=2)     # room for one of them
    play(engine, {"ralt": spell("SLEEP", point_ft=(100.0, 0.0))})
    assert events(engine, "SPELL_CAST")[0].details["affected"] == ["orc-1"]


@pytest.mark.parametrize("weapon, face, left, awake", [("longsword", 1, 0, True), ("flail", 1, 17, True), ("longsword", None, 18, False)])
def test_u06_a_blow_wakes_and_an_edged_one_kills_whatever_the_hit_points(weapon, face, left, awake):
    lab = support.scene("u06-sleep")
    from aidm.combat.spell_lab import FLAIL, SWORD
    alho = (*lab.people[1][:3], 66, 19, *lab.people[1][5:7], SWORD, FLAIL)           # beside the ogre
    rolls = (HIT, face) if face else (MISS,)
    engine, _, _ = battle(replace(lab, people=(lab.people[0], alho), foes=lab.foes[3:4]), *PARTY_FIRST, 8, 8, 1, 1, 1, 1,
                          *PARTY_FIRST, *rolls)
    play(engine, {"ralt": spell("SLEEP", cover=("ogre-1",), point_ft=(66.0, -4.0))})
    assert states(engine, "ogre-1") == ["ASLEEP"]
    play(engine, {"alho": attack("ogre-1", weapon)})
    blow, = events(engine, "MELEE_RESOLVED")
    assert hp(engine, "ogre-1") == left and (states(engine, "ogre-1") == []) is awake
    assert ("killing_blow" in blow.details) is (left == 0) and blow.details["damage"] == (face or 0)


def test_u06_in_a_tie_the_edged_blow_kills_the_sleeper_too():
    lab = support.scene("u06-sleep")
    from aidm.combat.spell_lab import SWORD
    alho = (*lab.people[1][:3], 66, 19, *lab.people[1][5:7], SWORD)
    engine, _, _ = battle(replace(lab, people=(lab.people[0], alho), foes=lab.foes[3:4]), *PARTY_FIRST, 8, 8, 1, 1, 1, 1, *TIE, HIT, 1)
    play(engine, {"ralt": spell("SLEEP", cover=("ogre-1",), point_ft=(66.0, -4.0))})
    play(engine, {"alho": attack("ogre-1")})
    blow, = events(engine, "MELEE_RESOLVED")
    assert blow.details["simultaneous"] is True and blow.details["damage"] == 1 and hp(engine, "ogre-1") == 0


def with_alho_at(x, y, **changes):
    lab = support.scene("u06-sleep")
    return replace(lab, people=(lab.people[0], (*lab.people[1][:3], x, y, *lab.people[1][5:])), **changes)


def test_u06_the_chosen_spot_reaches_as_many_foes_as_it_can_without_the_casters_own_side():
    engine, _, _ = battle(with_alho_at(60, -2), *PARTY_FIRST, 8, 8, 1, 1, 1, 1)     # in the middle of the goblins
    play(engine, {"ralt": spell("SLEEP", cover=FOES)})
    inside = events(engine, "SPELL_CAST")[0].details["in_area"]
    assert "alho" not in inside and len(set(FOES) & set(inside)) == 2


def test_u06_his_own_side_is_caught_only_when_the_player_accepts_it():
    foes = support.scene("u06-sleep").foes
    corner = with_alho_at(50, 3, foes=foes[:1], bounds=((-40, -60), (60, 8)))       # every spot near Goblin 1 is near Alho
    engine, _, dice = battle(corner, *PARTY_FIRST, 1, 1, 1, 1, 1, 1)
    found = refused(engine, spell("SLEEP", cover=("goblin-1",)), "REACHES_OWN_SIDE", source=dice)
    assert found.asks and "reaches Goblin 1 also reaches Alho" in found.text
    refused(engine, spell("SLEEP", point_ft=(55.0, 0.0)), "REACHES_OWN_SIDE", source=dice)
    play(engine, {"ralt": spell("SLEEP", cover=("goblin-1", "alho"))})
    assert set(events(engine, "SPELL_CAST")[0].details["in_area"]) == {"goblin-1", "alho"}


def test_u06_who_leaves_the_light_before_the_magic_phase_is_left_out_and_the_others_are_still_reached():
    engine, _, _ = battle("u06-sleep", *FOES_FIRST, 1, 1, 1, 1, 1, 1)
    play(engine, {"ralt": spell("SLEEP", cover=FOES)}, moves=(MoveIntent("goblin-3", (76.0, -32.0, 0.0)),))
    assert not seen(engine, "goblin-3") and states(engine, "goblin-3") == []
    assert len(events(engine, "SPELL_CAST")) == 1 and states(engine, "goblin-1") == ["ASLEEP"]

    engine, _, _ = battle("u06-sleep", *FOES_FIRST)
    play(engine, {"ralt": spell("SLEEP", cover=("goblin-3",))}, moves=(MoveIntent("goblin-3", (76.0, -32.0, 0.0)),))
    assert "Ralt does not cast Sleep. Ralt no longer sees anyone there to reach with Sleep. The spell is not lost" in public(engine)
    assert engine.casting.ready("ralt") == ("Sleep",)


def test_u06_a_companion_who_steps_in_before_the_magic_phase_stops_the_casting_but_costs_no_spell():
    foes = support.scene("u06-sleep").foes
    corner = with_alho_at(20, 3, foes=foes[:1], bounds=((-40, -60), (60.5, 8.5)))
    engine, _, dice = battle(corner, *PARTY_FIRST)
    play(engine, {"ralt": spell("SLEEP", cover=("goblin-1",))}, moves=(MoveIntent("alho", (50.0, 3.0, 0.0)),))
    assert ("Ralt does not cast Sleep. Every spot where Sleep reaches Goblin 1 also reaches Alho. The spell is not lost"
            in public(engine)), public(engine)
    assert engine.casting.ready("ralt") == ("Sleep",) and dice.cursor == 2


def test_u06_a_spot_in_the_dark_or_out_of_sight_is_refused_and_an_unknown_kind_needs_a_ruling():
    engine, _, dice = battle("u06-sleep", *PARTY_FIRST)
    refused(engine, spell("SLEEP", point_ft=(100.0, 40.0)), "DESTINATION_NOT_SEEN", source=dice)
    refused(engine, spell("SLEEP", cover=("goblin-4",)), "TARGET_NOT_SEEN", source=dice)
    refused(engine, spell("SLEEP", cover=("goblin-1", "goblin-4")), "TARGET_NOT_SEEN", source=dice)     # not quietly dropped
    refused(engine, spell("SLEEP"), "PLACE_REQUIRED", source=dice)

    def unsettled(packet, answer):
        for k in answer["creatures"]:
            if k["kind_id"] == "ogre":
                k.update(can_be_affected=None, hit_dice=None)
    engine, _, dice = battle("u06-sleep", *PARTY_FIRST, model=RulesModel(change=unsettled))
    refused(engine, spell("SLEEP", cover=FOES), "SPELL_NEEDS_RULING", source=dice)


# ---- U07 the rules every spell shares --------------------------------------------------------------------------------------
ATTACK_RALT = {"orc-1": attack("ralt")}


@pytest.mark.parametrize("code, reason, words", [
    ("SHIELD", "SPELL_NOT_PREPARED", "Ralt knows Shield but has not prepared it."),
    ("CHARM_PERSON", "SPELL_NOT_KNOWN", "Charm Person is not in Ralt's spell book."),
    ("HOLD_PORTAL", "SPELL_NOT_SUPPORTED", "Hold Portal cannot be cast in combat yet."),
    ("READ_MAGIC", "SPELL_NOT_SUPPORTED", "Read Magic cannot be cast in combat yet."),
    ("FIREBALL", "UNKNOWN_SPELL", "Ralt knows no such spell.")])
def test_u07_what_is_not_ready_is_refused_without_a_model_call_or_a_loss(code, reason, words):
    engine, model, dice = battle("u07-rules", *PARTY_FIRST)
    assert refused(engine, spell(code), reason, source=dice).text == words and model.requests == []
    assert engine.casting.ready("ralt") == ("Sleep", "Magic Missile", "Magic Missile")


def test_u07_casting_can_be_switched_off_or_prevented_by_the_places_own_text():
    engine, model, dice = battle(support.scene("u07-rules", enabled=False), *PARTY_FIRST)
    refused(engine, spell("SLEEP", cover=FOES), "MAGIC_DISABLED", source=dice)
    assert model.requests == [] and engine.casting.menu("ralt")["can_cast"] == []
    engine, model, dice = battle("u07-silent-room", *PARTY_FIRST)
    assert "Something here prevents" in refused(engine, spell("SHIELD"), "CASTING_PREVENTED", source=dice).text
    assert model.requests[0]["in_force"] == [{"text_id": SILENT_ROOM.text_id, "text": SILENT_ROOM.text}]


def test_u07_hands_that_are_both_full_and_an_action_already_used_are_said_before_the_round():
    from aidm.bookkeeper.light_tools import LightToolbox, ToolRole
    from aidm.illumination.ledger import LightSeed, LightState
    torch = LightSeed("ralt-torch", "TORCH", "Torch", LightState.LIT, None, "ralt", None, None, frozenset({"expedition"}))
    engine, model, dice = battle(support.scene("u05-shield", lights=(torch,)), *PARTY_FIRST)
    found = refused(engine, spell("SHIELD"), "CASTING_PREVENTED", source=dice)
    assert found.text == "Ralt cannot cast now. Both of the caster's hands are full: Dagger, Torch."
    assert model.requests[0]["caster_facts"] == ["Both of the caster's hands are full: Dagger, Torch."]
    tools = LightToolbox(engine, role=ToolRole.PLAYER, actors=("ralt",), namespace="t")
    assert tools.call("drop_light", {"actor_id": "ralt", "source_id": "ralt-torch"}).accepted      # that is free
    assert engine.cast_refusal(spell("SHIELD")) is None
    assert [r["caster_facts"] for r in model.requests if r["task"] == "READ_SPELL"][1:] == [[]]
    done = tools.call("extinguish_light", {"actor_id": "ralt", "source_id": "ralt-torch"})
    assert done.accepted and done.consumed_action
    assert "already used this round's action on a light" in refused(engine, spell("SHIELD"), "ACTION_ALREADY_USED", source=dice).text


def test_u07_with_the_torch_from_the_ground_in_his_free_hand_he_cannot_cast_the_next_round():
    from aidm.bookkeeper.light_tools import LightToolbox, ToolRole
    engine, _, dice = battle("u02-light", *PARTY_FIRST)
    on_dagger = spell("LIGHT", way="on-an-object", target_id="ralt")
    assert engine.cast_refusal(on_dagger) is None
    tools = LightToolbox(engine, role=ToolRole.PLAYER, actors=("ralt",), namespace="t")
    assert tools.call("pick_up_light", {"actor_id": "ralt", "source_id": "spare-torch"}).accepted
    refused(engine, on_dagger, "ACTION_ALREADY_USED", source=dice)
    wait(engine, 1)
    assert refused(engine, on_dagger, "CASTING_PREVENTED").text == (
        "Ralt cannot cast now. Both of the caster's hands are full: Dagger, Spare torch.")


@pytest.mark.parametrize("dice, what", [((HIT, 1), ["IS_ATTACKED", "IS_DAMAGED", "IS_HIT"]), ((MISS,), ["IS_ATTACKED"])])
def test_u07_any_attack_before_the_magic_phase_spoils_the_casting_and_loses_the_spell_once(dice, what):
    """The owner's rule of 29 December: when the initiative is lost, an attack on the caster is enough, hit or miss."""
    engine, _, source = battle("u07-rules", *FOES_FIRST, *dice)
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW), **ATTACK_RALT}, moves=closes_in("orc-1"))
    lost, = events(engine, "SPELL_SPOILED")
    assert engine.casting.ready("ralt") == ("Sleep", "Magic Missile") and hp(engine, "orc-1") == 16
    assert lost.details["events"] == what and lost.details["spell"] == "MAGIC_MISSILE" and source.cursor == 2 + len(dice)
    assert "Ralt is interrupted while casting; Magic Missile is lost" in public(engine) and events(engine, "SPELL_CAST") == []


def test_u07_when_he_acts_first_the_attack_that_follows_comes_too_late_to_interrupt():
    engine, _, _ = battle("u07-rules", *PARTY_FIRST, 4, HIT, 1)
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW), **ATTACK_RALT}, moves=closes_in("orc-1"))
    assert hp(engine, "orc-1") == 11 and events(engine, "SPELL_SPOILED") == [] and events(engine, "MELEE_RESOLVED")


def test_u07_in_melee_he_cannot_begin_to_cast_and_keeps_the_spell():
    engine, _, _ = battle("u07-rules", *PARTY_FIRST)
    keep = spell("MAGIC_MISSILE", **KEEP)
    assert engine.cast_refusal(keep) is None
    play(engine, {}, moves=closes_in(only_walks=("orc-1",)))
    found = refused(engine, keep, "CASTER_ENGAGED_IN_MELEE")
    assert found.text == "Ralt is engaged in melee with Orc 1 and cannot concentrate on a spell."
    assert engine.casting.ready("ralt") == ("Sleep", "Magic Missile", "Magic Missile")
    engine._hp["orc-1"] = 0                                                       # nobody holds him any more
    assert engine.cast_refusal(keep) is None


def test_u07_a_foe_that_reaches_him_first_without_an_attack_stops_the_casting_but_costs_no_spell():
    engine, _, dice = battle("u07-rules", *FOES_FIRST)
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="goblin-1", **NOW)}, moves=closes_in(only_walks=("orc-1",)))
    assert ("Ralt does not cast Magic Missile. Ralt is engaged in melee with Orc 1 and cannot concentrate on a spell. "
            "The spell is not lost") in public(engine)
    assert engine.casting.ready("ralt") == ("Sleep", "Magic Missile", "Magic Missile") and dice.cursor == 2


def test_u07_a_foe_nobody_sees_never_gives_itself_away_before_the_round():
    dark = support.scene("u02-light")
    engine, _, _ = battle(replace(dark, prepared=("SHIELD",), lights=dark.lights[1:2],
                                  foes=((*dark.foes[0][:3], 5, 0, *dark.foes[0][5:]),)), *PARTY_FIRST)
    assert not seen(engine, "orc-1") and engine.cast_refusal(spell("SHIELD")) is None
    play(engine, {"ralt": spell("SHIELD")})
    line, = [x for x in public(engine) if "does not cast" in x]
    assert "engaged in melee and cannot concentrate" in line and "Orc" not in line
    assert engine.casting.ready("ralt") == ("Shield",)


def test_u07_one_free_hand_is_enough():
    engine, model, _ = battle("u05-shield", *PARTY_FIRST)                         # a dagger in one hand, nothing in the other
    assert engine.cast_refusal(spell("SHIELD")) is None and model.requests[0]["caster_facts"] == []


def test_u07_one_creature_named_in_the_wrong_field_is_understood_and_not_asked_for_again():
    engine, _, _ = battle("u01-charm", *PARTY_FIRST, 2)
    play(engine, {"ralt": spell("CHARM_PERSON", cover=("orc-1",))})
    assert states(engine, "orc-1") == ["CHARMED"]
    assert engine.cast_refusal(spell("CHARM_PERSON", cover=("orc-1", "orc-3"))) is not None        # two are a real question
    engine, _, _ = battle("u06-sleep", *PARTY_FIRST, 1, 1, 1, 1, 1, 1)
    play(engine, {"ralt": spell("SLEEP", target_id="goblin-1")})
    assert "goblin-1" in events(engine, "SPELL_CAST")[0].details["in_area"]


def test_u07_what_begins_before_the_magic_phase_stops_a_casting_but_not_the_memory_of_it():
    """Nothing hit him, yet he can no longer act: he never began, so he keeps the spell."""
    engine, _, _ = battle("u07-rules", *PARTY_FIRST, *PARTY_FIRST, 4)
    declare(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW)})
    asleep = support.STATES["asleep"]
    from aidm.bookkeeper.effects import EffectProposal
    from aidm.combat.conditions import EffectCriteria
    engine.apply_effect(EffectProposal("gas", "ASLEEP", "ralt", EffectCriteria(asleep.text_id, asleep.version, asleep.text), "t",
                                       duration_seconds=10, handled_elsewhere=settled("asleep")), "gas-1")
    settle(engine, {})
    assert events(engine, "INCAPACITATED_SKIP")[0].actor_id == "ralt" and events(engine, "SPELL_CAST") == []
    assert engine.casting.ready("ralt") == ("Sleep", "Magic Missile", "Magic Missile")
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW)})      # and casts it a round later
    assert hp(engine, "orc-1") == 11


def test_u07_a_target_that_is_gone_before_the_magic_phase_leaves_the_spell_unspent():
    engine, _, _ = battle(support.scene("u07-rules", foes=(
        support.scene("archer").foes[1], *support.scene("u07-rules").foes[2:])), *PARTY_FIRST)
    order = spell("MAGIC_MISSILE", target_id="goblin-1", **NOW)
    declare(engine, {"ralt": order})
    engine._hp["goblin-1"] = 0
    settle(engine, {})
    lost, = events(engine, "SPELL_NOT_CAST")
    assert lost.details["reason"] == "TARGET_GONE" and lost.details["spell_spent"] is False
    assert "Ralt does not cast Magic Missile. Goblin 1 is no longer in the fight. The spell is not lost" in public(engine)
    assert engine.casting.ready("ralt") == ("Sleep", "Magic Missile", "Magic Missile")


def test_u07_the_magic_phase_comes_after_missiles_and_before_melee_for_each_side_in_turn():
    engine, _, _ = battle(beside_alho("archer", prepared=("MAGIC_MISSILE",)), *PARTY_FIRST, 4, MISS, MISS, MISS)
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW), "goblin-1": shoot("ralt"), "orc-1": attack("alho")})
    kinds = [e.kind for e in engine.journal() if e.kind in ("SPELL_CAST", "MISSILE_RESOLVED", "MELEE_RESOLVED")]
    assert kinds == ["SPELL_CAST", "MISSILE_RESOLVED", "MELEE_RESOLVED"]          # the party's magic, then the foes' phases


def test_u07_in_a_tie_missiles_come_first_then_all_magic_together_then_melee():
    lab = support.scene("archer")
    aside = (*lab.foes[1][:3], -30, -20, *lab.foes[1][5:])                          # an archer with a clear shot at Alho
    fixture = rival_caster(replace(lab, foes=(lab.foes[0], aside)), "MAGIC_MISSILE")
    ralt = replace(fixture.casting.casters[0], prepared=support.build(support.scene(
        "u05-shield", prepared=("MAGIC_MISSILE",))).casting.casters[0].prepared)
    fixture = replace(fixture, casting=replace(fixture.casting, casters=(ralt, *fixture.casting.casters[1:])))
    engine, _, dice = battle("archer", *TIE, MISS, 6, 6, MISS, fixture=fixture)
    engine._hp["orc-1"], engine._hp["ralt"] = 7, 7                                 # each would fall to the other's missile
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW), "goblin-1": shoot("alho"),
                  "orc-1": spell("MAGIC_MISSILE", by="orc-1", target_id="ralt", **NOW)})
    assert (hp(engine, "ralt"), hp(engine, "orc-1")) == (0, 0)                     # neither came first
    assert [e.kind for e in engine.journal() if e.kind in ("MISSILE_RESOLVED", "SPELL_CAST")] == [
        "MISSILE_RESOLVED", "SPELL_CAST", "SPELL_CAST"]
    assert engine.casting.ready("ralt") == () == engine.casting.ready("orc-1")


def two_casters(name, own, other, other_id="orc-1"):
    """The lab battle with these spells for Ralt and for one more combatant."""
    fixture = rival_caster(name, *other) if other_id == "orc-1" else support.build(support.scene(name))
    from aidm.combat.casting import CasterSetup
    from aidm.combat.spell_lab import prepared, spellbook
    casters = [replace(c, prepared=prepared("ralt", own)) if c.actor_id == "ralt" else c for c in fixture.casting.casters]
    if other_id != "orc-1":
        casters.append(CasterSetup(other_id, 1, spellbook(other_id), prepared(other_id, other)))
    return replace(fixture, casting=replace(fixture.casting, casters=tuple(casters)))


def test_u07_in_a_tie_nothing_lasting_begins_on_a_caster_who_falls_at_the_same_moment():
    engine, _, _ = battle("u05-shield", *TIE, 6, fixture=two_casters("u05-shield", ("SHIELD",), ("MAGIC_MISSILE",)))
    engine._hp["ralt"] = 7
    play(engine, {"ralt": spell("SHIELD"), "orc-1": spell("MAGIC_MISSILE", by="orc-1", target_id="ralt", **NOW)})
    assert hp(engine, "ralt") == 0 and states(engine, "ralt") == [] and engine.casting.ready("ralt") == ()
    assert not any("takes effect" in line for line in public(engine)) and engine.snapshot()["status"] != "NEEDS_RULING"


def test_u07_a_foe_struck_down_by_two_spells_at_once_falls_once():
    engine, _, _ = battle("u05-shield", *TIE, 6, 6, fixture=two_casters("u05-shield", ("MAGIC_MISSILE",), ("MAGIC_MISSILE",), "alho"))
    engine._hp["orc-1"] = 7
    both = dict(target_id="orc-1", **NOW)
    play(engine, {"ralt": spell("MAGIC_MISSILE", **both), "alho": spell("MAGIC_MISSILE", by="alho", **both)})
    rows = events(engine, "SPELL_RESOLVED")
    assert [r.details["fell"] for r in rows] == [True, False] and hp(engine, "orc-1") == 0


def test_u07_the_same_command_never_casts_twice():
    engine, _, dice = battle("u07-rules", *PARTY_FIRST, 4)
    targets = declare(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW)})
    d = engine.next_decision()
    command = CombatCommand("once", engine.session_id, "ralt", d.version, d.token, "CAST", "orc-1")
    assert d.actor_id == "ralt" and d.allowed_targets == ("orc-1",)
    for wrong in (replace(command, target_id="goblin-1"), replace(command, kind="ATTACK_MELEE"), replace(command, kind="RELEASE")):
        with pytest.raises(CombatError):
            engine.submit(wrong)
    assert dice.cursor == 2 and engine.casting.ready("ralt") == ("Sleep", "Magic Missile", "Magic Missile")
    engine.submit(command)
    after = everything(engine)
    with pytest.raises(CombatError):
        engine.submit(command)
    assert everything(engine) == after
    d, after = engine.next_decision(), everything(engine)       # nor may its number stand for somebody else's action
    with pytest.raises(CombatError, match="Duplicate command"):
        engine.submit(CombatCommand("once", engine.session_id, d.actor_id, d.version, d.token, engine.declared_action(d.actor_id)))
    assert everything(engine) == after and dice.cursor == 3 and hp(engine, "orc-1") == 11 and targets["ralt"] == "orc-1"


def test_u07_the_phases_are_the_same_where_nobody_can_move():
    """A stationary battle with bows in it uses the older phase cursor: every phase is opened once for both sides."""
    from aidm.combat.missile import CoverFact, MissileScene
    lab = support.build(beside_alho("archer", prepared=("MAGIC_MISSILE",)))
    still = replace(lab, movement_allowances=None, missile_scene=None, profile=replace(lab.profile, stationary_fixture=True))
    arrows = MissileScene((("goblin-1", "shortbow", 20),), (CoverFact("goblin-1", "ralt", 0),))
    engine, _, _ = battle("archer", *PARTY_FIRST, 4, MISS, fixture=still,
                          missile_context_factory=lambda definition, fixture: (None, arrows))
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW), "orc-1": attack("alho")})
    assert [(e.kind, e.phase) for e in engine.journal() if e.kind in ("SPELL_CAST", "MELEE_RESOLVED")] == [
        ("SPELL_CAST", "MAGIC"), ("MELEE_RESOLVED", "MELEE")]
    opened = [e.phase for e in engine.journal() if e.kind == "PHASE_CHECKPOINT" and e.round_index == 1]
    assert opened == [p for p in ("MONSTER_NPC_MORALE", "MOVEMENT", "MISSILE", "MAGIC", "MELEE") for _ in range(2)], opened


def test_u07_a_battle_without_spell_orders_refuses_a_cast_command():
    from aidm.combat.test.test_engine import make_engine
    engine, _ = make_engine((6, 3))
    d = engine.next_decision()
    with pytest.raises(CombatError, match="No verified spell order"):
        engine.submit(CombatCommand("c", engine.session_id, d.actor_id, d.version, d.token, "CAST", None))


def test_u07_missing_dice_pause_the_fight_and_spend_nothing():
    engine, _, dice = battle("u07-rules", *PARTY_FIRST)
    declare(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW)})
    d = engine.next_decision()
    with pytest.raises(CombatError, match="dice unavailable"):
        engine.submit(CombatCommand("c", engine.session_id, "ralt", d.version, d.token, "CAST", "orc-1"))
    assert engine.casting.ready("ralt") == ("Sleep", "Magic Missile", "Magic Missile") and hp(engine, "orc-1") == 16
    assert engine.next_decision() is None and engine.snapshot()["status"] == "NEEDS_RULING"


def test_u07_casting_is_the_whole_action_without_a_weapon_a_move_or_a_missing_detail():
    engine, _, dice = battle("u07-rules", *PARTY_FIRST)
    order = spell("MAGIC_MISSILE", target_id="orc-1", **NOW)
    before = everything(engine)
    with pytest.raises(CombatError, match="no movement"):
        declare(engine, {"ralt": order}, moves=(MoveIntent("ralt", (0.0, -10.0, 0.0)),))
    with pytest.raises(UnsupportedRule, match="names no weapon"):
        engine.preflight_attack("ralt", "CAST", "dagger")
    with pytest.raises(UnsupportedRule, match="cannot cast"):
        engine.preflight_attack("alho", "CAST", None)
    intents = tuple(engine.preflight_attack(a, "CAST" if a == "ralt" else "HOLD", None,
                                            provenance="EXPLICIT" if a in ("ralt", "alho") else "AGENT") for a in engine._actors)
    with pytest.raises(UnsupportedRule, match="exactly its own details"):
        engine.accept_managed_round(intents, dict.fromkeys(engine._actors), original_text="t", correlation_id="t")
    assert everything(engine) == before and dice.cursor == 0


def test_u07_a_battle_with_an_incomplete_magic_setup_is_never_offered():
    fixture = support.build(support.scene("archer"))
    with pytest.raises(NotPlayable, match="complete setup"):
        replace(fixture, casting=replace(fixture.casting, kind_of=fixture.casting.kind_of[:-1]))
    with pytest.raises(NotPlayable, match="Authored arrows"):
        replace(fixture, movement_allowances=None)
    with pytest.raises(SpellError):
        replace(fixture.casting, creatures=fixture.casting.creatures[:1])         # somebody's kind is not described
    engine, _, _ = battle("u05-shield", *PARTY_FIRST)
    with pytest.raises(SpellError, match="effect desk"):
        engine.casting.attach(engine)                                              # one desk serves one battle, once


def test_u07_the_end_of_the_fight_hands_over_what_was_spent_and_what_is_left():
    engine, _, _ = battle(support.scene("u07-rules", foes=support.scene("u07-rules").foes[1:2]), *PARTY_FIRST, 6)
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="goblin-1", **NOW)})
    assert engine.snapshot()["outcome"] is not None
    settled, = events(engine, "SPELLS_SETTLED")
    assert settled.details["casters"]["ralt"] == {
        "spent": ["ralt.prepared.2"], "still_prepared": ["ralt.prepared.1", "ralt.prepared.3"], "resource_version": 1,
        "source": "SYNTHETIC_BOOKKEEPER_TEST_ONLY"}
    assert engine.casting.ready("ralt") == ("Sleep", "Magic Missile") and settled.public_message is None


def test_what_an_opponent_has_drawn_is_not_told():
    """The five B1 battles draw Ralt's spells (aidm/test/test_reviewed_casting.py). The journal keeps any draw; players read theirs."""
    fixture = support.build(scene("u03-missile"))
    ralt, rival = fixture.casting.casters
    engine, _, _ = battle(None, fixture=replace(fixture, casting=replace(fixture.casting, already_cast=(), casters=(
        replace(ralt, drawn=1), replace(rival, drawn=1)))))
    assert [(e.actor_id, e.details["prepared"]) for e in events(engine, "SPELLS_PREPARED")] == [
        ("ralt", ["Magic Missile"]), ("rival", ["Shield"])]
    assert public(engine) == ["Ralt has prepared Magic Missile"]
    assert not events(battle("u03-missile")[0], "SPELLS_PREPARED"), "where nothing is drawn there is no news"
