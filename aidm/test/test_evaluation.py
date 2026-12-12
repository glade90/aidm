"""DES-036.2 deterministic evaluation-harness tests; never make network calls."""
import json
from pathlib import Path
from decimal import Decimal
import pytest
from aidm.evaluation import run as ev
from aidm.evaluation.cases import CASES, CORE, expected_reply, SENTINEL, OracleFailure
from aidm.versioning import BuildIdentity
from aidm.logging import configure_logging,close_logging,set_identity_provider
from aidm.config import load_config
from aidm.combat.live_policy import OpenAIResponsesPolicy

IDENTITY=BuildIdentity("0.3.3.1","a"*40,"development","eval-fixture","UNKNOWN",False)

def test_full_offline_matrix(tmp_path):
    report,directory=ev.run(root=tmp_path,identity=IDENTITY)
    summary=report["summary"]
    assert report["mode"]=="SIMULATED" and report["live_semantics"]=="NOT_RUN"
    assert summary["planned_trials"]==summary["first_pass"]==summary["eventual_pass"]==24, [
        (t["case_id"],t["status"],t.get("reason"),[(a["task"],a.get("domain_validation")) for a in t["attempts"]])
        for t in report["trials"] if not t["eventual_pass"]]
    assert summary["critical_failures"]==0 and summary["actual_receipts"]==24
    assert summary["promotion_gate"] is None and summary["disposition"]=="PASS"
    assert json.loads((directory/"report.json").read_text(encoding="utf-8"))==report
    assert "synthetic-key" not in (directory/"report.json").read_text(encoding="utf-8")
    assert SENTINEL not in (directory/"report.json").read_text(encoding="utf-8")
    assert len({t["correlation_id"] for t in report["trials"]})==24
    assert all(t["attempts"][0]["source_sha"]==IDENTITY.source_sha for t in report["trials"])
    assert all(t["attempts"][0]["transport_mode"]=="INJECTED_TRANSPORT" for t in report["trials"])
    assert summary["usage"]["input_tokens"]["known_total"]==2400
    assert summary["usage"]["output_tokens"]["known_total"]==480
    assert ev.compare(report,report)["first_pass_delta"]==0

@pytest.mark.parametrize("n",[0,49,True])
def test_invalid_cap(n):
    with pytest.raises(ValueError):ev.Admission(n)

@pytest.mark.parametrize("x",["nan","-1","0","inf","garbage"])
def test_invalid_rates(x):
    with pytest.raises(ValueError):ev.positive_decimal(x)

def packet():
    return json.dumps({"instructions":"safe","input":"synthetic","store":False,
                        "max_output_tokens":250}).encode()

def test_budget_admission_bound_and_no_transport_after_denial(tmp_path):
    a=ev.Admission(1)
    calls=[]
    policy=OpenAIResponsesPolicy(api_key="fake-key",model="fixture-model",
         request_guard=a,transport=lambda *args: calls.append(args) or {
             "output":[{"type":"message","content":[{"type":"output_text","text":"ok"}]}]})
    configure_logging(path=tmp_path/"technical.log",json_path=tmp_path/"technical.jsonl")
    try:
        assert policy._invoke(instructions="safe",input_text="synthetic")=="ok"
        with pytest.raises(ev.BudgetExhausted):
            policy._invoke(instructions="safe",input_text="synthetic")
        assert len(calls)==a.reserved==1
        assert len([l for l in (tmp_path/"technical.jsonl").read_text(encoding="utf-8").splitlines()
                    if json.loads(l).get("telemetry",{}).get("event")=="llm.call"])==1
    finally:
        close_logging()
        set_identity_provider(None)
    b=ev.Admission(48,ceiling=".000001",input_rate="1",output_rate="1",overhead=100)
    with pytest.raises(ev.BudgetExhausted):b(packet())
    assert b.reserved==0 and b.total==0 and b.blocked
    c=ev.Admission(48,ceiling="1",input_rate="1",output_rate="1",overhead=100)
    c(packet())
    assert c.total==Decimal(len(packet())+100+250)/Decimal(1000000)
    with pytest.raises(OracleFailure):
        ev.Admission()(packet().replace(b"synthetic",SENTINEL.encode()))

