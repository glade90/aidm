"""DES-001.7.4 — source-guided model-to-deterministic melee tool tests."""
from __future__ import annotations

from aidm.combat.test.modifier_fixture_agent import LegacyFixtureModifierAgent

from dataclasses import replace
import json

import pytest

from braider import ContextItem, FakeModelRuntime, ModelTarget
from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.combat.engine import (
    CombatEngine, CombatError, CombatCommand, SurpriseResult, SurpriseKind,
    canonical_dice_kit,
)
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.modifiers import (
    ModelModifierAgent, ModifierContext, ModifierError, RuleBundle,
)
from aidm.combat.modifier_agent import CombatAgentModifierResolver
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE
from aidm.combat.session import CombatSessionService


ORC_RULE = (
    "A fighting Orc, including a chieftain, has -1 to its Hit roll in daylight; "
    "this changes neither AC nor damage. "
    "The ordinary group leader has +1 damage on successful weapon hits, not +1 Hit. "
    "A tribal chieftain attacks on the 4-HD hit table and adds +2 weapon damage, "
    "NOT an additional ordinary leader +1."
)
GOBLIN_RULE = (
    "In full daylight, ordinary Goblins take -1 to the Hit roll; "
    "torchlight is not full daylight. No innate damage modifier."
)
CLERIC_RULE = (
    "When the blessed battle standard is carried, the cleric gains +1 "
    "to the Hit roll on a melee attack, not +1 damage."
)


def json_model(*effects, status="APPLY", reason="Versioned source guidance applies."):
    return json.dumps({
        "status": status, "reason": reason, "effects": list(effects),
    })


def contribution(op, amount, source, excerpt, facts, group="modifier-group"):
    return {"operation": op, "amount": amount, "source_id": source,
            "source_excerpt": excerpt, "fact_keys": facts,
            "exclusive_group": group}


def build(faces, model_text, *, attacker="orc-01", role="ordinary",
          monster_hd=None, monster_hp=None, source_text=ORC_RULE,
          source_id="Rules.Monster.ORC.v04", fact_source=None, malicious=False):
    d = canonical_three_vs_three().encounter
    party = d.party
    alho=replace(party.side.members[0],armor_class_source=9)
    party=replace(party,side=replace(party.side,members=(alho,*party.side.members[1:])))
    if monster_hd is not None or monster_hp is not None:
        force=d.opposing_forces[0]
        roster=tuple(replace(x,monster_hd_ref=(monster_hd or x.monster_hd_ref),
                             hp_max=(monster_hp or x.hp_max),
                             hp_current=(monster_hp or x.hp_current))
                     if x.encounter_actor_id==attacker else x
                     for x in force.side.members)
        force=replace(force,side=replace(force.side,members=roster))
        d=replace(d,opposing_forces=(force,))
    d=replace(d,party=party)
    profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),
                        fixture_loadout_confirmed=True)
    source=FixedRollSource(faces)
    fake=FakeModelRuntime(model_text)
    agent=LegacyFixtureModifierAgent(runtime=fake,
                            model_target=ModelTarget("fake-provider","synthetic"))
    reference=RuleBundle(source_id,"2026-11-21",source_text,
                         (attacker,),"SourceChecked",True)
    seen=[]
    daylight=fact_source if fact_source is not None else lambda:True
    def trusted(command, engine):
        seen.append((command.command_id,engine.version,daylight()))
        return ModifierContext(command.command_id,"MELEE_ATTACK",
                               command.actor_id,command.target_id,
                               "orcs-group",engine.definition.encounter_id,
                               engine.version,engine.profile.profile_id,
                               (("FULL_DAYLIGHT",daylight()),
                                ("ROLE_ORDINARY",role=="ordinary"),
                                ("ROLE_LEADER",role=="leader"),
                                ("ROLE_CHIEFTAIN",role=="chieftain")),
                               (reference,),((attacker,role),))
    surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,
                            "ENCOUNTER_AGENT","source-safe",profile.profile_id)
    engine=CombatEngine(d,surprise=surprise,roller=DiceRoller(source),
                        dice=canonical_dice_kit(d),profile=profile,
                        session_id="modifiers",modifier_required=True)
    engine._test_modifier_resolver=CombatAgentModifierResolver(
        agent,context_factory=trusted)
    return engine,source,fake,seen


