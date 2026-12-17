"""DES-001.7.4.5 — synthetic contract and integrated cadence, no paid calls."""
import json
from dataclasses import replace
import pytest

from aidm.combat.batch_modifiers import BatchModifierAgent, Subject, parse_batch, batch_schema
from aidm.combat.modifiers import ModifierError, RuleBundle, ModelModifierAgent
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.fixtures import canonical_three_vs_three


def subjects():
    actors=canonical_three_vs_three().encounter.members[:3]
    source=RuleBundle("test-source","v1","In bright light, subtract one from hit rolls.",
                      tuple(a.encounter_actor_id for a in actors))
    return tuple(Subject("ROUND:"+a.encounter_actor_id,a.encounter_actor_id,a,None,(source,),
        {"FULL_DAYLIGHT":False},
        {"environment":{"scene":"test","facts":{"FULL_DAYLIGHT":False}},"weapon":a.selected_weapon_ref,
         "sources":((source.source_id,source.source_version),),"baseline":(),"target_source":None},())
        for a in actors)


def reply(ids):
    return {"evaluation_ids":list(ids),"hit_modifiers":[0]*len(ids),"damage_modifiers":[0]*len(ids),
            "rows":[{"evaluation_id":i,"status":"OK","reason":"","effects":[],"reassess_on":[]} for i in ids]}


def effect(s,op="MELEE_TO_HIT",amount=-1,requires=None):
    return {"operation":op,"amount":amount,"source_id":s.bundles[0].source_id,
            "source_excerpt":s.bundles[0].combat_guidance,"requires":requires if requires is not None else
            [{"fact":"FULL_DAYLIGHT","value":True}]}


def test_exact_order_and_mixed_integer_arrays_with_true_false_predicates():
    s=subjects()
    s=(replace(s[0],facts={"FULL_DAYLIGHT":True}),*s[1:])
    r=reply([x.evaluation_id for x in s])
    r["rows"][0]["effects"]=[effect(s[0]),effect(s[0],"MELEE_DAMAGE",1)]
    r["rows"][1]["effects"]=[effect(s[1])]
    r["hit_modifiers"]=[-1,0,0]
    r["damage_modifiers"]=[1,0,0]
    accepted,failed=parse_batch(json.dumps(r),s,"ROUND")
    assert not failed and len(accepted)==3
    assert accepted[s[0].evaluation_id].totals(s[0].facts)==(-1,1)
    inactive=accepted[s[1].evaluation_id]
    assert inactive.totals(s[1].facts)==(0,0)
    assert inactive.totals({"FULL_DAYLIGHT":True})==(-1,0)
    with pytest.raises(ModifierError): inactive.totals({})
    assert batch_schema(3)["properties"]["hit_modifiers"]["minItems"]==3
    assert batch_schema(3)["properties"]["damage_modifiers"]["maxItems"]==3


@pytest.mark.parametrize("fault",["bool","scalar","length","id","source","false","unknown","duplicate","ruling","baseline","standing"])
def test_invalid_batch_or_row_is_not_an_accepted_zero(fault):
    s=subjects(); r=reply([x.evaluation_id for x in s])
    e=effect(s[0]); r["rows"][0]["effects"]=[e]
    if fault=="bool": r["hit_modifiers"][0]=False
    elif fault=="scalar": r["hit_modifiers"]=0
    elif fault=="length": r["damage_modifiers"].pop()
    elif fault=="id": r["evaluation_ids"][0]="other"
    elif fault=="source": e["source_id"]="unapproved"
    elif fault=="false": r["hit_modifiers"][0]=-1
    elif fault=="unknown": e["requires"][0]["fact"]="UNKNOWN_LIGHT"
    elif fault=="duplicate": r["rows"][0]["effects"].append(dict(e))
    elif fault=="ruling": r["rows"][0]["status"]="NEEDS_RULING"
    elif fault=="baseline": s=(replace(s[0],baseline=(("MELEE_TO_HIT",1,e["source_id"]),)),*s[1:])
    elif fault=="standing":
        from aidm.combat.batch_modifiers import Effect
        s=(replace(s[0],standing=(Effect(e["operation"],e["amount"],e["source_id"],e["source_excerpt"],()),)),*s[1:])
    accepted,failed=parse_batch(json.dumps(r),s,"ROUND")
    assert s[0].evaluation_id in failed and s[0].evaluation_id not in accepted
    assert len(accepted)==(0 if fault in ("scalar","length") else 2)


