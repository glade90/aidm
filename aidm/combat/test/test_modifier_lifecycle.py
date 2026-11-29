"""DES-001.7.4 — generic sourced modifier scopes for either side of combat."""
from __future__ import annotations

from aidm.combat.test.modifier_fixture_agent import LegacyFixtureModifierAgent

from dataclasses import replace
import json

import pytest

from braider import ContextItem, FakeModelRuntime, ModelTarget
from aidm.combat.modifier_lifecycle import ModifierLedger
from aidm.combat.modifiers import (
    ModelModifierAgent, ModifierContext, ModifierDecision, ModifierError, RuleBundle,
)


NARRATIVE = (
    "The glass-winged hunter strikes with momentum on its first diving "
    "attack, receiving +2 damage on that strike alone. "
    "A moon charm wards its bearer with +1 on melee hit rolls until "
    "the third round. An enchanted belt grants +3 on melee damage "
    "throughout the battle unless removed."
)


def context(actor="unknown-being",round_index=1,scene="Wind crosses a stone bridge."):
    source=RuleBundle("test.novel.creature","rev-7","",(actor,),
                      "SourceChecked",True,general_description=NARRATIVE)
    return ModifierContext(
        f"event-{actor}-{round_index}","MELEE_ATTACK",actor,"target-01",None,
        "encounter-001",round_index,"mentzer-basic",
        (), (source,), scene_narrative=scene,
        action_narrative="The current actor attempts a melee attack.",
        round_index=round_index,
    )


def spec(operation,amount,scope,effect_id="",expires_round=None,
         source_excerpt="receiving +2 damage on that strike alone",
         exclusive_group="momentum"):
    item=dict(operation=operation,amount=amount,source_id="test.novel.creature",
              source_excerpt=source_excerpt,fact_keys=[],
              exclusive_group=exclusive_group)
    if scope != "ACTION" or effect_id:
        item.update(scope=scope,effect_id=effect_id)
    if expires_round is not None:
        item["expires_round"]=expires_round
    return item


def propose(ctx,*effects):
    agent=LegacyFixtureModifierAgent(
        runtime=FakeModelRuntime(json.dumps({
            "status":"APPLY" if effects else "NO_MODIFIER",
            "reason":"Interpret the provided source in its current circumstances.",
            "effects":list(effects),
        })),model_target=ModelTarget("fake","scripted"))
    return agent.interpret(ctx)


def test_full_mock_narrative_reaches_model_without_programmed_species_or_light_rules():
    c=context(scene="A windchime rings, while a swimmer holds a lantern.")
    fake=FakeModelRuntime('{"status":"NO_MODIFIER","reason":"No applicable sourced modifier.","effects":[]}')
    agent=LegacyFixtureModifierAgent(runtime=fake,model_target=ModelTarget("fake","scripted"))
    result=agent.interpret(c)
    task=json.loads(fake.calls[0]["approved_context"][ContextItem.TASK_CONTEXT])
    assert task["combat_rule_bundles"][0]["general_description"]==NARRATIVE
    assert task["combat_rule_bundles"][0]["combat_guidance"]==""
    assert task["scene_narrative"]==c.scene_narrative
    assert task["round_index"]==1
    assert result.status=="NO_MODIFIER"


def test_one_use_attack_damage_is_not_spent_on_a_miss_but_is_spent_on_a_hit():
    ledger=ModifierLedger()
    a=context()
    first=propose(a,spec("MELEE_DAMAGE",2,"ONCE","first-dive"))
    miss_plan=ledger.prepare(first)
    assert miss_plan.total("MELEE_DAMAGE")==2
    ledger.commit(miss_plan,rolled_operations=("MELEE_TO_HIT",))
    second=ledger.prepare(propose(replace(a,event_id="event-second"),*()))
    assert second.total("MELEE_DAMAGE")==2
    ledger.commit(second,rolled_operations=("MELEE_TO_HIT","MELEE_DAMAGE"))
    third=ledger.prepare(propose(replace(a,event_id="event-third"),*()))
    assert third.total("MELEE_DAMAGE")==0
    assert ledger.active(a.actor_id,1)==()
    # The LLM must not renew an already-consumed charge by repeating it.
    duplicate=ledger.prepare(propose(a,spec("MELEE_DAMAGE",2,"ONCE","first-dive")))
    assert duplicate.total("MELEE_DAMAGE")==0


def test_round_modifier_expires_and_cannot_restart_under_same_instance_id():
    ledger=ModifierLedger()
    effect=spec("MELEE_DAMAGE",2,"ROUND","round-momentum")
    first=ledger.prepare(propose(context(),effect))
    ledger.commit(first,rolled_operations=("MELEE_TO_HIT","MELEE_DAMAGE"))
    assert ledger.prepare(propose(context(),*())).total("MELEE_DAMAGE")==2
    later=context(round_index=2)
    assert ledger.prepare(propose(later,*())).total("MELEE_DAMAGE")==0
    replay=ledger.prepare(propose(later,effect))
    assert replay.total("MELEE_DAMAGE")==0


