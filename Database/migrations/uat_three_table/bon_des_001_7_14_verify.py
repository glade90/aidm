"""BON independent DES-001.7.14 verification, exact candidate, no source writes.
Source oracle: owner Library Mentzer Basic DMRB first printing May 1983 p49,
inside back cover (DMRB extract page 51); separately transcribed by BON.
Offline mode runs actual engine and bootstrap. Reader modes use PEQUOD integrated auth.
"""
from __future__ import annotations
import os, sys, json, subprocess, traceback, re
from pathlib import Path
from dataclasses import replace
from hashlib import sha256
SHA="61a697259bd6d5c0e6b701b23782e40985a1a76b"
VERSION="2026-11-29"
RULESET="MentzerBECMI"
SOURCE="Mentzer Basic DMRB first printing May 1983 p49 (inside back cover)"
ROOT=Path.cwd().resolve()
phase=sys.argv[1] if len(sys.argv)>1 else "offline"
def git(*args):return subprocess.check_output(["git",*args],cwd=ROOT,text=True).strip()
if not __debug__:raise SystemExit("BLOCKED: assertions required")
if phase=="offline":
    if git("rev-parse","HEAD")!=SHA or git("status","--porcelain","--untracked-files=no"):
        raise SystemExit("BLOCKED: clean exact candidate checkout required")
else:
    # The reader must not need access to the owner's Git repository. An admin
    # stages an exact git archive and hashes every runtime file under an RX ACL.
    manifest=json.loads((ROOT/"BON_manifest.json").read_text(encoding="utf-8-sig"))
    if manifest["source_sha"]!=SHA:raise SystemExit("BLOCKED: wrong staged source")
    files=manifest["files"]
    actual={str(p.relative_to(ROOT)).replace("\\","/") for p in ROOT.rglob("*.py")}
    if set(files)!=actual:raise SystemExit("BLOCKED: staged code file set mismatch")
    for rel,digest in files.items():
        p=(ROOT/rel).resolve()
        if not p.is_relative_to(ROOT) or sha256(p.read_bytes()).hexdigest()!=digest:
            raise SystemExit("BLOCKED: staged source hash mismatch "+rel)
sys.path.insert(0,str(ROOT))
from aidm.combat.hit_chart import HitChartError, normalize_hit_dice, synthetic_hit_chart
from aidm.hit_chart_repository import load_monster_hit_chart
from aidm.catalogue import SqlServerReader, CatalogueError, MONSTER_HIT_CHART_SQL
from aidm.combat.rules_reference import PrototypeReferenceProvider, RuleProfile, FLAIL_RULE
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.engine import CombatEngine, CombatCommand, CombatError, SurpriseKind, SurpriseResult, canonical_dice_kit
from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.combat import hit_chart
assert Path(hit_chart.__file__).resolve().is_relative_to(ROOT)
LABELS=("up to 1","1+ to 2","2+ to 3","3+ to 4","4+ to 5","5+ to 6","6+ to 7","7+ to 8","8+ to 9","9+ to 11","11+ to 13","13+ to 15","15+ to 17","17+ and up")
ORACLE=(
(10,11,12,13,14,15,16,17,18,19,20,20,20,20,20,20),
(9,10,11,12,13,14,15,16,17,18,19,20,20,20,20,20),
(8,9,10,11,12,13,14,15,16,17,18,19,20,20,20,20),
(7,8,9,10,11,12,13,14,15,16,17,18,19,20,20,20),
(6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,20),
(5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20),
(4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19),
(3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18),
(2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17),
(2,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16),
(2,2,2,3,4,5,6,7,8,9,10,11,12,13,14,15),
(2,2,2,2,3,4,5,6,7,8,9,10,11,12,13,14),
(2,2,2,2,2,3,4,5,6,7,8,9,10,11,12,13),
(2,2,2,2,2,2,3,4,5,6,7,8,9,10,11,12))
EXPECTED={(i+1,9-j):(LABELS[i],v) for i,row in enumerate(ORACLE) for j,v in enumerate(row)}
HD=("1","2","3","4","5","6","7","8","9","11","13","15","17","18")
def ck(ok,msg):
    if not ok:raise AssertionError(msg)
