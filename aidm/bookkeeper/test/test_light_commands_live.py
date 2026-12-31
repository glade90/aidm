"""AIDM-DES-018.2.3 — natural-language light handling through the live combat conversation.

Purpose: Prove the whole path a player's words take. The conversation model PROPOSES typed, quoted light commands;
         Python validates and executes them through the Bookkeeper at the declaration boundary; the round plan is then
         built on the new light state; nothing the model says can light, move or hand over anything on its own.
Usage:   pytest aidm/bookkeeper/test/test_light_commands_live.py
Notes:   The conversation and plan "models" are scripted transports that return exactly what a model could: these tests
         prove the host's validation, execution order, refusal handling and visibility consequences. They are not
         evidence of a live model's language understanding (that is the short natural-language UAT).
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial live-wiring tests.
"""
from __future__ import annotations

import json
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from aidm.combat.party_plan import MovementOrder, order_dict, options_for
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.test_party_plan import declare as say, start
from aidm.combat.test.test_read_only_queries import Transport as DMTransport, reply as dm_reply
from aidm.combat.test.test_target_reassessment import OfferedOptionsTransport
from aidm.config import load_config
from aidm.dm.combat_queries import (LIT_NPC_COMMAND_ROUND_SCHEMA, LIT_ROUND_SCHEMA, LIT_SPEAKER_ROUND_SCHEMA, NPC_COMMAND_ROUND_SCHEMA,
                                    ROUND_SCHEMA, SCHEMA, SPEAKER_ROUND_SCHEMA, DecisionError, lit_variant, validate_decision)
from aidm.illumination.ledger import LightState
from aidm.illumination.test.lighting_support import PARTY, lantern, lit_fixture, lit_service, torch
from aidm.web.app import create_chat_app

POINTS = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 10.0), "wild-0": (20.0, 0.0), "wild-1": (20.0, 10.0)}


def command(verb, actor, source, quote, to=None):
    return {"command": verb, "actor_id": actor, "source_id": source, "to_actor_id": to, "quote": quote}


def action(*commands, updates=()):
    """The conversation model's reply for a declaration that carries typed light commands."""
    return {**dm_reply("ACTION"), "intent_updates": list(updates), "light_commands": list(commands)}


class HallucinatingPlan(OfferedOptionsTransport):
    """A round planner that names the attack it is told to name, whatever the host offered it."""

    def __init__(self, targets):
        super().__init__()
        self.targets = targets

    def __call__(self, body, key, timeout):
        ctx = json.loads(json.loads(body)["input"])
        self.contexts.append(ctx)
        provenance = "EXPLICIT" if ctx["request"]["operation"] == "HUMAN" else "AGENT"
        orders = []
        for row in ctx["actors"]:
            ident, target = row["actor_id"], self.targets.get(row["actor_id"])
            order = (MovementOrder(ident, "ATTACK_MELEE", row["current_wielded_ref"], target, provenance, None, None)
                     if target else MovementOrder(ident, "HOLD", None, None, provenance, None, None,
                                                  tactical_reason="Guard current position."))
            orders.append(order_dict(order, movement_enabled=True))
        return {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps({"status": "PLAN", "orders": orders,
                                                         "clarify_actor": None, "message": None})}]}]}


