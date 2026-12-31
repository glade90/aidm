"""DES-004.3.1 real engine + HTTP tests; explicit model-response doubles."""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.combat.dice import FixedRollSource
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.party_plan import PartyPlanAgent, Order, Proposal, PlanError, order_dict, parse_proposal
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.conversation_fixture import FixtureConversation
from aidm.config import load_config
from aidm.web.app import create_chat_app


def order(actor, action="ATTACK_MELEE", weapon=None, target="orc-01",
          provenance="EXPLICIT", prior=None, delay=None):
    return Order(actor,action,weapon,target,provenance,prior,delay)


ALHO=order("alho",weapon="flail")
SHO=order("sho-rembo",weapon="handaxe",target="orc-02")
HOLD=order("sho-rembo","HOLD",None,None)


def plan(*orders, status="PLAN", focus=None, message=None):
    return {"status":status, "orders":[order_dict(o) for o in orders],
            "clarify_actor":focus, "message":message}


class Transport:
    def __init__(self, responses):
        self.responses=list(responses)
        self.calls=[]
    def __call__(self, body, key, timeout):
        body=json.loads(body)
        self.calls.append(body)
        assert body["model"]=="configured-test-model" and body["store"] is False
        assert body["text"]["format"]["name"]=="combat_round_plan"
        response=self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return {"status":"completed","output":[{"type":"message","content":[
            {"type":"output_text","text":json.dumps(response) if not isinstance(response,str) else response}]}]}
    def agent(self):
        return PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(
            api_key="test-only", model="configured-test-model", transport=self)))


class NarrationPolicy:
    mode="INJECTED_POLICY"
    narrate_on_round_complete=True
    def __init__(self): self.calls=[]
    def propose(self, **kwargs): raise AssertionError("No routine per-actor proposal")
    def narrate(self, *, verified_events):
        self.calls.append(verified_events)
        return "The verified exchange concludes."


def make(responses, *, faces=(6,2,*([1]*6),6,2,*([1]*6)), fixture=None, missile=False,
         prototype=None, conversation=None, condition_factory=None):
    transport=Transport(responses)
    source=FixedRollSource(faces)
    policy=NarrationPolicy()
    kwargs={}
    if missile:
        from aidm.combat.missile_fixtures import missile_test_battle, missile_test_context
        fixture,_=missile_test_battle()
        kwargs["missile_context_factory"]=missile_test_context
    service=CombatSessionService(whole_party=True, party_plan_agent=transport.agent(),
        intent_policy=policy,roll_source_factory=lambda:source,
        battle_fixtures=(fixture,) if fixture else (),prototype_encounter=prototype,
        conversation_agent=conversation,condition_runtime_factory=condition_factory,**kwargs)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=service)
    return app,service,transport,source,policy,fixture


def start(client, fixture=None, session="s1"):
    body={"kind":"START"}
    if fixture: body["fixture_id"]=fixture.fixture_id
    response=client.post("/api/turn",json={"session_id":session,"combat":body})
    assert response.status_code==200,response.text
    value=response.json()
    assert value["status"]=="NEEDS_PLAYER_INPUT", value
    return value["combat"]


def declare(client, view, text, *, ident="d1", session="s1", **changes):
    d=view["next_decision"]
    body={"kind":"DECLARE","encounter_id":view["encounter_id"],"decision_token":d["decision_token"],
        "expected_encounter_version":view["state_version"],"client_action_id":ident,
        "log_since_sequence":view["log_next_cursor"]}
    if d["actor_id"] is not None: body["actor_id"]=d["actor_id"]
    body.update(changes)
    response=client.post("/api/turn",json={"session_id":session,"message":text,
        "correlation_id":"corr-"+ident,"combat":body})
    assert response.status_code==200,response.text
    return response.json()


def state(active,source):
    e=active.engine
    return (e.snapshot(),e.journal(),e._pending,source.cursor,e.ammunition_snapshot(),
            set(active.seen_actions),tuple(active.round_history),e.dice)


