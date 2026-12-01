"""BON shared B1 selector/fixture UAT — actual approved rows, scripted model, fixed dice.
Owner SELECT only; live dedicated-reader and real LLM phases are separate.
"""
import json, subprocess, sys
from pathlib import Path
SHA="3cdb317144b8b87ef2e33e950a844c3a1de79f8c"
root=Path.cwd()
def git(*a):
    return subprocess.check_output(["git",*a],cwd=root,text=True).strip()
if not __debug__ or git("rev-parse","HEAD")!=SHA or git("status","--porcelain","--untracked-files=no"):
    raise SystemExit("BLOCKED: clean exact DAVOS candidate required")
sys.path.insert(0,str(root))
import pyodbc
from fastapi.testclient import TestClient
from aidm.b1_live import prepare_reviewed_battles
from aidm.catalogue import SqlServerReader
from aidm.combat.dice import FixedRollSource
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.modifiers import ModelModifierAgent
from aidm.combat.rules_reference import PrototypeReferenceProvider
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import FakeLogger, act, log
from aidm.test.test_battle_registry import turn
from aidm.config import load_config
from aidm.web.app import create_chat_app
# Independent BON-approved source/loadout oracle, not read from fixture generator.
expected={"S12":([13,7,6,3],"2",5,8,1),
          "S15":([9,8,6,4,3],"1+1",6,8,0),
          "S16":([7,5,4,3,3,3,2,1],"1-1",6,7,0),
          "S20":([7,5,4,2],"1",6,8,0),
          "S25":([6,5,5,4,3,2],"1-1",6,7,0)}
cfg=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
opens=[]
sealed=False
def connection():
    assert not sealed,"Unexpected SQL after bootstrap"
    opens.append(1)
    return pyodbc.connect("DRIVER={ODBC Driver 17 for SQL Server};SERVER=PEQUOD;DATABASE=DnD;Trusted_Connection=yes;",timeout=5,autocommit=False)
chart,results=prepare_reviewed_battles(SqlServerReader(connection),cfg)
assert chart.approved and len(chart.rolls)==224
assert {r.source_id for r in results}==set(expected)
for r in results:
    print("BON-READY",r.source_id,r.status,",".join(r.blockers),flush=True)
    assert r.status=="READY" and r.fixture is not None
fixtures=tuple(r.fixture for r in results)
by_id={f.source_id:f for f in fixtures}
sealed=True
bootstrap_count=len(opens)
all_foes=set()
def rolls_in(obj):
    if isinstance(obj,dict):
        if "attack_face" in obj and "damage_total" in obj:yield obj
        for v in obj.values():yield from rolls_in(v)
    elif isinstance(obj,list):
        for v in obj:yield from rolls_in(v)
