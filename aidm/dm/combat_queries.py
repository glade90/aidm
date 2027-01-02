"""DES-015.5: DM semantic interpretation using the configured model.

No question parser, phrase table or scripted answers. Combat owns scoped reads
and deterministic mutation; model outputs are proposals, never authority.
"""
from __future__ import annotations
from aidm.turn_trace import traced
from aidm.prompt_registry import instructions_for

from dataclasses import dataclass
from copy import deepcopy
import hashlib
import json
import logging
from typing import Any

from braider import Braider, BraiderErrorCode, ContextItem, ModelChoice, ModelTarget, ModelTransportUnavailable
from aidm.bookkeeper.light_tools import LightProposal, LightToolError, light_commands_schema, parse_proposals
from aidm.combat.calculation import armour_now
from aidm.combat.live_policy import OpenAIResponsesPolicy, _post_json
from aidm.provider_audit import begin_attempt, domain_validation
from aidm.combat.round_agent import ResponsesBraiderRuntime, CombatRoundAgent

LOG = logging.getLogger("aidm.dm.combat_conversation")
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["route", "answer", "evidence", "statistic_refs"],
    "properties": {
        "route": {"type": "string", "enum": ["ACTION", "INFORMATION", "UNKNOWN", "UNSUPPORTED", "CLARIFY"]},
        "answer": {"type": ["string", "null"]},
        "evidence": {"type": "array", "items": {"type": "string"},
                     "description": "Advisory citations, not a request to render or execute anything."},
        "statistic_refs": {"type": "array", "items": {"type": "string"}, "maxItems": 64,
                           "description": "Only exact public stat: keys specifically requested by the player. Empty for ordinary conversational answers, even if evidence cites a statistic."},
    },
}
# The same read-only contract applies to both legacy actor decisions and
# whole-party declarations. Only the latter adds semantic intention updates.
ROUND_SCHEMA = deepcopy(SCHEMA)
ROUND_SCHEMA["required"].append("intent_updates")
# An unchanged continuation is a reference, not a second declaration.
# Mutually exclusive structured variants stop a repeat being represented
# as a list of competing targets. No natural-language phrase rules.
_UPDATE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["actor_id", "quote", "weapon_ref", "weapon_quote",
                 "ordinary_attack", "target_id", "target_alternatives"],
    "properties": {
        "actor_id": {"type": "string"},
        "quote": {"type": "string"},
        "weapon_ref": {"type": ["string", "null"]},
        "weapon_quote": {"type": ["string", "null"]},
        "ordinary_attack": {"type": "boolean"},
        "target_id": {"type": ["string", "null"]},
        "target_alternatives": {"type": "array", "items": {"type": "string"}},
    },
}
_CONTINUATION_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["actor_id", "quote", "inherit_round"],
    "properties": {
        "actor_id": {"type": "string"},
        "quote": {"type": "string"},
        "inherit_round": {"type": "integer",
                          "description": "Exact accepted round containing this actor's unchanged instruction"},
    },
}
# Ordinary / deferred declarations have NO alternatives. Genuine competing
# target choices have at least two IDs, a null target and no ordinary attack.
# Keep the host checks as well: the model/schema is never execution authority.
_EMPTY_CHOICES_SCHEMA = deepcopy(_UPDATE_SCHEMA)
_EMPTY_CHOICES_SCHEMA["properties"]["target_alternatives"]["maxItems"] = 0
_ORDINARY_SCHEMA = deepcopy(_EMPTY_CHOICES_SCHEMA)
_ORDINARY_SCHEMA["properties"]["ordinary_attack"] = {"type": "boolean", "enum": [True]}
_DEFERRED_SCHEMA = deepcopy(_EMPTY_CHOICES_SCHEMA)
_DEFERRED_SCHEMA["properties"]["ordinary_attack"] = {"type": "boolean", "enum": [False]}
_DEFERRED_SCHEMA["properties"]["target_id"] = {"type": "null"}
_ALTERNATIVES_SCHEMA = deepcopy(_UPDATE_SCHEMA)
_ALTERNATIVES_SCHEMA["properties"]["ordinary_attack"] = {"type": "boolean", "enum": [False]}
_ALTERNATIVES_SCHEMA["properties"]["target_id"] = {"type": "null"}
_ALTERNATIVES_SCHEMA["properties"]["target_alternatives"].update(minItems=2, maxItems=32)
ROUND_SCHEMA["properties"]["intent_updates"] = {
    "type": "array", "items": {"anyOf": [
        _CONTINUATION_SCHEMA, _ORDINARY_SCHEMA, _DEFERRED_SCHEMA, _ALTERNATIVES_SCHEMA]},
}

