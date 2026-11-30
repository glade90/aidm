"""Actual CombatEngine + CombatRoundAgent saving throw handoff, scripted model in CI."""
from dataclasses import replace
import json
import pytest
from braider import ContextItem
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.save_agent import CombatSaveResolver, SaveDecision, SAVE_SCHEMA, save_actor
from aidm.combat.test.test_engine import make_engine, act
from aidm.combat.test.test_round_agent import fake_agent
from aidm.saving_throws import SaveCategory, SaveError, SaveGuidance


GUIDANCE=(SaveGuidance("synthetic.event","Verified exposure requires a save against poison."),
          SaveGuidance("synthetic.modifier","Synthetic test rule: Alho +2 while protected, -2 when vulnerable."),
          SaveGuidance("spell.charm","An eligible target of Charm Person saves against spells."),
          SaveGuidance("spell.light","A targeted Light spell against eyes permits a save against spells."),
          SaveGuidance("spell.sleep","Sleep has no initial saving throw."))


def proposal(actor="alho", category="DEATH_RAY_POISON", amount=None,
             source="synthetic.event",status="SAVE", **changes):
    obj={"status":status,"actor_id":actor,"category":category,"source_rule_ref":source,
         "reason":"Source-guided decision",
         "modifiers":[] if amount is None else [{"amount":amount,"source_id":"synthetic.modifier","reason":"Applicable context"}]}
    obj.update(changes)
    return json.dumps(obj)


def resolve(resolver,rid="effect-1",facts=(),actors=("alho","orc-01"),event="Verified synthetic exposure"):
    return resolver.resolve(request_id=rid,correlation_id="corr-"+rid,event=event,
                            allowed_actor_ids=actors,guidance=GUIDANCE,facts=facts)


def test_actual_combat_agent_handoff_re_evaluates_current_facts_and_journals():
    engine,source=make_engine([6,2,10,13,12])
    engine.next_decision()
    agent,runtime=fake_agent(proposal(amount=2),proposal(amount=-2),proposal(actor="orc-01"))
    resolver=agent.create_save_resolver(engine)
    hp=engine.snapshot()["hp"]
    a=resolve(resolver,facts=(("protected","true"),))
    assert a.receipt.success and a.receipt.raw_roll.face==10 and a.receipt.modified_total==12
    assert a.receipt.threshold.target==12 and a.receipt.request.save_profile_ref=="human.fighter.1"
    assert resolve(resolver,facts=(("protected","true"),)) is a
    assert source.cursor==3 and len(runtime.calls)==1
    with pytest.raises(SaveError,match="Conflicting"):
        resolve(resolver,facts=(("protected","false"),))
    b=resolve(resolver,"effect-2",facts=(("vulnerable","true"),))
    assert not b.receipt.success and b.receipt.modified_total==11
    c=resolve(resolver,"effect-3")
    assert c.receipt.success and c.receipt.request.save_profile_ref=="owner.SaveF1"
    assert c.receipt.raw_roll.die_id==engine.dice.attack["orc-01"].die_id
    assert len(runtime.calls)==3 and source.cursor==5
    assert engine.saving_throws.journal()==(a.receipt,b.receipt,c.receipt)
    assert resolver.journal()==(a,b,c) and engine.snapshot()["hp"]==hp and engine.version==0
    packet=json.loads(runtime.calls[0][1][ContextItem.TASK_CONTEXT])
    assert packet["round_index"]==1 and packet["state_version"]==0
    assert packet["actors"][0]["actor_id"]=="alho" and ["WIS","9"] in packet["actors"][0]["facts"]
    assert packet["facts"]==[["protected","true"]]
    assert json.loads(runtime.calls[0][0])=={"task":"SAVING_THROW"}


@pytest.mark.parametrize("raw",[
    proposal(actor="unknown"),proposal(category="MORALE"),
    proposal(source="invented"),proposal(amount=True),
    proposal(amount=0),proposal(amount=999),proposal(threshold=4),
    proposal(reason=""),proposal(modifiers=[{"amount":1,"source_id":"unknown","reason":"invented"}]),
    proposal(modifiers=[{"amount":1,"source_id":"synthetic.modifier","reason":"one"},
                        {"amount":2,"source_id":"synthetic.modifier","reason":"two"}]),
    proposal(status="NO_SAVE"),proposal(status="NEEDS_RULING",actor=None,category=None,source=None),
    '{"status":"SAVE","status":"NO_SAVE"}',"not-json",
    RuntimeError("PRIVATE_DIAGNOSTIC"),
])
def test_bad_or_uncertain_model_never_rolls_or_retries(raw):
    engine,source=make_engine([6,2,12])
    engine.next_decision()
    agent,runtime=fake_agent(raw)
    resolver=agent.create_save_resolver(engine)
    with pytest.raises(SaveError) as err:
        resolve(resolver)
    assert "PRIVATE_DIAGNOSTIC" not in str(err.value)
    assert source.cursor==2 and engine.saving_throws.journal()==()
    with pytest.raises(SaveError,match="investigation"):
        resolve(resolver)
    assert len(runtime.calls)==1 and source.cursor==2


