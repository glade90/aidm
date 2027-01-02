"""AIDM-DES-001.4.2 — every roll of a combat is written out with each modifier and its source (BON's findings of 1 January 2027).

The numbers come from real fights in the lab battles; the lines are read as the journal panel shows them.
"""
from dataclasses import replace
import random
import re

import pytest

from aidm.combat import calculation
from aidm.combat.calculation import armour_now, equation, modifier
from aidm.combat.dice import FixedRollSource
from aidm.combat.save_agent import CombatSaveResolver, parse_save
from aidm.combat.session import CombatSessionService
from aidm.combat.state import AbilityValue, Origin
from aidm.combat.test.spell_support import *
from aidm.combat.test import spell_support as support
from aidm.combat.test.test_spell_casting import NOW, closes_in, near, rival_caster
from aidm.dm.combat_queries import _render_statistic, facts_for
from aidm.movement import MoveIntent
from aidm.saving_throws import SaveCategory, SaveGuidance

HIT, MISS = 20, 1


def strong(actor):
    return replace(actor, ability_scores=(*(a for a in actor.ability_scores if a.name != "STR"), AbilityValue("STR", 16)))


def journal(engine, *, referee=True):
    """{kind: the entries of that kind} as the journal panel gets them, with the referee's lines or without."""
    found = {}
    for row in CombatSessionService._public_events(engine, 0, referee=referee)[0]:
        found.setdefault(row["kind"], []).append(row)
    return found


# ---- how a roll is written -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("dice, faces, modifiers, total, text", [
    ("d20", [12], [], 12, "d20 12"),
    ("d20", [19], [modifier(-1, "a ward")], 18, "d20 19 − 1 (a ward) = 18"),
    ("d20", [10], [modifier(2, "Strength"), modifier(-1, "a ward")], 11, "d20 10 + 2 (Strength) − 1 (a ward) = 11"),
    ("2d6", [3, 4], [], 7, "2d6 3 + 4 = 7"),
    ("d4", [1], [modifier(-3, "Strength")], 0, "d4 1 − 3 (Strength) = −2, counts as 0"),
    ("d4", [2], [modifier(-2, "Strength")], 0, "d4 2 − 2 (Strength) = 0"),
    ("d20", [19], [], 18, "d20 19 − 1 (source not recorded) = 18")])       # never again a sum that is silently wrong
def test_a_roll_is_written_with_every_modifier_and_an_honest_sum(dice, faces, modifiers, total, text):
    assert equation(dice, faces, modifiers, total) == text


def test_a_source_the_players_do_not_know_is_left_out_of_their_line_but_its_number_is_not():
    parts = [modifier(1, "the chieftain's presence", known=False), modifier(-1, "a ward")]
    assert equation("d20", [9], parts, 9, everything=False) == "d20 9 + 1 − 1 (a ward) = 9"


def test_every_saving_throw_category_has_its_printed_name():
    assert set(calculation.SAVES) == {c.value for c in SaveCategory}


# ---- attacks ----------------------------------------------------------------------------------------------------------------
def test_the_protection_that_lowers_a_roll_is_shown_with_its_number_and_its_name():
    """BON read "d20 19 + 0 = 18": the −1 was applied and not shown."""
    engine, _, _ = battle(near("u04-protection"), *PARTY_FIRST, 19, 1)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL"), "orc-1": attack("ralt")}, moves=closes_in("orc-1"))
    for referee in (False, True):
        blow, = journal(engine, referee=referee)["MELEE_RESOLVED"]
        assert blow["calculations"] == ["d20 19 − 1 (Protection from Evil) = 18 against armour class 9", "damage d6 1"]
        assert blow.get("referee") == (["needs 10 against armour class 9 (normal): hits"] if referee else None)


def test_a_character_reads_the_sum_of_an_attack_and_only_the_referee_what_it_needed():
    engine, _, _ = battle("u07-rules", *PARTY_FIRST, 15, 3)
    engine._actors["ralt"] = strong(engine._actors["ralt"])
    play(engine, {"ralt": attack("orc-1")}, moves=(MoveIntent("ralt", (25.0, 0.0, 0.0), approach_target="orc-1"),))
    assert journal(engine, referee=False)["MELEE_RESOLVED"][0]["calculations"] == [
        "d20 15 + 2 (Strength) = 17", "damage d4 3 + 2 (Strength) = 5"]
    assert journal(engine)["MELEE_RESOLVED"][0]["referee"] == ["needs 14 against armour class 6 (normal): hits"]