# The selected-speaker contract is additive. Historical/party packets retain
# their exact schemas; only a validated character context selects this variant.
def _with_reply_speaker(schema):
    variant = deepcopy(schema)
    variant["required"].append("reply_actor_id")
    variant["properties"]["reply_actor_id"] = {
        "type": ["string", "null"],
        "description": "Exact allied NPC ID from facts.available_npc_speakers, only for read-only in-character INFORMATION. Null for DM narration, statistics, actions or unsupported NPC commands."
    }
    return variant


SPEAKER_SCHEMA = _with_reply_speaker(SCHEMA)
SPEAKER_ROUND_SCHEMA = _with_reply_speaker(ROUND_SCHEMA)

# Only the managed, selected-PC route can propose a lasting NPC mandate.
NPC_COMMAND_ROUND_SCHEMA = deepcopy(SPEAKER_ROUND_SCHEMA)
NPC_COMMAND_ROUND_SCHEMA["properties"]["route"]["enum"].append("NPC_ORDER")
NPC_COMMAND_ROUND_SCHEMA["properties"]["reply_actor_id"]["description"] = (
    "Exact available allied NPC ID for in-character INFORMATION, NPC_ORDER or refusal/clarification. "
    "Otherwise null.")
NPC_COMMAND_ROUND_SCHEMA["required"].append("npc_order")
NPC_COMMAND_ROUND_SCHEMA["properties"]["npc_order"] = {"anyOf": [
    {"type": "null"},
    {"type": "object", "additionalProperties": False,
     "required": ["npc_actor_id", "operation", "quote", "orders", "referenced_actor_ids"],
     "properties": {
         "npc_actor_id": {"type": "string"},
         "operation": {"type": "string", "enum": ["SET", "CLEAR"]},
         "quote": {"type": "string"},
         "orders": {"type": ["string", "null"]},
         "referenced_actor_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 16},
     }},
]}


# DES-018.2.3: when (and only when) the encounter models lighting, the declaration schemas gain ONE more required field,
# `light_commands`: typed proposals the host validates and executes. Encounters without lighting keep the exact
# schemas above, so nothing about an unlit battle changes.
def _with_light_commands(schema):
    variant = deepcopy(schema)
    variant["required"].append("light_commands")
    variant["properties"]["light_commands"] = light_commands_schema()
    return variant


LIT_ROUND_SCHEMA = _with_light_commands(ROUND_SCHEMA)
LIT_SPEAKER_ROUND_SCHEMA = _with_light_commands(SPEAKER_ROUND_SCHEMA)
LIT_NPC_COMMAND_ROUND_SCHEMA = _with_light_commands(NPC_COMMAND_ROUND_SCHEMA)
_LIT_VARIANTS = ((ROUND_SCHEMA, LIT_ROUND_SCHEMA), (SPEAKER_ROUND_SCHEMA, LIT_SPEAKER_ROUND_SCHEMA),
                 (NPC_COMMAND_ROUND_SCHEMA, LIT_NPC_COMMAND_ROUND_SCHEMA))


def lit_variant(schema):
    """The declaration schema extended with light_commands; any other schema is returned unchanged."""
    return next((lit for base, lit in _LIT_VARIANTS if schema is base), schema)


# Only managed pre-initiative requests advertise this additive route.
def weapon_switch_variant(schema):
    variant = deepcopy(schema)
    variant["properties"]["route"]["enum"].append("WEAPON_SWITCH")
    # A deferred ACTION with a weapon but no resolved attack or alternatives
    # is otherwise indistinguishable from a standalone equipment command.
    # Require the model to distinguish a real round order/clarification.
    deferred = variant["properties"]["intent_updates"]["items"]["anyOf"][2]
    deferred["required"].extend(("weapon_choice_purpose", "round_action_quote"))
    deferred["properties"]["weapon_choice_purpose"] = {
        "type": ["string", "null"], "enum": ["ROUND_ORDER", "PENDING_WEAPON_ANSWER", None],
    }
    deferred["properties"]["round_action_quote"] = {"type": ["string", "null"]}
    variant["required"].append("weapon_switch")
    variant["properties"]["weapon_switch"] = {"anyOf": [
        {"type": "null"},
        {"type": "object", "additionalProperties": False,
         "required": ["actor_id", "weapon_ref", "quote", "weapon_quote"],
         "properties": {
             "actor_id": {"type": ["string", "null"]},
             "weapon_ref": {"type": ["string", "null"]},
             "quote": {"type": "string"},
             "weapon_quote": {"type": "string"},
         }},
    ]}
    return variant