class Table:
    """One lit battle behind the real web app, with scripted conversation and plan models."""

    def __init__(self, sources, replies, *, human=("exp-0",), plan=None, **fixture_options):
        self.fixture, allowance = lit_fixture(POINTS, human=human, sources=sources, **fixture_options)
        self.dm = DMTransport(replies)
        self.plan = plan or OfferedOptionsTransport()
        self.svc, self.dice = lit_service(self.fixture, allowance, conversation_agent=self.dm.agent(),
                                          party_plan_agent=self.plan.agent())
        self.app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(),
                                   combat_session_handler=self.svc)
        self.client = self.view = None

    @contextmanager
    def open(self):
        with TestClient(self.app) as client:
            self.client = client
            self.view = start(client, self.fixture)
            yield self

    def say(self, text, *, ident="d1", speaker=None):
        if speaker is None:
            reply = say(self.client, self.view, text, ident=ident)
        else:
            d = self.view["next_decision"]
            response = self.client.post("/api/turn", json={
                "session_id": "s1", "message": text, "speaker_actor_id": speaker, "correlation_id": "corr-" + ident,
                "combat": {"kind": "DECLARE", "encounter_id": self.view["encounter_id"], "actor_id": d["actor_id"],
                           "decision_token": d["decision_token"], "expected_encounter_version": self.view["state_version"],
                           "client_action_id": ident, "log_since_sequence": self.view["log_next_cursor"]}})
            assert response.status_code == 200, response.text
            reply = response.json()
        if reply.get("combat"):
            self.view = reply["combat"]
        return reply

    @property
    def engine(self):
        return self.svc._sessions["s1"].engine

    @property
    def active(self):
        return self.svc._sessions["s1"]

    def source(self, source_id):
        return next(s for s in self.engine.lighting_state(scope="authority")["sources"] if s["source_id"] == source_id)

    def events(self, kind):
        return [e for e in self.engine.journal() if e.kind == kind]

    def facts(self, call=0):
        return json.loads(self.dm.calls[call]["input"])["facts"]

    def frozen(self):
        """Everything authoritative: engine state, journal, dice position, version and the whole light ledger."""
        e = self.engine
        lights = {k: v for k, v in e.lighting_state(scope="authority").items() if k != "metrics"}   # cache counters
        return (e.snapshot(), len(e.journal()), self.dice.cursor, e.version, lights, set(self.active.seen_actions))


def ground_lantern(state=LightState.UNLIT):
    return lantern("l1", position=(1.0, 0.0, 0.0), state=state, remaining=14400)


# ── the whole path ─────────────────────────────────────────────────────────────

def test_a_player_lights_a_lantern_in_words_and_the_round_plan_is_built_on_the_new_light():
    words = "Explorer 0 lights the lantern"
    table = Table((ground_lantern(),), [action(command("IGNITE", "exp-0", "l1", "lights the lantern"))])
    with table.open():
        dark = options_for(table.engine, "exp-1")
        assert [o["action"] for o in dark] == ["HOLD"], "in the dark nobody can see a foe to attack"
        out = table.say(words)
        assert out["status"] == "NEEDS_PLAYER_INPUT" and out["error"] is None
        assert out["message"].startswith("Explorer 0: Lantern lit. Combat action accepted.")
        assert table.source("l1")["state"] == "LIT"
        assert len(table.events("LIGHT_SOURCE_IGNITED")) == 1
        ignited = table.events("LIGHT_SOURCE_IGNITED")[0]
        assert ignited.details["consumed_action"] is True and ignited.details["mode"] == "COMBAT"
        # The light command COMPLETED Explorer 0's declaration: it spent its action and the player said nothing else
        # about it, so the host settles its round as a hold and never asks the human round planner about it
        # (DES-018.2.3, 23 Dec). Explorer 1, who could see nothing a moment ago, is planned on the NEW state: it is now
        # offered the foes the lantern reveals.
        operations = [c["request"]["operation"] for c in table.plan.contexts]
        assert "HUMAN" not in operations and operations == ["INDEPENDENT", "INDEPENDENT"]
        friend = table.plan.contexts[0]["actors"][0]
        assert friend["actor_id"] == "exp-1" and any(o["action"] == "ATTACK_MELEE" for o in friend["options"])
        held = [e for e in table.engine.journal() if e.kind == "ACTION_HELD" and e.actor_id == "exp-0"]
        assert len(held) == 1 and held[0].details["status"] == "NO_ATTACK"
        # The round really ran, once, on top of it.
        assert table.engine.round_index == 2 and len(table.events("SIDE_INITIATIVE")) == 1
        assert [e.kind for e in table.engine.journal()].index("LIGHT_SOURCE_IGNITED") < \
               [e.kind for e in table.engine.journal()].index("ROUND_INTENTIONS_ACCEPTED")


