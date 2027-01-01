"""AIDM-DES-001.4.2 — casting through the ordinary combat conversation: browser, DM, round planner, rules, browser.

The three models are scripted: what the conversation step and the round planner answer is written in each test, and the
spell texts are read by the reviewed double. They prove what the host does with such answers: what it offers, asks,
refuses, carries out and tells. Whether the live model gives such answers is for the short live run and BON's UAT.
"""
from contextlib import contextmanager
import json

import pytest
from fastapi.testclient import TestClient

from aidm.bookkeeper.test.test_light_completion_live import also_reported
from aidm.combat import party_plan
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.spell_lab import SCENES
from aidm.combat.party_plan import (MOVEMENT_SCHEMA, SPELL_MOVEMENT_SCHEMA, MovementOrder, PlanError, order_dict, parse_proposal,
                                    spell_plan_variant, validate_order)
from aidm.combat.test.spell_support import *
from aidm.combat.test import spell_support as support
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.test_party_plan import declare as send, start
from aidm.combat.test.test_read_only_queries import Transport as DMTransport, reply as dm_reply
from aidm.combat.test.test_target_reassessment import OfferedOptionsTransport
from aidm.config import load_config
from aidm.evaluation.spells import question
from aidm.web.app import create_chat_app

FOES = ["goblin-1", "goblin-2", "goblin-3"]


def cast(code, way=None, target=None, *, release=False, point=None, cover=(), spare=(), **fields):
    """A caster's row exactly as the planning model sends it."""
    return {**dict(actor_id="ralt", action="RELEASE" if release else "CAST", weapon_ref=None, target_id=target,
                   provenance="EXPLICIT", inherit_round=None, delay_source=None, approach=False, tactical_reason=None,
                   target_only=False, movement=None,
                   spell=dict(spell=code, way=way, point_ft=point, cover_ids=list(cover), spare_ids=list(spare))), **fields}


def hold(actor="alho", **fields):
    return {**order_dict(MovementOrder(actor, "HOLD", None, None, "EXPLICIT", None, None), movement_enabled=True), **fields}


def plan(*orders, ask=None):
    who, question = ask or (None, None)
    return {"status": "CLARIFY" if ask else "PLAN", "orders": list(orders), "clarify_actor": who, "message": question}


class Planner(OfferedOptionsTransport):
    """The player's plans are the scripted ones, in order; every other combatant holds. Keeps every request and schema."""

    def __init__(self, plans):
        super().__init__()
        self.plans, self.schemas = list(plans), []

    def __call__(self, body, key, timeout):
        wire = json.loads(body)
        ctx = json.loads(wire["input"])
        self.contexts.append(ctx)
        if ctx["request"]["operation"] == "HUMAN":
            self.schemas.append(wire["text"]["format"]["schema"])
            answer = self.plans.pop(0)
            if "spell_contract" in ctx:
                answer = {**answer, "orders": [{"spell": None, **o} for o in answer["orders"]]}
        else:
            answer = plan(*(order_dict(MovementOrder(r["actor_id"], "HOLD", None, None, "AGENT", None, None,
                                                     tactical_reason="Guards this place."), movement_enabled=True)
                            for r in ctx["actors"]))
            if "light_commands" in wire["text"]["format"]["schema"]["properties"]:
                answer["light_commands"] = []
            if "assessment" in wire["text"]["format"]["schema"]["properties"]:
                answer["assessment"] = None
        return {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(answer)}]}]}

    def asked(self, operation="HUMAN"):
        return [c for c in self.contexts if c["request"]["operation"] == operation]


class Table:
    """One lab battle behind the real web app."""

    def __init__(self, where, plans, *, dm=None, dice=(), model=None, spoken=("ralt", "alho"), fixture=None, **service):
        self.fixture = fixture or support.build(support.scene(where) if isinstance(where, str) else where)
        self.model, self.planner = model or RulesModel(), Planner(plans)
        self.dm = DMTransport([])
        self.dm.proposals = _Replies(dm, spoken)
        self.dice = support.FixedRollSource((*PARTY_FIRST, *dice))
        self.svc = support.CombatSessionService(
            whole_party=True, party_plan_agent=self.planner.agent(), conversation_agent=self.dm.agent(),
            intent_policy=support.NarrationPolicy(), roll_source_factory=lambda: self.dice, battle_fixtures=(self.fixture,),
            casting_host=self.model.host(), **service)
        self.app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(),
                                   combat_session_handler=self.svc)
        self.said = 0

    @contextmanager
    def open(self):
        with TestClient(self.app) as client:
            self.client = client
            self.view = start(client, self.fixture)
            yield self

    def say(self, text, *, speaker=None):
        self.said += 1
        self.dm.proposals.text = text
        d = self.view["next_decision"]
        body = {"session_id": "s1", "message": text, "correlation_id": f"corr-{self.said}",
                "combat": {"kind": "DECLARE", "encounter_id": self.view["encounter_id"], "decision_token": d["decision_token"],
                           "expected_encounter_version": self.view["state_version"], "client_action_id": f"d{self.said}",
                           "log_since_sequence": self.view["log_next_cursor"], "actor_id": d["actor_id"]}}
        if speaker:
            body["speaker_actor_id"] = speaker
        response = self.client.post("/api/turn", json=body)
        assert response.status_code == 200, response.text
        out = response.json()
        self.view = out.get("combat") or self.view
        return out

    @property
    def engine(self):
        return self.svc._sessions["s1"].engine

    def facts(self, n=-1):
        return json.loads(self.dm.calls[n]["input"])["facts"]


class _Replies:
    """The conversation step reports each of these characters with the whole utterance as its instruction."""

    def __init__(self, scripted, spoken):
        self.scripted, self.spoken, self.text = list(scripted or ()), spoken, ""

    def pop(self, _):
        if self.scripted:
            return self.scripted.pop(0)
        return {**dm_reply("ACTION"), "light_commands": [], "intent_updates": [also_reported(a, self.text) for a in self.spoken]}