def test_how_strong_an_opponent_is_stays_with_the_referee():
    engine, _, _ = battle(near("u05-shield"), *PARTY_FIRST, 12, 3)
    engine._actors["orc-1"] = replace(strong(engine._actors["orc-1"]), origin=Origin.CHARACTER, class_level_ref="human.fighter.1")
    play(engine, {"orc-1": attack("ralt")}, moves=closes_in("orc-1"))
    blow, = journal(engine)["MELEE_RESOLVED"]
    assert blow["calculations"] == ["d20 12 + 2 = 14 against armour class 9", "damage d6 3 + 2 = 5"]
    assert blow["referee"][1:] == ["+2 comes from: Strength", "+2 comes from: Strength"]


def test_an_attack_nobody_saw_is_only_in_the_referees_journal():
    dark = support.scene("u02-light")
    unseen = replace(dark, lights=dark.lights[1:2], foes=((*dark.foes[0][:3], 5, 0, *dark.foes[0][5:]),))
    engine, _, _ = battle(unseen, *PARTY_FIRST, 15, 3)
    play(engine, {"orc-1": attack("ralt")})
    assert "MELEE_RESOLVED" not in journal(engine, referee=False)
    hidden, = journal(engine)["MELEE_RESOLVED"]
    assert hidden["text"] == "(not told to the players) Orc 1 → Ralt" and "calculations" not in hidden
    assert hidden["referee"] == ["d20 15 against armour class 9", "damage d6 3", "needs 10 against armour class 9 (normal): hits"]


# ---- the armour class that is in force ---------------------------------------------------------------------------------------
def blows(engine, round_index=None):
    """{'MISSILE' or 'MELEE': (the players' line, the referee's line)} of the attacks on Ralt."""
    return {r["phase"]: (r["calculations"][0], r["referee"][0]) for kind in ("MISSILE_RESOLVED", "MELEE_RESOLVED")
            for r in journal(engine).get(kind, ()) if round_index in (None, r["round"])}


def in_words(engine):
    """(what the DM answers, what the map card shows) about Ralt's armour class."""
    rows = facts_for(engine.player_query_actors(), party_side=engine._party, pending_actor=None, allowed_targets=(), round_index=1)
    card = next(c for c in engine.geoviewer_scene()["combatants"] if c["actor_id"] == "ralt")["details"]
    return _render_statistic(rows["stat:ralt:ac"]), card["armor_class"], card["armor_class_now"]


ARROWS_AND_BLOWS = {"goblin-1": shoot("ralt"), "orc-1": attack("ralt")}


def test_behind_a_shield_each_attack_meets_its_own_armour_class_until_it_runs_out():
    """Battle U05 as BON plays it: 2 against arrows and 4 against the axe for four rounds, then 9 again against both."""
    engine, _, _ = battle("u05-shielded", *[x for _ in range(5) for x in (*PARTY_FIRST, 12, 12, 1)][:14], *PARTY_FIRST, 12, 1, 12, 1)
    told = "4 against hand-to-hand attacks, 2 against missiles (Shield)"
    assert in_words(engine) == (f"Ralt: AC = 9. In force now: {told}.", 9, told)
    play(engine, ARROWS_AND_BLOWS, moves=closes_in("orc-1"))
    assert blows(engine, 1) == {
        "MISSILE": ("d20 12 + 1 (short range) = 13 against armour class 2 (Shield)",
                    "needs 17 against armour class 2 (Shield; normally 9): misses"),
        "MELEE": ("d20 12 against armour class 4 (Shield)", "needs 15 against armour class 4 (Shield; normally 9): misses")}


