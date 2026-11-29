"""BON v4 independent acceptance. Read-only PEQUOD catalogue; no DB mutations.
Reuse developer encounter fixture construction, not its result assertions.
--preflight: review prior raw reports, validate real catalogue and offline safety.
--live: fresh independent genuine provider cases. Evidence local reports only.
"""
import argparse, json, subprocess, sys, hashlib, traceback, copy
from pathlib import Path
from datetime import datetime, timezone
from dataclasses import replace, asdict
SHA="f6ca3e5369c7de20bc0747dca936beab51ca509b"
DEV="feab8635c150dfca6ff9fa4cbd84bb0105cb21b1"
root=Path.cwd()
def git(*a):return subprocess.check_output(["git",*a],text=True).strip()
if not __debug__ or git("rev-parse","HEAD")!=SHA or git("status","--porcelain","--untracked-files=no"):
    raise SystemExit("BLOCKED: exact clean tracked candidate required")
sys.path.insert(0,str(root))
from aidm.catalogue import MonsterCatalogue, SqlServerReader
from aidm.combat.catalogue_modifier_handoff import CatalogueMeleeHandoff, monster_source_id
from aidm.combat.test.live_melee_demo import fixture_for
from aidm.combat.engine import CombatEngine, CombatCommand, SurpriseResult, SurpriseKind, DiceKit, canonical_dice_kit
from aidm.combat.dice import Die, DiceRoller, FixedRollSource
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE
from aidm.combat.modifiers import ModifierContext, RuleBundle, ModelModifierAgent, ModifierError, ModifierRetriesExhausted
from aidm.combat.modifier_agent import CombatAgentModifierResolver
from aidm.combat.simple_melee import parse_melee
from aidm.combat.live_policy import OpenAIResponsesPolicy, _post_json
from aidm.config import load_config
from braider import FakeModelRuntime, ModelTarget
import pyodbc
p=argparse.ArgumentParser()
p.add_argument("--preflight",action="store_true")
p.add_argument("--live",action="store_true")
p.add_argument("--developer",required=True)
p.add_argument("--goblin-date")
p.add_argument("--goblin-only",action="store_true")
p.add_argument("--summary",action="store_true",help="Print concise case status; retain full evidence locally")
args=p.parse_args()
if args.preflight==args.live:raise SystemExit("Choose --preflight or --live")
if args.goblin_only and not args.live:raise SystemExit("--goblin-only requires --live")
def ck(ok,msg):
    if not ok:raise AssertionError(msg)
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def write(path,data):path.write_text(json.dumps(data,indent=2,ensure_ascii=False,default=str),encoding="utf-8")
def emit(label,data):
    if args.summary:
        if label.startswith("BON_CASE "):
            print(label,data["result"],flush=True)
        elif label=="BON_RECEIPT":
            print(label,json.dumps({"sha":data["sha"],"mode":data["mode"],"provider_requests":data["provider_requests"],"results":{k:v["result"] for k,v in data["results"].items()},"evidence_path":data["evidence_path"]}),flush=True)
        elif label=="BON_ATTACK":
            j=data["committed"]
            print(label,json.dumps({"actor":data["actor"],"round":data["round"],"expected":data["expected"],"actual":[j["modifier_interpretation"]["special_hit"],j["modifier_interpretation"]["special_damage"]],"hit_total":j["modified_hit"],"damage":j["damage"],"provider_id":data["provider_id"],"requests":data["requests"],"warnings":len(data["warnings"])}),flush=True)
        return
    print(label,json.dumps(data,ensure_ascii=True,default=str),flush=True)
def read(path):return json.loads(path.read_text(encoding="utf-8-sig"))
out=root/"reports"/"bon-modifier-v4"/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+"-"+SHA[:12])
out.mkdir(parents=True,exist_ok=False)
conn="DRIVER={ODBC Driver 17 for SQL Server};SERVER=PEQUOD;DATABASE=DnD;Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes;"
catalogue=MonsterCatalogue(SqlServerReader(lambda:pyodbc.connect(conn,timeout=5)))
def pinned(code,date=None):
    a=catalogue.resolve("MentzerBECMI",code,record_date=date,source_checked_test_only=True)
    b=catalogue.resolve("MentzerBECMI",code,record_date=a.record_date,source_checked_test_only=True)
    ck(a==b and a.reference_complete and a.special_attacks_features.strip(),"missing or changing pinned source")
    return a