def creature_order_variant(schema):
    """DES-001.4.2: only while a creature listens to a character. The standing-order object, with a refusal as an answer."""
    variant = deepcopy(schema)
    routes, properties = variant["properties"]["route"]["enum"], variant["properties"]
    if "NPC_ORDER" not in routes:
        routes.append("NPC_ORDER")
    if "npc_order" not in properties:
        properties["npc_order"] = deepcopy(NPC_COMMAND_ROUND_SCHEMA["properties"]["npc_order"])
        variant["required"].append("npc_order")
    properties["npc_order"]["anyOf"][1]["properties"]["operation"]["enum"] = ["SET", "CLEAR", "REFUSED"]
    return variant


@dataclass(frozen=True, slots=True)
class WeaponSwitch:
    actor_id: str | None
    weapon_ref: str | None
    quote: str
    weapon_quote: str


@dataclass(frozen=True, slots=True)
class NpcOrderUpdate:
    npc_actor_id: str
    operation: str
    quote: str
    orders: str | None
    referenced_actor_ids: tuple[str, ...]



@dataclass(frozen=True, slots=True)
class IntentUpdate:
    actor_id: str
    quote: str
    weapon_ref: str | None
    weapon_quote: str | None
    ordinary_attack: bool
    target_id: str | None
    target_alternatives: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ContinuationUpdate:
    actor_id: str
    quote: str
    inherit_round: int


ROUTES = frozenset(("ACTION", "INFORMATION", "UNKNOWN", "UNSUPPORTED", "CLARIFY", "NPC_ORDER", "WEAPON_SWITCH"))
INSTRUCTIONS = instructions_for("DM-01")


@dataclass(frozen=True, slots=True)
class ConversationDecision:
    route: str
    answer: str = ""
    evidence: tuple[str, ...] = ()
    intent_updates: tuple[IntentUpdate | ContinuationUpdate, ...] | None = None
    reply_actor_id: str | None = None
    npc_order: NpcOrderUpdate | None = None
    light_commands: tuple[LightProposal, ...] = ()
    weapon_switch: WeaponSwitch | None = None


def facts_for(actors, *, party_side, pending_actor, allowed_targets, round_index):
    """Build a closed set of public facts; no arbitrary state/SQL/tools."""
    party = tuple(a for a in actors if a["side_id"] == party_side)
    opponents = tuple(a for a in actors if a["side_id"] != party_side)
    result = {
        "scope": {
            "description": "Current player-visible encounter only; unlisted facts are unknown",
            "inventory_complete": False, "enemy_private_statistics_available": False,
            "pending_actor": pending_actor, "round": round_index,
            "allowed_target_ids": list(allowed_targets),
        },
        "party": {"count": len(party), "members": [a["name"] for a in party]},
        "opponents": {"visible_count": len(opponents),
            "remaining_count": sum(not a.get("defeated") and not a.get("withdrawn") for a in opponents),
            "remaining": [a["name"] for a in opponents if not a.get("defeated") and not a.get("withdrawn")]},
    }
    for a in party:
        hp, maximum = a["hp_current"], a["hp_max"]
        conditions = list(a.get("conditions", ()))
        result["actor:" + a["actor_id"]] = {
            "name": a["name"], "side": "party", "hp": hp, "max_hp": maximum,
            "status": ("confirmed dead" if "DEAD" in conditions else
                       "down; death not confirmed" if hp == 0 else "alive"),
            "visible_conditions": conditions,
            "selected_weapon": a.get("wielded_weapon"),
            "known_equipped_items": a.get("known_equipped_items", []),
            "inventory_complete": False,
            # Present only for characters that have them (DES-001.3.2), so every other packet is unchanged.
            **({"ammunition_left": [{"weapon": r["weapon"], "remaining": r["remaining"]} for r in a["ammunition"]]}
               if a.get("ammunition") else {}),
            **({"prepared_spells": a["prepared_spells"], "spells_can_be_cast_now": a.get("spells_can_be_cast_now", False)}
               if a.get("prepared_spells") or "spells_can_be_cast_now" in a else {}),
            **({"kept_ready": a["kept_ready"]} if a.get("kept_ready") else {}),
        }
        # Separate typed fact keys let the host render exact numbers instead
        # of trusting model-authored arithmetic or free-text values.
        for ability in ("STR", "INT", "WIS", "CON", "DEX", "CHA"):
            value = a.get("effective_abilities", {}).get(ability)
            if type(value) is int:
                result["stat:" + a["actor_id"] + ":" + ability.lower()] = {
                    "type": "ability", "name": a["name"], "ability": ability, "value": value,
                }
        ac = a.get("armor_class")
        if isinstance(ac, dict) and type(ac.get("value")) is int:
            result["stat:" + a["actor_id"] + ":ac"] = {
                "type": "armor_class", "name": a["name"], "value": ac["value"],
                "basis": ac["basis"],
                "contributions": [{"label": c["label"], "amount": c["amount"], "kind": c["kind"]}
                                  for c in ac["contributions"]],
                **({"in_effect": armour_now(ac["in_effect"])} if ac.get("in_effect") else {}),
            }
    for a in opponents:
        result["actor:" + a["actor_id"]] = {
            "name": a["name"], "side": "opponent",
            "status": ("withdrawn" if a.get("withdrawn") else
                       "down and out of the fight; death not confirmed" if a.get("defeated")
                       else "still in the fight"),
        }
    counts = {}
    for a in party:
        for item in a.get("known_equipped_items", []):
            label = item["label"]
            counts[label] = counts.get(label, 0) + item["count"]
    result["known_party_equipment"] = {
        "counts": counts, "scope": "Only recorded equipped items, not a complete inventory"}
    return result


