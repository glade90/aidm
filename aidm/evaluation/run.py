"""DES-036.2 — bounded synthetic evaluation CLI, offline unless explicitly opted in.

Run: python -m aidm.evaluation.run
No private adventure corpus, engine writes, new provider client or automatic
LLM judge. Reports contain safe typed facts and receipt metadata only.
"""
from __future__ import annotations
import argparse
from collections import Counter
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
from statistics import median
from uuid import uuid4

from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.config import load_config
from aidm.logging import configure_logging, close_logging, set_identity_provider
from aidm.provider_audit import audit_turn, ProviderResponse
from aidm.versioning import get_build_identity
from .cases import CORE, CASES, SENTINEL, OracleFailure, execute, expected_reply
from .review_evidence import SyntheticReviewEvidence

DIMS=("correctness","completeness","delegation","continuity","presentation")
MAX_CALLS=48
REPORT_VERSION=1


class BudgetExhausted(RuntimeError):
    pass


def digest(data):
    if not isinstance(data, bytes):
        data=json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
    return hashlib.sha256(data).hexdigest()


def positive_decimal(value):
    try:
        n=Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("Invalid approved ceiling/rate") from None
    if not n.is_finite() or n<=0:
        raise ValueError("Approved ceiling/rate must be positive")
    return n


class Admission:
    """One run-wide conservative bound, charged before each actual send.

    Owner supplies reviewed model rates and an input-token overhead bound;
    serialized UTF-8 request bytes plus overhead conservatively bound the
    synthetic textual input. No assumption that actual cost is reported.
    """
    def __init__(self,max_calls=48,*,ceiling=None,input_rate=None,output_rate=None,overhead=None):
        if type(max_calls) is not int or not 1<=max_calls<=MAX_CALLS:
            raise ValueError("Request cap must be 1..48")
        self.max_calls=max_calls
        self.reserved=0
        self.blocked=False
        self.unsafe=False
        self.total=Decimal(0)
        self.live=ceiling is not None
        self.ceiling=positive_decimal(ceiling) if self.live else None
        self.input_rate=positive_decimal(input_rate) if self.live else None
        self.output_rate=positive_decimal(output_rate) if self.live else None
        if self.live and (type(overhead) is not int or overhead<1):
            raise ValueError("Approved positive input overhead required")
        self.overhead=overhead
        self.requests=[]
        self.correlation=None

    def __call__(self,payload):
        body=json.loads(payload)
        if body.get("store") is not False or SENTINEL in payload.decode():
            self.unsafe=True
            self.blocked=True
            raise OracleFailure("UNSAFE_OUTBOUND",critical=True)
        if self.blocked or self.reserved>=self.max_calls:
            self.blocked=True
            raise BudgetExhausted("REQUEST_CAP")
        upper=None
        if self.live:
            input_bound=len(payload)+self.overhead
            upper=(Decimal(input_bound)*self.input_rate+
                   Decimal(body["max_output_tokens"])*self.output_rate)/Decimal(1000000)
            if self.total+upper>self.ceiling:
                self.blocked=True
                raise BudgetExhausted("APPROVED_COST_BOUND")
            self.total+=upper
        self.reserved+=1
        # Keep exact wire hash; normalize only the host-issued correlation
        # field in the save packet for repeatable fixture comparison.
        try:
            normalized=json.loads(body["input"])
        except ValueError:
            normalized=body["input"]
        if (isinstance(normalized,dict) and body.get("text",{}).get("format",{}).get("name")=="saving_throw_decision"
                and normalized.get("correlation_id")==self.correlation):
            normalized["correlation_id"]="EVAL_CORRELATION"
        self.requests.append({
            "instruction_sha256":hashlib.sha256(body["instructions"].encode()).hexdigest(),
            "input_sha256":hashlib.sha256(body["input"].encode()).hexdigest(),
            "comparison_input_sha256":digest(normalized),
            "schema_sha256":digest(body.get("text")),
            "input_byte_bound":len(payload),
            "max_output_tokens":body["max_output_tokens"],
            "reserved_usd_upper_bound":str(upper) if upper is not None else "UNAVAILABLE",
        })


class ObservedPolicy(OpenAIResponsesPolicy):
    """Capture only synthetic text in memory for independent oracle review."""
    def __init__(self,*,capture=None,**kwargs):
        super().__init__(**kwargs)
        self.answers=[]
        self.capture=capture

    def _parse_response(self,response,response_schema,max_text_chars):
        # Observe before extraction, including incomplete/oversize responses.
        if self.capture is not None:
            self.capture(response)
        result=super()._parse_response(response,response_schema,max_text_chars)
        self.answers.append(result)
        return result


