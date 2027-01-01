"""AIDM-DES-001.4.2 — what BON's spell UAT of 1 January 2027 found, item by item, in the battles he plays.

How rolls, armour classes and saving throws are written out is in test_calculation.py.
"""
from dataclasses import replace
import json
from math import hypot

import pytest

from aidm.bookkeeper.effects import EffectProposal
from aidm.combat.casting import PreparationRefused
from aidm.combat.conditions import EffectCriteria
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat import casting, session
from aidm.combat.round_agent import MAGIC_NARRATION_TOKENS, CombatRoundAgent
from aidm.combat.spell_lab import BOW, SCENES
from aidm.combat.spell_rules import Guidance, SpellError, SpellReader, SpellUnavailable, parse
from aidm.combat.test.spell_support import *
from aidm.combat.test import spell_support as support
from aidm.combat.test.test_calculation import journal
from aidm.combat.test.test_charm_requests import swings
from aidm.combat.test.test_spell_casting import FOES, NOW, closes_in, near, refused, seen
from aidm.combat.test.test_spell_conversation import Table, cast, hold, plan
from aidm.evaluation import spells as evaluation
from aidm.evaluation.spells import correct_reply, question, settled
from aidm.movement import MoveIntent
from aidm.prompt_registry import proposed_fragment, proposed_instructions

HIT, MISS = 20, 1
PER_MISSILE, = settled("shielded")
KILLING_BLOW, = settled("asleep")


# ---- 1. Magic Missile: nothing of a rule gets lost between the two readers ---------------------------------------------------
def results(answer):
    return [r for w in answer["ways"] for r in w["results"]]


def leaves_out(code, *, times=99):
    """A model that forgets, this many times, to list what casting settles of this spell's lasting result."""
    left = [times]

    def change(packet, answer):
        if packet["spell"]["code"] == code and left[0] > 0:
            left[0] -= 1
            for r in results(answer):
                r.update(settled_here=[], killing_blow=None)
    return change


def handed_to_the_other_reader(model):
    return [s for r in model.requests if r["task"] == "INTERPRET_ACTIVE_EFFECTS" for e in r["effects"] for s in e["handled_elsewhere"]]


def test_the_battle_with_the_shielded_rival_starts_although_the_reading_leaves_the_sentence_out():
    """13:30:10 UTC on 1 January: CB-11 did not list the sentence, CB-10 had no words for it, and START answered 503."""
    model = RulesModel(change=leaves_out("SHIELD"))
    engine, _, _ = battle("u03-missile", *PARTY_FIRST, 15, model=model)
    assert states(engine, "rival") == ["SHIELDED"] and handed_to_the_other_reader(model) == [PER_MISSILE]
    assert [model.count(t) for t in ("READ_SPELL", "INTERPRET_ACTIVE_EFFECTS")] == [1, 1]          # and nobody is asked twice
    play(engine, {"ralt": spell("MAGIC_MISSILE", target_id="rival", **NOW)})
    row, = events(engine, "SPELL_RESOLVED")
    assert row.details["damage"] == 0 and [s["success"] for s in row.details["protection_saves"]] == [True]


@pytest.mark.parametrize("listed", [[], [PER_MISSILE], [PER_MISSILE.split(", and")[0]],
                                    ["Against missiles the shielded caster has armour class 2.", PER_MISSILE]],
                         ids=["nothing", "the sentence", "half of it", "a rule as well"])
def test_what_casting_carries_out_of_a_shield_does_not_depend_on_what_the_model_lists(listed):
    q = question("SHIELD")
    answer = correct_reply(q)
    answer["ways"][0]["results"][0]["settled_here"] = listed
    assert parse(json.dumps(answer), q).ways[0].results[0].settled_here == (PER_MISSILE,)


def test_only_what_the_owner_may_approve_is_marked_and_it_must_stand_in_the_text():
    raw = json.loads(proposed_fragment("CB-11", "casting_guidance"))
    assert {t["id"]: t["for_later_spells"] for t in raw["texts"] if "for_later_spells" in t} == {"shielded": [PER_MISSILE]}
    next(t for t in raw["texts"] if t["id"] == "shielded")["for_later_spells"] = ["Every spell bounces off the shielded caster."]
    with pytest.raises(SpellError, match="Invalid casting guidance"):
        Guidance.from_json(json.dumps(raw))


