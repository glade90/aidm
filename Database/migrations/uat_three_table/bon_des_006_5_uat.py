"""BON independent DES-006.5 UAT. No developer test helpers or assertions imported.
Only explicit test-only verified effects, never published monster/spell mechanics.
Run from clean exact candidate. --offline runs 01-08; --live runs 09 only.
"""
import os, sys, json, subprocess, traceback
from pathlib import Path
from dataclasses import asdict, replace
SHA="29efd6a7051c4da6f3afba9e26e273a6fe26843d"
ROOT=Path.cwd().resolve()
def git(*a):return subprocess.check_output(["git",*a],cwd=ROOT,text=True).strip()
if not __debug__ or git("rev-parse","HEAD")!=SHA or git("status","--porcelain"):
    raise SystemExit("BLOCKED: exact clean candidate required")
sys.path.insert(0,str(ROOT))
from fastapi.testclient import TestClient
from braider import ContextItem, ModelTarget
from aidm.combat.condition_bridge import CombatConditionBridge, VerifiedConditionEffect, ConditionChangeProposal, BridgeError
from aidm.combat.condition_runtime import CombatConditionRuntime
from aidm.combat.conditions import ConditionStateService, ConditionEventAuthority, EncounterActorIndex, ConditionStatus, ConditionError
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.live_policy import OpenAIResponsesPolicy, _post_json
from aidm.combat.dice import FixedRollSource
from aidm.combat.session import CombatSessionService, ScriptedIntentPolicy
from aidm.config import load_config
from aidm.timekeeping.clock import (GameClock, ClockEventAuthority, ClockCommand, ClockRoundCompleted,
    ClockCombatSettled, ClockCombatClosedExceptional, ClockExplorationTurnCompleted, MENTZER_BASIC_1983)
from aidm.web import create_chat_app
from aidm.combat import condition_runtime
assert Path(condition_runtime.__file__).resolve().is_relative_to(ROOT)
def ck(ok,msg):
    if not ok:raise AssertionError(msg)
evidence=[]
def ev(name,**kw):
    data={"kind":name,**kw};evidence.append(data);print("EVIDENCE",json.dumps(data,default=str),flush=True)
def refused(fn,errors=(BridgeError,ConditionError)):
    try:fn()
    except errors as exc:return str(exc)
    raise AssertionError("Unsafe request accepted")
def newclock():
    a=ClockEventAuthority();return GameClock.create_clock("bon-campaign",MENTZER_BASIC_1983,a),a
class RuleFacts:
    def __init__(self):self.events={}
    def verified_condition_effect(self,eid):return self.events.get(eid)
def direct(hidden=False):
    d=canonical_three_vs_three().encounter
    members=tuple(replace(a,publicly_visible=False) if hidden and a.encounter_actor_id=="orc-03" else a for a in d.members)
    index=EncounterActorIndex(members);ca=ConditionEventAuthority();clock,auth=newclock()
    state=ConditionStateService(index,ca,clock_id=clock.clock_id);facts=RuleFacts()
    b=CombatConditionBridge(state,ca,index,clock,facts,visible_actor_ids=tuple(a.encounter_actor_id for a in members if a.publicly_visible or a.side_id==d.party.side.side_id))
    return b,state,clock,auth,facts
def fact(eid,actor,code,*,expiry=None,at=0,operation="APPLY",instance=None,verified=True,source="alho"):
    return VerifiedConditionEffect(eid,actor,code,operation,instance or "bon-instance-"+eid,"BON.synthetic.verified-rule","BON.synthetic.profile",source_actor_id=source,applied_at_game_seconds=at,expiry_at_game_seconds=expiry,rule_verified=verified)
def proposal(f,version=0,action=None):
    return ConditionChangeProposal(f.actor_id,f.condition_code,f.operation,f.event_id,version,action or "bon-action-"+f.event_id,"bon-correlation-"+f.event_id,f.source_rule_ref,"BON synthetic action")
def apply(b,facts,f,v=0):
    facts.events[f.event_id]=f
    p=proposal(f,v);r=b.submit(p)
    ev("verified_effect",fact=asdict(f),receipt=asdict(r.receipt),safe=r.player_safe_message)
    return p,r
