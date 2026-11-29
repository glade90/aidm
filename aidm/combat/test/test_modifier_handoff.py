"""DES-001.7.4 — mocked precombat source, real Agent→CombatEngine boundary.

Orc/Goblin names and source texts are *test data*, not runtime branches.
The model output is scripted: these tests prove wiring and dice, not real
LLM inference. Narrative specimens come from source-controlled PEQUOD seed
scripts; no live local SQL call is asserted.
"""
from __future__ import annotations

from aidm.combat.test.modifier_fixture_agent import LegacyFixtureModifierAgent

from dataclasses import replace
import json
import pytest

from braider import ContextItem, FakeModelRuntime, ModelTarget

from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.combat.engine import (
    CombatEngine, CombatCommand, SurpriseKind, SurpriseResult, canonical_dice_kit,
)
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.mock_modifier_handoff import (
    MockEncounterActorNarrative, MockEncounterNarrativeHandoff,
)
from aidm.combat.modifiers import ModelModifierAgent, ModifierError
from aidm.combat.modifier_agent import CombatAgentModifierResolver
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE


# Small excerpts derived from Database/tables/inserts/Monster_Mentzer_Basic_*
# (the PEQUOD source-control deployment scripts), not runtime SQL lookups.
ORC_NARRATIVE = (
    "Orcs are quarrelsome, ill-tempered humanoids with a preference for "
    "dark underground places and night activity."
)
ORC_GUIDANCE = (
    "A fighting Orc, including a chieftain, has -1 to its Hit roll "
    "in daylight; this changes neither AC nor damage."
)
GOBLIN_NARRATIVE = (
    "Goblins are small, ugly, human-like underground dwellers with pale "
    "earthy skin, from chalky tan to livid gray."
)
GOBLIN_GUIDANCE = (
    "ordinary Goblins take exactly -1 to the HIT ROLL in full daylight, "
    "not to damage, Armor Class, saving throws, morale, surprise or movement."
)