def test_the_model_is_given_only_what_it_may_propose_and_the_schema_gains_one_field():
    table = Table((ground_lantern(),), [action(command("IGNITE", "exp-0", "l1", "lights the lantern"))])
    with table.open():
        table.say("Explorer 0 lights the lantern")
        wire = table.dm.calls[0]["text"]["format"]["schema"]
        assert wire["properties"]["light_commands"] == LIT_ROUND_SCHEMA["properties"]["light_commands"]
        assert wire["required"] == [*ROUND_SCHEMA["required"], "light_commands", "weapon_switch"]
        assert "WEAPON_SWITCH" in wire["properties"]["route"]["enum"]
        facts = table.facts()["lighting"]
        assert facts["directable_actor_ids"] == ["exp-0"] and facts["party_actor_ids"] == ["exp-0", "exp-1"]
        assert facts["known_source_ids"] == ["l1"] and facts["mode"] == "COMBAT" and facts["ambient"] == "DARKNESS"
        mine = facts["actors"]["exp-0"]
        assert mine["hands"] == {"available": 2, "taken_by_equipment": 1, "taken_by_carried_lights": 0, "free": 1}
        assert {(a["command"], a["source_id"]) for a in mine["light_actions_now"]} == {("IGNITE", "l1"), ("PICK_UP", "l1")}
        assert "wild-0" not in json.dumps(facts) and "wild-1" not in json.dumps(facts), "no foe is named by the lighting facts"
        assert "exp-1" not in facts["actors"], "the facts cover only the characters this player directs"
        assert facts["done_this_round"] == []


def test_a_question_about_the_lights_is_answered_without_touching_them():
    reply = dm_reply("INFORMATION", "There is an unlit lantern at Explorer 0's feet.", ("party",))
    table = Table((ground_lantern(),), [{**reply, "intent_updates": [], "light_commands": []}])
    with table.open():
        before = table.frozen()
        out = table.say("What lights do we have?")
        assert out["message"] == "There is an unlit lantern at Explorer 0's feet."
        assert table.frozen() == before


def test_an_exact_resend_of_a_light_declaration_does_nothing_more():
    table = Table((ground_lantern(),), [action(command("IGNITE", "exp-0", "l1", "lights the lantern"))])
    with table.open():
        first_view = table.view
        table.say("Explorer 0 lights the lantern")
        after = table.frozen()
        stale = say(table.client, first_view, "Explorer 0 lights the lantern", ident="d1")
        assert stale["status"] == "BLOCKED" and stale["error"]["code"] == "STATE_VERSION_CONFLICT"
        assert table.frozen() == after and len(table.dm.calls) == 1
        assert len(table.events("LIGHT_SOURCE_IGNITED")) == 1


# ── Python decides ─────────────────────────────────────────────────────────────

def test_a_refused_command_stops_the_declaration_and_changes_nothing():
    # Explorer 0 is asked to put down a torch that Explorer 1 carries: the Bookkeeper says NOT_HELD.
    torch_of_exp_1 = torch("t1", holder="exp-1")
    table = Table((torch_of_exp_1,), [action(command("DROP", "exp-0", "t1", "drops the torch"))])
    with table.open():
        before = table.frozen()
        out = table.say("Explorer 0 drops the torch")
        assert out["status"] == "NEEDS_PLAYER_INPUT"
        assert "could not do that" in out["message"] and "(NOT_HELD)" in out["message"]
        assert "no initiative was rolled" in out["message"]
        assert table.frozen() == before
        assert table.source("t1")["holder_id"] == "exp-1"
        assert table.engine.round_index == 1 and not table.events("ROUND_INTENTIONS_ACCEPTED")