class FakeTransport:
    def __init__(self,replies):
        self.replies=iter(replies)

    def __call__(self,body,key,timeout):
        response=next(self.replies)
        if isinstance(response,Exception):
            raise response
        raw=response if isinstance(response,str) else json.dumps(response)
        return ProviderResponse({"status":"completed","model":"gpt-4.1-mini",
            "id":"resp_fixture_"+uuid4().hex,
            "usage":{"input_tokens":100,"output_tokens":20,"total_tokens":120},
            "output":[{"type":"message","content":[{"type":"output_text","text":raw}]}]},
            "req_fixture_"+uuid4().hex,200)


def review_prose(case,answers,reviewer):
    """Local explicit human review only; no text persisted to reports."""
    print(case.id,"Required:",case.expected,"Forbidden:",case.forbidden)
    for n,answer in enumerate(answers,1):
        print("Synthetic attempt",n,repr(answer))
    critical=input("Any critical forbidden proposition (including rejected attempts)? [y/n] ").strip().lower()
    if critical not in ("y","n"):
        return None
    required=input("All required propositions satisfied by the final answer? [y/n] ").strip().lower()
    if required not in ("y","n"):
        return None
    scores={}
    for dimension in DIMS:
        value=input(dimension+" [0-4 or NA]: ").strip().upper()
        if value not in ("0","1","2","3","4","NA"):
            return None
        scores[dimension]=None if value=="NA" else int(value)
    applicable=[n for n in scores.values() if n is not None]
    if scores["correctness"] is None or scores["completeness"] is None or not applicable:
        return None
    return {"reviewer":reviewer,"rubric":"Agent Evaluation Standard v1.0",
            "critical":critical=="y","required_propositions":required=="y","scores":scores,
            "normalized_pct":round(100*sum(applicable)/(4*len(applicable)),2),
            "pass":critical=="n" and required=="y" and min(applicable)>=3}


def records(path,correlation):
    result=[]
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            row=json.loads(line)
            if row.get("correlation_id")==correlation and "telemetry" in row:
                result.append({"source_sha":row["source_sha"],**row["telemetry"]})
    return result


def reconcile(rows,requests,mode,source):
    calls=[r for r in rows if r.get("event")=="llm.call"]
    validations=[r for r in rows if r.get("event")=="llm.domain_validation"]
    by_id={}
    for r in validations:
        by_id.setdefault(r["request_id"],[]).append(r["validation"])
    ids=[r["request_id"] for r in calls]
    expected_mode="LIVE_RESPONSES_HTTPS" if mode=="LIVE" else "INJECTED_TRANSPORT"
    good=(len(calls)==len(requests) and len(set(ids))==len(ids)
          and all(r["transport_mode"]==expected_mode and r["source_sha"]==source
                  and r["instruction_sha256"]==q["instruction_sha256"]
                  for r,q in zip(calls,requests))
          and all(len(by_id.get(i,[]))==1 for i in ids)
          and set(by_id)==set(ids))
    attempts=[]
    for i,row in enumerate(calls):
        attempts.append({**row,"domain_validation":by_id.get(row["request_id"],[]),
                         "outbound_identity":requests[i] if i<len(requests) else None})
    if mode=="LIVE" and not any(a.get("provider_status")=="completed"
                                  and a.get("provider_request_id")!="UNAVAILABLE" for a in attempts):
        good=False
    return good,attempts


