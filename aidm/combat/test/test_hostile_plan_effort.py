"""AIDM-DES-035.8 (T07): low reasoning effort on the hostile collective CB-02 plan, and nowhere else.
AIDM-DES-001.4.2 (proposed): except that a creature which a spell takes out of that plan keeps the setting in its own.

Controlled transport; no live call, no SQL. The strongest check here is the last kind: the same scenario run with the
setting switched off sends the same bytes apart from the one `reasoning` field.
"""
import json

from fastapi.testclient import TestClient
import pytest

from braider import ContextItem, ModelTarget
from aidm.combat import destination_step, round_agent
from aidm.combat.live_policy import ModelResponseInvalid, OpenAIResponsesPolicy
from aidm.combat.party_plan import COLLECTIVE_SCHEMA, PlanError, SCHEMA, ask_plan, parse_proposal
from aidm.combat.round_agent import ResponsesBraiderRuntime
from aidm.combat.test.test_collective_tactics import FOES, declare, response, routes, service, start
from aidm.combat.test.test_movement import managed_order, movement_plan
from aidm.prompt_registry import instructions_for

LOW = {"effort": "low"}
MOVES = (("orc-01", (2, 0, 0), "alho"), ("orc-02", (10, 0, 0), "alho"))


def _full_round():
    humans = movement_plan(managed_order("alho"), managed_order("sho-rembo"))
    ally = movement_plan(managed_order("evro", agent=True))
    svc, app, transport, _ = service([humans, ally, response(*MOVES)], (6, 3, 1), planned=[routes(*MOVES)])
    with TestClient(app) as client:
        result = declare(client, start(client), "Alho and Sho hold.")
        journal = [(e.kind, e.actor_id) for e in svc._sessions["s1"].engine.journal()]
    return result, journal, transport.calls


def _repaired_plan():
    """A legal first plan that runs into an ally: the existing single batched retry."""
    one, two = (("orc-02", (0, 0, 0), "alho"),), MOVES
    svc, _, transport, _ = service([response(*one), response(*two)], planned=[routes(*one), routes(*two)])
    active = svc._fresh_encounter("effort")
    plan = ask_plan(svc._party_agent, active.engine, text="", required=FOES, human=False, active_combat=True,
                    bundles=active.round_bundles)
    return plan, transport.calls


def test_only_the_hostile_plan_of_a_round_is_sent_at_low_effort():
    result, _, (human, ally, hostile) = _full_round()
    assert result["combat"]["current_round"] == 2, result
    assert hostile["reasoning"] == LOW and json.loads(hostile["input"])["collective_tactics"]["side"]
    assert "reasoning" not in human and "reasoning" not in ally
    # What the brief says must not move: model, ceiling, prompt text, schema, no storage.
    assert (hostile["model"], hostile["max_output_tokens"], hostile["store"]) == ("configured-test-model", 4096, False)
    assert hostile["instructions"] == instructions_for("CB-02") == ally["instructions"]
    assert hostile["text"]["format"]["schema"] == COLLECTIVE_SCHEMA and human["max_output_tokens"] == ally["max_output_tokens"] == 1200


def test_a_repair_of_the_hostile_plan_keeps_low_effort_and_the_same_repair_contract():
    plan, calls = _repaired_plan()
    assert plan.status == "PLAN" and [c.get("reasoning") for c in calls] == [LOW, LOW]
    assert "repair_reason" not in json.loads(calls[0]["input"])["request"]
    assert json.loads(calls[1]["input"])["request"]["repair_reason"]["code"] == "COLLECTIVE_OBSTRUCTION"


def test_the_setting_adds_one_field_and_changes_nothing_else(monkeypatch):
    with_low, low_journal, low_calls = _full_round()
    low_plan, low_repairs = _repaired_plan()
    real = OpenAIResponsesPolicy._invoke
    monkeypatch.setattr(OpenAIResponsesPolicy, "_invoke", lambda self, **kw: real(self, **{**kw, "reasoning_effort": None}))
    without, journal, calls = _full_round()
    plan, repairs = _repaired_plan()
    assert all("reasoning" not in c for c in calls + repairs)
    # Host-generated trace and session identities are not in these requests, so whole bodies can be compared.
    assert [{k: v for k, v in c.items() if k != "reasoning"} for c in low_calls + low_repairs] == calls + repairs
    assert low_journal == journal and with_low["combat"]["current_round"] == without["combat"]["current_round"]
    assert low_plan == plan


def _send(make, context, request=None, **runtime):
    """One request through the shared runtime, returning the body that reached the transport."""
    sent = []

    def transport(payload, key, timeout):
        sent.append(json.loads(payload))
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "{}"}]}]}
    policy = OpenAIResponsesPolicy(api_key="test-only", model="m", transport=transport)
    make(policy, **runtime).invoke(model_target=ModelTarget("openai", "m"), instructions="x", input_text=json.dumps(request or {}),
                                   approved_context={ContextItem.TASK_CONTEXT: json.dumps(context)})
    return sent[0]