def events(engine,kind):
    return [x for x in engine.journal() if x.kind==kind]


def test_start_declaration_complete_round_inheritance_and_replay():
    t1=plan(ALHO,SHO)
    t2=plan(replace(ALHO,provenance="INHERITED",inherit_round=1),HOLD)
    app,svc,t,source,policy,_=make([t1,t2])
    with TestClient(app) as client:
        v=start(client)
        a=svc._sessions["s1"]
        e=a.engine
        assert source.cursor==0 and not events(e,"SIDE_INITIATIVE")
        assert v["next_decision"]["actor_id"] is None and v["next_decision"]["input_label"]=="Party:"
        assert v["phase_label"]=="PRE_INITIATIVE"
        first=declare(client,v,"Alho uses his flail against Orc 1 and Sho attacks Orc 2 with her axe.")
        v2=first["combat"]
        assert v2["current_round"]==2 and v2["next_decision"]["input_kind"]=="PARTY_DECLARATION"
        assert source.cursor==8 and len(policy.calls)==1
        assert len(events(e,"MELEE_RESOLVED"))==6
        accepted=events(e,"ROUND_INTENTIONS_ACCEPTED")[0]
        assert accepted.seq<events(e,"SIDE_INITIATIVE")[0].seq
        assert accepted.details["private_original_player_text"].startswith("Alho uses")
        assert {x["actor_id"] for x in accepted.details["intents"] if x["provenance"]=="AGENT"}=={
            "evro","orc-01","orc-02","orc-03"}
        assert e._pending is None
        before=state(a,source)
        replay=declare(client,v,"repeat",ident="d1")
        assert replay["status"]=="BLOCKED" and state(a,source)==before and len(t.calls)==1
        second=declare(client,v2,"Alho repeats; Sho holds this round.",ident="d2")
        assert second["combat"]["current_round"]==3 and len(policy.calls)==2
        accepted2=events(e,"ROUND_INTENTIONS_ACCEPTED")[1]
        assert next(x for x in accepted2.details["intents"] if x["actor_id"]=="alho")["provenance"]=="INHERITED"
        context=json.loads(t.calls[1]["input"])
        assert context["accepted_history"][0]["round"]==1
        assert context["request"]["original_player_text"]=="Alho repeats; Sho holds this round."
        assert len(events(e,"SIDE_INITIATIVE"))==2


@pytest.mark.parametrize("bad",[
    plan(replace(ALHO,weapon_ref="not-owned"),SHO),
    plan(replace(ALHO,provenance="INHERITED",inherit_round=1),SHO),
])
def test_illegal_plan_never_rolls_or_silently_substitutes(bad):
    app,svc,t,source,policy,_=make([bad,plan(ALHO,SHO)])
    with TestClient(app) as client:
        v=start(client); a=svc._sessions["s1"]; before=state(a,source)
        result=declare(client,v,"An invalid order")
        assert result["status"]=="NEEDS_PLAYER_INPUT"
        assert "No initiative was rolled" in result["message"]
        assert state(a,source)==before and len(t.calls)==1 and not policy.calls


def test_an_impossible_target_is_never_replaced_and_costs_nobody_else_an_order():
    app,svc,t,source,policy,_=make([plan(ALHO,replace(SHO,target_id="secret-actor")),plan(ALHO,SHO)])
    with TestClient(app) as client:
        v=start(client); a=svc._sessions["s1"]; before=(a.engine.version,a.engine.journal(),source.cursor)
        result=declare(client,v,"An invalid order")
        assert result["status"]=="NEEDS_PLAYER_INPUT" and result["message"]==(
            "The round has not started.\n\nNobody in the party can see that target now. What does Sho-Rembo do instead?")
        assert (a.engine.version,a.engine.journal(),source.cursor)==before and len(t.calls)==1 and not policy.calls
        assert [o.actor_id for o in a.round_draft]==["alho"]


