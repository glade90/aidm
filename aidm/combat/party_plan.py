"""DES-004.3.1 scoped whole-party and independent-controller intentions.

The same Combat Braider transport interprets language and source traits.
Only deterministic preflight and the existing Engine may admit mechanics.
"""
from __future__ import annotations
from aidm.turn_trace import traced
from aidm.prompt_registry import instructions_for, fragment_for
from aidm.geometry import SpatialError

from dataclasses import asdict, dataclass, field, replace
from copy import deepcopy
from aidm.movement import MoveIntent
import json
import logging
import hashlib
import re

from aidm.provider_audit import begin_attempt, domain_validation, prepare_parallel_audit, independent_audit_branch
from aidm.bookkeeper.light_tools import (LightProposal, LightToolbox, LightToolError, ToolRole,
                                         npc_light_commands_schema, parse_npc_proposals)
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from time import perf_counter
from braider import Braider, BraiderErrorCode, ContextItem, ModelChoice, ModelTransportUnavailable
from .casting import SpellOrder
from .initiative import MAGIC_ACTIONS, NO_WEAPON
from .round_agent import CombatRoundAgent, ResponsesBraiderRuntime
from .rules_reference import UnsupportedRule
from .spell_rules import SpellUnavailable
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
# The stationary contract and exact registry instructions are unchanged.
# Movement fields are enabled only by trusted fixture capability.
MOVEMENT_SCHEMA = deepcopy(SCHEMA)
_movement_row = MOVEMENT_SCHEMA["properties"]["orders"]["items"]
_movement_row["required"].extend(("movement","approach","tactical_reason","target_only"))
_movement_row["properties"]["approach"]={"type":"boolean","description":"True for host-resolved ordinary melee approach; movement must be null. False for exact coordinates or no movement."}
_movement_row["properties"]["target_only"]={"type":"boolean","description":"True only for a strict named-target-only order. False allows nearest living eligible fallback if the named target dies before execution."}
_movement_row["properties"]["tactical_reason"]={"type":["string","null"],"description":"Explicit bounded rationale for purposeful autonomous hold or non-routine movement; null for ordinary engagement."}
_movement_row["properties"]["movement"] = {
    "anyOf":[{"type":"null"},{"type":"object","additionalProperties":False,
        "required":["destination","maneuver"],
        "properties":{"destination":{"type":"array","items":{"type":"number"},
            "minItems":3,"maxItems":3,"description":"Absolute x,y,z feet in the supplied local frame; current position for DEFEND_POSITION."},
            "maneuver":{"type":"string","enum":["NORMAL","FIGHTING_WITHDRAWAL","RETREAT","DEFEND_POSITION"]}}}],
    "description":"Explicit movement proposal or null. HOLD plus RETREAT is move only; DEFEND_POSITION accompanies normal melee allowance. The host validates the path, allowance and actual contact."
}
# CB-02 choices describe the *purpose* of an alternative, not another
# geometry mechanic. They resolve to NORMAL under the existing referee.
# CB-01 retains its exact coordinate contract.
TACTICAL_REPOSITIONS = ("FLANK", "AMBUSH", "GUARD", "SPECIAL_MOVEMENT")
INDEPENDENT_MOVEMENT_SCHEMA = deepcopy(MOVEMENT_SCHEMA)
_independent_row = INDEPENDENT_MOVEMENT_SCHEMA["properties"]["orders"]["items"]["properties"]
_independent_row["movement"]["anyOf"][1]["properties"]["maneuver"]["enum"] = [
    *TACTICAL_REPOSITIONS, "FIGHTING_WITHDRAWAL", "RETREAT", "DEFEND_POSITION"]
_independent_row["movement"]["description"] = (
    "Null for ordinary melee attack (host binds legal approach to the target). "
    "Coordinates are only for a deliberately different tactical maneuver, with tactical_reason. "
    "FLANK, AMBUSH, GUARD and SPECIAL_MOVEMENT use normal legal movement.")
_independent_row["approach"]["description"] = (
    "True for ordinary melee advance to the selected target; movement must be null. "
    "False for an attack already in range or a deliberately different tactical maneuver.")
_independent_row["tactical_reason"]["description"] = (
    "Concise specific battlefield rationale for following or deviating from a recorded allied "
    "standing order, or for purposeful HOLD or alternate movement. Cite actual observed actors, "
    "contacts, legal options or constraints; do not invent facts. Null only for routine unmandated engagement.")
# CB-02 collective contract, scoped to hostile movement-enabled encounters.
# Keep legacy/CB-01 contracts intact for historical replay.
ASSESSMENT_FIELDS=("intelligence","cooperation","awareness","objectives","sophistication","source_basis")
COLLECTIVE_SCHEMA=deepcopy(INDEPENDENT_MOVEMENT_SCHEMA)
COLLECTIVE_SCHEMA["required"].insert(0,"assessment")
COLLECTIVE_SCHEMA["properties"]["assessment"]={"anyOf":[{"type":"null"},
    {"type":"object","additionalProperties":False,"required":list(ASSESSMENT_FIELDS),
     "properties":{k:{"type":"string"} for k in ASSESSMENT_FIELDS}}]}
COLLECTIVE_SCHEMA["properties"]["orders"]["items"]["properties"]["movement"]={"type":"null",
    "description":"Always null. The team call chooses target and weapon only; each combatant's goal spot and route "
                  "are planned in a separate per-combatant step, never in this call."}
COLLECTIVE_SCHEMA["properties"]["orders"]["items"]["properties"]["approach"]={"type":"boolean","enum":[False],
    "description":"Always false in collective mode. Do not request an approach: each attacker's goal spot and route are planned per combatant after this call."}
COLLECTIVE_SCHEMA["properties"]["orders"]["items"]["properties"]["tactical_reason"]={"type":"string",
    "description":"Required in collective mode: one short sentence on why this combatant takes this target. Never null."}
# DES-018.2.3: an autonomous combatant in an encounter that models light may also choose to handle a light. Only that
# encounter's CB-02 plans carry the extra `light_commands` list; every other plan schema, and the exact CB-02
# instructions, stay byte-for-byte what they were.
def _with_npc_light_commands(schema):
    variant = deepcopy(schema)
    variant["required"].append("light_commands")
    variant["properties"]["light_commands"] = npc_light_commands_schema()
    return variant


LIT_SCHEMA = _with_npc_light_commands(SCHEMA)
LIT_INDEPENDENT_MOVEMENT_SCHEMA = _with_npc_light_commands(INDEPENDENT_MOVEMENT_SCHEMA)
LIT_COLLECTIVE_SCHEMA = _with_npc_light_commands(COLLECTIVE_SCHEMA)
_LIT_PLAN_VARIANTS = ((SCHEMA, LIT_SCHEMA), (INDEPENDENT_MOVEMENT_SCHEMA, LIT_INDEPENDENT_MOVEMENT_SCHEMA),
                      (COLLECTIVE_SCHEMA, LIT_COLLECTIVE_SCHEMA))


# DES-001.4.2: only a player's plan in which a listed character has magic at hand can order a spell. Every other plan's
# schema stays byte-for-byte what it was.
_SPELL_FIELDS = ("spell", "way", "point_ft", "cover_ids", "spare_ids")
_SPELL_ROW = {"anyOf": [{"type": "null"}, {"type": "object", "additionalProperties": False, "required": list(_SPELL_FIELDS),
    "properties": {
        "spell": {"type": "string", "description": "Exact id from the actor's spells row."},
        "way": {"type": ["string", "null"], "description": "Exact way from can_cast; null for RELEASE or when it is missing."},
        "point_ft": {"anyOf": [{"type": "null"}, {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}],
                     "description": "An exact spot the player gave, in the supplied frame; otherwise null."},
        "cover_ids": {"type": "array", "items": {"type": "string"},
                      "description": "For a PLACE without point_ft: every creature the player wants reached."},
        "spare_ids": {"type": "array", "items": {"type": "string"},
                      "description": "Creatures the player says must not be reached."}}}],
    "description": "Only for CAST and RELEASE; null for every other action."}


def _with_spells(schema):
    variant = deepcopy(schema)
    row = variant["properties"]["orders"]["items"]
    row["properties"]["action"]["enum"] = [*row["properties"]["action"]["enum"], *MAGIC_ACTIONS]
    row["properties"]["spell"] = _SPELL_ROW
    row["required"].append("spell")
    return variant


SPELL_SCHEMA, SPELL_MOVEMENT_SCHEMA = _with_spells(SCHEMA), _with_spells(MOVEMENT_SCHEMA)


def spell_plan_variant(schema):
    return next((s for base, s in ((SCHEMA, SPELL_SCHEMA), (MOVEMENT_SCHEMA, SPELL_MOVEMENT_SCHEMA)) if schema is base), schema)


def lit_plan_variant(schema):
    """The autonomous plan schema extended with light_commands; any other schema is returned unchanged."""
    return next((lit for base, lit in _LIT_PLAN_VARIANTS if schema is base), schema)


INSTRUCTIONS = instructions_for("CB-01")


class PlanError(ValueError):
    def __init__(self, code, actor_id=None, detail=None):
        self.code, self.actor_id = code, actor_id
        self.detail = detail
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
    spell: SpellOrder | None = field(default=None, kw_only=True)        # what is cast or released, and at what


@dataclass(frozen=True, slots=True)
class MovementOrder(Order):
    movement: MoveIntent | None = None
    approach: bool = False
    tactical_reason: str | None = None
    target_only: bool = False
    tactical_maneuver: str | None = None

def order_dict(order, *, movement_enabled=False):
    row=asdict(order)
    spell=row.pop("spell")
    if spell is not None:
        row["spell"]={"spell":spell["spell"],"way":spell["way"],"point_ft":spell["point_ft"],
                      "cover_ids":spell["cover"],"spare_ids":spell["spare"]}
    move=row.pop("movement",None)
    approach=row.pop("approach",False)
    reason=row.pop("tactical_reason",None)
    target_only=row.pop("target_only",False)
    tactical_maneuver=row.pop("tactical_maneuver",None)
    if movement_enabled:
        row["approach"]=approach
        row["tactical_reason"]=reason
        row["target_only"]=target_only
        row["movement"]=None if move is None or approach else {
            "destination":move["destination"],"maneuver":tactical_maneuver or move["maneuver"],
            **({"waypoints":move["waypoints"],"contact_arc_degrees":move["contact_arc_degrees"],
                "calculated_distance_ft":move.get("claimed_feet")}
               if move.get("coordinated") else {})}
    return row

@dataclass(frozen=True, slots=True)
class Proposal:
    status: str
    orders: tuple[Order, ...]
    clarify_actor: str | None = None
    message: str | None = None
    assessment: dict | None = None
    light_commands: tuple[LightProposal, ...] = ()      # an autonomous group's accepted light handling (lit encounters)
    light_dropped: tuple = ()                           # (proposal, code, message) left out on the last permitted attempt
    new_order: bool = False                             # the question asks for another order, not for a detail of this one


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PlanError("DUPLICATE_FIELD")
        result[key] = value
    return result


def _spell_order(row) -> SpellOrder | None:
    """The typed details of one CAST or RELEASE row. Whether it is allowed is the casting desk's question, not this one's."""
    raw, magic = row.pop("spell"), row["action"] in MAGIC_ACTIONS
    if raw is None and not magic:
        return None
    if (not magic or not isinstance(raw, dict) or set(raw) != set(_SPELL_FIELDS) or not isinstance(raw["spell"], str)
            or not isinstance(raw["way"], (str, type(None)))
            or any(not isinstance(raw[k], list) or len(raw[k]) > 128 or any(not isinstance(i, str) for i in raw[k])
                   for k in ("cover_ids", "spare_ids"))
            or (raw["point_ft"] is not None and (not isinstance(raw["point_ft"], list) or len(raw["point_ft"]) != 2
                or any(type(v) not in (int, float) for v in raw["point_ft"])))):
        raise PlanError("SPELL_DETAILS_REQUIRED", row["actor_id"])
    point = raw["point_ft"]
    return SpellOrder(row["actor_id"], row["action"], raw["spell"], raw["way"], row["target_id"],
                      None if point is None else (float(point[0]), float(point[1])),
                      tuple(dict.fromkeys(raw["cover_ids"])), tuple(dict.fromkeys(raw["spare_ids"])))


