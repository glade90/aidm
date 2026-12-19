"""Opt-in live CB-02 smoke: approved offline formations, real provider/referee.

No live SQL or game-state persistence. Human/ally holds, modifiers and dice are
controlled; the hostile CB-02 call is the configured real model. Nine fresh
rounds cover S16, S25 and reference with party, opposing and tied initiative.
BON must also review explicit tactical deviations and conduct integrated UAT.
"""
from __future__ import annotations

import argparse
import json
from math import dist
from pathlib import Path
import subprocess

from fastapi.testclient import TestClient

from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.party_plan import PartyPlanAgent, order_dict
from aidm.combat.test.test_movement import managed_order, movement_plan
from aidm.combat.test.test_party_plan import Transport, start, declare
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.config import load_config
from aidm.b1_live import prepare_reviewed_battles
from aidm.movement_live import prepare_playable_fixtures, MOVEMENT_FIXTURE_ID
from aidm.test.test_all_b1_movement import inputs, approved
from aidm.test.test_combat_007 import setup, positions
from aidm.web.app import create_chat_app


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approve-live",action="store_true")
    args=parser.parse_args()
    if not args.approve_live:
        parser.error("Explicit --approve-live required for paid provider calls.")
    settings=load_config(required_secrets=("OPENAI_API_KEY",))
    if settings.mode!="development" or not settings.live_llm or not settings.llm_model:
        parser.error("Use the configured development live provider.")
    root=Path(__file__).resolve().parents[3]
    if subprocess.check_output(["git","status","--porcelain"],cwd=root,text=True).strip():
        parser.error("Run from a clean exact checkout.")
    print("SHA",subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip())
    print("MODEL",settings.llm_model)
    policy=OpenAIResponsesPolicy(api_key=settings.get_secret("OPENAI_API_KEY"),model=settings.llm_model)
    live=PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(policy))
    query,base,config=inputs()
    # The existing offline loader has a neutral placeholder description.
    # Make this controlled smoke explicitly exercise source-backed aggression;
    # this is test-only source data, not an inference from species/alignment.
    def hostile_source_query(sql, params):
        rows=query(sql,params)
        return [dict(row,GeneralDescription="Aggressive towards opponents in active hostile combat.")
                if isinstance(row,dict) and "GeneralDescription" in row else row for row in rows]
    config=approved(config)
    _,reviews=prepare_reviewed_battles(hostile_source_query,config)
    fixtures=prepare_playable_fixtures(hostile_source_query,config,tuple(r.fixture for r in reviews))
    base.closed=True
    passed,failed=[],[]
    for source in ("S16","S25","reference"):
        f=next(f for f in fixtures if (f.fixture_id==MOVEMENT_FIXTURE_ID if source=="reference"
             else f.source_id==source and f.fixture_id!=MOVEMENT_FIXTURE_ID))
        foes={a.encounter_actor_id for a in f.definition.opposing_forces[0].side.members}
        for faces in ((6,3),(3,6),(4,4)):
            case=f"{source}-{faces[0]}-{faces[1]}"
            print("CASE",case,flush=True)
            offline=Transport([movement_plan(managed_order("alho"),managed_order("sho-rembo")),
                               movement_plan(managed_order("evro",agent=True))])
            svc,dice=setup(f,offline,faces)
            test_agent=offline.agent()
            proposals=[]
            contexts=[]
            class Split:
                parallel_planning=False
                def propose_plan(self,**kw):
                    hostile=kw["operation"]=="INDEPENDENT" and {
                        a["actor_id"] for a in kw["context"]["actors"]}<=foes
                    p=(live if hostile else test_agent).propose_plan(**kw)
                    if hostile:
                        contexts.append(kw["context"])
                        proposals.append(p)
                        print("LIVE CB-02 PROPOSAL",json.dumps({
                            "status":p.status,"orders":[order_dict(o,movement_enabled=True) for o in p.orders]}),
                            flush=True)
                    return p
            svc._party_agent=Split()
            app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
                logger=FakeLogger(),combat_session_handler=svc)
            try:
                with TestClient(app) as client:
                    view=start(client,f)
                    e=svc._sessions["s1"].engine
                    before=positions(e)
                    reply=declare(client,view,"Alho and Sho hold position.",ident=case)
                    assert reply["combat"]["current_round"]==2,reply
                    assert not e._blocked_reason and proposals and proposals[-1].status=="PLAN"
                    accepted=next(x for x in e.journal() if x.kind=="ROUND_INTENTIONS_ACCEPTED")
                    bound={m["actor_id"]:m for m in accepted.details["movement_intentions"]}
                    raw={o.actor_id:o for o in proposals[-1].orders}
                    events=[x for x in e.journal() if x.kind=="MOVEMENT_RESOLVED" and x.actor_id in foes]
                    assert raw.keys()==foes
                    offered={r["actor_id"]:r for r in contexts[-1]["actors"]}
                    ordinary=set()
                    for ident,o in raw.items():
                        if o.action!="ATTACK_MELEE" or o.tactical_maneuver or (o.movement and o.movement.maneuver!="NORMAL"):
                            print("REVIEW DELIBERATE ALTERNATIVE",ident,o.action,o.tactical_maneuver,o.tactical_reason)
                            continue
                        ordinary.add(ident)
                        move=bound.get(ident)
                        option=next(opt for opt in offered[ident]["options"]
                                    if opt["action"]==o.action and opt["weapon_ref"]==o.weapon_ref)
                        immediate=option.get("currently_legal_targets",[])
                        if o.target_id not in immediate and (o.target_id is not None or not immediate):
                            assert move, ("Distant ordinary attack has no geometry binding",ident)
                        if move:
                            assert move["approach_target"] is not None
                            target=move["approach_target"]
                            if o.target_id is not None:
                                assert target==o.target_id
                            for event in events:
                                if event.actor_id==ident:
                                    assert dist(event.details["destination"],before[target]) <= dist(event.details["origin"],before[target])+1e-7
                    assert ordinary, "All hostile actors routed to alternatives; review the offensive mandate"
                    assert (any(x.actor_id in ordinary and x.details["actual_feet"]>0 for x in events)
                            or any(x.actor_id in ordinary and x.kind=="MELEE_RESOLVED" for x in e.journal())), (
                        "No ordinary hostile attack or legal advance; review tactical choices")
                    print("ACCEPTED",json.dumps(accepted.details,default=str),flush=True)
                    print("COMMITTED",json.dumps([x.details for x in events],default=str),flush=True)
                    assert e.clock_runtime.player_clock()["completed_combat_rounds"]==1
                passed.append(case)
                print("PASS",case,flush=True)
            except Exception as exc:
                failed.append(case)
                print("FAIL",case,type(exc).__name__,str(exc),flush=True)
    print("LIVE CB-02 SUMMARY",json.dumps({"passed":passed,"failed":failed}),flush=True)
    return 1 if failed else 0


if __name__=="__main__":
    raise SystemExit(main())
