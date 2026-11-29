"""BON independent DES-001.5.1 acceptance harness. No SQL or live LLM.
Run from a clean detached checkout of the exact merged main SHA.
Independent fixtures/assertions; does not call COSTA's tests.
"""
import json, subprocess, sys, traceback
from pathlib import Path
from dataclasses import replace

SHA = "36591313424f2fed5306fccb842bba0300f16f2b"
root = Path.cwd().resolve()
def git(*args):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()
if not __debug__ or git("rev-parse","HEAD") != SHA or git("status","--porcelain"):
    raise SystemExit("BLOCKED: need exact clean SHA and enabled assertions")
sys.path.insert(0,str(root))
from aidm.combat import morale
from aidm.combat.morale import MoraleActor, MoraleSubject, MoraleSubjectType as Kind, MoraleProcessor, MoraleError
from aidm.combat.dice import Die, DiceRoller, FixedRollSource, FixedRollsExhausted
from aidm.combat.engine import CombatEngine, CombatCommand, CombatError, SurpriseResult, SurpriseKind, canonical_dice_kit
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE
from aidm.combat.state import Origin
from aidm.combat.conditions import (ConditionEventAuthority, ConditionStateService, EncounterActorIndex,
    ConditionDefinition, DEFAULT_CONDITIONS, ApplyCondition, ConditionCommand)
assert Path(morale.__file__).resolve().is_relative_to(root)
print("SOURCE",SHA,"CLEAN",flush=True)

def check(value, label):
    if not value:
        raise AssertionError(label)
def refuses(fn, error):
    try: fn()
    except error: return
    raise AssertionError("expected refusal: "+error.__name__)
def a(i, hp=12, *, origin="CREATURE", dead=False, sleep=False):
    return MoraleActor(i,origin,12,hp,("DEAD",) if dead else ("ASLEEP",) if sleep else (),dead)
def baseline():
    return (a("hero",origin="CHARACTER"),a("g1"),a("g2"),a("g3"),a("g4"),a("hire",origin="NPC"))
def processor(kind, ids, ml, faces):
    src=FixedRollSource(faces)
    sub=MoraleSubject("bon-subject",kind,ids,ml,"BON.synthetic.source.fixture")
    return MoraleProcessor((sub,),baseline(),roller=DiceRoller(src),
                           dice=(Die("bon-a",6,"white"),Die("bon-b",6,"black"))),src
def observe(p,key,**changes):
    return p.observe(key,tuple(changes.get(x.actor_id,x) for x in baseline()))
def checks(events):
    return [x for x in events if x.kind=="MORALE_CHECK"]
def one(events, trigger, raw, adjusted, passed):
    c=checks(events)
    check(len(c)==1,"exactly one check")
    d=c[0].details
    check(c[0].trigger_id==trigger,"wrong trigger")
    check((d["raw_total"],d["adjusted_total"],d["passed"])==(raw,adjusted,passed),"wrong morale arithmetic")
    check(sum(x["face"] for x in d["dice"])==raw,"raw faces")
    return d
def print_event(label, details):
    print(label,json.dumps(details,sort_keys=True,default=str),flush=True)

def u01():
    p,s=processor(Kind.SINGLE_MONSTER,("g1",),7,[3,4,4,4])
    check(observe(p,"unwounded")==() and s.cursor==0,"no premature check")
    first=observe(p,"wound",g1=a("g1",11))
    d=one(first,"FIRST_DAMAGE",7,7,True)
    check(observe(p,"wound",g1=a("g1",11))==first and s.cursor==2,"replay rerolled")
    check(observe(p,"above-quarter",g1=a("g1",4))==(),"above quarter")
    second=observe(p,"quarter",g1=a("g1",3))
    one(second,"QUARTER_HP",8,8,False)
    check([e.kind for e in second]==["MORALE_CHECK","WITHDRAWAL_INTENT","ESCAPED"],"failed check sequence")
    check(p.check_count("bon-subject")==2 and s.cursor==4,"two checks")
    for ml in (2,12):
        q,t=processor(Kind.SINGLE_MONSTER,("g1",),ml,[])
        observe(q,"wound",g1=a("g1",11)); observe(q,"quarter",g1=a("g1",3))
        check(t.cursor==0 and not checks(q.journal()),"endpoint rolled")
        check(("g1" in q.escaped_actor_ids)==(ml==2),"endpoint disposition")
    print_event("solo-first",d)
    print_event("solo-second",second[0].details)
    return "ML7 equality passes; quarter 3/12 fails on 8; endpoints no dice; replay exactly once."