def test_repair_only_failed_rows_and_accept_first_attempt_zero():
    calls=[]
    def transport(body,key,timeout):
        wire=json.loads(body)
        request=json.loads(wire["input"]); calls.append(request)
        r=reply(request["evaluation_ids"])
        if len(calls)==1: r["damage_modifiers"][1]=True
        assert wire["text"]["format"]["schema"]==batch_schema(request["N"])
        assert wire["store"] is False
        return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(r)}]}]}
    agent=BatchModifierAgent(OpenAIResponsesPolicy(api_key="test",model="fixture",transport=transport),2)
    s=subjects()
    rows=agent.assess("ROUND",s,profile="fixture",round_index=1)
    assert [x.subject.evaluation_id for x in rows]==[x.evaluation_id for x in s]
    assert calls[0]["N"]==3 and calls[1]["N"]==1
    assert calls[1]["evaluation_ids"]==[s[1].evaluation_id]
    assert calls[1]["assessment_reason"]=="REPAIR"
    assert calls[0]["shared_facts"]=={"FULL_DAYLIGHT":False}
    assert len(calls[0]["authoritative_rules"])==1
    assert all(x.totals(x.subject.facts)==(0,0) for x in rows)
    calls.clear()
    # A transport that returns valid zeros on its first call is not a repair.
    zero_calls=[]
    def zero(body,key,timeout):
        req=json.loads(json.loads(body)["input"]); zero_calls.append(req)
        return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(reply(req["evaluation_ids"]))}]}]}
    BatchModifierAgent(OpenAIResponsesPolicy(api_key="test",model="fixture",transport=zero),2).assess("ROUND",s,profile="fixture",round_index=1)
    assert len(zero_calls)==1


def test_reviewed_nine_actor_five_round_cadence_and_actual_dice():
    from aidm.test.test_movement_occupancy import offline_reviewed_battle, BON_ADVANCE
    from aidm.combat.test.test_party_plan import start, declare
    from aidm.combat.test.test_combat_session import FakeLogger
    from aidm.combat.party_plan import MovementOrder, order_dict, PartyPlanAgent
    from aidm.combat.round_agent import CombatRoundAgent
    from aidm.combat.session import CombatSessionService
    from aidm.combat.dice import SystemRandomSource, SourceFace
    from aidm.config import load_config
    from aidm.web.app import create_chat_app
    from fastapi.testclient import TestClient
    fixture=offline_reviewed_battle(protected=True,uat=True)
    calls=[]
    class Planning:
        def __call__(self,body,key,timeout):
            ctx=json.loads(json.loads(body)["input"])
            human=ctx["request"]["operation"]=="HUMAN"
            orders=[]
            for actor in ctx["actors"]:
                opt=next(o for o in actor["options"] if o["action"]=="ATTACK_MELEE")
                order=MovementOrder(actor["actor_id"],"ATTACK_MELEE",opt["weapon_ref"],None,
                    "EXPLICIT" if human else "AGENT",None,None,approach=True)
                orders.append(order_dict(order,movement_enabled=True))
            r={"status":"PLAN","orders":orders,"clarify_actor":None,"message":None}
            return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(r)}]}]}
    def modifiers(body,key,timeout):
        req=json.loads(json.loads(body)["input"]); calls.append(req)
        return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(reply(req["evaluation_ids"]))}]}]}
    class Dice(SystemRandomSource):
        def __init__(self): self.values=[]
        def roll_sequence(self,sides):
            return tuple(SourceFace(self.values.pop(0) if self.values else 1) for _ in sides)
    dice=Dice()
    plan=PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(
        OpenAIResponsesPolicy(api_key="test",model="fixture",transport=Planning())))
    agent=ModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(api_key="test",model="fixture",transport=modifiers),max_attempts=1)
    from aidm.test.test_movement_occupancy import NarrationPolicy
    svc=CombatSessionService(whole_party=True,party_plan_agent=plan,intent_policy=NarrationPolicy(),
        roll_source_factory=lambda:dice,battle_fixtures=(fixture,),require_authoritative_rules=True,
        fixture_modifier_policy=agent)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        engine=svc._sessions["s1"].engine
        assert len(calls)==1 and calls[0]["assessment_scope"]=="STANDING" and calls[0]["N"]==9
        for i,faces in enumerate(((6,3),(3,6),(4,4),(6,3),(3,6)),1):
            dice.values=list(faces)
            result=declare(client,view,"Alho and Sho-Rembo approach and attack the nearest opponent.",ident=f"batch-{i}")
            assert result["combat"]["current_round"]==i+1,result
            assert not engine._blocked_reason
            view=result["combat"]
        assert engine.clock_runtime.player_clock()["completed_combat_rounds"]==5
        attacks=[e for e in engine.journal() if e.kind=="MELEE_RESOLVED"]
        assert attacks and all(e.details["modifier_interpretation"]["contract"]=="batch-v1" for e in attacks)
        assert all(e.details["modifier_interpretation"]["special_hit"]==0 and
                   e.details["modifier_interpretation"]["special_damage"]==0 for e in attacks)
        assert len(calls)==6,[(r["assessment_scope"],r["assessment_reason"],r["N"]) for r in calls]
        assert all(r["N"]==9 and r["assessment_reason"]=="NORMAL" for r in calls)
        assert [r["assessment_scope"] for r in calls]==["STANDING"]+["ROUND"]*5


