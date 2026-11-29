"""DES-001.7.4 — BON real-model UAT failure contract regression.

These are deterministic, scripted responses modelling BON's observed failures.
They prove exact model prompt/schema and one bounded source-preserving repair;
they do NOT claim to reproduce real model semantic reasoning.
"""
from __future__ import annotations

from aidm.combat.test.modifier_fixture_agent import LegacyFixtureModifierAgent

import json

import pytest

from braider import ContextItem, ModelTarget
from aidm.combat.modifiers import (
    ModelModifierAgent, ModifierContext, ModifierError, RuleBundle,
)


class SequencedModel:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def invoke(self, *, model_target, instructions, input_text, approved_context):
        self.calls.append({
            "instructions": instructions,
            "request": json.loads(input_text),
            "trusted": json.loads(approved_context[ContextItem.TASK_CONTEXT]),
        })
        if not self.replies:
            raise AssertionError("Unexpected third model request")
        return self.replies.pop(0)


def request_context(*,event_kind="MELEE_ATTACK",facts=(),baseline=(),rule=None):
    if rule is None:
        rule="The silver standard held aloft grants its bearer +1 to melee hit only, not damage."
    return ModifierContext(
        "uat-source-001",event_kind,"hero-1",
        "target-1" if event_kind=="MELEE_ATTACK" else None,
        "group-1","test-encounter",3,"mentzer-basic",
        facts,
        (RuleBundle("Approved.source.test","v2",rule,("hero-1",),
                    source_status="Approved"),),
        scene_narrative="Hero holds the silver standard aloft and attacks.",
        action_narrative="Hero attempts a melee strike.",
        round_index=2,baseline_modifiers=baseline,
    )


def proposal(*effects,status="APPLY",reason="The separately sourced bonus applies."):
    return json.dumps({"status":status,"reason":reason,"effects":list(effects)})


def effect(ctx,operation="MELEE_TO_HIT",amount=1,*,quote=None,fact_keys=(),
           scope="ACTION",effect_id="",expires_round=None):
    return {
        "operation":operation,"amount":amount,
        "source_id":ctx.bundles[0].source_id,
        "source_excerpt":quote or "grants its bearer +1 to melee hit only",
        "fact_keys":list(fact_keys),
        "exclusive_group":"source-condition-1",
        "scope":scope,"effect_id":effect_id,"expires_round":expires_round,
    }


def interpret(ctx, *replies):
    mock=SequencedModel(*replies)
    agent=LegacyFixtureModifierAgent(
        runtime=mock,model_target=ModelTarget("fake","scripted"))
    return mock,agent.interpret(ctx)


def test_uat_01_08_bad_action_identity_and_invented_fact_key_get_one_repair():
    c=request_context()
    bad=effect(c,fact_keys=("scene_narrative",),effect_id="wrong-for-action")
    good=effect(c,fact_keys=(),effect_id="")
    runtime,decision=interpret(c,proposal(bad),proposal(good))
    assert decision.effects[0].scope=="ACTION"
    assert decision.effects[0].effect_id==""
    assert decision.effects[0].fact_keys==()
    assert len(runtime.calls)==2
    original,repair=runtime.calls
    assert original["request"]["task"]=="EVALUATE_MODIFIERS"
    assert repair["request"]["task"]=="REPAIR_MODIFIER_JSON"
    assert "Invalid modifier lifecycle" in repair["request"]["validation_error"]
    assert repair["trusted"]==original["trusted"]
    contract=original["trusted"]["output_contract"]
    assert contract["allowed_true_fact_keys"]==[]
    assert contract["allowed_source_ids"]==["Approved.source.test"]
    assert contract["action_effect_id"]==""
    assert contract["action_expires_round"] is None
    assert contract["schema_revision"]=="AIDM-DES-001.7.4-LLM-v3"
    assert "scene_narrative" in original["instructions"]
    assert "fact_keys MUST be []" in original["instructions"]
    assert "effect_id MUST be" in original["instructions"]
    assert "invented daylight" not in original["instructions"].lower()


def test_uat_03_absolute_morale_score_set_not_negative_delta_and_action_scope():
    narrative=("The slain group champion forces the remaining soldiers' "
               "morale from 8 to 6. Do not add another morale check.")
    c=request_context(
        event_kind="MORALE_RECHECK",
        rule=narrative,
        facts=(("VERIFIED_DEATH",True),),
    )
    bad=effect(c,operation="MORALE_SCORE",amount=-2,
               quote="morale from 8 to 6",
               fact_keys=("event_kind",),scope="COMBAT",
               effect_id="wrong-score-effect")
    good=effect(c,operation="MORALE_SCORE",amount=6,
                quote="morale from 8 to 6",
                fact_keys=("VERIFIED_DEATH",))
    runtime,decision=interpret(c,proposal(bad),proposal(good))
    assert len(runtime.calls)==2
    assert decision.total("MORALE_SCORE")==6
    assert decision.effects[0].scope=="ACTION"
    assert runtime.calls[0]["trusted"]["output_contract"]["allowed_operations"]==["MORALE_SCORE"]
    assert runtime.calls[0]["trusted"]["output_contract"]["allowed_true_fact_keys"]==["VERIFIED_DEATH"]
    assert "ABSOLUTE NEW morale rating" in runtime.calls[0]["instructions"]
    assert "NEVER -2" in runtime.calls[0]["instructions"]


