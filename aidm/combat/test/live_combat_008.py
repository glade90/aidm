"""Opt-in CB-06 smoke with controlled daylight, real ledger and attack roll."""
from dataclasses import replace
import argparse
import json
from pathlib import Path
import subprocess

from aidm.combat.dice import FixedRollSource
from aidm.combat.engine import CombatCommand
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.modifiers import ModelModifierAgent
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_party_plan import NarrationPolicy, Transport
from aidm.config import load_config
from aidm.movement import MoveIntent
from aidm.provider_audit import audit_turn
from aidm.test.test_movement_occupancy import offline_reviewed_battle


DAYLIGHT_RULE = "When FULL_DAYLIGHT is true, subtract 1 from these creatures' melee hit rolls."


def exercise(policy, daylight):
    fixture = offline_reviewed_battle(protected=True, uat=True)
    plan = fixture.melee_plan
    attacker = fixture.definition.opposing_forces[0].side.members[0]
    actor = attacker.encounter_actor_id
    target = fixture.definition.party.members[0].encounter_actor_id
    bundles = tuple(replace(b, combat_guidance=DAYLIGHT_RULE)
                    if b.source_id == attacker.source_ref else b for b in plan.bundles)
    fixture = replace(fixture, melee_plan=replace(plan, bundles=bundles,
        facts=(("FULL_DAYLIGHT", daylight),), scene="Open room. Use the supplied lighting fact."))
    dice = FixedRollSource((2, 6, 2))
    agent = ModelModifierAgent.from_live_policy(policy, max_attempts=10)
    svc = CombatSessionService(whole_party=True, party_plan_agent=Transport([]).agent(),
        intent_policy=NarrationPolicy(), roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,), require_authoritative_rules=True, fixture_modifier_policy=agent)
    active = svc._fresh_encounter("daylight-smoke", fixture.fixture_id)
    engine, ledger = active.engine, active.modifier_batch
    ledger.initialize()
    intents = tuple(engine.preflight_attack(a.encounter_actor_id,
        "ATTACK_MELEE", a.selected_weapon_ref,
        provenance="EXPLICIT" if a.controller.value == "HUMAN" else "AGENT")
        for a in engine.definition.members)
    targets = {a.encounter_actor_id:target if a.encounter_actor_id == actor else None
               for a in engine.definition.members}
    ledger.prepare_round(intents, targets)
    assert dice.cursor == 0 and len(ledger.standing) == len(ledger.round) == 9
    # Match the captured Round 1 batch. Check the combined standing and
    # round effects for every subject before exercising a real attack.
    expected = -1 if daylight else 0
    for member in engine.definition.members:
        ident = member.encounter_actor_id
        row = ledger.round[ident]
        hit, damage = (sum(pair) for pair in zip(
            ledger.standing[ident].totals(row.subject.facts), row.totals(row.subject.facts)))
        assert (hit, damage) == (expected if member.side_id == attacker.side_id else 0, 0), (
            ident, hit, damage)
    path = engine.spatial_provider.best_approach(actor, target, engine.current_movement_grants(),
        expected_version=engine.spatial_provider.snapshot().graph_snapshot_version,
        round_index=engine.round_index)
    engine.accept_managed_round(intents, targets, original_text="Controlled daylight trial",
        correlation_id="daylight-round", moves=(MoveIntent(actor, path.destination, "NORMAL", target),))
    pending = engine.next_decision()
    assert pending.actor_id == actor
    command = CombatCommand("daylight-hit",engine.session_id,actor,pending.version,pending.token,
                            "ATTACK_MELEE",target)
    engine.submit(replace(command,modifier_decision=ledger.for_attack(command)))
    event, = [e for e in engine.journal() if e.kind == "MELEE_RESOLVED"]
    d = event.details
    actual = d["modifier_interpretation"]
    assert dice.cursor == 3 and actual["fact_snapshot"]["FULL_DAYLIGHT"] is daylight
    assert actual["special_hit"] == expected and actual["special_damage"] == 0, actual
    assert d["modified_hit"] == d["hit_roll"]["face"] + d["hit_modifier"]["amount"] + expected
    return {"daylight":daylight,"die":d["hit_roll"]["face"],"baseline":d["hit_modifier"]["amount"],
            "special_hit":actual["special_hit"],"modified_hit":d["modified_hit"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approve-live",action="store_true")
    if not parser.parse_args().approve_live:
        parser.error("Explicit --approve-live required for paid calls")
    settings = load_config(required_secrets=("OPENAI_API_KEY",))
    if settings.mode != "development" or not settings.live_llm:
        parser.error("Configured development live provider required")
    root = Path(__file__).resolve().parents[3]
    print("SHA",subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip())
    print("MODEL",settings.llm_model)
    class SmokePolicy(OpenAIResponsesPolicy):
        def _invoke(self, **kwargs):
            req = json.loads(kwargs["input_text"])
            calls.append((req["assessment_scope"],req["assessment_reason"],req["N"]))
            print("LOGICAL CB-06",calls[-1],flush=True)
            return super()._invoke(**kwargs)

    failed = []
    for daylight in (True,False):
        calls = []
        physical = []
        def observe(payload):
            from hashlib import sha256
            physical.append(sha256(payload).hexdigest())
            print("TRANSPORT",len(physical),physical[-1],flush=True)
        policy = SmokePolicy(api_key=settings.get_secret("OPENAI_API_KEY"),
            model=settings.llm_model,request_guard=observe)
        try:
            with audit_turn("daylight-"+str(daylight),"smoke-"+str(daylight)):
                result = exercise(policy, daylight)
            assert calls == [("STANDING","NORMAL",9),("ROUND","NORMAL",9)], calls
            assert len(set(physical)) == 2 and 2 <= len(physical) <= 4, physical
            print("PASS",json.dumps(result),"physical calls",len(physical),flush=True)
        except Exception as exc:
            failed.append(daylight)
            print("FAIL",daylight,type(exc).__name__,calls,flush=True)
    print("CB-06 daylight failures",failed)
    return int(bool(failed))


if __name__=="__main__":
    raise SystemExit(main())
