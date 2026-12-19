"""DES-001.7.4 — generic, model-interpreted combat modifiers.

This is a PROPOSAL boundary. An LLM reads approved, pinned natural-language
Combat guidance and trusted actor/scene facts; it never rolls dice, changes HP,
chooses the attack table, or asserts that a condition is already committed.
The deterministic engine independently validates the returned typed proposal.

No species is encoded as a Python conditional, keyword parser or lookup table.
"""
from __future__ import annotations
from aidm.prompt_registry import instructions_for, fragment_for

from dataclasses import asdict, dataclass, replace
import json
import logging
import re
from typing import Any, Callable, Protocol

from braider import Braider, BraiderErrorCode, ContextItem, ModelChoice, ModelRuntime, ModelTarget

from aidm.config import load_config

from .state import Combatant
from .live_policy import OpenAIResponsesPolicy
from aidm.provider_audit import begin_attempt, domain_validation
from .round_agent import ResponsesBraiderRuntime


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:\-]{0,127}\Z")
_ALLOWED_OPERATIONS = frozenset(("MELEE_TO_HIT", "MELEE_DAMAGE", "ATTACK_BAND", "MORALE_SCORE"))
_OPERATIONS_BY_EVENT = {
    "MELEE_ATTACK": frozenset(("MELEE_TO_HIT", "MELEE_DAMAGE", "ATTACK_BAND")),
    "MORALE_RECHECK": frozenset(("MORALE_SCORE",)),
}
_INSTRUCTIONS = instructions_for("CB-07")


class ModifierError(ValueError):
    """Fail-closed rules-adjudication error; no dice or HP should be consumed."""


class ModifierProviderUnavailable(ModifierError):
    """Technical provider failure, not a game ruling or accepted zero."""

    def __init__(self):
        super().__init__("Modifier provider unavailable")


class ModifierRulingRequired(ModifierError):
    """A real model/source prerequisite requires adjudication, not provider recovery."""


class ModifierReviewError(ModifierError):
    """The model inventory and executable effects do not reconcile."""


class ModifierRetriesExhausted(ModifierError):
    """All configured attempts failed. Trusted orchestrator must PAUSE combat."""

    def __init__(self, *, event_id: str, attempts: int,
                 last_failure_reason: str) -> None:
        self.event_id = event_id
        self.attempts = attempts
        # Only developer-controlled validator codes or generic transport
        # categories; never untrusted model body, API response or secrets.
        self.last_failure_reason = last_failure_reason
        super().__init__(
            "Modifier interpretation exhausted; combat must pause: "
            + last_failure_reason)


_MODIFIER_LOG = logging.getLogger("aidm.combat.modifiers")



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
    species: str | None = None
    source_field: str = "combat_guidance"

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
                or (self.species is not None and (type(self.species) is not str or not self.species.strip()))
                or self.source_field not in ("combat_guidance", "SpecialAttacksFeatures")
                or (not self.narrative.strip() and self.source_field != "SpecialAttacksFeatures")):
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
    attacker: Combatant | None = None
    target: Combatant | None = None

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
                       or not isinstance(role, str) or not role.strip() or len(role) > 160
                       for n, role in self.actor_roles)):
            raise ModifierError("Missing or duplicate actor roles")
        if (type(self.bundles) is not tuple or not self.bundles or
                len({b.source_id for b in self.bundles}) != len(self.bundles)
                or any(not isinstance(b, RuleBundle) or
                       (self.actor_id not in b.actor_ids and self.target_id not in b.actor_ids) for b in self.bundles)):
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
    review: tuple[tuple[str, str, str | None, str, int | None, str], ...] = ()
    contract: str = "legacy"

    def total(self, operation: str) -> int:
        return sum(x.amount for x in self.effects if x.operation == operation)


class ModifierPolicy(Protocol):
    def interpret(self, context: ModifierContext) -> ModifierDecision: ...