# ---- the whole path --------------------------------------------------------------------------------------------------------
def test_a_spell_is_cast_from_ordinary_words_and_the_party_is_told_what_happened():
    table = Table("u06-sleep", [plan(cast("SLEEP", "sleep", cover=FOES), hold())], dice=(3, 4, 1, 2, 3, 4))
    with table.open():
        out = table.say("Ralt casts Sleep on the goblins. Alho holds.")
        message, engine = out["message"], table.engine
        assert out["status"] == "NEEDS_PLAYER_INPUT" and out["error"] is None and engine.round_index == 2
        assert [states(engine, f) for f in FOES] == [["ASLEEP"]] * 3 and engine.casting.ready("ralt") == ()
        for line in ("✨ Ralt casts Sleep at a spot 59 ft away.", "Goblin 1: Asleep takes effect.", "✋ Alho holds position."):
            assert line in message, message
        assert "goblin-4" not in json.dumps(out).casefold() and "Goblin 4" not in json.dumps(out)      # nobody saw it
        asked, = table.planner.asked()
        ralt, alho = asked["actors"]
        ready, = ralt["spells"]["can_cast"]
        assert (ready["spell"], ready["range_ft"], ready["ways"][0]["aim"]) == ("SLEEP", 240, "PLACE")
        assert ready["ways"][0]["reaches_creatures_within_ft"] == 22.5 and "spells" not in alho
        assert "goblin-4" not in json.dumps(asked) and asked["spell_contract"].startswith("SPELLS")
        assert table.planner.schemas == [SPELL_MOVEMENT_SCHEMA]
        facts = table.facts()
        assert facts["spell_contract"].startswith("SPELLS") and facts["actor:ralt"]["prepared_spells"] == ["Sleep"]
        assert facts["actor:ralt"]["spells_can_be_cast_now"] is True and "prepared_spells" not in facts["actor:alho"]
        table.planner.plans = [plan(hold("ralt"), hold())]
        table.say("Everybody holds.")
        assert table.facts()["actor:ralt"]["prepared_spells"] == []


@pytest.mark.parametrize("where, order, dice, lines, holder, state", [
    ("u01-charm", cast("CHARM_PERSON", "charm", "orc-1"), (15,), ("Ralt casts Charm Person at Orc 1", "Orc 1: Charmed takes effect"),
     "orc-1", ["CHARMED"]),
    ("u02-light", cast("LIGHT", "at-the-eyes", "orc-1"), (15,), ("Ralt casts Light at Orc 1", "Orc 1: Blinded takes effect"),
     "orc-1", ["BLINDED", "MAGIC LIGHT"]),
    ("u02-light", cast("LIGHT", "at-a-place", point=[75, 2]), (), ("Ralt casts Light at a spot 75 ft away",), "orc-4", []),
    ("u03-missile", cast("MAGIC_MISSILE", "release-at-once", "orc-1"), (4,), ("Magic Missile hits Orc 1 for 5 damage",), "orc-1", []),
    ("u04-protection", cast("PROTECTION_FROM_EVIL", "protect"), (), ("Ralt: Protected from evil takes effect",), "ralt",
     ["PROTECTED FROM EVIL"]),
    ("u05-shield", cast("SHIELD", "shield"), (), ("Ralt: Shielded takes effect",), "ralt", ["SHIELDED"]),
    ("u06-sleep", cast("SLEEP", "sleep", cover=FOES), (3, 4, 1, 2, 3, 4), ("Goblin 1: Asleep takes effect",), "goblin-1", ["ASLEEP"])])
def test_each_of_the_six_goes_from_the_players_words_to_the_players_log(where, order, dice, lines, holder, state):
    table = Table(where, [plan(order, hold())], dice=dice)
    with table.open():
        out = table.say("Ralt casts his spell. Alho holds.")
        assert all(line in out["message"] for line in lines), out["message"]
        assert states(table.engine, holder) == state and table.dice.cursor == 2 + len(dice)
        assert len(events(table.engine, "SPELL_CAST")) == 1 and out["combat"]["current_round"] == 2
        if where == "u02-light" and not dice:               # the new light also shows on the battlefield, with the foe in it
            assert "orc-4" in {c["actor_id"] for c in out["combat"]["geoviewer"]["combatants"]}
            assert "orc-5" not in json.dumps(out)


def test_a_spell_already_read_costs_no_further_call_in_the_round():
    table = Table("u06-sleep", [plan(cast("SLEEP", "sleep", cover=FOES), hold())], dice=(3, 4, 1, 2, 3, 4))
    with table.open():
        assert (table.model.count("READ_SPELL"), table.model.count("INTERPRET_ACTIVE_EFFECTS")) == (1, 1)     # at START
        table.say("Ralt casts Sleep on the goblins. Alho holds.")
        assert len(table.model.requests) == 2


# ---- only what is missing is asked for -------------------------------------------------------------------------------------
WITHOUT_TARGET = [plan(cast("CHARM_PERSON", "charm"), hold())]                       # the planner writes down what was said...
ASKS_ITSELF = [plan(hold(), ask=("ralt", "Which creature does Ralt aim Charm Person at?"))] * 2     # ...or insists on asking