class DecisionError(ValueError):
    """Stable reason codes only: never log player/model supplied text."""
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DecisionError("DUPLICATE_FIELD")
        result[key] = value
    return result


_ABILITY_NAMES = {"STR": "Strength", "INT": "Intelligence", "WIS": "Wisdom",
                  "CON": "Constitution", "DEX": "Dexterity", "CHA": "Charisma"}


def _render_statistic(fact):
    """Render selected trusted typed facts; never use model-proposed values."""
    if fact["type"] == "ability":
        return f'{fact["name"]}: {_ABILITY_NAMES[fact["ability"]]} ({fact["ability"]}) = {fact["value"]}.'
    now = f' In force now: {fact["in_effect"]}.' if "in_effect" in fact else ""
    prefix = f'{fact["name"]}: AC = {fact["value"]}.{now}'
    if now and fact["basis"] == "final":
        return prefix
    if fact["basis"] == "final":
        return prefix + " This is the recorded final AC; no additional adjustments are applied."
    components = "; ".join(
        f'{c["label"]}: {c["amount"]}' if c["kind"] == "base"
        else f'{c["label"]}: {c["amount"]:+d}' for c in fact["contributions"])
    return prefix + (" Contributions: " + components + "." if components else "")


def _creature_order(order, scope) -> NpcOrderUpdate:
    """One typed request to a creature under a character's influence, and what it answered. Shape and ids only."""
    refs = order.get("referenced_actor_ids")
    if (set(order) != set(NpcOrderUpdate.__dataclass_fields__) or order["operation"] not in ("SET", "CLEAR", "REFUSED")
            or not isinstance(order["quote"], str) or not order["quote"].strip() or len(order["quote"]) > 4000
            or not isinstance(refs, list) or len(refs) > 16 or any(not isinstance(a, str) for a in refs)
            or not set(refs) <= set(scope["known_actor_ids"]) or len(set(refs)) != len(refs)
            or (order["operation"] == "SET") != isinstance(order["orders"], str)
            or order["operation"] == "SET" and not 0 < len(order["orders"].strip()) <= 800
            or order["operation"] != "SET" and (order["orders"] is not None or refs)):
        raise DecisionError("INVALID_CREATURE_ORDER")
    return NpcOrderUpdate(**{**order, "referenced_actor_ids": tuple(refs)})