def u02():
    ids=("g1","g2","g3","g4")
    for label,changes,modifier,adjusted in (
        ("pc-only",{"hero":a("hero",0,origin="CHARACTER",dead=True)},-2,8),
        ("both",{"hero":a("hero",0,origin="CHARACTER",dead=True),"g1":a("g1",0,dead=True)},-1,9),
        ("monster",{"g1":a("g1",0,dead=True)},0,10)):
        p,s=processor(Kind.MONSTER_GROUP,ids,8,[5,5])
        check(observe(p,"hp-zero",g1=a("g1",0))==() and s.cursor==0,"HP0 invented death")
        # Keep HP-zero incapacitation unless an actual verified death is supplied.
        changes.setdefault("g1",a("g1",0))
        ev=observe(p,"actual-death",**changes)
        d=one(ev,"FIRST_DEATH_EITHER_SIDE",10,adjusted,adjusted<=8)
        check(sum(x["amount"] for x in d["modifiers"])==modifier,"PC death modifier")
        check(s.cursor==2 and p.check_count("bon-subject")==1,"first trigger count")
        check(observe(p,"actual-death",**changes)==ev and s.cursor==2,"death replay")
        print_event(label,d)
    # Actual engine receives an explicitly verified DEAD ledger event after HP0.
    e,s,ledger,authority=engine([6,2,19,2,3,4], hp=(1,4,3), ledger=True)
    act(e,"orc-01")
    check(e.snapshot()["hp"]["orc-01"]==0 and not checks(e.journal()),"engine fabricated death")
    refuses(lambda:e.reconcile_verified_morale_conditions("forged"),CombatError)
    publish(ledger,authority,"orc-01","DEAD","bon-death")
    e.reconcile_verified_morale_conditions("bon-death")
    d=checks(e.journal())
    check(len(d)==1 and d[0].details["trigger_id"]=="FIRST_DEATH_EITHER_SIDE" and d[0].details["raw_total"]==7 and s.cursor==6,"verified DEAD integration")
    e.reconcile_verified_morale_conditions("bon-death")
    check(len(checks(e.journal()))==1 and s.cursor==6,"engine death replay")
    print_event("engine-verified-death",d[0].details)
    return "Standalone PC-only -2, simultaneous PC+monster -1, monster-only 0; engine verified DEAD seam and replay. DEAD supplied by trusted synthetic fixture, not auto-created by combat."

def u03():
    p,s=processor(Kind.MONSTER_GROUP,("g1","g2","g3","g4"),7,[2,5,4,4])
    first=observe(p,"one-dead",g1=a("g1",0,dead=True))
    one(first,"FIRST_DEATH_EITHER_SIDE",7,7,True)
    check(observe(p,"one-of-four",g1=a("g1",0,dead=True),g2=a("g2",1))==() and s.cursor==2,"below half")
    second=observe(p,"half",g1=a("g1",0,dead=True),g2=a("g2",sleep=True))
    d=one(second,"HALF_GROUP_UNAVAILABLE",8,8,False)
    check(d["original_actor_count"]==4 and s.cursor==4,"original count")
    # Actual engine: one HP0 + second ASLEEP out of three -> half threshold.
    e,t,ledger,authority=engine([5,2,18,2,4,5],hp=(1,4,3),ledger=True)
    act(e,"orc-01")
    check(not checks(e.journal()) and t.cursor==4,"one of three below half")
    publish(ledger,authority,"orc-02","ASLEEP","bon-sleep")
    e.reconcile_verified_morale_conditions("bon-sleep")
    c=checks(e.journal())
    check(len(c)==1 and c[0].details["trigger_id"]=="HALF_GROUP_UNAVAILABLE" and c[0].details["original_actor_count"]==3 and t.cursor==6,"ASLEEP half threshold")
    check(e.outcome=="PARTY_VICTORY","withdrawal terminal")
    print_event("four-group",d);print_event("engine-asleep",c[0].details)
    return "1/4 below threshold; 2/4 unavailable includes ASLEEP; actual engine trusted sleep ledger with 2/3 threshold."

