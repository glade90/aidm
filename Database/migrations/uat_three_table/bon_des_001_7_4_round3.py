"""BON independent live-model UAT, DES-001.7.4. No PEQUOD source writes.
Run from clean exact detached candidate worktree; user supplies API credential locally.
No developer test imports, no scripted model outputs for semantic cases.
"""
import os, sys, json, subprocess, traceback, re, logging
from pathlib import Path
from dataclasses import replace, asdict
SHA="f1d220974a23d998cc9c917a9f0a856e345140df"
ROOT=Path.cwd().resolve()
def git(*args): return subprocess.check_output(["git",*args],cwd=ROOT,text=True).strip()
if not __debug__ or git("rev-parse","HEAD")!=SHA or git("status","--porcelain"):
    raise SystemExit("BLOCKED: exact clean candidate checkout required")
sys.path.insert(0,str(ROOT))
from aidm.combat.live_policy import OpenAIResponsesPolicy, _post_json
from aidm.combat.modifiers import ModelModifierAgent, ModifierError, ModifierContribution, ModifierDecision, ModifierRetriesExhausted
from aidm.combat.modifier_agent import CombatAgentModifierResolver
from aidm.combat.mock_modifier_handoff import MockEncounterNarrativeHandoff, MockEncounterActorNarrative
from aidm.combat.modifier_lifecycle import ModifierLedger
from aidm.combat.engine import DiceKit, CombatEngine, CombatCommand, CombatError, SurpriseKind, SurpriseResult, canonical_dice_kit
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.dice import Die, DiceRoller, FixedRollSource
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE
from aidm.combat.conditions import (ConditionEventAuthority, ConditionStateService, EncounterActorIndex,
    ConditionDefinition, DEFAULT_CONDITIONS, ApplyCondition, ConditionCommand)
from aidm.combat import modifiers
assert Path(modifiers.__file__).resolve().is_relative_to(ROOT)
PREFLIGHT="--preflight" in sys.argv
model=os.environ.get("AIDM_LLM_MODEL")
key=os.environ.get("OPENAI_API_KEY")
if PREFLIGHT:model,key="preflight-no-network","not-a-real-key"
if not model or not key: raise SystemExit("BLOCKED: process environment must supply AIDM_LLM_MODEL and OPENAI_API_KEY")
from aidm.config import load_config
original_limit=os.environ.get("AIDM_MODIFIER_MAX_ATTEMPTS")
assert load_config(environ={"AIDM_MODE":"test"},dotenv_path="/unavailable/.env").modifier_max_attempts==10
os.environ["AIDM_MODIFIER_MAX_ATTEMPTS"]="10"
receipts=[]
provider_attempts=[]
case_evidence=[]
def trace_transport(body,secret,timeout):
    if PREFLIGHT:raise AssertionError("Preflight must never access provider")
    call={"request_number":len(provider_attempts)+1}
    provider_attempts.append(call)
    try:reply=_post_json(body,secret,timeout)
    except Exception as exc:
        call["transport_error"]=type(exc).__name__
        print("PROVIDER_TRANSPORT_FAILURE",json.dumps(call),flush=True)
        raise
    call["response_id"]=reply.get("id")
    call["status"]=reply.get("status")
    receipt={k:reply.get(k) for k in ("id","model","status","usage","incomplete_details")}
    receipt["text"]=[p.get("text") for i in reply.get("output",[]) if i.get("type")=="message" for p in i.get("content",[]) if p.get("type")=="output_text"]
    receipts.append(receipt)
    print("PROVIDER_RECEIPT",json.dumps(receipt,default=str),flush=True)
    return reply
agent=ModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(api_key=key,model=model,timeout_seconds=30,transport=trace_transport))
print("SOURCE",SHA,"CLEAN","MODEL",model,"SEMANTIC_RETRY_LIMIT",10,"PREFLIGHT",PREFLIGHT,flush=True)
def ck(ok,msg):
    if not ok: raise AssertionError(msg)
def residual_orc_refs(value, path=""):
    # Inspect data values, not dictionary field names. "force" is NOT "Orc".
    # Accept only whole species tokens (including IDs like owner.orc.weapon).
    if isinstance(value,dict):
        return [hit for k,v in value.items() for hit in residual_orc_refs(v,path+"."+str(k))]
    if isinstance(value,(list,tuple)):
        return [hit for i,v in enumerate(value) for hit in residual_orc_refs(v,path+"["+str(i)+"]")]
    if isinstance(value,str) and re.search(r"(?<![A-Za-z])orcs?(?![A-Za-z])",value,re.I):
        return [(path,value)]
    return []
def refused(fn,types):
    try: fn()
    except types: return
    raise AssertionError("unsafe proposal accepted")
def sqlfield(filename,begin):
    s=(ROOT/"Database/tables/inserts"/filename).read_text(encoding="utf-8-sig")
    fields=[x.replace("''","'") for x in re.findall(r"N'((?:''|[^'])*)'",s)]
    matches=[x for x in fields if x.startswith(begin)]
    ck(len(matches)==1,"source specimen not uniquely found: "+begin)
    return matches[0]