def refuse(fn,errors):
    try:fn()
    except errors:return
    raise AssertionError("expected explicit refusal")
def mock_rows():
    return [dict(RecordDate=VERSION,RulesetCode=RULESET,HitDiceBand=b,HitDiceBandLabel=l,DefenderAC=ac,RequiredRoll=v,Active=1,SourceStatus="Approved",SourceReference="BON TEST_ONLY mocked approval "+SOURCE) for (b,ac),(l,v) in EXPECTED.items()]
def compare(rows):
    got={}
    for r in rows:
        k=(r["HitDiceBand"],r["DefenderAC"])
        ck(k not in got,"duplicate key "+str(k))
        ck(str(r["RecordDate"])==VERSION and r["RulesetCode"]==RULESET,"wrong pinned metadata")
        got[k]=(r["HitDiceBandLabel"],r["RequiredRoll"])
    ck(got==EXPECTED,"missing/extra/wrong chart cells: "+str([(k,got.get(k),EXPECTED.get(k)) for k in sorted(got.keys()|EXPECTED.keys()) if got.get(k)!=EXPECTED.get(k)][:12]))
    ck(len({r["SourceReference"] for r in rows})==1 and bool(rows[0]["SourceReference"].strip()),"inconsistent source provenance")
    return {"cells":len(got),"bands":len({k[0] for k in got}),"acs":len({k[1] for k in got}),"source_reference":rows[0]["SourceReference"],"status":sorted({(r["SourceStatus"],int(r["Active"])) for r in rows})}
def u01_offline():
    seed=(ROOT/"Database/tables/migrations/MonsterHitRoll_Mentzer_Basic_v1_0_0.sql").read_text(encoding="utf-8-sig")
    rows=[(int(b),l,int(ac),int(v)) for b,l,ac,v in re.findall(r"\((\d+), N'([^']+)', (-?\d+), (\d+)\)",seed)]
    ck(len(rows)==224 and len({(b,ac) for b,_,ac,_ in rows})==224,"seed count or duplicate")
    ck({(b,ac):(l,v) for b,l,ac,v in rows}==EXPECTED,"seed source mismatch")
    chart=synthetic_hit_chart()
    ck(not chart.approved,"offline chart not TEST_ONLY")
    for (b,ac),(_,v) in EXPECTED.items():ck(chart.lookup(HD[b-1],ac)[0]==v,"offline cell mismatch")
    return "224 independent printed values, SQL seed labels and TEST_ONLY lookup match. Live source verification remains separate."
def u02_offline():
    rows=mock_rows();calls=[]
    def q(sql,params):
        calls.append((sql,params));return rows
    c=load_monster_hit_chart(q,record_date=VERSION)
    ck(calls==[(MONSTER_HIT_CHART_SQL,(RULESET,VERSION))] and c.approved,"explicit load contract")
    ck(dict(c.rolls)=={k:v for k,(_,v) in EXPECTED.items()},"approved mock chart incorrect")
    for col,value in (("RecordDate","2026-11-28"),("SourceStatus","SourceChecked"),("Active",0),("RulesetCode","Wrong"),("HitDiceBandLabel","wrong"),("RequiredRoll",21),("DefenderAC",-7),("HitDiceBand",15),("SourceReference","")):
        bad=mock_rows();bad[0][col]=value
        refuse(lambda:load_monster_hit_chart(lambda *_:bad,record_date=VERSION),CatalogueError)
    for bad in (rows[:-1],rows[:-1]+[dict(rows[0])],rows+[dict(rows[0])]):
        refuse(lambda:load_monster_hit_chart(lambda *_:bad,record_date=VERSION),CatalogueError)
    bad=mock_rows();del bad[0]["RequiredRoll"]
    refuse(lambda:load_monster_hit_chart(lambda *_:bad,record_date=VERSION),CatalogueError)
    def fail(*args):raise CatalogueError("BON deliberate unavailable reader")
    refuse(lambda:load_monster_hit_chart(fail,record_date=VERSION),CatalogueError)
    refuse(lambda:load_monster_hit_chart(q,record_date="missing"),CatalogueError)
    return "Mock bootstrap rejects malformed, duplicate, incomplete, extra, inactive, unapproved, wrong version and unavailable chart; live proof pending."
