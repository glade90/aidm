"""DES-015.5 actual DM transport and read-only gateway contract tests.

The response doubles are explicitly injected test data, not semantic UAT.
No assertion that fake transport proves language understanding.
"""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.test.test_combat_session import make_app, start, act, log, WIN_FACES
from aidm.combat.test.test_condition_runtime import make_app as clock_app
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.dm.combat_queries import CombatConversationAgent, validate_decision, facts_for


def snapshot(service, source):
    active = service._sessions["s1"]
    engine = active.engine
    return (engine.snapshot(), engine.journal(), engine._pending,
            set(active.seen_actions), active.last_narrated_seq, source.cursor,
            engine.spatial_provider.snapshot(), engine.saving_throws.journal())


def reply(route, answer="", evidence=()):
    return {"route": route, "answer": answer, "evidence": list(evidence)}


class Transport:
    """A queue of model proposals, not a classifier or answer generator."""
    def __init__(self, proposals):
        self.proposals = list(proposals)
        self.calls = []
    def __call__(self, body, key, timeout):
        body = json.loads(body)
        self.calls.append(body)
        assert body["store"] is False
        assert body["model"] == "configured-test-model"
        assert body["text"]["format"]["name"] == "dm_combat_conversation"
        assert body["text"]["format"]["strict"] is True
        proposal = self.proposals.pop(0)
        if isinstance(proposal, Exception):
            raise proposal
        return {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(proposal) if not isinstance(proposal, str) else proposal}]}]}
    def agent(self):
        return CombatConversationAgent.from_live_policy(OpenAIResponsesPolicy(
            api_key="fixture-key-not-live", model="configured-test-model", transport=self))


def inputs(t):
    return [json.loads(x["input"]) for x in t.calls]