def attack(engine,target="alho",id="a01"):
    decision=engine.next_decision()
    assert decision is not None
    command=CombatCommand(
        id,engine.session_id,decision.actor_id,decision.version,
        decision.token,"ATTACK_MELEE",target)
    resolver=getattr(engine,"_test_modifier_resolver",None)
    if resolver is not None:
        command=replace(command,modifier_decision=resolver.for_attack(command,engine))
    return engine.submit(command)


def test_orc_full_daylight_penalty_is_hit_only_and_misses_at_9():
    rule_id="Rules.Monster.ORC.v04"
    raw=json_model(contribution("MELEE_TO_HIT",-1,rule_id,
             "has -1 to its Hit roll in daylight",["FULL_DAYLIGHT"],"daylight"))
    e,dice,fake,seen=build([1,6,10],raw)
    result=attack(e)
    assert result["hit"] is False and result["damage"]==0
    journal=[x for x in e.journal() if x.kind=="MELEE_RESOLVED"][-1]
    m=journal.details["modifier_interpretation"]
    assert m["special_hit"]==-1 and m["special_damage"]==0
    assert m["contributions"][0]["source_id"]==rule_id
    assert m["fact_snapshot"]["FULL_DAYLIGHT"] is True
    assert journal.details["modified_hit"]==9
    assert journal.details["damage_roll"] is None
    assert dice.cursor==3 and len(fake.calls)==1 and len(seen)==1
    public, _ = CombatSessionService._public_events(e, 0)
    shown = next(x["calculations"] for x in public if x["kind"] == "MELEE_RESOLVED")
    # DES-001.4.2: the players read the modifier, and only the referee where an opponent's modifier comes from.
    assert len(shown) == 1 and shown[0].startswith("d20 10 − 1 = 9 against armour class ")
    private, _ = CombatSessionService._public_events(e, 0, referee=True)
    assert "−1 comes from: has -1 to its Hit roll in daylight" in next(
        x["referee"] for x in private if x["kind"] == "MELEE_RESOLVED")
    assert dice.cursor == 3


def test_daylight_false_rejects_stale_model_claim_before_any_attack_die():
    source_id="Rules.Monster.ORC.v04"
    fake=json_model(contribution("MELEE_TO_HIT",-1,source_id,
                "has -1 to its Hit roll in daylight",["FULL_DAYLIGHT"],"daylight"))
    e,dice,_,_=build([1,6,10,5],fake,fact_source=lambda:False)
    d=e.next_decision()
    assert d.actor_id=="orc-01" and dice.cursor==2
    with pytest.raises(ModifierError,match="source/condition"):
        attack(e)
    assert dice.cursor==2 and not any(x.kind=="MELEE_RESOLVED" for x in e.journal())
    assert e.snapshot()["hp"]["alho"]==8


def test_orc_leader_is_plus_one_damage_not_plus_one_hit():
    source_id="Rules.Monster.ORC.v04"
    fake=json_model(contribution("MELEE_DAMAGE",1,source_id,
                "has +1 damage on successful weapon hits",["ROLE_LEADER"],"role"))
    e,dice,_,_=build([1,6,10,3],fake,role="leader")
    result=attack(e)
    assert result["hit"] is True and result["damage"]==4
    details=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED"][-1]
    assert details["modified_hit"]==10
    assert details["damage_modifier"]["amount"]==0
    assert details["modifier_interpretation"]["special_damage"]==1
    assert dice.cursor==4
    public, _ = CombatSessionService._public_events(e, 0)
    shown = next(x["calculations"] for x in public if x["kind"] == "MELEE_RESOLVED")
    assert shown[0].startswith("d20 10 against armour class ") and shown[1].endswith(" 3 + 1 = 4")
    assert dice.cursor == 4