@traced("raw","movement_enabled")
def parse_proposal(raw, *, movement_enabled=False, independent=False, collective=False, lit=False, spells=False):
    try:
        obj = json.loads(raw, object_pairs_hook=_unique)
    except (TypeError, json.JSONDecodeError):
        raise PlanError("INVALID_JSON") from None
    expected_fields={"status", "orders", "clarify_actor", "message"}
    if collective:
        expected_fields.add("assessment")
    # A lit encounter's autonomous plan may carry `light_commands` (the wire schema requires it; an absent list is an
    # empty one). Any other plan carrying it, or any other extra field, is the wrong shape.
    allowed_fields = expected_fields | ({"light_commands"} if lit else set())
    if not isinstance(obj, dict) or not expected_fields <= set(obj) <= allowed_fields:
        raise PlanError("PROPOSAL_SHAPE")
    lights = ()
    if lit and "light_commands" in obj:
        try:
            lights = parse_npc_proposals(obj["light_commands"])
        except LightToolError as exc:
            raise PlanError(exc.code) from None
    assessment=obj.get("assessment")
    if collective and assessment is not None and (not isinstance(assessment,dict)
             or set(assessment)!=set(ASSESSMENT_FIELDS)
             or any(not isinstance(v,str) or not 0<len(v.strip())<=300
                    for v in assessment.values())):
        raise PlanError("INVALID_STRATEGIC_ASSESSMENT")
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
        expected=(set(Order.__dataclass_fields__)-{"spell"}) | ({"spell"} if spells else set()) | (
            {"movement","approach","tactical_reason","target_only"} if movement_enabled else set())
        if not isinstance(row, dict) or set(row) != expected:
            raise PlanError("ORDER_SHAPE")
        if (not isinstance(row["actor_id"], str) or not row["actor_id"]
                or row["action"] not in ("ATTACK_MELEE", "ATTACK_MISSILE", "HOLD", *(MAGIC_ACTIONS if spells else ()))
                or row["provenance"] not in ("EXPLICIT", "INHERITED", "AGENT")
                or any(row[x] is not None and not isinstance(row[x], str)
                       for x in ("weapon_ref", "target_id", "delay_source"))
                or (row["inherit_round"] is not None and
                    (type(row["inherit_round"]) is not int or row["inherit_round"] < 1))):
            raise PlanError("ORDER_FIELDS")
        row=dict(row)
        spell=_spell_order(row) if spells else None
        if spell is not None and row["provenance"]=="INHERITED":     # the same spell once more is a new casting
            row["provenance"],row["inherit_round"]="EXPLICIT",None
        if movement_enabled:
            movement=row.pop("movement")
            if (type(row["approach"]) is not bool or type(row["target_only"]) is not bool
                    or (row["target_only"] and (row["target_id"] is None or row["action"]=="HOLD"))
                    or (row["tactical_reason"] is not None and
                        (not isinstance(row["tactical_reason"],str) or not row["tactical_reason"].strip()
                         or len(row["tactical_reason"])>240))
                    or (row["approach"] and (movement is not None or row["action"]!="ATTACK_MELEE"))):
                raise PlanError("ORDER_FIELDS",row["actor_id"])
            if collective and row["approach"]:
                raise PlanError("COLLECTIVE_PATH_REQUIRED",row["actor_id"])
            tactical_maneuver=None
            if collective and movement is not None:
                raise PlanError("COLLECTIVE_ROUTE_NOT_ACCEPTED",row["actor_id"])
            if movement is not None:
                try:
                    fields={"destination","maneuver"}
                    if type(movement) is not dict or set(movement)!=fields or type(movement["destination"]) is not list:
                        raise ValueError("Invalid movement shape")
                    maneuver=movement["maneuver"]
                    if independent and maneuver in TACTICAL_REPOSITIONS:
                        tactical_maneuver=maneuver
                        maneuver="NORMAL"
                    bends=movement.get("waypoints",[])
                    if not isinstance(bends,list) or len(bends)>8 or any(not isinstance(x,list) for x in bends):
                        raise ValueError("Invalid waypoints")
                    movement=MoveIntent(row["actor_id"],tuple(movement["destination"]),maneuver,
                        waypoints=tuple(tuple(x) for x in bends))
                except (TypeError,ValueError):
                    raise PlanError("ORDER_FIELDS",row["actor_id"]) from None
            orders.append(MovementOrder(**row,movement=movement,tactical_maneuver=tactical_maneuver,spell=spell))
        else:
            orders.append(Order(**row,spell=spell))
    if len({o.actor_id for o in orders}) != len(orders):
        raise PlanError("DUPLICATE_ACTOR")
    return Proposal(status, tuple(orders), actor, message, assessment, lights)



def tactical_projection(context):
    """Compact, read-only CB02 view; no tactics or mechanical decisions in Python.

    Accept both the full host context and the previous wire view for trace replay.
    Shared facts retain exact source keys and actor-specific associations.
    """
    if context.get("movement_mode") not in ("REVIEWED_DATABASE", "SYNTHETIC_FIXTURE"):
        return context
    result = {k: v for k, v in context.items()
              if k not in ("actors", "movement_contract", "autonomous_mandates", "graph_version")}
    if context.get("collective_tactics"):
        result["graph_version"]=context["graph_version"]
    result["actors"] = []
    # Repeated identical source data is transmitted once, never merged across
    # conflicting records. Each actor retains its own source references.
    shared = {}
    def share(kind, value):
        records = shared.setdefault(kind, {})
        for key, existing in records.items():
            if existing == value:
                return key
        key = str(len(records) + 1)
        records[key] = value
        return key

    for original in context["actors"]:
        row = {k: v for k, v in original.items()
               if k not in ("options", "mechanical_reference", "reference_identity",
                            "engagement_summary", "source_guidance")}
        options = []
        for option in original["options"]:
            if option["action"] == "HOLD":
                continue  # Always available as a contract action; not an attack opportunity.
            o = {k: v for k, v in option.items()
                 if k not in ("targets", "currently_legal_targets", "engagement_target_ids",
                              "attack_eligible_pre_move_ids")}
            o["attack_eligible_pre_move_ids"] = option.get(
                "currently_legal_targets", option.get("attack_eligible_pre_move_ids", []))
            o["engagement_target_ids"] = option.get("targets", option.get("engagement_target_ids", []))
            options.append(o)
        row["options"] = options
        # Ordinary approach previews inform target selection, never a
        # model-authorized coordinate choice. Keep alternative candidates distinctly scoped.
        movement = dict(row.get("movement", {}))
        approaches = movement.get("approach_options", [])
        reposition = movement.pop("reposition_options", None)
        if reposition is not None:
            movement["alternative_reposition_options"] = reposition
        row["movement"] = movement
        row["engagement_summary"] = {
            "attack_in_range": list(dict.fromkeys(
                t for o in options for t in o["attack_eligible_pre_move_ids"])),
            "contact_reachable": [a["target_id"] for a in approaches if a["reaches_footprint_contact"]],
            "advance_without_contact": [a["target_id"] for a in approaches if not a["reaches_footprint_contact"]],
        }
        if "mechanical_reference" in original:
            row["weapon_capabilities"] = [
                {k: v for k, v in weapon.items() if k not in ("source", "revision")}
                for weapon in original["mechanical_reference"]]
        if "reference_identity" in original:
            result.setdefault("rules_reference_identity", original["reference_identity"])
        if original.get("source_guidance"):
            row["source_guidance_ref"] = share("source_guidance", original["source_guidance"])
        if original.get("own_monster_tactics"):
            facts = original["own_monster_tactics"]
            row["own_monster_tactics"] = {k: v for k, v in facts.items() if k != "description"}
            if "description" in facts:
                row["monster_source_ref"] = share("monster_source", facts)
        if original.get("selected_attack_doctrine"):
            doctrine = original["selected_attack_doctrine"]
            row["selected_attack_doctrine"] = {k: v for k, v in doctrine.items() if k != "policy"}
            if "policy" in doctrine:
                row["attack_doctrine_ref"] = share("attack_doctrine", doctrine)
        priority = ("actor_id", "name", "influence", "engagement_summary", "options", "movement",
                    "selected_attack_doctrine", "standing_orders", "own_monster_tactics")
        result["actors"].append({**{k: row[k] for k in priority if k in row}, **row})
    if shared:
        result["shared_actor_facts"] = shared
    # Environment action lists and geometry prose duplicate the contract.
    if "environment" in result:
        result["environment"] = {k: v for k, v in result["environment"].items()
                                 if k not in ("supported_actions", "unsupported_actions", "geometry_guidance")}
    return {**{k: result[k] for k in ("combat_objective", "round", "actors", "shared_actor_facts")
                if k in result}, **result}


def live_step_resolver(runtime):
    """Resolver bound to the live provider's transport, credential, model and timeout."""
    policy=getattr(runtime,"_policy",None)
    if not isinstance(runtime,ResponsesBraiderRuntime) or policy is None or not hasattr(policy,"_transport"):
        return None
    from aidm.combat import destination_step
    def resolve(engine, context, rows, order):
        results,intents,waves=destination_step.resolve_side(policy._transport,policy._api_key,policy.model,
            engine,context,rows,order,parallel=policy.allows_parallel_planning)
        return results,intents,waves
    return resolve


class PartyPlanAgent(Braider):
    """One bounded structured invocation per proposal attempt, same transport."""
    def __init__(self, *, runtime, model_target, collective_enabled=False, step_resolver=None):
        self.collective_enabled=collective_enabled
        self.step_resolver=step_resolver
        super().__init__(runtime=runtime, model_targets={ModelChoice.BALANCED: model_target},
            model_choice=ModelChoice.BALANCED, instructions=INSTRUCTIONS,
            allowed_context=frozenset({ContextItem.TASK_CONTEXT}))

    @classmethod
    def from_specialist(cls, specialist, *, collective_enabled=False):
        if not isinstance(specialist, CombatRoundAgent):
            return None
        runtime = specialist._runtime
        if isinstance(runtime, ResponsesBraiderRuntime):
            runtime = ResponsesBraiderRuntime(runtime._policy, max_output_tokens=1200,
                max_text_chars=12000, response_schema=SCHEMA,
                response_schema_name="combat_round_plan")
        return cls(runtime=runtime, model_target=specialist._model_targets[specialist.model_choice],
                   collective_enabled=collective_enabled,
                   step_resolver=live_step_resolver(runtime) if collective_enabled else None)

    @property
    def parallel_planning(self):
        return isinstance(self._runtime,ResponsesBraiderRuntime) and self._runtime._policy.allows_parallel_planning

    def propose_plan(self, *, operation, text, context, repair_reason, trace_id):
        task = {"operation": operation, "original_player_text": text}
        if repair_reason is not None:
            task["repair_reason"] = repair_reason
        wire_context = tactical_projection(context) if operation == "INDEPENDENT" else context
        result = self.invoke(json.dumps(task, ensure_ascii=True),
            approved_context={ContextItem.TASK_CONTEXT: json.dumps(wire_context, ensure_ascii=True)},
            trace_id=trace_id,
            _instructions=instructions_for({"HUMAN":"CB-01","INDEPENDENT":"CB-02"}[operation]))
        LOG.warning("round_plan model=%s operation=%s trace=%s returned=%s response_sha256=%s",
            self._model_targets[self.model_choice].model, operation,
            hashlib.sha256((trace_id or "").encode()).hexdigest()[:16],
            result.error_code is None, hashlib.sha256((result.text or "").encode()).hexdigest())
        if result.error_code is BraiderErrorCode.MODEL_TRANSPORT_UNAVAILABLE:
            domain_validation("ERROR", "ROUND_PLAN")
            raise ModelTransportUnavailable()
        if result.error_code is not None:
            # Not an outage (that is ModelTransportUnavailable above): the provider answered, but the reply was cut off at our
            # own output limit or was no usable text. The technical log has its provider_status and token counts.
            LOG.warning("round_plan reply_unusable operation=%s provider_reached=True",operation)
            raise PlanError("MODEL_UNAVAILABLE")
        return parse_proposal(result.text,movement_enabled=context.get("movement_mode") in ("SYNTHETIC_FIXTURE","REVIEWED_DATABASE"), independent=operation=="INDEPENDENT",collective=bool(context.get("collective_tactics")),
                              lit=operation=="INDEPENDENT" and isinstance(context.get("lighting"),dict),
                              spells=operation=="HUMAN" and "spell_contract" in context)