@pytest.mark.parametrize("question,answer,evidence", [
    ("is evrro still among us", "Evro is alive with 8/8 HP.", ("actor:evro",)),
    ("how bad is his health", "Evro has 8/8 HP.", ("actor:evro",)),
    ("who came down here with me", "Three adventurers: Alho, Evro and Sho-Rembo.", ("party",)),
    ("whats the party count", "Three party members.", ("party",)),
    ("count the foes who can still fight", "Three visible opponents remain.", ("opponents",)),
    ("what's in the fighter's hands", "Alho is wielding Flail.", ("actor:alho",)),
    ("what does Evro have eqipped", "Evro has a recorded Longsword, Plate mail and Ordinary shield.", ("actor:evro",)),
    ("how many flails have we got", "One recorded equipped Flail; complete inventory is unknown.", ("known_party_equipment",)),
    ("exact opponent hp please", "I cannot confirm protected opponent HP.", ("scope",)),
    ("is Ralt with us", "Ralt is not in the current party roster.", ("party",)),
])
def test_semantic_model_proposal_grounding_and_read_only_gateway(question, answer, evidence):
    t = Transport([reply("INFORMATION", answer, evidence), reply("ACTION")])
    app, service, sources = make_app(conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        before = snapshot(service, sources[0])
        result = act(client, v, question, action_id="read")
        assert result["status"] == "NEEDS_PLAYER_INPUT" and answer in result["message"]
        assert result["combat"]["next_decision"] == v["next_decision"]
        assert result["combat"]["new_log_entries"] == []
        assert snapshot(service, sources[0]) == before
        sent = inputs(t)
        assert [x["request"]["operation"] for x in sent] == ["INTERPRET"]
        assert sent[0]["request"]["utterance"] == question
        facts = sent[0]["facts"]
        assert facts["party"]["count"] == 3
        assert facts["actor:evro"]["hp"] == 8
        assert facts["actor:alho"]["selected_weapon"] == "Flail"
        assert facts["known_party_equipment"]["counts"]["Flail"] == 1
        assert "hp" not in facts["actor:orc-01"] and "selected_weapon" not in facts["actor:orc-01"]
        assert "hidden_traits" not in json.dumps(facts)
        assert "armor_class" not in facts["actor:orc-01"]
        assert not any(k.startswith("stat:orc-") for k in facts)
        assert len(t.calls) == 1
        result = act(client, v, "HOLD", action_id="read")
        assert result["combat"]["state_version"] > v["state_version"]


def test_context_followup_and_reset_isolation():
    t = Transport([reply("INFORMATION", "Evro has 8/8 HP.", ("actor:evro",)),
        reply("INFORMATION", "He is wielding Longsword.", ("actor:evro",)),
        reply("INFORMATION", "Three adventurers.", ("party",))])
    app, service, sources = make_app(conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        before = snapshot(service, sources[0])
        act(client, v, "how is Evro doing", action_id="context1")
        answer = act(client, v, "and what has he got in his hand", action_id="context2")
        assert "Longsword" in answer["message"] and snapshot(service, sources[0]) == before
        assert inputs(t)[1]["conversation"] == [{"utterance":"how is Evro doing","answer":"Evro has 8/8 HP."}]
        result = client.post("/api/turn", json={"session_id":"s1","combat":{
            "kind":"RESET","encounter_id":v["encounter_id"]}}).json()
        act(client, result["combat"], "number in party", action_id="new-context")
        assert inputs(t)[2]["conversation"] == []


@pytest.mark.parametrize("proposals", [
    [reply("ACTION",123,())]*3,
    [reply("INFORMATION",None,())]*3,
    [RuntimeError("do not leak credential")]*3,
    ['{"route":"ACTION","route":"INFORMATION","answer":"","evidence":[]}']*3,
])
def test_invalid_model_never_falls_into_action_and_has_three_attempt_limit(proposals):
    t = Transport(proposals)
    app, service, sources = make_app(conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        before = snapshot(service, sources[0])
        result = act(client, v, "unknown ambiguous message", action_id="invalid")
        if isinstance(proposals[0], RuntimeError):
            # Unknown provider failures are technical, never a semantic repair.
            assert result["status"] == "BLOCKED"
            assert "no action was committed" in result["message"].lower()
            assert len(t.calls) == 1
        else:
            assert "no action was taken" in result["message"]
            assert result["status"] == "NEEDS_PLAYER_INPUT"
            assert len(t.calls) == 3
        assert snapshot(service, sources[0]) == before
        assert "credential" not in result["message"]


def test_repair_feedback_and_mixed_question_never_executes():
    t = Transport([reply("INFORMATION",None,("wrong",)),
        reply("CLARIFY","Are you asking about the foe or ordering an attack?")])
    app, service, sources = make_app(conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        before = snapshot(service, sources[0])
        result = act(client, v, "is that enemy alive attack it", action_id="mixed")
        assert "ordering an attack?" in result["message"]
        assert len(t.calls) == 2 and snapshot(service, sources[0]) == before
        assert inputs(t)[1]["request"]["repair_reason"] == "ANSWER_REQUIRED"


@pytest.mark.parametrize("faces,hp,status",[
    ((2,6,19,6,11,17,1),1,"alive"),
    ((2,6,19,6,11,17,3),0,"down; death not confirmed"),
])
def test_injured_or_down_authoritative_facts(faces,hp,status):
    t = Transport([reply("INFORMATION","Evro's current state is recorded.",("actor:evro",))])
    app, service, sources = make_app(faces=faces,conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        before = snapshot(service,sources[0])
        act(client,v,"what shape is he in",action_id="hp-read")
        facts=inputs(t)[0]["facts"]
        assert facts["actor:evro"]["hp"]==hp and facts["actor:evro"]["status"]==status
        assert snapshot(service,sources[0])==before


def test_clock_condition_ledger_invariance_and_legal_action():
    t = Transport([reply("INFORMATION","Evro is alive.",("actor:evro",)),reply("ACTION")])
    app,service,runtimes,clock,_,dice,model,_=clock_app(faces=WIN_FACES,enabled=False,conversation_agent=t.agent())
    with TestClient(app) as client:
        v=start(client)["combat"]
        before=snapshot(service,dice)
        clock_before=clock.snapshot()
        cond_before=runtimes[0].conditions.snapshot()
        act(client,v,"how is Evro",action_id="clock-query")
        assert snapshot(service,dice)==before and clock.snapshot()==clock_before
        assert runtimes[0].conditions.snapshot()==cond_before
        result=act(client,v,"HOLD",action_id="clock-query")
        assert result["combat"]["state_version"]>v["state_version"]


def test_unverified_weapon_unknown_and_stale_or_foreign_no_model_call():
    from aidm.combat.rules_reference import RuleProfile
    t=Transport([reply("INFORMATION","I cannot confirm the currently wielded weapon.",("actor:alho",))])
    app,service,sources=make_app(rule_profile=RuleProfile(fixture_loadout_confirmed=True),
                                 conversation_agent=t.agent())
    with TestClient(app) as client:
        v=start(client)["combat"]
        before=snapshot(service,sources[0])
        for opts in ({"token":"stale"},{"version":99},{"actor":"evro"},{"session":"foreign"}):
            result=act(client,v,"what weapon",action_id="stale",**opts)
            assert result["status"]=="BLOCKED"
        assert not t.calls
        raw=client.post("/api/turn",json={"session_id":"s1","message":"question",
            "combat":{"kind":"QUERY","encounter_id":v["encounter_id"],"query":{"type":"HP"}}})
        assert raw.status_code==422 and not t.calls
        act(client,v,"what is in my hand",action_id="weapon")
        assert inputs(t)[0]["facts"]["actor:alho"]["selected_weapon"] is None
        assert snapshot(service,sources[0])==before


def test_selected_weapon_agrees_with_actual_engine():
    from aidm.combat.state import EquipmentRef
    from aidm.combat.dice import FixedRollSource
    from aidm.combat.session import CombatSessionService
    from aidm.combat.test.test_combat_session import FakeLogger
    from aidm.config import load_config
    from aidm.web.app import create_chat_app
    d=canonical_three_vs_three().encounter
    a=d.party.members[0]
    a=replace(a,equipped_items=(*a.equipped_items,
        EquipmentRef("longsword","Longsword","synthetic.query-selection")),wielded_weapon_ref="longsword")
    d=replace(d,party=replace(d.party,side=replace(d.party.side,members=(a,*d.party.members[1:]))))
    source=FixedRollSource((6,2,20,4))
    t=Transport([reply("INFORMATION","Alho is wielding Longsword.",("actor:alho",)),reply("ACTION")])
    service=CombatSessionService(prototype_encounter=d,roll_source_factory=lambda:source,conversation_agent=t.agent())
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),combat_session_handler=service)
    with TestClient(app) as client:
        v=start(client)["combat"]
        before=snapshot(service,source)
        act(client,v,"what am I wielding",action_id="selected")
        assert inputs(t)[0]["facts"]["actor:alho"]["selected_weapon"]=="Longsword"
        assert snapshot(service,source)==before
        act(client,v,"Orc 1",action_id="selected")
        resolved=next(e for e in service._sessions["s1"].engine.journal() if e.kind=="MELEE_RESOLVED")
        assert resolved.details["weapon_id"]=="longsword"


def test_live_policy_auto_composes_dm_agent_using_same_transport():
    from aidm.combat.session import CombatSessionService
    from aidm.combat.round_agent import CombatRoundAgent
    t=Transport([reply("INFORMATION","Three party members.",("party",))])
    policy=OpenAIResponsesPolicy(api_key="fixture-key-not-live",model="configured-test-model",transport=t)
    for specialist in (policy,CombatRoundAgent.from_live_policy(policy)):
        service=CombatSessionService(intent_policy=specialist)
        assert service._conversation_agent._runtime._policy is policy


def test_fact_builder_never_copies_extra_private_fields():
    facts=facts_for((
        {"actor_id":"pc","name":"PC","side_id":"party","hp_current":1,"hp_max":4,"secret":"hidden"},
        {"actor_id":"foe","name":"Foe","side_id":"other","hp_current":999,"ac":1,"hidden_traits":["private"]},
    ),party_side="party",pending_actor="pc",allowed_targets=("foe",),round_index=1)
    assert "secret" not in json.dumps(facts) and "999" not in json.dumps(facts)
    assert facts["actor:foe"]=={"name":"Foe","side":"opponent","status":"still in the fight"}


@pytest.mark.parametrize("proposals", [
    [RuntimeError("transport unavailable"), reply("ACTION")],
    [reply("INFORMATION",None,("not-authorised",)), reply("ACTION")],
])
def test_uncertain_interpretation_cannot_be_repaired_into_action(proposals):
    t = Transport(proposals)
    app, service, sources = make_app(conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        before = snapshot(service, sources[0])
        result = act(client, v, "Can we do something about that orc?", action_id="uncertain")
        if isinstance(proposals[0], RuntimeError):
            assert result["status"] == "BLOCKED"
            assert "no action was committed" in result["message"].lower()
            assert len(t.calls) == 1  # no technical error enters a DM repair
        else:
            assert result["status"] == "NEEDS_PLAYER_INPUT"
            assert "no action was taken" in result["message"]
            assert len(t.calls) == len(proposals)
        assert snapshot(service, sources[0]) == before


def test_timeout_clean_retry_is_not_semantic_repair():
    t = Transport([TimeoutError("private"), reply("INFORMATION", "Three party members.", ("party",))])
    app, service, sources = make_app(conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        before = snapshot(service, sources[0])
        result = act(client, v, "How many are in my party?", action_id="timeout-read")
        assert "Three party members." in result["message"]
        assert result["status"] == "NEEDS_PLAYER_INPUT"
        assert len(t.calls) == 2 and t.calls[0] == t.calls[1]
        assert snapshot(service, sources[0]) == before


def test_actual_default_web_factory_uses_configured_dm_transport(monkeypatch, caplog):
    import importlib
    from aidm.combat.dice import FixedRollSource
    from aidm.combat.session import CombatSessionService
    from aidm.combat.test.test_combat_session import FakeLogger
    from aidm.config import load_config
    module = importlib.import_module("aidm.web.app")
    t = Transport([reply("INFORMATION","Three party members.",("party",))])
    source = FixedRollSource((6,2))
    captured = {}
    def provider(*, api_key, model):
        assert api_key == "fixture-key-not-live" and model == "configured-test-model"
        return OpenAIResponsesPolicy(api_key=api_key,model=model,transport=t)
    def service(**kwargs):
        obj = CombatSessionService(**kwargs,roll_source_factory=lambda:source)
        captured["service"] = obj
        return obj
    monkeypatch.setattr(module,"OpenAIResponsesPolicy",provider)
    monkeypatch.setattr(module,"CombatSessionService",service)
    settings=load_config(environ={"AIDM_MODE":"test","AIDM_LIVE_LLM":"1",
        "AIDM_LLM_MODEL":"configured-test-model","OPENAI_API_KEY":"fixture-key-not-live"},
        required_secrets=("OPENAI_API_KEY",))
    app=module.create_chat_app(settings=settings,logger=FakeLogger(),whole_party=False)
    with TestClient(app) as client:
        v=start(client)["combat"]
        before=snapshot(captured["service"],source)
        result=act(client,v,"how big is our expedition",action_id="configured-model")
        assert "Three party members" in result["message"]
        assert snapshot(captured["service"],source)==before
        assert len(t.calls)==1
        assert "transport=injected_runtime" in caplog.text
        assert "accepted_route=INFORMATION" in caplog.text
        assert "fixture-key-not-live" not in caplog.text


@pytest.mark.parametrize("entry", ["2", "Orc 2", "HOLD"])
def test_exact_ui_choice_cannot_be_blocked_by_dm_transport(entry):
    # No model response available at all. Existing exact UI choices still work.
    t = Transport([])
    app, service, sources = make_app(faces=(6,2,1,1), conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        result = act(client, v, entry, action_id="ui-choice")
        assert result["combat"]["next_decision"]["actor_id"] == "sho-rembo"
        assert result["combat"]["state_version"] > v["state_version"]
        assert t.calls == []


@pytest.mark.parametrize("route", ["UNKNOWN", "UNSUPPORTED", "CLARIFY"])
def test_safe_nonaction_route_is_not_a_provider_failure(route, caplog):
    t = Transport([reply(route, "That is not established by the current encounter.")])
    app, service, sources = make_app(conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        before = snapshot(service, sources[0])
        answer = act(client, v, "an open-ended utterance", action_id="safe")
        assert "That is not established" in answer["message"]
        assert "no action was taken" not in answer["message"]
        assert snapshot(service, sources[0]) == before
        assert len(t.calls) == 1
        assert "accepted_route=" + route in caplog.text


def test_repair_diagnostics_are_reason_coded_and_redacted(caplog):
    import logging
    t = Transport([reply("INFORMATION", "", ("unknown-private-key",)),
                   reply("UNKNOWN", "The information is unavailable.")])
    app, service, sources = make_app(conversation_agent=t.agent())
    with caplog.at_level(logging.DEBUG, logger="aidm.dm.combat_conversation"):
        with TestClient(app) as client:
            v = start(client)["combat"]
            before = snapshot(service, sources[0])
            act(client, v, "a question", action_id="repair")
            assert snapshot(service, sources[0]) == before
    assert inputs(t)[1]["request"]["repair_reason"] == "ANSWER_REQUIRED"
    assert "validation=ANSWER_REQUIRED" in caplog.text
    assert "redacted_proposal" in caplog.text
    assert "private-input-token" not in caplog.text
    assert "unknown-private-key" not in caplog.text


def test_free_form_order_still_uses_existing_combat_specialist():
    from aidm.combat.test.test_combat_session import _LivePolicyThatMisreadsDigits
    policy = _LivePolicyThatMisreadsDigits()
    t = Transport([reply("ACTION", None)])
    app, service, sources = make_app(faces=(6,2,1,1), policy=policy, conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        result = act(client, v, "I slash the first orc", action_id="prose-order")
        assert len(t.calls) == 1 and len(policy.proposals) == 1
        assert result["combat"]["next_decision"]["actor_id"] == "sho-rembo"


@pytest.mark.parametrize("refs", [(), ("party:count", "party:members"), ("not-authorised",)])
def test_ordinary_answer_not_rejected_for_advisory_references(refs):
    t = Transport([reply("INFORMATION", "There are 3 members in your party.", refs)])
    app, service, sources = make_app(conversation_agent=t.agent())
    with TestClient(app) as client:
        v = start(client)["combat"]
        before = snapshot(service, sources[0])
        answer = act(client, v, "how many members of our party are there?", action_id="party-count")
        assert "There are 3 members in your party." in answer["message"]
        assert len(t.calls) == 1 and snapshot(service, sources[0]) == before
        facts = inputs(t)[0]["facts"]
        assert facts["party"]["count"] == 3
        for k, value in facts.items():
            if k.startswith("actor:") and value["side"] == "opponent":
                assert set(value) == {"name", "side", "status"}
        instructions = t.calls[0]["instructions"]
        assert "Never disclose or guess monster HP, AC, special abilities," in instructions
        assert "items, inventory, treasure" in instructions


def test_advisory_keys_do_not_grant_access_or_authorise_action():
    from aidm.dm.combat_queries import DecisionError
    facts = {"party": {"count": 3}}
    r = validate_decision(json.dumps(reply("INFORMATION", "There are 3.", ("party:count", "private:orc"))), facts)
    assert r.answer == "There are 3." and r.evidence == ()
    action = validate_decision(json.dumps(reply("ACTION", None, ("unknown", "party"))), facts)
    assert action.route == "ACTION" and action.answer == "" and action.evidence == ()
    mixed = validate_decision(json.dumps(reply("ACTION", "Ambiguous answer", ("unknown",))), facts)
    assert mixed.route == "ACTION" and mixed.answer == "" and mixed.evidence == ()