def test_a_reading_the_other_reader_cannot_use_is_asked_for_once_more_with_the_reason():
    """Sleep: the blow that kills a sleeper is the model's to find. Left out, it comes back with the other reader's own words."""
    model = RulesModel(change=leaves_out("SLEEP", times=1))
    engine, _, _ = battle("u06-sleep", *PARTY_FIRST, 3, 4, 1, 2, 3, 4, model=model)
    play(engine, {"ralt": spell("SLEEP", cover=FOES)})
    first, again = (r for r in model.requests if r["task"] == "READ_SPELL")
    assert first["corrections_needed"] == "" and first["refused_reading"] is None
    assert KILLING_BLOW in again["corrections_needed"] and "killing_blow" in again["corrections_needed"]
    assert all(r["killing_blow"] is None for r in results(json.loads(again["refused_reading"])))
    assert states(engine, "goblin-1") == ["ASLEEP"] and engine.casting.killing_blow("goblin-1", "longsword")[1] == KILLING_BLOW


def test_a_killing_blow_that_is_only_listed_and_not_given_is_not_lost_either():
    def only_listed(packet, answer):
        if packet["spell"]["code"] == "SLEEP" and not packet["corrections_needed"]:
            for r in results(answer):
                r.update(settled_here=[KILLING_BLOW], killing_blow=None)
    model = RulesModel(change=only_listed)
    engine, _, _ = battle("u06-sleep", *PARTY_FIRST, 3, 4, 1, 2, 3, 4, model=model)
    play(engine, {"ralt": spell("SLEEP", cover=FOES)})
    assert model.count("READ_SPELL") == 2 and engine.casting.killing_blow("goblin-1", "longsword")[1] == KILLING_BLOW


def test_a_later_saving_throw_that_succeeds_ends_the_charm_although_the_model_listed_that_sentence(monkeypatch):
    """Five of eight live readings of Charm Person listed it. On f10551a such a charm then never ended: nobody kept the rule."""
    monkeypatch.setitem(casting._INTERVAL_SECONDS, "DAY", 20)

    def lists_it(packet, answer):
        if packet["spell"]["code"] == "CHARM_PERSON":
            for r in results(answer):
                r["settled_here"] = [r["later_save"]]
    lab = support.scene("u01-charm")
    person = replace(lab, foes=tuple((*f[:2], "rival", *f[3:]) if f[0] == "orc-3" else f for f in lab.foes))
    model = RulesModel(change=lists_it)
    engine, _, _ = battle(person, *PARTY_FIRST, 2, *PARTY_FIRST, HIT, model=model)
    play(engine, {"ralt": spell("CHARM_PERSON", target_id="orc-3")})
    assert states(engine, "orc-3") == ["CHARMED"] and handed_to_the_other_reader(model) == []
    play(engine, {})
    assert states(engine, "orc-3") == [] and "Orc 3: Charmed ends" in public(engine)


def test_when_the_second_reading_is_no_better_the_spell_waits_for_a_ruling_and_is_kept():
    model = RulesModel(change=leaves_out("SLEEP"))
    engine, _, dice = battle("u06-sleep", *PARTY_FIRST, model=model)
    for _ in range(3):
        found = refused(engine, spell("SLEEP", cover=FOES), "SPELL_NEEDS_RULING", source=dice)
    assert found.text == "Sleep needs a ruling before it can be cast."
    assert model.count("READ_SPELL") == 2 and engine.casting.ready("ralt") == ("Sleep",)           # asked twice, not for ever


def test_without_an_answer_to_the_second_question_the_first_reading_stays_and_it_can_be_tried_again():
    q, model = question("SLEEP"), RulesModel()
    reader = SpellReader(model.policy(), instructions=proposed_instructions("CB-11"), guidance=support.GUIDANCE)
    held = reader.read(q)
    model.faults = [OSError("down")] * 2
    with pytest.raises(SpellUnavailable):
        reader.reconsider(q, "a reason")
    assert reader.read(q) is held
    model.faults = []
    assert reader.reconsider(q, "a reason") and reader.read(q) is not held
    assert not reader.reconsider(q, "the same reason")                                 # the third time it is refused
    with pytest.raises(SpellError, match="the same reason"):
        reader.read(q)
    reader.ask_refused_again()                                                          # a new battle
    assert reader.read(q).code == "SLEEP" and reader.reconsider(q, "a reason")          # with one more question of its own


