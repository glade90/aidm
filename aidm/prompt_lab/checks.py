"""Is a replayed answer usable? Judged by the application's own response validators (AIDM-DES-035.8.1).

`usable` is the application's shape-and-contract check on the answer, against the recorded packet. It is not the
engine's later legality check, which needs live state, and it does not judge tactics or prose: those are read side by
side on the page. `same` says whether the decision equals the one recorded in the trace (None when there is nothing
to compare). A different decision is information, not a failure: the same prompt also differs from itself.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

from aidm.combat.batch_modifiers import parse_batch
from aidm.combat.narration_contract import parse_narration_response
from aidm.combat.party_plan import PlanError, parse_proposal
from aidm.dm.combat_queries import DecisionError, validate_decision


class Unusable(ValueError):
    pass


def _plan(case, text):
    props = (case.schema or {}).get("properties", {})
    row = props.get("orders", {}).get("items", {}).get("properties", {})
    packet = case.packet or {}
    collective = "assessment" in props
    plan = parse_proposal(text, movement_enabled="movement" in row, independent=case.task == "CB-02",
                          collective=collective, lit="light_commands" in props)
    if case.task == "CB-02":
        if plan.status != "PLAN":
            raise Unusable("NO_PLAN")
        actors = {a["actor_id"]: a for a in packet.get("actors", ())}
        if {o.actor_id for o in plan.orders} != set(actors):
            raise Unusable("ACTORS_MISSING_OR_EXTRA")
        for o in plan.orders:
            options = [x for x in actors[o.actor_id].get("options", ()) if x.get("action") == o.action
                       and x.get("weapon_ref") == o.weapon_ref]
            if o.action != "HOLD" and not any(o.target_id in x.get("engagement_target_ids", x.get("targets", ()))
                                              for x in options):
                raise Unusable("TARGET_OR_WEAPON_NOT_OFFERED")
        if collective and (packet.get("collective_tactics") or {}).get("assessment_required") and not plan.assessment:
            raise Unusable("ASSESSMENT_MISSING")
    decision = [plan.status, plan.clarify_actor, sorted((o.actor_id, o.action, o.weapon_ref or "", o.target_id or "")
                                                        for o in plan.orders)]
    return decision, ", ".join(f"{a}: {act.replace('ATTACK_', '').lower()} {t}".strip() for a, act, _, t in decision[2])


def _interpretation(case, text):
    validate_decision(text, (case.packet or {}).get("facts", {}))
    obj = json.loads(text)
    updates = sorted(json.dumps({k: u.get(k) for k in ("actor_id", "weapon_ref", "target_id", "inherit_round")},
                                sort_keys=True) for u in obj.get("intent_updates") or ())
    return ([obj["route"], updates, obj.get("light_commands") or [], obj.get("npc_order")],
            f'{obj["route"]}, {len(updates)} order(s)')


def _modifiers(case, text):
    packet = case.packet or {}
    sources = {s["source_id"]: SimpleNamespace(source_id=s["source_id"], narrative=s["rules"],
                                               actor_ids=tuple(s["actor_ids"])) for s in packet["authoritative_rules"]}
    subjects = []
    for s in packet["subjects"]:
        standing = tuple(SimpleNamespace(operation=e["operation"], source_id=e["source_id"],
                                         source_excerpt=e["source_excerpt"]) for e in s["standing_effects"])
        subject = SimpleNamespace(
            evaluation_id=s["evaluation_id"], actor_id=s["actor_id"], state=s["state"], standing=standing,
            bundles=[sources[x] for x in s["source_ids"] if x in sources],
            facts={**packet.get("shared_facts", {}), **s["facts"]},
            baseline=[(b["operation"], b["amount"], b["source_id"]) for b in s["baseline"]],
            defenders=[SimpleNamespace(encounter_actor_id=a) for a in s["candidate_defender_ids"]])
        subjects.append(subject)
    valid, failed = parse_batch(text, subjects, packet["assessment_scope"])
    if failed:
        raise Unusable("; ".join(sorted(set(failed.values()))))
    obj = json.loads(text)
    hit, damage = obj["hit_modifiers"], obj["damage_modifiers"]
    changed = [f"{s.evaluation_id} hit {h:+d} damage {d:+d}" for s, h, d in zip(subjects, hit, damage) if h or d]
    return [hit, damage], "; ".join(changed) or "no modifiers"


def _narration(case, text):
    value = parse_narration_response(text)
    if value is None:
        raise Unusable("NARRATION_CONTRACT")
    return None, value


_CHECKS = {"CB-01": _plan, "CB-02": _plan, "DM-01": _interpretation, "CB-06": _modifiers, "CB-05": _narration}


def judge(case, text, status="completed"):
    """{"usable", "reason", "same", "summary"} for one answer already put back into the application's own format."""
    if status != "completed":
        return {"usable": False, "reason": "RAN_OUT_OF_OUTPUT" if status == "incomplete" else str(status or "NO_STATUS"),
                "same": None, "summary": ""}
    check = _CHECKS.get(case.task)
    if check is None:
        return {"usable": None, "reason": "NO_CHECK_FOR_THIS_PROMPT", "same": None, "summary": text[:300]}
    try:
        decision, summary = check(case, text)
    except (Unusable, PlanError, DecisionError) as exc:
        return {"usable": False, "reason": str(exc)[:200], "same": None, "summary": ""}
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        return {"usable": False, "reason": f"MALFORMED ({type(exc).__name__})", "same": None, "summary": ""}
    same = None
    if decision is not None and case.recorded.get("status") == "completed":
        try:
            same = check(case, case.recorded["answer"])[0] == decision
        except (ValueError, TypeError, KeyError, AttributeError):
            same = None
    if same and case.recorded.get("app_validation") == "REJECTED":      # the live engine already refused this decision
        return {"usable": False, "reason": "SAME_DECISION_THE_ENGINE_REJECTED", "same": True, "summary": summary}
    return {"usable": True, "reason": "", "same": same, "summary": summary}