def u03():
    expected={"1-1":1,"1":1,"1/2":1,"1/4":1,"1+1":2,"1+2":2,"2":2,"2-1":2,"2+1":3,
              "3+1":4,"4+1":5,"5+1":6,"6+1":7,"7+1":8,"8+1":9,"9":9,"9+1":10,"10":10,"11":10,"11+1":11,"13":11,"13+1":12,"15":12,"15+1":13,"17":13,"17+1":14,"18":14}
    c=synthetic_hit_chart()
    for hd,b in expected.items():
        ck(normalize_hit_dice(hd)==b,"band "+hd)
        for ac in (-6,9):ck(c.lookup(hd,ac)[0]==EXPECTED[(b,ac)][1],"endpoint "+hd)
    for bad in (None,"","0","1+","1/0","1d8","2 to 4","1 HP","unknown"):
        refuse(lambda:c.lookup(bad,9),HitChartError)
    for ac in (-7,10,None,True,"4"):
        refuse(lambda:c.lookup("1",ac),HitChartError)
    # p24: asterisk denotes special ability/XP, not a whole-HD change.
    # Existing source-controlled catalogue explicitly stores 2* and 3+1*;
    # actual handoff forwards HitDiceText verbatim. No species special casing.
    gaps=[]
    for hd,b in (("2*",2),("3+1*",4),("2**",2),("1/2*",1)):
        try:
            if normalize_hit_dice(hd)!=b:gaps.append(hd+": wrong band")
        except HitChartError:gaps.append(hd+": rejected")
    for hd,b in (("2*",2),("3+1*",4),("2**",2),("1/2*",1),("2 *",2),("17+1**",14)):
        for ac in range(-6,10):
            ck(c.lookup(hd,ac)[0]==EXPECTED[(b,ac)][1],"starred chart cell "+hd)
    for bad in ("*","**","2*+1","2*3","1/*2","2* *","2* HP","0*","1/0*","owner.HD1*"):
        refuse(lambda:c.lookup(bad,9),HitChartError)
    print("HD_CORE",len(expected),"expressions, six starred variants across all 16 ACs, and invalid cases passed",flush=True)
    ck(not gaps,"Printed special-ability notation not normalized: "+", ".join(gaps))
    return "All representative bands, pips, fractions, asterisks, AC endpoints and invalid data correct."