@pytest.mark.parametrize("bad",[
    plan(ALHO),plan(ALHO,ALHO,SHO),plan(ALHO,SHO,order("evro",weapon="longsword")),
    '{"status":"PLAN","orders":[],"orders":[],"clarify_actor":null,"message":null}',
])
def test_malformed_or_missing_plan_has_three_total_attempts_and_feedback(bad):
    app,svc,t,source,policy,_=make([bad]*3)
    with TestClient(app) as client:
        v=start(client); a=svc._sessions["s1"]; before=state(a,source)
        result=declare(client,v,"Issue a round order")
        assert result["status"]=="NEEDS_PLAYER_INPUT"
        assert state(a,source)==before and len(t.calls)==3
        assert json.loads(t.calls[1]["input"])["request"]["repair_reason"]["code"]


def test_actor_clarification_retains_other_draft_query_and_stale_token():
    dm=FixtureConversation({"What is Evro holding?":"Evro is wielding Longsword."})
    app,svc,t,source,policy,_=make([
        plan(SHO,status="CLARIFY",focus="alho",message="Which weapon should Alho use?"),
        plan(ALHO)],conversation=dm)
    with TestClient(app) as client:
        v=start(client); a=svc._sessions["s1"]; before=state(a,source)
        first=declare(client,v,"Sho uses her axe; Alho attacks.",ident="first")
        focus=first["combat"]
        assert focus["next_decision"]["input_kind"]=="ACTOR_CLARIFICATION"
        assert focus["next_decision"]["input_label"]=="Alho:" and focus["next_decision"]["actor_id"]=="alho"
        assert a.round_draft==(SHO,) and state(a,source)==before
        assert focus["next_decision"]["decision_token"]!=v["next_decision"]["decision_token"]
        read=declare(client,focus,"What is Evro holding?",ident="question")
        assert "Longsword" in read["message"] and a.round_draft==(SHO,) and len(t.calls)==1
        assert state(a,source)==before
        assert declare(client,v,"try stale",ident="stale")["status"]=="BLOCKED"
        second=declare(client,focus,"Use the flail on Orc 1.",ident="answer")
        assert second["combat"]["next_decision"]["input_label"]=="Party:"
        assert len(events(a.engine,"SIDE_INITIATIVE"))==1 and len(policy.calls)==1
        ctx=json.loads(t.calls[1]["input"])
        assert ctx["draft"]==[order_dict(SHO)]
        assert ctx["clarification"]["actor_id"]=="alho"


def test_missile_phase_uses_shared_scheduler_and_mock_ammunition():
    sho=replace(SHO,action="ATTACK_MISSILE",weapon_ref="shortbow")
    app,svc,t,source,policy,f=make([plan(ALHO,sho)],missile=True)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        assert e.ammunition_snapshot()[("sho-rembo","shortbow")]==4
        result=declare(client,v,"Alho uses the flail; Sho shoots Orc 2.")
        assert result["combat"]["current_round"]==2
        assert e.ammunition_snapshot()[("sho-rembo","shortbow")]==3
        shot=events(e,"MISSILE_RESOLVED")[0]
        assert shot.seq<events(e,"MELEE_RESOLVED")[0].seq
        assert shot.details["weapon_id"]=="shortbow"
        assert len(events(e,"SIDE_INITIATIVE"))==1
        assert any("shortbow" in x.lower() for x in policy.calls[0])


