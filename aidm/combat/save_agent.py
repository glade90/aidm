"""DES-001.7.3 Combat Agent saving throw interpretation and trusted handoff.

A separate narrow task: the model chooses whether a save is needed, target,
category and contextual modifiers from server-approved rule prose. Python
validates the contract and rolls; no automatic spell or condition effects.
"""
from __future__ import annotations
from aidm.prompt_registry import instructions_for
from aidm.provider_audit import domain_validation

from dataclasses import asdict, dataclass, replace
import json
from threading import RLock
from typing import TYPE_CHECKING, Protocol

from braider import Braider, ContextItem, ModelChoice, ModelRuntime, ModelTarget
from aidm.saving_throws import (
    SaveActor, SaveCategory, SaveContext, SaveError, SaveGuidance, SaveModifier,
    SaveReceipt, SaveRequest, SavingThrowTool, _label,
)
from .state import Combatant, Origin

if TYPE_CHECKING:
    from .engine import CombatEngine


SAVE_PROMPT = instructions_for("CB-09")
SAVE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["status", "actor_id", "category", "source_rule_ref", "reason", "modifiers"],
    "properties": {
        "status": {"type": "string", "enum": ["SAVE", "NO_SAVE", "NEEDS_RULING"]},
        "actor_id": {"type": ["string", "null"]},
        "category": {"type": ["string", "null"], "enum": [c.value for c in SaveCategory]+[None]},
        "source_rule_ref": {"type": ["string", "null"]},
        "reason": {"type": "string"},
        "modifiers": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["amount", "source_id", "reason"],
            "properties": {"amount": {"type": "integer"}, "source_id": {"type": "string"},
                           "reason": {"type": "string"}}
        }}
    }
}


def _unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise SaveError("Duplicate save response key")
        obj[key] = value
    return obj


@dataclass(frozen=True, slots=True)
class SaveDecision:
    context: SaveContext
    status: str
    source_rule_ref: str | None
    reason: str
    request: SaveRequest | None = None


def parse_save(raw: str, context: SaveContext) -> SaveDecision:
    try:
        obj = json.loads(raw, object_pairs_hook=_unique_pairs)
        if type(obj) is not dict or set(obj) != set(SAVE_SCHEMA["required"]):
            raise SaveError("Invalid save proposal fields")
        status = obj["status"]
        reason = obj["reason"]
        _label(reason, "save rationale", 500)
        if status not in ("SAVE", "NO_SAVE", "NEEDS_RULING"):
            raise SaveError("Invalid saving throw decision")
        mods = obj["modifiers"]
        if type(mods) is not list or len(mods) > 8:
            raise SaveError("Invalid saving throw modifiers")
        sid = obj["source_rule_ref"]
        if status != "SAVE":
            if obj["actor_id"] is not None or obj["category"] is not None or mods:
                raise SaveError("Non-save decision cannot contain executable proposal")
            if status == "NEEDS_RULING":
                if sid is not None:
                    raise SaveError("Unresolved save cannot claim source authority")
            elif type(sid) is not str or sid not in {g.source_id for g in context.guidance}:
                raise SaveError("No-save decision needs approved source")
            return SaveDecision(context, status, sid, reason)
        actor = next((a for a in context.actors if a.actor_id == obj["actor_id"]), None)
        if actor is None:
            raise SaveError("Unknown save target")
        contributions = []
        for m in mods:
            if type(m) is not dict or set(m) != {"amount", "source_id", "reason"}:
                raise SaveError("Invalid modifier fields")
            contributions.append(SaveModifier(**m))
        request = SaveRequest(context, actor.actor_id, actor.save_profile_ref,
                              SaveCategory(obj["category"]), sid, reason, tuple(contributions))
        return SaveDecision(context, status, sid, reason, request)
    except SaveError:
        raise
    except (TypeError, ValueError, KeyError):
        raise SaveError("Malformed saving throw decision") from None


class SavePolicy(Protocol):
    def propose_saving_throw(self, context: SaveContext) -> SaveDecision: ...


class SavingThrowAgent(Braider):
    """Dedicated task; the existing intent/narration prompt remains unchanged."""
    def __init__(self, *, runtime: ModelRuntime, model_target: ModelTarget):
        super().__init__(runtime=runtime, model_targets={ModelChoice.BALANCED: model_target},
                         allowed_context=frozenset({ContextItem.TASK_CONTEXT}),
                         instructions=SAVE_PROMPT)

    def propose_saving_throw(self, context: SaveContext) -> SaveDecision:
        if not isinstance(context, SaveContext):
            raise SaveError("Expected trusted saving throw context")
        result = self.invoke(json.dumps({"task": "SAVING_THROW"}),
            approved_context={ContextItem.TASK_CONTEXT: json.dumps(asdict(context))},
            trace_id=context.correlation_id)
        if not result.succeeded or result.text is None:
            domain_validation("ERROR", "SAVING_THROW")
            raise SaveError("Saving throw interpretation unavailable")
        try:
            decision = parse_save(result.text, context)
        except Exception:
            domain_validation("REJECTED", "SAVING_THROW")
            raise
        domain_validation("PASSED", "SAVING_THROW")
        return decision


def save_actor(actor: Combatant) -> SaveActor:
    # Explicit creature SaveAs is authoritative; a PC's known class/level
    # is a fallback only for a non-creature. No HD or level guess.
    ref = actor.save_profile_ref
    if ref is None and actor.origin is not Origin.CREATURE:
        ref = actor.class_level_ref
    if ref is None:
        raise SaveError("Actor has no authoritative saving throw profile")
    scores = {v.name: v.source_value for v in actor.ability_scores}
    for override in actor.scenario_overrides:
        scores[override.field_name] = override.scenario_value
    facts = tuple((key, str(value)) for key, value in sorted(scores.items()))
    facts += tuple((f"status_{i}", tag) for i, tag in enumerate(actor.status_tags))
    return SaveActor(actor.encounter_actor_id, ref, facts)