def test_orc_chieftain_uses_pre_authored_4hd_band_and_exact_plus_two_damage():
    src="Rules.Monster.ORC.v04"
    fake=json_model(
        contribution("ATTACK_BAND",4,src,
                     "attacks on the 4-HD hit table",
                     ["ROLE_CHIEFTAIN"],"attack-band"),
        contribution("MELEE_DAMAGE",2,src,
                     "adds +2 weapon damage",
                     ["ROLE_CHIEFTAIN"],"chief-damage"))
    e,dice,_,_=build([1,6,7,3],fake,role="chieftain",
                     monster_hd="owner.HD4",monster_hp=15)
    result=attack(e)
    assert result["hit"] is True and result["damage"]==5
    detail=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED"][-1]
    assert detail["needed_hit"]==7
    # The complete chart replaces the partial arithmetic lookup. Provenance
    # identifies the actual version and normalized fourth band.
    assert detail["hit_table_rule_ref"] == "BASIC83-MONSTER-HIT:2026-11-29:TEST_ONLY:B04"
    assert detail["modifier_interpretation"]["special_damage"]==2
    assert e.snapshot()["hp"]["orc-01"]==15
    assert dice.cursor==4


def test_chief_model_cannot_rewrite_presupplied_hd_before_dice():
    src="Rules.Monster.ORC.v04"
    fake=json_model(contribution("ATTACK_BAND",4,src,
                    "attacks on the 4-HD hit table",
                    ["ROLE_CHIEFTAIN"],"attack-band"))
    e,dice,_,_=build([1,6,20],fake,role="chieftain",monster_hd="owner.HD1")
    e.next_decision()
    with pytest.raises(CombatError,match="Modifier"):
        attack(e)
    assert dice.cursor==2 and e.snapshot()["hp"]["alho"]==8


def test_generic_goblin_is_minus_one_to_hit_in_sunlight():
    sid="Rules.Monster.GOBLIN.v04"
    fake=json_model(contribution("MELEE_TO_HIT",-1,sid,
                    "ordinary Goblins take -1 to the Hit roll",
                    ["FULL_DAYLIGHT"],"sunlight"))
    e,dice,_,_=build([1,6,10],fake,source_text=GOBLIN_RULE,
                       source_id=sid,monster_hd="1-1")
    result=attack(e)
    assert result["hit"] is False
    assert dice.cursor==3


def test_llm_unavailable_is_ruling_without_roll_or_hp_change():
    e,dice,fake,_=build([1,6,10,3],
        json_model(status="NEEDS_RULING",reason="Source context ambiguous."))
    e.next_decision()
    with pytest.raises(ModifierError,match="ruling"):
        attack(e)
    assert dice.cursor==2
    assert e.snapshot()["hp"]["alho"]==8


def test_missing_interpreter_context_factory_fails_constructor():
    d=canonical_three_vs_three().encounter
    p=RuleProfile()
    surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,
        "ENCOUNTER_AGENT","source-event",p.profile_id)
    fake=LegacyFixtureModifierAgent(runtime=FakeModelRuntime("foo"),
                            model_target=ModelTarget("fake-provider","synthetic"))
    with pytest.raises(ModifierError,match="trusted encounter"):
        CombatAgentModifierResolver(fake,context_factory=None)


def test_morale_disabled_existing_engine_has_no_modifier_model_call():
    d=canonical_three_vs_three().encounter
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
    surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,
        "ENCOUNTER_AGENT","source-event",p.profile_id)
    e=CombatEngine(d,surprise=surprise,roller=DiceRoller(FixedRollSource([6,1])),
        dice=canonical_dice_kit(d),profile=p,session_id="unchanged-3v3")
    assert e.next_decision() is not None
    assert all(x.kind!="MELEE_RESOLVED" for x in e.journal())


class QueueRuntime:
    def __init__(self,*responses):
        self.responses=list(responses)
        self.calls=[]
    def invoke(self, *, model_target, instructions, input_text, approved_context):
        self.calls.append((input_text,dict(approved_context)))
        assert self.responses, "unexpected extra model query"
        return self.responses.pop(0)