def test_when_the_shield_has_ended_his_own_armour_class_is_back():
    engine, _, _ = battle("u05-shielded", *(PARTY_FIRST * 4), *PARTY_FIRST, 12, 1, 12, 1)
    support.wait(engine, 3)
    assert states(engine, "ralt") == ["SHIELDED"]
    support.wait(engine, 1)
    assert states(engine, "ralt") == [] and "Ralt: Shielded ends" in public(engine)
    assert journal(engine)["EFFECT_EXPIRED"][0]["referee"] == ["its time has run out"]
    assert in_words(engine) == ("Ralt: AC = 9. This is the recorded final AC; no additional adjustments are applied.", 9, None)
    play(engine, ARROWS_AND_BLOWS, moves=closes_in("orc-1"))
    assert blows(engine, 5) == {
        "MISSILE": ("d20 12 + 1 (short range) = 13 against armour class 9", "needs 10 against armour class 9 (normal): hits"),
        "MELEE": ("d20 12 against armour class 9", "needs 10 against armour class 9 (normal): hits")}


def test_two_protections_at_once_change_different_numbers_and_both_are_named():
    """A Shield gives an armour class, it takes nothing from the roll. Protection from Evil takes 1 from the roll."""
    lab = near("archer", prepared=("SHIELD", "PROTECTION_FROM_EVIL"))
    engine, _, _ = battle(lab, *PARTY_FIRST, *PARTY_FIRST, MISS, *PARTY_FIRST, 18, 1, 15)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")})
    play(engine, {"ralt": spell("SHIELD"), "goblin-1": shoot("ralt")})
    play(engine, ARROWS_AND_BLOWS, moves=closes_in("orc-1"))
    assert blows(engine, 3) == {
        "MISSILE": ("d20 18 + 1 (short range) − 1 (Protection from Evil) = 18 against armour class 2 (Shield)",
                    "needs 17 against armour class 2 (Shield; normally 9): hits"),
        "MELEE": ("d20 15 − 1 (Protection from Evil) = 14 against armour class 4 (Shield)",
                  "needs 15 against armour class 4 (Shield; normally 9): misses")}


def test_an_armour_class_better_than_the_shields_stays_in_force_and_keeps_its_name():
    lab = near("archer")
    engine, _, _ = battle(replace(lab, people=((*lab.people[0][:6], 3, *lab.people[0][7:]), *lab.people[1:])), *PARTY_FIRST, 12, 12)
    play(engine, {"ralt": spell("SHIELD"), **ARROWS_AND_BLOWS}, moves=closes_in("orc-1"))
    assert blows(engine)["MELEE"] == ("d20 12 against armour class 3", "needs 16 against armour class 3 (normal): misses")
    assert blows(engine)["MISSILE"][0].endswith("against armour class 2 (Shield)")
    assert in_words(engine)[2] == "2 against missiles (Shield)" == armour_now(engine.armour_class_in_effect("ralt"))


# ---- saving throws and the dice of a spell ----------------------------------------------------------------------------------
@pytest.mark.parametrize("face, outcome, result, told", [
    (15, "needs 16: fails", "result: Charmed", "(not told to the players) Ralt → Orc 3"),
    (16, "needs 16: succeeds", "result: no effect", "Orc 3 withstands Charm Person")])
def test_a_spells_saving_throw_is_recorded_from_its_category_to_its_result(face, outcome, result, told):
    engine, _, _ = battle("u01-charm", *PARTY_FIRST, face)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-3")})
    row, = journal(engine)["SPELL_RESOLVED"]
    assert (row["text"], row["referee"]) == (told, [f"Orc 3's saving throw against Rods, Staves, or Spells: d20 {face}, {outcome}", result])
    spoken = str(journal(engine, referee=False))
    assert "saving throw" not in spoken and "needs" not in spoken                     # the players see what happens, not why


def test_no_saving_throw_is_said_as_plainly_as_one():
    engine, _, _ = battle("u01-charm", *PARTY_FIRST)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="skeleton-1")})
    assert journal(engine)["SPELL_RESOLVED"][0]["referee"] == [
        "cannot be affected, so no saving throw: Judged from its recorded facts.", "result: no effect"]
    engine, _, _ = battle("u03-missile", *PARTY_FIRST, 4)
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="orc-1", **NOW)})
    row, = journal(engine)["SPELL_RESOLVED"]
    assert row["calculations"] == ["damage d6 4 + 1 (Magic Missile) = 5"]
    assert row["referee"] == ["result: 5 damage (no saving throw is made)"]


@pytest.mark.parametrize("faces, line, result", [
    ((15,), "d20 15, needs 15: succeeds", "result: no effect"), ((14, 4), "d20 14, needs 15: fails", "result: 5 damage")])