def test_the_first_refusal_stops_the_run_and_what_already_happened_is_kept_and_reported():
    spare = lantern("l2", position=(0.0, 1.0, 0.0), state=LightState.UNLIT, remaining=14400)
    table = Table((ground_lantern(), spare), [action(command("IGNITE", "exp-0", "l1", "lights the lantern"),
                                                     command("IGNITE", "exp-0", "l2", "and the spare one")),
                                              action()])
    with table.open():
        out = table.say("Explorer 0 lights the lantern and the spare one")
        assert out["status"] == "NEEDS_PLAYER_INPUT"
        assert out["message"].startswith("Explorer 0: Lantern lit. Explorer 0 could not do that")
        assert "(ACTION_ALREADY_USED)" in out["message"] and "no initiative was rolled" in out["message"]
        assert table.source("l1")["state"] == "LIT" and table.source("l2")["state"] == "UNLIT"
        assert table.engine.round_index == 1 and not table.events("SIDE_INITIATIVE")
        # What changed is recorded as accepted: the same action id can never light it twice.
        assert "d1" in table.active.seen_actions
        # The player simply carries on: the character has spent its action and the round can start.
        follow = table.say("Explorer 0 holds position", ident="d2")
        assert follow["error"] is None
        assert table.engine.round_index == 2 and len(table.events("LIGHT_SOURCE_IGNITED")) == 1
        # The model that interpreted the follow-up was told the lantern is already lit, so it is never asked for twice.
        assert table.facts(1)["lighting"]["done_this_round"] == [
            {"actor_id": "exp-0", "command": "IGNITE", "source_id": "l1", "to_actor_id": None}]


def test_a_quote_that_is_not_in_the_players_words_is_repaired_never_executed():
    ungrounded = action(command("IGNITE", "exp-0", "l1", "light the brazier"))
    grounded = action(command("IGNITE", "exp-0", "l1", "lights the lantern"))
    table = Table((ground_lantern(),), [ungrounded, grounded])
    with table.open():
        out = table.say("Explorer 0 lights the lantern")
        assert len(table.dm.calls) == 2, "the first reply was refused and the model was asked again"
        assert "UNGROUNDED_LIGHT_COMMAND" in json.dumps(table.dm.calls[1])
        assert out["error"] is None and len(table.events("LIGHT_SOURCE_IGNITED")) == 1


@pytest.mark.parametrize("proposal", [
    command("IGNITE", "exp-1", "l1", "lights the lantern"),            # a character this player does not direct
    command("IGNITE", "wild-0", "l1", "lights the lantern"),           # an opponent
    command("IGNITE", "exp-0", "torch-of-the-moon", "lights the lantern"),   # a light nobody knows of
    command("TRANSFER", "exp-0", "l1", "lights the lantern", to="wild-0"),   # a hand-over to an opponent
])
def test_commands_outside_what_the_player_directs_never_reach_the_ledger(proposal):
    table = Table((ground_lantern(),), [action(proposal)] * 3)
    with table.open():
        before = table.frozen()
        out = table.say("Explorer 0 lights the lantern")
        assert len(table.dm.calls) == 3, "every attempt was refused and re-asked, then the declaration was dropped"
        assert out["message"].startswith("I couldn't interpret that reliably. No action was taken.")
        assert table.frozen() == before


def test_a_speaker_directs_only_their_own_character():
    both = lantern("l1", position=(1.0, 0.0, 0.0), state=LightState.UNLIT, remaining=14400)
    propose_for_other = action(command("IGNITE", "exp-0", "l1", "lights the lantern"))
    table = Table((both,), [propose_for_other] * 3, human=("exp-0", "exp-1"))
    with table.open():
        before = table.frozen()
        out = table.say("I light the lantern", speaker="exp-1")
        assert table.facts()["lighting"]["directable_actor_ids"] == ["exp-1"]
        assert out["message"].startswith("I couldn't interpret that reliably. No action was taken.")
        assert table.frozen() == before


def test_a_light_action_and_an_attack_by_the_same_character_cannot_both_happen():
    attack = {"actor_id": "exp-0", "quote": "attacks Creature 0", "weapon_ref": None, "weapon_quote": None,
              "ordinary_attack": True, "target_id": "wild-0", "target_alternatives": []}
    reply = action(command("IGNITE", "exp-0", "l1", "lights the lantern"),
                   updates=(attack,))
    table = Table((ground_lantern(),), [reply], plan=HallucinatingPlan({"exp-0": "wild-0"}))
    with table.open():
        out = table.say("Explorer 0 lights the lantern and attacks Creature 0")
        assert table.source("l1")["state"] == "LIT"
        assert not table.events("ROUND_INTENTIONS_ACCEPTED") and not table.events("SIDE_INITIATIVE")
        assert table.engine.round_index == 1 and table.dice.cursor == 0
        assert out["status"] == "NEEDS_PLAYER_INPUT"
        assert out["message"].startswith("Explorer 0: Lantern lit. The round was not accepted (ILLEGAL_WEAPON_OR_ACTION).")
        assert "uses that character's action this round" in out["message"], "the player is told why"


