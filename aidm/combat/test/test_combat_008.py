"""COMBAT-008. Real provider adapter with controlled responses and transport faults."""
import json
from dataclasses import replace

import pytest

from aidm.combat.batch_modifiers import BatchModifierAgent
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.modifiers import ModifierError, ModifierProviderUnavailable, ModifierRulingRequired
from aidm.combat.test.live_combat_008 import exercise, DAYLIGHT_RULE
from aidm.combat.test.test_batch_modifiers import subjects, reply, effect
from aidm.provider_audit import audit_turn
from unittest.mock import patch


def response(data):
    return {"status":"completed","output":[{"type":"message","content":[
        {"type":"output_text","text":json.dumps(data)}]}]}


def policy(transport):
    return OpenAIResponsesPolicy(api_key="test",model="fixture",transport=transport)


@pytest.mark.parametrize("scope",["STANDING","ROUND"])
@pytest.mark.parametrize("fault",["timeout","incomplete","exhaust"])
def test_partial_repair_keeps_good_rows_and_precise_failures(scope,fault):
    calls=[]
    rows=tuple(replace(s,evaluation_id=scope+":"+s.actor_id) for s in subjects())
    rows=(replace(rows[0],facts={"FULL_DAYLIGHT":True}),*rows[1:])
    def send(body,key,timeout):
        calls.append(body)
        req=json.loads(json.loads(body)["input"])
        data=reply(req["evaluation_ids"])
        if len(calls)==1:
            data["hit_modifiers"][0]=-1
            data["rows"][0]["effects"]=[effect(rows[0])]
            data["damage_modifiers"][1]=True
            data["rows"][2].update(status="NEEDS_RULING",reason="private source question")
        elif fault=="incomplete" and len(calls)==2:
            return {"status":"incomplete"}
        elif fault=="exhaust" or (fault=="timeout" and len(calls)==2):
            raise TimeoutError("private connection detail")
        return response(data)
    agent=BatchModifierAgent(policy(send),3 if fault=="incomplete" else 2)
    with audit_turn("mixed","repair"), patch.object(
            agent.policy._audit,"call",wraps=agent.policy._audit.call) as audited:
        if fault=="exhaust":
            with pytest.raises(ModifierProviderUnavailable):
                agent.assess(scope,rows,profile="fixture",round_index=1)
        else:
            accepted=agent.assess(scope,rows,profile="fixture",round_index=1)
            assert tuple(r.subject for r in accepted)==rows
            assert [r.totals(r.subject.facts) for r in accepted]==[(-1,0),(0,0),(0,0)]
    attempts = [(c.kwargs["logical_attempt"],c.kwargs["transport_attempt"])
                for c in audited.call_args_list]
    assert attempts == [(1,1),(2,1),(3,1) if fault=="incomplete" else (2,2)]
    assert calls[1]==calls[2]
    req=json.loads(json.loads(calls[1])["input"])
    assert req["assessment_reason"]=="REPAIR" and req["N"]==2
    assert req["evaluation_ids"]==[s.evaluation_id for s in rows[1:]]
    assert req["repair_failures"]=={
        rows[1].evaluation_id:"Invalid evaluation row, ID or signed integer totals",
        rows[2].evaluation_id:"Source prerequisite requires a ruling"}


def test_unusable_output_never_becomes_a_source_ruling():
    calls=[]
    def send(body,key,timeout):
        calls.append(body)
        return {"status":"incomplete"}
    with pytest.raises(ModifierError,match="Invalid provider response envelope") as failure:
        BatchModifierAgent(policy(send),2).assess("ROUND",subjects(),profile="fixture",
            round_index=1,assessment_reason="MID_ROUND_REASSESSMENT")
    assert not isinstance(failure.value,(ModifierRulingRequired,ModifierProviderUnavailable))
    assert len(calls)==2 and calls[0]==calls[1]
    req=json.loads(json.loads(calls[1])["input"])
    assert req["assessment_reason"]=="MID_ROUND_REASSESSMENT" and not req["repair_failures"]


@pytest.mark.parametrize("daylight",[True,False])
@pytest.mark.parametrize("fault",[None,"STANDING","ROUND"])
def test_actual_daylight_roll_and_batch_cadence(daylight,fault):
    calls=[]
    def send(body,key,timeout):
        req=json.loads(json.loads(body)["input"])
        scope=req["assessment_scope"]
        calls.append((scope,body))
        if fault==scope and sum(s==scope for s,_ in calls)==1:
            raise TimeoutError("private connection detail")
        assert req["N"]==9 and not req["repair_failures"] and req["assessment_reason"]=="NORMAL"
        assert req["shared_facts"]["FULL_DAYLIGHT"] is daylight
        data=reply(req["evaluation_ids"])
        if scope=="STANDING":
            rule=next(b for b in req["authoritative_rules"] if DAYLIGHT_RULE in b["rules"])
            for i,subject in enumerate(req["subjects"]):
                if subject["actor_id"] in rule["actor_ids"]:
                    data["rows"][i]["effects"]=[{"operation":"MELEE_TO_HIT","amount":-1,
                        "source_id":rule["source_id"],"source_excerpt":DAYLIGHT_RULE,
                        "requires":[{"fact":"FULL_DAYLIGHT","value":True}]}]
                    data["hit_modifiers"][i]=-int(daylight)
        return response(data)
    result=exercise(policy(send),daylight)
    assert result["special_hit"]==-int(daylight)
    assert [s for s,_ in calls]==["STANDING"]*(1+(fault=="STANDING"))+["ROUND"]*(1+(fault=="ROUND"))
    if fault:
        first,retry=[b for s,b in calls if s==fault]
        assert first==retry


