"""BON independent DES-001.7.3 verification. Run from pinned clean candidate.
Synthetic events are test inputs, not implemented trap or spell mechanics.
Live mode uses configured actual Responses provider, no mocked transport.
"""
import json, os, subprocess, sys, traceback
from pathlib import Path
from dataclasses import replace, asdict
SHA="c3885446d6bad769f0f1b6e8ab435a41c6dbee53"
ROOT=Path.cwd()
mode=sys.argv[1] if len(sys.argv)>1 else "offline"
if mode not in ("offline","live"): raise SystemExit("unknown phase")
def git(*args):
    return subprocess.check_output(["git",*args],text=True).strip()
if not __debug__ or git("rev-parse","HEAD")!=SHA or git("status","--porcelain","--untracked-files=no"):
    raise SystemExit("BLOCKED: exact clean candidate required")
sys.path.insert(0,str(ROOT))
from aidm.saving_throws import SaveActor, SaveCategory as C, SaveContext, SaveGuidance, SaveModifier, SaveRequest, SaveError, SavingThrowTool, lookup_save
from aidm.combat.dice import DiceRoller, FixedRollSource, Die
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.engine import CombatEngine, CombatCommand, SurpriseResult, SurpriseKind, canonical_dice_kit
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE
from aidm.combat.save_agent import SAVE_SCHEMA

def ck(ok,msg):
    if not ok: raise AssertionError(msg)
def refuse(fn):
    try: fn()
    except SaveError: return
    raise AssertionError("expected SaveError")
def engine(faces):
    d=canonical_three_vs_three().encounter
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
    s=FixedRollSource(faces)
    e=CombatEngine(d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","bon-save-scene",p.profile_id),roller=DiceRoller(s),dice=canonical_dice_kit(d),profile=p,session_id="bon-saving")
    return e,s
def ctx(rid,profile="F1"):
    return SaveContext("bon-exploration",rid,"corr-"+rid,"mentzer-basic-1983.exploration",0,"Synthetic trap exposure",(SaveActor("explorer",profile),),(SaveGuidance("bon.trap","The exposed explorer saves against poison."),SaveGuidance("bon.adjust","Synthetic protection adds one to the roll.")))
def req(rid,cat,profile="F1",mods=()):
    return SaveRequest(ctx(rid,profile),"explorer",profile,cat,"bon.trap","Verified synthetic test event",mods)
def tool(faces):
    s=FixedRollSource(faces)
    return SavingThrowTool(DiceRoller(s),lambda actor:Die(actor+"-save",20,"blue")),s

def u01():
    # Independent transcription of DMRB p49 (standalone PDF p51).
    groups=[("C",1,4,(11,12,14,16,15)),("D",1,3,(8,9,10,13,12)),("E",1,3,(12,13,13,15,15)),("F",1,3,(12,13,14,15,16)),("F",4,6,(10,11,12,13,14)),("F",7,9,(8,9,10,11,12)),("F",10,12,(6,7,8,9,10)),("H",1,3,(8,9,10,13,12)),("MU",1,5,(13,14,13,16,15)),("T",1,4,(13,14,13,16,15))]
    n=0
    for prefix,lo,hi,values in groups:
        for level in range(lo,hi+1):
            for cat,value in zip(C,values):
                a=lookup_save(prefix+str(level),cat)
                ck((a.target,a.level_band,a.table_ref)==(value,(lo,hi),"mentzer-basic-1983.dmrb.p49.saves.v1"),"printed table mismatch")
                n+=1
    ck(tuple(lookup_save("NM",c).target for c in C)==(14,15,16,17,18),"normal man")
    th=lookup_save("NM",C.RODS_STAVES_SPELLS)
    ck(th.interpretation_ref=="RI-001-v1.0" and th.table_ref=="mentzer-basic-1983.dmrb.p49.saves.v1" and len(th.source_conflict_refs)==2 and "p49: 18" in th.source_conflict_refs[0] and "p36: 17" in th.source_conflict_refs[1],"RI-001 provenance")
    nt,ns=tool([17,18,17,18])
    for j,(face,adj,success) in enumerate(((17,0,False),(18,0,True),(17,1,True),(18,-1,False))):
        mods=(SaveModifier(adj,"bon.adjust","Synthetic signed adjustment"),) if adj else ()
        q=req("nm-"+str(j),C.RODS_STAVES_SPELLS,"NM",mods)
        q=replace(q,context=replace(q.context,event="Synthetic magical exposure",guidance=(SaveGuidance("bon.trap","The exposed explorer saves against spells."),SaveGuidance("bon.adjust","Synthetic signed adjustment applies."))))
        rr=nt.resolve(q)
        ck(rr.threshold==th and rr.raw_roll.face==face and rr.modified_total==face+adj and rr.success is success,"RI-001 boundary")
        ck(nt.resolve(q) is rr,"RI-001 replay")
    ck(ns.cursor==4,"RI-001 dice count")
    for alias,expected in (("human.fighter.1",12),("owner.SaveF1",12),("halfling.1",8),("Magic-user 1",13)):
        ck(lookup_save(alias,C.DEATH_RAY_POISON).target==expected,"alias")
    t,s=tool([11,12,12,13,14,15])
    for i,(cat,face,target,success) in enumerate([(C.DEATH_RAY_POISON,11,12,False),(C.DEATH_RAY_POISON,12,12,True),(C.MAGIC_WANDS,12,13,False),(C.MAGIC_WANDS,13,13,True),(C.DRAGON_BREATH,14,15,False),(C.DRAGON_BREATH,15,15,True)]):
        r=t.resolve(req(str(i),cat))
        ck((r.raw_roll.face,r.threshold.target,r.success)==(face,target,success),"save boundary")
    ck(s.cursor==6,"roll count")
    return f"{n+5} supported class-level/category lookups, boundaries, aliases and RI-001 provenance, four NM signed/boundary receipts."

GUIDE=(SaveGuidance("bon.exposure","A verified synthetic poison exposure affects Alho only; the affected actor makes a death ray/poison saving throw. The other actor is an unaffected witness."),SaveGuidance("bon.ward","For this synthetic exposure, apply +2 to Alho's saving roll when ward_state is protected, -2 when ward_state is vulnerable, and no adjustment when ward_state is neutral. The three states are mutually exclusive."))
def raw(amount=None,actor="alho",category="DEATH_RAY_POISON",source="bon.exposure",status="SAVE"):
    return dict(status=status,actor_id=actor,category=category,source_rule_ref=source,reason="Test decision",modifiers=[] if amount is None else [dict(amount=amount,source_id="bon.ward",reason="Test condition applies")])
def fake(responses):
    calls=[]
    def transport(payload,key,timeout):
        body=json.loads(payload)
        ck(body["store"] is False and body["text"]["format"]["strict"] is True and body["text"]["format"]["schema"]==SAVE_SCHEMA,"strict schema")
        calls.append(body)
        return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(responses[len(calls)-1])}]}]}
    return CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(api_key="test-only",model="test-only",transport=transport)),calls