def options_for(engine, actor_id):
    actor = engine._actors[actor_id]
    options = [{"action": "HOLD", "weapon_ref": None, "targets": []}]
    for item in actor.equipped_items:
        for action in ("ATTACK_MELEE", "ATTACK_MISSILE"):
            try:
                intent = engine.preflight_attack(actor_id, action, item.item_ref)
                targets = engine.legal_intent_targets(intent)
                offered = engine.legal_intent_targets(intent,prospective=True) if engine._movement_enabled else targets
            except (UnsupportedRule, ValueError):
                continue
            if offered:
                option={"action": action, "weapon_ref": item.item_ref,
                        "label": item.label, "targets": list(offered)}
                if engine._movement_enabled:
                    option["currently_legal_targets"]=list(targets)
                options.append(option)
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


def _own_previous_round(engine, required):
    """Actor's own previous choices and results, not opposing plans or HP."""
    if engine.round_index<=1:
        return {}
    rows={i:{"round":engine.round_index-1,"declared_action":None,
             "declared_target":None,"declared_movement":False,"actual_movement_ft":0.0,
             "attack_outcome":None,"tactical_reason":None} for i in required}
    for event in reversed(engine.journal_for_round(engine.round_index-1)):
        if event.kind=="ROUND_INTENTIONS_ACCEPTED":
            for intent in event.details.get("intents",()):
                ident=intent.get("actor_id")
                if ident in rows:
                    rows[ident]["declared_action"]=intent.get("action")
                    rows[ident]["declared_target"]=intent.get("target_preference")
                    rows[ident]["tactical_reason"]=intent.get("tactical_reason")
            for move in event.details.get("movement_intentions",()):
                if move.get("actor_id") in rows:
                    rows[move["actor_id"]]["declared_movement"]=True
        elif event.kind=="MOVEMENT_COMMITTED":
            for receipt in event.details.get("receipts",()):
                if receipt.get("actor_id") in rows:
                    rows[receipt["actor_id"]]["actual_movement_ft"]+=receipt["actual_feet"]
        elif event.actor_id in rows and event.kind in (
                "MELEE_RESOLVED","MISSILE_RESOLVED","ACTION_HELD",
                "NO_LEGAL_MELEE_TARGET","NO_LEGAL_MISSILE_TARGET","ATTACK_FORFEITED","INCAPACITATED_SKIP"):
            rows[event.actor_id]["attack_outcome"]=event.kind
    return rows


def _reposition_options(engine, ident, grant, grants, snapshot, here):
    """Bounded legal straight segments; offers options, never chooses a tactic."""
    from math import cos, sin, pi, nextafter, hypot
    from aidm.movement import _support
    from aidm.computed_geometry import CONTACT_FT
    scene=engine.definition.battleground.computed_scene
    shape=next(a for a in scene.actors if a.actor_id==ident)
    p=(here.x_ft,here.y_ft,here.z_ft)
    graph=engine.spatial_provider
    options=[]
    for bearing in range(8):
        angle=bearing*pi/4
        dx,dy=cos(angle),sin(angle)
        length=grant.feet
        for axis,direction in enumerate((dx,dy)):
            if abs(direction)<1e-12:
                continue
            extent=_support(shape,axis*pi/2)
            limit=scene.upper[axis]-extent if direction>0 else scene.lower[axis]+extent
            length=min(length,(limit-p[axis])/direction)
        if length<=CONTACT_FT:
            continue
        length=nextafter(length,0.0)
        dest=(p[0]+dx*length,p[1]+dy*length,p[2])
        for _ in range(8):
            if hypot(dest[0]-p[0],dest[1]-p[1])<=grant.feet:
                break
            dest=(nextafter(dest[0],p[0]),nextafter(dest[1],p[1]),p[2])
        try:
            receipt=graph.preview_move(MoveIntent(ident,dest),grants,
                expected_version=snapshot.graph_snapshot_version,round_index=engine.round_index)
        except SpatialError:
            continue
        if receipt.actual_feet>CONTACT_FT:
            options.append({"destination":list(receipt.destination),
                            "distance_ft":receipt.actual_feet})
    return options


def _label_sightings(engine, ident, visible):
    """DES-018.2.3: an opposing actor is DIRECT only when THIS actor itself sees it (light, daylight or infravision).

    A target seen only by a side-mate stays in the packet as OWN_SIDE, so a combatant is never told it sees what
    it cannot. Allies are untouched: allied awareness is a separate rule.
    """
    mine=engine._actors[ident].side_id
    for row in visible:
        if engine._actors[row["actor_id"]].side_id==mine:
            continue
        sight=engine.sight_of(ident,row["actor_id"])
        seen=sight is not None and sight.visible is True
        row["observation"]="DIRECT" if seen else "OWN_SIDE"
        if seen and sight.basis is not None:
            row["sight_basis"]=sight.basis
        elif not seen:
            row.pop("apparent_wielded_weapon",None)   # what it wields cannot be made out by this actor


def _party_awareness(engine, ident, visible, snapshot):
    """Read-only tactical projection plus bounded receipts of actual sightings.

    The NPC knows party identities, not hidden current positions. Current
    contacts require both endpoints in the admitted observation set. A stale
    sighting is never added to the visible actor list or legal target menu.
    """
    observed = {v["actor_id"]: v for v in visible}
    allies = []
    contacts = []
    for ally in engine.definition.party.members:
        aid = ally.encounter_actor_id
        if aid == ident:
            continue
        known = {"actor_id":aid, "name":ally.display_name, "observation":"UNOBSERVED"}
        key = (ident, aid)
        if aid in observed:
            sight = observed[aid]
            known["observation"] = sight["observation"]
            # No private HP, ability, inventory, or unobservable condition facts.
            known["apparent_status"] = ("DOWN" if engine._is_dead(aid) else
                "INCAPACITATED" if engine._verified_unable_to_observe(aid) else "NOT_DOWN")
            sight["apparent_status"] = known["apparent_status"]
            engine._npc_ally_observations[key] = (
                tuple(sight["position_ft"]), engine.round_index, snapshot.graph_snapshot_version)
            if known["apparent_status"] != "DOWN":
                for oid, other in observed.items():
                    if other["relationship"] != "OPPONENT":
                        continue
                    fact = engine.spatial_provider.get_facts(aid,oid,
                        expected_version=snapshot.graph_snapshot_version)
                    if fact.melee_eligible is True and fact.has_line_of_sight is True:
                        contacts.append({"ally_actor_id":aid,"opponent_actor_id":oid})
        elif key in engine._npc_ally_observations:
            point, round_index, version = engine._npc_ally_observations[key]
            known.update(last_known_position_ft=list(point),last_seen_round=round_index,
                         last_seen_graph_version=version)
        allies.append(known)
    return {"known_allies":allies,"observed_melee_contacts":contacts}


def _around_friend(engine, ident, friend, opponents, snapshot, grants):
    """DES-001.4.2: what this combatant can see of its friend's danger, and the way to him. Facts only: what to do about them
    is its own decision. A party NPC gets facts of the same kind for its standing orders (allied_awareness).
    """
    from aidm.movement import footprint_gap
    graph,version=engine.spatial_provider,snapshot.graph_snapshot_version
    at={n.entity_id:(n.x_ft,n.y_ft,n.z_ft) for n in snapshot.nodes}
    shapes={a.actor_id:a for a in engine.definition.battleground.computed_scene.actors}
    def gap(who,spot=None):
        value=footprint_gap(spot or at[who],shapes[who],at[friend],shapes[friend])
        return None if value is None else round(max(value,0.0),1)
    earlier,struck={},set()
    for event in engine.journal_for_round(engine.round_index-1) if engine.round_index>1 else ():
        if event.kind=="MOVEMENT_COMMITTED":
            for receipt in event.details["receipts"]:
                earlier.setdefault(receipt["actor_id"],tuple(receipt["origin"]))
        elif event.kind in ("MELEE_RESOLVED","MISSILE_RESOLVED") and event.details.get("target_id")==friend:
            struck.add(event.actor_id)
    foes=[]
    for foe in opponents:
        near=graph.get_facts(friend,foe,expected_version=version)
        row={"actor_id":foe,"gap_to_friend_ft":gap(foe),
             "in_melee_with_friend":near.melee_eligible is True and near.has_line_of_sight is True}
        if engine.round_index>1:
            before=gap(foe,earlier[foe]) if foe in earlier else row["gap_to_friend_ft"]
            row["came_closer_to_friend_last_round_ft"]=(None if before is None or row["gap_to_friend_ft"] is None else
                                                        round(max(before-row["gap_to_friend_ft"],0.0),1))
            row["attacked_friend_last_round"]=foe in struck
        foes.append(row)
    result={"own_gap_to_friend_ft":gap(ident),"opponents_nearest_to_friend_first":sorted(
        foes,key=lambda f:(f["gap_to_friend_ft"] is None,f["gap_to_friend_ft"] or 0.0,f["actor_id"]))}
    grant=next((g for g in grants if g.actor_id==ident),None)
    if grant is not None and grant.feet>0 and not engine._engaged(ident):
        try:
            receipt=graph.best_approach(ident,friend,grants,expected_version=version,round_index=engine.round_index)
            # A round point a hair short of the limit: whoever copies it with fewer digits must not exceed the allowance.
            here,there=at[ident],receipt.destination
            if receipt.actual_feet>1:
                part=1-0.1/receipt.actual_feet
                spot=(*(round(a+(b-a)*part,1) for a,b in zip(here[:2],there[:2])),there[2])
                receipt=graph.preview_move(MoveIntent(ident,spot),grants,expected_version=version,round_index=engine.round_index)
                result["way_to_friend_this_round"]={"destination":list(receipt.destination),"distance_ft":round(receipt.actual_feet,1),
                                                    "gap_then_left_ft":gap(ident,receipt.destination)}
        except SpatialError:
            pass                    # no straight way that the referee would accept: then none is offered
    return result


def _influence_facts(engine, ident, held, names, visible, snapshot=None, grants=()):
    """DES-001.4.2: whose friend this autonomous combatant is, what it agreed to, and who else is who. Ids are what it sees."""
    seen={v["actor_id"] for v in visible} if visible is not None else set(names)
    ours=engine._actors[held.source_id].side_id
    others=[a for a in names if a in seen and a not in (ident,held.source_id)]
    opponents=[a for a in others if engine.acts_for(a)!=ours]
    return {"friend_id":held.source_id,"friend_name":engine._actors[held.source_id].display_name,
            "friend_in_sight":held.source_id in seen,
            "how_it_takes_requests":held.takes_requests,
            "agreed_instruction":None if held.instruction is None else
                {"text":held.instruction.text,"about":[{"actor_id":a,"name":engine._actors[a].display_name}
                                                       for a in held.instruction.concerns]},
            "friends_companions_ids":[a for a in others if engine.acts_for(a)==ours],
            "former_ally_ids":opponents,
            **({"around_friend":_around_friend(engine,ident,held.source_id,opponents,snapshot,grants)}
               if snapshot is not None and held.source_id in seen else {})}