for sid,(hp,hd,ac,ml,bonus) in expected.items():
    f=by_id[sid]
    foes=f.definition.opposing_forces[0].side.members
    ids={a.encounter_actor_id for a in foes}
    assert not all_foes.intersection(ids)
    all_foes.update(ids)
    assert [a.hp_current for a in foes]==hp
    assert all(a.hp_max==a.hp_current and a.monster_hd_ref==hd and a.armor_class_source==ac and a.equipped_items[0].item_ref=="shortsword" for a in foes)
    assert f.definition.opposing_forces[0].groups[0].morale_rating==ml
    assert f.profile.morale_enabled and f.hit_chart is chart
    provider=PrototypeReferenceProvider(chart)
    for a,expected_id,p_hp,p_ac,weapon,sides in zip(f.definition.party.members,("alho","evro","sho-rembo"),(8,8,9),(3,2,1),("flail","longsword","handaxe"),(8,8,6)):
        assert a.encounter_actor_id==expected_id and a.hp_current==p_hp
        assert provider.effective_ac(a,f.profile)[0]==p_ac
        assert a.equipped_items[0].item_ref==weapon and provider.weapon(weapon,f.profile).sides==sides
    seen=[]
    def transport(body,key,timeout):
        ctx=json.loads(json.loads(body)["input"])
        seen.append(ctx)
        rule=ctx["authoritative_rules"][0]
        # Scripted model oracle only. Independent live interpretation tested later.
        # The actor's approved rule bundle is authoritative; Gnoll source guidance
        # contains the damage bonus. Party and ordinary non-Gnolls get no bonus.
        text=rule["rules"].lower()
        damage=[{"amount":1,"source_id":rule["source_id"],"reason":"BON scripted Gnoll damage bonus","duration":"ACTION"}] if sid=="S12" and "+1" in text and "damage" in text else []
        resp={"status":"OK","reason":"","hit_modifiers":[],"damage_modifiers":damage}
        return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(resp)}]}]}
    policy=ModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(api_key="fake",model="bon-scripted",transport=transport),max_attempts=1)
    # Party wins initiative, Alho and retainer miss, Evro holds.
    # First monster hits, remaining monsters miss, then next round starts.
    faces=(6,2,1,1,20,2,*([1]*(len(foes)-1)),6,2,*([1]*40))
    sources=[]
    def source():
        s=FixedRollSource(faces);sources.append(s);return s
    service=CombatSessionService(battle_fixtures=fixtures,fixture_modifier_policy=policy,roll_source_factory=source)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"},dotenv_path="/unavailable/.env"),logger=FakeLogger(),combat_session_handler=service)
    with TestClient(app) as client:
        html=client.get("/chat").text
        assert all(f'value="{g.fixture_id}">' in html for g in fixtures)
        assert 'value="b1.stock.01" disabled' in html
        first=turn(client,f.fixture_id)["combat"]
        assert first["fixture_status"]=="READY" and first["fixture_id"]==f.fixture_id
        assert set(first["next_decision"]["allowed_targets"])==ids
        e=service._sessions["s1"].engine
        original=e.snapshot()
        assert all(original["hp"][a.encounter_actor_id]==a.hp_current for a in foes)
        other=next(g for g in fixtures if g.fixture_id!=f.fixture_id)
        assert turn(client,other.fixture_id)["status"]=="BLOCKED"
        assert e.snapshot()==original
        a=act(client,first,foes[0].display_name,action_id="attack")
        assert a["status"]=="NEEDS_PLAYER_INPUT",a.get("status")
        z=act(client,a["combat"],"HOLD",action_id="hold")
        assert z["status"]=="NEEDS_PLAYER_INPUT",z.get("status")
        assert z["combat"]["current_round"]==2
        attacks=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED" and x.actor_id in ids]
        assert len(attacks)==len(foes)
        assert all(x["hit_table_rule_ref"]==chart.lookup(hd,x["defender_ac"])[1] for x in attacks)
        assert all(x["modifier_interpretation"]["special_hit"]==0 and x["modifier_interpretation"]["special_damage"]==bonus for x in attacks)
        assert attacks[0]["hit"] and attacks[0]["damage"]==2+bonus
        assert sum(bool(x["hit"]) for x in attacks)==1
        assert any(r["damage_face"]==2 and r["damage_modifier"]==bonus and r["damage_total"]==2+bonus for r in rolls_in(z))
        second=turn(client,f.fixture_id,session="s2")["combat"]
        assert second["encounter_id"]!=first["encounter_id"]
        assert service._sessions["s2"].engine.snapshot()["hp"]==original["hp"]
        fresh=turn(client,f.fixture_id,old=first["encounter_id"])["combat"]
        assert fresh["encounter_id"]!=first["encounter_id"]
        fresh_engine=service._sessions["s1"].engine
        assert fresh_engine is not e
        assert fresh_engine.snapshot()["hp"]==original["hp"]
        before=fresh_engine.snapshot()
        assert act(client,first,"HOLD",action_id="stale")["status"]=="BLOCKED"
        for bad in ("b1.stock.01","b1.stock.99"):
            assert turn(client,bad,old=fresh["encounter_id"])["status"]=="BLOCKED"
        assert fresh_engine.snapshot()==before
        assert turn(client,"owner-canonical-3v3-fixture-v1",old=fresh["encounter_id"])["combat"]["fixture_status"]=="TEST_ONLY"
    print("BON-PASS",sid,"roster, AC/HD/morale, loadout, one fixed round, signed public damage, reset/isolation, unavailable/stale, synthetic baseline",flush=True)
assert len(opens)==bootstrap_count
print("BON-RESULT PASS 5/5 actual approved fixtures, scripted model; no SQL after bootstrap; genuine live battles still outstanding",flush=True)
