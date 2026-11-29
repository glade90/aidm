"""DES-001.7.4 generic LLM interpreter contract, synthetic model oracle.

Offline fakes are pre-scripted model outputs, NOT evidence of live model
reasoning. BON must run an independent provider-backed case before UAT PASS.
"""
from __future__ import annotations

from aidm.combat.test.modifier_fixture_agent import LegacyFixtureModifierAgent

from dataclasses import replace
import json
import pytest

from braider import ContextItem, FakeModelRuntime, ModelTarget
from aidm.combat.modifiers import (
    LegacyModelModifierAgent, ModifierContext, ModifierError, RuleBundle,
)


ORC = (
    "A fighting Orc, including a chieftain, has -1 to its Hit roll in daylight; "
    "this changes neither AC nor damage. The explicitly assigned ordinary "
    "group leader has +1 damage on successful weapon hits, not +1 Hit. "
    "Confirmed death of that leader changes the surviving group's morale "
    "from 8 to 6 but creates NO additional unscheduled morale check. "
    "A separate tribal chieftain attacks on the 4-HD hit table and adds "
    "+2 weapon damage, NOT an additional ordinary leader +1."
)
GOBLIN = (
    "FULL DAYLIGHT MODIFIER: ordinary Goblins take exactly -1 to the HIT ROLL "
    "in full daylight, not to damage, Armor Class or morale. "
    "Torches and lanterns are not full daylight."
)
FAE = (
    "When a silver bell is ringing nearby, a Wood Fae gains +2 to the "
    "melee DAMAGE roll; the bell does not change the Hit roll."
)
PLAYER = (
    "When a cleric carries the blessed standard, the cleric receives "
    "+1 on melee Hit rolls, not on damage."
)


def bundle(source="Rules.Monster.ORC.v0.4", guidance=ORC, actor="orc-1",
           *, status="SourceChecked", test_only=True):
    return RuleBundle(source, "2026-11-21", guidance, (actor,),
                      source_status=status, test_only=test_only)


def ctx(*,actor="orc-1",source=None, guidance=ORC, event="attack-001",
        facts=(("FULL_DAYLIGHT",True),("ROLE_ORDINARY",True)),
        status="SourceChecked",test_only=True):
    rule=bundle(source or "Rules.Monster.ORC.v0.4",guidance,actor,status=status,test_only=test_only)
    return ModifierContext(event,"MELEE_ATTACK",actor,"alho","orcs",
                           "enc-1",2,"prototype.mentzer-basic-1983.melee.v1",
                           facts,(rule,),((actor,"ordinary"),))


def effect(source, quote, operation, amount, facts, *, group="ordinary-daylight"):
    return {"operation":operation,"amount":amount,"source_id":source,
            "source_excerpt":quote,"fact_keys":facts,
            "exclusive_group":group}


def response(*effects,status="APPLY",reason="The authored conditional rule applies."):
    return json.dumps({"status":status,"reason":reason,"effects":list(effects)})


def interpreted(context, text):
    runtime=FakeModelRuntime(text)
    agent=LegacyFixtureModifierAgent(runtime=runtime,
                            model_target=ModelTarget("fake-provider","synthetic"))
    result=agent.interpret(context)
    return result,runtime


def test_model_reads_full_orc_source_and_emits_typed_daylight_hit_penalty():
    context=ctx()
    d,runtime=interpreted(context,response(effect(
        context.bundles[0].source_id,
        "has -1 to its Hit roll in daylight",
        "MELEE_TO_HIT",-1,["FULL_DAYLIGHT"])))
    assert d.status=="APPLY"
    assert d.total("MELEE_TO_HIT")==-1 and d.total("MELEE_DAMAGE")==0
    assert d.effects[0].source_excerpt in ORC
    assert len(runtime.calls)==1
    assert runtime.calls[0]["approved_context"].keys()=={ContextItem.TASK_CONTEXT}
    trusted=json.loads(runtime.calls[0]["approved_context"][ContextItem.TASK_CONTEXT])
    assert trusted["combat_rule_bundles"][0]["combat_guidance"]==ORC
    assert trusted["facts"]["FULL_DAYLIGHT"] is True
    assert trusted["actor_roles"]["orc-1"]=="ordinary"


def test_night_and_torch_cannot_claim_daylight_modifier_or_consume_random():
    context=ctx(facts=(("FULL_DAYLIGHT",False),("ARTIFICIAL_LIGHT",True)))
    model=response(effect(context.bundles[0].source_id,
                          "has -1 to its Hit roll in daylight",
                          "MELEE_TO_HIT",-1,["FULL_DAYLIGHT"]))
    with pytest.raises(ModifierError,match="source/condition"):
        interpreted(context,model)
    no_modifier,r=interpreted(context,response(status="NO_MODIFIER",
                                               reason="Only artificial light is present."))
    assert no_modifier.effects==() and no_modifier.total("MELEE_TO_HIT")==0


