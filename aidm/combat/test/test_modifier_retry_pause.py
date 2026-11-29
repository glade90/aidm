"""DES-001.7.4 — ten LLM attempts, warnings from first failure, hard pause.

Source-neutral tests use scripted, independently invalid model responses.
They exercise real Combat Agent / deterministic Engine and Meta session
wiring without invoking an external model or consuming false combat dice.
"""
from __future__ import annotations

from aidm.combat.test.modifier_fixture_agent import LegacyFixtureModifierAgent

from dataclasses import replace
import logging

import pytest
from fastapi.testclient import TestClient
from braider import ModelTarget

from aidm.combat.dice import FixedRollSource
from aidm.combat.engine import CombatCommand, CombatStatus
from aidm.combat.modifier_agent import CombatAgentModifierResolver
from aidm.combat.modifiers import (
    LegacyModelModifierAgent, ModifierRetriesExhausted, ModifierContext, RuleBundle,
)
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import WIN_FACES, FakeLogger, act, start
from aidm.combat.test.test_modifier_contract_uat import (
    SequencedModel, effect, proposal, request_context,
)
from aidm.combat.test.test_modifier_engine import build, contribution, json_model
from aidm.config import load_config
from aidm.web.app import create_chat_app


def _model(*responses):
    runtime=SequencedModel(*responses)
    return LegacyFixtureModifierAgent(
        runtime=runtime,model_target=ModelTarget("fake","scripted")),runtime


def test_first_failed_attempt_writes_warning_even_when_second_succeeds(caplog):
    c=request_context()
    bad=proposal(effect(c,scope="ACTION",effect_id="invalid-id"))
    good=proposal(effect(c))
    policy,runtime=_model(bad,good)
    warnings=[]
    with caplog.at_level(logging.WARNING,logger="aidm.combat.modifiers"):
        decision=policy.interpret(
            c,on_failed_attempt=lambda ctx,n,limit,code:
                warnings.append((ctx.event_id,n,limit,code)))
    assert decision.total("MELEE_TO_HIT")==1
    assert len(runtime.calls)==2
    assert warnings==[(c.event_id,1,10,"INVALID_MODIFIER_CONTRACT")]
    assert len([x for x in caplog.records
                if x.name=="aidm.combat.modifiers"])==1
    assert "attempt=1 max_attempts=10" in caplog.text
    assert "invalid-id" not in caplog.text


def test_ninth_failure_then_tenth_good_response_succeeds_without_eleventh():
    c=request_context()
    bad=proposal(effect(c,scope="ROUND",effect_id="",
                        expires_round=c.round_index))
    good=proposal(effect(c))
    policy,runtime=_model(*([bad]*9),good)
    warnings=[]
    decision=policy.interpret(
        c,on_failed_attempt=lambda ctx,n,limit,code:warnings.append(n))
    assert decision.total("MELEE_TO_HIT")==1
    assert warnings==list(range(1,10))
    assert len(runtime.calls)==10
    assert not runtime.replies
    assert runtime.calls[-1]["request"]["attempt"]==10
    assert all(call["trusted"]==runtime.calls[0]["trusted"]
               for call in runtime.calls[1:])


def test_all_ten_fail_and_halt_without_silently_dropping_modifiers():
    c=request_context()
    invalid=proposal(effect(c,scope="ACTION",effect_id="invalid-id"))
    policy,runtime=_model(*([invalid]*10))
    warnings=[]
    with pytest.raises(ModifierRetriesExhausted) as exc:
        policy.interpret(c,on_failed_attempt=lambda ctx,n,limit,code:
                         warnings.append((n,limit,code)))
    assert exc.value.attempts==10
    assert len(runtime.calls)==10
    assert warnings==[(n,10,"INVALID_MODIFIER_CONTRACT") for n in range(1,11)]
    assert not runtime.replies


def fixture_attack_reply(*,invalid=False):
    item=contribution("MELEE_TO_HIT",-1,"Rules.Monster.ORC.v04",
                      "has -1 to its Hit roll in daylight",
                      ["FULL_DAYLIGHT"],"fixture-condition")
    if invalid:
        item.update(scope="ACTION",effect_id="bad")
    return json_model(item)


def test_exhaustion_sets_private_warning_events_and_hard_pauses_real_engine():
    invalid=fixture_attack_reply(invalid=True)
    engine,source,fake,seen=build([1,6,18,3],invalid)
    pending=engine.next_decision()
    assert pending is not None
    before=engine.snapshot()
    assert source.cursor==2  # normal initial initiative, not melee dice
    command=CombatCommand("bad-typed-modifier",engine.session_id,
                          pending.actor_id,pending.version,pending.token,
                          "ATTACK_MELEE","alho")
    with pytest.raises(ModifierRetriesExhausted):
        engine._test_modifier_resolver.for_attack(command,engine)
    after=engine.snapshot()
    assert after["hp"]==before["hp"]
    assert after["version"]==before["version"]
    assert after["round_index"]==before["round_index"]
    assert after["pending_actor"]==before["pending_actor"]
    assert after["status"]==CombatStatus.NEEDS_RULING.value
    assert source.cursor==2
    journal=engine.journal()
    warnings=[event for event in journal if
              event.kind=="MODIFIER_LLM_ATTEMPT_WARNING"]
    stops=[event for event in journal if
           event.kind=="MODIFIER_LLM_RETRIES_EXHAUSTED"]
    assert len(warnings)==10
    assert [x.details["attempt"] for x in warnings]==list(range(1,11))
    assert all(x.details["severity"]=="WARNING" for x in warnings)
    assert all(x.details["event_id"]==command.command_id for x in warnings)
    assert len(stops)==1
    assert stops[0].details["status"]=="PAUSED_FOR_INVESTIGATION"
    assert stops[0].details["attempts"]==10
    assert all(x.public_message is None for x in (*warnings,*stops))
    assert "invalid-id" not in str(journal)
    assert engine.next_decision() is None  # cannot step the next combatant
    # Internal diagnostic codes are never copied into player-safe view.
    assert "MODIFIER_LLM_ATTEMPT_WARNING" not in str(engine.player_view())
    assert "Rules.Monster.ORC.v04" not in str(engine.player_view())