def test_generic_creature_delay_and_two_handed_attack_in_one_lane():
    from aidm.combat.state import EquipmentRef
    from aidm.combat.modifiers import RuleBundle
    d=canonical_three_vs_three().encounter
    a=d.party.members[0]; a=replace(a,equipped_items=(EquipmentRef("battleaxe","Battleaxe","synthetic"),),
                                  wielded_weapon_ref="battleaxe",armor_class_source=3)
    force=d.opposing_forces[0]; enemy=force.side.members[0]
    enemy=replace(enemy,equipped_items=(EquipmentRef("battleaxe","Battleaxe","synthetic"),),
                  wielded_weapon_ref="battleaxe")
    d=replace(d,party=replace(d.party,side=replace(d.party.side,members=(a,*d.party.members[1:]))),
              opposing_forces=(replace(force,side=replace(force.side,members=(enemy,*force.side.members[1:]))),))
    b=RuleBundle(enemy.source_ref,"synthetic-v1","This creature always attacks after ordinary attacks.",
        (enemy.encounter_actor_id,),source_field="SpecialAttacksFeatures")
    key=b.source_id+"@"+b.source_version
    independent=order(enemy.encounter_actor_id,weapon="battleaxe",target="alho",provenance="AGENT",delay=key)
    app,svc,t,source,policy,_=make([plan(replace(ALHO,weapon_ref="battleaxe"),SHO),plan(independent)],prototype=d)
    with TestClient(app) as client:
        v=start(client); active=svc._sessions["s1"]; active.round_bundles=(b,)
        result=declare(client,v,"Alho uses his battleaxe and Sho uses her handaxe.")
        assert result["combat"]["current_round"]==2
        engine=active.engine
        lanes=events(engine,"INITIATIVE_LANE_STARTED")
        delayed=[l for l in lanes if l.details["delayed"]]
        assert len(delayed)==1
        assert delayed[0].details["actor_ids"]==["alho","orc-01"]
        assert len(delayed[0].details["delay_sources"]["orc-01"])==2
        assert len(events(engine,"SIDE_INITIATIVE"))==1
        human_ctx=json.loads(t.calls[0]["input"])
        agent_ctx=json.loads(t.calls[1]["input"])
        assert key not in json.dumps(human_ctx)
        assert "combat_objective" not in human_ctx
        assert agent_ctx["combat_objective"] == (
            "The listed actors are engaged in active hostile melee combat. "
            "Their objective is to defend themselves and overcome their opponents."
        )
        assert agent_ctx["request"]["original_player_text"] == ""
        assert agent_ctx["actors"][0]["source_guidance"][key]==b.combat_guidance
        assert key not in json.dumps(result)
        assert len(t.calls)==2


def test_active_combat_objective_does_not_force_attack_or_draw_dice():
    from aidm.combat.modifiers import RuleBundle
    from aidm.combat.party_plan import independent_orders
    from aidm.combat.test.test_engine import make_engine
    e, source = make_engine([])
    actor = e._actors["orc-01"]
    b = RuleBundle(actor.source_ref, "synthetic-v1",
        "The creature may elect to wait in combat.",
        ("orc-01",), source_field="SpecialAttacksFeatures")
    held = order("orc-01", "HOLD", None, None, provenance="AGENT")
    transport = Transport([plan(held)])
    before = e.snapshot(), e.journal(), source.cursor
    result = independent_orders(e, ("orc-01",), bundles=(b,),
        agent=transport.agent(), trace_id="active-combat-hold")
    assert result == (held,)
    assert (e.snapshot(), e.journal(), source.cursor) == before
    assert len(transport.calls) == 1
    context = json.loads(transport.calls[0]["input"])
    assert context["combat_objective"].startswith(
        "The listed actors are engaged in active hostile ")
    assert context["request"]["operation"] == "INDEPENDENT"
    assert context["request"]["original_player_text"] == ""
    assert context["accepted_history"] == context["draft"] == []


def test_reset_invalidates_declaration_history_and_tokens():
    app,svc,t,source,policy,_=make([plan(ALHO,SHO)])
    with TestClient(app) as client:
        v=start(client); completed=declare(client,v,"Both attack")["combat"]
        result=client.post("/api/turn",json={"session_id":"s1","combat":{
            "kind":"RESET","encounter_id":v["encounter_id"]}}).json()
        assert result["combat"]["current_round"]==1
        assert result["combat"]["next_decision"]["input_label"]=="Party:"
        assert svc._sessions["s1"].round_history==[]
        assert declare(client,completed,"stale after reset",ident="stale")["status"]=="BLOCKED"