def test_mock_precombat_encounter_passes_unmodified_full_narratives_to_model():
    d=canonical_three_vs_three().encounter
    fixture=MockEncounterNarrativeHandoff((
        MockEncounterActorNarrative(
            "orc-01","Rules.Monster.ORC.source","2026-11-21",
            ORC_NARRATIVE,ORC_GUIDANCE,
            "These creatures may bargain or retreat rather than fight.",
            role_narrative="an ordinary member of a small group"),
        MockEncounterActorNarrative(
            "alho","Approved.Character.Alho","char-v1",
            "Alho is a human combatant carrying his chosen weapon.",
            "Normal weapon and Strength modifiers are handled by the rule tables.",
            source_status="Approved",test_only=False),
    ),scene_provider=lambda engine:"Outside, a bright afternoon sun lights the ground.")
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
    e=CombatEngine(d,surprise=SurpriseResult(
        SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","mock-source",p.profile_id),
        roller=DiceRoller(FixedRollSource([1,6])),
        dice=canonical_dice_kit(d),profile=p,session_id="narrative-view")
    command=CombatCommand("cmd-narrative","narrative-view","orc-01",
                          e.version,"trusted-token","ATTACK_MELEE","alho")
    context=fixture(command,e)
    assert context.scene_narrative.startswith("Outside, a bright afternoon")
    assert "FULL_DAYLIGHT" not in dict(context.facts)
    assert context.bundles[0].general_description.startswith(ORC_NARRATIVE)
    assert context.bundles[0].special_encounter_features.startswith("These creatures")
    assert context.bundles[0].combat_guidance==ORC_GUIDANCE
    assert "ordinary member" not in context.bundles[0].general_description
    assert dict(context.actor_roles)["orc-01"]=="an ordinary member of a small group"
    model=FakeModelRuntime('{"status":"NO_MODIFIER","reason":"No roll here.","effects":[]}')
    interpreter=LegacyFixtureModifierAgent(runtime=model,
                                   model_target=ModelTarget("fake","scripted"))
    interpreter.interpret(context)
    task=json.loads(model.calls[0]["approved_context"][ContextItem.TASK_CONTEXT])
    assert task["combat_rule_bundles"][0]["general_description"]==ORC_NARRATIVE
    assert task["actor_roles"]["orc-01"]=="an ordinary member of a small group"
    assert task["combat_rule_bundles"][0]["special_encounter_features"].startswith(
        "These creatures")
    assert task["scene_narrative"]==context.scene_narrative


def test_actual_legal_melee_uses_narrative_model_no_named_sunlight_predicate():
    d=canonical_three_vs_three().encounter
    # This isolated test needs a verified, deterministic defender AC.
    opponent=replace(d.party.side.members[0],armor_class_source=9)
    d=replace(d,party=replace(d.party,side=replace(
        d.party.side,members=(opponent,*d.party.side.members[1:]))))
    source=FixedRollSource([1,6,18,3])
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
    handoff=MockEncounterNarrativeHandoff((
        MockEncounterActorNarrative("orc-01","Rules.Monster.ORC.mock","2026",
                                   ORC_NARRATIVE,ORC_GUIDANCE),
    ),scene_provider=lambda e:"It is an outdoor fight beneath the blazing afternoon sun.")
    reply=json.dumps({
        "status":"APPLY","reason":"The described lighting qualifies under the supplied rule.",
        "effects":[{
            "operation":"MELEE_TO_HIT","amount":-1,
            "source_id":"Rules.Monster.ORC.mock",
            "source_excerpt":"has -1 to its Hit roll in daylight",
            "fact_keys":[],"exclusive_group":"lighting",
            "scope":"ACTION",
        }],
    })
    runtime=FakeModelRuntime(reply)
    agent=LegacyFixtureModifierAgent(runtime=runtime,model_target=ModelTarget("fake","scripted"))
    e=CombatEngine(d,surprise=SurpriseResult(
        SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","mock-source",p.profile_id),
        roller=DiceRoller(source),dice=canonical_dice_kit(d),profile=p,
        session_id="narrative-melee",modifier_required=True)
    resolver=CombatAgentModifierResolver(agent,context_factory=handoff)
    pending=e.next_decision()
    assert pending.actor_id=="orc-01"
    command=CombatCommand("narrative-melee-1",e.session_id,
                          pending.actor_id,pending.version,pending.token,
                          "ATTACK_MELEE","alho")
    response=e.submit(replace(command,modifier_decision=resolver.for_attack(command,e)))
    assert response["kind"]=="ATTACK_MELEE"
    details=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED"][-1]
    assert details["modifier_interpretation"]["special_hit"]==-1
    assert source.cursor==4
    task=json.loads(runtime.calls[0]["approved_context"][ContextItem.TASK_CONTEXT])
    assert task["scene_narrative"].startswith("It is an outdoor fight")
    assert "FULL_DAYLIGHT" not in task["facts"]
    assert {x["operation"] for x in task["already_applied_deterministic_modifiers"]} == {
        "MELEE_TO_HIT","MELEE_DAMAGE"}
    assert all(x["amount"] == 0 for x in
               task["already_applied_deterministic_modifiers"])


def test_mock_handoff_supports_any_unknown_creature_and_player_without_new_rules():
    d=canonical_three_vs_three().encounter
    mock=MockEncounterNarrativeHandoff((
        MockEncounterActorNarrative("orc-01","New.Unknown.Species.1","v1",
            "A humming beetle emits a protective resonance, granting +1 to "
            "melee Hit when the air is charged.",""),
        MockEncounterActorNarrative("alho","Character.Provenance.1","v1",
            "A warrior wears a ring that adds +2 damage on one strike.","",
            source_status="Approved",test_only=False),
    ),scene_provider=lambda e:"The air crackles with static across the cavern.")
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
    e=CombatEngine(d,surprise=SurpriseResult(
        SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","mock-source",p.profile_id),
        roller=DiceRoller(FixedRollSource([1,6])),dice=canonical_dice_kit(d),
        profile=p,session_id="unknown-prose")
    for actor,target in (("orc-01","alho"),("alho","orc-01")):
        c=mock(CombatCommand("action-"+actor,"unknown-prose",actor,e.version,
            "ignored","ATTACK_MELEE",target),e)
        assert c.bundles[0].narrative
        assert c.scene_narrative.startswith("The air crackles")
        assert "FULL_DAYLIGHT" not in dict(c.facts)
    with pytest.raises(ModifierError,match="No precombat source"):
        mock(CombatCommand("action-other","unknown-prose","orc-02",
            e.version,"ignored","ATTACK_MELEE","alho"),e)