def _review_rows(rows: Any, decision: ModifierDecision) -> ModifierDecision:
    """Validate declared semantic coverage, not natural-language truth."""
    ctx = decision.context
    if decision.status == "NEEDS_RULING":
        if rows != []:
            raise ModifierReviewError("Ruling response must have an empty review")
        return decision
    if type(rows) is not list or not 1 <= len(rows) <= 48:
        raise ModifierReviewError("Missing or oversized semantic rule review")
    sources = {b.source_id: b for b in ctx.bundles}
    ops = _OPERATIONS_BY_EVENT[ctx.event_kind]
    required = {(sid, op) for sid in sources for op in ops}
    covered: set[tuple[str, str]] = set()
    no_rule: set[tuple[str, str]] = set()
    clauses: set[tuple[str, str, str | None]] = set()
    applied: set[int] = set()
    result = []
    for row in rows:
        if type(row) is not list or len(row) != 6:
            raise ModifierReviewError("Malformed semantic review row")
        sid, op, quote, disposition, index, reason = row
        if (type(sid) is not str or sid not in sources or type(op) is not str
                or op not in ops or disposition not in
                ("APPLY","EXCLUDED","ALTERNATIVE","BASELINE","NO_RULE")
                or type(reason) is not str or not reason.strip() or len(reason) > 160):
            raise ModifierReviewError("Invalid semantic review source or operation")
        pair = (sid, op)
        if disposition == "NO_RULE":
            if quote is not None or index is not None or pair in covered:
                raise ModifierReviewError("Conflicting no-rule review")
            no_rule.add(pair)
        elif (type(quote) is not str or not 12 <= len(quote) <= 500
                or quote not in sources[sid].narrative or pair in no_rule):
            raise ModifierReviewError("Review clause lacks literal source evidence")
        if (sid,op,quote) in clauses:
            raise ModifierReviewError("Duplicate semantic review clause")
        clauses.add((sid,op,quote))
        covered.add(pair)
        if disposition in ("APPLY","ALTERNATIVE"):
            if type(index) is not int or not 0 <= index < len(decision.effects):
                raise ModifierReviewError("Applicable or competing rule missing its effect")
            effect = decision.effects[index]
            if effect.operation != op:
                raise ModifierReviewError("Semantic review operation differs from effect")
            if disposition == "APPLY":
                if (index in applied or effect.source_id != sid
                        or effect.source_excerpt != quote):
                    raise ModifierReviewError("Applicable review does not match effect")
                applied.add(index)
            elif effect.source_id == sid and effect.source_excerpt == quote:
                raise ModifierReviewError("Alternative cannot be its own selected effect")
        elif index is not None:
            raise ModifierReviewError("Excluded rule must not reference an effect")
        if disposition == "BASELINE" and not any(
                baseline[0] == op for baseline in ctx.baseline_modifiers):
            raise ModifierReviewError("No deterministic baseline for excluded rule")
        result.append(tuple(row))
    if covered != required or applied != set(range(len(decision.effects))):
        raise ModifierReviewError("Incomplete source/operation review or unmatched effects")
    return ModifierDecision(ctx,decision.status,decision.reason,decision.effects,tuple(result))


def _parse_model_decision(raw: str, ctx: ModifierContext, *,
                          require_review: bool = False) -> ModifierDecision:
    try:
        obj = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise ModifierError("Invalid model modifier proposal") from None
    if not isinstance(obj, dict) or set(obj) not in (
            {"status", "reason", "effects"}, {"status", "reason", "effects", "review"}):
        raise ModifierError("Invalid model modifier contract")
    status, reason, raw_effects = obj["status"], obj["reason"], obj["effects"]
    if (status not in ("APPLY", "NO_MODIFIER", "NEEDS_RULING")
            or type(reason) is not str or not reason.strip() or len(reason) > 500
            or type(raw_effects) is not list or len(raw_effects) > 8
            or (status == "APPLY") != bool(raw_effects)):
        raise ModifierError("Incoherent modifier proposal")
    def finish(effects):
        decision = ModifierDecision(ctx,status,reason,tuple(effects))
        if "review" in obj:
            return _review_rows(obj["review"],decision)
        if require_review:
            raise ModifierReviewError("Mandatory semantic review missing")
        return decision
    if status in ("NEEDS_RULING","NO_MODIFIER"):
        return finish(())
    allowed = {bundle.source_id: bundle for bundle in ctx.bundles}
    approved_facts = {key for key, true in ctx.facts if true}
    contributions: list[ModifierContribution] = []
    seen_sources: dict[tuple[str, str], list[tuple[int,int]]] = {}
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
        if ((op == "MORALE_SCORE" or op == "ATTACK_BAND") and scope != "ACTION"):
            raise ModifierError("Absolute rating/table proposals must be ACTION scoped")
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
        start = allowed[sid].narrative.index(quote)
        end = start + len(quote)
        spans = seen_sources.setdefault((sid,op),[])
        if ((op,exclusive) in seen_exclusive
                or any(start < b and a < end for a,b in spans)
                or (op in ("ATTACK_BAND","MORALE_SCORE") and
                    any(previous.operation == op for previous in contributions))):
            raise ModifierError("Duplicate or mutually exclusive modifier")
        spans.append((start,end))
        seen_exclusive.add((op,exclusive))
        contributions.append(ModifierContribution(
            op,amount,sid,quote,tuple(fact_keys),exclusive,
            scope,effect_id,expires_round))
    return finish(contributions)


