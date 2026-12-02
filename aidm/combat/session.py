"""AIDM-DES-025.2 — trusted in-memory human-driven combat gateway.

Purpose: Drive COSTA's source-backed CombatEngine through existing DM/Meta messages;
         never accept client-supplied hit/HP/rules/dice as authoritative.
Usage: service = CombatSessionService()
       registry.register("combat_session", service)
Change Log: 2026-11-20 DAVOS — initial multi-round session gateway.

The session store is EPHEMERAL. Only the CombatEngine owns encounter HP,
rules arithmetic, raw dice, phase progression and the internal event journal.
No Bookkeeper effects are forged. The live model, when explicitly supplied,
proposes an intention and a non-authoritative narrative, never a rule result.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from threading import RLock
from typing import Any, Protocol
from uuid import uuid4
import re

from aidm.battle_registry import BattleFixture
from aidm.dm.combat_queries import CombatConversationAgent, ConversationDecision, facts_for
from aidm.combat.condition_runtime import CombatConditionRuntime
from aidm.combat.hit_chart import MonsterHitChart, synthetic_hit_chart
from aidm.combat.rules_reference import PrototypeReferenceProvider, UnsupportedRule
from aidm.combat.dice import DiceRoller, RollSource, SystemRandomSource
from aidm.combat.modifiers import ModifierContext, ModifierPolicy, ModifierError
from aidm.combat.modifier_agent import CombatAgentModifierResolver
from aidm.combat.engine import (
    CombatCommand, CombatEngine, CombatError, CombatStatus,
    SurpriseKind, SurpriseResult, canonical_dice_kit,
)
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.rules_reference import FLAIL_RULE, RuleProfile
from aidm.combat.state import Combatant, Controller, EncounterDefinition
from aidm.internal_messages import (
    ErrorCode, InternalRequest, InternalResult, ResultStatus, make_result, safe_failure,
)

_IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
# The default remains the original owner-approved synthetic 3v3.
# Additional fixtures require explicit trusted bootstrap; B1 stays blocked.
APPROVED_TEST_FIXTURE_ID = "owner-canonical-3v3-fixture-v1"
_TURN_LIMIT = 128
_NUMBERED_TARGET = re.compile(r"(?:(.+?)[ -]?)?([0-9]+)\Z")


def _target_key(text: str) -> tuple[str, str] | None:
    """Stable target suffix, never a position in the shrinking alive roster."""
    text = text.strip().casefold()
    if text.isascii() and text.isdecimal():
        return "", text.lstrip("0")
    match = _NUMBERED_TARGET.fullmatch(text)
    if match is None:
        return None
    return ((match.group(1) or "").strip(" -"), match.group(2).lstrip("0"))


def _matching_targets(text: str, targets: tuple[str, ...],
                      labels: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """Resolve exact ID/display label or unambiguous authored numeric suffix."""
    text = text.strip().casefold()
    names = labels or {}
    exact = tuple(t for t in targets if text in (t.casefold(), names.get(t, "").casefold()))
    if exact:
        return exact
    key = _target_key(text)
    if key is None or not key[1]:
        return ()
    prefix, digits = key
    result = []
    for target in targets:
        aliases = (target, names.get(target, ""))
        if any(k is not None and k[1] == digits and (not prefix or k[0] == prefix)
               for k in map(_target_key, aliases)):
            result.append(target)
    return tuple(result)
# Display-only cues are derived from verified engine events. In particular,
# FALL means incapacitated/out of the fight, not confirmed dead.
_COMBAT_CUE_EMOJI = {
    "HIT": "⚔️", "MISS": "💨", "FALL": "💀", "HOLD": "✋",
    "ROUND": "🔄", "INITIATIVE": "🎲",
    "VICTORY": "🏆", "DEFEAT": "💔", "END": "🏁",
}


class IntentPolicy(Protocol):
    """Untrusted intention proposal boundary; never mutates a CombatEngine."""

    def propose(self, *, player_text: str, actor_id: str,
                allowed_targets: tuple[str, ...]) -> tuple[str, str | None]: ...

    def narrate(self, *, verified_events: tuple[str, ...]) -> str | None: ...


def _exact_human_combat_choice(
    player_text: str, allowed_targets: tuple[str, ...],
    visible_labels: Mapping[str, str] | None = None,
) -> tuple[str, str | None] | None:
    """Resolve unambiguous UI shortcuts without an LLM (or a dice roll).

    None means natural language requiring the injected interpreter. A known
    but unavailable numeric target must be rejected here, NEVER sent to an
    LLM that could silently redirect the attack to another surviving foe.
    The authoritative controller still verifies legality after this step.
    """
    text = player_text.strip().casefold()
    if text == "hold":
        return "HOLD", None
    # An explicit attack command is a roster lookup, not a request to
    # substitute another actor. Other free-form prose uses the intent policy.
    explicit = re.fullmatch(r"attack\s+(.+)", text) if visible_labels is not None else None
    if explicit:
        text = explicit.group(1).removeprefix("the ").strip()
    known = tuple(visible_labels) if visible_labels is not None else allowed_targets
    matches = _matching_targets(text, known, visible_labels)
    if len(matches) == 1 and matches[0] in allowed_targets:
        return "ATTACK_MELEE", matches[0]
    key = _target_key(text)
    prefixes = {k[0] for t in known
                for alias in (t, (visible_labels or {}).get(t, ""))
                if (k := _target_key(alias)) is not None}
    if (explicit or matches or (key is not None and
            (not key[0] or key[0] in prefixes or " " not in key[0]))
            or re.fullmatch(r"[a-z0-9]+(?:[._:-][a-z0-9]+)+", text)):
        return "NEEDS_CLARIFICATION", None
    return None


class ScriptedIntentPolicy:
    """Offline, conservative human-input parser; all choices still engine-validated."""

    mode = "OFFLINE_SCRIPTED"

    def propose(self, *, player_text: str, actor_id: str,
                allowed_targets: tuple[str, ...]) -> tuple[str, str | None]:
        exact = _exact_human_combat_choice(player_text, allowed_targets)
        if exact is not None:
            return exact
        text = player_text.strip().casefold()
        if text in ("wait", "pass", "stand firm", "skip", "defend"):
            return "HOLD", None
        if re.search(r"\b(cast|spell|shoot|bow|arrow|move|run|retreat|switch|equip|draw|morale)\b", text):
            return "UNSUPPORTED_RULE", None
        if not re.search(r"\b(attack|attacks|hit|strike|swing|slash|flail)\b", text):
            return "NEEDS_CLARIFICATION", None
        targeted = []
        for target in allowed_targets:
            key = _target_key(target)
            named = (key is not None and bool(key[0]) and
                     re.search(rf"\b{re.escape(key[0])}[ -]?0*{re.escape(key[1])}\b", text))
            if re.search(rf"(?<![\w-]){re.escape(target.casefold())}(?![\w-])", text) or named:
                targeted.append(target)
        if len(targeted) == 1:
            return "ATTACK_MELEE", targeted[0]
        if len(targeted) == 0 and len(allowed_targets) == 1:
            key = _target_key(allowed_targets[0])
            if (key and key[0] and re.search(rf"\b{re.escape(key[0])}\b", text)
                    and not re.search(rf"\b{re.escape(key[0])}[ -]?[0-9]+\b", text)):
                return "ATTACK_MELEE", allowed_targets[0]
        return "NEEDS_CLARIFICATION", None

    def narrate(self, *, verified_events: tuple[str, ...]) -> str | None:
        # Recorded source events speak for themselves in offline mode.
        return None


@dataclass(slots=True)
class _ActiveEncounter:
    engine: CombatEngine
    encounter_id: str
    lock: RLock
    seen_actions: set[str]
    fixture_id: str
    modifier_resolver: CombatAgentModifierResolver | None = None
    last_narrated_seq: int = 0  # once per verified completed round for specialist only
    conversation_token: str | None = None
    conversation: list[dict[str, str]] = field(default_factory=list)


class CombatSessionService:
    """One trusted selected test fixture per session, no external persistence.

    The random encounter ID is a local bearer-like capability in addition to
    the session key, NOT a production user authentication mechanism.
    Per-session RLock covers validation, engine submission, log projection and
    duplicate IDs. A timed-out HTTP thread may still commit: callers must
    VIEW_LOG to resynchronise, never blindly submit the same action again.
    """

    def __init__(
        self, *,
        roll_source_factory: Callable[[], RollSource] = SystemRandomSource,
        intent_policy: IntentPolicy | None = None,
        rule_profile_factory: Callable[[], RuleProfile] | None = None,
        prototype_encounter: EncounterDefinition | None = None,
        battle_fixtures: tuple[BattleFixture, ...] = (),
        hit_chart: MonsterHitChart | None = None,
        modifier_policy: ModifierPolicy | None = None,
        modifier_context_factory: Callable[[CombatCommand, CombatEngine], ModifierContext] | None = None,
        fixture_modifier_policy: ModifierPolicy | None = None,
        condition_runtime_factory: Callable[[EncounterDefinition, IntentPolicy], CombatConditionRuntime] | None = None,
        conversation_agent=None,
        missile_context_factory: Callable | None = None,
    ) -> None:
        if not callable(roll_source_factory):
            raise ValueError("Dice source factory must be callable")
        # Trusted, preconstructed in-memory prototype only. It cannot reach
        # PEQUOD at runtime and cannot enable any B1 selector ID.
        if prototype_encounter is not None and not isinstance(prototype_encounter, EncounterDefinition):
            raise ValueError("Invalid preloaded combat encounter")
        self._prototype_encounter = prototype_encounter
        if (modifier_policy is None) != (modifier_context_factory is None):
            raise ValueError("Trusted modifier policy and rules-context factory must be configured together")
        self._modifier_resolver = (
            CombatAgentModifierResolver(modifier_policy, context_factory=modifier_context_factory)
            if modifier_policy is not None else None)
        self._hit_chart = hit_chart if hit_chart is not None else synthetic_hit_chart()
        if not isinstance(self._hit_chart, MonsterHitChart):
            raise ValueError("Invalid preloaded monster hit chart")
        if (not isinstance(battle_fixtures, tuple)
                or any(not isinstance(f, BattleFixture) for f in battle_fixtures)):
            raise ValueError("Trusted battle fixtures required")
        if any(f.status == "READY" and (f.hit_chart is None or not f.hit_chart.approved)
               for f in battle_fixtures):
            raise ValueError("READY fixture requires approved chart snapshot")
        if hit_chart is not None and any(f.hit_chart is not None and f.hit_chart != hit_chart
                                         for f in battle_fixtures):
            raise ValueError("Conflicting fixture and application chart versions")
        planned = tuple(f for f in battle_fixtures if f.melee_plan is not None)
        if planned and fixture_modifier_policy is None:
            raise ValueError("Reviewed modifier fixtures require an explicit modifier interpreter")
        if planned and self._modifier_resolver is not None:
            raise ValueError("Do not mix fixture-bound and global modifier contexts")
        self._fixture_resolvers = {
            f.fixture_id: CombatAgentModifierResolver(fixture_modifier_policy, context_factory=f.melee_plan)
            for f in planned
        }
        self._battle_fixtures = {f.fixture_id: f for f in battle_fixtures}
        if len(self._battle_fixtures) != len(battle_fixtures):
            raise ValueError("Duplicate battle fixture ID")
        if condition_runtime_factory is not None and not callable(condition_runtime_factory):
            raise ValueError("Condition runtime factory must be server-controlled")
        self._condition_runtime_factory = condition_runtime_factory
        if missile_context_factory is not None and not callable(missile_context_factory):
            raise ValueError("Missile context factory must be trusted")
        self._missile_context_factory = missile_context_factory
        self._source_factory = roll_source_factory
        self._policy = intent_policy if intent_policy is not None else ScriptedIntentPolicy()
        self._conversation_agent = (conversation_agent if conversation_agent is not None
                                    else CombatConversationAgent.for_intent_policy(self._policy))
        if self._conversation_agent is not None and not callable(getattr(self._conversation_agent, "interpret", None)):
            raise ValueError("Trusted DM semantic interpreter required")
        declared_mode = getattr(self._policy, "mode", "INJECTED_POLICY")
        self._intent_mode = (
            declared_mode if declared_mode in ("OFFLINE_SCRIPTED", "LIVE_LLM")
            else "INJECTED_POLICY"
        )
        self._rule_profile_factory = (rule_profile_factory if rule_profile_factory is not None
            else lambda: RuleProfile(
                house_rule_overlays=(FLAIL_RULE,), fixture_loadout_confirmed=True,
            ))
        self._sessions: dict[str, _ActiveEncounter] = {}
        self._lock = RLock()

    def __call__(self, request: InternalRequest) -> InternalResult:
        return self.handle(request)

    def handle(self, request: InternalRequest) -> InternalResult:
        if request.capability != "combat" or request.operation != "combat_turn" or request.is_mutation:
            return safe_failure(request, ErrorCode.UNKNOWN_CAPABILITY, status=ResultStatus.BLOCKED)
        body = request.payload.get("combat")
        if not isinstance(body, Mapping):
            return safe_failure(request, ErrorCode.INVALID_INPUT, status=ResultStatus.NEEDS_PLAYER_INPUT)
        if not isinstance(request.session_id, str) or _IDENT.fullmatch(request.session_id) is None:
            return safe_failure(request, ErrorCode.INVALID_INPUT, status=ResultStatus.NEEDS_PLAYER_INPUT)
        kind = body.get("kind")
        if kind == "START":
            return self._start(request)
        if kind == "RESET":
            return self._reset(request)
        if kind not in ("ACTION", "VIEW_LOG"):
            return safe_failure(request, ErrorCode.UNKNOWN_CAPABILITY, status=ResultStatus.BLOCKED)
        # Keep lookup and dispatch under the same session-map lock used by
        # RESET. A stale ACTION must never mutate a replaced encounter after
        # checking its previous encounter id.
        with self._lock:
            current = self._sessions.get(request.session_id)
            if current is None or body.get("encounter_id") != current.encounter_id:
                return safe_failure(request, ErrorCode.UNAUTHORISED, status=ResultStatus.BLOCKED)
            with current.lock:
                if kind == "VIEW_LOG":
                    return self._result(request, current, body, message="Combat journal retrieved.", read_only=True)
                return self._action(request, current, body)

    def public_fixture_options(self) -> tuple[tuple[str, str, str], ...]:
        """Only explicitly configured test IDs and safe labels; no source data."""
        return tuple((f.fixture_id, f.label, f.status) for f in self._battle_fixtures.values())

    def _eligible(self, fixture_id: str) -> bool:
        return fixture_id == APPROVED_TEST_FIXTURE_ID or fixture_id in self._battle_fixtures

    def _fixture_status(self, fixture_id: str) -> str:
        selected = self._battle_fixtures.get(fixture_id)
        return selected.status if selected is not None else "TEST_ONLY"

    def _fixture_label(self, fixture_id: str) -> str:
        if fixture_id in self._battle_fixtures:
            return self._battle_fixtures[fixture_id].label
        return ("TEST_ONLY: preloaded source-pinned synthetic combat"
                if self._prototype_encounter is not None
                else "Owner-approved synthetic 3 vs 3")

    def _fresh_encounter(self, session_id: str,
                         fixture_id: str = APPROVED_TEST_FIXTURE_ID) -> _ActiveEncounter:
        """Create a fresh isolated engine from a trusted immutable test snapshot."""
        if not self._eligible(fixture_id):
            raise ValueError("Unavailable combat test fixture")
        selected = self._battle_fixtures.get(fixture_id)
        if selected is not None:
            definition, dice, profile = selected.definition, selected.dice, selected.profile
        else:
            fixture = canonical_three_vs_three()
            if fixture.fixture_id != fixture_id or fixture.rules_verified:
                raise ValueError("Fixture eligibility contract mismatch")
            definition = self._prototype_encounter if self._prototype_encounter is not None else fixture.encounter
            dice = canonical_dice_kit(definition)
            profile = self._rule_profile_factory()
        encounter_id = f"enc-{uuid4().hex}"
        definition = replace(definition, encounter_id=encounter_id)
        if not isinstance(profile, RuleProfile):
            raise ValueError("The configured combat rules profile is unavailable")
        surprise = SurpriseResult(
            SurpriseKind.NONE, encounter_id, "ENCOUNTER_AGENT",
            ("reviewed-b1-test-surprise-none" if self._fixture_status(fixture_id) == "READY"
             else "approved-synthetic-surprise-none"), profile.profile_id,
        )
        resolver = self._fixture_resolvers.get(fixture_id, self._modifier_resolver)
        runtime = (self._condition_runtime_factory(definition,self._policy)
                   if self._condition_runtime_factory is not None else None)
        intentions, scene = (self._missile_context_factory(definition, fixture_id)
                             if profile.missile_enabled and self._missile_context_factory else (None, None))
        engine = CombatEngine(
            definition, surprise=surprise,
            round_intentions=intentions, missile_scene=scene,
            roller=DiceRoller(self._source_factory()), dice=dice,
            profile=profile, session_id=session_id, condition_runtime=runtime,
            modifier_required=resolver is not None,
            provider=PrototypeReferenceProvider(
                selected.hit_chart if selected is not None and selected.hit_chart is not None
                else self._hit_chart),
        )
        return _ActiveEncounter(engine, encounter_id, RLock(), set(), fixture_id, resolver)

    def _start(self, request: InternalRequest) -> InternalResult:
        body = request.payload["combat"]
        if body.get("encounter_id") is not None:
            return safe_failure(request, ErrorCode.INVALID_INPUT, status=ResultStatus.BLOCKED)
        fixture_id = body.get("fixture_id") or APPROVED_TEST_FIXTURE_ID
        # Validate BEFORE touching the session map, dice or current battle.
        if not isinstance(fixture_id, str) or not self._eligible(fixture_id):
            return safe_failure(request, ErrorCode.UNSUPPORTED_RULE, status=ResultStatus.BLOCKED)
        with self._lock:
            current = self._sessions.get(request.session_id)
            if current is not None and current.fixture_id != fixture_id:
                return safe_failure(request, ErrorCode.UNSUPPORTED_RULE, status=ResultStatus.BLOCKED)
            if current is None:
                try:
                    current = self._fresh_encounter(request.session_id, fixture_id)
                except Exception:
                    return safe_failure(request, ErrorCode.INTERNAL_ERROR)
                self._sessions[request.session_id] = current
            with current.lock:
                self._advance(current)
                return self._result(
                    request, current, body,
                    message=(f"{self._fixture_status(fixture_id)}: {self._fixture_label(fixture_id)} begins."
                             if fixture_id in self._battle_fixtures
                             else "TEST_ONLY: preloaded, source-pinned combat encounter begins."
                             if self._prototype_encounter is not None
                             else "Combat begins."),
                )

    def _reset(self, request: InternalRequest) -> InternalResult:
        """Replace only the named active encounter; never reset another session.

        An old encounter id cannot reset an unrelated/newer encounter. The
        old action ledger, HP, journal and RNG do not carry over. A decision
        token's text can recur at the same round/version/actor after reset;
        the required encounter ID scopes it, and stale IDs are rejected.
        START remains idempotent, while RESET explicitly creates a new fight.
        """
        body = request.payload["combat"]
        fixture_id = body.get("fixture_id")
        # Never allow an arbitrary B1 source ID to reset the running fixture.
        if fixture_id is not None and (not isinstance(fixture_id, str) or not self._eligible(fixture_id)):
            return safe_failure(request, ErrorCode.UNSUPPORTED_RULE, status=ResultStatus.BLOCKED)
        with self._lock:
            current = self._sessions.get(request.session_id)
            if (current is None or not isinstance(body.get("encounter_id"), str)
                    or body["encounter_id"] != current.encounter_id):
                return safe_failure(request, ErrorCode.UNAUTHORISED, status=ResultStatus.BLOCKED)
            with current.lock:
                if current.engine.condition_runtime is not None:
                    # A campaign clock/ledger cannot be discarded by browser RESET.
                    return safe_failure(request, ErrorCode.UNSUPPORTED_RULE, status=ResultStatus.BLOCKED)
                try:
                    fresh = self._fresh_encounter(request.session_id, fixture_id or current.fixture_id)
                except Exception:
                    return safe_failure(request, ErrorCode.INTERNAL_ERROR)
                self._sessions[request.session_id] = fresh
                with fresh.lock:
                    self._advance(fresh)
                    return self._result(
                        request, fresh, body,
                        message=(f"Combat reset: {self._fixture_label(fresh.fixture_id)}."
                                 if fresh.fixture_id in self._battle_fixtures
                                 else "TEST_ONLY: preloaded source-pinned encounter reset."
                                 if self._prototype_encounter is not None
                                 else "Combat reset. A fresh encounter begins."),
                    )

    def _conversation_route(self, request, current, body, pending, player_text):
        """Call the DM only under validated session lock, before any action."""
        engine = current.engine
        if self._conversation_agent is None:
            return None  # Explicit offline/action-only fixture mode.
        if request.caller != "DM":
            return self._result(request, current, body,
                error_code=ErrorCode.UNAUTHORISED, status=ResultStatus.BLOCKED, read_only=True)
        history = tuple(current.conversation) if current.conversation_token == pending.token else ()
        facts = facts_for(engine.player_query_actors(),
            party_side=engine.definition.party.side.side_id, pending_actor=pending.actor_id,
            allowed_targets=pending.allowed_targets, round_index=pending.round_index)
        try:
            decision = self._conversation_agent.interpret(text=player_text, facts=facts,
                history=history, trace_id=request.correlation_id)
            if not isinstance(decision, ConversationDecision) or decision.route not in (
                    "ACTION", "INFORMATION", "UNKNOWN", "UNSUPPORTED", "CLARIFY"):
                raise ValueError("Invalid trusted semantic decision")
        except Exception:
            # A failed interpretation never falls through into combat.
            return self._result(request, current, body,
                message="I couldn't interpret that reliably. Please try again; no action was taken.",
                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
        if decision.route == "ACTION":
            return None
        # Session-local conversational context is NOT game state, not a
        # journal event, and never used as authority for current facts.
        current.conversation_token = pending.token
        current.conversation = [*history, {"utterance": player_text[:4000],
                                            "answer": decision.answer}][-4:]
        return self._result(request, current, body, message=decision.answer,
                            status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)

    def _action(self, request: InternalRequest, current: _ActiveEncounter,
                body: Mapping[str, Any]) -> InternalResult:
        engine = current.engine
        if engine.status() is CombatStatus.NEEDS_RULING:
            return self._result(
                request,current,body,status=ResultStatus.NEEDS_RULING,
                error_code=(ErrorCode.UNSUPPORTED_RULE
                             if engine._blocked_reason == "Verified condition/clock integration needs investigation"
                             else ErrorCode.DEPENDENCY_UNAVAILABLE),read_only=True)
        pending = engine._pending  # No implicit advancement before DM semantic routing.
        if engine.status() is CombatStatus.NEEDS_RULING:
            return self._result(request,current,body,error_code=ErrorCode.UNSUPPORTED_RULE,
                                status=ResultStatus.NEEDS_RULING,read_only=True)
        if engine.outcome is not None:
            return self._result(
                request, current, body, message="This encounter has already ended.",
                error_code=ErrorCode.UNSUPPORTED_RULE, status=ResultStatus.BLOCKED,
                read_only=True,
            )
        if not isinstance(body.get("client_action_id"), str) or _IDENT.fullmatch(body["client_action_id"]) is None:
            return self._result(request, current, body, error_code=ErrorCode.INVALID_INPUT,
                                status=ResultStatus.BLOCKED, read_only=True)
        action_id = body["client_action_id"]
        if action_id in current.seen_actions:
            return self._result(request, current, body, error_code=ErrorCode.STATE_VERSION_CONFLICT,
                                status=ResultStatus.BLOCKED, read_only=True)
        if (pending is None or pending.status is not CombatStatus.NEEDS_PLAYER_INPUT
                or body.get("decision_token") != pending.token
                or body.get("expected_encounter_version") != engine.version
                or body.get("actor_id") != pending.actor_id):
            return self._result(request, current, body, error_code=ErrorCode.STATE_VERSION_CONFLICT,
                                status=ResultStatus.BLOCKED, read_only=True)
        player_text = request.payload.get("message")
        if not isinstance(player_text, str) or not player_text.strip():
            return self._result(request, current, body, error_code=ErrorCode.INVALID_INPUT,
                                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
        visible_foes = {
            actor["actor_id"]: actor for actor in engine.player_view()["actors"]
            if actor["side_id"] != engine.definition.party.side.side_id
        }
        visible_labels = {ident: actor["name"] for ident, actor in visible_foes.items()}
        # UI promises exact target names/numbers and HOLD. Resolve those
        # deterministically for ALL modes, including LIVE_LLM: model output
        # may not reliably parse a bare "1" and must not redirect an invalid
        # or already-defeated numbered target to some other living creature.
        exact = _exact_human_combat_choice(player_text, pending.allowed_targets, visible_labels)
        if exact is not None:
            action, target = exact
        else:
            # Exact UI selections (including unavailable choices) never depend
            # on the DM provider. Only free-form utterances reach semantics.
            conversational = self._conversation_route(request, current, body, pending, player_text)
            if conversational is not None:
                return conversational
            try:
                if callable(getattr(self._policy, "propose_scoped", None)):
                    # Only trusted public Engine projection enters the specialist;
                    # request payload cannot amend HP, targets or legal moves.
                    safe_events, _ = self._public_events(engine, 0)
                    action, target = self._policy.propose_scoped(
                        player_text=player_text, actor_id=pending.actor_id,
                        allowed_targets=pending.allowed_targets,
                        trusted_context={
                            "round": pending.round_index,
                            "state_version": pending.version,
                            "actor_id": pending.actor_id,
                            "visible_state": engine.player_view(),
                            "recent_verified_events": [e["text"] for e in safe_events[-12:]],
                            "rules_profile_ref": engine.profile.profile_id,
                            "spatial_graph": "NOT_INJECTED_FIRST_SLICE",
                        },
                        trace_id=request.correlation_id,
                    )
                else:
                    action, target = self._policy.propose(
                        player_text=player_text, actor_id=pending.actor_id,
                        allowed_targets=pending.allowed_targets,
                    )
            except Exception:
                return self._result(request, current, body, error_code=ErrorCode.DEPENDENCY_UNAVAILABLE,
                                    status=ResultStatus.ERROR, read_only=True)
        if action == "ATTACK_MELEE" and engine.declared_action(pending.actor_id) == "ATTACK_MISSILE":
            # The existing specialist proposes target selections as ATTACK_MELEE;
            # execution remains bound to the pre-initiative missile intention.
            action = "ATTACK_MISSILE"
        if action == "UNSUPPORTED_RULE":
            return self._result(request, current, body, error_code=ErrorCode.UNSUPPORTED_RULE,
                                status=ResultStatus.NEEDS_RULING, read_only=True)
        if action not in ("HOLD", "ATTACK_MELEE", "ATTACK_MISSILE"):
            return self._result(request, current, body, error_code=ErrorCode.INVALID_INPUT,
                                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
        # The model/parser is NOT trusted for legality. The deterministic
        # controller re-verifies actor, token, version, target and all rules.
        command = CombatCommand(
            action_id, engine.session_id, pending.actor_id,
            pending.version, pending.token, action, target,
            original_player_text=player_text, correlation_id=request.correlation_id,
        )
        try:
            if command.kind == "ATTACK_MELEE" and current.modifier_resolver is not None:
                command = replace(command, modifier_decision=current.modifier_resolver.for_attack(command, engine))
            engine.submit(command)
        except (CombatError, ModifierError):
            return self._result(request, current, body, error_code=ErrorCode.UNSUPPORTED_RULE,
                                status=ResultStatus.NEEDS_RULING, read_only=True)
        except Exception:
            # Do not assert rollback if an uncertain source fails after a roll.
            return self._result(request, current, body, error_code=ErrorCode.INTERNAL_ERROR,
                                status=ResultStatus.ERROR, read_only=True)
        current.seen_actions.add(action_id)
        current.conversation_token = None
        current.conversation.clear()
        self._advance(current)
        return self._result(
            request, current, body,
            message=(f"Combat ended: {engine.outcome}." if engine.outcome
                     else "Combat action accepted."),
        )

    @staticmethod
    def _automatic_target(engine: CombatEngine, actor: Combatant, allowed_targets: tuple[str, ...]) -> str | None:
        """First engine-eligible target with a supported defender/attack reference.

        No source interpretation, dice or state changes. The engine still
        validates the entire chosen action, including its modifier decision.
        """
        roster = {member.encounter_actor_id: member for member in engine.definition.members}
        for ident in allowed_targets:
            defender = roster.get(ident)
            if defender is None or defender.side_id == actor.side_id:
                continue
            try:
                ac, _ = engine.provider.effective_ac(defender, engine.profile)
                engine.provider.attack_target(actor, ac)
            except UnsupportedRule:
                continue
            return ident
        return None

    def _advance(self, active: _ActiveEncounter) -> None:
        """Resolve scripted retainer/monsters until next human or terminal.

        Never execute source-unverified mechanics. Engine exceptions leave
        its own blocker/pending in place for a truthful NEEDS_RULING view.
        """
        engine = active.engine
        for number in range(_TURN_LIMIT):
            decision = engine.next_decision()
            if decision is None or decision.status is CombatStatus.NEEDS_PLAYER_INPUT:
                return
            if decision.status is not CombatStatus.NEEDS_AGENT_INPUT:
                return
            actor = next(a for a in engine.definition.members if a.encounter_actor_id == decision.actor_id)
            # One deterministic intention policy for either side and every
            # fixture. Engine eligibility is authoritative; skip unsupported
            # defender references without fabricating AC or consuming dice.
            if actor.controller is Controller.HUMAN:
                return
            target = self._automatic_target(engine, actor, decision.allowed_targets)
            kind = engine.declared_action(decision.actor_id) or ("ATTACK_MELEE" if target is not None else "HOLD")
            if kind == "HOLD":
                target = None
            try:
                command = CombatCommand(
                    f"auto-{active.encounter_id}-{number}-{uuid4().hex[:12]}",
                    engine.session_id, decision.actor_id, decision.version,
                    decision.token, kind, target)
                if kind == "ATTACK_MELEE" and active.modifier_resolver is not None:
                    command = replace(command, modifier_decision=active.modifier_resolver.for_attack(command, engine))
                engine.submit(command)
            except (CombatError, ModifierError):
                # Do not silently substitute a HOLD after a failed ATTACK;
                # pending survives, and public status indicates required ruling.
                return
        # No infinite autonomous loop; engine remains at a real decision.
        return

    @staticmethod
    def _public_events(engine: CombatEngine, after: int) -> tuple[list[dict[str, Any]], int]:
        """Project internal journal only through a strict event/field allowlist.

        No monster AC/HP, hidden identity, intent prompts, source secrets,
        private event details or raw unrestricted serialisation.
        """
        events = engine.journal()
        player_ids = {
            a.encounter_actor_id: a.display_name
            for a in engine.definition.party.members
        }
        # The engine's player view is the only source of *visible* creature
        # names. Never announce unseen monster identities or exact foe HP.
        visible_foes = {
            a["actor_id"]: a["name"] for a in engine.player_view()["actors"]
            if a["side_id"] != engine.definition.party.side.side_id
        }
        allowed = []
        # Tied initiative commits one aggregate HP result for *all* attacks.
        # That result is repeated on each MELEE_RESOLVED event, including
        # misses. Gather casualties until the commit event, then announce
        # them once at that boundary: never credit a miss with a defeat.
        simultaneous_falls: set[str] = set()
        for e in events:
            d = e.details
            if e.kind in ("MELEE_RESOLVED", "MISSILE_RESOLVED") and d.get("simultaneous") is True:
                target_id = d.get("target_id")
                if (d.get("hit") is True and type(d.get("damage")) is int
                        and d["damage"] > 0 and d.get("hp_before", 0) > 0
                        and d.get("hp_after") == 0
                        and (target_id in player_ids or target_id in visible_foes)):
                    simultaneous_falls.add(target_id)
            committed_falls: list[str] = []
            if e.kind == "SIMULTANEOUS_EXCHANGE_COMMITTED":
                committed_falls = [
                    player_ids.get(target, visible_foes.get(target, target))
                    for target in sorted(simultaneous_falls)
                ]
                simultaneous_falls.clear()
            if e.seq <= after:
                continue
            text = e.public_message
            roll = None
            cue = None
            if e.kind == "SIDE_INITIATIVE":
                cue = "INITIATIVE"
                sides = engine.definition.sides
                faces = e.details.get("faces_by_side")
                if (isinstance(faces, Mapping) and len(sides) == 2
                        and all(type(faces.get(side.side_id)) is int for side in sides)):
                    left, right = sides
                    left_face, right_face = faces[left.side_id], faces[right.side_id]
                    def public_side_name(side):
                        if side.side_id == engine.definition.party.side.side_id:
                            return "Party"
                        # Derive a display-only group label from the public
                        # numbered names, never a species constant or hidden
                        # side metadata. Fall back for mixed/unknown rosters.
                        if all(actor.publicly_visible for actor in side.members):
                            names = [re.fullmatch(r"(.+?)\s+[0-9]+", actor.display_name)
                                     for actor in side.members]
                            if all(names):
                                stems = {match.group(1) for match in names if match is not None}
                                if len(stems) == 1:
                                    return next(iter(stems)) + "s"
                        return "Opponents"

                    left_name, right_name = public_side_name(left), public_side_name(right)
                    verdict = (
                        "Initiative tied — both sides act simultaneously"
                        if left_face == right_face
                        else (
                            f"{left_name if left_face > right_face else right_name} "
                            f"{'wins' if left_face > right_face else 'win'} initiative and "
                            f"{'acts' if left_face > right_face else 'act'} first"
                        )
                    )
                    text = (f"Round {e.round_index} initiative: "
                            f"{left_name} {left_face}, {right_name} {right_face} — {verdict}")
            elif e.kind in ("ROUND_STARTED", "ROUND_COMPLETED"):
                cue = "ROUND"
            elif e.kind == "ACTION_HELD":
                cue = "HOLD"
            elif e.kind in ("MORALE_CHECK", "MORALE_AUTO_STEADFAST") and text is not None:
                # Only the engine's visibility-checked public outcome; never
                # expose morale score, raw dice, private trigger/HP or source.
                cue = "MORALE"
            elif e.kind == "ENCOUNTER_TERMINAL":
                cue = (
                    "VICTORY" if e.details.get("outcome") == "PARTY_VICTORY"
                    else "DEFEAT" if e.details.get("outcome") == "PARTY_DEFEAT"
                    else "END"
                )
            elif e.kind == "SIMULTANEOUS_EXCHANGE_COMMITTED" and committed_falls:
                victims = ", ".join(committed_falls)
                verb = "falls" if len(committed_falls) == 1 else "fall"
                text = f"Simultaneous exchange resolves. {victims} {verb}"
                cue = "FALL"
            if e.kind == "PHASE_CHECKPOINT":
                label = e.details.get("status")
                if label in ("SCENARIO_RULE_DISABLED", "STATIONARY_SCENARIO", "NOT_DUE",
                             "BLOCKED_UNIMPLEMENTED", "READY_MELEE", "READY_MISSILE"):
                    text = ("Morale checks resolve when triggered"
                            if label == "NOT_DUE" and e.phase == "MONSTER_NPC_MORALE"
                            else f"{e.phase}: {label}")
            elif e.kind == "INTENT_REQUIRED":
                # Do not reveal hidden NPC plans as the log grows.
                if e.details.get("controller") == Controller.HUMAN.value:
                    text = f"{player_ids.get(e.actor_id, e.actor_id)} awaits a decision"
            elif e.kind in ("MELEE_RESOLVED", "MISSILE_RESOLVED") and text is not None:
                d = e.details
                raw_attack, raw_damage = d.get("hit_roll"), d.get("damage_roll")
                # Own party casualties are player-observable, including when
                # enemy initiative incapacitates the retainer before his turn.
                # Never display a creature's exact HP in this projection.
                target_id = d.get("target_id")
                cue = "HIT" if d.get("hit") is True else "MISS"
                # Ordinary attack: an actual landed hit can defeat its target.
                # Tied initiative: hp_before/after reflect the *aggregate*
                # damage from the whole exchange, even for missed attacks.
                # Those falls are reported on SIMULTANEOUS_EXCHANGE_COMMITTED.
                if (d.get("simultaneous") is not True
                        and d.get("hit") is True and d.get("damage", 0) > 0
                        and d.get("hp_after") == 0
                        and d.get("hp_before", 0) > 0):
                    if target_id in player_ids:
                        text += f". {player_ids[target_id]} falls"
                        cue = "FALL"
                    elif target_id in visible_foes:
                        # Out of the fight is NOT a death vs unconscious ruling.
                        text += f". {visible_foes[target_id]} falls"
                        cue = "FALL"
                # Publish the signed total of all applied contributions, not
                # only deterministic Strength. The journal remains authoritative;
                # this does not run rules, consume dice or expose source text.
                interpreted = d.get("modifier_interpretation") or {}
                hit_modifier = d["hit_modifier"]["amount"] + interpreted.get("special_hit", 0)
                damage_modifier = (d["damage_modifier"]["amount"]
                                   + interpreted.get("special_damage", 0)
                                   if raw_damage else None)
                roll = {
                    "attack_face": raw_attack["face"] if raw_attack else None,
                    "attack_die_id": raw_attack["die_id"] if raw_attack else None,
                    "attack_modifier": hit_modifier if raw_attack else None,
                    "attack_total": d.get("modified_hit"),
                    "damage_face": raw_damage["face"] if raw_damage else None,
                    "damage_die_id": raw_damage["die_id"] if raw_damage else None,
                    "damage_modifier": damage_modifier,
                    "damage_total": d.get("damage"),
                    "damage_floor_applied": (raw_damage is not None
                                             and raw_damage["face"] + damage_modifier < 0
                                             and d.get("damage") == 0),
                    "hit": d.get("hit"),
                }
            if text:
                item = {
                    "seq": e.seq, "round": e.round_index, "phase": e.phase,
                    "kind": e.kind, "text": text,
                }
                if roll is not None:
                    item["roll"] = roll
                if cue is not None:
                    item["cue"] = cue
                allowed.append(item)
        return allowed, events[-1].seq if events else 0

    def _result(self, request: InternalRequest, active: _ActiveEncounter,
                body: Mapping[str, Any], *, message: str = "",
                error_code: ErrorCode | None = None, status: ResultStatus | None = None,
                read_only: bool = False) -> InternalResult:
        engine = active.engine
        snap = engine.snapshot()
        pending = engine._pending
        exhausted_attempts = snap["modifier_pause_attempts"]
        modifier_paused = (engine.status() is CombatStatus.NEEDS_RULING
                           and exhausted_attempts is not None)
        phase = ("PAUSED_FOR_INVESTIGATION" if modifier_paused else
                 engine._active_phase.value if pending else "TERMINAL" if engine.outcome else snap["status"])
        cursor = body.get("log_since_sequence", 0)
        if type(cursor) is not int or cursor < 0:
            cursor = 0
        if body.get("kind") == "VIEW_LOG":
            cursor = 0 if body.get("log_since_sequence") is None else cursor
        public_log, last_seq = self._public_events(engine, cursor)
        party = [
            {"actor_id": a["actor_id"], "name": a["name"], "hp_current": a["hp_current"],
             "hp_max": a["hp_max"]}
            for a in engine.player_view()["actors"]
            if a["side_id"] == engine.definition.party.side.side_id
        ]
        if engine.condition_runtime is not None:
            for a in party:
                a["conditions"] = list(engine.condition_runtime.player_safe_codes(a["actor_id"]))
        humans = {a.encounter_actor_id for a in engine.definition.party.members
                  if a.controller is Controller.HUMAN}
        next_prompt = None
        if (pending is not None and pending.actor_id in humans and not engine.outcome
                and engine.status() is not CombatStatus.NEEDS_RULING):
            visible = {a["actor_id"]: a["name"] for a in engine.player_view()["actors"]}
            target_labels = [visible[t] for t in pending.allowed_targets if t in visible]
            attack_label = "missile" if engine.declared_action(pending.actor_id) == "ATTACK_MISSILE" else "melee"
            next_prompt = {
                "actor_id": pending.actor_id, "prompt": (
                    f"{visible.get(pending.actor_id, pending.actor_id)}: "
                    f"choose a {attack_label} attack target ({', '.join(target_labels)}) " +
                    ("by name or number." if attack_label == "missile" else "by name or number, or say HOLD.")
                ),
                "decision_token": pending.token,
                "allowed_targets": list(pending.allowed_targets),
            }
        if status is None:
            status = (
                ResultStatus.NEEDS_RULING if engine.status() is CombatStatus.NEEDS_RULING
                else ResultStatus.COMPLETED if engine.outcome
                else ResultStatus.NEEDS_PLAYER_INPUT if next_prompt
                else ResultStatus.NEEDS_RULING
            )
        view = {
            "encounter_id": active.encounter_id,
            "fixture_id": active.fixture_id,
            "fixture_label": self._fixture_label(active.fixture_id),
            "fixture_status": self._fixture_status(active.fixture_id),
            "intent_mode": self._intent_mode,
            "state_version": snap["version"],
            "current_round": snap["round_index"],
            "phase_label": phase,
            "terminal": bool(engine.outcome),
            "outcome": engine.outcome,
            "awaiting_player": next_prompt is not None,
            "next_decision": next_prompt,
            "new_log_entries": public_log,
            "log_next_cursor": last_seq,
            "party_status": party,  # Owner-visible HP during the encounter.
            "surviving_party_summary": party if engine.outcome else None,
            "deferred_labels": ["Magic not resolved" if engine._missile_scene else "Missile and magic not resolved",
                                "Movement limited to stationary scenario",
                                *([] if engine.profile.morale_enabled else
                                  ["Morale deliberately disabled in scenario"])],
        }
        if error_code is None and status is ResultStatus.NEEDS_RULING:
            error_code = ErrorCode.UNSUPPORTED_RULE
        if modifier_paused:
            summary = (
                f"Combat PAUSED: the modifier LLM failed {exhausted_attempts} "
                f"{'attempt' if exhausted_attempts == 1 else 'attempts'}. "
                "No attack was resolved. Inspect the private diagnostic "
                "warnings before a human authorises further play.")
            status = ResultStatus.NEEDS_RULING
            error_code = ErrorCode.DEPENDENCY_UNAVAILABLE
        elif status is ResultStatus.ERROR:
            summary = "Combat result is uncertain; inspect the current log before any retry."
        elif error_code is ErrorCode.INVALID_INPUT:
            allowed = pending.allowed_targets if pending else ()
            visible = {
                a["actor_id"]: a for a in engine.player_view()["actors"]
                if a["side_id"] != engine.definition.party.side.side_id
            }
            requested = str(request.payload.get("message", "")).strip().casefold()
            explicit = re.fullmatch(r"attack\s+(.+)", requested)
            if explicit:
                requested = explicit.group(1).removeprefix("the ").strip()
            matches = _matching_targets(requested, tuple(visible),
                                        {ident: a["name"] for ident, a in visible.items()})
            target_id = matches[0] if len(matches) == 1 else None
            if target_id in visible and visible[target_id].get("withdrawn"):
                summary = f"{visible[target_id]['name']} has withdrawn and cannot be targeted."
            elif target_id in visible and visible[target_id]["defeated"]:
                summary = f"{visible[target_id]['name']} is already down and cannot be targeted."
            else:
                summary = "I couldn't identify a single legal target."
            choices = [visible[t]["name"] for t in allowed if t in visible]
            if choices:
                summary += f" Choose from {', '.join(choices)} by name or number, or HOLD."
            else:
                summary += " Say HOLD or ask for clarification."
        elif error_code is ErrorCode.STATE_VERSION_CONFLICT:
            summary = "That combat decision is no longer current; inspect the combat log."
        elif error_code is ErrorCode.UNSUPPORTED_RULE and status is ResultStatus.NEEDS_RULING:
            if engine.condition_runtime is not None and engine._blocked_reason == "Verified condition/clock integration needs investigation":
                summary = "Combat paused for condition or timekeeping investigation. Committed combat results remain in the log."
            else:
                summary = "That action needs a rules ruling; I cannot resolve it as written."
        elif status is ResultStatus.BLOCKED:
            summary = message or "That action is blocked."
        elif read_only:
            summary = message or "Combat journal retrieved."
        else:
            # A DM must report VERIFIED in-world events, not 'action accepted'.
            # Raw dice and phases remain in the separate complete audit log.
            lines = []
            terminal_in_log = any(
                event["kind"] == "ENCOUNTER_TERMINAL" for event in public_log
            )
            if message and message != "Combat action accepted." and not (
                terminal_in_log and message.startswith("Combat ended:")
            ):
                lines.append(message)
            notable = [
                event for event in public_log
                if event["kind"] in (
                    "ROUND_STARTED", "SIDE_INITIATIVE", "MELEE_RESOLVED",
                    "ACTION_HELD", "ROUND_COMPLETED", "ENCOUNTER_TERMINAL",
                    "SIMULTANEOUS_EXCHANGE_COMMITTED", "CONDITION_TRANSITION_COMMITTED",
                    "CONDITION_EXPIRED_PUBLIC",
                )
            ]
            if notable:
                # Each verified event gets a real newline; the browser
                # preserves it with white-space: pre-wrap. Blank line before
                # a new round makes transitions easy to scan.
                lines.append("\n".join(
                    ("\n" if event["kind"] == "ROUND_STARTED" else "")
                    + f"{_COMBAT_CUE_EMOJI.get(event.get('cue'), '')} {event['text'].rstrip('.')}.".strip()
                    for event in notable
                ))
            if engine.outcome and not any(engine.outcome in line for line in lines):
                badge = _COMBAT_CUE_EMOJI["VICTORY"] if engine.outcome == "PARTY_VICTORY" else _COMBAT_CUE_EMOJI["DEFEAT"]
                lines.append(f"{badge} Combat ended: {engine.outcome}.")
            if not lines and not next_prompt:
                lines.append("The combat controller requires a ruling.")
            summary = "\n\n".join(lines)
        if next_prompt and (status is ResultStatus.NEEDS_PLAYER_INPUT
                            or (error_code is not None and status is not ResultStatus.ERROR)):
            summary = (summary + "\n\n" if summary else "") + next_prompt["prompt"]
        if not read_only and status in (ResultStatus.NEEDS_PLAYER_INPUT, ResultStatus.COMPLETED):
            if getattr(self._policy, "narrate_on_round_complete", False):
                # SPECIALIST path: one narrative after a mechanically complete
                # round, never one call per human attack or read-only VIEW_LOG.
                all_public, _ = self._public_events(engine, 0)
                boundaries = [e for e in all_public if e["seq"] > active.last_narrated_seq
                              and e["kind"] in ("ROUND_COMPLETED", "ENCOUNTER_TERMINAL")]
                if boundaries:
                    boundary = boundaries[-1]
                    # Deduplicate terminal event if a normal round-close already
                    # generated a narrative for this round.
                    active.last_narrated_seq = boundary["seq"]
                    narratable = tuple(e["text"] for e in all_public
                                       if e["round"] == boundary["round"]
                                       and e["seq"] <= boundary["seq"]
                                       and e["kind"] in (
                                           "ROUND_STARTED", "SIDE_INITIATIVE",
                                           "MELEE_RESOLVED", "ACTION_HELD",
                                           "SIMULTANEOUS_EXCHANGE_COMMITTED",
                                           "ENCOUNTER_TERMINAL", "CONDITION_TRANSITION_COMMITTED",
                                            "CONDITION_EXPIRED_PUBLIC",
                                       ))
                else:
                    narratable = ()
            else:
                # Existing DES-025.2 policy retains old per-action behaviour.
                narratable = tuple(e["text"] for e in public_log[-3:])
            if narratable:
                try:
                    flavour = self._policy.narrate(verified_events=narratable)
                except Exception:
                    flavour = None
                if isinstance(flavour, str) and flavour.strip():
                    summary += " Narrative (non-authoritative): " + flavour.strip()[:500]
        return make_result(
            request, status, safe_summary=summary, error_code=error_code,
            data={"combat_view": view},
        )