def test_the_throw_that_a_shield_grants_against_a_missile_names_the_shield(faces, line, result):
    engine, _, _ = battle("u03-missile", *PARTY_FIRST, *faces)
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="rival", **NOW)})
    assert journal(engine)["SPELL_RESOLVED"][0]["referee"] == [
        f"Rival's saving throw against Rods, Staves, or Spells, granted by Shield: {line}", result]


def test_a_bonus_on_a_saving_throw_is_shown_with_the_spell_it_comes_from_and_a_player_reads_his_own_throws():
    fixture = rival_caster(support.scene("archer", prepared=("PROTECTION_FROM_EVIL", "SHIELD")), "MAGIC_MISSILE")
    engine, _, _ = battle("archer", *PARTY_FIRST, *PARTY_FIRST, *PARTY_FIRST, 14, fixture=fixture)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")})
    play(engine, {"ralt": spell("SHIELD")})
    play(engine, {"orc-1": spell("MAGIC_MISSILE", by="orc-1", target_id="ralt", **NOW)})
    assert journal(engine, referee=False)["SPELL_RESOLVED"][-1]["calculations"] == [
        "Ralt's saving throw against Rods, Staves, or Spells, granted by Shield: "
        "d20 14 + 1 (Protection from Evil) = 15, needs 15: succeeds"]


@pytest.mark.parametrize("face, outcome, what", [(15, "fails", "goes on"), (16, "succeeds", "ends")])
def test_a_later_throw_against_a_spell_is_recorded_like_the_first(face, outcome, what):
    engine, _, _ = battle("u01-charm", *PARTY_FIRST, 2, face)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-3")})
    effect, = engine.effects.conditions.active_effects()
    engine.make_later_save(effect.instance_id, "a-month-later")
    row, = journal(engine)["SPELL_SAVE_REPEATED"]
    assert row["referee"] == [f"Orc 3's saving throw against Rods, Staves, or Spells: d20 {face}, needs 16: {outcome}", f"Charm Person {what}"]
    assert "SPELL_SAVE_REPEATED" not in journal(engine, referee=False)


def test_the_dice_of_sleep_who_it_reached_and_how_long_it_lasts():
    engine, _, _ = battle("u06-sleep", *PARTY_FIRST, 3, 4, 1, 2, 3, 4)
    play(engine, {"ralt": spell("SLEEP", cover=("goblin-1", "goblin-2", "goblin-3"))})
    cast, = journal(engine)["SPELL_CAST"]
    assert cast["referee"] == [
        "uses up Sleep; still prepared: none", "Hit Dice of creatures: 2d8 3 + 4 = 7",
        "affects Goblin 2, Goblin 3, Goblin 1, Goblin 4; in the area and not affected: Skeleton 1 (cannot be affected), "
        "Ogre 1 (not enough Hit Dice left)", "Asleep lasts 4d4 1 + 2 + 3 + 4 = 10 turns"]
    assert "Goblin 4" not in str(journal(engine, referee=False))


@pytest.mark.parametrize("who, shown", [("alho", True), ("orc-1", False)])
def test_any_saving_throw_of_a_combat_rule_enters_the_same_journal_once(who, shown):
    """What a monster's breath or poison will use: nothing about the line belongs to a spell."""
    engine, _, _ = battle("u04-protection", 9)

    class Policy:
        def propose_saving_throw(self, context):
            return parse_save('{"status": "SAVE", "actor_id": "%s", "category": "DRAGON_BREATH", "source_rule_ref": "synthetic.breath",'
                              ' "reason": "In the cloud", "modifiers": [{"amount": 2, "source_id": "synthetic.breath",'
                              ' "reason": "behind a pillar"}]}' % who, context)
    asked = dict(request_id="b-1", correlation_id="c-1", event="a cloud of breath", allowed_actor_ids=(who,),
                 guidance=(SaveGuidance("synthetic.breath", "Everybody in the cloud makes a saving throw; +2 behind a pillar."),))
    resolver = CombatSaveResolver(engine, Policy())
    receipt = resolver.resolve(**asked).receipt
    assert resolver.resolve(**asked).receipt is receipt                                 # a repeated request is not journalled again
    name = engine._actors[who].display_name
    line = (f"{name}'s saving throw against Dragon Breath: d20 9 + 2 (behind a pillar) = 11, needs {receipt.threshold.target}: "
            + ("succeeds" if receipt.success else "fails"))
    row, = journal(engine)["SAVING_THROW"]
    assert row["referee"] == ["for: a cloud of breath"] if shown else row["referee"] == [line, "for: a cloud of breath"]
    players = journal(engine, referee=False).get("SAVING_THROW", [])
    assert [p["calculations"] for p in players] == ([[line]] if shown else [])
    told, _ = calculation.lines(events(engine, "SAVING_THROW")[0], {who: name}, {"ralt", "alho"})
    assert told == ([line] if shown else [])                                            # whoever asks for the players' lines