def test_warning_audited_after_one_failure_but_real_melee_completes():
    invalid=fixture_attack_reply(invalid=True)
    valid=fixture_attack_reply()
    engine,source,fake,seen=build([1,6,18,3],valid)
    policy,runtime=_model(invalid,valid)
    old=engine._test_modifier_resolver
    engine._test_modifier_resolver=CombatAgentModifierResolver(
        policy,context_factory=old._context_factory)
    pending=engine.next_decision()
    command=CombatCommand("retry-success-1",engine.session_id,
                          pending.actor_id,pending.version,pending.token,
                          "ATTACK_MELEE","alho")
    resolved=engine._test_modifier_resolver.for_attack(command,engine)
    assert resolved.total("MELEE_TO_HIT")==-1
    assert len([e for e in engine.journal() if e.kind==
                "MODIFIER_LLM_ATTEMPT_WARNING"])==1
    assert engine.status() is not CombatStatus.NEEDS_RULING
    engine.submit(replace(command,modifier_decision=resolved))
    assert source.cursor==4
    assert len(runtime.calls)==2
    assert [e.kind for e in engine.journal()].count(
        "MODIFIER_LLM_RETRIES_EXHAUSTED")==0


@pytest.mark.parametrize("limit", [1, 3, 10, 12])
def test_meta_gateway_reports_paused_investigation_not_another_combat_prompt(limit, monkeypatch):
    monkeypatch.setenv("AIDM_MODIFIER_MAX_ATTEMPTS", str(limit))
    rule="An enchanted crest grants +1 to its bearer's melee Hit roll."
    bad=proposal(effect(request_context(),scope="ACTION",effect_id="bad"))
    runtime=SequencedModel(*([bad]*limit))
    policy=LegacyModelModifierAgent(runtime=runtime,model_target=ModelTarget("fake","scripted"))
    sources=[]
    def dice_factory():
        dice=FixedRollSource(WIN_FACES)
        sources.append(dice)
        return dice
    def context(command,engine):
        bundle=RuleBundle("Approved.source.test","test-v1",rule,
                          (command.actor_id,),source_status="Approved")
        return ModifierContext(
            command.command_id,"MELEE_ATTACK",command.actor_id,
            command.target_id,None,engine.definition.encounter_id,
            engine.version,engine.profile.profile_id,(),(bundle,),
            scene_narrative="An enchanted crest is currently worn.",
            round_index=engine.round_index)
    service=CombatSessionService(
        roll_source_factory=dice_factory,modifier_policy=policy,
        modifier_context_factory=context)
    app=create_chat_app(settings=load_config(
        environ={"AIDM_MODE":"test"},dotenv_path="/unavailable/.env"),
        logger=FakeLogger(),combat_session_handler=service)
    with TestClient(app) as client:
        initial=start(client)
        reply=act(client,initial["combat"],"attack orc 1",
                  action_id="pause-failed-llm")
        combat=reply["combat"]
        assert reply["status"]=="NEEDS_RULING"
        assert combat["phase_label"]=="PAUSED_FOR_INVESTIGATION"
        assert combat["next_decision"] is None
        assert combat["awaiting_player"] is False
        assert "PAUSED" in reply["message"].upper() or "PAUSED" in str(reply)
        expected = f"failed {limit} {'attempt' if limit == 1 else 'attempts'}."
        assert expected in reply["message"]
        e=service._sessions["s1"].engine
        warnings=[x for x in e.journal() if
                  x.kind=="MODIFIER_LLM_ATTEMPT_WARNING"]
        assert len(warnings)==limit and sources[0].cursor==2
        assert all(x.details["max_attempts"]==limit for x in warnings)
        assert [x.details["attempt"] for x in warnings]==list(range(1,limit+1))
        assert "Approved.source.test" not in str(reply)
        assert "modifier_interpretation" not in str(reply)
        blocked=act(client,initial["combat"],"attack orc 1",
                    action_id="pause-next-attempt")
        assert blocked["status"] in ("BLOCKED","NEEDS_RULING")
        assert expected in blocked["message"]
        assert e.snapshot()["modifier_pause_attempts"] == limit
        assert len(runtime.calls)==limit
        assert sources[0].cursor==2