@traced("raw")
def validate_decision(raw: str, facts: dict):
    """Validate routing/shape; conversational evidence is advisory, not authority."""
    if not isinstance(raw, str) or len(raw) > 6000:
        raise DecisionError("RESPONSE_SIZE")
    try:
        obj = json.loads(raw, object_pairs_hook=_unique)
    except json.JSONDecodeError:
        raise DecisionError("INVALID_JSON") from None
    base_keys = {"route", "answer", "evidence"}
    optional_keys = {"intent_updates", "statistic_refs", "reply_actor_id", "npc_order"}
    if "weapon_switch_context" in facts:
        optional_keys.add("weapon_switch")
    if isinstance(facts.get("lighting"), dict):
        optional_keys.add("light_commands")          # DES-018.2.3: only when this encounter models lighting
    if (not isinstance(obj, dict) or not base_keys <= set(obj) or set(obj) - base_keys - optional_keys):
        raise DecisionError("RESPONSE_SHAPE")
    route, answer, refs = obj["route"], obj["answer"], obj["evidence"]
    if not isinstance(route, str) or route not in ROUTES:
        raise DecisionError("INVALID_ROUTE")
    if answer is not None and (not isinstance(answer, str) or len(answer) > 1600):
        raise DecisionError("INVALID_ANSWER")
    if not isinstance(refs, list) or len(refs) > 64 or any(not isinstance(x, str) for x in refs):
        raise DecisionError("INVALID_EVIDENCE_TYPE")
    # All configured structured responses must include statistic_refs.
    # Historical/injected responses without it retain their replay contract.
    selected = obj.get("statistic_refs")
    if "statistic_refs" in obj and (not isinstance(selected, list)
            or len(selected) > 64 or any(not isinstance(x, str) for x in selected)
            or len(set(selected)) != len(selected)):
        raise DecisionError("INVALID_STATISTIC_SELECTION")
    reply_actor = obj.get("reply_actor_id")
    command_scope = facts.get("npc_order_context")
    reply_routes = ("INFORMATION", "NPC_ORDER", "UNSUPPORTED", "CLARIFY") if command_scope is not None else ("INFORMATION",)
    if reply_actor is not None and (
            not isinstance(reply_actor, str) or route not in reply_routes
            or facts.get("active_speaker") is None or selected
            or reply_actor not in {a["actor_id"] for a in facts.get("available_npc_speakers", ())}):
        raise DecisionError("INVALID_REPLY_SPEAKER")
    answer = (answer or "").strip()
    lights = ()
    if "light_commands" in obj:
        try:
            lights = parse_proposals(obj["light_commands"])
        except LightToolError as exc:
            raise DecisionError(exc.code) from None
        if lights and route != "ACTION":
            raise DecisionError("LIGHT_COMMANDS_NOT_ACTION")
        known = facts["lighting"].get("known_source_ids", ())
        directable = facts["lighting"].get("directable_actor_ids", ())
        receivers = facts["lighting"].get("party_actor_ids", ())
        if any(p.source_id not in known or p.actor_id not in directable
               or (p.to_actor_id is not None and p.to_actor_id not in receivers) for p in lights):
            raise DecisionError("UNKNOWN_LIGHT_REFERENCE")
    switch = obj.get("weapon_switch")
    order = obj.get("npc_order")
    if route == "WEAPON_SWITCH":
        if ("weapon_switch_context" not in facts or not isinstance(switch, dict)
                or set(switch) != set(WeaponSwitch.__dataclass_fields__)
                or any(switch[k] is not None and not isinstance(switch[k], str)
                       for k in ("actor_id", "weapon_ref"))
                or any(not isinstance(switch[k], str) or not switch[k].strip()
                       or len(switch[k]) > 4000 for k in ("quote", "weapon_quote"))
                or switch["weapon_quote"] not in switch["quote"]
                or answer or refs or selected or reply_actor is not None or order is not None
                or obj.get("intent_updates") != [] or lights):
            raise DecisionError("INVALID_WEAPON_SWITCH")
        return ConversationDecision(route, weapon_switch=WeaponSwitch(**switch))
    if switch is not None:
        raise DecisionError("INVALID_WEAPON_SWITCH")
    creature_scope, to_creature = facts.get("creature_order_context"), None
    if (creature_scope is not None and isinstance(order, dict)
            and order.get("npc_actor_id") in [c["actor_id"] for c in creature_scope["creatures"]]):
        to_creature = _creature_order(order, creature_scope)
        if route not in ("NPC_ORDER", "ACTION") or not answer or reply_actor is not None or selected:
            raise DecisionError("INVALID_CREATURE_ORDER")
        if route == "NPC_ORDER":
            if obj.get("intent_updates"):
                raise DecisionError("REQUEST_AND_ROUND_ORDERS_ARE_ACTION")
            return ConversationDecision(route, answer, npc_order=to_creature)
        order = None
    if route == "NPC_ORDER":
        if (command_scope is None or not isinstance(order, dict)
                or set(order) != set(NpcOrderUpdate.__dataclass_fields__)
                or not isinstance(order["npc_actor_id"], str)
                or order["npc_actor_id"] != reply_actor
                or reply_actor not in {a["actor_id"] for a in command_scope["commandable_npcs"]}
                or order["operation"] not in ("SET", "CLEAR")
                or not isinstance(order["quote"], str) or not order["quote"].strip()
                or len(order["quote"]) > 4000
                or not isinstance(order["referenced_actor_ids"], list)
                or len(order["referenced_actor_ids"]) > 16
                or any(not isinstance(a, str) or a not in command_scope["known_actor_ids"]
                       for a in order["referenced_actor_ids"])
                or len(set(order["referenced_actor_ids"])) != len(order["referenced_actor_ids"])
                or selected or obj.get("intent_updates") != [] or not answer):
            raise DecisionError("INVALID_NPC_ORDER")
        if order["operation"] == "SET":
            if not isinstance(order["orders"], str) or not order["orders"].strip() or len(order["orders"]) > 800:
                raise DecisionError("INVALID_NPC_ORDER")
        elif order["orders"] is not None or order["referenced_actor_ids"]:
            raise DecisionError("INVALID_NPC_ORDER")
        return ConversationDecision(route, answer, reply_actor_id=reply_actor,
            npc_order=NpcOrderUpdate(**{**order, "referenced_actor_ids":tuple(order["referenced_actor_ids"])}))
    if order is not None:
        raise DecisionError("INVALID_NPC_ORDER")
    if route == "ACTION":
        # Independent semantic observations for whole-party declarations.
        # These are not mechanical orders or permission on their own: the
        # Combat host grounds them in the actual utterance and actor catalogue.
        updates = obj.get("intent_updates", [])
        if not isinstance(updates, list) or len(updates) > 128:
            raise DecisionError("INVALID_INTENT_UPDATES")
        parsed = []
        for row in updates:
            if isinstance(row, dict) and set(row) == set(ContinuationUpdate.__dataclass_fields__):
                if (not isinstance(row["actor_id"], str)
                        or not isinstance(row["quote"], str) or not row["quote"].strip()
                        or type(row["inherit_round"]) is not int or row["inherit_round"] < 1):
                    raise DecisionError("INVALID_CONTINUATION")
                # This is only a semantic reference. The host checks the
                # actual actor, utterance and immutable accepted history.
                parsed.append(ContinuationUpdate(**row))
                continue
            purpose = action_quote = None
            if isinstance(row, dict) and "weapon_switch_context" in facts:
                row = dict(row)
                purpose = row.pop("weapon_choice_purpose", None)
                action_quote = row.pop("round_action_quote", None)
            if (not isinstance(row, dict) or set(row) not in (
                    set(IntentUpdate.__dataclass_fields__),set(IntentUpdate.__dataclass_fields__)-{"target_alternatives"})
                    or not isinstance(row["actor_id"], str)
                    or not isinstance(row["quote"], str) or not row["quote"].strip()
                    or type(row["ordinary_attack"]) is not bool
                    or any(row[k] is not None and not isinstance(row[k], str)
                           for k in ("weapon_ref", "weapon_quote", "target_id"))
                    or (not row["ordinary_attack"] and row["target_id"] is not None)):
                raise DecisionError("INVALID_INTENT_UPDATE")
            alternatives = row.get("target_alternatives", [])
            if (not isinstance(alternatives, list) or len(alternatives) > 32
                    or any(not isinstance(t, str) for t in alternatives)
                    or len(set(alternatives)) != len(alternatives)
                    or (alternatives and (len(alternatives)<2 or row["ordinary_attack"]))):
                raise DecisionError("INVALID_TARGET_ALTERNATIVES")
            if "weapon_switch_context" in facts:
                deferred_choice = (not row["ordinary_attack"] and not alternatives
                                   and (row["weapon_ref"] is not None or row["weapon_quote"] is not None))
                if deferred_choice:
                    # Do not allow ambiguous provisional equipment choices to
                    # enter CB-01 and masquerade as an accepted equip. Repair
                    # with WEAPON_SWITCH or grounded evidence of a round order.
                    scope = facts.get("scope", {})
                    if purpose == "ROUND_ORDER":
                        weapon_quote = row["weapon_quote"]
                        if (not isinstance(action_quote, str) or not action_quote.strip()
                                or action_quote not in row["quote"]
                                or not isinstance(weapon_quote, str) or not weapon_quote.strip()
                                or action_quote in weapon_quote or weapon_quote in action_quote):
                            raise DecisionError("WEAPON_CHOICE_DISPOSITION_REQUIRED")
                    elif purpose == "PENDING_WEAPON_ANSWER":
                        if (action_quote is not None or not scope.get("clarification_question")
                                or scope.get("pending_actor") != row["actor_id"]):
                            raise DecisionError("WEAPON_CHOICE_DISPOSITION_REQUIRED")
                    else:
                        raise DecisionError("WEAPON_CHOICE_DISPOSITION_REQUIRED")
                elif purpose is not None or action_quote is not None:
                    raise DecisionError("INVALID_WEAPON_CHOICE_DISPOSITION")
            parsed.append(IntentUpdate(**{**row, "target_alternatives":tuple(alternatives)}))
        if len({u.actor_id for u in parsed}) != len(parsed):
            raise DecisionError("DUPLICATE_INTENT_ACTOR")
        return ConversationDecision(route, answer if to_creature else "",
                                    intent_updates=tuple(parsed) if "intent_updates" in obj else None,
                                    npc_order=to_creature, light_commands=lights)
    # Unknown advisory citations neither block a conversational answer nor
    # authorise new facts. Keep only exact public references in host state/logs.
    refs = tuple(dict.fromkeys(ref for ref in refs if ref in facts))
    if selected is None:
        # Compatibility for old recorded/injected proposals. Real strict
        # provider responses carry explicit selections, not implicit ones.
        stat_refs = tuple(ref for ref in refs if ref.startswith("stat:"))
    else:
        stat_refs = tuple(selected) if route == "INFORMATION" else ()
        if any(not ref.startswith("stat:") or ref not in facts
               or not isinstance(facts[ref], dict)
               or facts[ref].get("type") not in ("ability", "armor_class")
               for ref in stat_refs):
            raise DecisionError("INVALID_STATISTIC_SELECTION")
    if route == "INFORMATION" and stat_refs:
        # Only an explicit requested statistic selects host-rendered facts.
        # Never trust model numeric prose on this path; unrelated citations
        # must not overwrite a natural answer about weapons or other facts.
        answer = " ".join(_render_statistic(facts[ref]) for ref in stat_refs)
    elif not answer:
        raise DecisionError("ANSWER_REQUIRED")
    return ConversationDecision(route, answer, refs, reply_actor_id=reply_actor)