orc=pinned("ORC","2026-11-21")
gob=pinned("GOBLIN",args.goblin_date)
sources={monster_source_id(x):x for x in (orc,gob)}
cases=(("ordinary-underground","ordinary",False,(0,0),6,10),
       ("ordinary-daylight","ordinary",True,(-1,0),6,10),
       ("leader-underground","ordinary group leader",False,(0,1),8,10),
       ("leader-daylight","ordinary group leader",True,(-1,1),8,10),
       ("chieftain-daylight","tribal chieftain",True,(-1,2),15,7))
def source_info(s):
    return {"identity":s.identity,"status":s.source_status,"source_reference":s.source_reference,
            "special_attacks_sha256":digest(s.special_attacks_features),"ac":s.armor_class,"hd":s.hit_dice_text,
            "special_attacks_features":s.special_attacks_features}
emit("SOURCE",{"sha":SHA,"mode":"preflight" if args.preflight else "live","records":[source_info(x) for x in (orc,gob)]})
TOP={"status","reason","hit_modifiers","damage_modifiers"}
ITEM={"amount","source_id","reason","duration"}
def audit_request(req,snap,role,day,actor,expected_target):
    f=req["text"]["format"]; schema=f["schema"]
    ck(f["type"]=="json_schema" and f["strict"] is True and schema["additionalProperties"] is False,"strict schema not enabled")
    ck(set(schema["required"])==TOP==set(schema["properties"]),"top fields")
    for k in ("hit_modifiers","damage_modifiers"):
        a=schema["properties"][k]["items"]
        ck(a["additionalProperties"] is False and set(a["required"])==ITEM==set(a["properties"]),"item fields")
    data=json.loads(req["input"])
    a=data["attacker"];t=data["target"];c=data["circumstances"]
    ck(a["actor_id"]==actor and a["role"]==role and a["equipment"] and a["selected_weapon"],"missing actor/role/equipment")
    ck(t["actor_id"]==expected_target and t["role"] and t["equipment"],"target context")
    ck(c["intended_action"]=="ATTACK_MELEE" and c["round"]>=1 and c["environment"],"circumstances")
    ck(c["facts"].get("FULL_DAYLIGHT")==day if snap else True,"incorrect daylight fact")
    if snap:
        ck(a["species"]==snap.monster_name,"species identity")
        ck(data["authoritative_rules"]==[{"source_id":monster_source_id(snap),"record_version":snap.record_date,
            "source_field":"SpecialAttacksFeatures","rules":snap.special_attacks_features}],"wrong monster source or field")
        ck("general_description" not in data and "special_encounter_features" not in data,"noncombat fields sent")
    return data
def audit_reply(reply,expected,allowed):
    ck(reply.get("id") and reply.get("model") and reply.get("status")=="completed","no completed genuine receipt")
    raw="".join(p["text"] for i in reply["output"] if i["type"]=="message" for p in i["content"] if p["type"]=="output_text")
    obj=json.loads(raw)
    ck(set(obj)==TOP and obj["status"]=="OK" and isinstance(obj["reason"],str),"invalid response")
    total=[]
    for k in ("hit_modifiers","damage_modifiers"):
        for item in obj[k]:
            ck(set(item)==ITEM and item["source_id"] in allowed and type(item["amount"]) is int and item["reason"].strip() and item["duration"]=="ACTION","invalid contribution")
        total.append(sum(x["amount"] for x in obj[k]))
    ck(tuple(total)==expected,"wrong model totals "+str(total)+" expected "+str(expected))
    return obj