def test_daylight_toggle_between_two_orc_attacks_reinterprets_each_action():
    sid="Rules.Monster.ORC.v04"
    daylight={"enabled":True}
    texts=(
        json_model(contribution("MELEE_TO_HIT",-1,sid,
                   "has -1 to its Hit roll in daylight",
                   ["FULL_DAYLIGHT"],"light")),
        json_model(status="NO_MODIFIER",reason="After nightfall no full daylight."),
    )
    fake=QueueRuntime(*texts)
    agent=LegacyFixtureModifierAgent(runtime=fake,
                            model_target=ModelTarget("fake-provider","synthetic"))
    d=canonical_three_vs_three().encounter
    target=replace(d.party.side.members[0],armor_class_source=9)
    d=replace(d,party=replace(d.party,side=replace(
        d.party.side,members=(target,*d.party.side.members[1:]))))
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),
                  fixture_loadout_confirmed=True)
    source=FixedRollSource([1,6,10,10,3])
    bundle=RuleBundle(sid,"2026-11-21",ORC_RULE,
                      ("orc-01","orc-02"),"SourceChecked",True)
    def facts(command,e):
        return ModifierContext(
            command.command_id,"MELEE_ATTACK",command.actor_id,
            command.target_id,"orc-group-01",d.encounter_id,e.version,
            e.profile.profile_id,(("FULL_DAYLIGHT",daylight["enabled"]),),
            (bundle,),((command.actor_id,"ordinary"),))
    e=CombatEngine(
        d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,
                                  "ENCOUNTER_AGENT","source",p.profile_id),
        roller=DiceRoller(source),dice=canonical_dice_kit(d),profile=p,
        session_id="two-actions",modifier_required=True)
    e._test_modifier_resolver=CombatAgentModifierResolver(agent,context_factory=facts)
    assert attack(e,id="orc-day-1")["hit"] is False
    daylight["enabled"]=False  # verified new Encounter light snapshot
    assert attack(e,id="orc-night-2")["hit"] is True
    details=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED"]
    assert len(details)==2
    assert details[0]["modifier_interpretation"]["special_hit"]==-1
    assert details[1]["modifier_interpretation"]["special_hit"]==0
    assert details[1]["modifier_interpretation"]["fact_snapshot"]["FULL_DAYLIGHT"] is False
    model_facts=[
        json.loads(call[1][ContextItem.TASK_CONTEXT])["facts"]["FULL_DAYLIGHT"]
        for call in fake.calls]
    assert model_facts==[True,False]
    assert source.cursor==5 and fake.responses==[]


def test_approved_party_side_guidance_is_applied_only_to_actual_party_actor():
    sid="Approved.Party.Cleric.Banner"
    source=FixedRollSource([6,1,13,4])
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),
                  fixture_loadout_confirmed=True)
    d=canonical_three_vs_three().encounter
    agent=LegacyFixtureModifierAgent(
        runtime=FakeModelRuntime(json_model(
            contribution("MELEE_TO_HIT",1,sid,
                         "gains +1 to the Hit roll",
                         ["BLESSED_STANDARD_CARRIED"],"banner"))),
        model_target=ModelTarget("fake-provider","synthetic"))
    def facts(command,engine):
        return ModifierContext(
            command.command_id,"MELEE_ATTACK",command.actor_id,command.target_id,
            "party-3v3",d.encounter_id,engine.version,engine.profile.profile_id,
            (("BLESSED_STANDARD_CARRIED",True),),
            (RuleBundle(sid,"2026-11-29",CLERIC_RULE,
                        ("alho",),source_status="Approved"),),
            (("alho","character"),))
    e=CombatEngine(
        d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,
                                  "ENCOUNTER_AGENT","source",p.profile_id),
        roller=DiceRoller(source),dice=canonical_dice_kit(d),profile=p,
        session_id="party-source",modifier_required=True)
    e._test_modifier_resolver=CombatAgentModifierResolver(agent,context_factory=facts)
    result=attack(e,target="orc-01",id="player-rule-1")
    assert result["hit"] is True
    j=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED"][-1]
    assert j["hit_roll"]["face"]==13
    assert j["modified_hit"]==14 and j["needed_hit"]==14
    assert j["modifier_interpretation"]["actor_id"]=="alho"
    assert j["modifier_interpretation"]["special_hit"]==1
    assert source.cursor==4