def u04():
    p,s=processor(Kind.RETAINER,("hire",),7,[4,4])
    event=p.inspect_retainer_order("order","bon-subject")
    check(event.details["predicate_source"]=="MOCKED_FALSE" and not event.details["fires"] and not event.details["first_check_consumed"],"danger mock")
    check(p.inspect_retainer_order("order","bon-subject")==event and s.cursor==0,"danger rerolled")
    check(observe(p,"above-quarter",hire=a("hire",4,origin="NPC"))==(),"premature retainer")
    ev=observe(p,"quarter",hire=a("hire",3,origin="NPC"))
    d=one(ev,"QUARTER_HP",8,8,False)
    check(d["check_number"]==2 and p.check_count("bon-subject")==1,"retainer second")
    check("hire" in p.escaped_actor_ids and s.cursor==2,"retainer escape")
    # Engine retainer: source-approved synthetic employer ML; existing NPC loadout.
    e,t,_,_=engine([2,6,20,6,4,5],retainer=True)
    advisory=e.inspect_retainer_danger_order("bon-order","bon-hire")
    check(advisory["predicate_source"]=="MOCKED_FALSE" and t.cursor==0,"engine danger")
    dec=e.next_decision()
    check(dec.actor_id=="orc-01","opponents act first")
    command(e,dec,"ATTACK_MELEE","evro")
    check(e.snapshot()["hp"]["evro"]==2,"retainer quarter HP")
    check(len(checks(e.journal()))==1 and checks(e.journal())[0].details["check_number"]==2,"engine retainer")
    check("evro" not in e.next_decision().allowed_targets and t.cursor==6,"escaped retainer target")
    print_event("retainer",d)
    return "Danger MOCKED_FALSE, zero dice; quarter HP second check triggers; actual escaped retainer excluded from next targets."

def engine(faces, *, hp=(6,4,3), enabled=True, ledger=False, retainer=False):
    definition=canonical_three_vs_three().encounter
    force=definition.opposing_forces[0]
    members=tuple(replace(m,hp_current=h) for m,h in zip(force.side.members,hp,strict=True))
    definition=replace(definition,opposing_forces=(replace(force,side=replace(force.side,members=members)),))
    subjects=()
    if retainer:
        party=definition.party
        members=tuple(replace(m,origin=Origin.NPC,source_ref="BON.retainer") if m.encounter_actor_id=="evro" else m for m in party.members)
        definition=replace(definition,party=replace(party,side=replace(party.side,members=members)))
        subjects=(MoraleSubject("bon-hire",Kind.RETAINER,("evro",),7,"BON.employer.morale"),)
    authority=ConditionEventAuthority() if ledger else None
    state=ConditionStateService(EncounterActorIndex(definition.members),authority,clock_id="bon-clock",
        definitions=DEFAULT_CONDITIONS+(ConditionDefinition("DEAD"),)) if ledger else None
    profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True,morale_enabled=enabled)
    surprise=SurpriseResult(SurpriseKind.NONE,definition.encounter_id,"ENCOUNTER_AGENT","bon-scene",profile.profile_id)
    source=FixedRollSource(faces)
    e=CombatEngine(definition,surprise=surprise,roller=DiceRoller(source),dice=canonical_dice_kit(definition),
                   profile=profile,session_id="bon-morale",condition_state=state,morale_subjects=subjects)
    return e,source,state,authority

def publish(state,authority,actor,code,key):
    rule="BON.synthetic.verified."+code
    state.apply(ApplyCondition(ConditionCommand(key+"-action",key,actor,0,key+"-correlation",
        authority.verified(key,actor,"APPLY",rule)),key+"-instance",code,None,"mentzer.basic",rule,
        applied_at_game_seconds=0,expiry_at_game_seconds=None))

def command(e,dec,kind,target=None):
    cmd=CombatCommand("bon."+str(dec.round_index)+"."+dec.actor_id,e.session_id,dec.actor_id,dec.version,dec.token,kind,target)
    return cmd,e.submit(cmd)
def act(e,target=None):
    dec=e.next_decision()
    check(dec is not None,"decision unexpectedly absent")
    return command(e,dec,"ATTACK_MELEE" if target else "HOLD",target)

