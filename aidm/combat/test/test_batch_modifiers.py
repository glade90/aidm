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
    source=RuleBundle("test-source","v1","In bright light, subtract one from hit rolls and add one to damage.",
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
        from aidm.prompt_registry import instructions_for
        assert wire["instructions"]==instructions_for("CB-06")
        assert "EXAMPLE FAILED_ROW_REPAIR" in wire["instructions"]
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


def test_legacy_zero_is_a_valid_no_adjustment():
    from aidm.combat.test.test_simple_melee import context, reply
    from aidm.combat.simple_melee import parse_melee
    ctx=context()
    raw=reply(ctx,"COMBAT")
    raw["hit_modifiers"][0]["amount"]=0
    raw["damage_modifiers"][0]["amount"]=0
    assert parse_melee(json.dumps(raw),ctx).status=="NO_MODIFIER"


def test_standing_plus_round_totals_are_applied_independently_by_engine():
    from aidm.test.test_movement_occupancy import offline_reviewed_battle, NarrationPolicy, Transport
    from aidm.combat.session import CombatSessionService
    from aidm.combat.engine import CombatCommand
    from aidm.combat.dice import FixedRollSource
    from aidm.movement import MoveIntent
    fixture=offline_reviewed_battle(protected=True)
    ident=fixture.definition.party.members[0].encounter_actor_id
    target=fixture.definition.opposing_forces[0].side.members[0].encounter_actor_id
    chosen=next(b for b in fixture.melee_plan.bundles if ident in b.actor_ids)
    text="This test character gains one additional hit point on the attack roll. During this round add two to damage."
    chosen2=replace(chosen,combat_guidance=text)
    fixture=replace(fixture,melee_plan=replace(fixture.melee_plan,
        bundles=tuple(chosen2 if b==chosen else b for b in fixture.melee_plan.bundles)))
    calls=[]
    def modifiers(body,key,timeout):
        req=json.loads(json.loads(body)["input"]); calls.append(req)
        r=reply(req["evaluation_ids"])
        for i,s in enumerate(req["subjects"]):
            if s["actor_id"]!=ident: continue
            standing=req["assessment_scope"]=="STANDING"
            op="MELEE_TO_HIT" if standing else "MELEE_DAMAGE"
            amount=1 if standing else 2
            quote="This test character gains one additional hit point on the attack roll." if standing else "During this round add two to damage."
            r["rows"][i]["effects"]=[{"operation":op,"amount":amount,
                  "source_id":chosen2.source_id,"source_excerpt":quote,"requires":[]}]
            r["hit_modifiers" if standing else "damage_modifiers"][i]=amount
        return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(r)}]}]}
    agent=ModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(api_key="test",model="fixture",transport=modifiers),max_attempts=1)
    dice=FixedRollSource((6,3,18,3))
    svc=CombatSessionService(whole_party=True,party_plan_agent=Transport([]).agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,battle_fixtures=(fixture,),
        require_authoritative_rules=True,fixture_modifier_policy=agent)
    active=svc._fresh_encounter("batch-modified",fixture.fixture_id)
    engine=active.engine
    ledger=active.modifier_batch
    ledger.initialize()
    intents=tuple(engine.preflight_attack(a.encounter_actor_id,
        "ATTACK_MELEE" if a.encounter_actor_id==ident else "HOLD",
        a.selected_weapon_ref if a.encounter_actor_id==ident else None,
        provenance="EXPLICIT" if a.controller.value=="HUMAN" else "AGENT") for a in engine.definition.members)
    targets={a.encounter_actor_id:target if a.encounter_actor_id==ident else None for a in engine.definition.members}
    ledger.prepare_round(intents,targets)
    assert dice.cursor==0
    engine.accept_managed_round(intents,targets,original_text="test",correlation_id="batch-modified-round",
                                moves=(MoveIntent(ident,(20,0,0)),))
    pending=engine.next_decision()
    assert pending.actor_id==ident
    command=CombatCommand("batch-modified-attack",engine.session_id,ident,pending.version,pending.token,"ATTACK_MELEE",target)
    decision=ledger.for_attack(command)
    engine.submit(replace(command,modifier_decision=decision))
    details=next(e.details for e in engine.journal() if e.kind=="MELEE_RESOLVED")
    assert details["modified_hit"]==18+details["hit_modifier"]["amount"]+1
    assert details["damage"]==max(0,3+details["damage_modifier"]["amount"]+2)
    assert details["modifier_interpretation"]["special_hit"]==1
    assert details["modifier_interpretation"]["special_damage"]==2
    assert len(calls)==2 and dice.cursor==4


