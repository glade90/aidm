"""Opt-in real DM-01 / CB-01 smoke for DES-004.3.12, no CI/live secret in code.

The reviewed synthetic fixture, NPC responses, modifiers and dice are
controlled to isolate player intention semantics. Not BON's live SQL UAT.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.party_plan import PartyPlanAgent, order_dict
from aidm.dm.combat_queries import CombatConversationAgent
from aidm.combat.test.test_sensible_intentions import reviewed
from aidm.combat.test.test_party_plan import start, declare
from aidm.config import load_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approve-live", action="store_true")
    args = parser.parse_args()
    if not args.approve_live:
        raise SystemExit("Explicit --approve-live required for paid provider calls.")
    settings = load_config(required_secrets=("OPENAI_API_KEY",))
    if not settings.live_llm or not settings.llm_model:
        raise SystemExit("Configured development live provider required.")
    root = Path(__file__).resolve().parents[3]
    if subprocess.check_output(["git","status","--porcelain"],cwd=root,text=True).strip():
        raise SystemExit("Run from clean exact checkout.")
    print("SHA",subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip())
    print("MODEL",settings.llm_model)
    # Capture synthetic-fixture model packets at the real provider boundary.
    # No transport override, secret output, production trace or persisted
    # provider payload. Emit raw JSON on failed groups, and continue with
    # independent groups so one failed sequence cannot hide other defects.
    packets = []

    class SmokePolicy(OpenAIResponsesPolicy):
        def _invoke(self, **kw):
            packet = {"contract":kw.get("response_schema_name"),
                      "request":json.loads(kw["input_text"])}
            packets.append(packet)
            try:
                response=super()._invoke(**kw)
            except Exception as exc:
                packet["error_type"]=type(exc).__name__
                raise
            packet["response"]=response
            return response

    policy = SmokePolicy(api_key=settings.get_secret("OPENAI_API_KEY"),
                         model=settings.llm_model)
    real_dm = CombatConversationAgent.from_live_policy(policy)
    real_cb = PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(policy))

    class DM:
        def agent(self):
            return real_dm

    def fixture():
        app, svc, f, controlled, dice, _ = reviewed([], DM())
        offline = svc._party_agent

        class Split:
            parallel_planning = False

            def propose_plan(self, **kw):
                return (real_cb if kw["operation"]=="HUMAN" else offline).propose_plan(**kw)

        svc._party_agent = Split()
        return app, svc, f, dice

    def accepted(active, expected):
        rows = active.round_history[-1][1]
        actual=[(o.actor_id,o.weapon_ref,o.target_id) for o in rows]
        assert actual == expected, {"accepted":actual,"expected":expected}
        print("ACCEPTED",json.dumps([order_dict(o,movement_enabled=True) for o in rows]),flush=True)
        return rows

    t1,t2,t4 = ("b1-s25-goblin-01","b1-s25-goblin-02","b1-s25-goblin-04")
    failures=[]
    passed=[]
    def run_group(name, operation):
        packets.clear()
        try:
            operation()
        except Exception as exc:
            failures.append(name)
            print("FAIL GROUP",name,type(exc).__name__,str(exc),flush=True)
            print("SYNTHETIC MODEL PACKETS",json.dumps(packets,ensure_ascii=True),flush=True)
        else:
            passed.append(name)
            print("PASS GROUP",name,flush=True)

    def sequence(cases, name):
        app,svc,f,dice=fixture()
        with TestClient(app) as client:
            view=start(client,f)
            active=svc._sessions["s1"]
            previous=None
            for idx,(utterance,expected) in enumerate(cases):
                print(f"CASE {name}-{idx+1}: {utterance}",flush=True)
                dice.values=[6,3]
                reply=declare(client,view,utterance,ident=f"{name}-{idx}")
                view=reply["combat"]
                assert view["current_round"]==idx+2, {
                    "case":f"{name}-{idx+1}","status":reply["status"],
                    "round":view["current_round"],"message":reply["message"]}
                rows=accepted(active,expected)
                for actor,weapon,_ in expected:
                    if weapon is not None:
                        assert active.engine._wielded_refs[actor]==weapon, {
                            "actor":actor,"expected_wielded":weapon,
                            "actual_wielded":active.engine._wielded_refs[actor]}
                if name=="melee-repeat" and idx:
                    for prior,current in zip(previous,rows):
                        assert (current.actor_id,current.action,current.weapon_ref,current.target_id,
                                current.target_only,current.approach)==(
                            prior.actor_id,prior.action,prior.weapon_ref,prior.target_id,
                            prior.target_only,prior.approach)
                        assert current.provenance=="INHERITED" and current.inherit_round==idx
                previous=rows
                print("PASS sequence",name,idx+1,flush=True)
            before=active.engine.snapshot(),active.engine.journal(),dice.cursor
            reply=declare(client,view,"What weapon is Alho holding?",ident=f"{name}-read")
            assert "flail" in reply["message"].lower(), {
                "case":f"{name}-read","message":reply["message"],
                "authoritative_wielded":active.engine._wielded_refs["alho"]}
            assert (active.engine.snapshot(),active.engine.journal(),dice.cursor)==before, {
                "case":f"{name}-read","message":"Read-only query mutated combat state"}
            print("PASS information read-only",name,reply["message"],flush=True)

    run_group("melee-repeat",lambda:sequence([
        ("Alho attacks Goblin 1. Sho goes for Goblin 4.",
         [("alho","flail",t1),("sho-rembo","handaxe",t4)]),
        ("Keep attacking the same opponents.",
         [("alho","flail",t1),("sho-rembo","handaxe",t4)]),
        ("Carry on as before.",
         [("alho","flail",t1),("sho-rembo","handaxe",t4)]),
    ],"melee-repeat"))

    # Switch in a fresh encounter where the missile target is still at
    # legal range. The previous sequence closes to melee contact, and
    # missile legality is explicitly outside this story's smoke scope.
    run_group("weapon-persistence",lambda:sequence([
        ("Alho switches to her shortbow and shoots Goblin 1; Sho holds.",
         [("alho","shortbow",t1),("sho-rembo",None,None)]),
        ("Alho attacks the first goblin again; Sho stays put.",
         [("alho","shortbow",t1),("sho-rembo",None,None)]),
        ("Alho changes back to her flail and attacks Goblin 1; Sho holds.",
         [("alho","flail",t1),("sho-rembo",None,None)]),
    ],"weapon-persistence"))

    def clarification():
        app,svc,f,dice=fixture()
        with TestClient(app) as client:
            view=start(client,f)
            active=svc._sessions["s1"]
            reply=declare(client,view,"Alho attacks Goblin 1 or Goblin 3. Sho attacks Goblin 4.",ident="live-clarify")
            assert reply["combat"]["current_round"]==1 and dice.cursor==0
            assert active.round_focus=="alho" and len(active.round_draft)==1
            dice.values=[6,3]
            reply=declare(client,reply["combat"],"Goblin 1.",ident="live-answer")
            assert reply["combat"]["current_round"]==2,reply["message"]
            accepted(active,[("alho","flail",t1),("sho-rembo","handaxe",t4)])
            print("PASS clarification, one reply")
    def correction():
        app,svc,f,dice=fixture()
        with TestClient(app) as client:
            view=start(client,f)
            active=svc._sessions["s1"]
            dice.values=[6,3]
            reply=declare(client,view,"Alho attacks Goblin 1; Sho attacks Goblin 4. Actually, Alho attacks Goblin 2 instead.",
                          ident="live-correction")
            assert reply["combat"]["current_round"]==2,reply["message"]
            accepted(active,[("alho","flail",t2),("sho-rembo","handaxe",t4)])
            print("PASS correction without confirmation")
    run_group("clarification",clarification)
    run_group("correction",correction)
    print("LIVE SMOKE SUMMARY",json.dumps({"passed":passed,"failed":failures}),flush=True)
    if failures:
        raise SystemExit(1)



if __name__=="__main__":
    main()
