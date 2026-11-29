"""DES-001.7.4 — generic, model-interpreted combat modifiers.

This is a PROPOSAL boundary. An LLM reads approved, pinned natural-language
Combat guidance and trusted actor/scene facts; it never rolls dice, changes HP,
chooses the attack table, or asserts that a condition is already committed.
The deterministic engine independently validates the returned typed proposal.

No species is encoded as a Python conditional, keyword parser or lookup table.
"""
from __future__ import annotations

from dataclasses import dataclass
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
    "You are the Combat Agent's monster/actor rules-interpreter, NOT the DM. "
    "Reason from the supplied immutable versioned COMBAT guidance and trusted "
    "encounter facts, never from species-specific hardcoded programming or the "
    "player's guesses. Return ONLY one strict JSON object with keys "
    "'status', 'reason', 'effects'. status is APPLY, NO_MODIFIER or NEEDS_RULING. "
    "When APPLY, effects is an array of typed objects each containing exactly "
    "'operation','amount','source_id','source_excerpt','fact_keys','exclusive_group'. "
    "Operations: MELEE_TO_HIT (signed additive hit roll), MELEE_DAMAGE (signed "
    "additive damage roll), ATTACK_BAND (SET monster hit dice band), MORALE_SCORE "
    "(SET group morale score; never a free morale check). "
    "source_excerpt MUST be a literal excerpt present in the cited source's "
    "combat guidance; source_id MUST exactly match an authorised bundle. "
    "fact_keys lists required facts that must be true in the trusted context. "
    "Never apply a modifier when its condition is unknown or false; never apply "
    "a light penalty merely because of torch/lantern lighting. Treat actor "
    "role, leader versus chieftain variants, and attack/damage as separate. "
    "Distinct variants must not stack mutually exclusive role bonuses. "
    "Use NO_MODIFIER with no effects if none apply. Use NEEDS_RULING with "
    "no effects for missing prerequisite, unsupported table/effect or ambiguity. "
    "Never invent a die result, HP, source text, new rule, save, actor, effect "
    "duration or combat outcome. No free-form prose outside JSON."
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

    def __post_init__(self) -> None:
        if (not isinstance(self.source_id, str) or not _ID.fullmatch(self.source_id)
                or not isinstance(self.source_version, str) or not self.source_version
                or type(self.actor_ids) is not tuple or not self.actor_ids
                or len(set(self.actor_ids)) != len(self.actor_ids)
                or any(not isinstance(x, str) or not _ID.fullmatch(x)
                       for x in self.actor_ids)
                or not isinstance(self.combat_guidance, str)
                or not self.combat_guidance.strip() or len(self.combat_guidance) > 12000):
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

    def __post_init__(self) -> None:
        for field in ("event_id", "actor_id", "encounter_id", "rules_profile_ref"):
            v = getattr(self, field)
            if not isinstance(v, str) or not _ID.fullmatch(v):
                raise ModifierError("Invalid trusted modifier context")
        for field in ("target_id", "group_id"):
            v = getattr(self, field)
            if v is not None and (not isinstance(v, str) or not _ID.fullmatch(v)):
                raise ModifierError("Invalid trusted target/group")
        if self.event_kind not in _OPERATIONS_BY_EVENT or (
                type(self.state_version) is not int or self.state_version < 0):
            raise ModifierError("Unrecognised event or version")
        if (type(self.facts) is not tuple or
                len(set(name for name, _ in self.facts)) != len(self.facts) or
                any(not isinstance(name, str) or not _ID.fullmatch(name)
                    or type(value) is not bool for name, value in self.facts)):
            raise ModifierError("Untrusted or ambiguous environment facts")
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
        if not isinstance(raw_item, dict) or set(raw_item) != {
                "operation", "amount", "source_id", "source_excerpt",
                "fact_keys", "exclusive_group"}:
            raise ModifierError("Malformed typed contribution")
        op=raw_item["operation"]
        amount=raw_item["amount"]
        sid=raw_item["source_id"]
        quote=raw_item["source_excerpt"]
        fact_keys=raw_item["fact_keys"]
        exclusive=raw_item["exclusive_group"]
        if (op not in _OPERATIONS_BY_EVENT[ctx.event_kind]
                or type(amount) is not int or not -5 <= amount <= 12
                or (op in ("MELEE_TO_HIT", "MELEE_DAMAGE") and not -5 <= amount <= 5)
                or (op in ("ATTACK_BAND", "MORALE_SCORE") and not 2 <= amount <= 12)
                or sid not in allowed or type(quote) is not str
                or len(quote) < 12 or len(quote) > 500
                or quote not in allowed[sid].combat_guidance
                or not _numeric_source_anchor(op,amount,quote)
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
            op,amount,sid,quote,tuple(fact_keys),exclusive))
    return ModifierDecision(ctx,status,reason,tuple(contributions))


def _numeric_source_anchor(operation: str, amount: int, excerpt: str) -> bool:
    """Generic lexical guard on LLM arithmetic; NOT a species interpreter.

    A model cannot cite a rule that says -1 to Hit and silently send +5,
    or cite the 4-HD row and request the 6-HD row. Deliberately fail closed
    when quoted source wording gives no independently checkable NUMBER.
    BON must still judge nuanced semantics and applicable exceptions.
    """
    lower=excerpt.casefold()
    if operation in ("MELEE_TO_HIT","MELEE_DAMAGE"):
        label=r"\bhit\b" if operation=="MELEE_TO_HIT" else r"\bdamage\b"
        if re.search(label,lower) is None:
            return False
        signed=re.findall(r"(?<![\w])([+-][0-9]{1,2})(?![0-9])",excerpt)
        return len(signed)==1 and int(signed[0])==amount
    if operation=="ATTACK_BAND":
        bands=re.findall(r"\b([1-9][0-9]?)\s*[- ]?\s*HD\b",excerpt,re.IGNORECASE)
        return len(bands)==1 and int(bands[0])==amount and "attack" in lower
    if operation=="MORALE_SCORE":
        scores=re.findall(r"\b(?:morale|ml)\s+from\s+[0-9]{1,2}\s+to\s+([0-9]{1,2})\b",
                          excerpt,re.IGNORECASE)
        return len(scores)==1 and int(scores[0])==amount
    return False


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
            "combat_rule_bundles":[{
                "source_id":b.source_id,
                "source_version":b.source_version,
                "combat_guidance":b.combat_guidance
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