def u05():
    e,s,_,_=engine([6,2,19,2,14,2,5,4],hp=(1,1,3))
    act(e,"orc-01")
    check(not checks(e.journal()),"premature morale")
    cmd,_=act(e,"orc-02")
    c=checks(e.journal())
    check(len(c)==1 and c[0].details["raw_total"]==9 and not c[0].details["passed"],"failed half-group morale")
    kinds=[x.kind for x in e.journal()]
    check(kinds.count("WITHDRAWAL_INTENT")==kinds.count("ESCAPED")==1 and kinds.index("WITHDRAWAL_INTENT")<kinds.index("ESCAPED"),"escape sequence")
    check(e.outcome=="PARTY_VICTORY" and e.snapshot()["hp"]["orc-03"]==3,"withdrawal changes HP or outcome")
    view=next(x for x in e.player_view()["actors"] if x["actor_id"]=="orc-03")
    check(view["withdrawn"] and not view["defeated"] and "hp_current" not in view and "morale_score" not in view,"public escape projection")
    check(e.next_decision() is None and s.cursor==8,"terminal no action")
    refuses(lambda:e.submit(cmd),CombatError)
    check(s.cursor==8 and len(checks(e.journal()))==1,"duplicate action")
    for kw in ({"escape_available":False},{"pursuit_allowed":True}):
        refuses(lambda:MoraleSubject("bad",Kind.SINGLE_MONSTER,("g1",),7,"BON",**kw),MoraleError)
    print_event("escape",c[0].details)
    return "Engine failed group check; escape not death, HP unchanged for survivor, no action/replay or illegal withdrawal context."

def u06():
    e,s,_,_=engine([4,4,19,2,14,2,5,4],hp=(1,1,3))
    act(e,"orc-01");act(e,"orc-02")
    check(not checks(e.journal()) and e.snapshot()["hp"]["orc-01"]==1,"premature tied exchange")
    for _ in range(4):act(e)
    check(not checks(e.journal()),"premature tied HOLD")
    check(e.next_decision() is None,"terminal tied exchange")
    kinds=[x.kind for x in e.journal()]
    check(kinds.count("SIMULTANEOUS_EXCHANGE_COMMITTED")==1 and kinds.count("MORALE_CHECK")==1 and kinds.index("SIMULTANEOUS_EXCHANGE_COMMITTED")<kinds.index("MORALE_CHECK") and s.cursor==8,"tie sequence")
    # Missing second morale face: no invented roll; committed damage remains.
    e,t,_,_=engine([6,2,19,2,14,2,5],hp=(1,1,3))
    act(e,"orc-01");act(e,"orc-02")
    check(not checks(e.journal()) and t.cursor==6 and e.snapshot()["hp"]["orc-02"]==0,"atomic missing morale dice")
    check(any(x.kind=="MORALE_SOURCE_UNAVAILABLE" for x in e.journal()) and e.next_decision() is None and e.outcome is None,"missing dice did not pause")
    # Independent 3v3 actual complete battle, different fixed dice from developer tests.
    e,t,_,_=engine([6,1,20,6,20,1,20,3],enabled=False)
    for target in ("orc-01","orc-02","orc-03"):act(e,target)
    check(e.outcome=="PARTY_VICTORY" and e.next_decision() is None and t.cursor==8,"3v3 outcome")
    check(e.snapshot()["hp"]=={"alho":8,"evro":8,"sho-rembo":9,"orc-01":0,"orc-02":0,"orc-03":0},"3v3 final HP")
    check(not checks(e.journal()) and not any(x.kind=="ESCAPED" for x in e.journal()),"disabled morale consumed dice")
    return "Tied exchange committed before check; missing 2d6 pair safely pauses without fake morale; original 3v3 full deterministic victory without morale."

results={}
for n,test in enumerate((u01,u02,u03,u04,u05,u06),1):
    key=f"{n:02d}"
    try:
        observed=test()
        results[key]={"result":"Pass","observed":observed}
    except AssertionError as exc:
        traceback.print_exc()
        results[key]={"result":"Fail","observed":str(exc)}
    except Exception as exc:
        traceback.print_exc()
        results[key]={"result":"Blocked","observed":type(exc).__name__+": "+str(exc)+"; investigate harness or implementation"}
    print("BON-UAT-"+key,results[key]["result"],results[key]["observed"],flush=True)
print("BON_RECEIPT",json.dumps({"source_sha":SHA,"results":results}),flush=True)
sys.exit(0 if all(x["result"]=="Pass" for x in results.values()) else 1)