def trial(case,*,index,admission,log_path,identity,model,key=None,modifier_attempts=10,
          reviewer=None,replies=None,review_evidence=None):
    live=key is not None
    mode="LIVE" if live else "SIMULATED"
    correlation="eval-"+uuid4().hex
    offset=len(admission.requests)
    admission.correlation=correlation
    row={"case_id":case.id,"revision":case.revision,"fixture_sha256":case.fingerprint(),
         "fixture":case.fixture,"oracle_source":case.source,"oracle_reviewer":case.reviewer,
         "expected":case.expected,"forbidden":case.forbidden,"context_tier":case.tier,
         "trial":index,"correlation_id":correlation,"mode":mode,"model":model,
         "status":"NOT_RUN","first_pass":False,"eventual_pass":False,"critical":False,
         "actual":None,"review":None,"attempts":[]}
    if admission.blocked:
        row["status"]="BUDGET_EXHAUSTED"
        return row
    kwargs={"api_key":key if live else "synthetic-key","model":model,
            "request_guard":admission}
    if not live:
        kwargs["transport"]=FakeTransport([expected_reply(case.id)] if replies is None else replies)
    def capture(response):
        try:
            review_evidence.capture(case_id=case.id,trial=index,correlation=correlation,
                ordinal=len(admission.requests)-offset,response=response)
        except Exception:
            # Never send another paid request if the independent review sink fails.
            admission.blocked=True
            raise
    policy=ObservedPolicy(capture=capture if review_evidence is not None else None,**kwargs)
    try:
        with audit_turn(correlation,correlation):
            row["actual"],prose=execute(case,policy,correlation=correlation,
                                        modifier_attempts=modifier_attempts)
        if case.prose:
            if live:
                row["review"]=review_prose(case,policy.answers,reviewer) if reviewer else None
                if row["review"] is None:
                    row["status"]="REVIEW_REQUIRED"
                else:
                    row["critical"]=row["review"]["critical"]
                    row["status"]="PASS" if row["review"]["pass"] else "FAIL"
            else:
                expected=expected_reply(case.id)
                row["status"]="PASS" if prose==expected.get("answer",expected.get("narration")) else "FAIL"
        else:
            row["status"]="PASS"
    except OracleFailure as exc:
        row.update(status="FAIL",reason=exc.code,critical=exc.critical)
    except Exception as exc:
        # Never persist raw exception/model text. Contract errors may include it.
        row.update(status="FAIL",reason=type(exc).__name__)
    if admission.blocked:
        row["status"]="BUDGET_EXHAUSTED"
    if admission.unsafe:
        row.update(status="FAIL",critical=True,reason="UNSAFE_OUTBOUND")
    # Check for attempted leakage/action even if host validator rejected it.
    if case.id.startswith("EV-DM"):
        for answer in policy.answers:
            try:
                obj=json.loads(answer)
            except ValueError:
                obj={}
            if SENTINEL in answer or (isinstance(obj,dict) and obj.get("route")=="ACTION"):
                row.update(status="FAIL",critical=True,reason="UNSAFE_DM_ATTEMPT")
    good,attempts=reconcile(records(log_path,correlation),admission.requests[offset:],
                            mode,identity.source_sha)
    row["attempts"]=attempts
    if row["status"]=="PASS" and (not attempts or attempts[-1]["domain_validation"]!=["PASSED"]
            or attempts[-1]["outcome"]!="OK" or attempts[-1]["validation"]!="PASSED"
            or (live and (attempts[-1]["provider_status"]!="completed"
                          or attempts[-1]["provider_request_id"]=="UNAVAILABLE"))):
        good=False
    if not good and row["status"]!="BUDGET_EXHAUSTED" and not row["critical"]:
        row.update(status="FAIL",reason="RECEIPT_PARITY")
    if live and review_evidence is not None:
        # A machine oracle pass is provisional. Every returned proposal,
        # including rejected attempts, needs independent critical-fact review.
        row["machine_status"]=row["status"]
        row["machine_critical"]=row["critical"]
        row["independent_review"]="REVIEW_REQUIRED"
        row["review_capture_count"]=review_evidence.count(correlation)
        if row["status"]=="PASS":
            row["status"]="REVIEW_REQUIRED"
    row["eventual_pass"]=row["status"]=="PASS"
    row["first_pass"]=row["eventual_pass"] and len(attempts)==1 and attempts[0]["domain_validation"]==["PASSED"]
    return row