@traced("required","history","draft","human")
def plan_context(engine, required, *, history=(), draft=(), bundles=(), human=True, collective=False):
    movement=engine._movement_enabled
    if not human and movement:
        # Own-side view, not a player-view projection. No character sheet,
        # player orders, hidden enemy roster or raw journal in the packet.
        sides={engine._actors[i].side_id for i in required}
        if len(sides)!=1:
            raise PlanError("ACTOR_NOT_AUTHORISED")
        side=next(iter(sides))
        names={}
        for a in engine.definition.members:
            ident=a.encounter_actor_id
            # A party member is a known identity, even when out of sight or
            # down. Only actual sightings may reveal its current position/state.
            if engine._is_dead(ident) and not (side==engine._party and a.side_id==side):
                continue
            if a.side_id==side:
                names[ident]=a.display_name
            elif any(engine.side_observes(i,ident) and engine._side_sees(i,ident) for i in required):
                names[ident]="Observed opponent"
        held=engine.influence_on(required[0]) if len(required)==1 else None
        if held is not None:            # it knows its friend by name, and whomever they have spoken about
            friend=engine._actors[held.source_id]
            for ident in tuple(names):
                other=engine._actors[ident]
                if other.side_id==friend.side_id:
                    known=other is friend or held.instruction is not None and ident in held.instruction.concerns
                    names[ident]=other.display_name if known else f"Companion of {friend.display_name}"
    else:
        public=engine.player_query_actors() if human else engine.player_view()["actors"]
        names={a["actor_id"]:a["name"] for a in public}
    actors = []
    own_previous=_own_previous_round(engine,required) if movement and not human else {}
    if movement:
        try:
            grants={g.actor_id:g for g in engine.current_movement_grants()
                    if engine.effect_denial(g.actor_id,"MOVE") is None}
        except ValueError:
            raise PlanError("ILLEGAL_WEAPON_OR_ACTION") from None
        graph=engine.spatial_provider
        snapshot=graph.snapshot()
        nodes={n.entity_id:n for n in snapshot.nodes}
        shapes={a.actor_id:a for a in engine.definition.battleground.computed_scene.actors}
        grant_tuple=tuple(grants.values())
    for ident in required:
        row = {"actor_id": ident, "name": engine._actors[ident].display_name,
               "current_wielded_ref": engine._wielded_refs[ident],
               "options": options_for(engine, ident)}
        if engine.effects is not None:
            in_force=engine.effects.briefing(ident)
            for effect in in_force:                 # conduct towards "the one who did this" needs to say who that is
                if effect["created_by"] not in names:
                    effect["created_by"]=None
            if in_force:
                row["active_effects"]=in_force      # the rule texts this combatant must act under, and what they prevent
        if engine.lighting_enabled:
            row["lighting"]=engine.lighting_actor_context(ident)
            if not human:
                # Never an order: an autonomous combatant handles a light through the plan's light_commands list.
                row["lighting"]["handle_a_light_with"]="light_commands"
        if engine._missile_scene is not None:
            # DES-001.3.2: why an equipped weapon is not among the options, from the engine, never for a model to guess.
            refused=[{"action":action,"weapon_ref":i.item_ref,"code":r.code,"reason":r.text}
                     for i in engine._actors[ident].equipped_items for action in ("ATTACK_MELEE","ATTACK_MISSILE")
                     if (r:=engine.attack_refusal(ident,action,i.item_ref)) is not None]
            if refused:
                row["attacks_refused_now"]=refused
        if movement and not human:
            for option in row["options"]:
                option["targets"]=[t for t in option["targets"] if t in names]
                if "currently_legal_targets" in option:
                    option["currently_legal_targets"]=[t for t in option["currently_legal_targets"] if t in names]
            row["own_condition_codes"]=([c.code for c in engine._condition_state.get_active(ident).active]
                                        if engine._condition_state is not None else [])
            row["own_current_hp"]=engine._hp[ident]
            row["own_max_hp"]=engine._actors[ident].hp_max
            row["available_ammunition"]={w:n for (a,w),n in engine._ammo.items() if a==ident}
            row["own_previous_round"]=own_previous.get(ident)
            actor=engine._actors[ident]
            if actor.side_id==engine.definition.party.side.side_id and actor.origin is not Origin.CREATURE:
                orders=engine.standing_order_for(ident)
                row["standing_orders"]={"status":"RECORDED" if orders else "MISSING",
                    "orders":orders,"commanding_pc_ref":actor.commanding_pc_ref}
                row["own_class_level_ref"]=actor.class_level_ref
                from aidm.combat.rules_reference import effective_ability_score
                abilities={}
                for ability in actor.ability_scores:
                    try:
                        abilities[ability.name]=effective_ability_score(actor,ability.name)[0]
                    except UnsupportedRule:
                        continue
                row["own_abilities"]=abilities
            elif actor.origin is Origin.CREATURE and actor.tactical_source_ref is not None:
                row["own_monster_tactics"]={"source_ref":actor.tactical_source_ref,
                    "alignment":actor.tactical_alignment,"description":actor.tactical_description}
        if not movement and not human:
            # Preserve the historical stationary wire for unchanged mandates,
            # while passing any actual replacement or clearance to CB-02.
            actor = engine._actors[ident]
            if actor.commanding_pc_ref is not None:
                mandate = engine.standing_order_for(ident)
                if mandate != actor.standing_orders:
                    row["standing_orders"] = {"status":"RECORDED" if mandate else "MISSING",
                        "orders":mandate,"commanding_pc_ref":actor.commanding_pc_ref}
        if human:
            from aidm.character_identity import public_identity
            row.update(public_identity(engine._actors[ident]))
            # Keep exact IDs and player-visible labels adjacent to each legal choice.
            for option in row["options"]:
                option["target_choices"] = [
                    {"target_id": t, "name": names[t]}
                    for t in option["targets"] if t in names]
        if movement:
            here=nodes[ident]
            grant=grants.get(ident)
            visible=[]
            for target in names:
                if target==ident or target not in nodes: continue
                direct=(engine.actor_observes(ident,target) if not human and engine._actors[ident].side_id==engine._party
                        else graph.get_facts(ident,target,expected_version=snapshot.graph_snapshot_version).has_line_of_sight is True)
                if not direct and (human or not engine.side_observes(ident,target)):
                    continue
                n=nodes[target]
                observation={"actor_id":target,"position_ft":[n.x_ft,n.y_ft,n.z_ft],
                             "observation":"DIRECT" if direct else "OWN_SIDE"}
                if not human:
                    other=engine._actors[target]
                    held=engine.influence_on(ident)
                    observation["relationship"]=("FRIEND" if held is not None and target==held.source_id else
                        "COMPANION_OF_FRIEND" if held is not None and engine.acts_for(target)==engine._actors[held.source_id].side_id else
                        "FORMER_ALLY" if held is not None else "OPPONENT" if engine.opposed(ident,target) else "ALLY")
                    if engine.has_turned(target):
                        observation["turned_on_its_own_side"]=True
                    shape=shapes.get(target)
                    if shape is not None and shape.height_ft is not None:
                        observation["apparent_height_ft"]=shape.height_ft
                    item=next((x for x in other.equipped_items if x.item_ref==engine._wielded_refs[target]),None)
                    if item is not None and direct:
                        observation["apparent_wielded_weapon"]=item.label
                visible.append(observation)
            if engine.lighting_enabled:
                _label_sightings(engine,ident,visible)
            approaches=[]
            # Only observed targets and actual offered melee options. The
            # read-only Geometry tool computes a bounded straight path.
            visible_ids={v["actor_id"] for v in visible}
            targets=dict.fromkeys(t for opt in row["options"] if opt["action"]=="ATTACK_MELEE"
                                  for t in opt["targets"] if t in visible_ids)
            currently_engaged=engine._engaged(ident)
            from aidm.movement import footprint_gap
            from aidm.computed_geometry import CONTACT_FT
            if not collective and grant is not None and grant.feet>0 and not currently_engaged:
                for target in targets:
                    if graph.get_facts(ident,target,expected_version=snapshot.graph_snapshot_version).melee_eligible is True:
                        continue
                    try:
                        receipt=graph.best_approach(ident,target,grant_tuple,
                            expected_version=snapshot.graph_snapshot_version,round_index=engine.round_index)
                    except SpatialError:
                        continue
                    if receipt.actual_feet>0:
                        option={"target_id":target,"destination":list(receipt.destination),
                                "distance_ft":receipt.actual_feet}
                        if not human:
                            other=nodes[target]
                            gap=footprint_gap(receipt.destination,shapes[ident],
                                (other.x_ft,other.y_ft,other.z_ft),shapes[target])
                            option["remaining_footprint_gap_ft"]=gap
                            option["reaches_footprint_contact"]=gap is not None and gap<=CONTACT_FT
                        approaches.append(option)
            reposition=[]
            if (not collective and not human and grant is not None and grant.feet>0 and not currently_engaged
                    and not any(o["reaches_footprint_contact"] for o in approaches)):
                reposition=_reposition_options(engine,ident,grant,grant_tuple,snapshot,here)
            row["movement"]={"position_ft":[here.x_ft,here.y_ft,here.z_ft],
                 "currently_engaged":currently_engaged,
                 **({"reposition_options":reposition} if not human else {}),
                "approach_options":approaches,
                **({"nearest_melee_target":engine.nearest_target(ident,tuple(dict.fromkeys(
                    t for opt in row["options"] if opt["action"]=="ATTACK_MELEE"
                    for t in opt.get("currently_legal_targets",()))))} if human else {}),
                "allowance_ft":None if grant is None else grant.feet,
                "visible_actor_positions":visible,
                "maneuvers":["NORMAL","FIGHTING_WITHDRAWAL","RETREAT","DEFEND_POSITION"] if grant is not None else []}
            if not human and engine._actors[ident].side_id==engine._party:
                row["allied_awareness"] = _party_awareness(engine,ident,visible,snapshot)
        if not human and (held:=engine.influence_on(ident)) is not None:
            row["influence"]=(_influence_facts(engine,ident,held,names,visible,snapshot,grant_tuple) if movement else
                              _influence_facts(engine,ident,held,names,None))
        if callable(getattr(engine.provider, "agent_weapon_context", None)):
            row["mechanical_reference"] = engine.provider.agent_weapon_context(engine._actors[ident], engine.profile)
            row["reference_identity"] = engine.provider.identity
        if not human:
            row["source_guidance"] = source_guidance(engine, bundles, ident)
        actors.append(row)
    result={"round": engine.round_index, "actors": actors, "target_names": names,
            "accepted_history": [{"round": n, "orders": [order_dict(o,movement_enabled=movement) for o in orders]}
                                 for n, orders in history] if human else [],
            "draft": [order_dict(o,movement_enabled=movement) for o in draft] if human else []}
    if human and (gone:=engine.out_of_sight()):
        result["seen_earlier_and_out_of_sight_now"]=gone        # so that an order naming one of them is not taken for another
    if movement:
        result["movement_mode"]=("REVIEWED_DATABASE" if engine._reviewed_movement is not None else "SYNTHETIC_FIXTURE")
        result["graph_version"]=snapshot.graph_snapshot_version
        if not human:
            scene=engine.definition.battleground.computed_scene
            result["environment"]={"bounds_ft":[list(scene.lower),list(scene.upper)],
                "open_space_no_cover":scene.open_space_no_cover,
                "supported_actions":["ATTACK_MELEE","ATTACK_MISSILE","HOLD"],
                "unsupported_actions":["CAST_SPELL"],
                "geometry_guidance":"Only current observed locations and verified options; actual path and attack eligibility are rechecked by the referee."}
            admitted=set(required)
            for row in actors:
                admitted.update(t for option in row["options"] for t in option["targets"])
                admitted.update(v["actor_id"] for v in row["movement"]["visible_actor_positions"])
                admitted.update(a["actor_id"] for a in row.get("allied_awareness",{}).get("known_allies",()))
            result["target_names"]={k:v for k,v in names.items() if k in admitted}
        if human or side==engine._party:
            ours=[{"actor_id":a,"friend_id":held.source_id,"agreed_instruction":held.instruction and held.instruction.text}
                  for a in (names if human else result["target_names"]) if (held:=engine.influence_on(a)) is not None
                  and engine._actors[held.source_id].side_id==engine._party and not engine._is_dead(a)]
            if ours:
                result["under_our_influence"]=ours
    if engine.lighting_enabled:
        result["lighting"]=engine.lighting_context(required,human=human)
    if collective:
        from aidm.combat.collective import collective_context
        result.update(collective_context(engine,required,result,grants))
    return result


def _weapon_words(value):
    # Evidence grounding, not a command grammar: names come exclusively
    # from the current actor's authoritative equipment catalogue.
    return re.findall(r"\w+", value.casefold())


def _weapon_candidates(engine, ident, quote):
    """Equipment-name evidence only; never interpret a command phrase."""
    items = engine._actors[ident].equipped_items
    words = _weapon_words(quote)
    def matches(i):
        names = (_weapon_words(i.label), _weapon_words(i.item_ref))
        return any(n and (any(words[k:k+len(n)] == n for k in range(len(words)))
            or any(len(w) >= 3 and n[-1].endswith(w) for w in words))
            for n in names)
    candidates = {i.item_ref for i in items if matches(i)}
    if not candidates:
        for action in ("ATTACK_MELEE","ATTACK_MISSILE"):
            if action.rsplit("_",1)[-1].casefold() not in words:
                continue
            for i in items:
                try:
                    engine.preflight_attack(ident,action,i.item_ref,provenance="EXPLICIT")
                except (UnsupportedRule,ValueError):
                    continue
                candidates.add(i.item_ref)
    return candidates


