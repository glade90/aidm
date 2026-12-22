"""DES-001.7.4 — actual verified ConditionState -> sourced ML change integration."""
from __future__ import annotations

from aidm.combat.test.modifier_fixture_agent import LegacyFixtureModifierAgent

from dataclasses import replace
import json

import pytest

from braider import ModelTarget
from aidm.combat.conditions import (
    ApplyCondition, ConditionCommand, ConditionDefinition,
    ConditionEventAuthority, ConditionStateService, EncounterActorIndex,
    DEFAULT_CONDITIONS,
)
from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.combat.engine import (
    CombatEngine, CombatCommand, CombatError, SurpriseKind,
    SurpriseResult, canonical_dice_kit,
)
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.modifiers import ModelModifierAgent, ModifierContext, RuleBundle
from aidm.combat.modifier_agent import CombatAgentModifierResolver
from aidm.combat.rules_reference import FLAIL_RULE, RuleProfile
from aidm.combat.test.test_modifier_engine import json_model, contribution


ORC_RULE = (
    "The explicitly assigned ordinary Orc group leader has +1 damage on "
    "successful weapon hits. Confirmed death of that leader changes the "
    "surviving group's morale from 8 to 6 but creates NO additional "
    "unscheduled morale check."
)


class QueuedModel:
    def __init__(self,*responses):
        self.responses=list(responses)
        self.calls=[]

    def invoke(self, *, model_target, instructions, input_text, approved_context):
        self.calls.append((input_text,approved_context))
        assert self.responses, "unexpected extra model call"
        return self.responses.pop(0)


def make_leadership_engine(*,model_results):
    d=canonical_three_vs_three().encounter
    party=d.party
    orcs=d.opposing_forces[0]
    leader=replace(orcs.side.members[0],hp_current=1,hp_max=1)
    force=replace(orcs,side=replace(orcs.side,members=(leader,*orcs.side.members[1:])))
    d=replace(d,opposing_forces=(force,))
    source=FixedRollSource([6,3,18,4,3,4])
    profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),
                        fixture_loadout_confirmed=True,morale_enabled=True)
    authority=ConditionEventAuthority()
    conditions=ConditionStateService(
        EncounterActorIndex(d.members),authority,clock_id="leader-clock",
        definitions=DEFAULT_CONDITIONS+(ConditionDefinition("DEAD"),))
    policy_runtime=QueuedModel(*model_results)
    interpreter=LegacyFixtureModifierAgent(runtime=policy_runtime,
                                   model_target=ModelTarget("fake","synthetic"))
    def context(command,engine):
        if command.kind=="MORALE_RECHECK":
            return ModifierContext(
                command.command_id,command.kind,command.actor_id,None,
                force.groups[0].group_id,d.encounter_id,engine.version,
                engine.profile.profile_id,
                (("VERIFIED_LEADER_DEAD",True),),
                (RuleBundle("Rules.Monster.ORC.v04","2026-11-21",
                            ORC_RULE,("orc-01",),"SourceChecked",True),),
                (("orc-01","leader"),("orc-02","ordinary"),
                 ("orc-03","ordinary")))
        assert command.actor_id=="alho"
        return ModifierContext(
            command.command_id,"MELEE_ATTACK","alho",command.target_id,
            party.party_id,d.encounter_id,engine.version,
            engine.profile.profile_id,(("FULL_DAYLIGHT",False),),
            (RuleBundle("Approved.Party.Ordinary","2026-11",
                        "Ordinary party melee uses baseline weapon/ability modifiers.",
                        ("alho",)),),
            (("alho","character"),))
    surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,
                            "ENCOUNTER_AGENT","verified-surprise",profile.profile_id)
    engine=CombatEngine(d,surprise=surprise,roller=DiceRoller(source),
                        dice=canonical_dice_kit(d),profile=profile,
                        session_id="leadership",condition_state=conditions,
                        modifier_required=True)
    engine._test_modifier_resolver=CombatAgentModifierResolver(
        interpreter,context_factory=context)
    return engine,conditions,authority,source,policy_runtime