def duplicates_applied_baseline(baseline, operation, source_id):
    """A zero baseline records provenance, not an applied adjustment."""
    return any(op == operation and amount != 0 and sid == source_id
               for op, amount, sid in baseline)


def validate_modifier_decision(decision: ModifierDecision) -> ModifierDecision:
    """Revalidate a typed model proposal at the deterministic Engine boundary.

    A dataclass can otherwise be fabricated without going through the LLM
    response parser. This is generic schema/provenance verification, not an
    interpretation of any monster, character, spell or environmental rule.
    """
    if not isinstance(decision, ModifierDecision):
        raise ModifierError("Structured modifier decision required")
    if decision.contract == "melee-v4":
        from .simple_melee import validate_simple_decision
        return validate_simple_decision(decision)
    if decision.contract == "batch-v1":
        if (decision.context.attacker is None or decision.context.target is None
                or decision.context.attacker.encounter_actor_id!=decision.context.actor_id
                or decision.context.target.encounter_actor_id!=decision.context.target_id
                or any(e.scope!="ACTION" for e in decision.effects)):
            raise ModifierError("Invalid batch checkpoint projection")
        if any(duplicates_applied_baseline(decision.context.baseline_modifiers,
                                           e.operation, e.source_id) for e in decision.effects):
            raise ModifierError("Duplicate deterministic baseline source")
        validate_modifier_decision(replace(decision,contract="legacy"))
        return decision
    if decision.contract != "legacy":
        raise ModifierError("Unknown modifier contract")
    payload = {
        "status": decision.status,
        "reason": decision.reason,
        "effects": [
            {**asdict(effect), "fact_keys": list(effect.fact_keys)}
            for effect in decision.effects
        ],
    }
    if decision.review:
        payload["review"] = list(decision.review)
    try:
        result = _parse_model_decision(json.dumps(payload), decision.context)
    except (TypeError, ValueError, AttributeError):
        raise ModifierError("Invalid typed modifier decision") from None
    if result != decision:
        raise ModifierError("Modifier data differs from its verified source")
    return result