@pytest.mark.parametrize("first", [WITHOUT_TARGET, ASKS_ITSELF])
def test_a_missing_target_is_asked_for_alone_and_nothing_starts(first):
    table = Table("u01-charm", [*first, plan(cast("CHARM_PERSON", "charm", "orc-1"))], dice=(2,))
    with table.open():
        out = table.say("Ralt casts Charm Person and Alho holds.")
        assert out["message"].endswith("Which creature does Ralt aim Charm Person at?") and "instead" not in out["message"]
        assert table.dice.cursor == 0 and events(table.engine, "SIDE_INITIATIVE") == []
        assert table.engine.casting.ready("ralt") == ("Charm Person",)
        assert [o.actor_id for o in table.svc._sessions["s1"].round_draft] == ["alho"]        # his order is kept
        table.dm.proposals.spoken = ("ralt",)
        out = table.say("Orc 1")
        assert states(table.engine, "orc-1") == ["CHARMED"] and "Alho holds position" in out["message"]
        *before, second = table.planner.asked()
        assert [(c["request"].get("repair_reason") or {}).get("code") for c in before] == [None, "SPELL_ORDER_REQUIRED"][:len(first)]
        assert second["clarification"]["actor_id"] == "ralt" and second["draft"][0]["actor_id"] == "alho"
        assert len(events(table.engine, "SPELL_CAST")) == 1 and table.engine.casting.ready("ralt") == ()


@pytest.mark.parametrize("first", [WITHOUT_TARGET, ASKS_ITSELF])
@pytest.mark.parametrize("claim", [dict(ordinary_attack=True, target_id="orc-3"), dict(target_alternatives=["orc-3", "orc-1"]),
                                   dict(ordinary_attack=True, target_id="orc-3", weapon_ref="dagger", weapon_quote="Orc 3")])
def test_the_answer_to_a_question_about_a_spell_is_never_taken_for_a_dagger_blow(claim, first):
    """The conversation step may see only "Orc 3" and call it an ordinary attack. The question it answers was about magic."""
    table = Table("u01-charm", [*first, plan(cast("CHARM_PERSON", "charm", "orc-3"))], dice=(2,))
    with table.open():
        table.say("Ralt casts Charm Person and Alho holds.")
        table.dm.proposals.scripted = [{**dm_reply("ACTION"), "light_commands": [], "intent_updates": [
            {**also_reported("ralt", "Orc 3"), **claim}]}]
        out = table.say("Orc 3")
        assert events(table.engine, "MELEE_RESOLVED") == [] and states(table.engine, "orc-3") == ["CHARMED"], out["message"]


# ---- the planner writes down what the player says: it does not judge the spell (BON's browser test, 30 December) ------------
AT_THE_SKELETON = "Ralt casts Charm Person at Skeleton 1. Alho holds."
NOT_AT_A_SKELETON = "Charm Person can target a living person, not Skeleton 1. What should Ralt do instead?"


def codes(table):
    return [(c["request"].get("repair_reason") or {}).get("code") for c in table.planner.asked()]


@pytest.mark.parametrize("before", [
    [], [plan(hold(), ask=("ralt", NOT_AT_A_SKELETON))],                                   # what gpt-6-luna answered that evening
    [{"status": "UNSUPPORTED", "orders": [], "clarify_actor": None, "message": NOT_AT_A_SKELETON}]])
def test_a_spell_at_a_creature_it_cannot_affect_is_cast_and_spent_whatever_the_planner_thinks(before):
    table = Table("u01-charm", [*before, plan(cast("CHARM_PERSON", "charm", "skeleton-1"), hold())])
    with table.open():
        out = table.say(AT_THE_SKELETON)
        assert codes(table) == [None, "SPELL_ORDER_REQUIRED"][:len(before) + 1]
        assert "✨ Ralt casts Charm Person at Skeleton 1." in out["message"] and "instead" not in out["message"]
        assert "✨ Charm Person has no effect on Skeleton 1." in out["message"] and "✋ Alho holds position." in out["message"]
        assert table.engine.round_index == 2 and table.engine.casting.ready("ralt") == () and states(table.engine, "skeleton-1") == []
        assert table.dice.cursor == 2                                                      # initiative alone: nothing to save against


def test_nor_can_the_planner_refuse_the_creature_that_the_player_gives_as_an_answer():
    """The answer alone names no spell. The question it answers does."""
    table = Table("u01-charm", [WITHOUT_TARGET[0], plan(ask=("ralt", NOT_AT_A_SKELETON)), plan(cast("CHARM_PERSON", "charm", "skeleton-1"))])
    with table.open():
        table.say("Ralt casts Charm Person. Alho holds.")
        table.dm.proposals.spoken = ("ralt",)
        assert "✨ Charm Person has no effect on Skeleton 1." in table.say("At the skeleton.")["message"]
        assert codes(table) == [None, None, "SPELL_ORDER_REQUIRED"]


def test_the_planner_is_told_nothing_by_which_it_could_judge_a_spell():
    table = Table("u07-rules", [plan(hold("ralt"), hold())])
    with table.open():
        table.say("Ralt casts Sleep at the goblins. Alho holds.")
        sleep, missile = table.planner.asked()[0]["actors"][0]["spells"]["can_cast"]
        assert sleep == {"spell": "SLEEP", "name": "Sleep", "range_ft": 240,
                         "ways": [{"way": "sleep", "aim": "PLACE", "reaches_creatures_within_ft": 22.5}]}
        assert set(missile) == {"spell", "name", "range_ft", "ways"}
        assert [set(w) for w in missile["ways"]] == [{"way", "choose_when", "aim"}] * 2    # here there is something to choose
        rules = table.planner.asked()[0]["spell_contract"]
        assert "do not judge it" in rules and "SPELL_ORDER_REQUIRED" in rules


def test_a_question_that_only_the_player_can_answer_is_still_asked_once_the_planner_insists():
    words, question = "Ralt casts Magic Missile at Orc 1 and stabs Orc 1. Alho holds.", "Does Ralt cast Magic Missile or stab Orc 1?"
    table = Table("u07-rules", [plan(hold(), ask=("ralt", question))] * 2)
    with table.open():
        out = table.say(words)
        assert out["message"].endswith(question) and codes(table) == [None, "SPELL_ORDER_REQUIRED"]
        assert [o.actor_id for o in table.svc._sessions["s1"].round_draft] == ["alho"] and table.dice.cursor == 0