def test_verified_leader_death_source_changes_orc_morale_before_normal_check():
    no_attack_modifier=json_model(status="NO_MODIFIER",reason="No player side special rule.")
    changed=json_model(contribution(
        "MORALE_SCORE",6,"Rules.Monster.ORC.v04",
        "surviving group's morale from 8 to 6",
        ["VERIFIED_LEADER_DEAD"],"leadership-morale"))
    e,state,authority,dice,model=make_leadership_engine(
        model_results=(no_attack_modifier,changed))
    decision=e.next_decision()
    assert decision.actor_id=="alho"
    command=CombatCommand("alho-hits-leader",e.session_id,
                          decision.actor_id,decision.version,decision.token,
                          "ATTACK_MELEE","orc-01")
    e.submit(replace(command,modifier_decision=(
        e._test_modifier_resolver.for_attack(command,e))))
    assert e.snapshot()["hp"]["orc-01"]==0
    assert not any(x.kind=="MORALE_CHECK" for x in e.journal())
    assert e._morale.current_score("orc-group-01")==8
    assert dice.cursor==4
    # An arbitrary player announcement cannot mint DEAD or a morale check.
    with pytest.raises(CombatError,match="verified condition-source"):
        e.reconcile_verified_morale_conditions("unverified-death")
    assert len(model.calls)==1 and dice.cursor==4
    evidence=authority.verified(
        "leader-death-verified","orc-01","APPLY","mentzer.basic.death")
    state.apply(ApplyCondition(
        ConditionCommand("status-record-leader-dead","leader-death-verified",
                         "orc-01",0,"corr-leader",evidence),
        "verified-death-instance","DEAD",None,"mentzer.basic",
        "mentzer.basic.death",applied_at_game_seconds=0,
        expiry_at_game_seconds=None))
    score_decision=e._test_modifier_resolver.for_verified_group_event(
        "leader-death-verified","orc-group-01",e)
    assert score_decision is not None
    first=e.reconcile_verified_morale_conditions(
        "leader-death-verified",
        group_decisions={"orc-group-01":score_decision})
    assert e._morale.current_score("orc-group-01")==6
    updates=[x for x in e.journal() if x.kind=="MORALE_SCORE_UPDATED"]
    assert len(updates)==1
    assert updates[0].details["previous_score"]==8
    assert updates[0].details["new_score"]==6
    assert updates[0].details["check_created"] is False
    checks=[x for x in e.journal() if x.kind=="MORALE_CHECK"]
    assert len(checks)==1 and checks[0].details["morale_score"]==6
    assert checks[0].details["raw_total"]==7 and not checks[0].details["passed"]
    from aidm.combat.session import CombatSessionService
    public, _ = CombatSessionService._public_events(e, 0)
    display = next(row["text"] for row in public if row["kind"] == "MORALE_CHECK")
    assert "2d6 = 3 + 4 = 7 vs morale 6 — failed" in display
    assert e.outcome=="PARTY_VICTORY" and dice.cursor==6
    assert len(model.calls)==2
    second=e.reconcile_verified_morale_conditions("leader-death-verified")
    assert second==first
    assert dice.cursor==6 and len(model.calls)==2
    assert len([x for x in e.journal() if x.kind=="MORALE_SCORE_UPDATED"])==1
    assert len([x for x in e.journal() if x.kind=="MORALE_CHECK"])==1


def test_new_morale_score_never_auto_rolls_without_normal_trigger():
    no_attack_modifier=json_model(status="NO_MODIFIER",reason="No special rule.")
    changed=json_model(contribution(
        "MORALE_SCORE",6,"Rules.Monster.ORC.v04",
        "surviving group's morale from 8 to 6",
        ["VERIFIED_LEADER_DEAD"],"leadership-morale"))
    e,state,authority,dice,model=make_leadership_engine(
        model_results=(no_attack_modifier,changed))
    # Typed morale model is not called merely because the Engine exists.
    assert e._morale.current_score("orc-group-01")==8
    assert not [x for x in e.journal() if x.kind=="MORALE_SCORE_UPDATED"]
    assert not [x for x in e.journal() if x.kind=="MORALE_CHECK"]
    assert len(model.calls)==0 and dice.cursor==0
