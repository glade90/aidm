"""DES-041.4/.5/.6 integrated deterministic event list; no model or SQL calls."""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.character_identity import CharacterSex
from aidm.combat.dice import FixedRollSource
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE
from aidm.combat.session import CombatSessionService, ScriptedIntentPolicy, _COMBAT_CUE_EMOJI
from aidm.combat.test.test_combat_session import FakeLogger, start, act, log
from aidm.config import load_config
from aidm.web.app import create_chat_app


def singleton(ml=8):
    d=canonical_three_vs_three().encounter
    foe=d.opposing_forces[0]
    only=foe.side.members[0]
    group=replace(foe.groups[0],member_actor_ids=(only.encounter_actor_id,),morale_rating=ml)
    bg=replace(d.battleground,
        initial_placements=tuple(p for p in d.battleground.initial_placements
                                 if p.actor_id not in ("orc-02","orc-03")),
        melee_relations=tuple(r for r in d.battleground.melee_relations
                              if r.actor_a not in ("orc-02","orc-03")
                              and r.actor_b not in ("orc-02","orc-03")))
    actors=tuple(replace(a,sex=CharacterSex.FEMALE,sex_source_ref="TEST_ONLY")
                 if a.encounter_actor_id=="alho" else a for a in d.party.members)
    party=replace(d.party,side=replace(d.party.side,members=actors))
    return replace(d,party=party,opposing_forces=(replace(foe,side=replace(
        foe.side,members=(only,)),groups=(group,)),),battleground=bg)


class Capture(ScriptedIntentPolicy):
    def __init__(self):
        self.calls=[]
    def narrate(self,*,verified_events):
        self.calls.append(verified_events)
        return None


@pytest.mark.parametrize("ml,morale_faces,expected",[(8,(6,6),"failed"),(8,(2,2),"passed"),(12,(),"steadfast")])
def test_combined_chat_morale_and_weapon_event_order(ml,morale_faces,expected):
    # After a passing/automatic check, allow Evro's miss and a pending
    # Sho turn; the event list must contain the check before that decision.
    source=FixedRollSource((6,3,18,1,*morale_faces,1,1,1,1))
    profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True,morale_enabled=True)
    policy=Capture()
    service=CombatSessionService(prototype_encounter=singleton(ml),
        roll_source_factory=lambda:source,rule_profile_factory=lambda:profile,intent_policy=policy)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
                        logger=FakeLogger(),combat_session_handler=service)
    with TestClient(app) as client:
        first=start(client)["combat"]
        response=act(client,first,"Orc 1",action_id="morale-attack")
        view=response["combat"]
        entries=view["new_log_entries"]
        attack=next(x for x in entries if x["kind"]=="MELEE_RESOLVED")
        assert attack["text"]=="Alho hits Orc 1 for 1 damage with her Flail"
        assert attack["cue"]=="HIT"
        kind="MORALE_AUTO_STEADFAST" if ml==12 else "MORALE_CHECK"
        checks=[x for x in entries if x["kind"]==kind]
        assert len(checks)==1
        check=checks[0]
        assert check["cue"]=="MORALE" and check["seq"]>attack["seq"]
        assert ("stands firm" if expected!="failed" else "morale breaks") in check["text"]
        assert check["text"] in response["message"]
        if morale_faces:
            expected_roll = (f"2d6 = {morale_faces[0]} + {morale_faces[1]} = "
                             f"{sum(morale_faces)} vs morale {ml}")
            assert expected_roll in check["text"]
        else:
            assert "2d6" not in check["text"] and "no roll" in check["text"]
        # The public journal already has a MORALE cue, but chat has no
        # dedicated emoji. Do not introduce a new icon for this story.
        assert "MORALE" not in _COMBAT_CUE_EMOJI
        escapes=[x for x in entries if x["kind"]=="ESCAPED"]
        assert len(escapes)==(1 if expected=="failed" else 0)
        if escapes:
            assert escapes[0]["seq"]>check["seq"] and escapes[0]["text"] in response["message"]
            assert "withdraw" not in check["text"]
        assert response["message"].index(attack["text"])<response["message"].index(check["text"])
        engine=service._sessions["s1"].engine
        original=next(e for e in engine.journal() if e.seq==attack["seq"])
        assert original.public_message=="Alho hits Orc 1 for 1 damage"
        assert original.details["weapon_id"]=="flail"
        assert not any("with her Flail" in line or "morale breaks" in line
                       or "2d6 =" in line or "vs morale" in line
                       for call in policy.calls for line in call)
        before=(engine.snapshot(),engine.journal(),source.cursor,len(policy.calls))
        audit=log(client,view)["combat"]["new_log_entries"]
        assert [x for x in audit if x["seq"]==check["seq"]]==checks
        assert (engine.snapshot(),engine.journal(),source.cursor,len(policy.calls))==before
        assert not any(key in json.dumps(response) for key in ("morale_score","raw_total","adjusted_total","attack_display_context"))
        assert _COMBAT_CUE_EMOJI["MISS"]=="💨"


def test_initial_no_fight_is_listed_without_roll_or_fabricated_check():
    profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True,morale_enabled=True)
    source=FixedRollSource(())
    service=CombatSessionService(prototype_encounter=singleton(2),
        roll_source_factory=lambda:source,rule_profile_factory=lambda:profile)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
                        logger=FakeLogger(),combat_session_handler=service)
    with TestClient(app) as client:
        response=start(client)
        rows=response["combat"]["new_log_entries"]
        no_fight=[x for x in rows if x["kind"]=="MORALE_NO_FIGHT"]
        assert len(no_fight)==1 and no_fight[0]["text"] in response["message"]
        assert not any(x["kind"]=="MORALE_CHECK" for x in rows)
        assert source.cursor==0