PLAN = {"response_schema": SCHEMA, "response_schema_name": "combat_round_plan", "max_output_tokens": 1200, "max_text_chars": 12000}


@pytest.mark.parametrize("runtime, context, request_", [
    ({}, {}, {"operation": "NARRATE"}),                                                                     # CB-03/04/05
    (PLAN, {}, {"operation": "HUMAN"}),                                                                     # CB-01
    (PLAN, {}, {"operation": "INDEPENDENT"}),                                                               # CB-02 stationary
    (PLAN, {"movement_mode": "REVIEWED_DATABASE"}, {"operation": "HUMAN"}),                                 # CB-01 movement
    (PLAN, {"movement_mode": "REVIEWED_DATABASE"}, {"operation": "INDEPENDENT"}),                           # CB-02 allied
    ({"response_schema": SCHEMA, "response_schema_name": "dm_combat_conversation"}, {"facts": {}}, {}),     # DM-01
    ({"response_schema": SCHEMA, "response_schema_name": "dm_combat_conversation"}, {"facts": {}, "collective_tactics": {"x": 1}}, {}),
    ({"response_schema": SCHEMA}, {}, {}),                                                                  # CB-06 single
])
def test_every_other_request_keeps_the_provider_default(runtime, context, request_):
    assert "reasoning" not in _send(ResponsesBraiderRuntime, context, request_, **runtime)


def test_the_collective_context_is_what_selects_low_effort():
    context = {"movement_mode": "REVIEWED_DATABASE", "collective_tactics": {"side": "foes"}}
    assert _send(ResponsesBraiderRuntime, context, {"operation": "INDEPENDENT"}, **PLAN)["reasoning"] == LOW


@pytest.mark.parametrize("operation, actors, effort", [
    ("INDEPENDENT", [{"actor_id": "orc-3", "influence": {"friend_id": "ralt"}}], LOW),
    ("INDEPENDENT", [{"actor_id": "evro", "standing_orders": {}}], None),                                   # the party's own NPC
    ("HUMAN", [{"actor_id": "ralt", "influence": {}}], None)])
def test_a_creature_that_a_spell_has_won_over_keeps_the_effort_of_the_side_it_came_with(operation, actors, effort):
    body = _send(ResponsesBraiderRuntime, {"movement_mode": "REVIEWED_DATABASE", "actors": actors}, {"operation": operation}, **PLAN)
    assert body.get("reasoning") == effort and body["max_output_tokens"] == 1200


def test_direct_policy_calls_and_batch_modifiers_send_no_effort():
    sent = []

    def transport(payload, key, timeout):
        sent.append(json.loads(payload))
        return {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": '{"kind":"HOLD","target_id":null}'}]}]}
    policy = OpenAIResponsesPolicy(api_key="test-only", model="m", transport=transport)
    policy.propose(player_text="hold", actor_id="a", allowed_targets=())
    policy.narrate(verified_events=("A falls.",))
    policy._invoke(instructions="x", input_text="{}", max_output_tokens=4096, max_text_chars=32000,    # CB-06 batch shape
                   response_schema=SCHEMA, response_schema_name="batch_melee_modifiers")
    assert len(sent) == 3 and all("reasoning" not in body for body in sent)


def test_movement_steps_have_no_effort_configured():
    """CB-02S: its request builder is separately pinned by test_destination_step; its production settings stay empty."""
    assert destination_step.EXTRA_BODY == {} and not any(destination_step.ESCALATION.values())


@pytest.mark.parametrize("effort", ["none", "medium", "high", "", 1, {"effort": "low"}])
def test_an_unapproved_effort_cannot_be_sent(effort):
    def never(*_):
        raise AssertionError("sent")
    policy = OpenAIResponsesPolicy(api_key="test-only", model="m", transport=never)
    with pytest.raises(ValueError, match="Unapproved reasoning effort"):
        policy._invoke(instructions="x", input_text="{}", reasoning_effort=effort)
    assert round_agent.HOSTILE_PLAN_REASONING_EFFORT == "low"


def test_incomplete_and_malformed_hostile_answers_are_still_refused():
    incomplete = {"status": "incomplete", "output": [{"type": "message", "content": [{"type": "output_text", "text": "{}"}]}]}
    policy = OpenAIResponsesPolicy(api_key="test-only", model="m", transport=lambda *_: incomplete)
    runtime = ResponsesBraiderRuntime(policy, **PLAN)
    context = {"movement_mode": "REVIEWED_DATABASE", "collective_tactics": {"side": "foes"}}
    with pytest.raises(ModelResponseInvalid):
        runtime.invoke(model_target=ModelTarget("openai", "m"), instructions="x", input_text='{"operation":"INDEPENDENT"}',
                       approved_context={ContextItem.TASK_CONTEXT: json.dumps(context)})
    bad = response(*MOVES)
    bad["orders"][0]["approach"] = True                    # a collective plan may never ask for an approach
    with pytest.raises(PlanError):
        parse_proposal(json.dumps(bad), movement_enabled=True, independent=True, collective=True)