def _diagnostic_projection(raw, facts):
    """Bounded redacted structural metadata, never raw generated prose."""
    try:
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            return {"shape": "non_object"}
        route = obj.get("route")
        refs = obj.get("evidence")
        answer = obj.get("answer")
        return {"route": route if isinstance(route, str) and route in ROUTES else "invalid",
                "authorised_evidence": [x for x in refs[:64] if isinstance(x, str) and x in facts]
                    if isinstance(refs, list) else [],
                "unknown_evidence_count": sum(not isinstance(x, str) or x not in facts for x in refs[:64])
                    if isinstance(refs, list) else None,
                "answer_chars": len(answer) if isinstance(answer, str) else None,
                "answer_redacted": True,
                "light_command_count": len(obj["light_commands"]) if isinstance(obj.get("light_commands"), list) else None,
                "intent_update_shapes": [
                    {"kind": "continuation" if "inherit_round" in u else "declaration",
                     "alternatives_count": len(u["target_alternatives"])
                         if isinstance(u.get("target_alternatives"), list) else None,
                     "ordinary_attack": u.get("ordinary_attack") is True}
                    for u in obj.get("intent_updates", [])[:128] if isinstance(u, dict)]
                    if isinstance(obj.get("intent_updates"), list) else []}
    except (ValueError, TypeError):
        return {"shape": "invalid_json"}