def test_a_battle_whose_own_spell_needs_a_ruling_says_so_and_can_be_chosen_again():
    """Instead of '503 INTERNAL_ERROR': which spell, that nothing was started, and what to do."""
    ruling = {**correct_reply(question("SHIELD")), "status": "NEEDS_RULING", "reason": "Two texts disagree"}
    with pytest.raises(PreparationRefused, match="Shield needs a ruling before it can be cast"):
        battle("u03-missile", model=RulesModel(ruling))
    from fastapi.testclient import TestClient
    table = Table("u03-missile", [], model=RulesModel(ruling))
    with TestClient(table.app) as client:
        body = {"session_id": "s1", "combat": {"kind": "START", "fixture_id": table.fixture.fixture_id}}
        first = client.post("/api/turn", json=body).json()
        assert first["status"] == "BLOCKED" and first["combat"] is None and first["message"] == (
            "This battle could not be prepared. Shield needs a ruling before it can be cast. "
            "Nothing was started. Choose it again to have the spell read once more.")
        assert client.post("/api/turn", json=body).json()["combat"]["fixture_id"] == table.fixture.fixture_id


def test_the_live_check_hands_over_what_the_live_reading_hands_over():
    """On 30 December it handed over the reviewed sentence instead, and passed readings with which U03 could not start."""
    run = lambda **model: evaluation.evaluate(RulesModel(**model).policy(), proposed_instructions("CB-11"))
    report = run(change=leaves_out("SLEEP"))
    assert report["states"]["asleep"]["result"] == "ASKED FOR A RULING" and KILLING_BLOW in report["states"]["asleep"]["reason"]
    assert report["states"]["shielded"]["result"] == "PASS"
    assert run(change=leaves_out("SHIELD"))["states"]["shielded"]["result"] == "PASS"               # the host adds it now
    assert evaluation.handed_over(report["spells"], "asleep") == () and evaluation.handed_over({}, "asleep") is None


def test_of_several_results_with_one_text_the_live_check_hands_over_the_one_that_settles_least():
    q = question("LIGHT")
    answer = correct_reply(q)
    shines, = settled("magic-light")
    next(r for r in results(answer) if r["kind"] == "LIGHT")["settled_here"] = [shines, "It is not daylight."]
    row = {"LIGHT": {"reading": parse(json.dumps(answer), q)}}
    assert evaluation.handed_over(row, "magic-light") == (shines,)


# ---- 4. what magic prevents is said, and nothing is given away ---------------------------------------------------------------
def steps(engine, who, *, to):
    """That creature's 30 ft towards somebody, as the planner of 1 January sent the statue."""
    at = {n.entity_id: (n.x_ft, n.y_ft) for n in engine.spatial_provider.snapshot().nodes}
    (x, y), (tx, ty) = at[who], at[to]
    far = hypot(tx - x, ty - y)
    part = min(30.0, far - 5.0) / far
    return MoveIntent(who, (x + (tx - x) * part, y + (ty - y) * part, 0.0), approach_target=to)


KEPT = "Living statue 1 is kept from striking Ralt by Protection from Evil"
RULE = ("Ralt attacks, and part of Protection from Evil ends: “If the protected caster attacks anything in any way, hit or miss, "
        "enchanted creatures may strike the caster hand to hand from then on”")


def ward(engine, whom):
    """The same protection from another hand than Ralt's, on somebody who may be in melee already."""
    text = support.STATES["protected"]
    engine.effects.classify("ENCHANTED", {a: a == "statue-1" for a in engine._actors})
    engine.apply_effect(EffectProposal(f"ward-{whom}", "PROTECTED FROM EVIL", whom,
                                       EffectCriteria(text.text_id, text.version, text.text), "test"), f"ward-{whom}")


def protected_beside_the_statue():
    """BON's game: the statue is not offered Ralt, goes for Alho, and comes to a stop a step away from him."""
    engine, _, _ = battle("u04-protection", *PARTY_FIRST, *PARTY_FIRST)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")}, moves=(MoveIntent("statue-1", (24.0, -18.0, 0.0)),))
    play(engine, {"statue-1": attack("alho", "flail")}, moves=(steps(engine, "statue-1", to="alho"),))
    return engine