def test_weapon_switch_with_different_damage_die_and_read_only_query():
    from aidm.combat.state import EquipmentRef
    d=canonical_three_vs_three().encounter
    a=d.party.members[0]
    a=replace(a,equipped_items=(*a.equipped_items,EquipmentRef("handaxe","Handaxe","synthetic")),
              armor_class_source=3)
    d=replace(d,party=replace(d.party,side=replace(d.party.side,members=(a,*d.party.members[1:]))))
    from aidm.combat.test.test_read_only_queries import Transport as DMTransport
    dm=DMTransport([{"route":"ACTION","answer":None,"evidence":[],"intent_updates":[
        {"actor_id":"alho","quote":"Alho switches to his handaxe and attacks","weapon_ref":"handaxe",
         "weapon_quote":"handaxe","ordinary_attack":False,"target_id":None,
         "weapon_choice_purpose":"ROUND_ORDER","round_action_quote":"attacks"}]}])
    app,svc,t,source,policy,_=make([plan(replace(ALHO,weapon_ref="handaxe"),SHO)],prototype=d,
                                  conversation=dm.agent())
    with TestClient(app) as client:
        v=start(client); active=svc._sessions["s1"]; engine=active.engine
        assert engine.dice.damage["alho"].sides==8
        result=declare(client,v,"Alho switches to his handaxe and attacks; Sho attacks.")
        assert result["combat"]["current_round"]==2
        assert engine.dice.damage["alho"].sides==6
        assert next(x for x in engine.player_query_actors() if x["actor_id"]=="alho")["wielded_weapon"]=="Handaxe"


def test_earlier_kill_retargets_nearest_legal_and_preserves_declared_preference():
    app,svc,t,source,policy,_=make([plan(ALHO,replace(SHO,target_id="orc-01"))],
        faces=(6,2,20,6,1,1,1,1))
    with TestClient(app) as client:
        v=start(client); active=svc._sessions["s1"]; e=active.engine
        result=declare(client,v,"Both attack Orc 1")
        assert result["combat"]["current_round"]==2 and e._hp["orc-01"]==0
        shot=next(x for x in events(e,"MELEE_RESOLVED") if x.actor_id=="sho-rembo")
        assert shot.details["target_id"]=="orc-02"
        assert next(x for x in active.round_history[0][1] if x.actor_id=="sho-rembo").target_id=="orc-01"
        assert source.cursor==8


def test_missing_graph_during_round_pauses_without_implicit_hold(monkeypatch):
    app,svc,t,source,policy,_=make([plan(ALHO,replace(SHO,target_id="orc-01"))],
        faces=(6,2,20,6,1,1,1,1))
    with TestClient(app) as client:
        v=start(client); active=svc._sessions["s1"]; e=active.engine
        original=e.submit
        def submit(command):
            result=original(command)
            if command.actor_id=="alho":
                graph=e.spatial_provider.snapshot()
                node=next(n for n in graph.nodes if n.entity_id=="sho-rembo")
                e.spatial_provider.update_nodes((node,),(),expected_version=graph.graph_snapshot_version)
            return result
        monkeypatch.setattr(e,"submit",submit)
        result=declare(client,v,"Both attack Orc 1")
        assert result["status"]=="NEEDS_RULING"
        assert e._hp["orc-01"]==0 and e._pending.actor_id=="sho-rembo"
        assert not events(e,"ROUND_COMPLETED") and not policy.calls
        assert not any(x.actor_id=="sho-rembo" for x in events(e,"ACTION_HELD"))
        assert source.cursor==5


def test_tied_initiative_completes_exactly_one_round():
    app,svc,t,source,policy,_=make([plan(ALHO,SHO)],faces=(4,4,*([1]*6)))
    with TestClient(app) as client:
        v=start(client); e=svc._sessions["s1"].engine
        result=declare(client,v,"Both attack")
        assert result["combat"]["current_round"]==2
        assert len(events(e,"SIMULTANEOUS_EXCHANGE_COMMITTED"))==1
        assert len(events(e,"MELEE_RESOLVED"))==6 and source.cursor==8