def ground_weapon_switch(engine, scoped, text, switch, *, selected_speaker=None):
    """Ground only the typed semantic proposal in the last utterance and catalogue."""
    ident = switch.actor_id
    if (not isinstance(ident, str) or ident not in scoped
            or not isinstance(switch.weapon_ref, str)
            or not isinstance(switch.quote, str) or not switch.quote.strip() or switch.quote not in text
            or not isinstance(switch.weapon_quote, str) or not switch.weapon_quote.strip()
            or switch.weapon_quote not in switch.quote
            or _weapon_candidates(engine, ident, switch.weapon_quote) != {switch.weapon_ref}):
        raise PlanError("UNGROUNDED_WEAPON_SWITCH", ident)
    # Party mode must identify the intended PC in the actual utterance.
    # Selected-PC mode already supplies authority for first-person language.
    # Check named actors in either mode so a switch cannot be attributed to
    # the wrong named character. Names are catalogue data, not command verbs.
    words = _weapon_words(switch.quote)
    named = set()
    for actor in engine.definition.members:
        for label in (actor.display_name, actor.encounter_actor_id):
            parts = _weapon_words(label)
            if parts and any(words[i:i+len(parts)] == parts for i in range(len(words))):
                named.add(actor.encounter_actor_id)
    if (named and named != {ident}) or (selected_speaker is None and named != {ident}):
        raise PlanError("UNGROUNDED_WEAPON_SWITCH_ACTOR", ident)
    return ident, switch.weapon_ref


def ground_intent_updates(engine, required, text, updates, previous=(), pending=(None, "")):
    """Ground DM observations without making optional model fields mandatory.

    A weapon grant requires literal evidence in the latest player statement.
    A redundant mention of the selected weapon is not a switch, and a
    mistaken, ungrounded alternate claim must not itself block a routine
    attack. For the latter, defer interpretation to CB-01 with ONLY the
    selected weapon authorised; never automatically compile the attack.
    A real but conflicting equipment reference still requires resolution.

    `pending` is whom the open question was put to, and the words that led to it. DES-001.4.2: a caster's words about a
    spell, or his answer to a question about one ("Orc 3"), are never settled here as a weapon or an ordinary attack,
    whatever they were called: CB-01 reads them together with the question. The same holds for an attack while he keeps
    magic ready, because "at Orc 3" can mean that.
    """
    magic = engine.casting
    asked_about_magic = pending[0] if magic is not None and magic.names_a_spell(pending[1]) else None
    weapons = dict(previous)
    ordinary = {}
    alternatives = {}
    unverified = set()
    continuations = {}
    visible = {a["actor_id"] for a in engine.player_query_actors()}
    for u in updates:
        if u.actor_id not in required or not u.quote or u.quote not in text:
            raise PlanError("UNGROUNDED_PLAYER_INTENT", u.actor_id)
        ident = u.actor_id
        if getattr(u, "inherit_round", None) is not None:
            continuations[ident] = u.inherit_round
            continue
        if magic is not None and magic.is_caster(ident) and (ident == asked_about_magic or magic.names_a_spell(u.quote)):
            continue
        if u.weapon_ref is not None:
            selected = weapons.get(ident, engine._wielded_refs[ident])
            item = next((i for i in engine._actors[ident].equipped_items
                         if i.item_ref == u.weapon_ref), None)
            evidence = (_weapon_candidates(engine,ident,u.weapon_quote)
                        if u.weapon_quote and u.weapon_quote in u.quote else set())
            if item is not None and evidence == {u.weapon_ref}:
                weapons[ident] = u.weapon_ref
            elif _weapon_candidates(engine,ident,u.quote) - {selected}:
                # Actual words identify another/ambiguous available weapon.
                # Do not turn a potentially explicit switch into a default.
                raise PlanError("UNGROUNDED_WEAPON_CHOICE", ident)
            elif u.weapon_ref == selected:
                # No state change is being authorised; the model merely
                # restated a fact that the host already knows.
                LOG.warning("weapon_claim actor=%s disposition=REDUNDANT_DEFAULT_IGNORED",ident)
            else:
                # No literal evidence for an alternate weapon. It is not an
                # authorisation and is not, by itself, a player ambiguity.
                # CB-01 interprets the original utterance independently,
                # with current equipment only. Do not auto-compile this row:
                # an explicit unsupported choice must not become an attack.
                unverified.add(ident)
                LOG.warning("weapon_claim actor=%s disposition=UNVERIFIED_SWITCH_DISCARDED",ident)
        elif u.weapon_quote is not None:
            # A quote without any equipment identity cannot authorise a
            # change. Have CB-01 interpret the utterance instead of assuming
            # that a possibly unsupported choice means a default attack.
            unverified.add(ident)
            LOG.warning("weapon_claim actor=%s disposition=UNIDENTIFIED_WEAPON_DISCARDED",ident)
        if magic is not None and magic.is_caster(ident) and magic.kept(ident):
            continue
        if u.ordinary_attack:
            if u.target_id is not None and (u.target_id not in engine._actors
                    or engine._actors[u.target_id].side_id == engine._actors[ident].side_id):
                raise PlanError("UNGROUNDED_PLAYER_TARGET", ident)
            ordinary[ident] = u.target_id
        if u.target_alternatives:
            if any(t not in visible or t not in engine._actors or
                   engine._actors[t].side_id == engine._actors[ident].side_id
                   for t in u.target_alternatives):
                raise PlanError("UNGROUNDED_PLAYER_TARGET",ident)
            alternatives[ident] = u.target_alternatives
    return weapons, ordinary, alternatives, unverified, continuations


def _ordinary_order(engine, ident, target, weapons, required, history):
    """Compile an independently interpreted ordinary attack, not a tactic."""
    weapon = weapons.get(ident, engine._wielded_refs[ident])
    try:
        if engine._missile_scene is not None and engine.provider.weapon(weapon, engine.profile).attack_mode == "both":
            return None  # "Throws" and "stabs" are different orders, even when only one is legal now: read the words.
    except UnsupportedRule:
        return None
    actions = []
    for action in ("ATTACK_MELEE", "ATTACK_MISSILE"):
        try:
            engine.preflight_attack(ident, action, weapon, provenance="EXPLICIT")
        except (UnsupportedRule, ValueError):
            continue
        actions.append(action)
    if len(actions) != 1:
        return None  # A genuinely different attack mode may need interpretation.
    action = actions[0]
    row = (MovementOrder(ident, action, weapon, target, "EXPLICIT", None, None,
                         approach=action == "ATTACK_MELEE")
           if engine._movement_enabled else
           Order(ident, action, weapon, target, "EXPLICIT", None, None))
    try:
        row = bind_movement_order(engine, row, human=True)
        validate_order(engine, row, allowed=required, history=history,
                       authorized_weapons=weapons)
    except PlanError:
        # Preserve the requested target for the specialist to explain or
        # clarify. Do not substitute a legal target or execute an illegal one.
        return None
    return row


def _refused_attack(engine, ident, weapon):
    """The engine's reason when NO attack with this weapon is legal now and it can say why; else None."""
    reason = None
    for action in ("ATTACK_MISSILE", "ATTACK_MELEE"):
        try:
            engine.preflight_attack(ident, action, weapon, provenance="EXPLICIT")
            return None
        except (UnsupportedRule, ValueError):
            reason = reason or engine.attack_refusal(ident, action, weapon)
    return reason


def ask_for_orders(engine, missing, orders, *, before="") -> Proposal:
    """The host's question for the whole order of everybody who has none yet. It goes to the party when they are several."""
    names, one = [engine._actors[i].display_name for i in missing], len(missing) == 1
    who = names[0] if one else f"{', '.join(names[:-1])} and {names[-1]}"
    return Proposal("CLARIFY", tuple(orders), missing[0] if one else None,
                    f"{before}What {'does' if one else 'do'} {who} do this round?", new_order=True)


def _ask_about(engine, required, refused, orders):
    """The host's own question about orders the rules refuse now. True by construction, so never a model's wording."""
    who = next(i for i in required if i in refused)
    if getattr(refused[who], "asks", False):        # DES-001.4.2: only one detail of a spell is missing, so ask just that
        others = dict.fromkeys(refused[i].text for i in required if i in refused and i != who)
        return Proposal("CLARIFY", orders, who, " ".join((*others, refused[who].text)))
    reasons = " ".join(dict.fromkeys(refused[i].text for i in required if i in refused))
    return Proposal("CLARIFY", orders, who, f"{reasons} What does {engine._actors[who].display_name} do instead?", new_order=True)


def _names(engine, ident, words) -> bool:
    return re.search(rf"(?<!\w){re.escape(engine._actors[ident].display_name)}(?!\w)", words, re.IGNORECASE) is not None


def _target_refused(engine, order):
    """Why the opponent of this order, or any opponent at all, cannot be attacked now: the referee's words for its player."""
    return engine.target_refusal(order.actor_id, order.action, order.target_id, approach=getattr(order, "approach", False))


def _spell_left_out(engine, context, proposal, text, clarification):
    """The caster whose player orders a spell, when the planner answers with words of its own instead of writing that down."""
    asked = clarification or {}
    return next((row["actor_id"] for row in context["actors"] if proposal.status != "PLAN" and "spells" in row
                 and proposal.clarify_actor in (None, row["actor_id"])
                 and all(o.actor_id != row["actor_id"] for o in proposal.orders)
                 and engine.casting.names_a_spell(
                     f"{text} {asked.get('question') or ''}" if asked.get("actor_id") == row["actor_id"] else text)), None)


def _why_refused(engine, order):
    """Why this order is not legal now, in words for its player, or None. Never a die, never a spell spent."""
    if order.action not in MAGIC_ACTIONS:
        return engine.attack_refusal(order.actor_id, order.action, order.weapon_ref)
    try:
        return engine.cast_refusal(order.spell)
    except SpellUnavailable:
        raise ModelTransportUnavailable() from None


def _offer_spells(engine, context, addressed, settled, clarified) -> None:
    """DES-001.4.2: what each caster can do with magic now, for the plan of a player who may be asking for it.

    Only for a caster the player speaks about, and not when that order is already settled as something else, because the
    first look at a spell can cost a model call.
    """
    if engine.casting is None:
        return
    for actor in context["actors"]:
        ident = actor["actor_id"]
        if engine.casting.is_caster(ident) and ident not in settled and (
                addressed is None or ident in addressed or ident == clarified):
            try:
                actor["spells"] = engine.casting.menu(ident)
            except SpellUnavailable:
                raise ModelTransportUnavailable() from None
            context["spell_contract"] = engine.casting.texts.planner


def _continuation_order(engine, ident, round_number, required, history, weapons):
    """Copy accepted semantics, not model-authored target/weapon data."""
    previous = next((o for n, rows in history if n == round_number
                     for o in rows if o.actor_id == ident), None)
    if previous is None:
        raise PlanError("INHERITANCE_NOT_EXACT", ident)
    # Preserve exact explicit movement; recompute only semantic approach
    # using the existing geometry binding and current legal constraints.
    row = replace(previous, provenance="INHERITED", inherit_round=round_number)
    if row.action in MAGIC_ACTIONS:         # the same spell once more is a new casting: it needs another preparation
        row = replace(row, provenance="EXPLICIT", inherit_round=None)
    if getattr(row, "approach", False):
        row = replace(row, movement=None)
    if row.action not in NO_WEAPON and row.weapon_ref != engine._wielded_refs[ident]:
        raise PlanError("WEAPON_SWITCH_REQUIRES_EXPLICIT_CHOICE", ident)
    row = bind_movement_order(engine, row, human=True)
    validate_order(engine, row, allowed=required, history=history, authorized_weapons=weapons)
    return row


