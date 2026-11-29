"""Focused offline contract tests. Not evidence of genuine reasoning."""
from dataclasses import replace
import json
import pytest
from braider import FakeModelRuntime, ModelTarget
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.modifiers import ModelModifierAgent, ModifierContext, RuleBundle, ModifierError, ModifierRetriesExhausted, validate_modifier_decision
from aidm.combat.simple_melee import MELEE_SCHEMA, MELEE_PROMPT, melee_input, parse_melee
from aidm.combat.live_policy import OpenAIResponsesPolicy


def context():
    d=canonical_three_vs_three().encounter
    actor=d.opposing_forces[0].side.members[0]
    target=d.party.members[0]
    b=RuleBundle(actor.source_ref,"test-v1","Fictional combat rule only.",
        (actor.encounter_actor_id,),general_description="DO NOT SEND GENERAL",
        special_encounter_features="DO NOT SEND ENCOUNTER",species="Fictional species",
        source_field="SpecialAttacksFeatures")
    return ModifierContext("event1","MELEE_ATTACK",actor.encounter_actor_id,
        target.encounter_actor_id,actor.group_id,d.encounter_id,0,"test-profile",
        (), (b,),((actor.encounter_actor_id,"leader"),),scene_narrative="Verified scene",
        attacker=actor,target=target)


def reply(ctx, duration="ACTION"):
    def item(n,reason):
        return {"amount":n,"source_id":ctx.bundles[0].source_id,"reason":reason,"duration":duration}
    return {"status":"OK","reason":"Independent effects","hit_modifiers":[item(-1,"Light")],
            "damage_modifiers":[item(1,"Role")]}


def test_api_strict_schema_and_separated_sources():
    c=context()
    captured=[]
    def transport(body,key,timeout):
        captured.append(json.loads(body))
        return {"status":"completed","output":[{"type":"message","content":[
            {"type":"output_text","text":json.dumps(reply(c))}]}]}
    policy=OpenAIResponsesPolicy(api_key="fake",model="fixture",transport=transport)
    result=ModelModifierAgent.from_live_policy(policy,max_attempts=1).interpret(c)
    body=captured[0]
    assert body["instructions"]==MELEE_PROMPT
    assert body["text"]["format"]=={"type":"json_schema","name":"melee_modifiers",
                                    "strict":True,"schema":MELEE_SCHEMA}
    data=json.loads(body["input"])
    assert data["attacker"]["role"]=="leader" and data["attacker"]["species"]=="Fictional species"
    assert "DO NOT SEND" not in body["input"]
    assert data["authoritative_rules"][0]["rules"]=="Fictional combat rule only."
    assert result.total("MELEE_TO_HIT")==-1 and result.total("MELEE_DAMAGE")==1
    assert validate_modifier_decision(result)==result


@pytest.mark.parametrize("mutation",["extra","missing","boolean","foreign","duplicate","persistent","baseline","ruling"])
def test_python_rejects_invalid_proposals(mutation):
    c=context(); raw=reply(c); item=raw["hit_modifiers"][0]
    if mutation=="extra": item["effect_id"]="forged"
    elif mutation=="missing": del item["reason"]
    elif mutation=="boolean": item["amount"]=True
    elif mutation=="foreign": item["source_id"]="unknown"
    elif mutation=="duplicate": raw["hit_modifiers"].append(dict(item))
    elif mutation=="persistent": item["duration"]="ROUND"
    elif mutation=="baseline": c=replace(c,baseline_modifiers=(("MELEE_TO_HIT",1,item["source_id"]),))
    elif mutation=="ruling": raw["status"]="NEEDS_RULING"
    with pytest.raises(ModifierError): parse_melee(json.dumps(raw),c)


@pytest.mark.parametrize("limit",[1,3,10,12])
def test_bounded_failures_warn_every_time(limit):
    c=context()
    runtime=FakeModelRuntime(json.dumps(reply(c,"COMBAT")))
    agent=ModelModifierAgent(runtime=runtime,model_target=ModelTarget("fake","fixture"),max_attempts=limit)
    warnings=[]
    with pytest.raises(ModifierRetriesExhausted) as exc:
        agent.interpret(c,on_failed_attempt=lambda *args:warnings.append(args))
    assert exc.value.attempts==limit and len(runtime.calls)==len(warnings)==limit
    assert [w[1] for w in warnings]==list(range(1,limit+1))