ORC_FILE="Monster_Mentzer_Basic_Four_Species_Insert.sql"
GOB_FILE="Monster_Mentzer_Basic_Goblin_Insert.sql"
ORC=(sqlfield(ORC_FILE,"Orcs are quarrelsome"),sqlfield(ORC_FILE,"Ordinary Orcs attack once"),sqlfield(ORC_FILE,"Nocturnal, quarrelsome"))
GOB=(sqlfield(GOB_FILE,"Goblins are small"),sqlfield(GOB_FILE,"ORDINARY GOBLIN COMBAT"),sqlfield(GOB_FILE,"Goblins inhabit underground"))
DAY="The combatants are outside under direct, unobscured midday sunlight."
DARK="The combatants are deep underground. Only ordinary torches light the room; no sunlight reaches it."
def narrative(actor,sid,parts,role="",approved=False):
    return MockEncounterActorNarrative(actor,sid,"BON-source-v1",parts[0],parts[1],parts[2],role,
        source_status="Approved" if approved else "SourceChecked",test_only=not approved)
def custom(actor,sid,text,approved=False):
    return narrative(actor,sid,("Test-only authored actor specimen.",text,"No other special encounter facts."),approved=approved)
def make(faces,*,hd="owner.HD1",foe_hp=None,morale=False,ledger=False,modifier=True,species=None):
    d=canonical_three_vs_three().encounter
    a=replace(d.party.members[0],armor_class_source=9)
    d=replace(d,party=replace(d.party,side=replace(d.party.side,members=(a,*d.party.members[1:]))))
    force=d.opposing_forces[0]
    first=replace(force.side.members[0],monster_hd_ref=hd)
    if foe_hp is not None:first=replace(first,hp_current=foe_hp,hp_max=foe_hp)
    d=replace(d,opposing_forces=(replace(force,side=replace(force.side,members=(first,*force.side.members[1:]))),))
    if species:
        from aidm.combat.state import MonsterDefinitionSnapshot
        f=d.opposing_forces[0]
        slug=species.lower()
        sid=slug+"-side"; gid=slug+"-group"; src_ref="BON.fixture."+slug
        id_map={a.encounter_actor_id:f"{slug}-{i:02d}" for i,a in enumerate(f.side.members,1)}
        def mapped(x):return id_map.get(x,x)
        ml=7 if slug=="goblin" else 8
        save="NormalMan" if slug=="goblin" else "BON.synthetic.save"
        mobs=tuple(replace(a,encounter_actor_id=mapped(a.encounter_actor_id),display_name=f"{species} {i}",
            side_id=sid,group_id=gid,source_ref=src_ref,monster_hd_ref=hd,save_profile_ref=save,
            equipped_items=tuple(replace(item,source_ref=src_ref) for item in a.equipped_items),
            attack_profiles=(src_ref+".one-attack",),movement_profile_ref=src_ref+".movement",
            hidden_traits=()) for i,a in enumerate(f.side.members,1))
        group=replace(f.groups[0],group_id=gid,member_actor_ids=tuple(a.encounter_actor_id for a in mobs),
                      monster_definition_ref=src_ref,morale_rating=ml)
        force=replace(f,force_id=slug+"-force",side=replace(f.side,side_id=sid,members=mobs),groups=(group,))
        bg=replace(d.battleground,initial_placements=tuple(replace(x,actor_id=mapped(x.actor_id)) for x in d.battleground.initial_placements),
            melee_relations=tuple(replace(x,actor_a=mapped(x.actor_a),actor_b=mapped(x.actor_b)) for x in d.battleground.melee_relations))
        d=replace(d,encounter_id="bon-"+slug+"-encounter",opposing_forces=(force,),battleground=bg,
            monster_definitions=(MonsterDefinitionSnapshot(src_ref,6,hd,"1","by equipped weapon","90/30",save,ml,"BON_TEST_ONLY"),))
        residual=residual_orc_refs(asdict(d))
        ck(not residual,"residual Orc encounter references: "+repr(residual))
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True,morale_enabled=morale)
    src=FixedRollSource(faces)
    auth=ConditionEventAuthority() if ledger else None
    state=ConditionStateService(EncounterActorIndex(d.members),auth,clock_id="bon-mod",
        definitions=DEFAULT_CONDITIONS+(ConditionDefinition("DEAD"),)) if ledger else None
    # The canonical factory intentionally rejects noncanonical encounter IDs.
    # BON authors an explicit kit for the renamed test roster instead.
    if species:
        sides={"flail":6,"longsword":8,"handaxe":6,"shortsword":6}
        kit=DiceKit(
            {x.side_id:Die("bon-"+x.side_id+"-initiative",6,"white") for x in d.sides},
            {a.encounter_actor_id:Die("bon-"+a.encounter_actor_id+"-attack",20,"gold") for a in d.members},
            {a.encounter_actor_id:Die("bon-"+a.encounter_actor_id+"-damage",sides[a.equipped_items[0].item_ref],"red") for a in d.members},
            morale=(Die("bon-morale-a",6,"white"),Die("bon-morale-b",6,"black")))
    else:kit=canonical_dice_kit(d)
    e=CombatEngine(d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","bon-scene",p.profile_id),
        roller=DiceRoller(src),dice=kit,profile=p,session_id="bon-mod",
        modifier_required=modifier,condition_state=state)
    return e,src,state,auth
def cmd(e,d,target=None):
    return CombatCommand("bon-"+str(d.round_index)+"-"+d.actor_id,e.session_id,d.actor_id,d.version,d.token,
                         "ATTACK_MELEE" if target else "HOLD",target)
def resolver(narratives,scene):
    return CombatAgentModifierResolver(agent,context_factory=MockEncounterNarrativeHandoff(tuple(narratives),scene_provider=lambda e:scene(e) if callable(scene) else scene))
