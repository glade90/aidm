"""Offline wire-parity capture, run against either exact integrated source.

No API access: every request uses this bounded injected transport, with
fixed synthetic cases and responses. Output contains only hashes/counts
and safe case outcomes; no actual prompt/context bodies or secrets.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys


def capture():
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    from aidm.combat.round_agent import CombatRoundAgent
    from aidm.combat.condition_runtime import ConditionIntent
    from aidm.evaluation.cases import CORE, CASES, execute, expected_reply
    from aidm.provider_audit import audit_turn
    captures = {}

    def run(name, responses, action):
        calls = []
        queue = list(responses)

        def transport(body, key, timeout):
            assert key == "offline-parity-not-a-key"
            request = json.loads(body)
            assert request["store"] is False
            assert request["model"] == "offline-parity-model"
            calls.append({"wire_sha256": sha256(body).hexdigest(),
                          "instructions_sha256": sha256(request["instructions"].encode("utf-8")).hexdigest(),
                          "input_sha256": sha256(request["input"].encode("utf-8")).hexdigest(),
                          "schema_sha256": sha256(json.dumps(request.get("text"),sort_keys=True).encode()).hexdigest(),
                          "output_tokens": request["max_output_tokens"]})
            assert queue, "Unexpected extra model attempt"
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            raw = reply if isinstance(reply,str) else json.dumps(reply)
            return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":raw}]}]}

        policy = OpenAIResponsesPolicy(api_key="offline-parity-not-a-key",
            model="offline-parity-model",transport=transport)
        with audit_turn("parity-"+name,"parity-request-"+name):
            result = action(policy)
        assert not queue and len(calls) == len(responses), name
        captures[name] = {"calls":calls,"outcome":result}

    for case in CORE:
        run(case.id,[expected_reply(case.id)],
            lambda p,c=case: execute(c,p,correlation="parity-"+c.id,modifier_attempts=3))
    # A malformed reply then successful correction for each retrying primary
    # task; legacy has both JSON repair and transport-failure retry variants.
    for cid in ("EV-DM-01","EV-PLAN-01","EV-PLAN-02","EV-MOD-01","EV-MORALE-01"):
        run(cid+"-repair",["not-json",expected_reply(cid)],
            lambda p,c=CASES[cid]:execute(c,p,correlation="parity-"+c.id,modifier_attempts=3))
    run("EV-MORALE-01-retry",[TimeoutError("offline synthetic timeout"),expected_reply("EV-MORALE-01")],
        lambda p:execute(CASES["EV-MORALE-01"],p,correlation="parity-legacy-transport",modifier_attempts=3))
    intent={"kind":"ATTACK_MELEE","target_id":"orc-01"}
    run("CB-03",[intent],lambda p:CombatRoundAgent.from_live_policy(p).propose_scoped(
        player_text="Attack Orc 1",actor_id="alho",allowed_targets=("orc-01",),
        trusted_context={"round":1},trace_id="parity-intent"))
    candidate=ConditionIntent("alho","POISONED","APPLY","synthetic-rule")
    condition={"actor_id":"alho","condition_code":"POISONED","operation":"APPLY","source_rule_ref":"synthetic-rule"}
    from dataclasses import asdict
    run("CB-04",[condition],lambda p:asdict(CombatRoundAgent.from_live_policy(p).propose_condition(
        candidate=candidate,original_player_text="Verified synthetic condition",trace_id="parity-condition")))
    run("LG-01",[intent],lambda p:p.propose(player_text="Attack Orc 1",
        actor_id="alho",allowed_targets=("orc-01",)))
    run("LG-02",["Alho holds."],lambda p:p.narrate(verified_events=("Alho holds.",)))
    # Explicitly exercise the changed DES-015.5.2 contract and follow-up.
    from aidm.dm.combat_queries import CombatConversationAgent, facts_for
    from aidm.combat.test.test_engine import make_engine
    def statistics(p):
        e, source = make_engine([])
        facts = facts_for(e.player_query_actors(),party_side=e.definition.party.side.side_id,
                          pending_actor="alho",allowed_targets=("orc-01",),round_index=1)
        agent = CombatConversationAgent.from_live_policy(p)
        before = e.snapshot(),e.journal(),source.cursor
        a = agent.interpret(text="What is Sho's AC?",facts=facts,trace_id="parity-ac")
        b = agent.interpret(text="And his Dexterity?",facts=facts,
                            history=({"utterance":"What is Sho's AC?","answer":a.answer},),
                            trace_id="parity-dex")
        assert (e.snapshot(),e.journal(),source.cursor)==before
        return [a.answer,b.answer]
    run("DM-01-stats",[{"route":"INFORMATION","answer":None,"evidence":["stat:sho-rembo:ac"]},
                       {"route":"INFORMATION","answer":None,"evidence":["stat:sho-rembo:dex"]}],statistics)
    return captures


if __name__ == "__main__":
    # Explicit trusted checkout path passed by the regression harness.
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
    print(json.dumps(capture(),sort_keys=True,separators=(",",":")))