def active(state,actor):return {x.code for x in state.get_active(actor).active}
def tick(c,a,n,enc="bon-direct"):
    eid=f"{enc}-round-{n}";env=ClockCommand(c.clock_id,"COMBAT",eid,eid,c.read_clock().version,c.profile.ref,eid)
    return c.complete_combat_round(ClockRoundCompleted(env,enc,n,a.completed_round(c.clock_id,eid,enc,n)))
def settle(c,a,enc="bon-direct"):
    eid=enc+"-settle";env=ClockCommand(c.clock_id,"COMBAT",eid,eid,c.read_clock().version,c.profile.ref,eid)
    return c.settle_combat(ClockCombatSettled(env,enc,a.closed_normal_combat(c.clock_id,eid,enc)))
def turn(c,a):
    eid="bon-expedition-turn";env=ClockCommand(c.clock_id,"EXPEDITION",eid,eid,c.read_clock().version,c.profile.ref,eid)
    return c.complete_exploration_turn(ClockExplorationTurnCompleted(env,"bon-expedition","turn-1",a.completed_turn(c.clock_id,eid,"bon-expedition","turn-1")))
class HitRules:
    """Separate independent rules oracle, only committed hits permit effects."""
    def __init__(self,plans,wrong=False):self.plans=plans;self.wrong=wrong;self.events=[];self.verified=[]
    def effect_for_hit(self,event,clock):
        ck(event.kind=="MELEE_RESOLVED" and event.details["hit"] is True,"uncommitted hit sent to rules")
        self.events.append(event)
        choice=self.plans.get((event.round_index,event.actor_id))
        if choice is None:return None
        code,deadline=choice
        target=event.details["target_id"]
        eid=f"{event.encounter_id}:event:{event.seq}"
        f=fact(eid,"sho-rembo" if self.wrong else target,code,expiry=deadline,at=clock.elapsed_game_seconds,source=event.actor_id,instance=eid+":instance")
        self.verified.append(f);ev("rule_event",fact=asdict(f),attack_seq=event.seq,attack=event.details)
        return f
class Offline:
    def __init__(self,mode="good"):self.mode=mode;self.calls=[]
    def invoke(self,*,model_target,instructions,input_text,approved_context):
        t=json.loads(input_text);ctx=json.loads(approved_context[ContextItem.TASK_CONTEXT]);self.calls.append(t["task"])
        if t["task"]=="INTENT":
            s=t["original_player_text"].lower()
            matches=[x for x in t["allowed_target_ids"] if x in s or "orc "+x.split("-")[-1].lstrip("0") in s]
            return json.dumps({"kind":"ATTACK_MELEE","target_id":matches[0]} if len(matches)==1 else {"kind":"HOLD","target_id":None})
        if t["task"]=="NARRATE":return json.dumps({"narration":"The verified exchange is complete."})
        ck(t["task"]=="CONDITION_PROPOSAL","unexpected specialist task")
        result=dict(ctx["player_visible_state"]["verified_candidate"])
        if self.mode=="invented":result["condition_code"]="IMAGINARY"
        if self.mode=="target":result["actor_id"]="nonexistent"
        if self.mode=="source":result["source_rule_ref"]="invented-rule"
        if self.mode=="duration":result["duration"]=99999
        return json.dumps(result)
class Logger:
    def start(self,*a,**k):pass
    def info(self,*a,**k):pass
    def error(self,*a,**k):pass
    def close(self,*a,**k):pass
def app_setup(faces,plans=None,*,mode="good",wrong=False,agent=None,weak=False):
    clock,auth=newclock();rules=HitRules(plans or {},wrong)
    offline=Offline(mode)
    policy=agent if agent is not None else CombatRoundAgent(runtime=offline,model_target=ModelTarget("test","BON-scripted"))
    runtimes=[];dice=FixedRollSource(faces)
    def factory(d,p):
        rt=CombatConditionRuntime(d,clock=clock,clock_authority=auth,rules=rules,proposal_policy=p)
        runtimes.append(rt);return rt
    definition=None
    if weak:
        d=canonical_three_vs_three().encounter;f=d.opposing_forces[0]
        definition=replace(d,opposing_forces=(replace(f,side=replace(f.side,members=tuple(replace(x,hp_current=1,hp_max=1) for x in f.side.members))),))
    svc=CombatSessionService(roll_source_factory=lambda:dice,intent_policy=policy,condition_runtime_factory=factory,prototype_encounter=definition)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"},dotenv_path="/unavailable/.env"),logger=Logger(),combat_session_handler=svc)
    return app,svc,runtimes,clock,auth,dice,rules,offline