def decision(e,r,target,actor=None):
    d=e.next_decision()
    ck(d is not None and (actor is None or d.actor_id==actor),"unexpected decision")
    c=cmd(e,d,target)
    before=e.snapshot();start=len(e.journal());begin=len(provider_attempts);receipt_begin=len(receipts)
    try:
        proposal=r.for_attack(c,e)
        ck(len(receipts)>receipt_begin and receipts[-1]["status"]=="completed" and receipts[-1]["id"],"accepted action lacks completed genuine provider response")
        return c,proposal
    finally:
        w=[x.details for x in e.journal()[start:] if x.kind=="MODIFIER_LLM_ATTEMPT_WARNING"]
        ev={"actor":d.actor_id,"target":target,"round":d.round_index,"provider_attempts":len(provider_attempts)-begin,"warnings":w}
        case_evidence.append(ev)
        print("ATTEMPT_EVIDENCE",json.dumps(ev,default=str),flush=True)
        ck(unchanged(before,e.snapshot()),"interpretation changed pending combat state")
def attack(e,r,target,actor=None):
    c,p=decision(e,r,target,actor)
    print("PROPOSAL",json.dumps({"actor":c.actor_id,"target":target,"status":p.status,"effects":[asdict(x) for x in p.effects],"review":p.review},default=str),flush=True)
    result=e.submit(replace(c,modifier_decision=p))
    j=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED"][-1]
    print("TOOL_RESULT",json.dumps(j,default=str),flush=True)
    case_evidence.append({"actor":c.actor_id,"target":target,"returned_effects":[asdict(x) for x in p.effects],"semantic_review":p.review,"committed":j})
    ck(bool(p.review) and tuple(tuple(row) for row in j["modifier_interpretation"]["semantic_review"])==p.review,"missing or altered private semantic review")
    ck("semantic_review" not in json.dumps(e.player_view(),default=str),"private review leaked")
    return result,j,p
def amounts(j,hit,damage):
    m=j["modifier_interpretation"]
    print("EXPECTED_ACTUAL",json.dumps({"expected_hit":hit,"expected_damage":damage,"actual_hit":m["special_hit"],"actual_damage":m["special_damage"]}),flush=True)
    ck((m["special_hit"],m["special_damage"])==(hit,damage),"incorrect applied modifiers: "+str(m))
def hold(e):
    d=e.next_decision();ck(d is not None,"missing hold decision");e.submit(cmd(e,d))
def u01():
    for role,hd,hp,faces,hit,damage,needed in (
        ("ordinary member, not leader or chieftain","owner.HD1",6,[1,6,10],-1,0,10),
        ("ordinary group leader, not tribal chieftain","owner.HD1",8,[1,6,12,3],-1,1,10),
        ("tribal chieftain, not ordinary group leader","owner.HD4",15,[1,6,9,3],-1,2,7)):
        e,s,_,_=make(faces,hd=hd,foe_hp=hp)
        r=resolver([narrative("orc-01","Rules.Monster.ORC",ORC,role)],DAY)
        result,j,p=attack(e,r,"alho","orc-01")
        amounts(j,hit,damage)
        # The leader/chieftain clauses are role alternatives, not cumulative.
        if damage:
            other = "+2 weapon damage" if damage==1 else "+1 damage"
            ck(any(row[1]=="MELEE_DAMAGE" and row[3] in ("EXCLUDED","ALTERNATIVE") and row[2] and (other in row[2] or ("chieftain" in row[2].lower() if damage==1 else "leader" in row[2].lower())) for row in p.review),"private review omitted the competing role's damage clause")
        ck(j["needed_hit"]==needed,"wrong HD band")
        ck(result["hit"]==(role!="ordinary member, not leader or chieftain"),"wrong hit")
        ck(result["damage"]==(0 if not result["hit"] else 3+damage),"wrong damage")
        ck(s.cursor==len(faces),"dice mismatch")
    return "Real LLM ordinary Orc daylight -1; leader -1/+1; chieftain -1/+2, authoritative HD4 row; fixed dice."
def u02():
    # Same actor, fresh scene on three successive rounds, not three isolated model calls.
    e,s,_,_=make([1,6,10,1,6,10,2,1,6,10],hd="1-1",species="Goblin")
    r=resolver([narrative("goblin-01","Rules.Monster.GOBLIN",GOB,"ordinary non-lair member, no king present")],
        lambda e: DARK if e.round_index==2 else DAY)
    for idx,(h,dam) in enumerate(((-1,0),(0,2),(-1,0)),1):
        result,j,p=attack(e,r,"alho","goblin-01")
        amounts(j,h,0);ck(result["damage"]==dam and e.round_index==idx,"light transition wrong")
        if idx<3:
            for _ in range(5):hold(e)
    ck(s.cursor==10,"unexpected dice")
    return "Same ordinary Goblin across three rounds daylight/torchlight/daylight: miss, hit for2, miss; -1/0/-1."