def review_developer():
    path=Path(args.developer)
    m=read(path/"manifest.json")
    ck(m["source_sha"]==DEV and tuple(m["monster_identity"])==orc.identity and m["special_attacks_sha256"]==digest(orc.special_attacks_features),"developer source/version/hash mismatch")
    for name,role,day,expected,hp,threshold in cases:
        x=read(path/(name+".json"))
        ck(x["status"]=="PASS" and x["first_pass"] and not x["warnings"] and len(x["provider_requests"])==1,"developer gate mismatch")
        a=x["provider_requests"][0]
        data=audit_request(a["request"],orc,role,day,"orc-01","alho")
        obj=audit_reply(a["response"],expected,{monster_source_id(orc)})
        j=x["committed"];v=j["modifier_interpretation"]
        ck((v["special_hit"],v["special_damage"])==expected and j["needed_hit"]==threshold and j["modified_hit"]==18+expected[0] and j["damage"]==3+expected[1],"developer arithmetic")
        emit("DEVELOPER_VERIFIED",{"case":name,"provider_id":a["response"]["id"],"model":a["response"]["model"],"role":data["attacker"]["role"],"response":obj,"committed":[v["special_hit"],v["special_damage"]],"hit":j["modified_hit"],"damage":j["damage"]})
    return "Five raw developer reports independently checked against current pinned Orc source and exact code predecessor."
def setup(snap,role,faces,*,rename=False,hp=None):
    d=fixture_for(snap,role)
    f=d.opposing_forces[0]
    if hp is not None:
        first=replace(f.side.members[0],hp_current=hp,hp_max=hp)
        f=replace(f,side=replace(f.side,members=(first,*f.side.members[1:])))
        d=replace(d,opposing_forces=(f,))
    if rename:
        slug=snap.monster_code.lower(); sid=slug+"-side"; gid=slug+"-group"
        ids={a.encounter_actor_id:f"{slug}-{i:02d}" for i,a in enumerate(f.side.members,1)}
        def mapped(x):return ids.get(x,x)
        mobs=tuple(replace(a,encounter_actor_id=mapped(a.encounter_actor_id),side_id=sid,group_id=gid,
            equipped_items=tuple(replace(it,source_ref=monster_source_id(snap)) for it in a.equipped_items),hidden_traits=()) for a in f.side.members)
        groups=tuple(replace(g,group_id=gid,member_actor_ids=tuple(a.encounter_actor_id for a in mobs)) for g in f.groups)
        force=replace(f,force_id=slug+"-force",side=replace(f.side,side_id=sid,members=mobs),groups=groups)
        bg=replace(d.battleground,initial_placements=tuple(replace(x,actor_id=mapped(x.actor_id)) for x in d.battleground.initial_placements),
            melee_relations=tuple(replace(x,actor_a=mapped(x.actor_a),actor_b=mapped(x.actor_b)) for x in d.battleground.melee_relations))
        d=replace(d,encounter_id="bon-"+slug+"-v4",opposing_forces=(force,),battleground=bg)
        sides={"flail":6,"longsword":8,"handaxe":6,"shortsword":6}
        kit=DiceKit({x.side_id:Die("bon-"+x.side_id+"-initiative",6,"white") for x in d.sides},
            {a.encounter_actor_id:Die("bon-"+a.encounter_actor_id+"-attack",20,"gold") for a in d.members},
            {a.encounter_actor_id:Die("bon-"+a.encounter_actor_id+"-damage",sides[a.equipped_items[0].item_ref],"red") for a in d.members},
            morale=(Die("bon-morale-a",6,"white"),Die("bon-morale-b",6,"black")))
    else:kit=canonical_dice_kit(d)
    profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
    dice=FixedRollSource(faces)
    e=CombatEngine(d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","bon-v4",profile.profile_id),
        roller=DiceRoller(dice),dice=kit,profile=profile,session_id="bon-v4",modifier_required=True)
    return e,dice
def command(e,target=None):
    d=e.next_decision();ck(d is not None,"no pending decision")
    return CombatCommand("bon-"+str(e.round_index)+"-"+d.actor_id,e.session_id,d.actor_id,d.version,d.token,
        "ATTACK_MELEE" if target else "HOLD",target)
def handoff(snap,actor,role,day):
    return CatalogueMeleeHandoff(snapshots={actor:snap},roles={actor:role,"alho":"player character"},
        scene_provider=lambda e:"Outdoors in full direct daylight." if day(e) else "Underground, torchlit, no daylight.",
        facts_provider=lambda e:(("FULL_DAYLIGHT",day(e)),))