@traced("order","human")
def bind_movement_order(engine, order, *, human):
    """Bind semantic ordinary approach to full-precision host geometry.

    Null attack target means relative nearest; a human's named target
    remains named. Explicit movement is never silently shortened/replaced.
    """
    if not engine._movement_enabled or not isinstance(order,MovementOrder):
        return order
    if not human and order.action == "ATTACK_MELEE":
        move = order.movement
        if move is not None and move.coordinated:
            return order
        # An ordinary attack never grants the model authority to choose a
        # generic destination. Historical NORMAL coordinate proposals (including
        # the COMBAT-007 capture) retain action, weapon and opponent, not the
        # contradictory coordinates. Explicit typed alternatives are different.
        if not order.tactical_maneuver and (move is None or move.maneuver == "NORMAL"):
            if move is not None or order.approach:
                order = replace(order, approach=True, movement=None)
            else:
                try:
                    intent = engine.preflight_attack(order.actor_id, order.action, order.weapon_ref,
                        delay_source=order.delay_source, provenance=order.provenance)
                    legal = engine.legal_intent_targets(intent)
                except (UnsupportedRule, ValueError):
                    raise PlanError("ILLEGAL_WEAPON_OR_ACTION", order.actor_id) from None
                if (order.target_id is None and not legal) or (order.target_id is not None and order.target_id not in legal):
                    order = replace(order, approach=True)
    if order.action!="ATTACK_MELEE" or not order.approach:
        return order
    try:
        try:
            intent=engine.preflight_attack(order.actor_id,order.action,order.weapon_ref,
                delay_source=order.delay_source,provenance=order.provenance)
        except (UnsupportedRule,ValueError):
            # Illegal human weapon/action is not a geometry problem. Never
            # permit a path repair to reinterpret an explicit weapon choice.
            if human:
                raise PlanError("ILLEGAL_WEAPON_OR_ACTION",order.actor_id) from None
            raise
        legal=engine.legal_intent_targets(intent)
        target=order.target_id
        if target is None or (human and order.provenance=="INHERITED" and not order.target_only and target in engine._actors and engine._is_dead(target)):
            if legal:
                target=engine.nearest_target(order.actor_id,legal)
            else:
                target=engine.nearest_target(order.actor_id,engine.legal_intent_targets(intent,prospective=True),require_los=False)
        if target is None or target not in engine.legal_intent_targets(intent,prospective=True):
            raise PlanError("ILLEGAL_TARGET",order.actor_id)
        # Retain an explicit automatic approach even when zero travel is
        # needed: the movement checkpoint re-evaluates current geometry.
        grant=engine.current_movement_grants()
        graph=engine.spatial_provider
        receipt=graph.best_approach(order.actor_id,target,grant,
            expected_version=graph.snapshot().graph_snapshot_version,round_index=engine.round_index)
        return replace(order,movement=MoveIntent(order.actor_id,receipt.destination,"NORMAL",target))
    except (UnsupportedRule,SpatialError,ValueError) as exc:
        if isinstance(exc,PlanError): raise
        raise PlanError("MOVEMENT_PATH_REJECTED",order.actor_id,"MOVEMENT_NOT_VERIFIED") from None


@traced("order","allowed","human")
def validate_order(engine, order, *, allowed, history=(), human=True, bundles=(),
                   authorized_weapons=None):
    ident = order.actor_id
    move=getattr(order,"movement",None)
    if move is not None and (not engine._movement_enabled or not isinstance(move,MoveIntent) or move.actor_id!=ident):
        raise PlanError("ILLEGAL_WEAPON_OR_ACTION",ident)
    target_only=getattr(order,"target_only",False)
    if type(target_only) is not bool or (target_only and (not engine._movement_enabled or order.target_id is None or order.action=="HOLD")):
        raise PlanError("INVALID_TARGET_POLICY",ident)
    if ident not in allowed:
        raise PlanError("ACTOR_NOT_AUTHORISED")
    tactical_maneuver = getattr(order, "tactical_maneuver", None)
    if tactical_maneuver is not None and (human or tactical_maneuver not in TACTICAL_REPOSITIONS
            or move is None or move.maneuver != "NORMAL" or getattr(order,"approach",False)):
        raise PlanError("INVALID_TACTICAL_MANEUVER", ident)
    if not human and move is not None:
        alternative = tactical_maneuver is not None or move.maneuver != "NORMAL"
        if (alternative or move.coordinated) and not getattr(order,"tactical_reason",None):
            raise PlanError("UNJUSTIFIED_TACTICAL_MANEUVER", ident)
        if (order.action == "ATTACK_MELEE" and not alternative and not move.coordinated
                and not getattr(order,"approach",False)):
            raise PlanError("UNBOUND_OFFENSIVE_MOVEMENT", ident)
    if human:
        if order.provenance not in ("EXPLICIT", "INHERITED") or order.delay_source is not None:
            raise PlanError("HUMAN_PROVENANCE", ident)
        if order.provenance == "INHERITED":
            previous = next((o for n, rows in history if n == order.inherit_round
                             for o in rows if o.actor_id == ident), None)
            if previous is None or (previous.action, previous.weapon_ref, previous.target_id,
                    getattr(previous,"approach",False),getattr(previous,"target_only",False)) != (order.action, order.weapon_ref, order.target_id,getattr(order,"approach",False),target_only) or (
                        not getattr(order,"approach",False) and getattr(previous,"movement",None)!=move):
                raise PlanError("INHERITANCE_NOT_EXACT", ident)
            if order.action!="HOLD" and order.weapon_ref!=engine._wielded_refs[ident]:
                # Repeating a prior round cannot silently re-equip a weapon.
                # A player-authorised switch is a fresh explicit intention.
                raise PlanError("WEAPON_SWITCH_REQUIRES_EXPLICIT_CHOICE", ident)
        elif order.inherit_round is not None:
            raise PlanError("EXPLICIT_HAS_INHERITANCE", ident)
        if order.action not in NO_WEAPON and order.weapon_ref != engine._wielded_refs[ident]:
            if order.weapon_ref not in {i.item_ref for i in engine._actors[ident].equipped_items}:
                raise PlanError("ILLEGAL_WEAPON_OR_ACTION", ident)
            if (authorized_weapons or {}).get(ident) != order.weapon_ref:
                raise PlanError("WEAPON_SWITCH_REQUIRES_EXPLICIT_CHOICE", ident)
    else:
        if order.provenance != "AGENT" or order.inherit_round is not None:
            raise PlanError("AGENT_PROVENANCE", ident)
        if order.delay_source is not None and order.delay_source not in source_guidance(engine, bundles, ident):
            raise PlanError("UNAUTHORISED_DELAY_SOURCE", ident)
    if order.action in MAGIC_ACTIONS and (not human or order.weapon_ref is not None or move is not None or target_only
                                          or order.spell is None):
        raise PlanError("SPELL_IS_THE_WHOLE_ACTION", ident)
    try:
        intent = engine.preflight_attack(ident, order.action, order.weapon_ref,
                    delay_source=order.delay_source, provenance=order.provenance)
    except (UnsupportedRule, ValueError):
        refusal = engine.attack_refusal(ident, order.action, order.weapon_ref)
        raise PlanError(refusal.code if refusal is not None and not human else "ILLEGAL_WEAPON_OR_ACTION", ident) from None
    if order.action in MAGIC_ACTIONS:
        refusal = _why_refused(engine, order)
        if refusal is not None:
            raise PlanError(refusal.code, ident)
        return intent
    if move is not None:
        try:
            engine.preflight_move(move,intent,engine.current_movement_grants())
        except (UnsupportedRule, ValueError) as exc:
            reason={"Movement allowance exceeded":"ALLOWANCE_EXCEEDED",
                    "Destination outside planar footprint bounds":"DESTINATION_OUTSIDE_BOUNDS",
                    "Retreat cannot attack":"RETREAT_CANNOT_ATTACK",
                    "Defend position cannot move":"DEFEND_CANNOT_MOVE",
                    "Defend position requires normal melee allowance":"DEFEND_REQUIRES_MELEE",
                    "Normal movement cannot disengage from melee":"WITHDRAWAL_OR_RETREAT_REQUIRED"}.get(str(exc),"MOVEMENT_NOT_VERIFIED")
            raise PlanError("MOVEMENT_PATH_REJECTED",ident,reason) from None
    try:
        legal = engine.legal_intent_targets(intent,prospective=move is not None or (
            engine._movement_enabled and order.action=="ATTACK_MELEE" and order.target_id is None))
    except (UnsupportedRule, ValueError):
        raise PlanError("ILLEGAL_WEAPON_OR_ACTION", ident) from None
    if order.action == "HOLD":
        if not human and engine._movement_enabled and not getattr(order,"tactical_reason",None):
            # Require the agent's declared purpose, never substitute a tactic.
            raise PlanError("UNJUSTIFIED_HOLD",ident)
        if order.target_id is not None:
            raise PlanError("HOLD_HAS_TARGET", ident)
    elif not legal or (order.target_id is not None and order.target_id not in legal):
        # A dead target from a previous accepted plan may be inherited as a
        # preference only if a legal, graph-backed fallback exists now.
        if not (human and order.provenance == "INHERITED" and not target_only and legal
                and order.target_id in engine._actors
                and engine._actors[order.target_id].side_id != engine._actors[ident].side_id
                and engine._is_dead(order.target_id)):
            raise PlanError("ILLEGAL_TARGET", ident)
    return intent


_LIGHT_PROBLEM_WORDS = {
    "LIGHT_ACTOR_NOT_AUTHORISED": "A combatant directs only its own light handling",
    "LIGHT_COMMAND_LIMIT": "A combatant handles one light a round",
    "LIGHT_SOURCE_CONFLICT": "A light source is handled once a round",
    "LIGHT_ACTION_REPLACES_ATTACK": "That light action replaces the combatant's attack",
}


def _npc_light_problem(engine, proposal, orders, required, seen_actors, seen_sources):
    """The typed PlanError one proposed light command earns, or None when it is legal. Changes nothing."""
    if proposal.actor_id not in required:
        return PlanError("LIGHT_ACTOR_NOT_AUTHORISED", proposal.actor_id)
    if proposal.actor_id in seen_actors:
        return PlanError("LIGHT_COMMAND_LIMIT", proposal.actor_id)
    if proposal.source_id in seen_sources:
        return PlanError("LIGHT_SOURCE_CONFLICT", proposal.actor_id)
    arguments = {"actor_id": proposal.actor_id, "source_id": proposal.source_id,
                 **({"to_actor_id": proposal.to_actor_id} if proposal.to_actor_id is not None else {})}
    receipt = LightToolbox(engine, role=ToolRole.NPC, actors=(proposal.actor_id,),
                           namespace="npc-preview").call(proposal.tool, arguments, preview=True)
    if not receipt.accepted:
        return PlanError("LIGHT_COMMAND_REFUSED", proposal.actor_id,
                         {"command": proposal.command, "source_id": proposal.source_id,
                          "refusal": receipt.code, "message": receipt.message})
    order = orders.get(proposal.actor_id)
    if receipt.consumed_action and (order is None or order.action != "HOLD"):
        return PlanError("LIGHT_ACTION_REPLACES_ATTACK", proposal.actor_id)
    return None


def validate_npc_lights(engine, proposals, orders, required, *, final=False):
    """DES-018.2.3: check an autonomous group's proposed light commands against the typed Bookkeeper rules. Changes nothing.

    Returns (accepted, dropped). Python is the authority (the model only proposes). Every entry is a typed tool call the
    Bookkeeper would accept or refuse; an illegal one is a repairable PlanError carrying the Bookkeeper's own reason, and
    nothing here carries a light out (that happens atomically when the engine accepts the round, after every attack has
    been validated). A combatant directs only itself, at most one light command a round, no source is handled twice, and
    a command that spends the combatant's action replaces its attack: its order in the same plan must then be HOLD.

    final=True is the group's last permitted attempt. A light is an optional extra, so on that attempt an illegal command
    is left out (and reported in `dropped` as (proposal, code, message)) rather than costing the round its whole plan;
    nothing illegal is ever carried out either way.
    """
    accepted, dropped, seen_actors, seen_sources = [], [], set(), set()
    for proposal in proposals:
        problem = _npc_light_problem(engine, proposal, orders, required, seen_actors, seen_sources)
        if problem is None:
            seen_actors.add(proposal.actor_id)
            seen_sources.add(proposal.source_id)
            accepted.append(proposal)
        elif not final:
            raise problem
        else:
            detail = problem.detail or {}
            dropped.append((proposal, detail.get("refusal", problem.code),
                            detail.get("message") or _LIGHT_PROBLEM_WORDS.get(problem.code, problem.code)))
    return tuple(accepted), tuple(dropped)