def post(client,p):
    r=client.post("/api/turn",json=p);ck(r.status_code==200,"HTTP "+str(r.status_code));return r.json()
def start(c):return post(c,{"session_id":"bon","correlation_id":"bon-start","combat":{"kind":"START"}})["combat"]
def action(c,v,text,aid):
    d=v["next_decision"];ck(d is not None,"no pending human decision")
    r=post(c,{"message":text,"session_id":"bon","correlation_id":"corr-"+aid,"combat":{"kind":"ACTION","encounter_id":v["encounter_id"],"actor_id":d["actor_id"],"decision_token":d["decision_token"],"expected_encounter_version":v["state_version"],"client_action_id":aid,"log_since_sequence":v["log_next_cursor"]}})
    ev("public_response",status=r.get("status"),message=r.get("message"),combat=r.get("combat"));return r
def viewlog(c,v):return post(c,{"session_id":"bon","combat":{"kind":"VIEW_LOG","encounter_id":v["encounter_id"],"log_since_sequence":0}})
def journal(svc):
    engine=svc._sessions["bon"].engine;return engine,engine.journal()
def audit(svc,clock,rt):
    eng,j=journal(svc)
    ev("private_receipts",clock=[asdict(x) for x in clock.snapshot().receipts],state=asdict(rt.conditions.snapshot()),hp=eng.snapshot()["hp"],
       events=[{"seq":x.seq,"kind":x.kind,"details":x.details} for x in j if x.kind in ("CONDITION_TRANSITION_COMMITTED","CONDITION_EXPIRY_COMMITTED","GAMECLOCK_ADVANCED","TERMINAL_ROUND_ACCOUNTED","CONDITION_INTEGRATION_BLOCKED","SIMULTANEOUS_EXCHANGE_COMMITTED")])
def safe(reply):
    s=json.dumps(reply)
    for secret in ("BON.synthetic.verified-rule","BON.synthetic.profile","private_original_player_text","private_source_rule_ref","expiry_at_game_seconds"):
        ck(secret not in s,"private field leaked "+secret)
