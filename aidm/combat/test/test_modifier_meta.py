"""DES-001.7.4 — real Meta/CombatSession/Engine opt-in modifier transport.

The fake provider is a scripted oracle, NOT a real language model; final BON
UAT must run an independent genuine configured Responses model.
"""
from __future__ import annotations

from aidm.combat.test.modifier_fixture_agent import LegacyFixtureModifierAgent

import json
from fastapi.testclient import TestClient

from braider import ContextItem, ModelTarget
from aidm.combat.dice import FixedRollSource
from aidm.combat.modifiers import ModelModifierAgent, ModifierContext, RuleBundle
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import FakeLogger, WIN_FACES, act, start, log
from aidm.combat.test.test_modifier_engine import json_model, contribution
from aidm.config import load_config
from aidm.web.app import create_chat_app


ORC_SOURCE = (
    "A fighting Orc, including a chieftain, has -1 to its Hit roll in "
    "daylight; this changes neither AC nor damage."
)


class ScriptedModelOutput:
    """Only test transport: every proposed effect still goes through Braider."""
    def __init__(self):
        self.calls=[]
    def invoke(self, *, model_target, instructions, input_text, approved_context):
        task=json.loads(approved_context[ContextItem.TASK_CONTEXT])
        actor=task["actor_id"]
        self.calls.append((actor,task["facts"]["FULL_DAYLIGHT"]))
        if actor.startswith("orc-"):
            return json_model(contribution(
                "MELEE_TO_HIT",-1,"Rules.Monster.ORC.2026-11-21",
                "has -1 to its Hit roll in daylight",
                ["FULL_DAYLIGHT"],"daylight"))
        return json_model(status="NO_MODIFIER",
                          reason="No authored party combat special bonus.")


def test_meta_to_combat_session_to_source_model_to_real_dice_remains_player_safe():
    model=ScriptedModelOutput()
    agent=LegacyFixtureModifierAgent(runtime=model,
                            model_target=ModelTarget("fake","synthetic"))
    def ctx(command,engine):
        is_orc=command.actor_id.startswith("orc-")
        source=(
            RuleBundle("Rules.Monster.ORC.2026-11-21","2026-11-21",
                       ORC_SOURCE,(command.actor_id,),"SourceChecked",True)
            if is_orc else
            RuleBundle("Approved.Party.Baseline","2026-11-20",
                       "Normal party actors use baseline STR and weapon only.",
                       (command.actor_id,),source_status="Approved"))
        return ModifierContext(
            command.command_id,"MELEE_ATTACK",command.actor_id,
            command.target_id,
            "orc-group-01" if is_orc else "party-3v3",
            engine.definition.encounter_id,engine.version,
            engine.profile.profile_id,
            (("FULL_DAYLIGHT",True),),
            (source,),((command.actor_id,"ordinary" if is_orc else "character"),))
    service=CombatSessionService(
        roll_source_factory=lambda:FixedRollSource(WIN_FACES),
        modifier_policy=agent,modifier_context_factory=ctx)
    app=create_chat_app(
        settings=load_config(environ={"AIDM_MODE":"test"},
                             dotenv_path="/unavailable/env"),
        logger=FakeLogger(),combat_session_handler=service)
    with TestClient(app) as client:
        current=start(client)["combat"]
        result=act(client,current,"HOLD",action_id="modifier-start")
        assert result["status"] == "NEEDS_PLAYER_INPUT"
        # The owner-authored 3v3 has TWO human decision slots, Alho and
        # Sho-Rembo. After Alho holds, Evro acts, then Sho must decide
        # before ANY Orc gets its turn. Never silently inject a human HOLD.
        assert result["combat"]["next_decision"]["actor_id"]=="sho-rembo"
        result=act(client,result["combat"],"HOLD",action_id="modifier-sho")
        assert result["status"] in ("NEEDS_PLAYER_INPUT","COMPLETED","NEEDS_RULING")
        active=service._sessions["s1"].engine
        orc_resolved=[e for e in active.journal() if
                      e.kind=="MELEE_RESOLVED" and
                      e.actor_id in ("orc-01","orc-02","orc-03")]
        assert orc_resolved, ("The authenticated CombatSession must invoke a real orc turn; "
            + "reply=" + repr(result)[:1200] + "; internal=" + repr([(x.kind,x.actor_id,x.details) for x in active.journal()[-12:]])[:2200])
        for event in orc_resolved:
            decision=event.details["modifier_interpretation"]
            assert decision["special_hit"]==-1
            assert decision["fact_snapshot"]["FULL_DAYLIGHT"] is True
            assert decision["actor_id"]==event.actor_id
            assert decision["contributions"][0]["source_id"]=="Rules.Monster.ORC.2026-11-21"
        assert any(actor.startswith("orc-") for actor,_ in model.calls)
        view=log(client,result["combat"])
        safe_dump=json.dumps(view)
        assert "has -1 to its Hit roll in daylight" not in safe_dump
        assert "Rules.Monster.ORC.2026-11-21" not in safe_dump
        assert "modifier_interpretation" not in safe_dump