def test_live_smoke_distinguishes_transport_and_two_six_row_repairs(capsys):
    """Reproduce the observed call pattern with controlled validation faults."""
    from aidm.combat.test.live_combat_008 import SmokePolicy, run_case
    calls=[]
    def send(body,key,timeout):
        calls.append(body)
        if len(calls)==1:
            raise TimeoutError()
        req=json.loads(json.loads(body)["input"])
        data=reply(req["evaluation_ids"])
        rule=next(b for b in req["authoritative_rules"] if DAYLIGHT_RULE in b["rules"])
        for i,subject in enumerate(req["subjects"]):
            if subject["actor_id"] not in rule["actor_ids"]:
                continue
            if len(calls)==2:
                data["rows"][i]["effects"]=[{"operation":"MELEE_TO_HIT","amount":-1,
                    "source_id":rule["source_id"],"source_excerpt":DAYLIGHT_RULE,
                    "requires":[{"fact":"FULL_DAYLIGHT","value":True}]}]
                data["hit_modifiers"][i]=-1
            elif len(calls)==3:
                data["hit_modifiers"][i]=-1  # unsupported total
            elif len(calls)==4:
                data["damage_modifiers"][i]=True  # invalid integer
        return response(data)
    agent=SmokePolicy(api_key="test",model="fixture",transport=send)
    result,counts=run_case(agent,True)
    assert counts=={"normal":2,"repairs":2,"physical":5}
    assert calls[0]==calls[1] and calls[3]!=calls[4]
    assert [len(c["ids"]) for c in agent.calls]==[9,9,6,6]
    assert result["modified_hit"]==1 and result["special_hit"]==-1
    log=capsys.readouterr().out
    assert "Totals contradict" in log and "signed integer totals" in log and "APPLIED" in log
    agent.calls[-1]["ids"].append("already-accepted")
    with pytest.raises(AssertionError,match="Repair rows"):
        agent.verify()
    agent.calls[-1]["ids"].pop()
    agent.calls[0]["wire"][1]="different"
    with pytest.raises(AssertionError,match="Transport payload"):
        agent.verify()


def test_live_smoke_rejects_extra_normal_batches_and_unresolved_rows():
    from aidm.combat.test.live_combat_008 import SmokePolicy
    agent=SmokePolicy(api_key="test",model="fixture")
    for scope in ("STANDING","ROUND","ROUND"):
        agent.calls.append(dict(scope=scope,reason="NORMAL",ids=list(range(9)),
                                feedback={},wire=["same"],failed={}))
    with pytest.raises(AssertionError,match="cadence"):
        agent.verify()
    agent.calls.pop()
    agent.calls[-1]["failed"]={"pending":"Invalid signed source evidence"}
    with pytest.raises(AssertionError,match="Unresolved"):
        agent.verify()


def test_smoke_reports_exhaustion_without_leaking_or_repairing(capsys):
    from urllib.error import HTTPError, URLError
    from aidm.combat.test.live_combat_008 import SmokePolicy, run_case

    errors = [URLError(TimeoutError("private detail")),
              HTTPError("private url", 503, "private detail", {}, None)]

    def send(body, key, timeout):
        raise errors.pop(0)

    agent = SmokePolicy(api_key="test", model="fixture", transport=send)
    with pytest.raises(ModifierProviderUnavailable):
        run_case(agent, True)
    output = capsys.readouterr().out
    assert "WIRE URLError TimeoutError elapsed_ms" in output
    assert "WIRE HTTPError HTTP 503 elapsed_ms" in output
    assert "private" not in output and "VALIDATION" not in output
    assert len(agent.calls) == 1 and agent.calls[0]["reason"] == "NORMAL"
    first, second = agent.calls[0]["wire"]
    assert first == second and not errors


@pytest.mark.parametrize("batch,options,expected", [
    (True, {}, [15, 14]),
    (False, {}, [10, 9]),
    (True, {"timeout_seconds": 10}, [10, 9]),
    (True, {"timeout_seconds": 4}, [4, 3]),
    (True, {"timeout_seconds": 20}, [20, 9]),
])
def test_batch_timeout_shares_deadline_and_respects_override(monkeypatch, batch, options, expected):
    from aidm.combat import live_policy
    from braider import ModelTransportUnavailable
    now = [100.0]
    monkeypatch.setattr(live_policy, "monotonic", lambda: now[0])
    attempts = []

    def send(body, key, timeout):
        attempts.append((body, timeout))
        now[0] += timeout + 1
        raise TimeoutError()

    agent = OpenAIResponsesPolicy(api_key="test", model="fixture", transport=send, **options)
    schema = dict(response_schema_name="batch_melee_modifiers",
                  response_schema={"type": "object"}) if batch else {}
    with pytest.raises(ModelTransportUnavailable):
        agent._invoke(instructions="instructions", input_text="original", **schema)
    assert [timeout for _, timeout in attempts] == expected
    assert attempts[0][0] == attempts[1][0]


def test_batch_can_finish_after_ten_seconds_without_repair(monkeypatch):
    from aidm.combat import live_policy
    now = [100.0]
    monkeypatch.setattr(live_policy, "monotonic", lambda: now[0])
    calls = []

    def send(body, key, timeout):
        calls.append(timeout)
        if timeout < 12:
            raise TimeoutError()
        now[0] += 12
        return response(reply(json.loads(json.loads(body)["input"])["evaluation_ids"]))

    with audit_turn("slow-batch", "round"):
        rows = BatchModifierAgent(policy(send), 2).assess(
            "ROUND", subjects(), profile="fixture", round_index=1)
    assert len(rows) == len(subjects())
    assert calls == [15]