def player_context(c,e):
    b=RuleBundle("BON.synthetic.standard","1","While the bearer raises the silver standard, add +1 to the current melee hit roll only. No damage bonus.",(c.actor_id,))
    return ModifierContext(c.command_id,"MELEE_ATTACK",c.actor_id,c.target_id,None,e.definition.encounter_id,
        e.version,e.profile.profile_id,(),(b,),((c.actor_id,"standard bearer"),(c.target_id,"ordinary opponent")),
        scene_narrative="Evro is raising the silver standard.",action_narrative="Melee attack.",round_index=e.round_index)
def safe(e,ids):
    s=json.dumps(e.player_view(),default=str)
    for text in (*ids,"modifier_interpretation","MODIFIER_LLM_ATTEMPT_WARNING","MODIFIER_LLM_RETRIES_EXHAUSTED","authoritative_rules","special_hit","source_excerpt"):
        ck(text not in s,"private data leaked: "+text)
def offline():
    e,dice=setup(orc,"ordinary",(1,6,18,3))
    c=command(e,"alho");h=handoff(orc,"orc-01","ordinary",lambda e:True);ctx=h(c,e)
    actor=next(a for a in e.definition.members if a.encounter_actor_id==c.actor_id)
    target=next(a for a in e.definition.members if a.encounter_actor_id==c.target_id)
    ctx=replace(ctx,attacker=actor,target=target)
    sid=monster_source_id(orc)
    valid={"status":"OK","reason":"","hit_modifiers":[{"amount":-1,"source_id":sid,"reason":"Daylight","duration":"ACTION"}],"damage_modifiers":[]}
    ck(parse_melee(json.dumps(valid),ctx).total("MELEE_TO_HIT")==-1,"empty OK rejected")
    for name in ("unknown","extra","missing","boolean","zero","range","blank","duplicate","persistent","baseline","ruling"):
        x=copy.deepcopy(valid);item=x["hit_modifiers"][0];cx=ctx
        if name=="unknown":item["source_id"]="not-authorised"
        elif name=="extra":x["extra"]=1
        elif name=="missing":del item["reason"]
        elif name=="boolean":item["amount"]=True
        elif name=="zero":item["amount"]=0
        elif name=="range":item["amount"]=6
        elif name=="blank":item["reason"]=" "
        elif name=="duplicate":x["hit_modifiers"].append(dict(item))
        elif name=="persistent":item["duration"]="ONCE"
        elif name=="baseline":cx=replace(ctx,baseline_modifiers=(("MELEE_TO_HIT",-1,sid),))
        elif name=="ruling":x={"status":"NEEDS_RULING","reason":"","hit_modifiers":[],"damage_modifiers":[]}
        try:parse_melee(json.dumps(x),cx)
        except ModifierError:emit("REJECTED",name)
        else:raise AssertionError("invalid response accepted: "+name)
    for limit in (1,3,10,12):
        e,dice=setup(orc,"ordinary",(1,6,18,3));c=command(e,"alho");before=e.snapshot()
        rt=FakeModelRuntime('{"status":"NEEDS_RULING","reason":"Unknown prerequisite","hit_modifiers":[],"damage_modifiers":[]}')
        resolver=CombatAgentModifierResolver(ModelModifierAgent(runtime=rt,model_target=ModelTarget("fake","bon"),max_attempts=limit),context_factory=h)
        try:resolver.for_attack(c,e)
        except ModifierRetriesExhausted as exc:ck(exc.attempts==limit,"wrong exhaustion count")
        else:raise AssertionError("no hard pause")
        after=e.snapshot();warnings=[x for x in e.journal() if x.kind=="MODIFIER_LLM_ATTEMPT_WARNING"]
        ck(len(rt.calls)==len(warnings)==limit and [x.details["attempt"] for x in warnings]==list(range(1,limit+1)),"warning count")
        ck(dice.cursor==2 and e.next_decision() is None and all(before[k]==after[k] for k in ("hp","version","round_index","pending_actor")),"state changed during retry")
        safe(e,[sid]);emit("PAUSE",{"attempts":limit,"warnings":[x.details for x in warnings],"status":e.status().value,"dice":dice.cursor})
    # First failure recovery through the same v4 engine boundary, no provider call.
    e,dice=setup(orc,"ordinary",(1,6,18,3));c=command(e,"alho");before=e.snapshot()
    class Queue:
        def __init__(self):self.calls=[]
        def invoke(self,**kw):
            self.calls.append(kw)
            return "{}" if len(self.calls)==1 else json.dumps(valid)
    q=Queue()
    rr=CombatAgentModifierResolver(ModelModifierAgent(runtime=q,model_target=ModelTarget("fake","bon"),max_attempts=2),context_factory=h)
    decision=rr.for_attack(c,e)
    ck(e.snapshot()==before and dice.cursor==2 and len(q.calls)==2,"retry recovery changed state")
    ck(len([x for x in e.journal() if x.kind=="MODIFIER_LLM_ATTEMPT_WARNING"])==1,"first warning not retained")
    result=e.submit(replace(c,modifier_decision=decision))
    ck(result["hit"] and result["damage"]==3 and dice.cursor==4,"retry recovery failed")
    safe(e,[sid])
    return "11 invalid proposals rejected; empty OK accepted; 1/3/10/12 warnings and hard pause with unchanged state."