def test_new_melee_contract_commits_through_engine_and_preserves_pending_during_retry():
    from aidm.combat.dice import DiceRoller, FixedRollSource
    from aidm.combat.engine import CombatEngine, CombatCommand, SurpriseResult, SurpriseKind, canonical_dice_kit
    from aidm.combat.modifier_agent import CombatAgentModifierResolver
    from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE
    from aidm.combat.test.test_modifier_contract_uat import SequencedModel
    c=context()
    d=canonical_three_vs_three().encounter
    target=replace(d.party.side.members[0],armor_class_source=9)
    d=replace(d,party=replace(d.party,side=replace(d.party.side,members=(target,*d.party.side.members[1:]))))
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
    dice=FixedRollSource((1,6,18,3))
    engine=CombatEngine(d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,
        "ENCOUNTER_AGENT","test-source",p.profile_id),roller=DiceRoller(dice),
        dice=canonical_dice_kit(d),profile=p,session_id="simple-melee-test",modifier_required=True)
    pending=engine.next_decision()
    command=CombatCommand("simple-hit",engine.session_id,pending.actor_id,pending.version,
                          pending.token,"ATTACK_MELEE",target.encounter_actor_id)
    runtime=SequencedModel("{}",json.dumps(reply(c)))
    agent=ModelModifierAgent(runtime=runtime,model_target=ModelTarget("fake","fixture"),max_attempts=2)
    def trusted(command,engine):
        return replace(c,event_id=command.command_id,encounter_id=engine.definition.encounter_id,
            state_version=engine.version,rules_profile_ref=engine.profile.profile_id,
            attacker=None,target=None)
    resolver=CombatAgentModifierResolver(agent,context_factory=trusted)
    before=engine.snapshot()
    decision=resolver.for_attack(command,engine)
    assert engine.snapshot()==before and dice.cursor==2
    assert len(runtime.calls)==2
    assert len([e for e in engine.journal() if e.kind=="MODIFIER_LLM_ATTEMPT_WARNING"])==1
    result=engine.submit(replace(command,modifier_decision=decision))
    assert result["hit"] and result["damage"]==4 and dice.cursor==4
    j=next(e.details for e in engine.journal() if e.kind=="MELEE_RESOLVED")
    assert j["modified_hit"]==17
    assert j["modifier_interpretation"]["contract"]=="melee-v4"
    assert j["modifier_interpretation"]["special_hit"]==-1
    assert j["modifier_interpretation"]["special_damage"]==1


@pytest.mark.parametrize("hit,damage",[(0,0),(-1,0),(0,1),(-1,1),(-1,2)])
def test_schema_valid_empty_ok_summary_is_not_a_retry(hit,damage):
    # Observed shape of all five first Responses API replies on PEQUOD.
    # This is a replay of the response shape, not a new genuine provider call.
    c=context()
    raw={"status":"OK","reason":"","hit_modifiers":[],"damage_modifiers":[]}
    for field,n in (("hit_modifiers",hit),("damage_modifiers",damage)):
        if n:
            raw[field].append({"amount":n,"source_id":c.bundles[0].source_id,
                               "reason":"Source-grounded explanation","duration":"ACTION"})
    runtime=FakeModelRuntime(json.dumps(raw))
    agent=ModelModifierAgent(runtime=runtime,model_target=ModelTarget("fake","fixture"),max_attempts=1)
    warnings=[]
    d=agent.interpret(c,on_failed_attempt=lambda *args:warnings.append(args))
    assert d.total("MELEE_TO_HIT")==hit and d.total("MELEE_DAMAGE")==damage
    assert d.reason=="" and validate_modifier_decision(d)==d
    assert len(runtime.calls)==1 and not warnings


@pytest.mark.parametrize("reason",["","   ",None,3])
def test_unresolved_reason_remains_mandatory(reason):
    c=context()
    raw={"status":"NEEDS_RULING","reason":reason,"hit_modifiers":[],"damage_modifiers":[]}
    with pytest.raises(ModifierError):
        parse_melee(json.dumps(raw),c)


def test_modifier_reason_remains_mandatory():
    c=context(); raw=reply(c); raw["reason"]=""; raw["hit_modifiers"][0]["reason"]=""
    with pytest.raises(ModifierError):
        parse_melee(json.dumps(raw),c)


@pytest.mark.parametrize("reason",[None,3,"x"*501])
def test_invalid_ok_reason_still_rejected(reason):
    c=context(); raw=reply(c); raw["reason"]=reason
    with pytest.raises(ModifierError):
        parse_melee(json.dumps(raw),c)