def test_ordinary_leader_damage_is_not_a_hit_modifier_and_chief_exclusive():
    leader=ctx(facts=(("ROLE_LEADER",True),("FULL_DAYLIGHT",True)))
    result,_=interpreted(leader,response(
        effect(leader.bundles[0].source_id,
               "has +1 damage on successful weapon hits","MELEE_DAMAGE",1,
               ["ROLE_LEADER"],group="role-damage"),
        effect(leader.bundles[0].source_id,
               "has -1 to its Hit roll in daylight","MELEE_TO_HIT",-1,
               ["FULL_DAYLIGHT"],group="light-hit")))
    assert result.total("MELEE_DAMAGE")==1
    assert result.total("MELEE_TO_HIT")==-1
    chief=ctx(actor="orc-chief",facts=(("ROLE_CHIEFTAIN",True),
                                     ("FULL_DAYLIGHT",True)))
    d,_=interpreted(chief,response(effect(
        chief.bundles[0].source_id,
        "adds +2 weapon damage",
        "MELEE_DAMAGE",2,["ROLE_CHIEFTAIN"],group="role-damage")))
    assert d.total("MELEE_DAMAGE")==2
    with pytest.raises(ModifierError,match="Duplicate"):
        interpreted(chief,response(
            effect(chief.bundles[0].source_id,
                   "has +1 damage on successful weapon hits",
                   "MELEE_DAMAGE",1,[],group="role-damage"),
            effect(chief.bundles[0].source_id,
                   "adds +2 weapon damage",
                   "MELEE_DAMAGE",2,["ROLE_CHIEFTAIN"],group="role-damage")))


def test_goblin_daylight_is_generic_no_species_name_branch():
    scene=ctx(actor="goblin-001",guidance=GOBLIN,
              source="Rules.Monster.GOBLIN.2026-11-22")
    d,_=interpreted(scene,response(effect(
        scene.bundles[0].source_id,
        "ordinary Goblins take exactly -1 to the HIT ROLL",
        "MELEE_TO_HIT",-1,["FULL_DAYLIGHT"])))
    assert d.total("MELEE_TO_HIT")==-1
    assert d.effects[0].source_id=="Rules.Monster.GOBLIN.2026-11-22"


def test_unrelated_synthetic_monster_requires_no_new_python_species_rule():
    scene=ctx(actor="fae-1",guidance=FAE,
              source="Approved.Synthetic.Fae.v1",status="Approved",test_only=False,
              facts=(("SILVER_BELL_RINGING",True),))
    d,_=interpreted(scene,response(effect(
        scene.bundles[0].source_id,
        "gains +2 to the melee DAMAGE roll",
        "MELEE_DAMAGE",2,["SILVER_BELL_RINGING"],group="environment-damage")))
    assert d.total("MELEE_DAMAGE")==2
    assert d.total("MELEE_TO_HIT")==0


def test_player_side_guidance_is_actor_scoped_to_cleric():
    scene=ctx(actor="cleric-1",guidance=PLAYER,
              source="Approved.Party.Cleric.2026",status="Approved",test_only=False,
              facts=(("BLESSED_STANDARD_CARRIED",True),))
    d,_=interpreted(scene,response(effect(
        scene.bundles[0].source_id,
        "receives +1 on melee Hit rolls",
        "MELEE_TO_HIT",1,["BLESSED_STANDARD_CARRIED"],group="banner")))
    assert d.total("MELEE_TO_HIT")==1
    with pytest.raises(ModifierError):
        replace(scene,actor_id="orc-1")


def test_morale_score_decision_does_not_grant_unscheduled_check():
    scene=ctx(actor="orc-1",event="leader-verified-dead",
              facts=(("VERIFIED_LEADER_DEAD",True),))
    scene=replace(scene,event_kind="MORALE_RECHECK",target_id=None)
    d,_=interpreted(scene,response(effect(
        scene.bundles[0].source_id,
        "surviving group's morale from 8 to 6",
        "MORALE_SCORE",6,["VERIFIED_LEADER_DEAD"],group="morale-leadership")))
    assert d.effects[0].amount==6
    assert d.total("MELEE_TO_HIT")==0


@pytest.mark.parametrize("unsafe",[
    '{"status":"APPLY","reason":"oops","effects":[{"operation":"HP","amount":10}]}',
    '{"status":"APPLY","reason":"no source","effects":[]}',
    '{"status":"NO_MODIFIER","reason":"no","effects":[1]}',
    'not a JSON proposal',
    '{"status":"APPLY","reason":"no source","effects":[{"operation":"MELEE_TO_HIT","amount":-1,"source_id":"FAKE","source_excerpt":"a source excerpt","fact_keys":[],"exclusive_group":"light"}]}',
])
def test_model_cannot_invent_tool_operations_sources_or_results(unsafe):
    with pytest.raises(ModifierError):
        interpreted(ctx(),unsafe)