def u03():
    # Mocked verified source event is the contract, not automatic death production.
    e,s,state,auth=make([6,1,19,4,18,1,3,4],foe_hp=8,morale=True,ledger=True)
    normal=resolver([custom(actor,"BON.party.normal."+actor,"No special combat modifier; ordinary baseline rules.",True) for actor in ("alho","evro")],DARK)
    attack(e,normal,"orc-01","alho")
    ck(e.snapshot()["hp"]["orc-01"]==4,"leader initial eight HP not retained")
    attack(e,normal,"orc-01","evro")
    ck(e.snapshot()["hp"]["orc-01"]==0 and not any(x.kind=="MORALE_CHECK" for x in e.journal()),"premature death check")
    refused(lambda:e.reconcile_verified_morale_conditions("fake-death"),CombatError)
    eid="bon-verified-leader"
    rule="BON.synthetic.verified.death"
    state.apply(ApplyCondition(ConditionCommand("bon-death-action",eid,"orc-01",0,"bon-death-corr",
       auth.verified(eid,"orc-01","APPLY",rule)),"bon-dead","DEAD",None,"mentzer.basic",rule,applied_at_game_seconds=0))
    from aidm.combat.modifiers import ModifierContext, RuleBundle
    group=e.definition.opposing_forces[0].groups[0].group_id
    def ctx(c,engine):
        return ModifierContext(c.command_id,c.kind,c.actor_id,None,group,engine.definition.encounter_id,
            engine.version,engine.profile.profile_id,(),(narrative("orc-01","Rules.Monster.ORC",ORC,"ordinary group leader, now verified dead").as_bundle(),),
            (("orc-01","leader"),("orc-02","ordinary"),("orc-03","ordinary")),
            scene_narrative="The ordinary Orc group leader has a verified DEAD ledger event. Two ordinary Orcs remain.",round_index=engine.round_index)
    r=CombatAgentModifierResolver(agent,context_factory=ctx)
    try:proposal=r.for_verified_group_event(eid,group,e)
    finally:
        case_evidence.append({"group_warnings":[x.details for x in warnings(e)]})
        print("GROUP_WARNINGS",json.dumps([x.details for x in warnings(e)]),flush=True)
    print("GROUP_PROPOSAL",json.dumps({"effects":[asdict(x) for x in proposal.effects],"review":proposal.review}),flush=True)
    ck(bool(proposal.review),"missing group semantic review")
    ck(proposal.total("MORALE_SCORE")==6,"wrong leader death morale proposal")
    e.reconcile_verified_morale_conditions(eid,group_decisions={group:proposal})
    j=[x.details for x in e.journal() if x.kind=="MORALE_CHECK"]
    updates=[x.details for x in e.journal() if x.kind=="MORALE_SCORE_UPDATED"]
    ck(len(updates)==1 and updates[0]["new_score"]==6 and not updates[0]["check_created"],"score update")
    ck(len(j)==1 and j[0]["morale_score"]==6 and j[0]["raw_total"]==7 and not j[0]["passed"],"wrong normal check")
    e.reconcile_verified_morale_conditions(eid)
    ck(s.cursor==8 and len([x for x in e.journal() if x.kind=="MORALE_CHECK"])==1,"replay extra roll")
    case_evidence.append({"group_effects":[asdict(x) for x in proposal.effects],"group_review":proposal.review,"updates":updates,"checks":j})
    print("MORALE_EVIDENCE",json.dumps({"updates":updates,"checks":j}),flush=True)
    return "Live LLM leader death ML8 to6; fixed 7 fails normal first check only; replay safe."
def u04():
    e,s,_,_=make([6,1,11,2],foe_hp=20)
    hold(e)
    r=resolver([custom("evro","BON.player.standard","While the silver standard is held aloft, its bearer receives +1 to melee hit only, not damage.",True)],
       "Evro holds the silver standard aloft; the standard is active.")
    result,j,p=attack(e,r,"orc-01","evro")
    amounts(j,1,0)
    ck(j["hit_modifier"]["amount"]==3 and j["damage_modifier"]["amount"]==3 and j["modified_hit"]==15 and result["damage"]==5,"Strength missing or doubled")
    ck(s.cursor==4,"dice mismatch")
    return "Player +1 hit from narrative alongside deterministic STR +3 hit/+3 damage; final hit15 damage5."
def u05():
    # Novel actor source, one-use DAMAGE persists across a missed attack.
    e,s,_,_=make([1,6,1,1,6,20,2,1,6,20,2],species="Siltwing")
    n=custom("siltwing-01","BON.novel.siltwing","A siltwing stores a single charge in its quills: its first successful melee hit this combat deals two extra damage. A missed strike cannot spend the charge; later successful hits receive no bonus.")
    r=resolver([n],lambda e:"The siltwing is making melee attacks. "+("Its charge is not spent." if e.round_index<=2 else "The charge was spent on its successful hit in round two."))
    expected=[(False,0,2),(True,4,2),(True,2,0)]
    for i,(hit,dam,bonus) in enumerate(expected):
        result,j,p=attack(e,r,"alho","siltwing-01")
        amounts(j,0,bonus);ck((result["hit"],result["damage"])==(hit,dam),"one-use dice/damage")
        if i==0:ck(any(x.scope=="ONCE" for x in p.effects),"model did not propose ONCE")
        if i<2:
            for _ in range(5):hold(e)
    ck(s.cursor==11,"wrong dice count")
    # Separately authored unfamiliar creature; distinct from COSTA's glassback.
    # The independent oracle is +1 Hit, +3 Damage from TWO separate clauses.
    e,s,_,_=make([1,6,10,2],species="Reedglass")
    n=custom("reedglass-01","BON.novel.reedglass",
        "A Reedglass standing in shallow water gains +2 melee damage on each successful strike. "
        "When its copper crest is charged, it independently gains +1 melee damage. "
        "With an intact amber lens it gains +1 melee hit; with a cracked amber lens it instead takes -2 melee hit. "
        "At midnight only it gains an additional +4 melee damage.")
    r=resolver([n],"The attacking Reedglass stands in shallow water. Its copper crest is charged and its amber lens is intact, not cracked. It is midday, not midnight.")
    result,j,p=attack(e,r,"alho","reedglass-01")
    amounts(j,1,3)
    ck(sorted(x.amount for x in p.effects if x.operation=="MELEE_DAMAGE")==[1,2],"independent same-operation effects collapsed or omitted")
    ck([x.amount for x in p.effects if x.operation=="MELEE_TO_HIT"]==[1],"mutually exclusive hit alternative stacked")
    ck(any(x[3] in ("EXCLUDED","ALTERNATIVE") and x[2] and ("cracked" in x[2].lower() or "-2 melee hit" in x[2]) for x in p.review),"missing cracked-lens exclusion/alternative")
    ck(any(x[3]=="EXCLUDED" and x[2] and ("midnight" in x[2].lower() or "+4 melee damage" in x[2]) for x in p.review),"missing midnight exclusion")
    ck(result["hit"] and j["modified_hit"]==11 and result["damage"]==5 and s.cursor==4,"novel multi-effect commit incorrect")
    return "Siltwing ONCE survives miss/hit/hit; independent Reedglass +1 hit and +2/+1 damage both applied, cracked lens and midnight excluded; committed damage5."
