"""Round 2 strict v3 semantic inventory tests; no species branches in production.

Scripted replies test the contract and deterministic state safety, not live LLM
reasoning. Run this module explicitly on a configured workstation for the
separate real-provider demonstration (never run the live demo in CI).
"""
from dataclasses import replace
import json

import pytest
from braider import ModelTarget
from aidm.combat.modifiers import (
    LegacyModelModifierAgent, ModifierRetriesExhausted, validate_modifier_decision,
    ModifierError, RuleBundle,
)
from aidm.combat.modifier_agent import CombatAgentModifierResolver
from aidm.combat.test.test_modifier_contract_uat import SequencedModel, request_context, effect
from aidm.combat.test.test_modifier_engine import ORC_RULE, build, attack


def strict_agent(runtime, limit=10):
    return LegacyModelModifierAgent(runtime=runtime, model_target=ModelTarget("fake","scripted"),
                              max_attempts=limit)


def row(ctx, op, quote, disposition, index, reason):
    return [ctx.bundles[0].source_id, op, quote, disposition, index, reason]


def payload(effects, review, status="APPLY"):
    return json.dumps({"status":status,"reason":"Source review complete.",
                       "effects":effects,"review":review})


def leader_case():
    c = request_context(rule=ORC_RULE,
                        facts=(("FULL_DAYLIGHT",True),("ROLE_LEADER",True)))
    c = replace(c, actor_id="orc-leader-01",
                bundles=(replace(c.bundles[0],actor_ids=("orc-leader-01",)),),
                actor_roles=(("orc-leader-01","leader"),),
                scene_narrative="The attacking ordinary Orc group leader fights in full daylight.",
                action_narrative="The ordinary group leader makes a melee weapon attack.")
    hit = "has -1 to its Hit roll in daylight"
    damage = "has +1 damage on successful weapon hits"
    other = "adds +2 weapon damage"
    band = "attacks on the 4-HD hit table"
    effects = [
        effect(c,amount=-1,quote=hit,fact_keys=("FULL_DAYLIGHT",)),
        effect(c,operation="MELEE_DAMAGE",amount=1,quote=damage,fact_keys=("ROLE_LEADER",)),
    ]
    review = [
        row(c,"MELEE_TO_HIT",hit,"APPLY",0,"Full daylight established."),
        row(c,"MELEE_DAMAGE",damage,"APPLY",1,"Assigned ordinary leader."),
        row(c,"MELEE_DAMAGE",other,"ALTERNATIVE",1,"Tribal chieftain alternative is not the ordinary leader."),
        row(c,"ATTACK_BAND",band,"EXCLUDED",None,"Not a tribal chieftain."),
    ]
    return c,effects,review


def novel_case():
    rule = ("A glassback under ringing bells gains +2 melee damage. "
            "When standing on wet stones it gains +1 melee damage. "
            "A glassback carrying a mirror gains +1 melee hit. "
            "With a broken mirror it instead takes -2 melee hit.")
    c = request_context(rule=rule, facts=(("BELLS",True),("WET_STONES",True),
                                        ("INTACT_MIRROR",True),("BROKEN_MIRROR",False)))
    c = replace(c, actor_id="glassback-01",
                bundles=(replace(c.bundles[0],actor_ids=("glassback-01",)),),
                scene_narrative="A glassback on wet stones carries an intact mirror while bells ring.")
    quotes = ["gains +2 melee damage","gains +1 melee damage","gains +1 melee hit",
              "instead takes -2 melee hit"]
    effects = [
        effect(c,"MELEE_DAMAGE",2,quote=quotes[0],fact_keys=("BELLS",)),
        effect(c,"MELEE_DAMAGE",1,quote=quotes[1],fact_keys=("WET_STONES",)),
        effect(c,"MELEE_TO_HIT",1,quote=quotes[2],fact_keys=("INTACT_MIRROR",)),
    ]
    for i,e in enumerate(effects):
        e["exclusive_group"] = f"independent-{i}"
    review = [
        row(c,"MELEE_DAMAGE",quotes[0],"APPLY",0,"Bells are ringing."),
        row(c,"MELEE_DAMAGE",quotes[1],"APPLY",1,"Standing on wet stones."),
        row(c,"MELEE_TO_HIT",quotes[2],"APPLY",2,"Carries intact mirror."),
        row(c,"MELEE_TO_HIT",quotes[3],"ALTERNATIVE",2,"Mirror is not broken."),
        row(c,"ATTACK_BAND",None,"NO_RULE",None,"No attack-table rule."),
    ]
    return c,effects,review