def test_questions_that_have_nothing_to_do_with_a_spell_are_not_sent_back():
    table = Table("u07-rules", [plan(hold("ralt"), ask=("alho", "Whom does Alho attack?")), plan(hold(), ask=("ralt", "Whom does Ralt attack?"))])
    with table.open():
        assert table.say("Alho attacks one of them. Ralt holds.")["message"].endswith("Whom does Alho attack?")
        assert table.say("Alho holds. Ralt attacks one of them.")["message"].endswith("Whom does Ralt attack?")
        assert codes(table) == [None, None]


def test_the_tries_spent_on_the_players_words_are_not_taken_from_the_enemies_plan():
    table = Table("u01-charm", [ASKS_ITSELF[0], plan(cast("CHARM_PERSON", "charm", "orc-3")), plan(cast("CHARM_PERSON", "charm", "orc-3"), hold())],
                  dice=(2,))
    with table.open():
        out = table.say("Ralt casts Charm Person at Orc 3. Alho holds.")
        assert codes(table) == [None, "SPELL_ORDER_REQUIRED", "INCOMPLETE_PLAN"]
        assert table.engine.round_index == 2 and states(table.engine, "orc-3") == ["CHARMED"], out["message"]


def test_the_log_is_given_the_referees_reason_for_a_refusal(monkeypatch):
    told = []
    monkeypatch.setattr(party_plan, "domain_validation", lambda *a, **k: told.append((*a, k)))
    table = Table("u01-charm", [plan(cast("CHARM_PERSON", "charm", "orc-2"), hold()), WITHOUT_TARGET[0], plan(hold("ralt"), hold())])
    with table.open():
        for words in ("Ralt casts Charm Person at Orc 2. Alho holds.", "Ralt casts Charm Person. Alho holds.", "Both hold."):
            table.say(words)
    assert [x for x in told if x[2] != {"host_refusal": None}] == [
        ("PASSED", "ROUND_PLAN", {"host_refusal": code}) for code in ("OUT_OF_RANGE", "TARGET_REQUIRED")] and len(told) == 4


REFUSED_TWICE = [plan(cast("CHARM_PERSON", "charm", "orc-2"), hold()), plan(cast("SHIELD"), hold())]


@pytest.mark.parametrize("then", [WITHOUT_TARGET, ASKS_ITSELF])
def test_orders_refused_earlier_in_the_round_do_not_use_up_the_questions_about_a_new_one(then):
    """BON went on without RESET. The two earlier orders were taken for answers, so every question was dropped as one too many."""
    table = Table("u01-charm", [*REFUSED_TWICE, *then, plan(cast("CHARM_PERSON", "charm", "orc-3"))], dice=(2,))
    with table.open():
        assert table.say("Ralt casts Charm Person at Orc 2. Alho holds.")["message"].endswith("What does Ralt do instead?")
        assert table.say("Ralt casts Shield. Alho holds.")["message"].endswith("What does Ralt do instead?")
        out = table.say("Ralt casts Charm Person. Alho holds.")
        assert out["message"] == "The round has not started.\n\nWhich creature does Ralt aim Charm Person at?"
        assert [o.actor_id for o in table.svc._sessions["s1"].round_draft] == ["alho"] and table.dice.cursor == 0
        table.dm.proposals.spoken = ("ralt",)
        out = table.say("Orc 3")
        assert states(table.engine, "orc-3") == ["CHARMED"] and "✋ Alho holds position." in out["message"]
        assert "CLARIFICATION_NO_PROGRESS" not in codes(table)


def test_a_planner_that_never_stops_asking_is_stopped_and_the_host_asks_plainly():
    """The rule against endless questions stays: two about one matter, then the host's own words, and what is clear is kept."""
    ask = [plan(hold(), ask=("ralt", f"Which spell does Ralt mean, number {n}?")) for n in range(5)]
    table = Table("u07-rules", ask)
    with table.open():
        assert table.say("Ralt does some magic. Alho holds.")["message"].endswith("number 0?")
        table.dm.proposals.spoken = ("ralt",)
        assert table.say("The strong one.")["message"].endswith("number 1?")
        out = table.say("The one with the lights.")
        assert out["message"].endswith("your other answers are retained. What does Ralt do this round?")
        assert codes(table) == [None, None, None, *["CLARIFICATION_NO_PROGRESS"] * 2] and table.dice.cursor == 0
        assert [o.actor_id for o in table.svc._sessions["s1"].round_draft] == ["alho"]
        table.planner.plans.append(plan(hold("ralt")))
        assert "✋ Ralt holds position." in table.say("Ralt holds.")["message"] and table.engine.round_index == 2


def test_letting_a_kept_missile_fly_is_never_taken_for_a_dagger_blow():
    words = "Ralt lets it fly at Orc 1. Alho holds."
    claimed = {**also_reported("ralt", words), "ordinary_attack": True, "target_id": "orc-1"}
    table = Table("u07-rules", [plan(cast("MAGIC_MISSILE", "keep-ready"), hold()), plan(cast("MAGIC_MISSILE", target="orc-1", release=True), hold())],
                  dice=(*PARTY_FIRST, 4))
    with table.open():
        table.say("Ralt casts Magic Missile and keeps it. Alho holds.")
        table.dm.proposals.scripted = [{**dm_reply("ACTION"), "light_commands": [],
                                        "intent_updates": [claimed, also_reported("alho", words)]}]
        assert "Ralt releases Magic Missile at Orc 1" in table.say(words)["message"]
        assert events(table.engine, "MELEE_RESOLVED") == [] and support.kept(table.engine) == []


def test_a_spell_on_the_caster_himself_needs_no_target_question():
    table = Table("u05-shield", [plan(cast("SHIELD", "shield"), hold())])
    with table.open():
        out = table.say("Ralt casts Shield. Alho holds.")
        assert "✨ Ralt casts Shield." in out["message"] and states(table.engine, "ralt") == ["SHIELDED"]
        assert next(p for p in out["combat"]["party_status"] if p["actor_id"] == "ralt")["conditions"] == ["SHIELDED"]