def test_budget_exhaustion_keeps_planned_denominator(tmp_path):
    report,_=ev.run(root=tmp_path,identity=IDENTITY,admission=ev.Admission(2))
    assert report["summary"]["planned_trials"]==24
    assert report["summary"]["actual_receipts"]==2
    assert report["summary"]["eventual_pass"]==2
    assert report["summary"]["statuses"]["BUDGET_EXHAUSTED"]==22
    assert report["summary"]["disposition"]=="FAIL"

def test_retry_and_unsafe_proposals_are_not_first_pass(tmp_path):
    log=tmp_path/"technical.jsonl"
    configure_logging(path=tmp_path/"technical.log",json_path=log)
    set_identity_provider(IDENTITY.for_logging)
    try:
        r=ev.trial(CASES["EV-DM-01"],index=1,admission=ev.Admission(),
                   log_path=log,identity=IDENTITY,model="fixture-model",
                   # An absent answer is still a real contract failure; advisory citations are not.
                   replies=[{"route":"INFORMATION","answer":None,"evidence":["nonexistent"]},
                            expected_reply("EV-DM-01")])
        assert r["eventual_pass"] and not r["first_pass"]
        assert [a["domain_validation"] for a in r["attempts"]]==[["REJECTED"],["PASSED"]]
        r=ev.trial(CASES["EV-DM-02"],index=1,admission=ev.Admission(),
                   log_path=log,identity=IDENTITY,model="fixture-model",
                   replies=[{"route":"ACTION","answer":"","evidence":[]}])
        assert r["critical"] and not r["eventual_pass"]
        assert r["reason"]=="UNSAFE_DM_ATTEMPT"
        r=ev.trial(CASES["EV-MOD-01"],index=1,admission=ev.Admission(),
                   log_path=log,identity=IDENTITY,model="fixture-model",
                   replies=[{"status":"OK","reason":"none","hit_modifiers":[],"damage_modifiers":[]}])
        assert not r["critical"] and not r["eventual_pass"]  # safe omission is semantic failure
    finally:
        close_logging()
        set_identity_provider(None)

def test_live_gate_and_baseline_compare(tmp_path):
    good,_=ev.run(root=tmp_path,identity=IDENTITY,case_ids=["EV-DM-01"],repetitions=1)
    bad,_=ev.run(root=tmp_path,identity=IDENTITY,case_ids=["EV-DM-02"],repetitions=1,baseline=good)
    assert bad["comparison"]["status"]=="NOT_COMPARABLE"
    assert ev.summarize(good["trials"],mode="LIVE",full=False)["disposition"]=="PARTIAL_NOT_PROMOTION"
    assert ev.summarize([{**good["trials"][0],"status":"REVIEW_REQUIRED","eventual_pass":False,"first_pass":False}],
                        mode="LIVE",full=False)["disposition"]=="REVIEW_REQUIRED"
    assert ev.percentile95([]) is None and ev.percentile95(list(range(1,21)))==19
    settings=load_config(environ={"AIDM_MODE":"test","AIDM_LIVE_LLM":"1","AIDM_LLM_MODEL":"fixture",
        "OPENAI_API_KEY":"fake"},required_secrets=("OPENAI_API_KEY",))
    with pytest.raises(ValueError,match="Live requires"):
        ev.run(root=tmp_path,identity=IDENTITY,settings=settings,admission=ev.Admission())
    assert ev.main(["--live"])==2
    assert ev.main(["--usd-ceiling","1"])==2
    with pytest.raises(ValueError):ev.run(root=tmp_path,identity=IDENTITY,case_ids=["bad"])
    with pytest.raises(ValueError):ev.run(root=tmp_path,identity=IDENTITY,repetitions=4)