# ---- nothing is ever unexplained ---------------------------------------------------------------------------------------------
class AnyDice(FixedRollSource):
    """Every die as it falls, from a fixed seed."""
    def __init__(self, seed):
        super().__init__((1,))
        self.rng, self.thrown = random.Random(seed), 0

    @property
    def cursor(self):
        return self.thrown

    def roll_sequence(self, sides):
        from aidm.combat.dice import SourceFace
        faces = tuple(SourceFace(self.rng.randint(1, n), self.thrown + i) for i, n in enumerate(sides))
        self.thrown += len(sides)
        return faces


ROLL = re.compile(r"d(?P<sides>\d+) (?P<face>\d+)(?P<parts>(?: [+−] \d+(?: \([^)]+\))?)*)(?: = (?P<total>−?\d+))?(?:, counts as 0)?"
                  r"(?: against armour class (?P<ac>\d+)(?: \((?P<from>[^)]+)\))?)?$")


def added_up(line):
    """What a reader gets when he adds the line up himself: (the sum, the armour class it met, where that comes from)."""
    read = ROLL.match(line.removeprefix("damage "))
    total = int(read["face"]) + sum((-1 if sign == "−" else 1) * int(n) for sign, n in re.findall(r"([+−]) (\d+)", read["parts"]))
    assert read["total"] is None and not read["parts"] or int(read["total"].replace("−", "-")) == total, line
    return total, read["ac"] and int(read["ac"]), read["from"]


def test_in_whole_fights_the_lines_add_up_and_agree_with_what_happened():
    """Sixty fights behind a Shield that runs out, with dice as they fall: nobody finds a sum, an armour class or a verdict wrong."""
    seen = set()
    for seed in range(60):
        engine, _, _ = battle("u05-shielded", roll_source_factory=lambda: AnyDice(seed))
        for who in ("ralt", "orc-1"):
            engine._actors[who] = strong(engine._actors[who])
        for n in range(6):
            if engine.snapshot()["outcome"] or len({a for a in ("ralt", "orc-1", "goblin-1") if not engine._is_dead(a)}) < 3:
                break
            near_him = engine._in_contact("orc-1", "ralt")
            play(engine, {**ARROWS_AND_BLOWS, **({"ralt": attack("orc-1")} if near_him else {})},
                 moves=() if near_him else closes_in("orc-1"))
        rows = [(e, r) for e in engine.journal() for k in ("MELEE_RESOLVED", "MISSILE_RESOLVED") if e.kind == k
                for r in journal(engine)[k] if r["seq"] == e.seq]
        for e, row in rows:
            total, ac, source = added_up(row["calculations"][0])
            against_ralt = e.details["target_id"] == "ralt"
            shielded = against_ralt and e.round_index <= 4
            expected = (2 if e.kind == "MISSILE_RESOLVED" else 4) if shielded else 9 if against_ralt else None
            assert (ac, source) == (expected, "Shield" if shielded else None), row
            needed = int(re.match(r"needs (\d+) ", row["referee"][0])[1])
            verdict = "hits" if total >= needed else "misses"
            assert row["referee"][0].endswith(": " + verdict) and f" {verdict} " in row["text"], row
            if verdict == "hits":
                assert max(0, added_up(row["calculations"][1])[0]) == e.details["damage"]
            seen.add((e.kind, against_ralt, shielded, verdict))
        assert "source not recorded" not in str(rows)
    assert len(seen) >= 9                                                                # every case came up, hit and miss