# R1: Orc1 asleep, skipped; Orc2 hits Evro, Orc3 misses. R2: all 3 awake.
FACES=(6,2,20,1,1,20,1,1,6,2,1,1,1,1,6,2)
PLANS={(1,"alho"):("ASLEEP",10),(1,"orc-02"):("POISONED",20)}
def integrated(agent=None):
    app,svc,rts,c,a,dice,rules,offline=app_setup(FACES,PLANS,agent=agent)
    with TestClient(app) as client:
        v=start(client);r=action(client,v,"I strike Orc 1","bon-hit")
        ck(r["status"]=="NEEDS_PLAYER_INPUT","first verified hit blocked")
        rt=rts[0];engine,j=journal(svc)
        ck(active(rt.conditions,"orc-01")=={"ASLEEP"} and not active(rt.conditions,"evro"),"wrong monster application")
        ck(engine.snapshot()["hp"]["orc-01"]==5 and dice.cursor==5 and c.read_clock().elapsed_game_seconds==0,"condition changed dice/HP/time")
        ck("Orc 1 gains ASLEEP status" in r["message"],"missing safe monster narration");safe(r)
        r2=action(client,r["combat"],"HOLD","bon-r1")
        ck(r2["combat"]["current_round"]==2 and c.read_clock().elapsed_game_seconds==10,"round-one clock")
        audit(svc,c,rt)
        ck(not active(rt.conditions,"orc-01") and active(rt.conditions,"evro")=={"POISONED"},"wrong independent PC/monster transition")
        ck(engine.snapshot()["hp"]["evro"]==7 and dice.cursor==10,"unexpected PC HP or round-one dice cursor")
        ck({(f.source_actor_id,f.actor_id,f.condition_code) for f in rules.verified}=={("alho","orc-01","ASLEEP"),("orc-02","evro","POISONED")},"wrong verified actor identity")
        ck(any(x["actor_id"]=="evro" and x["conditions"]==["POISONED"] for x in r2["combat"]["party_status"]),"PC status not in browser contract")
        ck("ASLEEP status is removed" in r2["message"],"missing safe expiry");safe(r2)
        before=(c.snapshot(),rt.conditions.snapshot(),dice.cursor)
        safe(viewlog(client,r2["combat"]))
        ck(before==(c.snapshot(),rt.conditions.snapshot(),dice.cursor),"log mutated state")
        r3=action(client,r2["combat"],"HOLD","bon-r2a")
        r4=action(client,r3["combat"],"HOLD","bon-r2b");safe(r4)
        ck(c.read_clock().elapsed_game_seconds==20 and not active(rt.conditions,"evro") and dice.cursor==len(FACES),"second deadline or unexpected dice count")
        engine,j=journal(svc)
        changes=[x for x in j if x.kind=="CONDITION_TRANSITION_COMMITTED"]
        expires=[x for x in j if x.kind=="CONDITION_EXPIRY_COMMITTED"]
        ck(len(changes)==2 and len(expires)==2 and len(rules.verified)==2,"incorrect transition/expiry count")
        ck({x.details["source_event_id"] for x in changes}=={f.event_id for f in rules.verified},"verified event mismatch")
        audit(svc,c,rt)
    return "Actual HTTP combat: Orc ASLEEP from verified Alho hit, Evro POISONED from verified enemy hit; 10/20s expiry, safe browser status, exact 2 transition and 2 expiry receipts; no invented HP or time."
shared_integration=None
def u01():
    global shared_integration
    try:
        observed=integrated()
        shared_integration=("Pass",observed,list(evidence))
        return observed
    except Exception as exc:
        shared_integration=("Fail" if isinstance(exc,AssertionError) else "Blocked",str(exc),list(evidence))
        raise
def u02():
    # Both cases share the same already executed HTTP battle, not another run.
    ck(shared_integration is not None,"shared integrated case unavailable")
    status,observed,proof=shared_integration
    evidence.extend(proof)
    if status=="Fail":raise AssertionError("Shared U01/U02 battle: "+observed)
    if status=="Blocked":raise RuntimeError("Shared U01/U02 battle: "+observed)
    return observed

def u03():
    b,s,c,a,facts=direct()
    x=fact("valid","alho","POISONED",source="orc-01");facts.events[x.event_id]=x;p=proposal(x)
    before=s.snapshot()
    for bad in (replace(p,cause_event_id="fake"),replace(p,actor_id="orc-01"),replace(p,condition_code="IMAGINARY"),replace(p,source_rule_ref="fake"),replace(p,operation="REMOVE")):
        ev("rejection",reason=refused(lambda:b.submit(bad)))
        ck(s.snapshot()==before,"unverified proposal mutated state")
    for mode,wrong in (("invented",False),("target",False),("source",False),("duration",False),("good",True)):
        app,svc,rts,c,a,dice,rules,_=app_setup((6,2,20,1),{(1,"alho"):("ASLEEP",10)},mode=mode,wrong=wrong)
        with TestClient(app) as client:
            r=action(client,start(client),"Orc 1","bad-"+mode)
            eng,j=journal(svc);rt=rts[0]
            ck(r["status"]=="NEEDS_RULING" and r["combat"]["next_decision"] is None,"invalid proposal did not pause")
            ck(not any(rt.conditions.get_active(x.encounter_actor_id).active for x in eng.definition.members),"invalid status applied")
            ck(eng.snapshot()["hp"]["orc-01"]==5 and dice.cursor==4 and c.read_clock().version==0,"committed hit rolled back or extra time/dice")
            ck(any(e.kind=="CONDITION_INTEGRATION_BLOCKED" for e in j),"missing blocked event");safe(r)
            audit(svc,c,rt)
    app,svc,rts,c,a,dice,rules,offline=app_setup((6,2,1,1),{(1,"alho"):("ASLEEP",10)})
    with TestClient(app) as client:
        r=action(client,start(client),"Orc 1","miss")
        ck(not rules.events and "CONDITION_PROPOSAL" not in offline.calls and not active(rts[0].conditions,"orc-01"),"miss produced condition")
    return "Forged event, wrong code/target/source/operation, unauthorised duration and wrong independently supplied target rejected; real committed hit preserved; miss cannot issue condition."