class CombatConversationAgent(Braider):
    """DM semantic model, with one shared budget of three provider attempts."""
    def __init__(self, *, runtime, model_target):
        super().__init__(runtime=runtime, model_targets={ModelChoice.BALANCED: model_target},
            model_choice=ModelChoice.BALANCED, instructions=INSTRUCTIONS,
            allowed_context=frozenset({ContextItem.TASK_CONTEXT}))

    @classmethod
    def from_live_policy(cls, policy):
        return cls(runtime=ResponsesBraiderRuntime(policy,
            max_output_tokens=800, max_text_chars=6000, response_schema=SCHEMA,
            response_schema_name="dm_combat_conversation"),
            model_target=ModelTarget("openai", policy.model))

    @classmethod
    def for_intent_policy(cls, policy):
        if isinstance(policy, OpenAIResponsesPolicy):
            return cls.from_live_policy(policy)
        if isinstance(policy, CombatRoundAgent) and isinstance(policy._runtime, ResponsesBraiderRuntime):
            return cls.from_live_policy(policy._runtime._policy)
        return None  # Only explicitly injected/offline non-provider policies.

    @traced("text","facts","history")
    def interpret(self, *, text, facts, history=(), trace_id=None):
        if not isinstance(text, str) or not text.strip() or len(text) > 4000:
            raise ValueError("Invalid player utterance")
        runtime = self._runtime
        transport_kind = ("configured_responses_https"
            if isinstance(runtime, ResponsesBraiderRuntime)
            and runtime._policy._transport is _post_json else "injected_runtime")
        trace = hashlib.sha256((trace_id or "").encode()).hexdigest()[:16]
        reason = None
        context = json.dumps({"facts": facts, "conversation": list(history)[-4:]},
                             ensure_ascii=True, separators=(",", ":"))
        for attempt in range(1, 4):
            begin_attempt(attempt)
            request = {"operation": "INTERPRET", "utterance": text}
            if reason is not None:
                request["repair_reason"] = reason
                request["repair_attempt"] = attempt
            request_text = json.dumps(request, ensure_ascii=True)
            result = self.invoke(request_text,
                approved_context={ContextItem.TASK_CONTEXT: context}, trace_id=trace_id)
            LOG.warning("dm_conversation model=%s transport=%s attempt=%d operation=INTERPRET trace=%s status=%s request_sha256=%s response_sha256=%s",
                self._model_targets[self.model_choice].model, transport_kind, attempt, trace,
                "returned" if result.error_code is None else "model_error",
                hashlib.sha256((request_text + context).encode()).hexdigest(),
                hashlib.sha256((result.text or "").encode()).hexdigest())
            if result.error_code is BraiderErrorCode.MODEL_TRANSPORT_UNAVAILABLE:
                domain_validation("ERROR", "DM_ROUTE")
                raise ModelTransportUnavailable()
            if result.error_code is not None:
                reason = "MODEL_CALL_FAILED"
            else:
                try:
                    decision = validate_decision(result.text, facts)
                    if decision.weapon_switch is not None and decision.weapon_switch.quote not in text:
                        raise DecisionError("UNGROUNDED_WEAPON_SWITCH")
                    if decision.npc_order is not None and decision.npc_order.quote not in text:
                        raise DecisionError("UNGROUNDED_NPC_ORDER")
                    if any(p.quote not in text for p in decision.light_commands):
                        raise DecisionError("UNGROUNDED_LIGHT_COMMAND")
                except DecisionError as exc:
                    reason = exc.code
                else:
                    # Only the whole-party path has a separate semantic plan
                    # interpreter. Legacy single-actor routing still requires
                    # a first-attempt ACTION before target execution.
                    if (decision.route=="ACTION" and attempt!=1
                            and facts.get("scope",{}).get("input_kind") not in (
                                "PARTY_DECLARATION","PARTY_CLARIFICATION","ACTOR_CLARIFICATION")):
                        domain_validation("REJECTED","DM_ROUTE",reason="ACTION_AFTER_REPAIR")
                        raise DecisionError("ACTION_AFTER_REPAIR")
                    LOG.warning("dm_conversation accepted_route=%s transport=%s trace=%s evidence=%s",
                                decision.route, transport_kind, trace, list(decision.evidence))
                    domain_validation("PASSED", "DM_ROUTE")
                    return decision
            domain_validation("ERROR" if result.error_code is not None else "REJECTED", "DM_ROUTE", reason=reason)
            LOG.warning("dm_conversation trace=%s attempt=%d validation=%s", trace, attempt, reason)
            if LOG.isEnabledFor(logging.DEBUG):
                LOG.debug("dm_conversation trace=%s redacted_proposal=%s", trace,
                          _diagnostic_projection(result.text, facts))
        raise DecisionError(reason or "SEMANTIC_UNAVAILABLE")