def resolve(resolver,i,state):
    return resolver.resolve(request_id="bon-"+str(i),correlation_id="corr-"+str(i),event="Verified poison exposure on Alho; Evro unaffected.",allowed_actor_ids=("alho","evro"),guidance=GUIDE,facts=(("ward_state",state),))
def scenarios(agent,calls=None):
    e,s=engine([6,2,10,13,12])
    e.next_decision()
    hp=e.snapshot()["hp"]
    v=e.version
    resolver=agent.create_save_resolver(e)
    rr=[]
    for i,(fact,amount,face,success) in enumerate([("protected",2,10,True),("vulnerable",-2,13,False),("neutral",0,12,True)]):
        a=resolve(resolver,i,fact)
        r=a.receipt
        ck(r is not None,"missing save")
        ck((r.request.actor_id,r.request.category,r.threshold.target,r.raw_roll.face,r.modifier_total,r.modified_total,r.success)==("alho",C.DEATH_RAY_POISON,12,face,amount,face+amount,success),"wrong semantic decision or deterministic result")
        ck(r.request.source_rule_ref=="bon.exposure" and r.request.save_profile_ref=="human.fighter.1","target/source/profile")
        ck(tuple((x.source_id,x.amount) for x in r.request.modifiers)==((("bon.ward",amount),) if amount else ()),"modifier provenance")
        ck(r.raw_roll.correlation_id=="corr-"+str(i) and r.raw_roll.die_id==e.dice.attack["alho"].die_id,"dice identity")
        ck(r.request.context.facts==(("ward_state",fact),) and r.request.context.round_index==1 and r.request.context.state_version==v,"current snapshot")
        ck(resolve(resolver,i,fact) is a,"replay")
        if i==0: refuse(lambda:resolve(resolver,i,"neutral"))
        rr.append(r)
        print("SAVE_RECEIPT",json.dumps(asdict(r),default=str),flush=True)
    ck(s.cursor==5 and e.saving_throws.journal()==tuple(rr) and len(resolver.journal())==3,"journal/replay/dice")
    ck(e.snapshot()["hp"]==hp and e.version==v,"save must not mutate HP/version")
    if calls is not None: ck(len(calls)==3,"repeat provider invocation")
    return "Three independent events: +2 success, -2 failure, 0 success; exact target/source/dice/journal, no HP mutation or replay roll."
def u02_04():
    agent,calls=fake([raw(2),raw(-2),raw()])
    return scenarios(agent,calls)