def player_case():
    rule = ("Ordinary Strength bonuses already modify hit and damage. "
            "A wielder holding the jade token gains +1 melee hit. "
            "A wielder standing in a warded circle gains +2 melee damage.")
    c = request_context(rule=rule, baseline=(
        ("MELEE_TO_HIT",3,"mentzer.baseline.strength"),
        ("MELEE_DAMAGE",3,"mentzer.baseline.strength")))
    c = replace(c,scene_narrative="The player wields a jade token in a warded circle.")
    hit,damage = "gains +1 melee hit","gains +2 melee damage"
    baseline = "Ordinary Strength bonuses already modify hit and damage."
    effects = [effect(c,quote=hit),effect(c,"MELEE_DAMAGE",2,quote=damage)]
    review = [
        row(c,"MELEE_TO_HIT",baseline,"BASELINE",None,"Normal Strength is already applied."),
        row(c,"MELEE_DAMAGE",baseline,"BASELINE",None,"Normal Strength is already applied."),
        row(c,"MELEE_TO_HIT",hit,"APPLY",0,"Jade token held."),
        row(c,"MELEE_DAMAGE",damage,"APPLY",1,"Inside warded circle."),
        row(c,"ATTACK_BAND",None,"NO_RULE",None,"No attack-table rule."),
    ]
    return c,effects,review


@pytest.mark.parametrize("case,expected",[(leader_case,(-1,1)),(novel_case,(1,3)),(player_case,(1,2))])
def test_strict_review_accepts_independent_effects_and_excludes_alternatives(case,expected):
    ctx,effects,review = case()
    runtime = SequencedModel(payload(effects,review))
    decision = strict_agent(runtime,1).interpret(ctx)
    assert (decision.total("MELEE_TO_HIT"),decision.total("MELEE_DAMAGE")) == expected
    assert len(decision.review) == len(review)
    assert validate_modifier_decision(decision) == decision
    assert len(runtime.calls) == 1
    assert "Hit and Damage independently" in runtime.calls[0]["instructions"]
    assert runtime.calls[0]["trusted"]["output_contract"]["schema_revision"].endswith("v3")


def test_bon_omitted_damage_requires_correction_before_dice_and_journals_review():
    ctx,effects,review = leader_case()
    sid = "Rules.Monster.ORC.v04"
    for e in effects:
        e["source_id"] = sid
    for r in review:
        r[0] = sid
    invalid = payload(effects[:1],review)
    correct = payload(effects,review)
    engine,dice,_,_ = build([1,6,18,3],correct,role="leader")
    old = engine._test_modifier_resolver
    class CheckingRuntime(SequencedModel):
        def invoke(self, **kwargs):
            assert dice.cursor == 2
            assert engine.snapshot()["hp"] == initial_hp
            return super().invoke(**kwargs)
    initial_hp = engine.snapshot()["hp"]
    runtime = CheckingRuntime(invalid,correct)
    engine._test_modifier_resolver = CombatAgentModifierResolver(
        strict_agent(runtime,2),context_factory=old._context_factory)
    result = attack(engine)
    assert result["hit"] and result["damage"] == 4
    assert dice.cursor == 4 and len(runtime.calls) == 2
    journal = engine.journal()
    warning = [e for e in journal if e.kind == "MODIFIER_LLM_ATTEMPT_WARNING"]
    assert len(warning) == 1 and warning[0].details["error_code"] == "INCOMPLETE_MODIFIER_REVIEW"
    applied = [e.details["modifier_interpretation"] for e in journal if e.kind=="MELEE_RESOLVED"][-1]
    assert (applied["special_hit"],applied["special_damage"]) == (-1,1)
    assert len(applied["semantic_review"]) == len(review)
    assert "semantic_review" not in str(engine.player_view())
    assert runtime.calls[0]["trusted"] == runtime.calls[1]["trusted"]


@pytest.mark.parametrize("malformation",["missing","coverage","unmapped","wrong_operation",
                                          "duplicate","invented_quote","baseline","alternative",
                                          "no_rule_conflict","excluded_index","missing_row","wrong_source"])