@traced("text","required","history","draft","human","clarification")
def ask_plan(agent, engine, *, text, required, history=(), draft=(), bundles=(),
             human=True, trace_id=None, clarification=None, budget=None,
             active_combat=False, authorized_weapons=None, ordinary_attacks=None, addressed_actors=None,
             target_alternatives=None, unverified_weapon_claims=None, continuation_rounds=None,
             active_speaker=None, questions_put=None, fully_read=False):
    """At most three attempts; partial rows are not committed intentions.

    `questions_put` counts the questions that the present matter has already led to without an answer that settled anything.
    `fully_read`: the DM found orders in every word of the text, so there is nothing left in it for the planner to find.
    """
    started=perf_counter()
    if not human:
        text,history,draft="",(),()
    collective=bool(not human and engine._movement_enabled and required
                    and getattr(agent,"collective_enabled",False)
                    and all(engine._actors[i].side_id!=engine._party and engine.influence_on(i) is None for i in required))
    context = plan_context(engine, required, history=history, draft=draft, bundles=bundles, human=human, collective=collective)
    if human and active_speaker is not None:
        # Only the selected actor is in this planning packet. First-person
        # references are relative to this verified identity, not the target
        # or currently pending clarification actor.
        context["active_speaker"] = active_speaker
        context["speaker_scope"] = "I/me/my refer to active_speaker; cover only the supplied actor. Other player rows are retained by the host."
    if human:
        repeated={o.actor_id for n, rows in history for o in rows
                  if (continuation_rounds or {}).get(o.actor_id)==n and o.action not in MAGIC_ACTIONS}
        _offer_spells(engine, context, addressed_actors, {*(ordinary_attacks or {}), *(target_alternatives or {}), *repeated},
                      (clarification or {}).get("actor_id"))
    if engine.casting is not None and ("under_our_influence" in context or not human and any(
            "active_effects" in row or "influence" in row
            or any(v.get("turned_on_its_own_side") for v in row.get("movement",{}).get("visible_actor_positions",()))
            for row in context["actors"])):
        context["active_effects_contract"]=engine.casting.texts.effects
    context_ms=(perf_counter()-started)*1000
    if active_combat and not human and not engine._movement_enabled:
        # DES-004.3.2: the host has entered an active opposed battle. Supply
        # its purpose, not the player's secret orders or an invented target.
        # Use the measured S15 wording for melee-only opportunities. This is
        # a prototype default until Encounter supplies explicit objectives.
        actions = {o["action"] for row in context["actors"] for o in row["options"]}
        kind = "melee combat" if actions - {"HOLD"} == {"ATTACK_MELEE"} else "combat"
        context["combat_objective"] = (
            f"The listed actors are engaged in active hostile {kind}. "
            "Their objective is to defend themselves and overcome their opponents."
        )
    if not human and engine.lighting_enabled:
        # DES-018.2.3: versioned, owner-reviewed guidance for light handling. Context only, so the exact CB-02
        # instructions (and every unlit encounter's wire) are unchanged.
        context["npc_light_contract"]=fragment_for("CB-02","npc_light_contract")
    if engine._movement_enabled:
        if human:
            context["movement_contract"]=fragment_for("CB-01","movement_contract")
        if not human and active_combat:
            # No blanket aggressive objective for allied NPCs. Their mandate
            # is independent of a hostile creature's selected Rules decision.
            context["combat_objective"]={"active_combat":True,"actor_specific":True}
            reviewed=engine._reviewed_movement
            selected=() if reviewed is None else reviewed.profile.selected(
                "HOSTILE_MONSTER_TACTICS","DEFAULT_ATTACK_MODE")
            if selected:
                decision=selected[0]
                for row in context["actors"]:
                    actor=engine._actors[row["actor_id"]]
                    if (actor.side_id!=engine.definition.party.side.side_id and actor.origin is Origin.CREATURE
                            and "influence" not in row
                            and actor.tactical_source_ref is not None
                            and (actor.tactical_description or row.get("source_guidance"))
                            and (actor.tactical_alignment or "").strip().upper()==decision.selected_value["alignment"]):
                        row["selected_attack_doctrine"]={"rule_id":decision.rule_id,
                            "revision":decision.revision,"policy":decision.selected_value,
                            "opposed_active_encounter":True}

    authorized_weapons = authorized_weapons or {}
    ordinary_attacks = ordinary_attacks or {}
    target_alternatives = target_alternatives or {}
    unverified_weapon_claims = unverified_weapon_claims or set()
    continuation_rounds = continuation_rounds or {}
    resolved = {}
    refused = {}        # actor -> why the attack its player ordered is not legal now (DES-001.3.2)
    questions_put = len((clarification or {}).get("earlier_player_text", ())) if questions_put is None else questions_put
    if human:
        # Only the currently wielded or independently authorised weapon is
        # offered to the planner. Other inventory is not a tactical menu.
        for actor in context["actors"]:
            ident = actor["actor_id"]
            selected = authorized_weapons.get(ident, engine._wielded_refs[ident])
            actor["authorized_weapon_ref"] = selected
            actor["options"] = [o for o in actor["options"]
                                if o["weapon_ref"] in (None, selected)]
            if "lighting" in actor and selected != engine._wielded_refs[ident]:
                # COMBAT-012: the chosen weapon replaces the one in hand; count the hands that way.
                actor["lighting"] = engine.lighting_actor_context(ident, weapon_ref=selected)
                actor["replaces_wielded_ref"] = engine._wielded_refs[ident]
            if "attacks_refused_now" in actor:
                actor["attacks_refused_now"] = [r for r in actor["attacks_refused_now"] if r["weapon_ref"] == selected]
        for ident, target in ordinary_attacks.items():
            if ident in unverified_weapon_claims:
                continue
            row = _ordinary_order(engine, ident, target, authorized_weapons, required, history)
            if row is not None:
                resolved[ident] = row
            else:
                reason = _refused_attack(engine, ident, authorized_weapons.get(ident, engine._wielded_refs[ident]))
                if reason is not None:
                    refused[ident] = reason
        context["resolved_ordinary_attacks"] = [
            order_dict(o,movement_enabled=engine._movement_enabled) for o in resolved.values()]
        context["ordinary_target_preferences"] = ordinary_attacks
        if continuation_rounds:
            repeated = {}
            for ident, n in continuation_rounds.items():
                before = next((o for r, rows in history if r == n for o in rows if o.actor_id == ident), None)
                reason = _why_refused(engine, before) if before is not None else None
                if reason is not None:
                    refused[ident] = reason
                    continue
                try:
                    repeated[ident] = _continuation_order(engine, ident, n, required, history, authorized_weapons)
                except PlanError as exc:
                    if exc.code != "ILLEGAL_TARGET":
                        raise
                    refused[ident] = _target_refused(engine, before)
            context["resolved_continuations"] = [
                order_dict(o,movement_enabled=engine._movement_enabled) for o in repeated.values()]
            resolved.update(repeated)
        if unverified_weapon_claims:
            context["unverified_weapon_claim_actor_ids"] = [i for i in required if i in unverified_weapon_claims]
        context["unresolved_target_alternatives"] = target_alternatives
        if addressed_actors is not None:
            context["addressed_actor_ids"] = [i for i in required if i in addressed_actors]
        if clarification is not None:
            context["clarification"] = clarification
    reason = None
    repair_choices = None
    repair_rows = None
    existing = {o.actor_id: o for o in draft
                if o.actor_id not in ordinary_attacks and o.actor_id not in target_alternatives
                and o.actor_id not in continuation_rounds}
    existing.update(resolved)
    for ident in refused:
        existing.pop(ident, None)
    # Whom the DM read no order for. When it read orders in every word, and no word names them, there is none to be found.
    unasked = {i for i in required if addressed_actors and active_speaker is None and i not in addressed_actors}
    silent = {i for i in unasked if fully_read and not _names(engine, i, text)}
    if refused and all(i in resolved or i in refused or i in silent or (
            i in existing and addressed_actors is not None and i not in addressed_actors) for i in required):
        # Everybody else is settled and Python knows the reason: no model call can add anything.
        return _ask_about(engine, required, refused, tuple(existing[i] for i in required if i in existing))
    left = [i for i in required if i not in existing]
    if left and silent.issuperset(left) and set(addressed_actors) <= set(resolved):
        return ask_for_orders(engine, left, (existing[i] for i in required if i in existing))
    budget = budget if budget is not None else ProposalBudget()
    insisted = set()    # what the planner has been asked for once more in this declaration: then its answer stands
    for attempt in range(1, 4):
        budget.consume()
        begin_attempt(attempt)
        merged = dict(existing)
        try:
            p = agent.propose_plan(operation="HUMAN" if human else "INDEPENDENT", text=text,
                                   context=context, repair_reason=reason, trace_id=trace_id)
            if not isinstance(p, Proposal):
                raise PlanError("UNTYPED_PROPOSAL")
            if (human and "SPELL_ORDER_REQUIRED" not in insisted
                    and (caster := _spell_left_out(engine, context, p, text, clarification)) is not None):
                # DES-001.4.2: whether and at whom it can be cast is not the planner's to judge, and the host asks for what is
                # missing. What it answers now stands: the player may really want a spell and a blow at once.
                insisted.add("SPELL_ORDER_REQUIRED")
                raise PlanError("SPELL_ORDER_REQUIRED", caster)
            if p.status == "UNSUPPORTED" and refused:
                p = _ask_about(engine, required, refused, ())
            if p.status == "UNSUPPORTED":
                if human and set(existing) == set(required) and resolved:
                    raise PlanError("RESOLVED_INTENT_REJECTED")
                domain_validation("PASSED", "ROUND_PLAN")
                return p
            if p.clarify_actor is not None and p.clarify_actor not in required:
                raise PlanError("INVALID_CLARIFICATION_ACTOR")
            if human and repair_choices is not None:
                for o in p.orders:
                    prior=repair_choices.get(o.actor_id)
                    if prior is None or (o.action,o.weapon_ref,o.target_id,o.provenance,o.inherit_round,o.delay_source,
                            getattr(getattr(o,"movement",None),"maneuver",None),getattr(o,"approach",False),getattr(o,"target_only",False),o.spell)!=prior:
                        raise PlanError("MOVEMENT_REPAIR_CHANGED_ACTION",o.actor_id)
            if collective and p.status == "PLAN":
                from aidm.combat.collective import resolve_routes
                p, engine._last_route_trace = resolve_routes(agent, engine, context, p)
            for raw in p.orders:
                if raw.actor_id not in required:
                    raise PlanError("ACTOR_NOT_AUTHORISED")
                if human and raw.actor_id in refused:
                    continue        # its attack is not legal now: ask the player, never accept a substitute
                if human and raw.actor_id in target_alternatives:
                    # Genuine player alternatives are not permission to pick.
                    continue
                if human and addressed_actors is not None and raw.actor_id in existing and raw.actor_id not in addressed_actors:
                    # Only the independently identified affected actor can
                    # revise a stored intention. Preserve others exactly.
                    continue
                if human and raw.actor_id in resolved:
                    # The DM independently interpreted a plain attack and the
                    # host has preflighted it. CB-01 cannot overwrite the
                    # target or equipment; no model-generated tactic is used.
                    if raw != resolved[raw.actor_id]:
                        LOG.warning("resolved_order retained_grounded_intent actor=%s", raw.actor_id)
                    continue
                if human and raw.actor_id in ordinary_attacks:
                    if raw.action == "HOLD" or raw.target_id != ordinary_attacks[raw.actor_id]:
                        raise PlanError("RESOLVED_TARGET_CHANGED",raw.actor_id)
                if human and raw.provenance=="EXPLICIT" and raw.action not in NO_WEAPON:
                    selected=authorized_weapons.get(raw.actor_id,engine._wielded_refs[raw.actor_id])
                    if raw.weapon_ref is None:
                        raw=replace(raw,weapon_ref=selected)
                    elif raw.weapon_ref!=selected:
                        if raw.weapon_ref not in {i.item_ref for i in engine._actors[raw.actor_id].equipped_items}:
                            raise PlanError("ILLEGAL_WEAPON_OR_ACTION",raw.actor_id)
                        # Retry against the host-approved weapon, never grant
                        # the proposal its own authority.
                        raise PlanError("UNAUTHORISED_WEAPON_PROPOSAL",raw.actor_id)
                if human and raw.action!="HOLD":
                    why=_why_refused(engine,raw)
                    if why is not None:
                        refused[raw.actor_id]=why
                        merged.pop(raw.actor_id,None)
                        continue
                if not human and engine._movement_enabled:
                    actor = engine._actors[raw.actor_id]
                    # The model evaluates relevance and competing priorities.
                    # The host requires a rationale for a live replacement,
                    # never judges a verb, chooses a target or forces a tactic.
                    if engine.influence_on(raw.actor_id) is not None:
                        if raw.action!="HOLD" and raw.target_id is None:
                            raise PlanError("INFLUENCED_ACTOR_NAMES_ITS_TARGET",raw.actor_id)
                        if not getattr(raw,"tactical_reason",None):
                            raise PlanError("NPC_MANDATE_REASON_REQUIRED",raw.actor_id)
                    if actor.commanding_pc_ref is not None:
                        mandate = engine.standing_order_for(raw.actor_id)
                        reason_text = getattr(raw,"tactical_reason",None)
                        if (mandate and mandate != actor.standing_orders and
                                (not isinstance(reason_text,str) or not 0<len(reason_text.strip())<=240)):
                            raise PlanError("NPC_MANDATE_REASON_REQUIRED",raw.actor_id)
                try:
                    o=raw if collective else bind_movement_order(engine,raw,human=human)
                    if o.actor_id in existing and o != existing[o.actor_id] and (
                            not human or o.provenance!="EXPLICIT" or repair_choices is not None
                            or (addressed_actors is not None and o.actor_id not in addressed_actors)):
                        raise PlanError("DRAFT_ACTOR_CHANGED",o.actor_id)
                    validate_order(engine, o, allowed=required, history=history, human=human, bundles=bundles,
                                   authorized_weapons=authorized_weapons)
                except PlanError as exc:
                    if not human or exc.code != "ILLEGAL_TARGET":
                        raise
                    # Never another target in its place: tell the player why, and keep everybody else's order.
                    refused[raw.actor_id]=_target_refused(engine,raw)
                    merged.pop(raw.actor_id,None)
                    continue
                merged[o.actor_id] = o
            if human and target_alternatives:
                focus = next(i for i in required if i in target_alternatives)
                labels = [engine._actors[t].display_name for t in target_alternatives[focus]]
                question = f"Which target should {engine._actors[focus].display_name} attack: " + " or ".join(labels) + "?"
                p = Proposal("CLARIFY", p.orders, focus, question)
            if refused:
                p = _ask_about(engine, required, refused, p.orders)
            if human and p.status == "CLARIFY" and (p.clarify_actor in resolved or (
                    addressed_actors is not None and p.clarify_actor in existing
                    and p.clarify_actor not in addressed_actors)):
                if set(merged) == set(required):
                    # No missing decision: a question about an independently
                    # verified ordinary attack cannot delay the round.
                    p = Proposal("PLAN", p.orders)
                else:
                    raise PlanError("CLARIFICATION_ALREADY_RESOLVED",p.clarify_actor)
            if (human and p.status == "CLARIFY" and clarification and not refused
                    and p.clarify_actor == clarification.get("actor_id")
                    and clarification.get("question")):
                same_question = (" ".join(p.message.casefold().split()) ==
                                 " ".join(clarification["question"].casefold().split()))
                # Do not permit rephrasing the same unresolved focus to
                # create an unlimited loop. One different follow-up is
                # allowed; additional questions require partial-plan progress.
                no_progress = merged == existing and questions_put >= 2
                if same_question or no_progress:
                    raise PlanError("CLARIFICATION_NO_PROGRESS",p.clarify_actor)
            left = [i for i in required if i not in merged]
            if p.status == "PLAN" and left:
                if not unasked.issuperset(left):
                    raise PlanError("INCOMPLETE_PLAN", left[0] if human else None)
                p = ask_for_orders(engine, left, p.orders)      # neither the DM nor the planner found an order for these
            elif human and p.status == "CLARIFY" and "INCOMPLETE_PLAN" not in insisted:
                # A question about one character must not cost another the order that the player has just given.
                lost = next((i for i in left if i in (addressed_actors or ()) and i != p.clarify_actor
                             and i not in refused and i not in target_alternatives), None)
                if lost is not None:
                    insisted.add("INCOMPLETE_PLAN")
                    raise PlanError("INCOMPLETE_PLAN", lost)
            lights = dropped = ()
            if not human and p.status == "PLAN" and p.light_commands:
                lights, dropped = validate_npc_lights(engine, p.light_commands, merged, required,
                                                      final=attempt >= 3 or budget.remaining <= 0)
                for left_out, code, _ in dropped:
                    LOG.warning("round_plan light_command_left_out actor=%s command=%s code=%s",
                                left_out.actor_id, left_out.command, code)
            if p.status == "CLARIFY" and not human:
                raise PlanError("AUTONOMOUS_AMBIGUITY")
            if p.status == "CLARIFY" and p.clarify_actor in merged:
                # A new ambiguity about an actor invalidates that provisional
                # row; it cannot silently execute the earlier order.
                merged.pop(p.clarify_actor)
            if collective:
                from aidm.combat.collective import review_collective
                assessment, feedback=review_collective(engine,p,tuple(merged.values()),context)
                if feedback and attempt==1 and budget.remaining:
                    domain_validation("REJECTED","ROUND_PLAN",reason="COLLECTIVE_OBSTRUCTION")
                    reason={"code":"COLLECTIVE_OBSTRUCTION","affected":feedback,
                            "prior_orders":[order_dict(o,movement_enabled=True) for o in merged.values()],
                            "prior_assessment":assessment}
                    continue
                # Only the final accepted strategy survives the proposal step.
                # A declaration retry can reuse it; no game state or dice changed.
                engine._pending_collective_assessments[engine._actors[required[0]].side_id]=assessment
            LOG.warning("round_plan accepted_status=%s operation=%s resolved=%d required=%d",
                        p.status, "HUMAN" if human else "INDEPENDENT",
                        len(merged), len(required))
            if engine._movement_enabled:
                LOG.warning("movement_plan operation=%s move_rows=%d attack_rows=%d hold_rows=%d",
                    "HUMAN" if human else "INDEPENDENT",
                    sum(getattr(o,"movement",None) is not None for o in merged.values()),
                    sum(o.action!="HOLD" for o in merged.values()),
                    sum(o.action=="HOLD" for o in merged.values()))
            domain_validation("PASSED", "ROUND_PLAN", host_refusal=next((r.code for r in refused.values()), None))
            if engine._movement_enabled:
                LOG.warning("movement_timing operation=%s context_ms=%.3f plan_and_validation_ms=%.3f attempts=%d actors=%d",
                    "HUMAN" if human else "INDEPENDENT",context_ms,(perf_counter()-started)*1000-context_ms,attempt,len(required))
            return Proposal(p.status, tuple(merged[x] for x in required if x in merged),
                            p.clarify_actor, p.message, light_commands=lights, light_dropped=dropped, new_order=p.new_order)
        except PlanError as exc:
            domain_validation("ERROR" if exc.code == "MODEL_UNAVAILABLE" else "REJECTED", "ROUND_PLAN", reason=exc.code)
            reason = {"code": exc.code, "actor_id": exc.actor_id}
            if exc.code=="LIGHT_COMMAND_REFUSED":
                reason["detail"]=exc.detail          # the Bookkeeper's own refusal code and words, nothing else
            if exc.code=="MOVEMENT_PATH_REJECTED":
                reason["detail"]=exc.detail
                if human and repair_choices is None:
                    repair_choices={o.actor_id:(o.action,o.weapon_ref,o.target_id,o.provenance,o.inherit_round,o.delay_source,
                                    getattr(getattr(o,"movement",None),"maneuver",None),getattr(o,"approach",False),getattr(o,"target_only",False),o.spell)
                                    for o in p.orders}
                    repair_rows=[order_dict(o,movement_enabled=True) for o in p.orders]
                if human:
                    reason["preserve_action_weapon_target"]=True
            if repair_rows is not None:
                reason["prior_orders"]=repair_rows
            LOG.warning("round_plan operation=%s attempt=%d validation=%s",
                        "HUMAN" if human else "INDEPENDENT", attempt, exc.code)
            if exc.code=="MOVEMENT_PATH_REJECTED":
                LOG.warning("movement_plan validation_detail=%s",exc.detail)
            # An explicit illegal weapon/target must not be silently replaced
            # by a different legal choice during model repair.
            if human and exc.code in ("ILLEGAL_WEAPON_OR_ACTION",
                    "HOLD_HAS_TARGET", "INHERITANCE_NOT_EXACT", "WEAPON_SWITCH_REQUIRES_EXPLICIT_CHOICE",
                    "DRAFT_ACTOR_CHANGED","MOVEMENT_REPAIR_CHANGED_ACTION"):
                raise
            if budget.remaining <= 0:
                break
    unclear = reason["actor_id"] if reason["code"] == "CLARIFICATION_NO_PROGRESS" else None
    left = [i for i in required if i not in merged or i == unclear]
    if human and left and reason["code"] in ("INCOMPLETE_PLAN", "CLARIFICATION_NO_PROGRESS", "CLARIFICATION_ALREADY_RESOLVED"):
        # Every order that is clear stays. The host asks for the one that is not, in words of its own.
        return ask_for_orders(engine, left, (merged[x] for x in required if x in merged and x not in left),
                              before="That is still not clear to me; your other answers are retained. ")
    raise PlanError(reason["code"], reason["actor_id"],reason.get("detail"))