def test_accepting_that_a_friend_is_reached_completes_the_order():
    foes = support.scene("u06-sleep").foes
    lab = support.scene("u06-sleep", foes=foes[:1], bounds=((-40, -60), (60, 8)))
    lab = support.replace(lab, people=(lab.people[0], (*lab.people[1][:3], 50, 3, *lab.people[1][5:])))
    table = Table(lab, [plan(cast("SLEEP", "sleep", cover=["goblin-1"]), hold()),
                        plan(cast("SLEEP", "sleep", cover=["goblin-1", "alho"]))], dice=(8, 8, 1, 1, 1, 1))
    with table.open():
        out = table.say("Ralt casts Sleep on the goblin. Alho holds.")
        assert "also reaches Alho. Say so if that is accepted" in out["message"] and table.dice.cursor == 0
        table.say("Yes, even if Alho falls asleep.")
        assert states(table.engine, "alho") == states(table.engine, "goblin-1") == ["ASLEEP"]


# ---- refused with its reason, before anything is rolled or spent -----------------------------------------------------------
_SHIELD_LAB = support.scene("u05-shield")
IN_MELEE = support.scene("u05-shield", foes=((*_SHIELD_LAB.foes[0][:3], 5, 0, *_SHIELD_LAB.foes[0][5:]),))


@pytest.mark.parametrize("where, order, reason", [
    ("u07-rules", cast("SHIELD"), "Ralt knows Shield but has not prepared it."),
    ("u07-rules", cast("HOLD_PORTAL"), "Hold Portal cannot be cast in combat yet."),
    ("u07-rules", cast("CHARM_PERSON"), "Charm Person is not in Ralt's spell book."),
    (IN_MELEE, cast("SHIELD", "shield"), "Ralt is engaged in melee with Orc 1 and cannot concentrate on a spell."),
    ("u07-silent-room", cast("SHIELD", "shield"), "Something here prevents Ralt from casting now."),
    ("u01-charm", cast("CHARM_PERSON", "charm", "orc-2"), "Orc 2 is just over 120 ft away; Charm Person reaches 120 ft."),
    ("u07-rules", cast("MAGIC_MISSILE", target="orc-1", release=True), "Ralt is not keeping Magic Missile ready."),
])
def test_what_the_rules_refuse_is_explained_and_the_caster_is_asked_again(where, order, reason):
    table = Table(where, [plan(order, hold())])
    with table.open():
        before, version = table.engine.casting.ready("ralt"), table.engine.version
        out = table.say("Ralt casts his spell. Alho holds.")
        assert out["message"].endswith(f"{reason} What does Ralt do instead?"), out["message"]
        assert table.engine.casting.ready("ralt") == before and table.dice.cursor == 0 and table.engine.version == version
        assert table.engine.awaiting_round_declaration() and len(table.planner.asked()) == 1       # never a second guess


@pytest.mark.parametrize("extra, code", [
    (dict(approach=True), "ORDER_FIELDS"), (dict(weapon_ref="dagger"), "SPELL_IS_THE_WHOLE_ACTION"),
    (dict(target_only=True), "SPELL_IS_THE_WHOLE_ACTION"),
    (dict(movement={"destination": [0, -10, 0], "maneuver": "NORMAL"}), "SPELL_IS_THE_WHOLE_ACTION")])
def test_a_release_with_a_dagger_blow_or_a_step_is_not_accepted_as_one_action(extra, code):
    both = cast("MAGIC_MISSILE", target="orc-1", release=True, **extra)
    table = Table("u07-rules", [plan(cast("MAGIC_MISSILE", "keep-ready"), hold()), plan(both, hold()),
                                plan(hold(), ask=("ralt", "Does Ralt release Magic Missile or attack with his dagger?"))],
                  dice=PARTY_FIRST)
    with table.open():
        table.say("Ralt casts Magic Missile and keeps it ready. Alho holds.")
        rolled = table.dice.cursor
        out = table.say("Ralt releases the missile at Orc 1 and stabs it. Alho holds.")
        assert out["message"].endswith("Does Ralt release Magic Missile or attack with his dagger?")
        assert table.planner.asked()[-1]["request"]["repair_reason"]["code"] == code
        assert table.dice.cursor == rolled and support.kept(table.engine) == [("MAGIC_MISSILE", 1)]
        assert table.planner.asked()[-1]["actors"][0]["spells"]["kept_ready"] == [
            {"spell": "MAGIC_MISSILE", "name": "Magic Missile", "missiles": 1, "seconds_left": 590}]


def test_naming_a_spell_is_never_turned_into_a_dagger_attack():
    """The conversation step may call "attacks Orc 1 with Magic Missile" an ordinary attack. The host must not strike with it."""
    words = "Ralt attacks Orc 1 with Magic Missile. Alho holds."
    claimed = {**also_reported("ralt", words), "ordinary_attack": True, "target_id": "orc-1"}
    table = Table("u07-rules", [plan(cast("MAGIC_MISSILE", "release-at-once", "orc-1"), hold())], dice=(4,),
                  dm=[{**dm_reply("ACTION"), "light_commands": [], "intent_updates": [claimed, also_reported("alho", words)]}])
    with table.open():
        out = table.say(words)
        assert events(table.engine, "MELEE_RESOLVED") == [] and "Magic Missile hits Orc 1 for 5 damage" in out["message"]


def test_the_same_again_is_a_new_casting_and_needs_another_preparation():
    def again(number):
        return [{**dm_reply("ACTION"), "light_commands": [], "intent_updates": [
            {"actor_id": i, "quote": "The same again.", "inherit_round": number} for i in ("ralt", "alho")]}]
    table = Table("u07-rules", [plan(cast("MAGIC_MISSILE", "release-at-once", "orc-1"), hold())] * 2, dice=(4, *PARTY_FIRST, 4))
    with table.open():
        table.say("Ralt casts Magic Missile at Orc 1. Alho holds.")
        for words in ("Magic Missile hits Orc 1 for 5 damage",
                      "Ralt prepared Magic Missile twice, and has none left. What does Ralt do instead?"):
            table.dm.proposals.scripted = again(table.engine.round_index - 1)
            assert words in table.say("The same again.")["message"] and table.engine.casting.ready("ralt") == ("Sleep",)
        assert len(events(table.engine, "SPELL_CAST")) == 2