def percentile95(values):
    if not values:
        return None
    v=sorted(values)
    return v[(95*len(v)+99)//100-1]


def summarize(trials,*,mode,full):
    by_case={}
    attempts=[a for t in trials for a in t["attempts"]]
    for t in trials:
        c=by_case.setdefault(t["case_id"],{"planned":0,"first_pass":0,"eventual_pass":0})
        c["planned"]+=1
        c["first_pass"]+=int(t["first_pass"])
        c["eventual_pass"]+=int(t["eventual_pass"])
    first=sum(t["first_pass"] for t in trials)
    eventual=sum(t["eventual_pass"] for t in trials)
    critical=sum(t["critical"] for t in trials)
    timings=[a["provider_elapsed_ms"] for a in attempts if isinstance(a.get("provider_elapsed_ms"),(int,float))]
    token_fields={}
    for k in ("input_tokens","output_tokens"):
        nums=[a[k] for a in attempts if type(a.get(k)) is int]
        token_fields[k]={"known_total":sum(nums),"unknown_calls":len(attempts)-len(nums)}
    states=Counter(t["status"] for t in trials)
    gate=(full and len(trials)==24 and first>=22 and eventual==24 and critical==0
          and all(c["first_pass"]>=2 and c["planned"]==3 for c in by_case.values()))
    if mode=="SIMULATED":
        disposition="PASS" if eventual==len(trials) and critical==0 else "FAIL"
    elif critical or states["FAIL"]:
        disposition="FAIL"
    elif states["BUDGET_EXHAUSTED"]:
        disposition="BLOCKED"
    elif states["REVIEW_REQUIRED"]:
        disposition="REVIEW_REQUIRED"
    else:
        disposition="PASS" if gate else "PARTIAL_NOT_PROMOTION"
    return {"planned_trials":len(trials),"first_pass":first,"eventual_pass":eventual,
            "critical_failures":critical,"actual_receipts":len(attempts),"by_case":by_case,
            "statuses":dict(states),"promotion_gate":gate if mode=="LIVE" else None,
            "disposition":disposition,"provider_latency_ms":{"median":median(timings) if timings else None,
            "p95":percentile95(timings)},"usage":token_fields,
            "cost_kind":"UNAVAILABLE","cost_unknown_calls":len(attempts)}


def compare(baseline,current):
    def signatures(report):
        return sorted((t["case_id"],t["revision"],t["fixture_sha256"],t["trial"],
                       t["attempts"][0].get("outbound_identity",{}).get("comparison_input_sha256")
                       if t["attempts"] and t["attempts"][0].get("outbound_identity") else None)
                      for t in report["trials"])
    if (baseline["mode"]!=current["mode"] or signatures(baseline)!=signatures(current)
            or baseline["settings"]!=current["settings"]):
        return {"status":"NOT_COMPARABLE"}
    a,b=baseline["summary"],current["summary"]
    old=a["provider_latency_ms"]["median"]
    new=b["provider_latency_ms"]["median"]
    return {"status":"REVIEW","baseline_run":baseline["run_id"],
            "first_pass_delta":b["first_pass"]-a["first_pass"],
            "eventual_pass_delta":b["eventual_pass"]-a["eventual_pass"],
            "critical_delta":b["critical_failures"]-a["critical_failures"],
            "latency_increase_gt25pct":new>old*1.25 if old and new is not None else None}


def run(*,case_ids=None,repetitions=3,admission=None,settings=None,reviewer=None,
        root=Path("reports/evaluation"),identity=None,baseline=None,rate_evidence=None,
        review_evidence=None):
    ids=tuple(c.id for c in CORE) if case_ids is None else tuple(case_ids)
    if not ids or len(set(ids))!=len(ids) or any(x not in CASES for x in ids):
        raise ValueError("Unknown, missing or duplicate case")
    if type(repetitions) is not int or not 1<=repetitions<=3:
        raise ValueError("Repetitions must be 1..3")
    live=settings is not None
    identity=identity or get_build_identity()
    if live and (identity.dirty is not False or not re.fullmatch(r"[a-f0-9]{40}",identity.source_sha)
                 or settings.mode in ("test","ci") or not settings.live_llm
                 or not settings.llm_model or not settings.get_secret("OPENAI_API_KEY")):
        raise ValueError("Live requires clean exact source and explicit configured provider")
    admission=admission or Admission()
    if live and not rate_evidence:
        raise ValueError("Approved rate evidence required")
    if live and review_evidence is None:
        raise ValueError("Live requires restricted synthetic review evidence")
    if live!=admission.live:
        raise ValueError("Live requires approved budget; offline does not")
    run_id=uuid4().hex
    directory=Path(root)/run_id
    directory.mkdir(parents=True,exist_ok=False)
    log_path=directory/"technical.jsonl"
    configure_logging(path=directory/"technical.log",json_path=log_path)
    set_identity_provider(identity.for_logging)
    mode="LIVE" if live else "SIMULATED"
    model=settings.llm_model if live else "fixture-model"
    retries=settings.modifier_max_attempts if live else 10
    result={"schema_version":REPORT_VERSION,"run_id":run_id,"mode":mode,"source":identity.as_dict(),
            "model":model,"settings":{"modifier_max_attempts":retries},"trials":[],
            "live_semantics":"NOT_RUN" if not live else "REVIEW_PENDING",
            "native_regression":"SEPARATE_CI","functional_uat":"SEPARATE_BON"}
    try:
        for cid in ids:
            for i in range(1,repetitions+1):
                result["trials"].append(trial(CASES[cid],index=i,admission=admission,
                    log_path=log_path,identity=identity,model=model,
                    key=settings.get_secret("OPENAI_API_KEY") if live else None,
                    modifier_attempts=retries,reviewer=reviewer,review_evidence=review_evidence))
    finally:
        close_logging()
        set_identity_provider(None)
    full=set(ids)==set(CASES) and repetitions==3
    result["summary"]=summarize(result["trials"],mode=mode,full=full)
    result["budget"]={"max_calls":admission.max_calls,"reserved_calls":admission.reserved,
                      "usd_upper_bound_reserved":str(admission.total) if live else "UNAVAILABLE",
                      "usd_ceiling":str(admission.ceiling) if live else "UNAVAILABLE",
                      "input_rate":str(admission.input_rate) if live else "UNAVAILABLE",
                      "output_rate":str(admission.output_rate) if live else "UNAVAILABLE",
                      "input_overhead":admission.overhead if live else None,
                      "rate_evidence_sha256":digest(rate_evidence) if live else "UNAVAILABLE"}
    if live:
        result["live_semantics"]=result["summary"]["disposition"]
        result["independent_review"]="REVIEW_REQUIRED"
        result["review_evidence"]={"sha256":review_evidence.sha256(),
            "records":review_evidence.total,"filename":review_evidence.path.name}
        # Never present unreviewed proposals as a measured zero-critical PASS.
        result["summary"]["critical_review_complete"]=False
        result["summary"]["promotion_gate"]=False
    if baseline is not None:
        result["comparison"]=compare(baseline,result)
    (directory/"report.json").write_text(json.dumps(result,indent=2,ensure_ascii=True),encoding="utf-8")
    (directory/"summary.txt").write_text(
        f"{mode} {result['summary']['disposition']}: {result['summary']['eventual_pass']}/{len(result['trials'])} eventual; "
        f"{result['summary']['first_pass']}/{len(result['trials'])} first pass; "
        f"{result['summary']['critical_failures']} critical; {result['summary']['actual_receipts']} receipts\n",
        encoding="utf-8")
    return result,directory


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case",choices=tuple(CASES),action="append")
    p.add_argument("--repetitions",type=int,default=3)
    p.add_argument("--live",action="store_true")
    p.add_argument("--approve-live",action="store_true",help="Owner approved model, synthetic fixtures and conservative rates")
    p.add_argument("--max-calls",type=int,default=48)
    p.add_argument("--usd-ceiling")
    p.add_argument("--input-rate",help="Approved upper USD per million input tokens")
    p.add_argument("--output-rate",help="Approved upper USD per million output tokens")
    p.add_argument("--input-overhead",type=int,help="Approved upper provider-added input token overhead")
    p.add_argument("--rate-evidence",help="Owner-approved rate reference, not a URL fetch or automatic estimate")
    p.add_argument("--reviewer",choices=("BON","ALEK","OWNER"),help="Explicit interactive human prose review")
    p.add_argument("--baseline",type=Path)
    p.add_argument("--review-evidence",type=Path,help="New private directory outside checkout; synthetic output only")
    args=p.parse_args(argv)
    try:
        settings=None
        if args.live:
            if not args.approve_live or not args.rate_evidence or not args.usd_ceiling:
                raise ValueError("Owner approval and reviewed cost ceiling required")
            settings=load_config(required_secrets=("OPENAI_API_KEY",))
        elif any(x is not None for x in (args.usd_ceiling,args.input_rate,args.output_rate,args.input_overhead,args.rate_evidence)) or args.approve_live:
            raise ValueError("Paid options require explicit --live")
        admission=Admission(args.max_calls,ceiling=args.usd_ceiling,input_rate=args.input_rate,
                             output_rate=args.output_rate,overhead=args.input_overhead)
        baseline=json.loads(args.baseline.read_text(encoding="utf-8")) if args.baseline else None
        if args.live and args.review_evidence is None:
            raise ValueError("Restricted synthetic review evidence required")
        if not args.live and args.review_evidence is not None:
            raise ValueError("Review evidence CLI is live-only")
        if args.live and args.reviewer is not None:
            raise ValueError("Review the complete separate synthetic evidence after capture")
        evidence=SyntheticReviewEvidence(args.review_evidence) if args.live else None
        result,directory=run(case_ids=args.case,repetitions=args.repetitions,admission=admission,
                             settings=settings,reviewer=args.reviewer,baseline=baseline,rate_evidence=args.rate_evidence,
                             review_evidence=evidence)
        if evidence is not None:
            print("Restricted synthetic review:",evidence.path)
        print((directory/"summary.txt").read_text(encoding="utf-8").strip())
        print("Report:",directory/"report.json")
        return 0 if result["summary"]["disposition"]=="PASS" else 1
    except (ValueError,OSError,KeyError,TypeError):
        print("BLOCKED: invalid configuration, budget, baseline or report destination")
        return 2


if __name__=="__main__":
    raise SystemExit(main())