def effect_modifiers(effects, actor_id: str, category: SaveCategory, against_actor_id: str | None) -> tuple[SaveModifier, ...]:
    """What the combatant's active effects add to this saving throw, one entry for each rule text, with the effect's name."""
    given: dict[str, tuple[int, str]] = {}
    for a in effects.save_adjustments(actor_id, category.value, against_actor_id):
        given[a.source_ref] = (given.get(a.source_ref, (0, ""))[0] + a.amount, effects.name_of(a.effect_id))
    return tuple(SaveModifier(n, ref, name) for ref, (n, name) in sorted(given.items()) if n)


@dataclass(frozen=True, slots=True)
class CombatSaveResult:
    decision: SaveDecision
    receipt: SaveReceipt | None


class CombatSaveResolver:
    """One per encounter, called by a trusted mechanic at its legal phase.

    This does not introduce any automatic trigger for melee or magic. The
    caller must supply the event's approved sources and currently legal actors.
    """
    def __init__(self, engine: CombatEngine, policy: SavePolicy):
        from .engine import CombatEngine
        if not isinstance(engine, CombatEngine) or not callable(getattr(policy, "propose_saving_throw", None)):
            raise SaveError("Trusted engine and saving throw policy required")
        self._engine = engine
        self._policy = policy
        self._lock = RLock()
        self._attempts: dict[tuple[str, str], SaveContext] = {}
        self._results: dict[tuple[str, str], CombatSaveResult] = {}

    def resolve(self, *, request_id: str, correlation_id: str, event: str,
                allowed_actor_ids: tuple[str, ...], guidance: tuple[SaveGuidance, ...],
                facts: tuple[tuple[str, str], ...] = (), against_actor_id: str | None = None) -> CombatSaveResult:
        engine = self._engine
        with engine._lock, self._lock:
            if engine.outcome is not None or engine._blocked_reason is not None:
                raise SaveError("Combat is terminal or paused")
            if (not isinstance(allowed_actor_ids, tuple)
                    or any(type(a) is not str for a in allowed_actor_ids)
                    or len(set(allowed_actor_ids)) != len(allowed_actor_ids)):
                raise SaveError("Invalid permitted target identities")
            by_id = {a.encounter_actor_id: a for a in engine.definition.members}
            if not all(a in by_id for a in allowed_actor_ids):
                raise SaveError("Unknown combat actor")
            actors = []
            for aid in allowed_actor_ids:
                actor = save_actor(by_id[aid])
                if engine._condition_state is not None:
                    active = engine._condition_state.get_active(aid).active
                    actor = SaveActor(actor.actor_id, actor.save_profile_ref,
                                      actor.facts+tuple((f"active_condition_{i}", c.code)
                                                        for i,c in enumerate(active)))
                actors.append(actor)
            effects = engine.effects
            texts = {} if effects is None else {
                c.source_ref: c.text for aid in allowed_actor_ids for c in effects.governing_text(aid)}
            # DES-006.3: the specialist sees the exact rule text of every active effect. The adjustment itself comes
            # from the validated reading of that text below, so it can be neither missed nor counted twice.
            guidance = (*guidance, *(SaveGuidance(ref, text) for ref, text in sorted(texts.items())
                                     if ref not in {g.source_id for g in guidance}))
            context = SaveContext(f"{engine.session_id}:{engine.definition.encounter_id}",
                                  request_id, correlation_id, engine.profile.profile_id,
                                  engine.version, event, tuple(actors), guidance, facts,
                                  engine.round_index, engine.profile.base_rules)
            key = context.key
            if key in self._attempts:
                if self._attempts[key] != context:
                    raise SaveError("Conflicting combat save replay")
                if key not in self._results:
                    raise SaveError("Saving throw needs investigation")
                return self._results[key]
            self._attempts[key] = context
            try:
                decision = self._policy.propose_saving_throw(context)
            except SaveError:
                raise
            except Exception:
                raise SaveError("Saving throw interpretation unavailable") from None
            if (not isinstance(decision, SaveDecision) or decision.context != context
                    or decision.status not in ("SAVE", "NO_SAVE", "NEEDS_RULING")
                    or decision.status == "NEEDS_RULING"):
                raise SaveError("Saving throw needs a ruling")
            # Revalidate typed policy output, even a scripted/injected policy.
            if decision.status == "SAVE":
                req = decision.request
                if (not isinstance(req, SaveRequest) or req.context != context
                        or req.source_rule_ref != decision.source_rule_ref
                        or req.reason != decision.reason):
                    raise SaveError("Untrusted save decision")
                if effects is not None:
                    req = replace(req, modifiers=(
                        *(m for m in req.modifiers if m.source_id not in texts),
                        *effect_modifiers(effects, req.actor_id, req.category, against_actor_id)))
                    decision = replace(decision, request=req)
                receipt = engine.saving_throws.resolve(req)
                engine.record_saving_throw(receipt, event)
            else:
                if (decision.request is not None or type(decision.source_rule_ref) is not str
                        or decision.source_rule_ref not in {g.source_id for g in guidance}):
                    raise SaveError("Untrusted no-save decision")
                _label(decision.reason, "save rationale", 500)
                receipt = None
            result = CombatSaveResult(decision, receipt)
            self._results[key] = result
            return result

    def journal(self) -> tuple[CombatSaveResult, ...]:
        with self._lock:
            return tuple(self._results.values())