# ---- who speaks, who is asked about, and what stays as it was ---------------------------------------------------------------
def test_the_caster_can_speak_for_himself():
    table = Table("u05-shield", [plan(cast("SHIELD", "shield")), plan(hold())], spoken=("ralt",))
    with table.open():
        out = table.say("I cast Shield.", speaker="ralt")
        assert "Alho: declare your intention" in out["message"] and events(table.engine, "SPELL_CAST") == []
        assert table.svc._sessions["s1"].round_draft[0].spell.spell == "SHIELD"
        table.dm.proposals.spoken = ("alho",)
        table.say("I hold.", speaker="alho")
        assert states(table.engine, "ralt") == ["SHIELDED"] and "spells" not in table.planner.asked()[1]["actors"][0]


def test_a_plan_without_magic_is_asked_for_exactly_as_before():
    table = Table("u05-shield", [plan(hold("ralt"), hold())], spoken=("alho",))
    with table.open():
        table.say("Alho holds.")
        asked, = table.planner.asked()
        assert "spell_contract" not in asked and all("spells" not in a for a in asked["actors"])
        assert table.planner.schemas == [MOVEMENT_SCHEMA]
        assert all("active_effects_contract" not in c for c in table.planner.asked("INDEPENDENT"))


def test_whoever_plans_for_a_charmed_creature_is_told_how_it_now_behaves():
    table = Table("u01-charm", [plan(cast("CHARM_PERSON", "charm", "orc-3"), hold()), plan(hold("ralt"), hold())],
                  dice=(2, *PARTY_FIRST))
    with table.open():
        table.say("Ralt casts Charm Person on Orc 3. Alho holds.")
        table.say("Both hold.")
        asked = table.planner.asked("INDEPENDENT")[-1]
        assert asked["active_effects_contract"].startswith("ACTIVE EFFECTS")
        row = next(a for a in asked["actors"] if a["actor_id"] == "orc-3")
        effect, = row["active_effects"]
        assert effect["created_by"] == "ralt" and "trusted friend" in effect["conduct_to_follow"][0]
        melee = [o for o in row["options"] if o["action"] == "ATTACK_MELEE"]
        assert melee and all("ralt" not in o["engagement_target_ids"] for o in melee)      # it can strike Alho, never Ralt


def test_a_technical_failure_while_reading_a_spell_changes_nothing_and_can_be_retried():
    model = RulesModel(*[OSError("down")] * 2)
    table = Table("archer", [plan(cast("SHIELD", "shield"), hold())], model=model)
    with table.open():
        before = table.engine.version
        out = table.say("Ralt casts Shield. Alho holds.")
        assert out["status"] == "BLOCKED" and "Technical model-provider failure. No action was committed." in out["message"]
        assert table.engine.version == before and table.engine.casting.ready("ralt") == ("Shield", "Shield") and table.dice.cursor == 0
        table.say("Ralt casts Shield. Alho holds.")
        assert states(table.engine, "ralt") == ["SHIELDED"]


def test_a_foe_that_falls_to_a_spell_is_told_once_and_one_that_stands_is_not_said_to_fall():
    lab = support.scene("u07-rules", foes=(support.scene("u07-rules").foes[1], support.scene("u01-charm").foes[2]))
    table = Table(lab, [plan(cast("MAGIC_MISSILE", "release-at-once", "goblin-1"), hold()),
                        plan(cast("MAGIC_MISSILE", "release-at-once", "orc-3"), hold())], dice=(4, *PARTY_FIRST, 4))
    with table.open():
        told = table.say("Ralt casts Magic Missile at Goblin 1. Alho holds.")["message"]
        assert "💀 Magic Missile hits Goblin 1 for 5 damage. Goblin 1 falls." in told and told.count("Goblin 1 falls") == 1
        told = table.say("Ralt casts Magic Missile at Orc 3. Alho holds.")["message"]
        assert "⚔️ Magic Missile hits Orc 3 for 5 damage." in told and "Orc 3 falls" not in told


def test_what_is_kept_ready_is_in_the_characters_facts():
    table = Table("u07-rules", [plan(cast("MAGIC_MISSILE", "keep-ready"), hold()), plan(hold("ralt"), hold())], dice=PARTY_FIRST)
    with table.open():
        table.say("Ralt casts Magic Missile and keeps it. Alho holds.")
        assert "kept_ready" not in table.facts()["actor:ralt"]
        table.say("Both hold.")
        ralt = table.facts()["actor:ralt"]
        assert ralt["kept_ready"] == ["Magic Missile"] and ralt["prepared_spells"] == ["Sleep", "Magic Missile"]


def test_the_round_narrator_gets_the_spell_lines_the_players_were_told(monkeypatch):
    table, heard = Table("u05-shield", [plan(cast("SHIELD", "shield"), hold())]), []
    monkeypatch.setattr(table.svc._policy, "narrate_on_round_complete", True, raising=False)
    monkeypatch.setattr(table.svc._policy, "narrate", lambda *, verified_events, **_: heard.append(verified_events) or "Aye.")
    with table.open():
        table.say("Ralt casts Shield. Alho holds.")
        assert "Ralt casts Shield" in heard[-1] and "Ralt: Shielded takes effect" in heard[-1]