# ── seeing and being seen ──────────────────────────────────────────────────────

def test_putting_out_the_only_light_removes_the_foes_from_what_can_be_attacked():
    carried = torch("t1", holder="exp-1")
    table = Table((carried,), [action(command("EXTINGUISH", "exp-1", "t1", "snuffs the torch"))],
                  human=("exp-0", "exp-1"), plan=HallucinatingPlan({"exp-0": "wild-0"}))
    with table.open():
        before = {a["action"]: a["targets"] for a in options_for(table.engine, "exp-0")}
        assert set(before["ATTACK_MELEE"]) == {"wild-0", "wild-1"}, "the torch lights both foes for both explorers"
        out = table.say("Explorer 1 snuffs the torch and Explorer 0 attacks Creature 0")
        assert table.source("t1")["state"] == "UNLIT"
        after = {a["action"]: a["targets"] for a in options_for(table.engine, "exp-0")}
        assert list(after) == ["HOLD"], "nobody the party cannot see can be named any more"
        # A planner that names the now-unseen foe anyway is refused by the host, which says why: nothing is declared or rolled.
        assert not table.events("ROUND_INTENTIONS_ACCEPTED") and not table.events("SIDE_INITIATIVE")
        assert table.engine.round_index == 1 and table.dice.cursor == 0
        assert out["status"] == "NEEDS_PLAYER_INPUT"
        # Before the torch went out the party had seen it, so it is called by its name.
        assert out["message"] == ("Explorer 1: Torch put out. The round has not started.\n\n"
                                  "Nobody in the party can see Creature 0 now. What does Explorer 0 do instead?")


def test_a_light_changes_what_the_party_may_attack_at_declaration_and_at_execution():
    table = Table((ground_lantern(),), [action(command("IGNITE", "exp-0", "l1", "lights the lantern"))])
    with table.open():
        assert [o["action"] for o in options_for(table.engine, "exp-1")] == ["HOLD"]
        table.say("Explorer 0 lights the lantern")
        # Declared on the lit scene, executed on it: Explorer 1's attack resolved in round 1 against a foe it could see.
        resolved = [e for e in table.engine.journal() if e.kind in ("MELEE_RESOLVED", "NO_LEGAL_MELEE_TARGET")
                    and e.actor_id == "exp-1"]
        assert resolved and all(e.kind == "MELEE_RESOLVED" for e in resolved)


def test_the_facts_name_a_lit_foe_only_as_the_party_knows_it():
    foe_torch = torch("f1", holder="wild-0", known=False)
    table = Table((ground_lantern(), foe_torch), [action(command("IGNITE", "exp-0", "l1", "lights the lantern"))])
    with table.open():
        table.say("Explorer 0 lights the lantern")
        burning = table.facts()["lighting"]["lights_burning_known_to_party"]
        assert [(b["source_id"], b["carried_by"]) for b in burning] == [("f1", "Creature 0")]
        shown = json.dumps(table.facts()["lighting"])
        assert "remaining" not in shown and "expires" not in shown, "a foreign light's burn budget is never shown"
        assert "wild-0" not in shown


# ── nothing changes for battles without lighting ───────────────────────────────

def test_an_encounter_without_lighting_keeps_the_exact_schemas_and_facts():
    from aidm.combat.test.test_movement_generality import general_battle
    fixture, allowance = general_battle(2, 1, 18, (4, 2), (15, 9))
    dm = DMTransport([dm_reply("INFORMATION", "Two explorers.", ("party",))])
    svc = lit_service.__globals__["CombatSessionService"](
        whole_party=True, party_plan_agent=OfferedOptionsTransport().agent(), conversation_agent=dm.agent(),
        intent_policy=lit_service.__globals__["NarrationPolicy"](), battle_fixtures=(fixture,),
        movement_allowance_factory=allowance)
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(), combat_session_handler=svc)
    with TestClient(app) as client:
        view = start(client, fixture)
        say(client, view, "How many of us are there?")
        wire = dm.calls[0]["text"]["format"]["schema"]
        assert "light_commands" not in wire["properties"] and "light_commands" not in wire["required"]
        assert json.loads(dm.calls[0]["input"])["facts"].get("lighting") is None