def test_unknown_prerequisite_false_and_forged_quotes_fail_closed():
    scene=ctx()
    for bad in (
        effect(scene.bundles[0].source_id,"has -1 to its Hit roll in daylight",
               "MELEE_TO_HIT",-1,["SUNLIT_BY_PLAYER"]),
        effect(scene.bundles[0].source_id,"Made-up rule +3 to-hit forever",
               "MELEE_TO_HIT",3,["FULL_DAYLIGHT"]),
        effect(scene.bundles[0].source_id,"has -1 to its Hit roll in daylight",
               "MELEE_TO_HIT",8,["FULL_DAYLIGHT"]),
    ):
        with pytest.raises(ModifierError):
            interpreted(scene,response(bad))


def test_sourcechecked_only_test_mode_and_invalid_facts_are_rejected():
    with pytest.raises(ModifierError):
        bundle(test_only=False)
    with pytest.raises(ModifierError):
        bundle(status="Draft")
    with pytest.raises(ModifierError):
        ctx(facts=(("FULL_DAYLIGHT",True),("FULL_DAYLIGHT",False)))
    with pytest.raises(ModifierError):
        ctx(facts=(("FULL_DAYLIGHT",1),))


def test_missing_model_returns_safe_non_commit_error():
    runtime=FakeModelRuntime(fail=True)
    agent=LegacyFixtureModifierAgent(runtime=runtime,
                            model_target=ModelTarget("fake-provider","synthetic"))
    with pytest.raises(ModifierError,match="exhausted"):
        agent.interpret(ctx())


def test_existing_responses_transport_is_reused_without_second_model_client():
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    context=ctx()
    model_reply=response(effect(
        context.bundles[0].source_id,
        "has -1 to its Hit roll in daylight",
        "MELEE_TO_HIT",-1,["FULL_DAYLIGHT"]))
    sent=[]
    def transport(payload, credential, timeout):
        body=json.loads(payload)
        sent.append((body,credential,timeout))
        return {"output":[{"type":"message","content":[
            {"type":"output_text","text":model_reply}]}]}
    approved=OpenAIResponsesPolicy(
        api_key="INJECTED_TEST_SECRET",model="gpt-4.1-mini",transport=transport)
    payload = json.loads(model_reply)
    sid = context.bundles[0].source_id
    payload["review"] = [
        [sid,"MELEE_TO_HIT",payload["effects"][0]["source_excerpt"],"APPLY",0,"Daylight is verified."],
        [sid,"MELEE_DAMAGE","has +1 damage on successful weapon hits","EXCLUDED",None,"Ordinary member, not assigned leader."],
        [sid,"MELEE_DAMAGE","adds +2 weapon damage","EXCLUDED",None,"Not the tribal chieftain."],
        [sid,"ATTACK_BAND","attacks on the 4-HD hit table","EXCLUDED",None,"Not the tribal chieftain."],
    ]
    model_reply = json.dumps(payload)
    interpreter=LegacyModelModifierAgent.from_live_policy(approved)
    d=interpreter.interpret(context)
    assert d.total("MELEE_TO_HIT")==-1
    assert len(sent)==1 and sent[0][0]["store"] is False
    assert sent[0][0]["model"]=="gpt-4.1-mini"
    assert sent[0][0]["max_output_tokens"]==1200
    task=json.loads(sent[0][0]["input"])
    assert "EVALUATE_MODIFIERS" in task["task"]["task"]
    assert context.bundles[0].combat_guidance in task["trusted_context"]
    assert "INJECTED_TEST_SECRET" not in repr(d)


def test_model_interprets_meaning_without_python_parsing_rule_words():
    # Deliberately odd prose: no keyword/number regex must determine which
    # modifiers exist. The LLM is responsible for interpretation; the engine
    # still enforces valid operation, actor, source and bounded amount.
    narrative="When the pale chimes sound, a fighter strikes more accurately."
    c=ctx(actor="novel-actor",source="test.novel.source",
          guidance=narrative,status="Approved",test_only=False,
          facts=())
    d,_=interpreted(c,response(effect(
        "test.novel.source",
        "a fighter strikes more accurately",
        "MELEE_TO_HIT",1,[],group="narrative-hit")))
    assert d.total("MELEE_TO_HIT")==1
    assert d.effects[0].source_excerpt in narrative
    # The data-validated bound still prevents an absurdly large amount.
    with pytest.raises(ModifierError,match="source/condition"):
        interpreted(c,response(effect(
            "test.novel.source",
            "a fighter strikes more accurately",
            "MELEE_TO_HIT",99,[],group="narrative-hit")))