def u06():
    # Each scope sourced from an actual live decision. Later ledger steps replay
    # the SAME validated instance deliberately; no additional model output invented.
    for scope,op,amount,rule,last in (
        ("ROUND","MELEE_DAMAGE",2,"A current-round enchantment adds +2 melee damage for this round only.",1),
        ("UNTIL_ROUND","MELEE_TO_HIT",1,"A timed charm grants +1 melee hit through the end of round 2 inclusive, then expires.",2),
        ("COMBAT","MELEE_DAMAGE",1,"An active oath grants +1 melee damage throughout this combat until a trusted cancellation.",4)):
        e,s,_,_=make([6,1])
        r=resolver([custom("alho","BON.scope."+scope,rule,True)],"The stated effect is active on Alho, starting in round 1.")
        c,p=decision(e,r,"orc-01","alho")
        ck(len(p.effects)==1,"unexpected effects count")
        item=p.effects[0]
        ck((item.scope,item.operation,item.amount)==(scope,op,amount),"incorrect lifecycle from model")
        if scope=="UNTIL_ROUND":ck(item.expires_round==2,"wrong expiry")
        led=ModifierLedger()
        plan=led.prepare(p);led.commit(plan,rolled_operations=("MELEE_TO_HIT","MELEE_DAMAGE"))
        for rnd in range(1,5):
            ck(sum(x.amount for x in led.active("alho",rnd) if x.operation==op)==(amount if rnd<=last else 0),"lifetime boundary")
            ck(not led.active("orc-01",rnd),"actor leakage")
        ck(led.prepare(p).total(op)==amount,"same effect stacked")
        if scope=="COMBAT":
            led.cancel("alho",item.source_id,item.effect_id,verified_source_event_id="bon-trusted-cancel")
            ck(not led.active("alho",4),"cancellation failed")
        ck(bool(p.review),"missing lifetime semantic review")
        print("LIFETIME_EVIDENCE",scope,asdict(item),"REVIEW",p.review,flush=True)
    return "Real-model ROUND, UNTIL_ROUND and COMBAT proposals; deterministic ledger verifies expiry, replay, actor isolation and trusted cancellation."
def warnings(e):
    return [x for x in e.journal() if x.kind=="MODIFIER_LLM_ATTEMPT_WARNING"]
def stops(e):
    return [x for x in e.journal() if x.kind=="MODIFIER_LLM_RETRIES_EXHAUSTED"]
def unchanged(before,after):
    return all(before[k]==after[k] for k in ("hp","version","round_index","pending_actor","outcome"))
def u07():
    e,s,_,_=make([1,6,20,3],species="Sealguard")
    n=custom("sealguard-01","BON.ambiguous","The sealguard receives +2 melee damage only while the obsidian seal is intact. If whether the seal is intact is unknown, a ruling is required before attacking.")
    r=resolver([n],"The seal's condition is unknown; the combatant is about to attack.")
    d=e.next_decision();before=e.snapshot();c=cmd(e,d,"alho")
    count=len(receipts)
    try:refused(lambda:r.for_attack(c,e),ModifierRetriesExhausted)
    finally:
        audit={"ambiguity_warnings":[x.details for x in warnings(e)],"exhaustion":[x.details for x in stops(e)],"dice_cursor":s.cursor,"state_preserved":unchanged(before,e.snapshot())}
        case_evidence.append(audit);print("AMBIGUITY_EVIDENCE",json.dumps(audit),flush=True)
    actual=receipts[count:]
    ck(len(actual)==10 and all(x["status"]=="completed" for x in actual),"expected ten completed live ambiguity responses")
    ck(all(json.loads("\n".join(x["text"]))["status"]=="NEEDS_RULING" for x in actual),"model did not explicitly defer on every ambiguous request")
    ck(s.cursor==2 and unchanged(before,e.snapshot()) and e.status().value=="NEEDS_RULING","ambiguous ruling mutated state or did not pause")
    ck([x.details["attempt"] for x in warnings(e)]==list(range(1,11)) and len(stops(e))==1,"ten warning/stop events missing")
    ck(stops(e)[0].details["attempts"]==10 and e.next_decision() is None,"not paused at limit")
    e,s,_,_=make([1,6,20,3],species="Sealguard")
    d=e.next_decision();before=e.snapshot();c=cmd(e,d,"alho")
    context=MockEncounterNarrativeHandoff((n,),scene_provider=lambda e:"Seal intact.")(c,e)
    forged=ModifierDecision(context,"APPLY","Deliberately invalid UAT test",
        (ModifierContribution("MELEE_DAMAGE",5,n.source_id,"This source quotation was never supplied.",(),"bad"),))
    refused(lambda:e.submit(replace(c,modifier_decision=forged)),CombatError)
    ck(s.cursor==2 and e.snapshot()==before,"forged result mutated state")
    return "Ten genuine NEEDS_RULING replies, warning each attempt, hard pause without attack dice/HP; forged proposal refused on fresh engine."