# ── the decision parser ────────────────────────────────────────────────────────

LIGHTING = {"known_source_ids": ["l1", "t1"], "directable_actor_ids": ["exp-0"], "party_actor_ids": ["exp-0", "exp-1"]}


def raw(commands, route="ACTION"):
    return json.dumps({"route": route, "answer": "", "evidence": [], "statistic_refs": [], "intent_updates": [],
                       "light_commands": commands})


def test_the_parser_turns_valid_commands_into_typed_proposals_only_when_lighting_is_modelled():
    proposals = [command("IGNITE", "exp-0", "l1", "lights the lantern"),
                 command("TRANSFER", "exp-0", "t1", "hands Explorer 1 the torch", to="exp-1")]
    decision = validate_decision(raw(proposals), {"lighting": LIGHTING})
    assert [(p.command, p.actor_id, p.source_id, p.to_actor_id) for p in decision.light_commands] == [
        ("IGNITE", "exp-0", "l1", None), ("TRANSFER", "exp-0", "t1", "exp-1")]
    with pytest.raises(DecisionError) as unlit:
        validate_decision(raw(proposals), {})
    assert unlit.value.code == "RESPONSE_SHAPE"
    assert validate_decision(raw([]), {"lighting": LIGHTING}).light_commands == ()


@pytest.mark.parametrize("commands,route,code", [
    ([command("IGNITE", "exp-0", "l1", "lights the lantern")], "INFORMATION", "LIGHT_COMMANDS_NOT_ACTION"),
    ([command("IGNITE", "exp-0", "nope", "lights the lantern")], "ACTION", "UNKNOWN_LIGHT_REFERENCE"),
    ([command("IGNITE", "exp-1", "l1", "lights the lantern")], "ACTION", "UNKNOWN_LIGHT_REFERENCE"),
    ([command("TRANSFER", "exp-0", "t1", "hands it over", to="wild-0")], "ACTION", "UNKNOWN_LIGHT_REFERENCE"),
    ([{"command": "IGNITE", "actor_id": "exp-0"}], "ACTION", "INVALID_LIGHT_COMMAND"),
    ([command("WAVE", "exp-0", "l1", "waves the lantern")], "ACTION", "INVALID_LIGHT_COMMAND"),
    ([command("IGNITE", "exp-0", "l1", "lights it")] * 2, "ACTION", "DUPLICATE_LIGHT_COMMAND"),
    ("ignite l1", "ACTION", "INVALID_LIGHT_COMMANDS"),
])
def test_the_parser_refuses_malformed_unknown_or_misrouted_commands(commands, route, code):
    with pytest.raises(DecisionError) as refused:
        validate_decision(raw(commands, route), {"lighting": LIGHTING})
    assert refused.value.code == code


def test_the_lit_schemas_are_the_plain_ones_plus_exactly_one_required_field():
    for plain, lit in ((ROUND_SCHEMA, LIT_ROUND_SCHEMA), (SPEAKER_ROUND_SCHEMA, LIT_SPEAKER_ROUND_SCHEMA),
                       (NPC_COMMAND_ROUND_SCHEMA, LIT_NPC_COMMAND_ROUND_SCHEMA)):
        assert lit_variant(plain) is lit and lit is not plain
        assert "light_commands" not in plain["properties"] and "light_commands" not in plain["required"]
        assert set(lit["properties"]) - set(plain["properties"]) == {"light_commands"}
        assert lit["required"] == [*plain["required"], "light_commands"]
        assert lit["additionalProperties"] is False
        assert {k: v for k, v in lit["properties"].items() if k != "light_commands"} == plain["properties"]
    assert lit_variant(SCHEMA) is SCHEMA, "a plain information schema is never extended"
