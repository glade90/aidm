"""Reproducible offline movement benchmark; compare exact source SHAs.

No SQL, provider credentials, network, or timing assertions. Identical fixture
and transport responses exercise actual HTTP declaration, geometry, dice and
round settlement. Relative performance is machine-specific.
"""
import argparse
import hashlib
import json
import logging
import re
import statistics
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1]
BASELINE="948dbee024a98953b58932d73333cb8b3022b46a"


def measure(source):
    sys.path.insert(0,str(source))
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from aidm.combat.test.test_movement_generality import general_battle, SemanticTransport
    from aidm.combat.test.test_party_plan import NarrationPolicy, start, declare
    from aidm.combat.test.test_combat_session import FakeLogger
    from aidm.combat.session import CombatSessionService
    from aidm.combat.dice import FixedRollSource
    from aidm.config import load_config
    from aidm.web.app import create_chat_app

    class TimingHandler(logging.Handler):
        def __init__(self):
            super().__init__()
            self.rows=[]
        def emit(self,record):
            msg=record.getMessage()
            if msg.startswith("movement_timing "):
                self.rows.append(msg)
    handler=TimingHandler()
    loggers=[logging.getLogger(n) for n in ("aidm.combat.party_plan","aidm.combat.session")]
    for logger in loggers:
        logger.addHandler(handler)
        logger.setLevel(logging.WARNING)
        logger.propagate=False

    cases=[]
    for label,n_party,n_foes,spacing,elliptical in (
        ("circles_3v6",3,6,28,False),
        ("ellipses_1v2",1,2,30,True),
    ):
        times=[]
        for trial in range(3):
            fixture,allowance=general_battle(n_party,n_foes,spacing,(5,5),(12,8))
            if elliptical:
                d=fixture.definition
                ground=d.battleground
                scene=replace(ground.computed_scene,actors=tuple(
                    replace(a,d2_ft=3,orientation_degrees=37*(i%3))
                    for i,a in enumerate(ground.computed_scene.actors)))
                fixture=replace(fixture,definition=replace(d,battleground=replace(ground,computed_scene=scene)))
            transport=SemanticTransport()
            source_dice=FixedRollSource((1,)*1024)
            svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
                intent_policy=NarrationPolicy(),roll_source_factory=lambda:source_dice,
                battle_fixtures=(fixture,),movement_allowance_factory=allowance)
            app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test",
                "AIDM_REQUEST_TIMEOUT_SECONDS":"120"}),logger=FakeLogger(),combat_session_handler=svc)
            with TestClient(app) as client:
                t=perf_counter()
                view=start(client,fixture)
                setup_ms=(perf_counter()-t)*1000
                e=svc._sessions["s1"].engine
                handler.rows.clear()
                round_ms=[]
                for r in (1,2,3):
                    t=perf_counter()
                    reply=declare(client,view,"Attack nearest.",ident=f"bench-{r}")
                    round_ms.append((perf_counter()-t)*1000)
                    assert reply["combat"]["current_round"]==r+1,reply
                    assert not e._blocked_reason
                    view=reply["combat"]
                events=[]
                for event in e.journal():
                    if event.kind=="MOVEMENT_RESOLVED":
                        events.append((event.round_index,event.actor_id,event.kind,
                            event.details["origin"],event.details["destination"],
                            event.details["actual_feet"],event.details["stopped_at_contact"]))
                    elif event.kind in ("MELEE_RESOLVED","MISSILE_RESOLVED"):
                        events.append((event.round_index,event.actor_id,event.kind,
                            event.details["target_id"],event.details["hit"],event.details["damage"]))
                    elif event.kind in ("ACTION_HELD","NO_LEGAL_MELEE_TARGET","ROUND_COMPLETED"):
                        events.append((event.round_index,event.actor_id,event.kind))
                # Canonical public mechanical trace and consumed dice, independent of UUIDs.
                digest=hashlib.sha256(json.dumps([events,source_dice.cursor,view["clock"]],
                    sort_keys=True).encode()).hexdigest()
                metrics={}
                for line in handler.rows:
                    for key,value in re.findall(r"(\w+_ms)=([0-9.]+)",line):
                        metrics[key]=metrics.get(key,0.0)+float(value)
                times.append({"setup_ms":setup_ms,"round_ms":round_ms,
                    "total_round_ms":sum(round_ms),"stage_totals_ms":metrics,
                    "provider_calls":len(transport.contexts),"dice":source_dice.cursor,
                    "trace_sha256":digest})
        assert len({x["trace_sha256"] for x in times})==1
        cases.append({"case":label,"trials":times,
            "median_total_round_ms":statistics.median(x["total_round_ms"] for x in times)})
    print(json.dumps(cases,sort_keys=True))


def compare():
    script=Path(__file__).resolve()
    with tempfile.TemporaryDirectory(prefix="aidm-perf-") as temp:
        archive=Path(temp)/"baseline.zip"
        subprocess.run(["git","archive","--format=zip","-o",str(archive),BASELINE],
                       cwd=ROOT,check=True)
        baseline=Path(temp)/"baseline"
        with zipfile.ZipFile(archive) as z:
            z.extractall(baseline)
        def run(path):
            p=subprocess.run([sys.executable,"-B",str(script),"--source",str(path)],
                cwd=path,check=True,capture_output=True,text=True,encoding="utf-8")
            return json.loads(p.stdout)
        before,after=run(baseline),run(ROOT)
    cases=[]
    for b,a in zip(before,after,strict=True):
        assert b["case"]==a["case"]
        assert b["trials"][0]["trace_sha256"]==a["trials"][0]["trace_sha256"],"Mechanical trace changed"
        assert b["trials"][0]["provider_calls"]==a["trials"][0]["provider_calls"]
        cases.append({"case":a["case"],"baseline":b,"candidate":a,
            "speedup":b["median_total_round_ms"]/a["median_total_round_ms"],
            "mechanical_trace_equal":True,"provider_calls_equal":True})
    result={"baseline_sha":BASELINE,
        "candidate_sha":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
        "benchmark":"offline injected provider; no live latency",
        "cases":cases}
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--source",type=Path)
    args=parser.parse_args()
    if args.source:
        measure(args.source)
    else:
        compare()