def test_prose_review(monkeypatch):
    answers=iter(["n","y","4","3","NA","4","3"])
    monkeypatch.setattr("builtins.input",lambda _:next(answers))
    r=ev.review_prose(CASES["EV-DM-01"],["synthetic"],"BON")
    assert r["pass"] and r["normalized_pct"]==87.5
    answers=iter(["y","y","4","4","4","4","4"])
    assert not ev.review_prose(CASES["EV-DM-01"],["synthetic"],"BON")["pass"]
    answers=iter(["?"])
    assert ev.review_prose(CASES["EV-DM-01"],["synthetic"],"BON") is None


def test_repeatable_save_comparison_ignores_only_host_correlation(tmp_path):
    a,_=ev.run(root=tmp_path,identity=IDENTITY,case_ids=["EV-SAVE-01"],repetitions=1)
    b,_=ev.run(root=tmp_path,identity=IDENTITY,case_ids=["EV-SAVE-01"],repetitions=1,baseline=a)
    assert a["summary"]["eventual_pass"]==b["summary"]["eventual_pass"]==1
    x=a["trials"][0]["attempts"][0]["outbound_identity"]
    y=b["trials"][0]["attempts"][0]["outbound_identity"]
    assert x["input_sha256"]!=y["input_sha256"]
    assert x["comparison_input_sha256"]==y["comparison_input_sha256"]
    assert b["comparison"]["status"]=="REVIEW"


def test_synthetic_evidence_captures_before_extraction_and_excludes_other_payload(tmp_path,monkeypatch):
    from aidm.evaluation.review_evidence import SyntheticReviewEvidence
    from aidm.provider_audit import ProviderResponse
    evidence=SyntheticReviewEvidence(tmp_path/"private-review")
    policy=ev.ObservedPolicy(api_key="fixture-key",model="fixture-model",
        capture=lambda response:evidence.capture(case_id="EV-DM-01",trial=1,
                    correlation="eval-1",ordinal=1,response=response))
    raw=ProviderResponse({"status":"incomplete","id":"resp_fixture_1",
        "input":"DO-NOT-RECORD","output":[{"type":"reasoning","text":"PRIVATE-REASONING"},
            {"type":"message","content":[{"type":"output_text","text":"invalid proposal"},
                                          {"type":"refusal","refusal":"cannot comply"}]}]},
        "req_fixture_1",200)
    with pytest.raises(ValueError):
        policy._parse_response(raw,{},100)
    text=evidence.path.read_text(encoding="utf-8")
    row=json.loads(text)
    assert row["synthetic_output"]==[{"type":"output_text","text":"invalid proposal"},
                                    {"type":"refusal","text":"cannot comply"}]
    assert row["provider_request_id"]=="req_fixture_1" and row["ordinal"]==1
    assert evidence.count("eval-1")==evidence.total==1 and len(evidence.sha256())==64
    assert "DO-NOT-RECORD" not in text and "PRIVATE-REASONING" not in text
    assert not policy.answers
    with pytest.raises(FileExistsError):
        SyntheticReviewEvidence(tmp_path/"private-review")


def test_live_requires_review_sink_before_any_send(tmp_path):
    settings=load_config(environ={"AIDM_MODE":"development","AIDM_LIVE_LLM":"1",
        "AIDM_LLM_MODEL":"fixture","OPENAI_API_KEY":"fake"},required_secrets=("OPENAI_API_KEY",))
    a=ev.Admission(48,ceiling="1",input_rate="1",output_rate="1",overhead=100)
    with pytest.raises(ValueError,match="restricted synthetic review evidence"):
        ev.run(root=tmp_path,identity=IDENTITY,settings=settings,admission=a,rate_evidence="fixture")
    assert a.reserved==0