class LegacyModelModifierAgent(Braider):
    """Genuine model runtime, reusable existing Responses policy, no species code."""

    def __init__(self, *, runtime: ModelRuntime, model_target: ModelTarget,
                 max_attempts: int | None = None) -> None:
        if max_attempts is None:
            max_attempts = load_config().modifier_max_attempts
        if type(max_attempts) is not int or max_attempts < 1:
            raise ModifierError("Modifier max_attempts must be a positive integer")
        self._max_attempts = max_attempts
        super().__init__(
            runtime=runtime,
            model_targets={ModelChoice.BALANCED: model_target},
            model_choice=ModelChoice.BALANCED,
            allowed_context=frozenset({ContextItem.TASK_CONTEXT}),
            instructions=_INSTRUCTIONS,
        )

    @classmethod
    def from_live_policy(cls, policy: OpenAIResponsesPolicy, *,
                         max_attempts: int | None = None) -> "ModelModifierAgent":
        # Typed multi-field modifier proposals need more output space than
        # short intent/narration; only this specialist opts into the budget.
        return cls(runtime=ResponsesBraiderRuntime(
            policy,max_output_tokens=1200,max_text_chars=12000),
                   model_target=ModelTarget("openai",policy.model),
                   max_attempts=max_attempts)

    def _parse_response(self, raw: str, context: ModifierContext) -> ModifierDecision:
        return _parse_model_decision(raw,context,require_review=True)

    def interpret(
            self, context: ModifierContext, *,
            on_failed_attempt: Callable[[ModifierContext, int, int, str], None] | None = None,
    ) -> ModifierDecision:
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
            "output_contract":{
                "schema_revision":"AIDM-DES-001.7.4-LLM-v3",
                "required_top_level_keys":["status","reason","effects","review"],
                "review_row_fields":["source_id","operation","source_excerpt",
                    "disposition","effect_index","reason"],
                "review_coverage":fragment_for("CB-07", "review_coverage"),
                "required_effect_keys":["operation","amount","source_id",
                    "source_excerpt","fact_keys","exclusive_group","scope",
                    "effect_id","expires_round"],
                "allowed_operations":sorted(_OPERATIONS_BY_EVENT[context.event_kind]),
                "allowed_status":["APPLY","NO_MODIFIER","NEEDS_RULING"],
                "allowed_scopes":["ACTION","ONCE","ROUND","UNTIL_ROUND","COMBAT"],
                "allowed_source_ids":[b.source_id for b in context.bundles],
                "allowed_true_fact_keys":[key for key,value in context.facts if value],
                "action_only_operations":["ATTACK_BAND","MORALE_SCORE"],
                "current_round":context.round_index,
                "action_effect_id":"","action_expires_round":None,
                "other_scope_expires_round":None,
                "no_effects_statuses":["NO_MODIFIER","NEEDS_RULING"],
                "morale_score_semantics":fragment_for("CB-07", "morale_score_semantics"),
                "baseline_semantics":fragment_for("CB-07", "baseline_semantics")
            },
            "combat_rule_bundles":[{
                "source_id":b.source_id,
                "source_version":b.source_version,
                "combat_guidance":b.combat_guidance,
                "general_description":b.general_description,
                "special_encounter_features":b.special_encounter_features
            } for b in context.bundles],
        }
        task_input = json.dumps(
            {"task":"EVALUATE_MODIFIERS","event_id":context.event_id},
            separators=(",",":"))
        approved = {ContextItem.TASK_CONTEXT:json.dumps(task,separators=(",",":"))}
        if on_failed_attempt is not None and not callable(on_failed_attempt):
            raise ModifierError("Invalid internal modifier-warning callback")
        last_response: str | None = None
        last_failure_reason: str | None = None
        # Configured total model requests maximum, including original.
        # No roll, HP mutation, encounter version change or effect commit
        # can happen in this specialist; Engine runs only after success.
        for attempt in range(1, self._max_attempts + 1):
            begin_attempt(attempt)
            if attempt == 1:
                request = task_input
            else:
                request = json.dumps({
                    "task":"REPAIR_MODIFIER_JSON" if last_response is not None
                           else "RETRY_MODIFIER_INTERPRETATION",
                    "event_id":context.event_id,
                    "attempt":attempt,
                    "max_attempts":self._max_attempts,
                    "invalid_response":last_response[:1800]
                        if last_response is not None else None,
                    "validation_error":last_failure_reason,
                    "repair_contract":fragment_for("CB-08", "repair_contract"),
                }, separators=(",",":"))
            failure_code: str
            last_response = None
            try:
                response = self.invoke(
                    request, approved_context=approved,
                    trace_id=f"{context.event_id}.modifier-attempt-{attempt}",
                    _instructions=instructions_for("CB-07" if attempt==1 else "CB-08"))
                if response.error_code is BraiderErrorCode.MODEL_TRANSPORT_UNAVAILABLE:
                    raise ModifierProviderUnavailable()
                if response.error_code is not None or not isinstance(response.text,str):
                    raise ModifierError("Combat modifier model unavailable")
                last_response = response.text
                decision = self._parse_response(response.text, context)
                if decision.status == "NEEDS_RULING":
                    failure_code = "MODEL_NEEDS_RULING"
                    last_failure_reason = "Source prerequisite needs a ruling"
                else:
                    # Model-declared completeness and exact effect mapping
                    # are checked. Semantic truth still needs live UAT.
                    domain_validation("PASSED", "MODIFIER")
                    return decision
            except ModifierProviderUnavailable:
                domain_validation("ERROR", "MODIFIER")
                raise
            except ModifierReviewError as exc:
                failure_code = "INCOMPLETE_MODIFIER_REVIEW"
                last_failure_reason = str(exc)[:180]
            except ModifierError as exc:
                failure_code = "INVALID_MODIFIER_CONTRACT"
                last_failure_reason = str(exc)[:180]
                if last_response is None:
                    failure_code = "MODEL_UNAVAILABLE"
            except Exception:
                # Provider/network/adapter errors are retried as bounded
                # failures. Never print exception str, API keys or raw source.
                failure_code = "MODEL_RUNTIME_FAILURE"
                last_failure_reason = "Model transport unavailable"
            # A warning is mandatory from attempt ONE, even if recovery
            # subsequently succeeds. Journal callback receives metadata
            # only. Failed source/model output never enters public narration.
            domain_validation("NEEDS_RULING" if failure_code=="MODEL_NEEDS_RULING" else "ERROR" if failure_code in ("MODEL_UNAVAILABLE","MODEL_RUNTIME_FAILURE") else "REJECTED", "MODIFIER")
            _MODIFIER_LOG.warning(
                "modifier_llm_attempt_failed event_id=%s actor_id=%s "
                "attempt=%d max_attempts=%d error_code=%s",
                context.event_id, context.actor_id,
                attempt, self._max_attempts, failure_code)
            if on_failed_attempt is not None:
                on_failed_attempt(
                    context,attempt,self._max_attempts,failure_code)
        raise ModifierRetriesExhausted(
            event_id=context.event_id,attempts=self._max_attempts,
            last_failure_reason=last_failure_reason or "model unavailable")