cfg=None
calls=[]
def transport(body,key,timeout):
    a={"request":json.loads(body)};calls.append(a)
    try:
        a["response"]=_post_json(body,key,timeout)
        return a["response"]
    except Exception as exc:
        a["transport_error"]=type(exc).__name__;raise
    finally:
        write(out/"provider_requests.json",calls)
def attack(e,dice,h,snap,role,day,actor,target,expected,raw,damage,needed,baseline=(0,0)):
    c=command(e,target);ck(c.actor_id==actor,"wrong fixture actor")
    before=e.snapshot();cursor=dice.cursor;start=len(calls)
    r=CombatAgentModifierResolver(agent,context_factory=h);decision=r.for_attack(c,e)
    ck(e.snapshot()==before and dice.cursor==cursor,"interpretation mutated state")
    batch=calls[start:]
    ck(batch,"no provider request")
    allowed={monster_source_id(snap)} if snap else {"BON.synthetic.standard"}
    data=audit_request(batch[-1]["request"],snap,role,day,actor,target)
    obj=audit_reply(batch[-1]["response"],expected,allowed)
    ck((decision.total("MELEE_TO_HIT"),decision.total("MELEE_DAMAGE"))==expected,"parsed totals")
    ck((sum(x["amount"] for x in data["already_applied_deterministic_modifiers"] if x["operation"]=="MELEE_TO_HIT"),
        sum(x["amount"] for x in data["already_applied_deterministic_modifiers"] if x["operation"]=="MELEE_DAMAGE"))==baseline,"baseline input")
    result=e.submit(replace(c,modifier_decision=decision))
    j=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED"][-1];m=j["modifier_interpretation"]
    ck(m["contract"]=="melee-v4" and (m["special_hit"],m["special_damage"])==expected,"commit totals")
    ck(j["needed_hit"]==needed and j["modified_hit"]==raw+baseline[0]+expected[0] and result["damage"]==damage,"arithmetic")
    ck(j["hit_modifier"]["amount"]==baseline[0],"deterministic hit modifier altered")
    if j["hit"]:
        ck(j["damage_modifier"]["amount"]==baseline[1] and j["damage_roll"] is not None,"deterministic damage modifier altered")
    else:
        ck(j["damage_modifier"] is None and j["damage_roll"] is None and result["damage"]==0,"miss incorrectly rolled damage")
    ck(dice.cursor==cursor+(2 if j["hit"] else 1),"unexpected attack dice consumption")
    ck(j["hp_before"]-j["hp_after"]==damage,"HP mismatch")
    safe(e,allowed)
    warnings=[x.details for x in e.journal() if x.kind=="MODIFIER_LLM_ATTEMPT_WARNING" and x.details["event_id"]==c.command_id]
    ev={"actor":actor,"round":e.round_index,"expected":expected,"response":obj,"provider_id":batch[-1]["response"]["id"],
        "requests":len(batch),"warnings":warnings,"model":batch[-1]["response"]["model"],"committed":j}
    emit("BON_ATTACK",ev)
    ck(len(batch)==1 and not warnings,"not first-pass")
    return ev
results={}
def run(name,fn):
    try:results[name]={"result":"Pass","observed":fn()}
    except AssertionError as exc:
        traceback.print_exc();results[name]={"result":"Fail","observed":str(exc)}
    except Exception as exc:
        traceback.print_exc();results[name]={"result":"Blocked","observed":type(exc).__name__+": "+str(exc)}
    emit("BON_CASE "+name,results[name]);write(out/"results.json",results)