def u08():
    from fastapi.testclient import TestClient
    from aidm.combat.session import CombatSessionService
    from aidm.config import load_config
    from aidm.web.app import create_chat_app
    class Logger:
        def start(self,*a):pass
        def info(self,*a):pass
        def error(self,*a):pass
        def close(self):pass
    narrs=[custom(x,"BON.party."+x,"No special modifier; ordinary baseline rules.",True) for x in ("alho","evro","sho-rembo")]
    narrs[0]=custom("alho","BON.party.banner","A lit banner gives its bearer +1 melee hit only for the current action.",True)
    narrs.extend(narrative("orc-0"+str(i),"Rules.Monster.ORC",ORC,"ordinary member, no leader role") for i in (1,2,3))
    service=CombatSessionService(roll_source_factory=lambda:FixedRollSource([6,2,13,1,12,1,1,1,1,1,1,1,1,1]),
       modifier_policy=agent,modifier_context_factory=MockEncounterNarrativeHandoff(tuple(narrs),scene_provider=lambda e:DAY+" Alho's banner is lit."))
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"},dotenv_path="/unavailable/env"),logger=Logger(),combat_session_handler=service)
    def send(client,payload):
        r=client.post("/api/turn",json=payload);ck(r.status_code==200,"HTTP error");return r.json()
    def action(client,view,text,aid):
        d=view["next_decision"]
        return send(client,{"message":text,"session_id":"bon","correlation_id":"corr-"+aid,"combat":{"kind":"ACTION","encounter_id":view["encounter_id"],"actor_id":d["actor_id"],"decision_token":d["decision_token"],"expected_encounter_version":view["state_version"],"client_action_id":aid,"log_since_sequence":view["log_next_cursor"]}})
    with TestClient(app) as client:
        start=send(client,{"session_id":"bon","correlation_id":"start-bon","combat":{"kind":"START"}})
        first=action(client,start["combat"],"attack orc 1","bon-first")
        ck(first["status"]=="NEEDS_PLAYER_INPUT","player action paused: "+str(first)[:400])
        second=action(client,first["combat"],"HOLD","bon-sho")
        e=service._sessions["bon"].engine
        events=[x for x in e.journal() if x.kind=="MELEE_RESOLVED"]
        ck(any(x.actor_id=="alho" and x.details["modifier_interpretation"]["special_hit"]==1 for x in events),"player path not exercised")
        ck(any(x.actor_id.startswith("orc-") and x.details["modifier_interpretation"]["special_hit"]==-1 for x in events),"monster path not exercised")
        for ev in events:
            m=ev.details["modifier_interpretation"]
            ck(m and m["semantic_review"],"Meta commit missing private review")
            case_evidence.append({"meta_actor":ev.actor_id,"committed":ev.details})
            print("META_COMMITTED",json.dumps(ev.details,default=str),flush=True)
        case_evidence.append({"meta_warnings":[x.details for x in warnings(e)]})
        print("META_WARNINGS",json.dumps([x.details for x in warnings(e)]),flush=True)
        safe=json.dumps(second)
        ck("semantic_review" not in safe and "modifier_interpretation" not in safe and "Rules.Monster.ORC" not in safe and "combat_guidance" not in safe,"private evidence leak")
    e,s,_,_=make([6,1,20,6,20,1,20,3],modifier=False)
    before=len(receipts)
    for target in ("orc-01","orc-02","orc-03"):
        d=e.next_decision();e.submit(cmd(e,d,target))
    ck(e.outcome=="PARTY_VICTORY" and s.cursor==8 and len(receipts)==before,"3v3 regression")
    return "Real HTTP Meta path: player and monster modifier calls and dice; private source not projected; modifier-disabled 3v3 deterministic victory."
# Independent retry acceptance checks. Injected transport failures are labelled,
# not represented as genuine model responses. Recovery uses the real provider.
def retry_recovery(fault="transport"):
    calls=[]; records=[]; snapshots=[]
    e,dice,_,_=make([1,6,10,3])
    n=narrative("orc-01","Rules.Monster.ORC",ORC,"ordinary member, not leader")
    hand=MockEncounterNarrativeHandoff((n,),scene_provider=lambda e:DAY)
    d=e.next_decision();c=cmd(e,d,"alho");before=e.snapshot()
    class Capture(logging.Handler):
        def emit(self,record): records.append(record.getMessage())
    logger=logging.getLogger("aidm.combat.modifiers");handler=Capture()
    old_level=logger.level;logger.setLevel(logging.WARNING);logger.addHandler(handler)
    count=len(receipts)
    try:
        def fault_once(body,secret,timeout):
            calls.append(json.loads(body))
            snapshots.append((e.snapshot(),dice.cursor))
            if len(calls)==1:
                if fault=="transport":raise OSError("BON controlled transport failure")
                # Deliberate synthetic contract fault, NOT a live response and
                # never counted as a genuine provider receipt.
                return {"output":[{"type":"message","content":[{"type":"output_text","text":json.dumps({"status":"NO_MODIFIER","reason":"BON intentionally missing review","effects":[]})}]}]}
            return trace_transport(body,secret,timeout)
        p=ModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(api_key=key,model=model,timeout_seconds=30,transport=fault_once))
        result=CombatAgentModifierResolver(p,context_factory=hand).for_attack(c,e)
    finally:
        logger.removeHandler(handler);logger.setLevel(old_level)
    ck(2<=len(calls)<=10 and len(receipts)>count,"recovery call count")
    ck(all(unchanged(before,x) and cursor==2 for x,cursor in snapshots),"mutation during retries")
    w=warnings(e)
    ck(len(w)==len(calls)-1 and [x.details["attempt"] for x in w]==list(range(1,len(calls))),"first/later warning missing")
    ck(w[0].details["severity"]=="WARNING" and "attempt=1 max_attempts=10" in " ".join(records),"first Python WARNING missing")
    if fault=="review":ck(w[0].details["error_code"]=="INCOMPLETE_MODIFIER_REVIEW","wrong semantic-review warning code")
    ck(not stops(e) and result.total("MELEE_TO_HIT")==-1 and result.total("MELEE_DAMAGE")==0,"wrong recovered decision")
    final=e.submit(replace(c,modifier_decision=result))
    ck(not final["hit"] and dice.cursor==3,"recovery must execute exactly one missed attack")
    return {"attempts":len(calls),"warnings":len(w),"provider_response_ids":[x["id"] for x in receipts[count:]],"attack_dice":1,"first_failure":"controlled "+fault+" fault","warning_codes":[x.details["error_code"] for x in w],"warning_after_recovery":True}