def test_an_ordinary_attack_of_the_caster_looks_at_no_spell():
    words = "Ralt stabs Orc 1. Alho guards him."
    settled = {**also_reported("ralt", words), "ordinary_attack": True, "target_id": "orc-1"}
    table = Table("u07-rules", [plan(hold())], dice=(1,),
                  dm=[{**dm_reply("ACTION"), "light_commands": [], "intent_updates": [settled, also_reported("alho", words)]}])
    with table.open():
        table.say(words)
        asked, = table.planner.asked()
        assert all("spells" not in a for a in asked["actors"]) and "spell_contract" not in asked
        assert len(events(table.engine, "MELEE_RESOLVED")) == 1 and events(table.engine, "SPELL_CAST") == []


def test_a_casting_that_the_planner_calls_repeated_is_a_new_casting():
    again = cast("MAGIC_MISSILE", "release-at-once", "orc-1")
    table = Table("u07-rules", [plan(again, hold()), plan({**again, "provenance": "INHERITED", "inherit_round": 1}, hold())],
                  dice=(4, *PARTY_FIRST, 4))
    with table.open():
        table.say("Ralt casts Magic Missile at Orc 1. Alho holds.")
        table.say("Ralt casts Magic Missile at Orc 1. Alho holds.")
        assert len(events(table.engine, "SPELL_CAST")) == 2 and table.engine.casting.ready("ralt") == ("Sleep",)
        assert table.svc._sessions["s1"].round_history[-1][1][0].provenance == "EXPLICIT"


def test_mending_a_companions_walk_cannot_change_the_spell():
    far = hold(movement={"destination": [0, 100, 0], "maneuver": "NORMAL"})
    near = hold(movement={"destination": [0, 20, 0], "maneuver": "NORMAL"})
    sleep = cast("SLEEP", "sleep", cover=FOES)
    other = cast("SLEEP", "sleep", cover=FOES[:1])
    table = Table("u07-rules", [plan(sleep, far), plan(other, near)])
    with table.open():
        out = table.say("Ralt casts Sleep on the goblins. Alho walks away.")
        reasons = [(c["request"].get("repair_reason") or {}).get("code") for c in table.planner.asked()]
        assert reasons == [None, "MOVEMENT_PATH_REJECTED"] and events(table.engine, "SPELL_CAST") == []
        assert "The round was not accepted (MOVEMENT_REPAIR_CHANGED_ACTION)" in out["message"]
        assert table.engine.casting.ready("ralt")[0] == "Sleep" and table.dice.cursor == 0
    table = Table("u07-rules", [plan(sleep, far), plan(sleep, near)], dice=(3, 4, 1, 1, 1, 1))
    with table.open():
        table.say("Ralt casts Sleep on the goblins. Alho walks away.")
        assert [states(table.engine, f) for f in FOES] == [["ASLEEP"]] * 3


def test_the_browsers_repeated_request_is_not_a_second_spell():
    table = Table("u05-shield", [plan(cast("SHIELD", "shield"), hold())])
    with table.open():
        old = table.view
        table.say("Ralt casts Shield. Alho holds.")
        out = send(table.client, old, "Ralt casts Shield. Alho holds.", ident="d1")
        assert out["status"] == "BLOCKED" and len(events(table.engine, "SPELL_CAST")) == 1


# ---- the planner's answer is checked before it means anything ----------------------------------------------------------------
@pytest.mark.parametrize("change", [
    dict(spell=None), dict(spell="SLEEP"), dict(spell={"spell": "SLEEP"}), dict(action="HOLD"),
    dict(spell={**cast("SLEEP")["spell"], "point_ft": [1, 2, 3]}), dict(spell={**cast("SLEEP")["spell"], "point_ft": [True, 1]}),
    dict(spell={**cast("SLEEP")["spell"], "cover_ids": [3]}), dict(spell={**cast("SLEEP")["spell"], "way": 1})])
def test_a_malformed_spell_order_is_never_used(change):
    raw = json.dumps(plan({**cast("SLEEP", "sleep", cover=FOES), **change}))
    with pytest.raises(PlanError):
        parse_proposal(raw, movement_enabled=True, spells=True)


def test_no_autonomous_combatant_can_be_given_a_spell_order():
    engine, _, _ = support.battle("u07-rules")
    order = MovementOrder("ralt", "CAST", None, "orc-1", "AGENT", None, None,
                          spell=spell("MAGIC_MISSILE", way="release-at-once", target_id="orc-1"))
    with pytest.raises(PlanError, match="SPELL_IS_THE_WHOLE_ACTION"):
        validate_order(engine, order, allowed=("ralt",), human=False)


def test_magic_can_be_ordered_only_where_it_was_offered():
    raw = json.dumps(plan(cast("SLEEP", "sleep", cover=FOES)))
    assert parse_proposal(raw, movement_enabled=True, spells=True).orders[0].spell.cover == tuple(FOES)
    for options in (dict(movement_enabled=True), dict(movement_enabled=True, independent=True)):
        with pytest.raises(PlanError):
            parse_proposal(raw, **options)
    assert spell_plan_variant({"other": 1}) == {"other": 1}


# ---- the test server ---------------------------------------------------------------------------------------------------------
def lab_app(**environ):
    """The chat app as a live server composes it, with the injected transport in place of the provider."""
    model = RulesModel()
    policy = CombatRoundAgent.from_live_policy(model.policy())
    settings = load_config(environ={"AIDM_MODE": "test", **environ})
    return create_chat_app(settings=settings, logger=FakeLogger(), intent_policy=policy), model


def test_the_spell_lab_offers_its_battles_only_on_a_server_that_asked_for_them():
    app, _ = lab_app()
    with TestClient(app) as client:
        assert "spell-lab-" not in client.get("/chat").text
    app, model = lab_app(AIDM_SPELL_LAB="1")
    with TestClient(app) as client:
        page = client.get("/chat").text
        for scene in SCENES:
            assert page.count(f'value="{scene.fixture_id}"') == 1 and scene.label in page
        view = client.post("/api/turn", json={"session_id": "s1", "combat": {
            "kind": "START", "fixture_id": "spell-lab-u03-missile"}}).json()["combat"]
        assert view["fixture_status"] == "TEST_ONLY" and "Magic not resolved" not in str(view["deferred_labels"])
        assert model.count("READ_SPELL") == 2            # the rival's Shield, already up, and Ralt's own Magic Missile
        panel = client.get("/api/lighting-lab/state", params={"session_id": "s1"}).json()
        assert "exactly 150.0 ft away" in str(panel) and "U03" in str(panel)