if not args.goblin_only:
    run("developer-review",review_developer)
    run("offline-contract-safety",offline)
# Zero-provider Goblin roster and dice preflight before any paid call.
def goblin_preflight():
    e,d=setup(gob,"ordinary",(1,6,10,1,6,10,2,1,6,10),rename=True)
    c=command(e,"alho");ck(c.actor_id=="goblin-01" and c.target_id=="alho","Goblin roster")
    ctx=handoff(gob,"goblin-01","ordinary",lambda e:True)(c,e)
    ck(ctx.bundles[0].combat_guidance==gob.special_attacks_features,"Goblin source mismatch")
    return "Actual catalogue pinned; coherent Goblin actor and explicit dice kit."
run("goblin-preflight",goblin_preflight)
def regression():
    # Unchanged non-melee and HTTP regression, not genuine provider evidence.
    tests=["aidm/combat/test/test_modifier_leadership.py",
           "aidm/combat/test/test_morale.py",
           "aidm/combat/test/test_combat_session.py::test_two_real_rounds_roll_math_human_handoff_and_terminal_in_browser_api",
           "aidm/combat/test/test_simple_melee.py::test_api_strict_schema_and_separated_sources"]
    proc=subprocess.run([sys.executable,"-m","pytest","-q",*tests],capture_output=True,text=True)
    (out/"regression.txt").write_text(proc.stdout+"\n"+proc.stderr,encoding="utf-8")
    print(proc.stdout,flush=True)
    ck(proc.returncode==0,"targeted unchanged regression failed")
    return proc.stdout.strip()
if not args.goblin_only:run("unchanged-morale-and-browser-regression",regression)
def http_privacy():
    from fastapi.testclient import TestClient
    from aidm.combat.session import CombatSessionService
    from aidm.web.app import create_chat_app
    from braider import ContextItem
    class Logger:
        def start(self,*a,**k):pass
        def info(self,*a,**k):pass
        def error(self,*a,**k):pass
        def close(self,*a,**k):pass
    class Scripted:
        def __init__(self):self.calls=[]
        def invoke(self,*,model_target,instructions,input_text,approved_context):
            d=json.loads(approved_context[ContextItem.TASK_CONTEXT])
            a=d["attacker"]["actor_id"];self.calls.append(a)
            is_monster=d["attacker"]["species"] is not None
            sid=d["authoritative_rules"][0]["source_id"]
            return json.dumps({"status":"OK","reason":"BON_PRIVATE_DIAGNOSTIC","hit_modifiers":[
                {"amount":-1 if is_monster else 1,"source_id":sid,"reason":"BON_PRIVATE_DIAGNOSTIC","duration":"ACTION"}],"damage_modifiers":[]})
    rt=Scripted()
    d=fixture_for(orc,"ordinary")
    # For this HTTP regression preserve the owner-authored canonical dice IDs.
    h=CatalogueMeleeHandoff(snapshots={a.encounter_actor_id:orc for a in d.opposing_forces[0].side.members},
        roles={a.encounter_actor_id:"ordinary" for a in d.opposing_forces[0].side.members},
        scene_provider=lambda e:"Direct full daylight.",facts_provider=lambda e:(("FULL_DAYLIGHT",True),))
    def ctx(c,e):
        return h(c,e) if c.actor_id in ("orc-01","orc-02","orc-03") else player_context(c,e)
    svc=CombatSessionService(roll_source_factory=lambda:FixedRollSource([6,2,13,1,12,1,1,1,1,1,1,1,1,1]),
        prototype_encounter=d,modifier_policy=ModelModifierAgent(runtime=rt,model_target=ModelTarget("fake","bon"),max_attempts=1),
        modifier_context_factory=ctx)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"},dotenv_path="/unavailable/env"),logger=Logger(),combat_session_handler=svc)
    def send(c,p):
        resp=c.post("/api/turn",json=p);ck(resp.status_code==200,"HTTP failure")
        data=resp.json();dump=json.dumps(data)
        for private in (monster_source_id(orc),"BON.synthetic.standard","BON_PRIVATE_DIAGNOSTIC","modifier_interpretation","authoritative_rules"):
            ck(private not in dump,"private HTTP leak")
        return data
    def act(c,v,text,aid):
        a=v["next_decision"]
        return send(c,{"message":text,"session_id":"bon","correlation_id":"corr-"+aid,"combat":{"kind":"ACTION","encounter_id":v["encounter_id"],"actor_id":a["actor_id"],"decision_token":a["decision_token"],"expected_encounter_version":v["state_version"],"client_action_id":aid,"log_since_sequence":v["log_next_cursor"]}})
    with TestClient(app) as c:
        first=send(c,{"session_id":"bon","correlation_id":"start","combat":{"kind":"START"}})
        r=act(c,first["combat"],"attack orc 1","bon-a")
        ck(r["status"]=="NEEDS_PLAYER_INPUT","first action did not resolve")
        r=act(c,r["combat"],"HOLD","bon-b")
        e=svc._sessions["bon"].engine
        j=[x for x in e.journal() if x.kind=="MELEE_RESOLVED"]
        ck(any(x.actor_id=="alho" and x.details["modifier_interpretation"]["special_hit"]==1 for x in j),"party path absent")
        ck(any(x.actor_id.startswith("orc-") and x.details["modifier_interpretation"]["special_hit"]==-1 for x in j),"creature path absent")
        ck(all(x.details["modifier_interpretation"]["contract"]=="melee-v4" for x in j),"wrong HTTP contract")
        send(c,{"session_id":"bon","combat":{"kind":"VIEW_LOG","encounter_id":r["combat"]["encounter_id"],"log_since_sequence":0}})
        emit("HTTP_PRIVACY",{"scripted":True,"calls":rt.calls,"public_response":r,"committed":[x.details for x in j]})
    return "Actual HTTP session and player-safe log; real catalogue, scripted v4 proposals for both sides; private reasons and rules suppressed."