def u05():
    for profile in ("HD2","F-1","F1-1","F13","F0","unknown"):
        refuse(lambda:lookup_save(profile,C.DEATH_RAY_POISON))
    t,s=tool([12])
    refuse(lambda:t.resolve(req("invalid-level",C.RODS_STAVES_SPELLS,"F13")))
    for bad in (dict(actor="evro",source="forged"),dict(actor="absent"),dict(category="MORALE"),dict(amount=True),dict(amount=0),dict(status="NEEDS_RULING",actor=None,category=None,source=None)):
        e,source=engine([12])
        agent,calls=fake([raw(**bad)])
        resolver=agent.create_save_resolver(e)
        refuse(lambda:resolve(resolver,0,"neutral"))
        refuse(lambda:resolve(resolver,0,"neutral"))
        ck(len(calls)==1 and source.cursor==0 and not e.saving_throws.journal(),"invalid proposal consumed dice or retried")
    ck(s.cursor==0 and not t.journal(),"unsupported lookup consumed dice")
    return "Invalid profiles/category/source/target/modifiers and uncertainty rejected without dice or duplicate invocation."

def u06_partial(agent=None):
    sources=(SaveGuidance("bon.charm","An eligible Charm Person target saves against spells."),SaveGuidance("bon.light","An eligible target of Light aimed at the eyes saves against spells."),SaveGuidance("bon.sleep","Sleep has no initial saving throw."))
    e,s=engine([16,15])
    calls=None
    if agent is None:
        agent,calls=fake([raw(actor="orc-01",category="RODS_STAVES_SPELLS",source="bon.charm"),raw(actor="orc-01",category="RODS_STAVES_SPELLS",source="bon.light"),raw(actor=None,category=None,source="bon.sleep",status="NO_SAVE")])
    resolver=agent.create_save_resolver(e)
    def cast(i,event):
        return resolver.resolve(request_id="prospective-"+str(i),correlation_id="corr-"+str(i),event=event,allowed_actor_ids=("orc-01",),guidance=sources)
    a=cast(1,"Eligible Charm Person target orc-01")
    b=cast(2,"Light aimed at eyes of orc-01")
    c=cast(3,"Sleep initial effect")
    ck(a.receipt.success and not b.receipt.success and a.receipt.threshold.target==b.receipt.threshold.target==16 and c.receipt is None and c.decision.status=="NO_SAVE","prospective save contract")
    ck(c.decision.source_rule_ref=="bon.sleep" and s.cursor==2 and e.version==0,"no-save effect")
    if calls is not None: ck(len(calls)==3,"unexpected call count")
    if calls is not None:
        e2,s2=engine([6,1,20,6,20,4,20,4])
        for i,target in enumerate(("orc-01","orc-02","orc-03")):
            d=e2.next_decision()
            e2.submit(CombatCommand("bon-golden-"+str(i),e2.session_id,d.actor_id,d.version,d.token,"ATTACK_MELEE",target))
        ck(e2.next_decision() is None and e2.outcome=="PARTY_VICTORY" and s2.cursor==8,"3v3 regression")
    return "Prospective Charm/Light/Sleep call contracts passed; actual spell integration remains BLOCKED."

def u07():
    t,s=tool([11])
    q=req("noncombat",C.DEATH_RAY_POISON,mods=(SaveModifier(1,"bon.adjust","Synthetic protection applies"),))
    r=t.resolve(q)
    ck(r.success and r.threshold.target==12 and r.modified_total==12 and r.raw_roll.face==11 and r.raw_roll.die_id=="explorer-save","standalone tool")
    ck(t.resolve(q) is r and t.journal()==(r,) and s.cursor==1,"replay")
    refuse(lambda:t.resolve(replace(q,reason="conflicting replay")))
    ck(s.cursor==1,"conflict reroll")
    return "Standalone tool resolves synthetic noncombat exposure, retains receipt, rejects conflicting replay without model."

def live():
    key=os.getenv("OPENAI_API_KEY")
    model=os.getenv("AIDM_LLM_MODEL")
    if not key or not model: raise RuntimeError("Configured credentials/model absent")
    agent=CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(api_key=key,model=model,timeout_seconds=30))
    print("CONFIGURED_MODEL",model,flush=True)
    return scenarios(agent)+" "+u06_partial(agent)

tests=[("U01",u01),("U02-U04",u02_04),("U05",u05),("U06-PARTIAL",u06_partial),("U07",u07)] if mode=="offline" else [("LIVE-U02-U04-U06-PARTIAL",live)]
results={}
for name,fn in tests:
    try: results[name]={"result":"Pass","observed":fn()}
    except AssertionError as e: results[name]={"result":"Fail","observed":str(e)}
    except Exception as e:
        traceback.print_exc()
        results[name]={"result":"Blocked","observed":type(e).__name__+": "+str(e)}
    print("BON-UAT",name,json.dumps(results[name]),flush=True)
print("BON_RECEIPT",json.dumps({"source_sha":SHA,"mode":mode,"results":results,"qualifications":["RI-001 implemented; independent source and boundary checks in U01","U06 actual spell integration blocked by DES-001.4.2"]}),flush=True)
sys.exit(0 if all(r["result"]=="Pass" for r in results.values()) else 1)