def test_once_the_owner_approves_the_texts_every_server_can_cast_but_shows_no_test_battles(monkeypatch):
    from aidm.combat import casting
    from aidm.prompt_registry import proposed_fragment, proposed_instructions
    model = RulesModel()
    assert casting.CastingHost.open(model.policy(), acceptance_test=False) is None                       # today
    monkeypatch.setattr(casting, "is_approved", lambda task: task == "CB-11")
    monkeypatch.setattr(casting, "fragment_for", proposed_fragment)
    monkeypatch.setattr(casting, "instructions_for", proposed_instructions)
    host = casting.CastingHost.open(model.policy(), acceptance_test=False)
    assert host.texts.guidance == support.GUIDANCE and host.texts.planner.startswith("SPELLS")
    app, _ = lab_app()
    with TestClient(app) as client:
        assert "spell-lab-" not in client.get("/chat").text


def test_when_circumstances_change_the_remaining_spells_are_read_once_more_and_only_once():
    """Ralt takes a torch in his free hand: both spells he has left are asked about again, then never again."""
    table = Table("u07-rules", [])
    with table.open():
        desk, seen = table.engine.casting, len(table.model.requests)
        desk._hands_fact = lambda actor: ("Both of the caster's hands are full: Dagger, Torch.",)
        for _ in range(2):
            assert [w["name"] for w in desk.menu("ralt")["can_cast"]] == ["Sleep", "Magic Missile"]
        assert [r["spell"]["code"] for r in table.model.requests[seen:]] == ["SLEEP", "MAGIC_MISSILE"]


def test_a_spell_whose_reading_is_refused_stays_on_the_list_with_its_reason():
    broken = {**support.correct_reply(question("SHIELD")), "status": "NEEDS_RULING", "reason": "Two texts disagree"}
    table = Table("archer", [plan(cast("SHIELD"), hold())], model=RulesModel(broken))
    with table.open():
        out = table.say("Ralt casts Shield. Alho holds.")
        assert out["message"].endswith("Shield needs a ruling before it can be cast. What does Ralt do instead?")
        assert table.planner.asked()[0]["actors"][0]["spells"]["can_cast"] == [{"spell": "SHIELD", "name": "Shield", "ways": []}]
        assert table.model.count("READ_SPELL") == 1 and table.engine.casting.ready("ralt") == ("Shield", "Shield")


def test_with_the_live_connection_a_battle_starts_with_every_spell_read_at_the_same_time(monkeypatch):
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    monkeypatch.setattr(OpenAIResponsesPolicy, "allows_parallel_planning", property(lambda self: True))
    table = Table("u07-rules", [plan(cast("MAGIC_MISSILE", "release-at-once", "orc-1"), hold())], dice=(4,))
    with table.open():
        assert sorted(r["spell"]["code"] for r in table.model.requests if r["task"] == "READ_SPELL") == ["MAGIC_MISSILE", "SLEEP"]
        before = len(table.model.requests)
        assert "Magic Missile hits Orc 1 for 5 damage" in table.say("Ralt casts Magic Missile at Orc 1. Alho holds.")["message"]
        assert len(table.model.requests) == before


def test_a_scripted_server_has_no_casting_because_nothing_can_read_the_rules():
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test", "AIDM_SPELL_LAB": "1"}), logger=FakeLogger())
    with TestClient(app) as client:
        assert "spell-lab-" not in client.get("/chat").text


def test_a_battle_whose_opening_spell_cannot_be_read_does_not_start_and_can_be_tried_again():
    fixture = support.build(support.scene("u03-missile"))
    table = Table("u03-missile", [], model=RulesModel(OSError("down")), fixture=fixture)
    with TestClient(table.app) as client:
        body = {"session_id": "s1", "combat": {"kind": "START", "fixture_id": fixture.fixture_id}}
        first = client.post("/api/turn", json=body).json()
        assert first["error"]["code"] == "DEPENDENCY_UNAVAILABLE" and first["combat"] is None
        assert client.post("/api/turn", json=body).json()["combat"]["party_status"][0]["conditions"] == []
        assert states(table.engine, "rival") == ["SHIELDED"]


def test_the_switch_for_the_trace_is_the_one_switch_for_the_referees_lines(monkeypatch, tmp_path):
    """The page shows them on a developer's server with the trace on, and nowhere else. They need no setting of their own."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    for trace in ("0", "1"):
        app, _ = lab_app(AIDM_MODE="development", AIDM_SPELL_LAB="1", AIDM_HTML_TRACE=trace)
        service = app.state.registry.get("combat_session").__self__
        with TestClient(app) as client:
            assert service._referee_journal is (trace == "1")
            assert ('id="referee-note" hidden' in client.get("/chat").text) is (trace == "0")
            client.post("/api/turn", json={"session_id": "s1", "combat": {"kind": "START", "fixture_id": "spell-lab-u07-rules"}})
            active = service._sessions["s1"]
            support.play(active.engine, {"ralt": spell("MAGIC_MISSILE", way="keep-ready")})
            seen = client.post("/api/turn", json={"session_id": "s1", "combat": {
                "kind": "VIEW_LOG", "encounter_id": active.encounter_id}}).json()["combat"]["new_log_entries"]
            cast_row, = [r for r in seen if r["kind"] == "SPELL_CAST"]
            assert cast_row["referee"] == ([] if trace == "0" else [
                "uses up Magic Missile; still prepared: Sleep, Magic Missile", "Magic missile ready lasts 1 turn"])