def test_live_web_factory_defaults_to_round_boundary(monkeypatch):
    import importlib
    module=importlib.import_module("aidm.web.app")
    requests=[]
    responses=[
        {"route":"ACTION","answer":None,"evidence":[]},
        plan(ALHO,SHO),
        {"narration":"The combat continues."},
    ]
    def transport(body,key,timeout):
        request=json.loads(body); requests.append(request)
        assert request["model"]=="configured-test-model" and request["store"] is False
        return {"status":"completed","output":[{"type":"message","content":[
            {"type":"output_text","text":json.dumps(responses.pop(0))}]}]}
    def provider(*,api_key,model):
        return OpenAIResponsesPolicy(api_key=api_key,model=model,transport=transport)
    source=FixedRollSource((6,2,*([1]*6)))
    def service(**kwargs):
        return CombatSessionService(roll_source_factory=lambda:source,**kwargs)
    monkeypatch.setattr(module,"OpenAIResponsesPolicy",provider)
    monkeypatch.setattr(module,"CombatSessionService",service)
    config=load_config(environ={"AIDM_MODE":"test","AIDM_LIVE_LLM":"1",
        "AIDM_LLM_MODEL":"configured-test-model","OPENAI_API_KEY":"test-only"},
        required_secrets=("OPENAI_API_KEY",))
    with TestClient(module.create_chat_app(settings=config,logger=FakeLogger())) as client:
        page=client.get("/chat").text
        assert "synthetic-missile-shortbow" in page
        v=start(client); assert not requests and source.cursor==0
        assert v["intent_mode"]=="LIVE_LLM" and v["next_decision"]["input_kind"]=="PARTY_DECLARATION"
        result=declare(client,v,"Both attack")
        assert result["combat"]["current_round"]==2
        assert [x.get("text",{}).get("format",{}).get("name") for x in requests[:2]]==[
            "dm_combat_conversation","combat_round_plan"]
        assert len(requests)==3


@pytest.mark.parametrize("utterance,orders", [
    ("we attack melee style against the nearest goblin to each",
     (replace(ALHO, target_id=None), replace(SHO, target_id=None))),
    ("Alho attacks Goblin 1 with his melee weapon. Sho-Rembo attacks Goblin 2 with his melee weapon.",
     (ALHO, SHO)),
])
def test_s25_style_complete_declaration_contract(utterance, orders):
    # Synthetic display names, not a new B1 fixture or live semantic test.
    d = canonical_three_vs_three().encounter
    force = d.opposing_forces[0]
    enemies = tuple(replace(a, display_name=f"Goblin {i}")
                    for i, a in enumerate(force.side.members, 1))
    d = replace(d, opposing_forces=(replace(force, side=replace(force.side, members=enemies)),))
    dm = FixtureConversation({})
    app, svc, t, source, policy, _ = make([plan(*orders)], prototype=d, conversation=dm)
    with TestClient(app) as client:
        v = start(client)
        result = declare(client, v, utterance)
        assert result["combat"]["current_round"] == 2
        ctx = json.loads(t.calls[0]["input"])
        assert ctx["request"]["original_player_text"] == utterance
        alho = next(a for a in ctx["actors"] if a["actor_id"] == "alho")
        melee = next(o for o in alho["options"] if o["action"] == "ATTACK_MELEE")
        assert {"target_id": "orc-01", "name": "Goblin 1"} in melee["target_choices"]
        assert "target_id null" in t.calls[0]["instructions"]
        assert len(events(svc._sessions["s1"].engine, "SIDE_INITIATIVE")) == 1
        assert source.cursor == 8