def two():
    b,s,c,a,facts=direct()
    p,r=apply(b,facts,fact("first","alho","POISONED",expiry=10,source="orc-01"))
    q,t=apply(b,facts,fact("second","alho","NAUSEATED",expiry=20,source="orc-02"),1)
    ck(active(s,"alho")=={"POISONED","NAUSEATED"} and r.receipt.instance_id!=t.receipt.instance_id,"two conditions collapsed")
    ck({x.expiry_at_game_seconds for x in s.get_active("alho").active}=={10,20},"wrong deadlines")
    return b,s,c,a,facts,p,q
def u04():
    two();return "One actor, distinct verified instances, independent provenance and 10/20s deadlines."
def u05():
    b,s,c,a,facts,p,q=two();receipt=tick(c,a,1);out=b.on_clock_advance(receipt)
    ck(len(out.receipts)==1 and active(s,"alho")=={"NAUSEATED"},"first deadline")
    before=s.snapshot();ck(b.on_clock_advance(receipt)==out and s.snapshot()==before,"duplicate expiry")
    ev("expiry",clock=asdict(receipt),receipts=[asdict(x) for x in out.receipts])
    return "Authentic 10s receipt expires first same-actor status exactly once; second remains. Actual HTTP round expiry separately verified U01/02."
def terminal(tied=False,weak=True):
    faces=(6,6,20,1,20,1,20,1,1,1,1) if tied else ((6,2,20,1,20,1,20,1) if weak else (6,2,12,5,1,1,6,2,17,4,12,3))
    plans={(1,"alho"):("ASLEEP",10),(1,"evro"):("NAUSEATED",100)} if weak else {(1,"evro"):("ASLEEP",20),(2,"alho"):("POISONED",700)}
    app,svc,rts,c,a,dice,rules,_=app_setup(faces,plans,weak=weak)
    with TestClient(app) as client:
        first=start(client)
        r=action(client,first,("Orc 2" if tied else "Orc 1") if weak else "HOLD","terminal-a")
        if tied:
            ck(not rules.verified and not active(rts[0].conditions,"orc-02"),"condition committed before tied batch")
        if weak:done=action(client,r["combat"],"Orc 3","terminal-b")
        else:
            r2=action(client,r["combat"],"HOLD","terminal-b")
            ck(c.read_clock().elapsed_game_seconds==10,"normal round time")
            done=action(client,r2["combat"],"Orc 2","terminal-c")
        ck(done["status"]=="COMPLETED","terminal combat did not finish")
        rt=rts[0];eng,j=journal(svc)
        expected=[10,590] if weak else [10,10,580]
        ck([x.delta_seconds for x in c.snapshot().receipts]==expected and c.read_clock().elapsed_game_seconds==600,"terminal elapsed mismatch")
        accounts=[x for x in j if x.kind=="TERMINAL_ROUND_ACCOUNTED"];completed=[x for x in j if x.kind=="ROUND_COMPLETED"]
        ck(len(accounts)==1 and accounts[0].details["house_rule_ref"]=="HR-004-v1.0" and accounts[0].details["time_only"] is True,"terminal rule provenance")
        ck(len(completed)==(0 if weak else 1),"fabricated completed round")
        if tied:
            batch=next(x.seq for x in j if x.kind=="SIMULTANEOUS_EXCHANGE_COMMITTED")
            ck(batch<accounts[0].seq and all(x.seq>batch for x in j if x.kind=="CONDITION_TRANSITION_COMMITTED"),"premature batch accounting")
        ck(dice.cursor==len(faces) and eng.outcome=="PARTY_VICTORY","combat regression")
        if weak:ck(len([x for x in j if x.kind=="CONDITION_EXPIRY_COMMITTED"])==2,"10/100s round and recovery expiry")
        else:ck(not active(rt.conditions,"orc-01") and active(rt.conditions,"orc-02")=={"POISONED"},"terminal deadline/expedition persistent effect")
        before=(c.snapshot(),rt.conditions.snapshot(),dice.cursor)
        safe(viewlog(client,done["combat"]))
        ck(rt.after_clock_event(accounts[0])==(None,None),"terminal accounting replay")
        end=next(x for x in j if x.kind=="ENCOUNTER_TERMINAL")
        ck(rt.after_clock_event(end)==(None,None) and before==(c.snapshot(),rt.conditions.snapshot(),dice.cursor),"settlement replay mutated")
        audit(svc,c,rt)
        if not weak:
            rec=turn(c,a);catchup=rt.bridge.reconcile_clock()
            ck(c.read_clock().elapsed_game_seconds==1200 and rec.clock_id==rt.conditions.clock_id and len(catchup)==1 and len(catchup[0].receipts)==1 and not active(rt.conditions,"orc-02"),"same-clock expedition expiry")
            ck(rt.bridge.reconcile_clock()==(),"duplicate handoff expiry")
            ev("expedition_handoff",clock=asdict(rec),expiry=[asdict(x) for x in catchup[0].receipts])