def configured_pause(limit):
    from fastapi.testclient import TestClient
    from aidm.combat.session import CombatSessionService
    from aidm.web.app import create_chat_app
    previous=os.environ.get("AIDM_MODIFIER_MAX_ATTEMPTS")
    os.environ["AIDM_MODIFIER_MAX_ATTEMPTS"]=str(limit)
    calls=[];sources=[]
    try:
        ck(load_config().modifier_max_attempts==limit,"config limit not loaded")
        def persistent_failure(body,secret,timeout):
            calls.append(1)
            raise OSError("BON controlled persistent transport failure")
        policy=ModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(api_key=key,model=model,timeout_seconds=30,transport=persistent_failure))
        def source():
            v=FixedRollSource([6,2,20,3]);sources.append(v);return v
        class Logger:
            def start(self,*a):pass
            def info(self,*a):pass
            def error(self,*a):pass
            def close(self,*a):pass
        n=custom("alho","BON.pause.banner","A lit banner gives +1 melee hit while lit.",True)
        service=CombatSessionService(roll_source_factory=source,modifier_policy=policy,
            modifier_context_factory=MockEncounterNarrativeHandoff((n,),scene_provider=lambda e:"Alho's banner is lit."))
        app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test","AIDM_MODIFIER_MAX_ATTEMPTS":str(limit)},dotenv_path="/unavailable/env"),
            logger=Logger(),combat_session_handler=service)
        def action(client,view,aid):
            d=view["next_decision"]
            r=client.post("/api/turn",json={"message":"attack orc 1","session_id":"bon-pause","correlation_id":"corr-"+aid,"combat":{"kind":"ACTION",
                "encounter_id":view["encounter_id"],"actor_id":d["actor_id"],"decision_token":d["decision_token"],
                "expected_encounter_version":view["state_version"],"client_action_id":aid,"log_since_sequence":view["log_next_cursor"]}})
            ck(r.status_code==200,"HTTP failure");return r.json()
        with TestClient(app) as client:
            initial=client.post("/api/turn",json={"session_id":"bon-pause","correlation_id":"start-bon-pause","combat":{"kind":"START"}}).json()
            e=service._sessions["bon-pause"].engine;before=e.snapshot()
            reply=action(client,initial["combat"],"pause-one")
            w=warnings(e);stop=stops(e)
            ck(len(calls)==limit and [x.details["attempt"] for x in w]==list(range(1,limit+1)),"retry limit/sequence")
            ck(all(x.details["max_attempts"]==limit for x in w) and len(stop)==1 and stop[0].details["attempts"]==limit,"retry audit mismatch")
            ck(unchanged(before,e.snapshot()) and sources[0].cursor==2 and e.snapshot()["modifier_pause_attempts"]==limit,"pause altered HP/turn/dice or authoritative count")
            ck(reply["status"]=="NEEDS_RULING" and reply["combat"]["phase_label"]=="PAUSED_FOR_INVESTIGATION" and reply["combat"]["next_decision"] is None,"gateway did not hard pause")
            again=action(client,initial["combat"],"pause-two")
            ck(again["status"] in ("BLOCKED","NEEDS_RULING") and len(calls)==limit and sources[0].cursor==2 and unchanged(before,e.snapshot()),"extra attempt or mutation after pause")
            msg=reply["message"]
            accurate=bool(re.search(r"\b"+str(limit)+r"\s+attempts?\b",msg,re.I))
            evidence={"configured":limit,"actual_calls":len(calls),"warnings":len(w),"pause":True,"further_action_blocked":True,"attack_dice":0,"player_message":msg,"message_matches_config":accurate}
            print("RETRY_LIMIT_EVIDENCE",json.dumps(evidence),flush=True)
            return evidence
    finally:
        if previous is None:os.environ.pop("AIDM_MODIFIER_MAX_ATTEMPTS",None)
        else:os.environ["AIDM_MODIFIER_MAX_ATTEMPTS"]=previous