def test_s25_style_clarification_keeps_language_context_and_draft():
    question = "Which goblin does Alho intend to attack in melee?"
    dm = FixtureConversation({"Alho should attack the nearest goblin": question})
    app, svc, t, source, policy, _ = make([
        plan(SHO, status="CLARIFY", focus="alho", message=question),
        plan(ALHO),
    ], conversation=dm)
    with TestClient(app) as client:
        v = start(client)
        first_text = "we attack melee style against the nearest goblin to each"
        first = declare(client, v, first_text, ident="first")["combat"]
        a = svc._sessions["s1"]
        assert a.round_draft == (SHO,) and source.cursor == 0
        again = declare(client, first, "Alho should attack the nearest goblin", ident="again")
        assert again["message"].count(question) == 1
        assert dm.calls[-1][2][-1] == {"utterance": first_text, "answer": question}
        scope = dm.calls[-1][1]["scope"]
        assert scope["unresolved_actor_ids"] == ["alho"]
        assert scope["pending_actor_name"] == "Alho"
        assert source.cursor == 0 and a.round_draft == (SHO,)
        result = declare(client, again["combat"], "1", ident="number")
        assert result["combat"]["current_round"] == 2
        ctx = json.loads(t.calls[1]["input"])
        assert ctx["clarification"]["actor_id"] == "alho"
        assert ctx["clarification"]["earlier_player_text"] == [first_text]
        assert ctx["draft"] == [order_dict(SHO)]
        assert len(events(a.engine, "SIDE_INITIATIVE")) == 1


@pytest.mark.parametrize("utterance,orders", [
    ("Alho and Sho-Rembo attack the nearest goblins with flail and handaxe.",
     (replace(ALHO,target_id=None), replace(SHO,target_id=None))),
    ("Alho attacks Goblin 1 with his flail. Sho-Rembo attacks Goblin 2 with her handaxe.",
     (ALHO, SHO)),
])
def test_dm_route_advisory_evidence_reaches_actual_party_specialist(utterance, orders):
    """Constructed schema-valid failing shape, NOT captured PR78 provider output."""
    from aidm.combat.test.test_read_only_queries import Transport as DMTransport
    d=canonical_three_vs_three().encounter
    force=d.opposing_forces[0]
    foes=tuple(replace(a,display_name=f"Goblin {i}") for i,a in enumerate(force.side.members,1))
    d=replace(d,opposing_forces=(replace(force,side=replace(force.side,members=foes)),))
    dm=DMTransport([{"route":"ACTION","answer":None,
                     "evidence":["actor:alho","scope","unrecognised-advisory-key"]}])
    app,svc,t,source,policy,_=make([plan(*orders)],prototype=d,conversation=dm.agent())
    with TestClient(app) as client:
        v=start(client)
        assert source.cursor==0
        result=declare(client,v,utterance)
        assert result["combat"]["current_round"]==2
        assert len(dm.calls)==len(t.calls)==1
        assert json.loads(t.calls[0]["input"])["request"]["original_player_text"]==utterance
        assert "unrecognised-advisory-key" not in t.calls[0]["input"]
        assert len(events(svc._sessions["s1"].engine,"SIDE_INITIATIVE"))==1
        assert source.cursor==8


def test_dm_route_evidence_cannot_authorise_illegal_specialist_order():
    from aidm.combat.test.test_read_only_queries import Transport as DMTransport
    dm=DMTransport([{"route":"ACTION","answer":"Alho may use any weapon.","evidence":["scope","private:foe"]}])
    app,svc,t,source,policy,_=make([plan(replace(ALHO,weapon_ref="not-owned"),SHO)],
                                  conversation=dm.agent())
    with TestClient(app) as client:
        v=start(client)
        active=svc._sessions["s1"]
        before=state(active,source)
        result=declare(client,v,"Alho uses a weapon he does not own.")
        assert result["status"]=="NEEDS_PLAYER_INPUT"
        assert state(active,source)==before and len(dm.calls)==len(t.calls)==1
        assert not events(active.engine,"SIDE_INITIATIVE")