def test_the_players_read_why_the_statue_beside_him_does_not_strike():
    engine = protected_beside_the_statue()
    assert engine.point_facts("statue-1", "ralt")["distance_ft"] < 10 and not engine._in_contact("statue-1", "alho")
    assert KEPT in public(engine) and not any("no legal melee target" in line for line in public(engine))
    told, = journal(engine)["NO_LEGAL_MELEE_TARGET"]
    assert told["referee"] == ["meant to attack Alho: target not in contact",
                               "Protection from Evil protects Ralt: “Enchanted creatures cannot strike the protected caster hand to hand.”"]
    assert "referee" not in journal(engine, referee=False)["NO_LEGAL_MELEE_TARGET"][0]


def test_when_both_sides_act_at_once_it_is_said_once_with_the_reason_for_the_referee():
    engine, _, _ = battle(near("u04-protection"), *PARTY_FIRST, *TIE)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")})
    before = len(public(engine))
    play(engine, {}, moves=closes_in(only_walks=("statue-1",)))
    assert public(engine)[before:].count(KEPT) == 1
    assert journal(engine)["ACTION_HELD"][-1]["referee"][0].startswith("Protection from Evil protects Ralt: “")


def test_they_read_the_same_when_it_only_stands_there():
    engine, _, _ = battle(near("u04-protection"), *PARTY_FIRST, *PARTY_FIRST)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")}, moves=closes_in(only_walks=("statue-1",)))
    play(engine, {})
    assert public(engine).count(KEPT) == 2
    assert [r["text"] for r in journal(engine)["ACTION_HELD"] if r["round"] == 2] == [
        "Ralt holds position", "Alho holds position", "Orc 1 holds position", KEPT]


def test_when_his_own_attack_lets_it_strike_the_sentence_of_the_spell_says_so():
    engine, _, _ = battle(near("u04-protection"), *PARTY_FIRST, *PARTY_FIRST, MISS, *PARTY_FIRST, 15, 1)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")}, moves=closes_in(only_walks=("orc-1", "statue-1")))
    play(engine, {"ralt": attack("orc-1")})
    assert public(engine).count(RULE) == 1 and public(engine).index(RULE) > public(engine).index("Ralt misses Orc 1")
    play(engine, {"statue-1": attack("ralt", "flail")})
    blow = journal(engine)["MELEE_RESOLVED"][-1]
    assert blow["calculations"][0] == "d20 15 − 1 (Protection from Evil) = 14 against armour class 9"       # this part goes on
    assert blow["text"].startswith("Living statue 1 hits Ralt")


def test_neither_line_says_what_kind_of_creature_the_statue_is():
    engine = protected_beside_the_statue()
    about_it = " ".join(line for line in public(engine) if "statue" in line.lower()).lower()
    assert about_it and not any(w in about_it for w in ("enchanted", "magical", "weapon", "construct", "armour class"))
    shown = json.dumps(journal(engine, referee=False))
    assert "private_" not in shown and "Enchanted creatures" not in shown


def test_what_stands_in_the_dark_or_further_away_is_not_mentioned():
    dark = support.scene("u04-protection", lights=support.scene("u02-light").lights[2:3])           # one torch, far from Ralt
    engine, _, _ = battle(replace(dark, foes=((*dark.foes[1][:3], 5, 0, *dark.foes[1][5:]),)), *PARTY_FIRST, *PARTY_FIRST)
    assert not seen(engine, "statue-1")
    ward(engine, "ralt")
    play(engine, {})
    assert not any("statue" in line.lower() for line in public(engine))
    engine, _, _ = battle(near("u04-protection"), *PARTY_FIRST)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")})                                           # the statue is 30 ft away
    assert "Living statue 1 holds position" in public(engine) and KEPT not in public(engine)