def test_invalid_inventory_is_not_a_semantic_success(malformation):
    ctx,effects,review = leader_case()
    if malformation == "missing":
        raw = json.dumps({"status":"APPLY","reason":"Incomplete","effects":effects})
    else:
        if malformation == "coverage":
            review.pop()
        elif malformation == "unmapped":
            review[1][3:5] = ["EXCLUDED",None]
        elif malformation == "wrong_operation":
            review[0][1] = "MELEE_DAMAGE"
        elif malformation == "duplicate":
            review.append(review[0])
        elif malformation == "invented_quote":
            review[2][2] = "unverified invented rule"
        elif malformation == "baseline":
            review[3][3] = "BASELINE"
        elif malformation == "alternative":
            review[2][4] = 0
        elif malformation == "no_rule_conflict":
            review.append(row(ctx,"MELEE_TO_HIT",None,"NO_RULE",None,"None."))
        elif malformation == "excluded_index":
            review[3][4] = 0
        elif malformation == "missing_row":
            review[0] = []
        elif malformation == "wrong_source":
            review[0][0] = "unknown.source"
        raw = payload(effects,review)
    runtime = SequencedModel(raw)
    warnings = []
    with pytest.raises(ModifierRetriesExhausted) as exc:
        strict_agent(runtime,1).interpret(ctx,on_failed_attempt=lambda *args:warnings.append(args))
    assert exc.value.attempts == 1 and len(runtime.calls) == 1
    assert warnings[0][1:] == (1,1,"INCOMPLETE_MODIFIER_REVIEW")


def test_no_modifier_still_requires_review_of_every_source_and_operation():
    ctx = request_context(rule="The creature has no additional combat rules.")
    ctx = replace(ctx,bundles=ctx.bundles+(RuleBundle("other.source","v1",
                  "There are no extra combat rules in this source.",(ctx.actor_id,)),))
    review = [row(ctx,op,None,"NO_RULE",None,"No applicable rule found.")
              for op in ("MELEE_TO_HIT","MELEE_DAMAGE","ATTACK_BAND")]
    with pytest.raises(ModifierRetriesExhausted):
        strict_agent(SequencedModel(payload([],review,"NO_MODIFIER")),1).interpret(ctx)
    review += [["other.source",op,None,"NO_RULE",None,"No extra rules."]
               for op in ("MELEE_TO_HIT","MELEE_DAMAGE","ATTACK_BAND")]
    assert strict_agent(SequencedModel(payload([],review,"NO_MODIFIER")),1).interpret(ctx).status == "NO_MODIFIER"


def test_duplicate_or_mutually_exclusive_signed_effects_remain_rejected():
    ctx,effects,review = novel_case()
    duplicate = dict(effects[0],exclusive_group="new-group")
    with pytest.raises(ModifierRetriesExhausted,match="Duplicate"):
        strict_agent(SequencedModel(payload(effects+[duplicate],review)),1).interpret(ctx)
    effects[1]["exclusive_group"] = effects[0]["exclusive_group"]
    with pytest.raises(ModifierRetriesExhausted,match="Duplicate"):
        strict_agent(SequencedModel(payload(effects,review)),1).interpret(ctx)


def test_forged_typed_inventory_revalidated_by_engine_boundary():
    ctx,effects,review = leader_case()
    decision = strict_agent(SequencedModel(payload(effects,review)),1).interpret(ctx)
    with pytest.raises(ModifierError):
        validate_modifier_decision(replace(decision,review=decision.review[:-1]))


def live_demo():
    """Owner opt-in demonstration only; no dice, credentials or source text logged."""
    from aidm.config import load_config
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    config = load_config(required_secrets=("OPENAI_API_KEY",))
    if not config.live_llm or not config.llm_model:
        raise SystemExit("Set AIDM_LIVE_LLM=1 and AIDM_LLM_MODEL before running the live demo.")
    agent = LegacyModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(
        api_key=config.get_secret("OPENAI_API_KEY"),model=config.llm_model),
        max_attempts=config.modifier_max_attempts)
    failures = 0
    for case,expected in ((leader_case,(-1,1)),(novel_case,(1,3)),(player_case,(1,2))):
        ctx,_,_ = case()
        try:
            decision = agent.interpret(ctx)
            actual = (decision.total("MELEE_TO_HIT"),decision.total("MELEE_DAMAGE"))
            passed = actual == expected
            print(f"{case.__name__}: {'PASS' if passed else 'FAIL'} expected={expected} actual={actual}")
            failures += not passed
        except ModifierError:
            print(f"{case.__name__}: BLOCKED (modifier interpretation exhausted)")
            failures += 1
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(live_demo())
