"""BON live shared B1 UAT through real Meta/Combat HTTP chain, actual approved rows, owner SELECT only. Human intents automated; separate browser/reader deployment evidence required."""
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

import os
from aidm.combat.round_agent import CombatRoundAgent
assert os.environ.get("AIDM_LLM_MODEL") and os.environ.get("OPENAI_API_KEY"),"Explicit configured model and API key required"
settings=load_config(required_secrets=("OPENAI_API_KEY",),dotenv_path="/unavailable/.env")
assert settings.live_llm and settings.llm_model==os.environ["AIDM_LLM_MODEL"]
live=OpenAIResponsesPolicy(api_key=settings.get_secret("OPENAI_API_KEY"),model=settings.llm_model)
policy=CombatRoundAgent.from_live_policy(live)
mod=ModelModifierAgent.from_live_policy(live,max_attempts=settings.modifier_max_attempts)
service=CombatSessionService(battle_fixtures=fixtures,intent_policy=policy,fixture_modifier_policy=mod)
app=create_chat_app(settings=settings,combat_session_handler=service)
print("BON-LIVE MODEL",settings.llm_model,flush=True)
gaps=[]
with TestClient(app) as client:
    previous=None
    for sid in ("S12","S25"):
        f=by_id[sid]
        first=turn(client,f.fixture_id,old=previous)["combat"]
        assert first["fixture_id"]==f.fixture_id and first["fixture_status"]=="READY" and first["intent_mode"]=="LIVE_LLM"
        if previous:assert first["encounter_id"]!=previous
        e=service._sessions["s1"].engine
        ids={a.encounter_actor_id:a.display_name for a in f.definition.opposing_forces[0].side.members}
        v=first
        print("BON-LIVE START",sid,first["encounter_id"],flush=True)
        for i in range(80):
            if v["terminal"]:break
            d=v["next_decision"]
            assert d is not None,"No pending human decision; inspect local log"
            targets=d["allowed_targets"]
            target=ids[targets[0]] if targets else None
            result=act(client,v,"Attack "+target if target else "HOLD",action_id=f"bon-{sid}-{i}")
            assert result["status"] in ("NEEDS_PLAYER_INPUT","COMPLETED"),"Uncertain or rejected live turn: "+str(result["status"])
            next_v=result["combat"]
            assert next_v["log_next_cursor"]>v["log_next_cursor"],"No combat progress; do not retry blindly"
            v=next_v
            print("BON-LIVE TURN",sid,i+1,"round",v["current_round"],"terminal",v["terminal"],flush=True)
        assert v["terminal"] and e.outcome==v["outcome"],"Battle did not terminate within test limit"
        attacks=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED" and x.actor_id in ids]
        hp,hd,ac,ml,bonus=expected[sid]
        assert attacks,"No monster attack resolved"
        for x in attacks:
            assert x["hit_table_rule_ref"]==chart.lookup(hd,x["defender_ac"])[1]
            m=x["modifier_interpretation"]
            assert m["special_hit"]==0 and m["special_damage"]==bonus,"Incorrect live source modifier"
        public=log(client,v)["combat"]["new_log_entries"]
        for row in rolls_in(public):
            if row["attack_face"] is not None:assert row["attack_face"]+row["attack_modifier"]==row["attack_total"]
            if row["damage_face"] is not None:assert max(0,row["damage_face"]+row["damage_modifier"])==row["damage_total"]
        morale=[x for x in e.journal() if x.kind=="MORALE_CHECK"]
        visible_morale=[x for x in public if x.get("kind")=="MORALE_CHECK" and x.get("cue")=="MORALE"]
        if not morale:gaps.append(sid+": no actual morale check in random battle")
        elif not visible_morale:gaps.append(sid+": no public morale outcome observed")
        if not any(x["hit"] for x in attacks):gaps.append(sid+": no monster hit in random battle")
        assert len(opens)==bootstrap_count
        print("BON-LIVE COMPLETE",sid,"outcome",e.outcome,"monster attacks",len(attacks),"morale checks",len(morale),"public morale",len(visible_morale),flush=True)
        previous=v["encounter_id"]
print("BON-LIVE GAPS",json.dumps(gaps),flush=True)
print("BON-LIVE RESULT", "PASS" if not gaps else "COVERAGE_GAP",flush=True)
sys.exit(0 if not gaps else 2)