# BON R2 trace 7e558031881940308ffdf620781e6ec1: verbatim answer
# strings and ACTION route from Airtable. Evidence arrays are reconstructed
# advisory examples, not claimed to be exact private trace payloads.
@pytest.mark.parametrize("answer", [
    "Alho and Sho-Rembo will attack the nearest goblin with their melee weapons as ordered.",
    "Alho and Sho-Rembo will attack the nearest goblin with their melee weapons.",
    "Alho and Sho-Rembo both attack the nearest goblin with their melee weapons as declared.",
])
def test_bon_r2_action_acknowledgement_routes_to_specialist(answer):
    from aidm.combat.test.test_read_only_queries import Transport as DMTransport
    utterance = "Alho and Sho attack the nearest goblin with their melee weapons"
    dm = DMTransport([{"route":"ACTION","answer":answer,"evidence":["scope","unrecognised-advisory-key"]}])
    d = canonical_three_vs_three().encounter
    force = d.opposing_forces[0]
    foes = tuple(replace(a, display_name=f"Goblin {i}") for i,a in enumerate(force.side.members,1))
    d = replace(d, opposing_forces=(replace(force,side=replace(force.side,members=foes)),))
    app,svc,t,source,policy,_ = make([plan(replace(ALHO,target_id=None),replace(SHO,target_id=None))],
                                      prototype=d,conversation=dm.agent())
    with TestClient(app) as client:
        v = start(client)
        result = declare(client,v,utterance)
        assert result["combat"]["current_round"] == 2
        assert len(dm.calls) == len(t.calls) == 1
        assert json.loads(t.calls[0]["input"])["request"]["original_player_text"] == utterance
        assert answer not in t.calls[0]["input"] and answer not in result["message"]
        assert "unrecognised-advisory-key" not in t.calls[0]["input"]
        assert source.cursor == 8
        assert len(events(svc._sessions["s1"].engine,"SIDE_INITIATIVE")) == 1


@pytest.mark.parametrize("route,utterance,answer", [
    ("INFORMATION","How many opponents are there?","Three opponents."),
    ("CLARIFY","Should we attack or wait?","Which action do you intend?"),
])
def test_only_information_bypasses_combat_clarification(route,utterance,answer):
    from aidm.combat.test.test_read_only_queries import Transport as DMTransport
    dm = DMTransport([{"route":route,"answer":answer,"evidence":["scope"]}])
    proposals=[] if route=="INFORMATION" else [plan(status="CLARIFY",focus="alho",message="Alho: which action?")]
    app,svc,t,source,policy,_ = make(proposals,conversation=dm.agent())
    with TestClient(app) as client:
        v = start(client)
        result = declare(client,v,utterance)
        assert result["status"] == "NEEDS_PLAYER_INPUT"
        assert source.cursor == 0
        if route=="INFORMATION":
            assert not t.calls and result["message"]==answer
        else:
            assert len(t.calls)==1
            assert json.loads(t.calls[0]["input"])["request"]["original_player_text"]==utterance
            assert "Alho: which action?" in result["message"] and answer not in result["message"]
        assert not events(svc._sessions["s1"].engine,"SIDE_INITIATIVE")


def test_action_acknowledgement_cannot_resolve_specialist_ambiguity():
    from aidm.combat.test.test_read_only_queries import Transport as DMTransport
    dm = DMTransport([{"route":"ACTION","answer":"Both attack Goblin 1.","evidence":["scope"]}])
    app,svc,t,source,policy,_ = make([plan(SHO,status="CLARIFY",focus="alho",message="Which target?")],
                                      conversation=dm.agent())
    with TestClient(app) as client:
        v = start(client)
        result = declare(client,v,"Alho attacks it and Sho attacks Orc 2.")
        assert result["status"] == "NEEDS_PLAYER_INPUT"
        assert source.cursor == 0 and len(t.calls) == 1
        assert "Both attack Goblin 1." not in t.calls[0]["input"]
        assert not events(svc._sessions["s1"].engine,"SIDE_INITIATIVE")