def fight(chart,hd,ac,face,expected_roll,hit,name):
    d=canonical_three_vs_three().encounter
    force=d.opposing_forces[0]
    mob=replace(force.side.members[0],monster_hd_ref=hd,display_name=name)
    force=replace(force,side=replace(force.side,members=(mob,*force.side.members[1:])))
    d=replace(d,opposing_forces=(force,))
    party=d.party
    # None exercises Evro's effective AC2 from plate/shield.
    evro=replace(party.members[1],armor_class_source=ac)
    d=replace(d,party=replace(party,side=replace(party.side,members=(party.members[0],evro,party.members[2]))))
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
    src=FixedRollSource([1,6,face,2])
    e=CombatEngine(d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","bon-scene",p.profile_id),roller=DiceRoller(src),dice=canonical_dice_kit(d),profile=p,session_id="bon-hit",provider=PrototypeReferenceProvider(chart))
    dec=e.next_decision()
    ck(dec.actor_id==mob.encounter_actor_id,"wrong attacker")
    res=e.submit(CombatCommand("bon-hit",e.session_id,dec.actor_id,dec.version,dec.token,"ATTACK_MELEE","evro"))
    j=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED"][-1]
    ck(j["needed_hit"]==expected_roll and j["defender_ac"]==(2 if ac is None else ac),"chart threshold/effective AC mismatch")
    ck(j["hit_table_rule_ref"]==chart.lookup(hd,j["defender_ac"])[1],"missing source/version journal")
    ck(next(a for a in e.definition.members if a.encounter_actor_id==mob.encounter_actor_id).monster_hd_ref==hd,"original HD notation changed")
    ck(res["hit"] is hit and src.cursor==(4 if hit else 3) and e.snapshot()["hp"]["evro"]==(6 if hit else 8),"deterministic HP/dice")
    print("COMBAT_EVIDENCE",json.dumps({"hd":hd,"name":name,"ac":j["defender_ac"],"required":expected_roll,"hit":hit,"source":j["hit_table_rule_ref"]}),flush=True)
def u04(chart=None):
    c=chart or synthetic_hit_chart()
    fight(c,"1-1",None,16,17,False,"Identical name")
    fight(c,"1+1",None,16,16,True,"Identical name")
    fight(c,"2",None,16,16,True,"Entirely unrelated name")
    fight(c,"1/2",9,10,10,True,"Unknown A")
    fight(c,"17+1",-6,12,12,True,"Unknown B")
    fight(c,"2*",None,16,16,True,"Starred HD test actor")
    fight(c,"3+1*",9,7,7,True,"Starred pip test actor")
    # Independent proof actual reference controls the calculation.
    changed=mock_rows()
    next(r for r in changed if (r["HitDiceBand"],r["DefenderAC"])==(2,2))["RequiredRoll"]=18
    injected=load_monster_hit_chart(lambda *_:changed,record_date=VERSION)
    fight(injected,"2",None,16,18,False,"Synthetic changed cell")
    return "Actual melee threshold follows HD and effective AC, independent of identity; changed mock cell proves reference lookup. No model call."
def u05():
    from fastapi.testclient import TestClient
    from aidm.web.app import create_chat_app
    from aidm.config import load_config
    from aidm.combat.session import CombatSessionService
    settings=load_config(environ={"AIDM_MODE":"test"},dotenv_path="/unavailable/.env")
    d=canonical_three_vs_three().encounter
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
    c=synthetic_hit_chart();provider=PrototypeReferenceProvider(c)
    for a in d.party.members:
        for ac in range(10):ck(provider.attack_target(a,ac)==(20-ac,"BASIC83-CHARACTER-LEVEL1-ATTACK"),"character regression")
    src=FixedRollSource([6,1,20,6,20,1,20,3])
    e=CombatEngine(d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","bon-baseline",p.profile_id),roller=DiceRoller(src),dice=canonical_dice_kit(d),profile=p,session_id="bon-baseline")
    for n,target in enumerate(("orc-01","orc-02","orc-03"),1):
        dec=e.next_decision()
        e.submit(CombatCommand("bon-base-"+str(n),e.session_id,dec.actor_id,dec.version,dec.token,"ATTACK_MELEE",target))
    ck(e.outcome=="PARTY_VICTORY" and src.cursor==8,"canonical battle regression")
    opts=CombatSessionService().public_fixture_options()
    print("FIXTURE_OPTIONS",opts,flush=True)
    ck(not opts,"Unexpected configured B1 or other custom fixture in default service")
    calls=[]
    def q(sql,params):
        calls.append((sql,params));return mock_rows()
    app=create_chat_app(settings=settings,hit_chart_reader=q,hit_chart_version=VERSION)
    with TestClient(app) as client:
        ck(client.get("/chat").status_code==200,"chat failed")
        reply=client.post("/api/turn",json={"session_id":"bon-web","correlation_id":"bon-start","combat":{"kind":"START"}})
        ck(reply.status_code==200 and reply.json().get("combat"),"start failed")
    ck(calls==[(MONSTER_HIT_CHART_SQL,(RULESET,VERSION))],"SQL read after bootstrap")
    refuse(lambda:create_chat_app(settings=settings,hit_chart_reader=lambda *_:[],hit_chart_version=VERSION),CatalogueError)
    return "Character AC0..9 unchanged, canonical 3v3 victory, app starts on one mock bootstrap read; invalid live injection rejected; no B1 activation."
def live(phase):
    import pyodbc
    who=subprocess.check_output(["whoami"],text=True).strip()
    ck(who.lower()==r"pequod\aidm_reader","must run as dedicated Windows reader, got "+who)
    driver="ODBC Driver 17 for SQL Server"
    ck(driver in pyodbc.drivers(),"reviewed ODBC 17 driver unavailable")
    opens=[]
    def factory():
        opens.append(1)
        return pyodbc.connect("DRIVER={"+driver+"};SERVER=PEQUOD;DATABASE=DnD;Trusted_Connection=yes;",timeout=5,autocommit=False)
    cn=factory()
    try:
        cur=cn.cursor()
        cur.execute("SELECT ORIGINAL_LOGIN(), SUSER_SNAME(), DB_NAME(), IS_SRVROLEMEMBER('sysadmin'), IS_MEMBER('db_owner'), HAS_PERMS_BY_NAME('Rules.MonsterHitRoll','OBJECT','SELECT'), HAS_PERMS_BY_NAME('Rules.MonsterHitRoll','OBJECT','INSERT'), HAS_PERMS_BY_NAME('Rules.MonsterHitRoll','OBJECT','UPDATE'), HAS_PERMS_BY_NAME('Rules.MonsterHitRoll','OBJECT','DELETE'), HAS_PERMS_BY_NAME('Rules.MonsterHitRoll','OBJECT','ALTER'), HAS_PERMS_BY_NAME('Rules.MonsterHitRoll','OBJECT','CONTROL')")
        perms=tuple(cur.fetchone())
        ck(str(perms[0]).lower()==str(perms[1]).lower()==who.lower() and perms[2]=="DnD" and tuple(perms[3:])==(0,0,1,0,0,0,0,0),"unsafe or unverified effective permissions "+str(perms))
        cur.execute("SELECT RecordDate,RulesetCode,HitDiceBand,HitDiceBandLabel,DefenderAC,RequiredRoll,Active,SourceStatus,SourceReference FROM Rules.MonsterHitRoll WHERE RulesetCode=? AND RecordDate=?",RULESET,VERSION)
        names=[x[0] for x in cur.description];rows=[dict(zip(names,x)) for x in cur.fetchmany(225)]
        cur.close()
    finally:cn.close()
    info=compare(rows);print("LIVE_SOURCE",json.dumps(info,default=str),"IDENTITY_PERMISSIONS",perms,flush=True)
    reader=SqlServerReader(factory)
    if phase=="preapproval":
        ck(info["status"]==[("SourceChecked",0)],"expected inactive source; do not alter approval")
        count=len(opens)
        try:load_monster_hit_chart(reader,record_date=VERSION)
        except CatalogueError as exc:
            ck(str(exc)=="Approved monster hit chart missing or incomplete","loader failed for another reason: "+str(exc))
        else:raise AssertionError("Inactive source accepted")
        ck(len(opens)==count+1,"unexpected reader calls")
        return "Live all 224 source values match, identity and object permissions correct, inactive source refused. Owner approval required."
    ck(info["status"]==[("Approved",1)],"source not approved/active")
    count=len(opens)
    chart=load_monster_hit_chart(reader,record_date=VERSION)
    ck(chart.approved and chart.record_date==VERSION and dict(chart.rolls)=={k:v for k,(_,v) in EXPECTED.items()},"live load mismatch")
    ck(len(opens)==count+1,"not exactly one bootstrap connection")
    u04(chart)
    ck(len(opens)==count+1,"SQL connection opened during combat")
    refuse(lambda:load_monster_hit_chart(reader,record_date="1999-01-01"),CatalogueError)
    return "Approved exact live chart loaded once; deterministic combat from immutable snapshot, no subsequent SQL; wrong version rejected."
tests=(("01-offline",u01_offline),("02-offline",u02_offline),("03",u03),("04-offline",u04),("05",u05)) if phase=="offline" else ((phase,lambda:live(phase)),)
if phase not in ("offline","preapproval","approved"):raise SystemExit("Unknown phase")
print("SOURCE",SHA,"CLEAN","PHASE",phase,flush=True)
results={}
for n,fn in tests:
    try:results[n]={"result":"Pass","observed":fn()}
    except AssertionError as e:results[n]={"result":"Fail","observed":str(e)}
    except Exception as e:
        traceback.print_exc();results[n]={"result":"Blocked","observed":type(e).__name__+": "+str(e)}
    print("BON-UAT",n,json.dumps(results[n]),flush=True)
print("BON_RECEIPT",json.dumps({"source_sha":SHA,"phase":phase,"results":results}),flush=True)
sys.exit(0 if all(r["result"]=="Pass" for r in results.values()) else 1)