def test_defender_specific_rule_is_conditional_and_changes_target_without_new_call():
    from aidm.combat.batch_modifiers import target_rule_fact
    s=subjects()[0]
    defender=canonical_three_vs_three().encounter.opposing_forces[0].side.members[0]
    source=RuleBundle("defender-rule","v1","This defender causes a one point penalty to enemy hit rolls.",
                      (defender.encounter_actor_id,))
    key=target_rule_fact(source.source_id)
    s=replace(s,bundles=(*s.bundles,source),defenders=(defender,),
              facts={**s.facts,key:False},target_predicates=((key,source.source_id),))
    raw=reply([s.evaluation_id])
    e={"operation":"MELEE_TO_HIT","amount":-1,"source_id":source.source_id,
       "source_excerpt":source.combat_guidance,"requires":[{"fact":key,"value":True}]}
    raw["rows"][0]["effects"]=[e]
    good,bad=parse_batch(json.dumps(raw),(s,),"ROUND")
    assert not bad
    row=good[s.evaluation_id]
    assert row.totals(s.facts)==(0,0)
    assert row.totals({**s.facts,key:True})==(-1,0)
    assert "target_source" not in row.reassess_on
    e["requires"]=[]
    assert parse_batch(json.dumps(raw),(s,),"ROUND")[1]


def test_conditional_expiry_removes_only_affected_contribution():
    s=subjects()[0]
    source=RuleBundle("timed-rule","v1","While the approved timed effect is active, add one to damage.",
                      (s.actor_id,))
    key="ACTOR_CONDITION.TIMED"
    s=replace(s,bundles=(source,),facts={key:True})
    raw=reply([s.evaluation_id])
    raw["damage_modifiers"]=[1]
    raw["rows"][0]["effects"]=[{"operation":"MELEE_DAMAGE","amount":1,"source_id":source.source_id,
       "source_excerpt":source.combat_guidance,"requires":[{"fact":key,"value":True}]}]
    good,bad=parse_batch(json.dumps(raw),(s,),"ROUND")
    assert not bad
    assert good[s.evaluation_id].totals({key:True})==(0,1)
    assert good[s.evaluation_id].totals({key:False})==(0,0)