class ModelModifierAgent(LegacyModelModifierAgent):
    """Current melee contract; retain the existing non-melee interpreter."""
    def __init__(self, *, runtime: ModelRuntime, model_target: ModelTarget,
                 max_attempts: int | None = None, melee_runtime: ModelRuntime | None = None):
        super().__init__(runtime=runtime,model_target=model_target,max_attempts=max_attempts)
        from .simple_melee import MELEE_PROMPT
        self.batch_agent = None  # explicit live composition below; legacy injected policies unchanged
        self._melee = Braider(runtime=melee_runtime or runtime,
            model_targets={ModelChoice.BALANCED:model_target},
            model_choice=ModelChoice.BALANCED,
            allowed_context=frozenset({ContextItem.TASK_CONTEXT}),instructions=MELEE_PROMPT)

    @classmethod
    def from_live_policy(cls, policy: OpenAIResponsesPolicy, *, max_attempts=None):
        from .simple_melee import MELEE_SCHEMA
        agent = cls(runtime=ResponsesBraiderRuntime(policy,max_output_tokens=1200,max_text_chars=12000),
                   melee_runtime=ResponsesBraiderRuntime(policy,max_output_tokens=700,
                       max_text_chars=6000,response_schema=MELEE_SCHEMA),
                   model_target=ModelTarget("openai",policy.model),max_attempts=max_attempts)
        from .batch_modifiers import BatchModifierAgent
        agent.batch_agent = BatchModifierAgent(policy, agent._max_attempts)
        return agent

    def interpret(self, context: ModifierContext, *, on_failed_attempt=None) -> ModifierDecision:
        if not isinstance(context,ModifierContext):
            raise ModifierError("Trusted typed modifier context required")
        if context.event_kind != "MELEE_ATTACK":
            return super().interpret(context,on_failed_attempt=on_failed_attempt)
        from .simple_melee import interpret_melee
        return interpret_melee(self._melee,context,self._max_attempts,on_failed_attempt)