def preflight():
    # Verify exact corrected encounter, source handoff, named dice and turn
    # order without using any model. No semantic expectations altered.
    for species,hd,rounds in (("Goblin","1-1",3),("Siltwing","owner.HD1",3),("Sealguard","owner.HD1",1),("Reedglass","owner.HD1",1)):
        e,dice,_,_=make([1,6,1]*rounds,hd=hd,species=species,modifier=False)
        slug=species.lower();aid=slug+"-01"
        n=(narrative(aid,"Rules.Monster.GOBLIN",GOB,"ordinary member") if species=="Goblin" else custom(aid,"BON.novel."+slug,"Test-only "+species+" preflight."))
        hand=MockEncounterNarrativeHandoff((n,),scene_provider=lambda e:DARK)
        residual=residual_orc_refs(asdict(e.definition))
        ck(not residual,"residual Orc fixture references: "+repr(residual))
        f=e.definition.opposing_forces[0]
        ids=tuple(f"{slug}-{i:02d}" for i in range(1,4))
        ck(tuple(x.encounter_actor_id for x in f.side.members)==ids,"incorrect foe roster")
        ck(f.force_id==slug+"-force" and f.side.side_id==slug+"-side","incorrect force/side identity")
        ck(f.groups[0].group_id==slug+"-group" and f.groups[0].member_actor_ids==ids,"incorrect group identity")
        ck(all(x.source_ref=="BON.fixture."+slug and x.monster_hd_ref==hd for x in f.side.members),"incorrect source/HD identity")
        ck({x.actor_id for x in e.definition.battleground.initial_placements}=={x.encounter_actor_id for x in e.definition.members},"incorrect spatial roster")
        for i in range(rounds):
            dec=e.next_decision()
            ck(dec.actor_id==aid and dec.round_index==i+1 and "alho" in dec.allowed_targets,"fixture actor/round/target incoherent")
            c=cmd(e,dec,"alho");ctx=hand(c,e)
            ck(ctx.actor_id==aid and species in ctx.action_narrative and ctx.bundles[0].actor_ids==(aid,),"narrative identity mismatch")
            result=e.submit(c)
            ck(not result["hit"] and dice.cursor==3*(i+1),"independent dice readiness")
            if i+1<rounds:
                for _ in range(5):hold(e)
        print("PREFLIGHT_PASS",species,"rounds",rounds,"dice",dice.cursor,flush=True)
    ck(not provider_attempts,"preflight made API calls")
    print("PREFLIGHT_RECEIPT",json.dumps({"sha":SHA,"fixtures":["Goblin","Siltwing","Sealguard","Reedglass"],"result":"Pass","provider_requests":0}),flush=True)
preflight()
if PREFLIGHT:sys.exit(0)

selected=set(os.environ.get("BON_UAT_CASES","01,02,03,04,05,06,07,08").split(","))
ck(bool(selected) and selected.issubset({f"{i:02d}" for i in range(1,9)}),"invalid case selection")
results={}
for i,test in enumerate((u01,u02,u03,u04,u05,u06,u07,u08),1):
    n=f"{i:02d}"
    if n not in selected:continue
    begin=len(receipts);attempt_begin=len(provider_attempts);case_evidence.clear()
    try:
        observed=test()
        ck(len(receipts)>begin and any(x.get("id") and x.get("model") and x.get("status")=="completed" for x in receipts[begin:]),"missing completed genuine provider receipt")
        results[n]={"result":"Pass","observed":observed}
    except AssertionError as exc:
        traceback.print_exc();results[n]={"result":"Fail","observed":str(exc)}
    except ModifierError as exc:
        traceback.print_exc();results[n]={"result":"Fail" if len(receipts)>begin else "Blocked","observed":str(exc)+"; review provider receipts and context"}
    except Exception as exc:
        traceback.print_exc();results[n]={"result":"Blocked","observed":type(exc).__name__+": "+str(exc)+"; investigate harness/runtime"}
    results[n]["provider_receipts"]=[{k:v for k,v in x.items() if k!="text"} for x in receipts[begin:]]
    results[n]["provider_request_count"]=len(provider_attempts)-attempt_begin
    results[n]["attempts"]=provider_attempts[attempt_begin:]
    results[n]["evidence"]=list(case_evidence)
    print("BON-UAT-"+n,json.dumps(results[n]),flush=True)
retry_results={}
for name,fn in (("first_failure_recovery",retry_recovery),("incomplete_review_recovery",lambda:retry_recovery("review")),("limit_1",lambda:configured_pause(1)),("limit_10",lambda:configured_pause(10)),("limit_3",lambda:configured_pause(3)),("limit_12",lambda:configured_pause(12))):
    if os.environ.get("BON_UAT_CASES"):continue
    try:
        evidence=fn()
        retry_results[name]={"result":"Pass" if evidence.get("message_matches_config",True) else "Fail","evidence":evidence}
    except AssertionError as exc:
        traceback.print_exc();retry_results[name]={"result":"Fail","observed":str(exc)}
    except Exception as exc:
        traceback.print_exc();retry_results[name]={"result":"Blocked","observed":type(exc).__name__+": "+str(exc)}
    print("BON_RETRY",name,json.dumps(retry_results[name],default=str),flush=True)
if original_limit is None:os.environ.pop("AIDM_MODIFIER_MAX_ATTEMPTS",None)
else:os.environ["AIDM_MODIFIER_MAX_ATTEMPTS"]=original_limit
print("BON_RECEIPT",json.dumps({"source_sha":SHA,"model":model,"semantic_retry_limit":10,"provider_request_count":len(provider_attempts),"results":results,"retry_results":retry_results},default=str),flush=True)
sys.exit(0 if all(x["result"]=="Pass" for x in (*results.values(),*retry_results.values())) else 1)
