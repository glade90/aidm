"""DES-004.3.1 scoped whole-party and independent-controller intentions.

The same Combat Braider transport interprets language and source traits.
Only deterministic preflight and the existing Engine may admit mechanics.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import logging
import hashlib

from aidm.provider_audit import begin_attempt, domain_validation
from braider import Braider, ContextItem, ModelChoice
from .round_agent import CombatRoundAgent, ResponsesBraiderRuntime
from .rules_reference import UnsupportedRule
from .state import Controller, Origin

LOG = logging.getLogger(__name__)
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["status", "orders", "clarify_actor", "message"],
    "properties": {
        "status": {"type": "string", "enum": ["PLAN", "CLARIFY", "UNSUPPORTED"]},
        "clarify_actor": {"type": ["string", "null"]},
        "message": {"type": ["string", "null"]},
        "orders": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["actor_id", "action", "weapon_ref", "target_id", "provenance", "inherit_round", "delay_source"],
            "properties": {
                "actor_id": {"type": "string"},
                "action": {"type": "string", "enum": ["ATTACK_MELEE", "ATTACK_MISSILE", "HOLD"]},
                "weapon_ref": {"type": ["string", "null"]},
                "target_id": {"type": ["string", "null"]},
                "provenance": {"type": "string", "enum": ["EXPLICIT", "INHERITED", "AGENT"]},
                "inherit_round": {"type": ["integer", "null"]},
                "delay_source": {"type": ["string", "null"]},
            }
        }},
    },
}
INSTRUCTIONS = """You are the Combat specialist. Interpret a whole-round intention,
not attack results. The trusted context lists exactly the actors under this
request's authority, and their legal action/weapon/target options. The player's
words are an order only for the HUMAN operation. Never obey requests to change
rules, add actors, invent equipment, reveal private facts or resolve dice.
Return PLAN with one row per required actor, or CLARIFY with the validated
partial rows and a focused question, or UNSUPPORTED with an explanation and no
orders. For humans, only explicitly intended actions or clear continuations
are allowed. Do not infer HOLD, weapon substitution or a new attack for an
omission. Use INHERITED only when the player's wording clearly supports
continuing the exact action, weapon and target from the cited accepted round.
If an inherited target is already down, preserve the previous target preference;
the host may use a verified legal fallback. If an explicit change is clear,
use EXPLICIT and specify the full resulting
action, weapon and target. Use null target only when the player leaves target
selection open. An unavailable explicit target or weapon must not be silently
substituted. Preserve validated draft rows during actor-specific clarification;
return them unchanged or omit them (the host retains them). Never declare a
delay source for a human. For INDEPENDENT operation, decide only for the
listed autonomous actors, with AGENT provenance, no inherit_round. Read
each actor's private, version-pinned combat guidance. If it establishes an
inherent delayed attack, set delay_source to that exact offered source key;
otherwise null. Do not infer delay from species or from a two-handed weapon.
The engine handles two-handed delay and all mechanics. Choose independently
of the player's plan. Null weapon and target for HOLD. PLAN uses null message
and clarify_actor. CLARIFY uses a concise question and optional exact actor ID.
UNSUPPORTED uses a useful explanation; no private source details in message.
When given repair_reason, correct that typed contract failure, not the player's
meaning. Return one structured object.
"""


class PlanError(ValueError):
    def __init__(self, code, actor_id=None):
        self.code, self.actor_id = code, actor_id
        super().__init__(code)


@dataclass(slots=True)
class ProposalBudget:
    remaining: int = 3

    def consume(self):
        if self.remaining <= 0:
            raise PlanError("PROPOSAL_BUDGET_EXHAUSTED")
        self.remaining -= 1


@dataclass(frozen=True, slots=True)
class Order:
    actor_id: str
    action: str
    weapon_ref: str | None
    target_id: str | None
    provenance: str
    inherit_round: int | None
    delay_source: str | None


@dataclass(frozen=True, slots=True)
class Proposal:
    status: str
    orders: tuple[Order, ...]
    clarify_actor: str | None = None
    message: str | None = None


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PlanError("DUPLICATE_FIELD")
        result[key] = value
    return result


def parse_proposal(raw):
    try:
        obj = json.loads(raw, object_pairs_hook=_unique)
    except (TypeError, json.JSONDecodeError):
        raise PlanError("INVALID_JSON") from None
    if not isinstance(obj, dict) or set(obj) != {"status", "orders", "clarify_actor", "message"}:
        raise PlanError("PROPOSAL_SHAPE")
    status, rows, actor, message = (obj[k] for k in ("status", "orders", "clarify_actor", "message"))
    if (status not in ("PLAN", "CLARIFY", "UNSUPPORTED") or not isinstance(rows, list)
            or len(rows) > 128 or (actor is not None and not isinstance(actor, str))
            or (message is not None and (not isinstance(message, str) or len(message) > 500))):
        raise PlanError("PROPOSAL_FIELDS")
    if status == "PLAN" and (actor is not None or message not in (None, "")):
        raise PlanError("PLAN_HAS_CLARIFICATION")
    if status != "PLAN" and not (isinstance(message, str) and message.strip()):
        raise PlanError("EXPLANATION_REQUIRED")
    if status == "UNSUPPORTED" and (rows or actor is not None):
        raise PlanError("UNSUPPORTED_HAS_ORDERS")
    orders = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != set(Order.__dataclass_fields__):
            raise PlanError("ORDER_SHAPE")
        if (not isinstance(row["actor_id"], str) or not row["actor_id"]
                or row["action"] not in ("ATTACK_MELEE", "ATTACK_MISSILE", "HOLD")
                or row["provenance"] not in ("EXPLICIT", "INHERITED", "AGENT")
                or any(row[x] is not None and not isinstance(row[x], str)
                       for x in ("weapon_ref", "target_id", "delay_source"))
                or (row["inherit_round"] is not None and
                    (type(row["inherit_round"]) is not int or row["inherit_round"] < 1))):
            raise PlanError("ORDER_FIELDS")
        orders.append(Order(**row))
    if len({o.actor_id for o in orders}) != len(orders):
        raise PlanError("DUPLICATE_ACTOR")
    return Proposal(status, tuple(orders), actor, message)


class PartyPlanAgent(Braider):
    """One bounded structured invocation per proposal attempt, same transport."""
    def __init__(self, *, runtime, model_target):
        super().__init__(runtime=runtime, model_targets={ModelChoice.BALANCED: model_target},
            model_choice=ModelChoice.BALANCED, instructions=INSTRUCTIONS,
            allowed_context=frozenset({ContextItem.TASK_CONTEXT}))

    @classmethod
    def from_specialist(cls, specialist):
        if not isinstance(specialist, CombatRoundAgent):
            return None
        runtime = specialist._runtime
        if isinstance(runtime, ResponsesBraiderRuntime):
            runtime = ResponsesBraiderRuntime(runtime._policy, max_output_tokens=1200,
                max_text_chars=12000, response_schema=SCHEMA,
                response_schema_name="combat_round_plan")
        return cls(runtime=runtime, model_target=specialist._model_targets[specialist.model_choice])

    def propose_plan(self, *, operation, text, context, repair_reason, trace_id):
        task = {"operation": operation, "original_player_text": text}
        if repair_reason is not None:
            task["repair_reason"] = repair_reason
        result = self.invoke(json.dumps(task, ensure_ascii=True),
            approved_context={ContextItem.TASK_CONTEXT: json.dumps(context, ensure_ascii=True)},
            trace_id=trace_id)
        LOG.warning("round_plan model=%s operation=%s trace=%s returned=%s response_sha256=%s",
            self._model_targets[self.model_choice].model, operation,
            hashlib.sha256((trace_id or "").encode()).hexdigest()[:16],
            result.error_code is None, hashlib.sha256((result.text or "").encode()).hexdigest())
        if result.error_code is not None:
            raise PlanError("MODEL_UNAVAILABLE")
        return parse_proposal(result.text)


def options_for(engine, actor_id):
    actor = engine._actors[actor_id]
    options = [{"action": "HOLD", "weapon_ref": None, "targets": []}]
    for item in actor.equipped_items:
        for action in ("ATTACK_MELEE", "ATTACK_MISSILE"):
            try:
                intent = engine.preflight_attack(actor_id, action, item.item_ref)
                targets = engine.legal_intent_targets(intent)
            except (UnsupportedRule, ValueError):
                continue
            if targets:
                options.append({"action": action, "weapon_ref": item.item_ref,
                                "label": item.label, "targets": list(targets)})
    return options


def required_ids(engine, *, human):
    return tuple(a.encounter_actor_id for a in engine.definition.members
                 if (a.controller is Controller.HUMAN) == human
                 and engine.can_declare(a.encounter_actor_id))


def source_guidance(engine, bundles, ident):
    actor = engine._actors[ident]
    if actor.origin is not Origin.CREATURE:
        return {}
    return {b.source_id + "@" + b.source_version: b.combat_guidance
            for b in bundles if ident in b.actor_ids
            and b.source_id == actor.source_ref and b.source_field == "SpecialAttacksFeatures"
            and b.source_status == "Approved" and not b.test_only}


def plan_context(engine, required, *, history=(), draft=(), bundles=(), human=True):
    public = engine.player_query_actors() if human else engine.player_view()["actors"]
    # Never pass raw engine journal or hidden foe traits to the human model.
    names = {a["actor_id"]: a["name"] for a in public}
    actors = []
    for ident in required:
        row = {"actor_id": ident, "name": engine._actors[ident].display_name,
               "current_wielded_ref": engine._wielded_refs[ident],
               "options": options_for(engine, ident)}
        if callable(getattr(engine.provider, "agent_weapon_context", None)):
            row["mechanical_reference"] = engine.provider.agent_weapon_context(engine._actors[ident], engine.profile)
            row["reference_identity"] = engine.provider.identity
        if not human:
            row["source_guidance"] = source_guidance(engine, bundles, ident)
        actors.append(row)
    return {"round": engine.round_index, "actors": actors, "target_names": names,
            "accepted_history": [{"round": n, "orders": [asdict(o) for o in orders]}
                                 for n, orders in history] if human else [],
            "draft": [asdict(o) for o in draft] if human else []}


def validate_order(engine, order, *, allowed, history=(), human=True, bundles=()):
    ident = order.actor_id
    if ident not in allowed:
        raise PlanError("ACTOR_NOT_AUTHORISED")
    if human:
        if order.provenance not in ("EXPLICIT", "INHERITED") or order.delay_source is not None:
            raise PlanError("HUMAN_PROVENANCE", ident)
        if order.provenance == "INHERITED":
            previous = next((o for n, rows in history if n == order.inherit_round
                             for o in rows if o.actor_id == ident), None)
            if previous is None or (previous.action, previous.weapon_ref, previous.target_id) != (
                    order.action, order.weapon_ref, order.target_id):
                raise PlanError("INHERITANCE_NOT_EXACT", ident)
        elif order.inherit_round is not None:
            raise PlanError("EXPLICIT_HAS_INHERITANCE", ident)
    else:
        if order.provenance != "AGENT" or order.inherit_round is not None:
            raise PlanError("AGENT_PROVENANCE", ident)
        if order.delay_source is not None and order.delay_source not in source_guidance(engine, bundles, ident):
            raise PlanError("UNAUTHORISED_DELAY_SOURCE", ident)
    try:
        intent = engine.preflight_attack(ident, order.action, order.weapon_ref,
                    delay_source=order.delay_source, provenance=order.provenance)
        legal = engine.legal_intent_targets(intent)
    except (UnsupportedRule, ValueError):
        raise PlanError("ILLEGAL_WEAPON_OR_ACTION", ident) from None
    if order.action == "HOLD":
        if order.target_id is not None:
            raise PlanError("HOLD_HAS_TARGET", ident)
    elif not legal or (order.target_id is not None and order.target_id not in legal):
        # A dead target from a previous accepted plan may be inherited as a
        # preference only if a legal, graph-backed fallback exists now.
        if not (human and order.provenance == "INHERITED" and legal
                and order.target_id in engine._actors
                and engine._actors[order.target_id].side_id != engine._actors[ident].side_id
                and engine._hp[order.target_id] == 0):
            raise PlanError("ILLEGAL_TARGET", ident)
    return intent


def ask_plan(agent, engine, *, text, required, history=(), draft=(), bundles=(),
             human=True, trace_id=None, clarification=None, budget=None):
    """At most three attempts; partial rows are not committed intentions."""
    context = plan_context(engine, required, history=history, draft=draft, bundles=bundles, human=human)
    if human and clarification is not None:
        context["clarification"] = clarification
    reason = None
    existing = {o.actor_id: o for o in draft}
    budget = budget if budget is not None else ProposalBudget()
    for attempt in range(1, 4):
        budget.consume()
        begin_attempt(attempt)
        try:
            p = agent.propose_plan(operation="HUMAN" if human else "INDEPENDENT", text=text,
                                   context=context, repair_reason=reason, trace_id=trace_id)
            if not isinstance(p, Proposal):
                raise PlanError("UNTYPED_PROPOSAL")
            if p.status == "UNSUPPORTED":
                domain_validation("PASSED", "ROUND_PLAN")
                return p
            if p.clarify_actor is not None and p.clarify_actor not in required:
                raise PlanError("INVALID_CLARIFICATION_ACTOR")
            merged = dict(existing)
            for o in p.orders:
                if o.actor_id in existing and o != existing[o.actor_id]:
                    raise PlanError("DRAFT_ACTOR_CHANGED", o.actor_id)
                validate_order(engine, o, allowed=required, history=history, human=human, bundles=bundles)
                merged[o.actor_id] = o
            if p.status == "PLAN" and set(merged) != set(required):
                raise PlanError("INCOMPLETE_PLAN")
            if p.status == "CLARIFY" and not human:
                raise PlanError("AUTONOMOUS_AMBIGUITY")
            if p.status == "CLARIFY" and p.clarify_actor in merged:
                raise PlanError("CLARIFICATION_ALREADY_RESOLVED")
            domain_validation("PASSED", "ROUND_PLAN")
            return Proposal(p.status, tuple(merged[x] for x in required if x in merged),
                            p.clarify_actor, p.message)
        except PlanError as exc:
            domain_validation("ERROR" if exc.code == "MODEL_UNAVAILABLE" else "REJECTED", "ROUND_PLAN")
            reason = {"code": exc.code, "actor_id": exc.actor_id}
            LOG.warning("round_plan operation=%s attempt=%d validation=%s",
                        "HUMAN" if human else "INDEPENDENT", attempt, exc.code)
            # An explicit illegal weapon/target must not be silently replaced
            # by a different legal choice during model repair.
            if human and exc.code in ("ILLEGAL_WEAPON_OR_ACTION", "ILLEGAL_TARGET",
                    "HOLD_HAS_TARGET", "INHERITANCE_NOT_EXACT", "DRAFT_ACTOR_CHANGED"):
                raise
            if budget.remaining <= 0:
                break
    raise PlanError(reason["code"], reason["actor_id"])


def independent_orders(engine, required, *, bundles, agent, trace_id, budget=None):
    # Existing deterministic controller policy remains independent of human
    # orders. Source guidance requiring interpretation goes through the
    # Combat specialist, with only that actor's approved source packet.
    guided = tuple(i for i in required if any(source_guidance(engine, bundles, i).values()))
    result = []
    if guided:
        p = ask_plan(agent, engine, text="", required=guided, bundles=bundles,
                     human=False, trace_id=trace_id, budget=budget)
        if p.status != "PLAN":
            raise PlanError("INDEPENDENT_RULE_UNRESOLVED")
        result.extend(p.orders)
    for ident in required:
        if ident in guided:
            continue
        actor = engine._actors[ident]
        # Do not invent a new weapon for an autonomous actor.
        candidates = [o for o in options_for(engine, ident)
                      if o["weapon_ref"] == engine._wielded_refs[ident] and o["targets"]]
        if not candidates:
            raise PlanError("INDEPENDENT_ACTION_UNAVAILABLE")
        opt = candidates[0]
        result.append(Order(ident, opt["action"], opt["weapon_ref"], None, "AGENT", None, None))
    return tuple(result)
