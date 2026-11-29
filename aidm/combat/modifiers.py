"""DES-001.7.4 — generic, model-interpreted combat modifiers.

This is a PROPOSAL boundary. An LLM reads approved, pinned natural-language
Combat guidance and trusted actor/scene facts; it never rolls dice, changes HP,
chooses the attack table, or asserts that a condition is already committed.
The deterministic engine independently validates the returned typed proposal.

No species is encoded as a Python conditional, keyword parser or lookup table.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import re
from typing import Any, Protocol

from braider import Braider, ContextItem, ModelChoice, ModelRuntime, ModelTarget

from .live_policy import OpenAIResponsesPolicy
from .round_agent import ResponsesBraiderRuntime


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:\-]{0,127}\Z")
_ALLOWED_OPERATIONS = frozenset(("MELEE_TO_HIT", "MELEE_DAMAGE", "ATTACK_BAND", "MORALE_SCORE"))
_OPERATIONS_BY_EVENT = {
    "MELEE_ATTACK": frozenset(("MELEE_TO_HIT", "MELEE_DAMAGE", "ATTACK_BAND")),
    "MORALE_RECHECK": frozenset(("MORALE_SCORE",)),
}
_INSTRUCTIONS = (
    "You are the Combat Agent rules interpreter. Read the supplied versioned "
    "creature or character descriptions, combat guidance, and actual encounter "
    "narrative, then decide which typed modifiers apply to this action. "
    "You have no prior species-specific rules; do not rely on assumed creature "
    "traits or invent an environmental condition. Return ONLY one JSON object "
    "with status (APPLY, NO_MODIFIER, NEEDS_RULING), reason and effects. "
    "Effects contain operation, amount, source_id, source_excerpt, fact_keys, "
    "exclusive_group, and optionally scope, effect_id, expires_round. "
    "Operations: MELEE_TO_HIT, MELEE_DAMAGE, ATTACK_BAND, MORALE_SCORE. "
    "Scopes: ACTION applies to the current action only; ONCE is consumed on "
    "the first matching roll; ROUND lasts through the current combat round; "
    "UNTIL_ROUND expires after the explicitly stated round; COMBAT remains "
    "until the encounter ends or a trusted cancellation event. "
    "Never re-propose an already-applied deterministic baseline modifier. "
    "Use non-ACTION scope only when the supplied source and context justify "
    "its duration. Give persistent effects a stable effect_id so they cannot "
    "stack each time they are reinterpreted. The source_excerpt must appear "
    "literally in one of the provided narrative/rules fields, and facts "
    "must reference trustworthy context keys when available. "
    "Return NO_MODIFIER if nothing applies, NEEDS_RULING if applicability "
    "or duration is ambiguous. Do not roll dice, apply HP, alter equipment "
    "or assert an unverified state transition."
)


class ModifierError(ValueError):
    """Fail-closed rules-adjudication error; no dice or HP should be consumed."""


@dataclass(frozen=True, slots=True)
class RuleBundle:
    """Combat-only source field from pinned Rules.Monster or approved party rule.

    Test-only SourceChecked catalogues may be used ONLY with test_only=True;
    this never promotes them to playable Approved/Active sources.
    """
    source_id: str
    source_version: str
    combat_guidance: str
    actor_ids: tuple[str, ...]
    source_status: str = "Approved"
    test_only: bool = False
    general_description: str = ""
    special_encounter_features: str = ""

    @property
    def narrative(self) -> str:
        return "\n".join(part for part in (
            self.general_description, self.combat_guidance,
            self.special_encounter_features) if part.strip())

    def __post_init__(self) -> None:
        if (not isinstance(self.source_id, str) or not _ID.fullmatch(self.source_id)
                or not isinstance(self.source_version, str) or not self.source_version
                or type(self.actor_ids) is not tuple or not self.actor_ids
                or len(set(self.actor_ids)) != len(self.actor_ids)
                or any(not isinstance(x, str) or not _ID.fullmatch(x)
                       for x in self.actor_ids)
                or not isinstance(self.combat_guidance, str)
                or len(self.combat_guidance) > 12000
                or type(self.general_description) is not str
                or len(self.general_description) > 12000
                or type(self.special_encounter_features) is not str
                or len(self.special_encounter_features) > 12000
                or not self.narrative.strip()):
            raise ModifierError("Incomplete pinned combat guidance")
        if self.source_status == "Approved":
            if self.test_only:
                raise ModifierError("Approved source cannot be test-only")
        elif self.source_status != "SourceChecked" or self.test_only is not True:
            raise ModifierError("Unapproved monster source requires explicit TEST_ONLY boundary")


@dataclass(frozen=True, slots=True)
class ModifierContext:
    """Trusted snapshot assembled by Encounter/Combat, not from model/player.

    fact entries are exact named tokens and BOOL values; unknown is not TRUE.
    Caller re-creates this snapshot for each meaningful event/state version.
    """
    event_id: str
    event_kind: str
    actor_id: str
    target_id: str | None
    group_id: str | None
    encounter_id: str
    state_version: int
    rules_profile_ref: str
    facts: tuple[tuple[str, bool], ...]
    bundles: tuple[RuleBundle, ...]
    actor_roles: tuple[tuple[str, str], ...] = ()
    scene_narrative: str = ""
    action_narrative: str = ""
    round_index: int = 1
    baseline_modifiers: tuple[tuple[str, int, str], ...] = ()

    def __post_init__(self) -> None:
        for field in ("event_id", "actor_id", "encounter_id", "rules_profile_ref"):
            v = getattr(self, field)
            if not isinstance(v, str) or not _ID.fullmatch(v):
                raise ModifierError("Invalid trusted modifier context")
        for field in ("target_id", "group_id"):
            v = getattr(self, field)
            if v is not None and (not isinstance(v, str) or not _ID.fullmatch(v)):
                raise ModifierError("Invalid trusted target/group")
        if (self.event_kind not in _OPERATIONS_BY_EVENT
                or type(self.state_version) is not int or self.state_version < 0
                or type(self.round_index) is not int or self.round_index < 1
                or type(self.scene_narrative) is not str
                or len(self.scene_narrative) > 16000
                or type(self.action_narrative) is not str
                or len(self.action_narrative) > 4000):
            raise ModifierError("Unrecognised event or version")
        if (type(self.facts) is not tuple or
                len(set(name for name, _ in self.facts)) != len(self.facts) or
                any(not isinstance(name, str) or not _ID.fullmatch(name)
                    or type(value) is not bool for name, value in self.facts)):
            raise ModifierError("Untrusted or ambiguous environment facts")
        if (type(self.baseline_modifiers) is not tuple
                or any(type(item) is not tuple or len(item) != 3
                       or item[0] not in ("MELEE_TO_HIT","MELEE_DAMAGE")
                       or type(item[1]) is not int
                       or not isinstance(item[2],str) or not item[2]
                       for item in self.baseline_modifiers)
                or len({x[0] for x in self.baseline_modifiers}) != len(self.baseline_modifiers)):
            raise ModifierError("Invalid independently applied baseline modifiers")
        if (type(self.actor_roles) is not tuple or
                len({name for name, _ in self.actor_roles}) != len(self.actor_roles)
                or any(not isinstance(n, str) or not _ID.fullmatch(n)
                       or not isinstance(role, str) or not _ID.fullmatch(role)
                       for n, role in self.actor_roles)):
            raise ModifierError("Missing or duplicate actor roles")
        if (type(self.bundles) is not tuple or not self.bundles or
                len({b.source_id for b in self.bundles}) != len(self.bundles)
                or any(not isinstance(b, RuleBundle) or
                       self.actor_id not in b.actor_ids for b in self.bundles)):
            raise ModifierError("Unbound or duplicate rules sources")
        if self.event_kind == "MELEE_ATTACK" and self.target_id is None:
            raise ModifierError("Melee action requires trusted target")


@dataclass(frozen=True, slots=True)
class ModifierContribution:
    operation: str
    amount: int
    source_id: str
    source_excerpt: str
    fact_keys: tuple[str, ...]
    exclusive_group: str
    scope: str = "ACTION"
    effect_id: str = ""
    expires_round: int | None = None


@dataclass(frozen=True, slots=True)
class ModifierDecision:
    context: ModifierContext
    status: str
    reason: str
    effects: tuple[ModifierContribution, ...]

    def total(self, operation: str) -> int:
        return sum(x.amount for x in self.effects if x.operation == operation)


class ModifierPolicy(Protocol):
    def interpret(self, context: ModifierContext) -> ModifierDecision: ...


def _parse_model_decision(raw: str, ctx: ModifierContext) -> ModifierDecision:
    try:
        obj = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise ModifierError("Invalid model modifier proposal") from None
    if not isinstance(obj, dict) or set(obj) != {"status", "reason", "effects"}:
        raise ModifierError("Invalid model modifier contract")
    status, reason, raw_effects = obj["status"], obj["reason"], obj["effects"]
    if (status not in ("APPLY", "NO_MODIFIER", "NEEDS_RULING")
            or type(reason) is not str or not reason.strip() or len(reason) > 500
            or type(raw_effects) is not list or len(raw_effects) > 8
            or (status == "APPLY") != bool(raw_effects)):
        raise ModifierError("Incoherent modifier proposal")
    if status == "NEEDS_RULING":
        return ModifierDecision(ctx, status, reason, ())
    if status == "NO_MODIFIER":
        return ModifierDecision(ctx, status, reason, ())
    allowed = {bundle.source_id: bundle for bundle in ctx.bundles}
    approved_facts = {key for key, true in ctx.facts if true}
    contributions: list[ModifierContribution] = []
    seen_sources: set[tuple[str, str]] = set()
    seen_exclusive: set[tuple[str, str]] = set()
    for raw_item in raw_effects:
        if (not isinstance(raw_item, dict)
                or not {"operation","amount","source_id","source_excerpt",
                        "fact_keys","exclusive_group"}.issubset(raw_item)
                or set(raw_item) - {"operation","amount","source_id",
                                   "source_excerpt","fact_keys","exclusive_group",
                                   "scope","effect_id","expires_round"}):
            raise ModifierError("Malformed typed contribution")
        op=raw_item["operation"]
        amount=raw_item["amount"]
        sid=raw_item["source_id"]
        quote=raw_item["source_excerpt"]
        fact_keys=raw_item["fact_keys"]
        exclusive=raw_item["exclusive_group"]
        scope=raw_item.get("scope","ACTION")
        effect_id=raw_item.get("effect_id","")
        expires_round=raw_item.get("expires_round")
        if (scope not in ("ACTION","ONCE","ROUND","UNTIL_ROUND","COMBAT")
                or not isinstance(effect_id,str)
                or (scope != "ACTION" and not _ID.fullmatch(effect_id))
                or (scope == "ACTION" and effect_id)
                or (scope == "UNTIL_ROUND" and
                    (type(expires_round) is not int or
                     not ctx.round_index <= expires_round <= ctx.round_index + 30))
                or (scope != "UNTIL_ROUND" and expires_round is not None)):
            raise ModifierError("Invalid modifier lifecycle")
        if (op not in _OPERATIONS_BY_EVENT[ctx.event_kind]
                or type(amount) is not int or not -5 <= amount <= 12
                or (op in ("MELEE_TO_HIT", "MELEE_DAMAGE") and not -5 <= amount <= 5)
                or (op in ("ATTACK_BAND", "MORALE_SCORE") and not 2 <= amount <= 12)
                or sid not in allowed or type(quote) is not str
                or len(quote) < 12 or len(quote) > 500
                or quote not in allowed[sid].narrative
                or type(fact_keys) is not list
                or any(not isinstance(x, str) or x not in approved_facts
                       for x in fact_keys)
                or len(fact_keys) != len(set(fact_keys))
                or type(exclusive) is not str or not _ID.fullmatch(exclusive)):
            raise ModifierError("Modifier lacks valid signed source/condition proof")
        if (sid,op) in seen_sources or (op,exclusive) in seen_exclusive:
            raise ModifierError("Duplicate or mutually exclusive modifier")
        seen_sources.add((sid,op))
        seen_exclusive.add((op,exclusive))
        contributions.append(ModifierContribution(
            op,amount,sid,quote,tuple(fact_keys),exclusive,
            scope,effect_id,expires_round))
    return ModifierDecision(ctx,status,reason,tuple(contributions))


def validate_modifier_decision(decision: ModifierDecision) -> ModifierDecision:
    """Revalidate a typed model proposal at the deterministic Engine boundary.

    A dataclass can otherwise be fabricated without going through the LLM
    response parser. This is generic schema/provenance verification, not an
    interpretation of any monster, character, spell or environmental rule.
    """
    if not isinstance(decision, ModifierDecision):
        raise ModifierError("Structured modifier decision required")
    payload = {
        "status": decision.status,
        "reason": decision.reason,
        "effects": [
            {**asdict(effect), "fact_keys": list(effect.fact_keys)}
            for effect in decision.effects
        ],
    }
    try:
        result = _parse_model_decision(json.dumps(payload), decision.context)
    except (TypeError, ValueError, AttributeError):
        raise ModifierError("Invalid typed modifier decision") from None
    if result != decision:
        raise ModifierError("Modifier data differs from its verified source")
    return result


class ModelModifierAgent(Braider):
    """Genuine model runtime, reusable existing Responses policy, no species code."""

    def __init__(self, *, runtime: ModelRuntime, model_target: ModelTarget) -> None:
        super().__init__(
            runtime=runtime,
            model_targets={ModelChoice.BALANCED: model_target},
            model_choice=ModelChoice.BALANCED,
            allowed_context=frozenset({ContextItem.TASK_CONTEXT}),
            instructions=_INSTRUCTIONS,
        )

    @classmethod
    def from_live_policy(cls, policy: OpenAIResponsesPolicy) -> "ModelModifierAgent":
        return cls(runtime=ResponsesBraiderRuntime(policy),
                   model_target=ModelTarget("openai",policy.model))

    def interpret(self, context: ModifierContext) -> ModifierDecision:
        if not isinstance(context, ModifierContext):
            raise ModifierError("Trusted typed modifier context required")
        # All source and rules material enters through the separately
        # authorised TASK_CONTEXT; the model is never given arbitrary SQL.
        task = {
            "event_kind":context.event_kind,
            "actor_id":context.actor_id,
            "target_id":context.target_id,
            "group_id":context.group_id,
            "encounter_id":context.encounter_id,
            "state_version":context.state_version,
            "facts":dict(context.facts),
            "actor_roles":dict(context.actor_roles),
            "round_index":context.round_index,
            "scene_narrative":context.scene_narrative,
            "action_narrative":context.action_narrative,
            "already_applied_deterministic_modifiers": [
                {"operation":op,"amount":amount,"source_id":source}
                for op,amount,source in context.baseline_modifiers],
            "combat_rule_bundles":[{
                "source_id":b.source_id,
                "source_version":b.source_version,
                "combat_guidance":b.combat_guidance,
                "general_description":b.general_description,
                "special_encounter_features":b.special_encounter_features
            } for b in context.bundles],
        }
        response = self.invoke(
            json.dumps({"task":"EVALUATE_MODIFIERS","event_id":context.event_id},
                       separators=(",",":")),
            approved_context={ContextItem.TASK_CONTEXT:json.dumps(task,separators=(",",":"))},
            trace_id=context.event_id,
        )
        if response.error_code is not None or not isinstance(response.text,str):
            raise ModifierError("Combat modifier model unavailable")
        return _parse_model_decision(response.text,context)