def test_timed_and_combat_long_modifiers_for_player_are_actor_scoped_and_cancellable():
    ledger=ModifierLedger()
    c=context(actor="party-actor-01")
    timed=spec("MELEE_TO_HIT",1,"UNTIL_ROUND","moon-charm",3,
               "wards its bearer with +1 on melee hit rolls until the third round","charm")
    persistent=spec("MELEE_DAMAGE",3,"COMBAT","enchanted-belt",None,
                    "grants +3 on melee damage throughout the battle","belt")
    new=ledger.prepare(propose(c,timed,persistent))
    assert new.total("MELEE_TO_HIT")==1
    assert new.total("MELEE_DAMAGE")==3
    ledger.commit(new,rolled_operations=("MELEE_TO_HIT","MELEE_DAMAGE"))
    for round_index in (2,3):
        plan=ledger.prepare(propose(context(actor="party-actor-01",round_index=round_index)))
        assert plan.total("MELEE_TO_HIT")==1
        assert plan.total("MELEE_DAMAGE")==3
    expired=ledger.prepare(propose(context(actor="party-actor-01",round_index=4)))
    assert expired.total("MELEE_TO_HIT")==0 and expired.total("MELEE_DAMAGE")==3
    other=ledger.prepare(propose(context(actor="monster-actor-99",round_index=4)))
    assert other.total("MELEE_TO_HIT")==0 and other.total("MELEE_DAMAGE")==0
    ledger.cancel("party-actor-01","test.novel.creature","enchanted-belt",
                  verified_source_event_id="trusted-effect-removal")
    assert ledger.prepare(propose(context(actor="party-actor-01",round_index=4))).total(
        "MELEE_DAMAGE")==0


def test_conflicting_persistent_identity_or_exclusive_stacking_is_refused():
    ledger=ModifierLedger()
    c=context()
    first=propose(c,spec("MELEE_DAMAGE",2,"COMBAT","belt"))
    ledger.commit(ledger.prepare(first),rolled_operations=("MELEE_DAMAGE",))
    malicious=spec("MELEE_DAMAGE",5,"COMBAT","belt")
    with pytest.raises(ModifierError,match="Conflicting reuse"):
        ledger.prepare(propose(c,malicious))
    distinct=spec("MELEE_DAMAGE",2,"COMBAT","another-belt")
    with pytest.raises(ModifierError,match="exclusive"):
        ledger.prepare(propose(c,distinct))


@pytest.mark.parametrize("bad",[
    spec("MELEE_TO_HIT",1,"UNTIL_ROUND","charm",0,
         "wards its bearer with +1 on melee hit rolls until the third round"),
    spec("MELEE_TO_HIT",1,"UNTIL_ROUND","charm",35,
         "wards its bearer with +1 on melee hit rolls until the third round"),
    spec("MELEE_DAMAGE",2,"ONCE",""),
    spec("MELEE_DAMAGE",2,"ACTION","illegal-id"),
    spec("MELEE_DAMAGE",2,"COMBAT","belt",4),
])
def test_invalid_lifetime_proposals_fail_before_rolling_any_dice(bad):
    with pytest.raises(ModifierError,match="lifecycle"):
        propose(context(),bad)


def test_old_six_field_action_only_proposals_remain_supported():
    c=context()
    raw=spec("MELEE_DAMAGE",2,"ACTION")
    decision=propose(c,raw)
    assert decision.effects[0].scope=="ACTION"
    ledger=ModifierLedger()
    plan=ledger.prepare(decision)
    assert plan.total("MELEE_DAMAGE")==2
    ledger.commit(plan,rolled_operations=("MELEE_TO_HIT","MELEE_DAMAGE"))
    assert ledger.active(c.actor_id,1)==()


def test_source_excerpt_must_be_in_narrative_even_without_combat_features():
    bad=spec("MELEE_DAMAGE",2,"ACTION",source_excerpt="Never appears in the source narrative")
    with pytest.raises(ModifierError,match="source/condition"):
        propose(context(),bad)


def test_no_implicit_new_model_modifier_when_source_is_silent():
    c=context(scene="A shadow passes and nothing else changes.")
    decision=propose(c)
    assert decision.status=="NO_MODIFIER"
    assert ModifierLedger().prepare(decision).effects==()


def test_fabricated_typed_object_is_rejected_without_model_parser():
    from aidm.combat.modifiers import (
        ModifierContribution, ModifierDecision, validate_modifier_decision,
    )
    c=context()
    forged=ModifierContribution(
        "MELEE_DAMAGE",5,c.bundles[0].source_id,
        "This quotation was never in the trusted narrative",
        (),"slot")
    with pytest.raises(ModifierError):
        validate_modifier_decision(ModifierDecision(
            c,"APPLY","A fabricated but structurally typed decision.",(forged,)))