def test_uat_04_independent_plus_one_hit_not_swallowed_by_deterministic_plus_three():
    c=request_context(baseline=(
        ("MELEE_TO_HIT",3,"mentzer.baseline.strength"),
        ("MELEE_DAMAGE",3,"mentzer.baseline.strength")))
    mock,result=interpret(c,proposal(effect(c)))
    assert len(mock.calls)==1
    assert result.total("MELEE_TO_HIT")==1
    assert result.total("MELEE_DAMAGE")==0
    ctx=mock.calls[0]["trusted"]
    assert ctx["already_applied_deterministic_modifiers"]==[
        {"operation":"MELEE_TO_HIT","amount":3,"source_id":"mentzer.baseline.strength"},
        {"operation":"MELEE_DAMAGE","amount":3,"source_id":"mentzer.baseline.strength"}]
    assert "baseline +3 Hit and +3 Damage" in mock.calls[0]["instructions"]
    assert "NOT +4 or NO_MODIFIER" in mock.calls[0]["instructions"]


def test_uat_06_round_expiry_and_invented_round_index_fact_get_one_repair():
    rule="A fleeting arcane blessing gives +2 melee damage for this round only."
    c=request_context(rule=rule)
    bad=effect(c,operation="MELEE_DAMAGE",amount=2,
               quote="+2 melee damage for this round only",
               fact_keys=("round_index",),scope="ROUND",
               effect_id="arcane-blessing",expires_round=2)
    good=effect(c,operation="MELEE_DAMAGE",amount=2,
                quote="+2 melee damage for this round only",
                scope="ROUND",effect_id="arcane-blessing",expires_round=None)
    runtime,d=interpret(c,proposal(bad),proposal(good))
    assert len(runtime.calls)==2
    assert d.effects[0].scope=="ROUND"
    assert d.effects[0].expires_round is None
    assert d.effects[0].fact_keys==()
    assert "Do NOT set expires_round to round_index for ROUND" in runtime.calls[0]["instructions"]


def test_ten_failed_responses_exhaust_budget_without_silent_coercion():
    from aidm.combat.modifiers import ModifierRetriesExhausted
    c=request_context()
    bad=proposal(effect(c,scope="ACTION",effect_id="wrong"))
    mock=SequencedModel(*([bad]*10))
    agent=LegacyFixtureModifierAgent(runtime=mock,model_target=ModelTarget("fake","scripted"))
    warnings=[]
    with pytest.raises(ModifierRetriesExhausted) as err:
        agent.interpret(c,on_failed_attempt=lambda ctx,n,total,code:
                        warnings.append((n,total,code)))
    assert err.value.attempts==10
    assert len(mock.calls)==10
    assert [w[0] for w in warnings]==list(range(1,11))
    assert all(w[1]==10 and w[2]=="INVALID_MODIFIER_CONTRACT" for w in warnings)
    assert not mock.replies


def test_repeated_needs_ruling_exhausts_and_requires_human_investigation():
    from aidm.combat.modifiers import ModifierRetriesExhausted
    c=request_context()
    reply=proposal(status="NEEDS_RULING",
                   reason="Source prerequisite not established.")
    mock=SequencedModel(*([reply]*10))
    agent=LegacyFixtureModifierAgent(runtime=mock,model_target=ModelTarget("fake","scripted"))
    with pytest.raises(ModifierRetriesExhausted):
        agent.interpret(c)
    assert len(mock.calls)==10


def test_absolute_score_and_attack_band_cannot_be_persistently_scoped():
    for kind,operation,amount,quote,rule in (
        ("MORALE_RECHECK","MORALE_SCORE",6,"morale from 8 to 6","Retreat reduces morale from 8 to 6."),
        ("MELEE_ATTACK","ATTACK_BAND",4,"attacks on the 4-HD hit table","The creature attacks on the 4-HD hit table.")
    ):
        c=request_context(event_kind=kind,rule=rule)
        raw=effect(c,operation=operation,amount=amount,quote=quote,
                   scope="COMBAT",effect_id="untrusted-persistent-score")
        with pytest.raises(ModifierError):
            interpret(c,proposal(raw),proposal(raw))


def test_no_implicit_cleanup_of_source_or_invention_of_fact_names():
    c=request_context(facts=(("DOOR_OPEN",False),("SEAL_BROKEN",True)))
    runtime,d=interpret(c,proposal(
        status="NO_MODIFIER",reason="The sourced extra effect is not in force."))
    assert d.status=="NO_MODIFIER"
    assert runtime.calls[0]["trusted"]["output_contract"]["allowed_true_fact_keys"]==[
        "SEAL_BROKEN"]
    assert len(runtime.calls)==1