def test_prospective_spell_call_contracts_not_spell_execution():
    engine,source=make_engine([16,15])
    agent,runtime=fake_agent(
        proposal(actor="orc-01",category="RODS_STAVES_SPELLS",source="spell.charm"),
        proposal(actor="orc-01",category="RODS_STAVES_SPELLS",source="spell.light"),
        proposal(actor=None,category=None,source="spell.sleep",status="NO_SAVE"))
    resolver=agent.create_save_resolver(engine)
    a=resolve(resolver,"cast-charm",event="Eligible Charm Person target")
    b=resolve(resolver,"cast-light",event="Light aimed at target eyes")
    c=resolve(resolver,"cast-sleep",event="Sleep initial effect")
    assert a.receipt.success and not b.receipt.success and c.receipt is None
    assert a.receipt.threshold.target==b.receipt.threshold.target==16
    assert resolve(resolver,"cast-sleep",event="Sleep initial effect") is c
    assert source.cursor==2 and len(runtime.calls)==3
    assert engine.version==0 and engine._condition_state is None


def test_strict_schema_actual_transport_adapter():
    calls=[]
    def transport(payload,key,timeout):
        calls.append(json.loads(payload))
        return {"status":"completed","output":[{"type":"message","content":[
            {"type":"output_text","text":proposal()}]}]}
    policy=OpenAIResponsesPolicy(api_key="fixture-secret",model="fixture-mini",transport=transport)
    agent=CombatRoundAgent.from_live_policy(policy)
    engine,source=make_engine([12])
    assert resolve(agent.create_save_resolver(engine)).receipt.success
    body=calls[0]
    assert body["store"] is False and body["model"]=="fixture-mini"
    fmt=body["text"]["format"]
    assert fmt["name"]=="saving_throw_decision" and fmt["strict"] is True
    assert fmt["schema"]==SAVE_SCHEMA and "fixture-secret" not in json.dumps(body)
    assert source.cursor==1


def test_actor_source_identity_and_invalid_permitted_target():
    engine,source=make_engine([12])
    monster=next(a for a in engine.definition.members if a.encounter_actor_id=="orc-01")
    with pytest.raises(SaveError,match="no authoritative"):
        save_actor(replace(monster,save_profile_ref=None))
    agent,runtime=fake_agent(proposal())
    resolver=agent.create_save_resolver(engine)
    for actors in (("unknown",),("alho","alho"),["alho"]):
        with pytest.raises(SaveError):
            resolve(resolver,actors=actors)
    assert source.cursor==0 and not runtime.calls


def test_typed_policy_cannot_forge_decision():
    engine,source=make_engine([12])
    class Untrusted:
        def propose_saving_throw(self,context):
            return SaveDecision(context,"SAVE","synthetic.event","reason",None)
    with pytest.raises(SaveError,match="Untrusted"):
        resolve(CombatSaveResolver(engine,Untrusted()))
    assert source.cursor==0


def test_no_save_requires_approved_source_and_no_request():
    engine,source=make_engine([12])
    agent,runtime=fake_agent(proposal(actor=None,category=None,source="invented",status="NO_SAVE"))
    with pytest.raises(SaveError,match="approved source"):
        resolve(agent.create_save_resolver(engine))
    assert source.cursor==0

def test_injected_policy_exception_is_redacted_and_not_retried():
    engine,source=make_engine([12])
    class Broken:
        def propose_saving_throw(self,context):
            raise RuntimeError("private diagnostic")
    resolver=CombatSaveResolver(engine,Broken())
    with pytest.raises(SaveError,match="interpretation unavailable") as exc:
        resolve(resolver)
    assert "private diagnostic" not in str(exc.value)
    with pytest.raises(SaveError,match="investigation"):
        resolve(resolver)
    assert source.cursor==0