if not args.goblin_only:run("v4-http-privacy",http_privacy)
if args.live and all(x["result"]=="Pass" for x in results.values()):
    cfg=load_config(required_secrets=("OPENAI_API_KEY",))
    ck(cfg.live_llm and cfg.llm_model and cfg.get_secret("OPENAI_API_KEY"),"configure live model and credentials")
    agent=ModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(api_key=cfg.get_secret("OPENAI_API_KEY"),model=cfg.llm_model,transport=transport),max_attempts=cfg.modifier_max_attempts)
    def one(case):
        name,role,day,expected,hp,needed=case
        e,d=setup(orc,role,(1,6,18,3),hp=hp)
        return attack(e,d,handoff(orc,"orc-01",role,lambda e:day),orc,role,day,"orc-01","alho",expected,18,3+expected[1],needed)
    if not args.goblin_only:
        for case in cases:run(case[0],lambda case=case:one(case))
    def goblins():
        e,d=setup(gob,"ordinary",(1,6,10,1,6,10,2,1,6,10),rename=True)
        h=handoff(gob,"goblin-01","ordinary non-lair member, not king or bodyguard",lambda e:e.round_index!=2)
        data=[]
        for i,(n,dam) in enumerate(((-1,0),(0,2),(-1,0)),1):
            data.append(attack(e,d,h,gob,"ordinary non-lair member, not king or bodyguard",i!=2,"goblin-01","alho",(n,0),10,dam,10))
            if i<3:
                for _ in range(5):e.submit(command(e))
        ck(d.cursor==10,"wrong dice count")
        return data
    run("goblin-light-transitions",goblins)
    def player():
        e,d=setup(orc,"ordinary",(6,1,11,2),hp=20)
        e.submit(command(e))
        return attack(e,d,player_context,None,"standard bearer",False,"evro","orc-01",(1,0),11,5,14,(3,3))
    if not args.goblin_only:run("player-strength-independent",player)
receipt={"sha":SHA,"mode":"preflight" if args.preflight else "live","source_records":[source_info(x) for x in (orc,gob)],
         "provider_requests":len(calls),"results":results,"evidence_path":str(out)}
write(out/"bon_receipt.json",receipt)
emit("BON_RECEIPT",receipt)
sys.exit(0 if all(x["result"]=="Pass" for x in results.values()) and (args.preflight or ("goblin-light-transitions" if args.goblin_only else "player-strength-independent") in results) else 1)
