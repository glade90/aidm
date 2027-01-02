"""AIDM-DES-001.4.2 — a spell reading is used only when every quotation, number and creature in it is proven."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
import json
from threading import Barrier, Event

import pytest

from aidm.combat.effect_rules import SharedInterpreter
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.spell_lab import KINDS, SILENT_ROOM, SPELLS
from aidm.combat.spell_rules import (SCHEMA, CreatureKind, Guidance, Lasts, SpellError, SpellReader, SpellUnavailable, parse)
from aidm.combat.test.spell_support import RulesModel
from aidm.evaluation.spells import CASTABLE, GUIDANCE, STATES, correct_reply, question, state_text
from aidm.prompt_registry import proposed_instructions
from aidm.saving_throws import SaveCategory


def edited(code, change, **asked):
    q = question(code, **asked)
    reply = deepcopy(correct_reply(q))
    change(reply)
    return parse(json.dumps(reply), q)


def way(reply, n=0):
    return reply["ways"][n]


def result(reply, n=0, m=0):
    return reply["ways"][n]["results"][m]


# ---- what a correct reading becomes ----------------------------------------------------------------------------------------
def test_each_of_the_six_spells_is_read_into_what_python_will_carry_out():
    read = {c: parse(json.dumps(correct_reply(question(c))), question(c)) for c in CASTABLE}
    assert set(read) == {"CHARM_PERSON", "LIGHT", "MAGIC_MISSILE", "PROTECTION_FROM_EVIL", "SHIELD", "SLEEP"}
    now, later = read["MAGIC_MISSILE"].ways
    assert (now.results[0].damage, now.results[0].missiles, now.save) == ((1, 6, 1), 1, None)
    assert later.results[0].release_way == now.way and later.results[0].lasts == Lasts(1, 0, 0, 0, "TURN")       # RI-002
    sleep, = read["SLEEP"].ways
    assert (sleep.area_radius_ft, sleep.pool, sleep.save) == (22.5, (2, 8), None)                               # HR-001
    assert sleep.results[0].lasts == Lasts(0, 0, 4, 4, "TURN") and sleep.results[0].kill_weapons == ("dagger", "longsword")
    kinds = read["SLEEP"].creatures
    assert [kinds[k].hit_dice for k in ("goblin", "wolf", "ogre")] == [1, 2, 4]                                 # 1-1, 2+2, 4+1
    assert not kinds["skeleton"].can_be_affected and not kinds["living-statue"].can_be_affected
    charm, = read["CHARM_PERSON"].ways
    assert charm.save is SaveCategory.RODS_STAVES_SPELLS and charm.harmful and read["CHARM_PERSON"].creatures["orc"].saves_again == "MONTH"
    eyes = read["LIGHT"].way("at-the-eyes")
    assert [(r.when, r.kind, r.on, r.light_radius_ft) for r in eyes.results] == [
        ("SAVE_FAILS", "STATE", "TARGET", None), ("SAVE_FAILS", "LIGHT", "TARGET", 15), ("SAVE_SUCCEEDS", "LIGHT", "BEHIND_TARGET", 15)]
    assert eyes.results[0].lasts == Lasts(6, 1, 0, 0, "TURN")
    assert read["PROTECTION_FROM_EVIL"].classes["ENCHANTED"] == {k: k == "living-statue" for k in KINDS}
    assert all(r.spoiled_by.keys() == {"IS_ATTACKED", "IN_MELEE"} and r.barred is None for r in read.values())


def test_a_text_of_the_place_and_a_protection_of_the_target_are_read_too():
    asked = question("SHIELD", in_force=(SILENT_ROOM,))
    assert parse(json.dumps(correct_reply(asked)), asked).barred == "Nobody can speak here"
    asked = question("MAGIC_MISSILE", protections=(STATES["shielded"], STATES["protected"]))
    guards = parse(json.dumps(correct_reply(asked)), asked).protections
    assert set(guards) == {"casting-guidance.shielded"} and guards["casting-guidance.shielded"].each_missile


@pytest.mark.parametrize("text, count", [("1", 1), ("1-1", 1), ("3+1", 3), ("4+1", 4), (" 2 + 2 ", 2), ("10", 10),
                                         ("1/2", None), ("0", None), ("special", None), (None, None)])
def test_hit_dice_are_counted_without_what_is_added_or_taken_away(text, count):
    assert CreatureKind("x", "X", text, "").counted_hit_dice == count


def test_a_creature_whose_hit_dice_cannot_be_counted_needs_a_ruling_not_a_guess():
    odd = CreatureKind("rat", "Rat", "1/2", "A normal animal.")
    asked = question("SLEEP", creatures=(odd,))
    reply = correct_reply(asked)
    assert parse(json.dumps(reply), asked).creatures["rat"].can_be_affected is None


# ---- every fault is named, and nothing unproven is used -----------------------------------------------------------------------
STATE = "casting-guidance."
FAULTS = [
    ("CHARM_PERSON", lambda r: way(r)["saving_throw"].update(passage="saves against magic"), "not copied exactly"),
    ("CHARM_PERSON", lambda r: way(r).update(saving_throw=None), "without a saving throw every result is ALWAYS"),
    ("CHARM_PERSON", lambda r: result(r).update(when="ALWAYS"), "say what the saving throw decides"),
    ("CHARM_PERSON", lambda r: result(r).update(state_id="casting-guidance.asleep"), "unknown state_id"),
    ("CHARM_PERSON", lambda r: result(r).update(later_save="Python made this up entirely."), "not copied exactly from the state's text"),
    ("CHARM_PERSON", lambda r: r["creatures"][0].update(saves_again=None), "say when it saves again"),
    ("CHARM_PERSON", lambda r: r["creatures"].pop(), "answer for every supplied kind, in order"),
    ("CHARM_PERSON", lambda r: r["creatures"].reverse(), "answer for every supplied kind, in order"),
    ("CHARM_PERSON", lambda r: r["hit_dice_limit"].update(dice=2, passage="creatures of 6 Hit Dice or more are not"), "does not contain the number 2"),
    ("LIGHT", lambda r: result(r)["lasts"].update(amount=12), "does not contain the number 12"),
    ("LIGHT", lambda r: result(r)["light"].update(size_ft=60), "does not contain the number 60"),
    ("LIGHT", lambda r: result(r).update(settled_here=[]), "settled_here must list what the state says about the light"),
    ("LIGHT", lambda r: result(r).update(on="CASTER"), "does not fit the aim PLACE"),
    ("LIGHT", lambda r: result(r).update(lasts=None), "a LIGHT needs its duration"),
    ("LIGHT", lambda r: result(r).update(light=None), "LIGHT uses exactly these fields: light, state_id"),
    ("LIGHT", lambda r: way(r, 1).update(way="at-a-place"), "list each way once"),
    ("LIGHT", lambda r: way(r).update(way="At a place!"), "small letters and hyphens"),
    ("LIGHT", lambda r: result(r, 2, 0).update(on="BEHIND_TARGET"), "only a light can be behind the target"),
    ("MAGIC_MISSILE", lambda r: result(r)["damage"].update(dice=2), "does not contain the dice 2d6"),
    ("MAGIC_MISSILE", lambda r: result(r)["damage"].update(plus=2), "does not contain the number 2"),
    ("MAGIC_MISSILE", lambda r: result(r).update(missiles=0), "not a usable number of missiles"),
    ("MAGIC_MISSILE", lambda r: result(r).update(lasts=result(r, 1)["lasts"]), "damage does not last"),
    ("MAGIC_MISSILE", lambda r: result(r, 1).update(release_way="keep-ready"), "release_way must name the way"),
    ("MAGIC_MISSILE", lambda r: result(r, 1)["lasts"].update(unit="ROUND"), "the duration in force is 1 turn"),
    ("MAGIC_MISSILE", lambda r: way(r, 1).update(harmful=True), "harms no other creature"),
    ("MAGIC_MISSILE", lambda r: r["protections"].append(dict(text_id="x", saving_throw=None, each_missile=True)), "answer for every supplied protection"),
    ("PROTECTION_FROM_EVIL", lambda r: r["classes"].clear(), "answer for every supplied class, in order"),
    ("PROTECTION_FROM_EVIL", lambda r: r["classes"][0].update(kind_ids=["dragon"]), "unknown kind_id"),
    ("PROTECTION_FROM_EVIL", lambda r: way(r).update(aim="CREATURE"), "reaches nothing beyond the caster"),
    ("PROTECTION_FROM_EVIL", lambda r: result(r).update(lasts=None), "the duration in force is 6 turn"),
    ("SHIELD", lambda r: r.update(spoiled_by=[]), "which event interrupts a casting"),
    ("SHIELD", lambda r: r["spoiled_by"].append(dict(r["spoiled_by"][0])), "say, once each"),
    ("SHIELD", lambda r: r.update(cannot_cast_now=dict(text_id="nowhere", passage="nothing", reason="x")), "that prevents the casting"),
    ("SHIELD", lambda r: result(r).update(settled_here=["armour"]), "quote the whole sentence"),
    ("SHIELD", lambda r: way(r).update(results=[]), "a way does something"),
    ("SLEEP", lambda r: way(r).update(area=None), "the area in force is a circle with a radius of 22.5 ft"),
    ("SLEEP", lambda r: way(r)["area"].update(measure="DIAMETER"), "the area in force is a circle with a radius of 22.5 ft"),
    ("SLEEP", lambda r: way(r)["area"].update(size_ft=40, passage="40' x 40'"), "the area in force is a circle"),
    ("SLEEP", lambda r: way(r)["hit_dice"].update(dice=3), "does not contain the dice 3d8"),
    ("SLEEP", lambda r: result(r)["killing_blow"].update(weapon_ids=["vorpal-sword"]), "unknown weapon_id"),
    ("SLEEP", lambda r: next(k for k in r["creatures"] if k["kind_id"] == "ogre").update(hit_dice=5), "its recorded Hit Dice count as 4"),
    ("SLEEP", lambda r: r["hit_dice_limit"].update(dice=2, passage="2d8 Hit Dice, 2 more"), "it has more Hit Dice than the limit"),
    ("SLEEP", lambda r: r["hit_dice_limit"].update(still_affected=False), "creature 'ogre': it has more Hit Dice than the limit"),
]


@pytest.mark.parametrize("code, change, fault", FAULTS, ids=[f"{c}-{n}" for n, (c, _, _) in enumerate(FAULTS)])
def test_a_faulty_reading_is_refused_and_the_fault_is_named(code, change, fault):
    with pytest.raises(SpellError) as refused:
        edited(code, change)
    assert fault in str(refused.value), refused.value


def test_a_reading_keeps_the_words_of_the_text_when_the_model_copied_them_with_a_slip():
    """The refusals of the live check of 30 December 2026: a capital letter, a full stop, one small word."""
    def slips(r):
        r["hit_dice_limit"]["passage"] = "Living creatures of 4+1 Hit Dice or less."
        way(r)["results"][0]["settled_here"] = ["one blow with an edged weapon can kill the sleeper, however many hit points it has"]
        r["spoiled_by"][0]["passage"] = "any attack on a caster before then interrupts casting"
    reading = edited("SLEEP", slips)
    assert reading.spoiled_by["IS_ATTACKED"] == "Any attack on the caster before then interrupts the casting"
    text = STATES["asleep"].text
    assert all(s in text for s in reading.ways[0].results[0].settled_here)


def test_a_duration_may_be_proven_by_the_column_that_prints_it():
    def as_long_as_the_spell(r):
        for n in (0, 1):
            result(r, 2, n)["lasts"]["passage"] = "until the spell ends"
    assert {r.lasts for r in edited("LIGHT", as_long_as_the_spell).way("at-the-eyes").results} == {Lasts(6, 1, 0, 0, "TURN")}
    with pytest.raises(SpellError, match="does not contain the number 9"):
        edited("LIGHT", lambda r: result(r, 2, 0)["lasts"].update(amount=9, passage="until the spell ends"))


def test_the_size_of_a_light_given_again_as_an_area_changes_nothing():
    size = dict(size_ft=30, measure="DIAMETER", passage="Light in a 30'-diameter volume")
    assert edited("LIGHT", lambda r: way(r).update(area=size)).ways == edited("LIGHT", lambda r: None).ways


@pytest.mark.parametrize("named", [None, "casting-guidance.casting"])
def test_the_rule_may_be_quoted_for_a_fact_that_prevents_casting_and_the_player_hears_the_fact(named):
    full = "Both of the caster's hands are full."
    asked = question("SHIELD", caster_facts=(full,))
    reply = correct_reply(asked)
    reply["cannot_cast_now"] = dict(text_id=named, passage="a caster whose hands are both full cannot", reason="No free hand")
    assert parse(json.dumps(reply), asked).barred_by_fact == full
    free = question("SHIELD")
    with pytest.raises(SpellError, match="that prevents the casting"):          # without such a fact nothing prevents it
        parse(json.dumps({**correct_reply(free), "cannot_cast_now": reply["cannot_cast_now"]}), free)
    reply["cannot_cast_now"]["text_id"] = "nowhere"
    with pytest.raises(SpellError, match="that prevents the casting"):
        parse(json.dumps(reply), asked)


def test_all_faults_are_named_at_once_so_that_one_correction_can_mend_them():
    def spoil(r):
        way(r)["area"].update(size_ft=99)
        way(r)["hit_dice"].update(sides=12)
        r["spoiled_by"].clear()
    with pytest.raises(SpellError) as refused:
        edited("SLEEP", spoil)
    assert str(refused.value).count(";") >= 3


@pytest.mark.parametrize("raw", ["", "[]", "{}", "null", '{"status":"OK","status":"OK"}', json.dumps({**correct_reply(question("SHIELD")), "extra": 1}),
                                 json.dumps({**correct_reply(question("SHIELD")), "ways": "none"}),
                                 json.dumps({**correct_reply(question("SHIELD")), "status": "MAYBE"}),
                                 json.dumps(correct_reply(question("SHIELD"))).replace('"amount": 2', '"amount": true')])
def test_a_reply_of_another_shape_is_never_a_reading(raw):
    with pytest.raises(SpellError):
        parse(raw, question("SHIELD"))


def test_a_light_of_half_a_foot_is_refused_because_the_light_desk_counts_whole_feet():
    asked = question("LIGHT")
    reply = correct_reply(asked)
    for w in reply["ways"]:
        for r in w["results"]:
            if r["light"]:
                r["light"].update(size_ft=15, passage="Light in a 30'-diameter volume")
    with pytest.raises(SpellError, match="counts whole feet"):
        parse(json.dumps(reply).replace("Light in a 30'-diameter volume", "15-ft"), question("LIGHT", texts=(*asked.texts, _plain("15-ft"))))


def _plain(text):
    from aidm.combat.spell_rules import RuleText
    return RuleText("test.plain", text, "1")


def test_the_schema_is_strict_enough_for_the_provider():
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False and node["required"] == list(node["properties"])
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)
    walk(SCHEMA)


@pytest.mark.parametrize("change", [lambda d: d["texts"].append(dict(d["texts"][0])),
                                    lambda d: next(t for t in d["texts"] if t["id"] == "charmed").update(caster_words=["the wizard"])])
def test_guidance_that_contradicts_itself_is_refused(change):
    from aidm.prompt_registry import proposed_fragment
    data = json.loads(proposed_fragment("CB-11", "casting_guidance"))
    change(data)
    with pytest.raises(SpellError, match="Invalid casting guidance"):
        Guidance.from_json(json.dumps(data))


# ---- asking ----------------------------------------------------------------------------------------------------------------
def reader(*faults, **options):
    model = RulesModel(*faults, **options)
    return SpellReader(model.policy(), instructions=proposed_instructions("CB-11"), guidance=GUIDANCE), model


def test_a_question_is_asked_once_and_another_circumstance_is_another_question():
    desk, model = reader()
    first = desk.read(question("SHIELD"))
    assert desk.read(question("SHIELD")) is first and len(model.requests) == 1
    desk.read(question("SHIELD", in_force=(SILENT_ROOM,)))
    desk.read(question("SHIELD", caster_level=2))
    assert len(model.requests) == 3 and "in_force" in model.requests[0]


def test_a_refused_reply_is_sent_back_with_its_faults_and_mended():
    wrong = correct_reply(question("SLEEP"))
    wrong["ways"][0]["hit_dice"]["dice"] = 3
    desk, model = reader(wrong)
    assert desk.read(question("SLEEP")).ways[0].pool == (2, 8)
    assert "3d8" in model.requests[1]["corrections_needed"] and json.loads(model.requests[1]["refused_reading"]) == wrong
    assert [r.attempt for r in desk.rejections] == [1]


def test_two_refused_replies_end_the_asking_until_a_new_battle():
    desk, model = reader("nonsense", "nonsense")
    for _ in range(3):
        with pytest.raises(SpellError):
            desk.read(question("SHIELD"))
    assert len(model.requests) == 2
    desk.ask_refused_again()
    assert desk.read(question("SHIELD")).ways[0].way == "shield"


def test_a_missing_rule_is_not_asked_for_twice():
    desk, model = reader({**correct_reply(question("SHIELD")), "status": "NEEDS_RULING", "reason": "The texts disagree"})
    with pytest.raises(SpellError, match="NEEDS_RULING: The texts disagree"):
        desk.read(question("SHIELD"))
    assert len(model.requests) == 1


def test_a_technical_failure_is_not_an_answer_and_may_be_tried_again():
    desk, model = reader(OSError("down"))
    with pytest.raises(SpellUnavailable):
        desk.read(question("SHIELD"))
    assert desk.read(question("SHIELD")).ways and len(model.requests) == 2


def test_the_request_carries_the_texts_the_rulings_and_the_approved_budget():
    sent = []
    desk, model = reader()
    policy = model.policy()
    transport = policy._transport
    policy._transport = lambda body, key, timeout: (sent.append((json.loads(body), timeout)), transport(body, key, timeout))[1]
    desk._policy = policy
    desk.read(question("SLEEP"))
    (wire, timeout), = sent
    packet = json.loads(wire["input"])
    assert wire["reasoning"] == {"effort": "low"} and wire["max_output_tokens"] == 4096 and timeout <= 15
    assert wire["instructions"] == proposed_instructions("CB-11") and wire["text"]["format"]["strict"] is True
    assert packet["spell"]["rules"] == SPELLS["SLEEP"].rules_markdown and "22.5 ft" in packet["rulings"][0]["text"]
    assert [t["text_id"] for t in packet["guidance"]] == [STATE + "casting", STATE + "sleep-victims"]
    assert [t["text_id"] for t in packet["states"]] == [STATE + "asleep"]


def test_on_the_live_connection_all_spells_are_read_at_the_same_time(monkeypatch):
    monkeypatch.setattr(OpenAIResponsesPolicy, "allows_parallel_planning", property(lambda self: True))
    model, together = RulesModel(), Barrier(3, timeout=5)

    def transport(body, key, timeout):
        together.wait()                                         # nobody is answered before all three have asked
        return model(body, key, timeout)
    policy = OpenAIResponsesPolicy(api_key="offline", model="offline", transport=transport)
    desk = SpellReader(policy, instructions=proposed_instructions("CB-11"), guidance=GUIDANCE)
    asked = [question(c) for c in ("SHIELD", "SLEEP", "LIGHT")]
    with desk.read_all(asked):
        pass
    assert all(desk.known(q) for q in asked) and len(model.requests) == 3


def test_what_cannot_be_read_ahead_stops_nothing_and_is_asked_again_when_it_is_needed(monkeypatch):
    for parallel in (False, True):
        monkeypatch.setattr(OpenAIResponsesPolicy, "allows_parallel_planning", property(lambda self: parallel))
        desk, model = reader(OSError("down"))
        with desk.read_all([question("SHIELD")]):
            pass
        assert desk.known(question("SHIELD")) is None and desk.read(question("SHIELD")).ways
        assert len(model.requests) == 2


def test_two_who_need_the_same_reading_at_once_cause_one_call():
    model, started, answer = RulesModel(), Event(), Event()

    def transport(body, key, timeout):
        started.set()
        assert answer.wait(5)
        return model(body, key, timeout)
    policy = OpenAIResponsesPolicy(api_key="offline", model="offline", transport=transport)
    desk = SpellReader(policy, instructions=proposed_instructions("CB-11"), guidance=GUIDANCE)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(desk.read, question("SHIELD"))
        assert started.wait(5)
        second = pool.submit(desk.read, question("SHIELD"))
        answer.set()
        assert first.result(5) is second.result(5) and len(model.requests) == 1


# ---- one reading of a condition text for a whole service ------------------------------------------------------------------------
def test_a_condition_text_is_read_once_for_all_battles_unless_it_depends_on_the_circumstances():
    asked = []

    class Interpreter:
        def interpret(self, subjects, vocabulary, circumstances):
            asked.append([s.effect_id for s in subjects])
            return {s.effect_id: (("rules of " + s.label,), ("LIGHT",) if s.label == "BLINDED" else ()) for s in subjects}
    shared, facts = SharedInterpreter(Interpreter()), {"SELF.X": "a fact"}

    def texts(*names, prefix):
        return tuple(replace(state_text(n), effect_id=f"{prefix}-{n}") for n in names)
    first = shared.interpret(texts("asleep", "blinded", prefix="one"), facts, {})
    second = shared.interpret(texts("asleep", "blinded", "charmed", prefix="two"), facts, {})
    assert first["one-asleep"] == second["two-asleep"] == (("rules of ASLEEP",), ())
    assert asked == [["one-asleep", "one-blinded"], ["two-blinded", "two-charmed"]]
    shared.interpret(texts("asleep", prefix="three"), {**facts, "SELF.Y": "another fact"}, {})
    assert asked[-1] == ["three-asleep"]                    # other facts can change what a rule may depend on