def u06():
    b,s,c,a,_,_,_=two();b.on_clock_advance(tick(c,a,1))
    b.on_clock_advance(settle(c,a));ck(c.read_clock().elapsed_game_seconds==600 and not active(s,"alho"),"second deadline during settlement")
    terminal();terminal(weak=False)
    c,a=newclock()
    for n in range(1,62):tick(c,a,n,"long")
    r=settle(c,a,"long");ck(r.delta_seconds==0 and c.read_clock().elapsed_game_seconds==610,"61-round arithmetic")
    ev("long_clock_boundary",rounds=len(c.snapshot().encounters[0].round_ids),settlement=asdict(r))
    for why in ("PURSUIT","INTERRUPTED","ABORTED"):
        c,a=newclock();tick(c,a,1,"exceptional");eid="exceptional-"+why
        env=ClockCommand(c.clock_id,"COMBAT",eid,eid,c.read_clock().version,c.profile.ref,eid)
        r=c.close_exceptional_combat(ClockCombatClosedExceptional(env,"exceptional",why,a.closed_exceptional_combat(c.clock_id,eid,"exceptional",why)))
        ck(r.delta_seconds==0 and c.read_clock().elapsed_game_seconds==10,"exceptional closure changed")
        ev("exceptional_close",reason=why,receipt=asdict(r))
    return "Second same-actor deadline expires in recovery; actual R1 10+590 and R2 10+10+580; shared expedition 1200s crosses 700 deadline; 61-round clock 610+0; exceptional closures unchanged."
def u07():
    b,s,c,a,facts=direct()
    p,r=apply(b,facts,fact("indef","alho","ASLEEP",source="orc-01"))
    b.on_clock_advance(tick(c,a,1));b.on_clock_advance(settle(c,a));b.reconcile_clock()
    ck(active(s,"alho")=={"ASLEEP"},"invented expiry")
    f=fact("remove","alho","ASLEEP",operation="REMOVE",instance=r.receipt.instance_id,at=600)
    before=s.snapshot();refused(lambda:b.submit(proposal(f,1)));ck(s.snapshot()==before,"unauthorised removal")
    q,t=apply(b,facts,f,1);ck(t.receipt.status is ConditionStatus.REMOVED and not active(s,"alho"),"verified removal")
    before=s.snapshot();ck(b.submit(q).receipt is t.receipt and before==s.snapshot(),"duplicate removal")
    return "Indefinite through 600s; unverified removal rejected; authoritative REMOVE and exact replay succeed once."