def test_worked_examples_in_actual_cb06_prompt_match_batch_contract():
    """Parse the authored examples themselves, not duplicated example responses."""
    import re
    from aidm.prompt_registry import instructions_for
    from aidm.combat.batch_modifiers import Effect
    prompt=instructions_for("CB-06")
    examples=re.findall(r"^EXAMPLE ([A-Z_]+)\nGiven \(abbreviated synthetic input\):\n(.*?)\nResponse:\n(.*?)\nEND EXAMPLE$",prompt,re.MULTILINE|re.DOTALL)
    expected={
        "UNMODIFIED":("STANDING",[0,0,0],[0,0,0]),
        "ALL_MODIFIED":("STANDING",[-1,-1,-1],[0,1,2]),
        "MIXED_CONDITIONAL":("ROUND",[-1,0,1],[0,0,0]),
        "INDEPENDENT_HIT_DAMAGE":("ROUND",[0,-1,0],[2,0,1]),
        "UNRESOLVED":("ROUND",[0,0],[0,0]),
        "FAILED_ROW_REPAIR":("ROUND",[0],[0]),
    }
    assert len(examples)==len(expected) and {e[0] for e in examples}==set(expected)
    actors=canonical_three_vs_three().encounter.members[:3]
    for name,given,response in examples:
        context=json.loads(given)
        result=json.loads(response)
        scope,hit,damage=expected[name]
        assert context["assessment_scope"]==scope
        assert context["N"]==len(hit)==len(damage)
        assert result["hit_modifiers"]==hit and result["damage_modifiers"]==damage
        assert result["evaluation_ids"]==context["evaluation_ids"]
        assert [r["evaluation_id"] for r in result["rows"]]==context["evaluation_ids"]
        assert all(type(n) is int for n in hit+damage)
        bundles={r["source_id"]:RuleBundle(r["source_id"],"example-v1",r["rules"],tuple(r["actor_ids"]))
                 for r in context["authoritative_rules"]}
        subjects=[]
        for index,s in enumerate(context["subjects"]):
            actor=replace(actors[index],encounter_actor_id=s["actor_id"])
            prior=tuple(Effect(e["operation"],e["amount"],e["source_id"],e["source_excerpt"],
                        tuple((p["fact"],p["value"]) for p in e["requires"])) for e in s.get("standing_effects",[]))
            baseline=tuple((e["operation"],e["amount"],e["source_id"]) for e in s.get("baseline",[]))
            subjects.append(Subject(s["evaluation_id"],s["actor_id"],actor,None,
                tuple(bundles[k] for k in s["source_ids"]),s["facts"],{"action":"ATTACK_MELEE"},baseline,prior))
        good,bad=parse_batch(response,tuple(subjects),scope)
        if name=="UNRESOLVED":
            assert set(bad)=={"ROUND:demo-b"}
            assert "requires a ruling" in bad["ROUND:demo-b"]
            assert set(good)=={"ROUND:demo-a"}
        else:
            assert not bad, (name,bad)
            assert list(good)==context["evaluation_ids"]
        if name in ("MIXED_CONDITIONAL","FAILED_ROW_REPAIR"):
            row=good["ROUND:demo-b"]
            assert row.totals({"FULL_DAYLIGHT":False})==(0,0)
            assert row.totals({"FULL_DAYLIGHT":True})==(-1,0)
        if name=="FAILED_ROW_REPAIR":
            assert context["assessment_reason"]=="REPAIR"
            assert list(context["repair_failures"])==context["evaluation_ids"]==["ROUND:demo-b"]