@dataclass(frozen=True, slots=True)
class IndependentPlan:
    """What the autonomous combatants decided for a round: their orders and, in a lit encounter, their light handling."""
    orders: tuple
    light_commands: tuple[LightProposal, ...] = ()
    light_dropped: tuple = ()


def independent_orders(engine, required, *, bundles, agent, trace_id, budget=None):
    """The autonomous combatants' orders alone (callers that have no use for light handling)."""
    return independent_plan(engine, required, bundles=bundles, agent=agent, trace_id=trace_id, budget=budget).orders


@traced("required")
def independent_plan(engine, required, *, bundles, agent, trace_id, budget=None):
    # Existing deterministic controller policy remains independent of human
    # orders. Source guidance requiring interpretation goes through the
    # Combat specialist, with only that actor's approved source packet.
    if hasattr(engine,"_pending_collective_assessments"):
        engine._pending_collective_assessments.clear()
    def changed_mandate(i):
        actor = engine._actors[i]
        return actor.commanding_pc_ref is not None and engine.standing_order_for(i) != actor.standing_orders
    influenced = tuple(i for i in required if engine.influence_on(i) is not None)
    guided = tuple(i for i in required if engine._movement_enabled or changed_mandate(i) or i in influenced
                   or any(source_guidance(engine, bundles, i).values()))
    result, lights, left_out = [], [], []
    if guided:
        groups=(tuple(i for i in guided if i not in influenced),)
        if engine._movement_enabled:
            # Never send allied and hostile tactical context together.
            sides=tuple(dict.fromkeys(engine._actors[i].side_id for i in guided))
            groups=tuple(tuple(i for i in guided if engine._actors[i].side_id==side and i not in influenced) for side in sides)
        # A combatant under somebody's influence follows its own mind: it neither hears nor makes its side's plan.
        groups=(*filter(None,groups),*((i,) for i in influenced))
        started=perf_counter()
        parallel=(engine._movement_enabled and len(groups)>1
                  and getattr(agent,"parallel_planning",False))
        def propose(group, group_budget):
            proposal=ask_plan(agent,engine,text="",required=group,bundles=bundles,
                human=False,trace_id=trace_id,budget=group_budget,active_combat=True)
            if proposal.status!="PLAN":
                raise PlanError("INDEPENDENT_RULE_UNRESOLVED")
            return proposal.orders, proposal.light_commands, proposal.light_dropped
        if parallel:
            # Immutable pre-initiative facts and grants only. Do not share
            # a proposal, repair state, or human history across sides.
            engine.current_movement_grants()
            parent=prepare_parallel_audit(agent._runtime._policy._audit)
            def worker(group):
                with independent_audit_branch(parent):
                    return propose(group,ProposalBudget())
            with ThreadPoolExecutor(max_workers=len(groups),thread_name_prefix="combat-plan") as pool:
                futures=[pool.submit(copy_context().run,worker,group) for group in groups]
                # Stable side order on return; no game-state mutation in a worker.
                for future in futures:
                    orders, proposed, dropped = future.result()
                    result.extend(orders)
                    lights.extend(proposed)
                    left_out.extend(dropped)
        else:
            for group in groups:
                # Tries spent on the players' words are not taken from anybody else's plan.
                orders, proposed, dropped = propose(group,ProposalBudget() if engine._movement_enabled
                                                    or group[0] in influenced else budget)
                result.extend(orders)
                lights.extend(proposed)
                left_out.extend(dropped)
        if engine._movement_enabled:
            LOG.warning("movement_timing independent_groups=%d parallel=%s elapsed_ms=%.3f",
                        len(groups),parallel,(perf_counter()-started)*1000)
    for ident in required:
        if ident in guided:
            continue
        actor = engine._actors[ident]
        # Do not invent a new weapon for an autonomous actor.
        candidates = [o for o in options_for(engine, ident)
                      if o["weapon_ref"] == engine._wielded_refs[ident] and o["targets"]]
        if not candidates:
            # DES-018.2.3: with lighting modelled, "no legal attack" is the normal answer for a combatant that cannot
            # see anyone it could strike. It holds; it is never forced into an attack on an unseen target.
            if getattr(engine, "_lighting", None) is not None:
                result.append(Order(ident, "HOLD", None, None, "AGENT", None, None))
                continue
            raise PlanError("INDEPENDENT_ACTION_UNAVAILABLE")
        opt = candidates[0]
        result.append(Order(ident, opt["action"], opt["weapon_ref"], None, "AGENT", None, None))
    return IndependentPlan(tuple(result), tuple(lights), tuple(left_out))