def test_one_that_has_somebody_else_to_strike_is_not_said_to_be_kept_off():
    lab = support.scene("u04-protection")
    statue = (*lab.foes[1][:3], 0, 5, *lab.foes[1][5:])                                             # between Ralt and Alho
    engine, _, _ = battle(replace(lab, foes=(lab.foes[0], statue)), *PARTY_FIRST, *PARTY_FIRST)
    ward(engine, "ralt")
    assert engine.effect_denial("statue-1", "ATTACK_MELEE", "ralt") and engine._held_off_from("statue-1") == []
    play(engine, {})
    assert "Living statue 1 holds position" in public(engine)
    ward(engine, "alho")
    play(engine, {})
    assert "Living statue 1 is kept from striking Ralt and Alho by Protected from evil" in public(engine)


def test_a_protection_they_were_never_told_of_stays_unnamed():
    engine, _, _ = battle(near("u04-protection"), *PARTY_FIRST, *PARTY_FIRST, 19, 1)
    play(engine, {"ralt": spell("PROTECTION_FROM_EVIL")}, moves=closes_in(only_walks=("orc-1", "statue-1")))
    engine._effects_told.clear()
    before = len(public(engine))
    play(engine, {"orc-1": attack("ralt")})
    told = public(engine)[before:]
    assert "Living statue 1 is kept from striking Ralt by something unseen" in told
    blow, = journal(engine)["MELEE_RESOLVED"]
    assert blow["calculations"][0] == "d20 19 − 1 = 18 against armour class 9"
    assert blow["referee"] == ["needs 10 against armour class 9 (normal): hits", "−1 comes from: Protection from Evil"]
    assert "Protection" not in " ".join(told) + str(blow["calculations"])


@pytest.mark.parametrize("name, order, dice, line", [
    ("u02-light", dict(code="LIGHT", way="at-the-eyes", target_id="orc-1"), (15,), "Orc 1 cannot attack (blinded)"),
    ("u06-sleep", dict(code="SLEEP", cover=("goblin-1", "goblin-2", "goblin-3")), (3, 4, 1, 2, 3, 4), "Goblin 1 cannot act (asleep)")])
def test_a_foe_that_can_do_nothing_is_said_to_be_blinded_or_asleep(name, order, dice, line):
    engine, _, _ = battle(name, *PARTY_FIRST, *dice)
    play(engine, {"ralt": spell(**order)})
    assert line in public(engine)


def test_the_message_and_the_storyteller_get_the_explanation_and_never_the_referees_lines():
    lab = support.scene("u04-protection", already_cast=(spell("PROTECTION_FROM_EVIL"),))
    lab = replace(lab, foes=(lab.foes[0], (*lab.foes[1][:3], 0, -8, *lab.foes[1][5:])))             # a step away from him
    table = Table(lab, [plan(hold("ralt"), hold())], referee_journal=True)
    with table.open():
        out = table.say("Both hold.")
        assert f"✋ {KEPT}." in out["message"] and "Referee" not in out["message"] and "Enchanted creatures" not in out["message"]
        story, = table.svc._policy.calls
        assert KEPT in story and not any("Enchanted creatures" in e or "needs" in e for e in story)
        assert {"NO_LEGAL_MELEE_TARGET", "EFFECT_PASSAGE_SUSPENDED"} & set(session._MAGIC_EVENTS) == {"EFFECT_PASSAGE_SUSPENDED"}
        rows = {e["text"]: e for e in out["combat"]["new_log_entries"]}
        assert rows[KEPT]["referee"][0].startswith("Protection from Evil protects Ralt: “Enchanted creatures cannot strike")


def test_the_sentence_that_ends_a_part_of_the_protection_reaches_the_message_and_the_story():
    lab = support.scene("u04-protection", already_cast=(spell("PROTECTION_FROM_EVIL"),))
    lab = replace(lab, foes=((*lab.foes[0][:3], 20, 0, *lab.foes[0][5:]),))
    table = Table(lab, [plan(swings("orc-1", "ralt", "dagger"), hold())], dice=(MISS,))
    with table.open():
        out = table.say("Ralt walks up to Orc 1 and attacks it with his dagger. Alho holds.")
        assert f"{RULE}." in out["message"] and RULE in table.svc._policy.calls[0]


