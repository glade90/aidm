"""Opt-in CB-06 smoke with controlled daylight, real ledger and attack roll."""
from dataclasses import replace
import argparse
import json
from pathlib import Path
import subprocess
from hashlib import sha256
from unittest.mock import patch
from time import monotonic
from urllib.error import HTTPError, URLError

from aidm.combat import batch_modifiers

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
        expected_hit = expected if member.side_id == attacker.side_id else 0
        print("TOTAL", ident, "hit", hit, "damage", damage, "expected", expected_hit, 0)
        assert (hit, damage) == (expected_hit, 0), "Incorrect combined modifier totals"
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
    print("APPLIED", json.dumps({"daylight": daylight, "die": d["hit_roll"]["face"],
        "baseline": d["hit_modifier"]["amount"], "special_hit": actual["special_hit"],
        "special_damage": actual["special_damage"], "modified_hit": d["modified_hit"],
        "expected": expected}), flush=True)
    assert dice.cursor == 3 and actual["fact_snapshot"]["FULL_DAYLIGHT"] is daylight
    assert actual["special_hit"] == expected and actual["special_damage"] == 0, "Incorrect applied effect"
    assert d["modified_hit"] == d["hit_roll"]["face"] + d["hit_modifier"]["amount"] + expected
    return {"daylight":daylight,"die":d["hit_roll"]["face"],"baseline":d["hit_modifier"]["amount"],
            "special_hit":actual["special_hit"],"modified_hit":d["modified_hit"]}


class SmokePolicy(OpenAIResponsesPolicy):
    """Observe only this controlled fixture. Never print credentials or raw provider text."""
    def __init__(self, **kwargs):
        self.calls = []
        super().__init__(request_guard=self.observe, **kwargs)

    def observe(self, payload):
        digest = sha256(payload).hexdigest()
        self.calls[-1]["wire"].append(digest)
        print("TRANSPORT", len(self.calls), len(self.calls[-1]["wire"]), digest, flush=True)

    def _invoke(self, **kwargs):
        req = json.loads(kwargs["input_text"])
        call = {"scope": req["assessment_scope"], "reason": req["assessment_reason"],
                "ids": req["evaluation_ids"], "feedback": req["repair_failures"], "wire": []}
        self.calls.append(call)
        print("LOGICAL CB-06", call["scope"], call["reason"], req["N"], flush=True)
        if call["feedback"]:
            print("REPAIR INPUT", json.dumps(call["feedback"]), flush=True)
        try:
            return super()._invoke(**kwargs)
        except Exception as exc:
            print("PROVIDER ERROR", type(exc).__name__, flush=True)
            raise

    def verify(self):
        # Every extra evaluation must match the previous validator's exact
        # outstanding rows, in order. Each logical call owns its own retry cap.
        normal = []
        pending = {}
        prior_scope = None
        for call in self.calls:
            wire = call["wire"]
            assert 1 <= len(wire) <= 2 and len(set(wire)) == 1, "Transport payload or count"
            if pending:
                assert call["reason"] == "REPAIR" and call["scope"] == prior_scope, "Repair scope"
                assert call["ids"] == list(pending) and call["feedback"] == pending, "Repair rows"
            else:
                assert call["reason"] == "NORMAL" and not call["feedback"], "Unexpected repair"
                normal.append((call["scope"], len(call["ids"])))
            assert "failed" in call, "Missing decoded validation result"
            prior_scope, pending = call["scope"], call["failed"]
        assert not pending, "Unresolved modifier rows"
        assert normal == [("STANDING", 9), ("ROUND", 9)], "Normal batch cadence"
        return {"normal": len(normal), "repairs": len(self.calls)-len(normal),
                "physical": sum(len(c["wire"]) for c in self.calls)}


def observed_send(send):
    """Time the original send without logging request data or exception messages."""
    started = monotonic()
    outcome = "received"
    try:
        return send()
    except Exception as exc:
        outcome = type(exc).__name__
        if isinstance(exc, HTTPError) and type(exc.code) is int:
            outcome += f" HTTP {exc.code}"
        elif isinstance(exc, URLError):
            outcome += " " + type(exc.reason).__name__
        raise
    finally:
        print("WIRE", outcome, "elapsed_ms", round((monotonic() - started) * 1000), flush=True)


def run_case(policy, daylight):
    # Retain the actual validator's decisions, including the last response.
    # The wrapper never substitutes an assessment or alters its return value.
    validate = batch_modifiers.parse_batch
    def capture(raw, subjects, scope):
        valid, failed = validate(raw, subjects, scope)
        policy.calls[-1]["failed"] = dict(failed)
        print("VALIDATION", scope, "accepted", len(valid), "rejected", json.dumps(failed), flush=True)
        return valid, failed

    audit_call = policy._audit.call

    def timed_call(*, send, **kwargs):
        return audit_call(send=lambda: observed_send(send), **kwargs)

    with audit_turn("daylight-"+str(daylight),"smoke-"+str(daylight)), patch.object(
            policy._audit, "call", timed_call), patch.object(
            batch_modifiers, "parse_batch", capture):
        result = exercise(policy, daylight)
    return result, policy.verify()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approve-live",action="store_true")
    parser.add_argument("--daylight", choices=("on", "off", "both"), default="both")
    args = parser.parse_args()
    if not args.approve_live:
        parser.error("Explicit --approve-live required for paid calls")
    settings = load_config(required_secrets=("OPENAI_API_KEY",))
    if settings.mode != "development" or not settings.live_llm:
        parser.error("Configured development live provider required")
    root = Path(__file__).resolve().parents[3]
    print("SHA",subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip())
    print("MODEL",settings.llm_model)
    failed = []
    print("DAYLIGHT SELECTION", args.daylight)
    for daylight in {"on": (True,), "off": (False,), "both": (True, False)}[args.daylight]:
        policy = SmokePolicy(api_key=settings.get_secret("OPENAI_API_KEY"), model=settings.llm_model)
        try:
            result, counts = run_case(policy, daylight)
            print("PASS WITH REPAIRS" if counts["repairs"] else "PASS CLEAN",
                  json.dumps(result), json.dumps(counts), flush=True)
        except Exception as exc:
            import traceback
            frame = traceback.extract_tb(exc.__traceback__)[-1]
            print("FAIL",daylight,type(exc).__name__,frame.name,frame.lineno,frame.line,flush=True)
            failed.append(daylight)
    print("CB-06 daylight failures",failed)
    return int(bool(failed))


if __name__=="__main__":
    raise SystemExit(main())