def u08():
    b,s,c,a,facts,p,q=two()
    original=s.read_action_receipt(p.action_id);rec=tick(c,a,1);out=b.on_clock_advance(rec);before=s.snapshot()
    ck(b.submit(p).receipt is original and s.snapshot()==before,"old action replay")
    for bad in (replace(p,action_id="duplicate",expected_actor_version=3),replace(p,correlation_id="tampered")):
        refused(lambda:b.submit(bad));ck(s.snapshot()==before,"replay mutated")
    other=fact("stale","alho","ASLEEP",at=10);facts.events[other.event_id]=other
    refused(lambda:b.submit(proposal(other,0)));ck(s.snapshot()==before,"stale version mutated")
    for bad in (replace(rec),replace(rec,elapsed_after=999),replace(rec,clock_id="wrong-clock"),None):
        refused(lambda:b.on_clock_advance(bad));ck(s.snapshot()==before,"fake clock mutated")
    ck(b.on_clock_advance(rec)==out and s.snapshot()==before,"exact receipt replay")
    h,hs,hc,ha,hf=direct(hidden=True);_,r=apply(h,hf,fact("secret","orc-03","ASLEEP"))
    ck(active(hs,"orc-03")=={"ASLEEP"} and r.player_safe_message is None and r.player_safe_codes==() and hs.get_player_safe("orc-03",visible_actor_ids=("alho",))==(),"hidden status leak")
    terminal(tied=True)
    return "Exact action/clock replay, stale/duplicate/conflicting/forged inputs rejected; hidden status suppressed; tied exchange commits before status and terminal accounting."
def u09():
    model=os.environ.get("AIDM_LLM_MODEL");key=os.environ.get("OPENAI_API_KEY")
    if not model or not key:raise RuntimeError("BLOCKED: configured model ID and credential required")
    calls=[]
    def transport(body,secret,timeout):
        request=json.loads(body);inp=json.loads(request["input"]);task=inp["task"]["task"]
        try:r=_post_json(body,secret,timeout)
        except Exception as exc:
            ev("provider_failure",task=task,error_type=type(exc).__name__);raise
        texts=[p["text"] for i in r.get("output",[]) if i.get("type")=="message" for p in i.get("content",[]) if p.get("type")=="output_text"]
        record={"task":task,"id":r.get("id"),"model":r.get("model"),"status":r.get("status"),"usage":r.get("usage"),"trusted_input":inp,"response":texts}
        calls.append(record);ev("provider_receipt",**record);return r
    agent=CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(api_key=key,model=model,timeout_seconds=30,transport=transport))
    result=integrated(agent)
    cond=[x for x in calls if x["task"]=="CONDITION_PROPOSAL"]
    ck(len(cond)==2 and all(x["id"] and x["model"] and x["status"]=="completed" for x in cond),"missing genuine condition model receipts")
    for x in cond:
        expected=json.loads(x["trusted_input"]["trusted_context"])["player_visible_state"]["verified_candidate"]
        ck(json.loads("\n".join(x["response"]))==expected,"provider did not return exact verified candidate")
    ev("live_summary",configured_model=model,requests=len(calls),condition_proposals=len(cond))
    return result+" Two completed genuine provider condition proposals; exact candidate matches; all application/expiry authority remained Python."
mode="live" if "--live" in sys.argv else "offline"
tests=[("09",u09)] if mode=="live" else ([("01",u01),("02",u02)] if "--retest" in sys.argv else [(f"{i:02d}",fn) for i,fn in enumerate((u01,u02,u03,u04,u05,u06,u07,u08),1)])
print("SOURCE",SHA,"CLEAN",mode,flush=True)
results={}
for n,fn in tests:
    evidence.clear()
    try:results[n]={"result":"Pass","observed":fn()}
    except AssertionError as exc:
        traceback.print_exc();results[n]={"result":"Fail","observed":str(exc)}
    except Exception as exc:
        traceback.print_exc();results[n]={"result":"Blocked","observed":type(exc).__name__+": "+str(exc)}
    results[n]["evidence"]=list(evidence)
    print("BON-UAT-"+n,json.dumps(results[n],default=str),flush=True)
print("BON_RECEIPT",json.dumps({"source_sha":SHA,"mode":mode,"results":results},default=str),flush=True)
sys.exit(0 if all(x["result"]=="Pass" for x in results.values()) else 1)