def test_without_the_operators_switch_the_page_gets_no_line_for_the_referee():
    table = Table("u01-charm", [plan(cast("CHARM_PERSON", "charm", "orc-3"), hold())], dice=(15,))
    with table.open():
        out = table.say("Ralt casts Charm Person at Orc 3. Alho holds.")
        rows = out["combat"]["new_log_entries"]
        assert all(r["referee"] == [] for r in rows) and "saving throw" not in json.dumps(out) and "not told" not in json.dumps(out)
    table = Table("u01-charm", [plan(cast("CHARM_PERSON", "charm", "orc-3"), hold())], dice=(15,), referee_journal=True)
    with table.open():
        out = table.say("Ralt casts Charm Person at Orc 3. Alho holds.")
        rows = out["combat"]["new_log_entries"]
        assert "not told" in json.dumps(rows) and "not told" not in out["message"] and "saving throw" not in out["message"]
        assert [r["referee"] for r in rows if r["kind"] == "SPELL_RESOLVED"] == [[
            "Orc 3's saving throw against Rods, Staves, or Spells: d20 15, needs 16: fails", "result: Charmed"]]


def test_the_storyteller_has_room_for_an_answer_in_a_battle_with_spells_and_only_there():
    """Four of BON's 68 stories were cut off at 250 tokens, among them the one about the statue."""
    sent = []

    def transport(body, key, timeout):
        sent.append(json.loads(body))
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "The statue halts."}]}]}
    agent = CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(api_key="offline", model="offline", transport=transport))
    for narrator in (agent, agent.narrator_of_magic()):
        assert narrator.narrate(verified_events=(KEPT,)) == "The statue halts."
    plain, magic = sent
    assert (plain.pop("max_output_tokens"), magic.pop("max_output_tokens")) == (250, MAGIC_NARRATION_TOKENS) and plain == magic

    class Chosen(support.NarrationPolicy):
        def narrator_of_magic(self):
            self.chosen = getattr(self, "chosen", 0) + 1
            return self
    for lab, times in (("u07-rules", 1), (None, 0)):
        policy = Chosen()
        fixture = support.build(support.scene("u07-rules"))
        table = Table("u07-rules", [plan(hold("ralt"), hold())], fixture=fixture if lab else replace(fixture, casting=None))
        table.svc._policy = policy
        with table.open():
            table.say("Both hold.")
        assert getattr(policy, "chosen", 0) == times and len(policy.calls) == 1


# ---- 6. room to cast ----------------------------------------------------------------------------------------------------------
SAFE_ROUNDS = {"u02-light": 2, "u03-missile": 2, "u04-protection": 1, "u05-shield": 2, "u06-sleep": 1}
ON_PURPOSE = {"u01-charm": "an orc in melee with Alho", "u01-charmed": "a charmed orc beside Alho", "u05-shielded": "blows against a Shield",
              "u07-rules": "interruption and melee", "u07-silent-room": "a room where nobody can cast"}


def test_every_battle_either_leaves_room_to_cast_or_says_what_it_is_for():
    names = {s.fixture_id.removeprefix("spell-lab-"): s for s in SCENES}
    assert set(names) == {*SAFE_ROUNDS, *ON_PURPOSE}
    for name, rounds in SAFE_ROUNDS.items():
        ralt, foes = names[name].people[0], names[name].foes
        assert not any(BOW in f[7:] for f in foes), name
        assert min(hypot(f[3] - ralt[3], f[4] - ralt[4]) for f in foes) > 30 * rounds + 5, name


@pytest.mark.parametrize("name, orders", [
    ("u02-light", (spell("LIGHT", way="on-an-object", target_id="ralt"), spell("LIGHT", way="on-an-object", target_id="alho"))),
    ("u03-missile", (spell("MAGIC_MISSILE", way="keep-ready"),) * 2), ("u04-protection", (spell("PROTECTION_FROM_EVIL"),)),
    ("u05-shield", (spell("SHIELD"), spell("PROTECTION_FROM_EVIL"))), ("u06-sleep", (spell("SLEEP", cover=FOES),))])
def test_he_casts_undisturbed_although_the_foes_act_first_every_time_and_run_at_him(name, orders):
    engine, _, _ = battle(name, *[x for n in range(len(orders)) for x in (*FOES_FIRST, *((1,) * 6 if name == "u06-sleep" else ()))])
    nearest = min((f for f in support.scene(name).foes), key=lambda f: hypot(f[3], f[4]))[0]
    for order in orders:
        play(engine, {"ralt": order}, moves=(steps(engine, nearest, to="ralt"),))
    assert len(events(engine, "SPELL_CAST")) == len(orders) and not events(engine, "SPELL_SPOILED") and not events(engine, "SPELL_NOT_CAST")


def test_the_places_for_the_limits_are_still_exact():
    engine, _, _ = battle("u02-light", *PARTY_FIRST)
    at = lambda who: engine.point_facts("ralt", who)
    assert at("orc-2")["distance_ft"] == 120.0 and 120 < at("orc-3")["distance_ft"] < 120.05
    assert all(at(o)["visible"] for o in ("orc-1", "orc-2", "orc-3")) and not any(seen(engine, o) for o in ("orc-4", "orc-5"))
    spot = at((75.0, 2.0, 0.0))
    assert spot["visible"] and spot["line_of_sight"]
    play(engine, {"ralt": spell("LIGHT", way="at-a-place", point_ft=(75.0, 2.0))})
    assert seen(engine, "orc-4") and not seen(engine, "orc-5") and at("orc-4")["line_of_sight"]     # 15.0 ft from it, and a hair more
    engine, _, _ = battle("u03-missile", *PARTY_FIRST)
    assert engine.point_facts("ralt", "orc-1")["distance_ft"] == 150.0 < engine.point_facts("ralt", "orc-2")["distance_ft"] < 150.01


# ---- 7. a spell in the book, a spell prepared, and the same one prepared twice --------------------------------------------------
def test_each_preparation_is_spent_by_itself_and_only_when_none_is_left_is_he_told_so():
    engine, _, _ = battle(support.scene("u03-missile", prepared=("MAGIC_MISSILE", "SHIELD", "MAGIC_MISSILE")),
                          *PARTY_FIRST, 4, *PARTY_FIRST, 4)
    order, left = spell("MAGIC_MISSILE", target_id="orc-1", **NOW), ["ralt.prepared.1", "ralt.prepared.2", "ralt.prepared.3"]
    for spent in ("ralt.prepared.1", "ralt.prepared.3"):
        assert engine.cast_refusal(order) is None
        play(engine, {"ralt": order})
        left.remove(spent)
        cast = events(engine, "SPELL_CAST")[-1].details
        assert cast["spend_receipt"]["command"]["instance_id"] == spent
        assert [p.instance_id for p in engine.casting._unspent("ralt")] == left
    assert [r["referee"][0] for r in journal(engine)["SPELL_CAST"]] == [
        "uses up Magic Missile; still prepared: Shield, Magic Missile", "uses up Magic Missile; still prepared: Shield"]
    assert refused(engine, order, "SPELL_NOT_PREPARED").text == "Ralt prepared Magic Missile twice, and has none left."
    assert engine.cast_refusal(spell("SHIELD")) is None
    book = engine.casting._casters["ralt"].book.known_keys
    assert {"MAGIC_MISSILE", "HOLD_PORTAL"} <= {k.code for k in book}                              # he still knows it, and more
    assert refused(engine, spell("LIGHT", way="on-an-object", target_id="ralt"), "SPELL_NOT_PREPARED").text == (
        "Ralt knows Light but has not prepared it.")


def test_a_preparation_lost_to_an_interruption_is_not_called_cast():
    engine, _, _ = battle(support.scene("u07-rules", prepared=("SLEEP",)), *FOES_FIRST, MISS)
    play(engine, {"ralt": spell("SLEEP", cover=FOES), "orc-1": attack("ralt")}, moves=closes_in("orc-1"))
    assert "Ralt is interrupted while casting; Sleep is lost" in public(engine)
    assert engine.cast_refusal(spell("SLEEP", cover=FOES)).text == "Ralt prepared Sleep once, and has none left."


def test_the_same_spell_prepared_three_times_is_counted_as_three():
    engine, _, _ = battle(support.scene("u02-light"), *(PARTY_FIRST * 3))
    for left in (("Light", "Light"), ("Light",), ()):
        play(engine, {"ralt": spell("LIGHT", way="at-a-place", point_ft=(75.0, 2.0))})
        assert engine.casting.ready("ralt") == left
    assert refused(engine, spell("LIGHT", way="at-a-place", point_ft=(75.0, 2.0)), "SPELL_NOT_PREPARED").text == (
        "Ralt prepared Light 3 times, and has none left.")
