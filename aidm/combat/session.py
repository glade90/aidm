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
from time import perf_counter
import hashlib
import logging

_TIMING_LOG=logging.getLogger(__name__)
from aidm.provider_audit import audit_turn, audit_round
from aidm.turn_trace import traced, trace_positions

from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from threading import RLock
from typing import Any, Protocol
from uuid import uuid4
import re

from aidm.battle_registry import BattleFixture
from aidm.character_identity import public_identity
from aidm.geometry import SpatialError
from aidm.combat.party_plan import (PartyPlanAgent, PlanError, ProposalBudget, Order, MovementOrder, Proposal, ask_plan,
                                    required_ids, independent_plan, validate_order, options_for, order_dict,
                                    ground_intent_updates, ground_weapon_switch, ask_for_orders, _ordinary_order)
from aidm.dm.combat_queries import CombatConversationAgent, ConversationDecision, NpcOrderUpdate, WeaponSwitch, facts_for
from aidm.prompt_registry import fragment_for
from aidm.bookkeeper.exploration import Expedition, ExplorationStandIn
from aidm.bookkeeper.light_tools import LightToolbox, ToolRole
from aidm.bookkeeper.service import Bookkeeper, CombatLighting
from aidm.bookkeeper.effects import EffectDesk
from aidm.combat.calculation import lines as calculation_lines
from aidm.combat.casting import CastingHost, PreparationRefused
from aidm.combat.initiative import MAGIC_ACTIONS
from aidm.combat.spell_rules import SpellUnavailable
from aidm.combat.condition_runtime import CombatClockRuntime, CombatConditionRuntime
from aidm.timekeeping.clock import GameClock, ClockEventAuthority, MENTZER_BASIC_1983
from aidm.combat.hit_chart import MonsterHitChart, synthetic_hit_chart
from aidm.combat.rules_reference import PrototypeReferenceProvider, UnsupportedRule
from aidm.combat.dice import DiceRoller, RollSource, SystemRandomSource
from aidm.combat.modifiers import ModifierContext, ModifierPolicy, ModifierError, ModifierProviderUnavailable, ModifierRulingRequired
from braider import ModelTransportUnavailable
from aidm.combat.modifier_agent import CombatAgentModifierResolver
from aidm.combat.engine import (
    CombatCommand, CombatEngine, CombatError, CombatStatus, WeaponSwitchRefusal,
    SurpriseKind, SurpriseResult, canonical_dice_kit,
)
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.rules_reference import FLAIL_RULE, RuleProfile
from aidm.combat.state import Combatant, Controller, EncounterDefinition, Origin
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
# DES-001.4.2: what a spell and an active effect do, as far as the engine wrote a line for the players.
_MAGIC_EVENTS = ("SPELL_CAST", "SPELL_RELEASED", "SPELL_RESOLVED", "SPELL_NO_VISIBLE_EFFECT", "SPELL_SPOILED", "SPELL_NOT_CAST",
                 "EFFECT_APPLIED", "EFFECT_ENDED", "EFFECT_EXPIRED", "EFFECT_PASSAGE_SUSPENDED", "ACTION_PREVENTED_BY_EFFECT")
# Display-only cues are derived from verified engine events. In particular,
# FALL means incapacitated/out of the fight, not confirmed dead.
_COMBAT_CUE_EMOJI = {
    "HIT": "⚔️", "MISS": "💨", "FALL": "💀", "HOLD": "✋", "MAGIC": "✨",
    "ROUND": "🔄", "INITIATIVE": "🎲",
    "VICTORY": "🏆", "DEFEAT": "💔", "END": "🏁",
}


_REPLACEMENT_FORFEIT = re.compile(
    r"(?:i\s+)?(?:forfeit|skip|pass|hold|cancel|abandon)(?:\s+(?:the|this|my))?(?:\s+attack)?"
    r"|no\s+attack|do\s+nothing|(?:don'?t|do\s+not)\s+attack|none|nobody")
_REPLACEMENT_NEAREST = re.compile(
    r"(?:(?:attack|hit|strike|target|take)\s+)?(?:the\s+)?(?:nearest|closest)"
    r"(?:\s+(?:one|enemy|foe|opponent|target|creature|monster))?"
    r"|(?:whoever|whichever)(?:\s+one)?(?:\s+is)?\s+(?:nearest|closest)")
_REPLACEMENT_VERB = re.compile(
    r"(?:(?:i\s+)?(?:will\s+)?(?:attack|hit|strike|target|switch\s+to|go\s+for|choose|pick|take|fight|shoot)\s+)?"
    r"(?:the\s+)?(?P<name>.+?)(?:\s+instead)?")


def parse_replacement_reply(text, candidates, labels, others=()):
    """Deterministic reading of a player's replacement-target reply.

    Returns (choice, value): ("FORFEIT", None), ("NEAREST", None) or
    ("TARGET", target_id). Anything else is (None, reason) with reason one of
    EMPTY, AMBIGUOUS, UNRECOGNISED or NOT_ELIGIBLE:<id> (a visible opponent
    that is not an offered candidate). No model call: a looser phrasing is
    invalid and the SAME pending decision is asked again.
    """
    cleaned = re.sub(r"\b(?:please|thanks|thank you)\b", " ", str(text).casefold())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .!?,;:")
    if not cleaned:
        return None, "EMPTY"
    if _REPLACEMENT_FORFEIT.fullmatch(cleaned):
        return "FORFEIT", None
    if _REPLACEMENT_NEAREST.fullmatch(cleaned):
        return "NEAREST", None
    name = _REPLACEMENT_VERB.fullmatch(cleaned).group("name").strip()
    matches = _matching_targets(name, tuple(candidates), labels)
    if len(matches) == 1:
        return "TARGET", matches[0]
    if matches:
        return None, "AMBIGUOUS"
    elsewhere = _matching_targets(name, tuple(others), labels) if others else ()
    if len(elsewhere) == 1:
        return None, "NOT_ELIGIBLE:" + elsewhere[0]
    return None, "UNRECOGNISED"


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
    round_token: str | None = None
    round_token_index: int | None = None
    round_focus: str | None = None
    round_question: str | None = None
    round_questions_put: int = 0    # questions about the present matter that led to nothing yet: a new order starts afresh
    round_draft: tuple[Order, ...] = ()
    round_history: list[tuple[int, tuple[Order, ...]]] = field(default_factory=list)
    round_inputs: list[str] = field(default_factory=list)
    round_input_speakers: list[str | None] = field(default_factory=list)
    round_weapon_choices: dict[str, str] = field(default_factory=dict)
    # Plain attacks the player ordered this round that the rules refused at the time (actor -> target or None).
    round_refused_attacks: dict[str, str | None] = field(default_factory=dict)
    round_bundles: tuple = ()
    modifier_batch: object | None = None
    bookkeeper: Bookkeeper | None = None       # the session's light-state owner (None when lighting is not modelled)
    exploration: ExplorationStandIn | None = None   # trusted host that passes exploration time (UAT lab, tests)
    light_notice: tuple[str, str] | None = None   # (request id, what its light commands did): shown once with the result
    creature_notice: tuple[str, str] | None = None   # (request id, how a creature took a request): the same way
    modifier_initialization_blocked: bool = False
    modifier_reassessment_blocked: bool = False
    modifier_initialization_technical: bool = False
    modifier_initialization_ruling: bool = False
    provider_execution_blocked: bool = False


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
        effect_desk_factory: Callable[[EncounterDefinition, CombatConditionRuntime], EffectDesk] | None = None,
        conversation_agent=None,
        missile_context_factory: Callable | None = None,
        whole_party: bool = False,
        party_plan_agent=None,
        require_authoritative_rules: bool = False,
        movement_allowance_factory: Callable | None = None,
        fixture_target_immobile: Callable | None = None,
        lighting_lab: bool = False,
        casting_host: CastingHost | None = None,
        referee_journal: bool = False,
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
        if any(type(x) is not bool for x in (require_authoritative_rules, lighting_lab, referee_journal)):
            raise ValueError("Invalid reference authority gate")
        self._require_authoritative_rules = require_authoritative_rules
        self._referee_journal = referee_journal    # the operator's diagnostics (AIDM_HTML_TRACE, never in production)
        self._lighting_lab = lighting_lab          # the host's AIDM_LIGHTING_LAB opt-in (never allowed in production)
        if require_authoritative_rules and (not battle_fixtures or any(f.rules_snapshot is None for f in battle_fixtures)):
            raise ValueError("Authoritative rules snapshots required for all admitted fixtures")
        if require_authoritative_rules and any(f.movement_snapshot is None or f.profile.stationary_fixture
                                               for f in battle_fixtures):
            # DES-018.7.4: playable combat has one mode. No setting may admit a battle without reviewed movement.
            raise ValueError("Reviewed movement required for all admitted fixtures")
        self._battle_fixtures = {f.fixture_id: f for f in battle_fixtures}
        if len(self._battle_fixtures) != len(battle_fixtures):
            raise ValueError("Duplicate battle fixture ID")
        if condition_runtime_factory is not None and not callable(condition_runtime_factory):
            raise ValueError("Condition runtime factory must be server-controlled")
        self._condition_runtime_factory = condition_runtime_factory
        if effect_desk_factory is not None and not callable(effect_desk_factory):
            raise ValueError("Effect desk factory must be server-controlled")
        # DES-006.3: off unless the host supplies it. It then serves every encounter, lit or unlit.
        self._effect_desk_factory = effect_desk_factory
        # DES-001.4.2: spells can be cast only in a battle that brings its casters, on a host that has the approved texts.
        if casting_host is not None and (not isinstance(casting_host, CastingHost) or effect_desk_factory is not None
                                         or not whole_party):
            raise ValueError("Casting must be server-controlled, for whole-party rounds, with its own effect desk")
        self._casting_host = casting_host
        if missile_context_factory is not None and not callable(missile_context_factory):
            raise ValueError("Missile context factory must be trusted")
        self._missile_context_factory = missile_context_factory
        # Explicit test-only movement authority may be attached to any
        # separately registered synthetic encounter, not just the legacy
        # prototype. Never mix this adapter with database-backed authority.
        self._synthetic_movement_ids = frozenset()
        if movement_allowance_factory is not None:
            from aidm.computed_geometry import PROVENANCE
            def synthetic_movement(definition):
                ground=definition.battleground
                return (ground.spatial_snapshot is not None
                    and ground.spatial_snapshot.provenance==PROVENANCE
                    and ground.computed_scene is not None
                    and ground.computed_scene.contact_melee
                    and ground.computed_scene.reviewed_scene_ref is None)
            if (not callable(movement_allowance_factory) or not whole_party or require_authoritative_rules
                    or (prototype_encounter is None and not battle_fixtures)
                    or (prototype_encounter is not None and bool(battle_fixtures))
                    or (prototype_encounter is not None and not synthetic_movement(prototype_encounter))
                    or any(f.status!="TEST_ONLY" or f.rules_snapshot is not None
                           or f.movement_snapshot is not None or f.profile.stationary_fixture
                           or not synthetic_movement(f.definition) for f in battle_fixtures)):
                raise ValueError("Movement is available only in an explicit synthetic prototype or test fixture")
            self._synthetic_movement_ids=frozenset(f.fixture_id for f in battle_fixtures) if battle_fixtures else frozenset((APPROVED_TEST_FIXTURE_ID,))
        self._movement_allowance_factory=movement_allowance_factory
        if fixture_target_immobile is not None and (movement_allowance_factory is None or not callable(fixture_target_immobile)):
            raise ValueError("Explicit synthetic target mobility required")
        self._fixture_target_immobile=fixture_target_immobile
        self._source_factory = roll_source_factory
        self._policy = intent_policy if intent_policy is not None else ScriptedIntentPolicy()
        self._conversation_agent = (conversation_agent if conversation_agent is not None
                                    else CombatConversationAgent.for_intent_policy(self._policy))
        if self._conversation_agent is not None and not callable(getattr(self._conversation_agent, "interpret", None)):
            raise ValueError("Trusted DM semantic interpreter required")
        if type(whole_party) is not bool:
            raise ValueError("Invalid whole-party mode")
        if any(f.movement_snapshot is not None for f in battle_fixtures) and not whole_party:
            raise ValueError("Reviewed movement requires the existing whole-party specialist")
        self._whole_party = whole_party
        self._party_agent = party_plan_agent if party_plan_agent is not None else (
            PartyPlanAgent.from_specialist(self._policy,collective_enabled=True) if whole_party else None)
        if whole_party and not callable(getattr(self._party_agent, "propose_plan", None)):
            raise ValueError("Whole-party mode requires the configured Combat specialist")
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
        started=perf_counter()
        try:
            with audit_turn(request.correlation_id, request.parent_request_id or request.request_id):
                return self._handle(request)
        finally:
            _TIMING_LOG.info("combat_turn_wall_ms=%.3f",(perf_counter()-started)*1000)

    @staticmethod
    def _geoviewer_scene(engine):
        """DES-018.2.2 battlefield facts; a presentation fault never fails combat.

        On failure the browser is told explicitly (status UNAVAILABLE) so it can
        never keep presenting a previous version as current.
        """
        try:
            from aidm.meta.geoviewer_view import GeoViewerView
            scene = engine.geoviewer_scene()
            GeoViewerView.model_validate(scene)  # Reject here, never fail the whole combat view.
            return scene
        except Exception:
            _TIMING_LOG.exception("geoviewer_scene_failed")
            from aidm.combat.geoviewer import CONTRACT
            return {"contract": CONTRACT, "status": "UNAVAILABLE", "reason": "SCENE_BUILD_FAILED",
                    "encounter_id": engine.definition.encounter_id, "state_version": engine._version}

    @staticmethod
    def _party_identity(engine, actor_id, *, human, available=True):
        """Authority is the current encounter's party membership and controller."""
        actor = next((a for a in engine.definition.party.members
                      if a.encounter_actor_id == actor_id), None)
        if actor is None:
            return None
        if human:
            if actor.origin is not Origin.CHARACTER or actor.controller is not Controller.HUMAN:
                return None
        elif actor.origin not in (Origin.CHARACTER, Origin.NPC) or actor.controller is Controller.HUMAN:
            return None
        if available:
            view = next((a for a in engine.player_view()["actors"] if a["actor_id"] == actor_id), None)
            if view is None or view["hp_current"] <= 0 or view.get("withdrawn") or engine._is_dead(actor_id):
                return None
        return {"actor_id": actor.encounter_actor_id, "name": actor.display_name}

    @classmethod
    def _speaker_options(cls, engine, *, human=True):
        return [identity for a in engine.definition.party.members
                if (identity := cls._party_identity(engine, a.encounter_actor_id, human=human)) is not None]

    @staticmethod
    def _lighting_facts(engine, scoped, public_names, weapons=()):
        """Player-safe facts a model needs to PROPOSE light handling for the characters this player directs.

        Own-side knowledge only (DES-018.2.3): the party's lights, its hands and the legal light actions right now.
        A foe the party cannot see is never named and a foreign light's burn budget is never shown. None when the
        battle does not model lighting.
        """
        if not engine.lighting_enabled or not scoped:
            return None
        party = engine.definition.party.side.side_id
        party_names = {m.encounter_actor_id: m.display_name for m in engine.definition.members if m.side_id == party}
        directed, known = {}, set()
        for ident in scoped:
            # COMBAT-012: hands are counted with the weapon the player has already chosen, never the one it replaces.
            chosen = dict(weapons).get(ident)
            context = engine.lighting_actor_context(ident, weapon_ref=chosen)
            known.update(c["source_id"] for c in context["carried_lights"])
            known.update(a["source_id"] for a in context["legal_light_actions"])
            directed[ident] = {
                "name": party_names[ident], "hands": context["hands"],
                "hands_counted_with_weapon": chosen or engine._wielded_refs[ident],
                "carried_lights": [{k: c[k] for k in ("source_id", "label", "state", "radius_ft")}
                                   for c in context["carried_lights"]],
                "light_action_used_this_round": context["light_action_used_this_round"],
                "light_actions_now": [{k: a[k] for k in ("command", "source_id", "label", "consumes_action", "to_actor_id")
                                       if k in a} for a in context["legal_light_actions"]]}
        state = engine.lighting_state(scope="player")
        burning = []
        for row in state["sources"]:
            known.add(row["source_id"])
            bearer = row["bearer_id"]
            burning.append({"source_id": row["source_id"], "label": row["label"], "radius_ft": row["radius_ft"],
                            "carried_by": party_names.get(bearer) or public_names.get(bearer) if bearer else None})
        return {
            "note": ("Light handling the player may ask for. Put an entry in light_commands for EVERY light action the "
                     "player explicitly asks for in this message (lighting, putting out, putting down, picking up, "
                     "handing a light to another character, refilling a lantern): one entry each, quoting their words "
                     "exactly, using only the ids below. Handling a light is that character's one action this round and "
                     "replaces its attack (putting a light down is free). light_actions_now lists what the rules allow "
                     "right now. When the player asks for a light action that is NOT listed there (for example handing a "
                     "light to a character whose hands are full or who is out of reach), still put it in light_commands: "
                     "the rules engine, not you, decides, and it refuses an illegal request with the exact reason. Never "
                     "refuse it, answer it yourself or leave it for the round plan. done_this_round lists light actions "
                     "already carried out in this unfinished declaration: never propose those again, even when an "
                     "earlier message mentions them. Never propose a weapon or equipment change. Otherwise light_commands "
                     "is empty."),
            "mode": engine.bookkeeper.mode.value, "ambient": state["ambient"],
            "directable_actor_ids": list(scoped), "party_actor_ids": list(party_names), "party_names": party_names,
            "known_source_ids": sorted(known), "actors": directed, "lights_burning_known_to_party": burning,
            "done_this_round": engine.lighting_done_this_round(scoped)}

    def _commit_light_commands(self, request, active, body, scoped, text, action_id, proposals):
        """Run the typed light commands a model proposed for this declaration, at the declaration boundary.

        Python decides (DES-018.2.3): every proposal is a typed tool call checked against the characters this player
        directs, the player's own words and the Bookkeeper's rules for the current game mode. The first refusal stops
        the run and the declaration with it; nothing is guessed. What already happened stays, and is reported. Returns
        the result to send when the declaration cannot go on, else None (the round plan is built on the new state).
        """
        engine = active.engine
        names = {m.encounter_actor_id: m.display_name for m in engine.definition.members}
        namespace = "declare-" + hashlib.sha256(f"{active.encounter_id}|{action_id}".encode()).hexdigest()[:24]
        report = LightToolbox(engine, role=ToolRole.PLAYER, actors=scoped, namespace=namespace).run(proposals, text=text)
        done = [f"{names.get(r.actor_id, 'Someone')}: {r.message}." for r in report.receipts if r.accepted and r.changed]
        if done:
            active.light_notice = (request.correlation_id, " ".join(done))
        if report.changed:
            active.seen_actions.add(action_id)      # an exact resend must not act again
        refusal = report.refusal
        if refusal is None:
            return None
        who = names.get(refusal.actor_id, "That character")
        return self._result(request, active, body, status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True,
                            repeat_prompt=False, message=(
                                f"{who} could not do that: {refusal.message} ({refusal.code}). "
                                "The round has not started and no initiative was rolled."))

    @staticmethod
    def _hands_fact(engine, ident, item_ref):
        """For an equipped weapon, whether it fits the hands now with the old weapon put away (COMBAT-012); else nothing."""
        hands = engine.weapon_hands_facts(ident, item_ref)
        return {} if hands is None else {"hands_needed": hands["hands_needed"], "fits_hands_now": hands["fits_now"]}

    @staticmethod
    def _settled_by_light(engine, scoped, decision):
        """Characters whose declaration a committed light command has COMPLETED, with the order that stands for each.

        DES-018.2.3 (BON, 23 Dec): a light command that succeeded is a completed intention, not an order the round
        planner must find a home for. Handling a light is the character's one action this round and replaces its
        attack, so a character that has spent it and was given no other instruction in the player's words needs no
        further order: its round is a hold, built here by the host. It is never sent to the round planner, which has
        no order to give for it (and is told never to invent a hold), so the player is not asked "what would you like
        her to do instead?" about something already done, and no stale question about it can survive.
        A character the player ALSO instructed in the same words (an attack, a hold, a move: the conversation model
        reports every such instruction in intent_updates) is not settled: that instruction goes to the planner exactly
        as before, and an attack after a spent action is still refused by Python.
        The live model reports the light action itself in intent_updates too (25 Dec UAT), as an entry that names no
        attack, weapon or target. That is the same instruction said twice, not another one (`_only_the_light`).
        """
        if not engine.lighting_enabled or decision is None or decision.intent_updates is None:
            return {}
        words = {}
        for c in decision.light_commands or ():
            words.setdefault(c.actor_id, []).append(c.quote)
        addressed = {u.actor_id for u in decision.intent_updates
                     if not CombatSessionService._only_the_light(engine, u, words.get(u.actor_id, ()))}
        return {ident: CombatSessionService._finished_order(engine, ident)
                for ident in scoped if ident not in addressed and engine.light_action_spent(ident)}

    @staticmethod
    def _freed_by_light(engine, active, plan_scope, decision, weapons, scope_history):
        """Attacks the player already ordered that a light command in THIS message has just made possible.

        COMBAT-012: "Alho shoots Goblin 1" was rightly refused while she held the lantern. When the player then only says
        "Alho drops the lantern", the order still stands and the reason against it is gone, so it goes ahead exactly as it
        was given. Nothing is inferred: the target, weapon and actor are the player's own, any other instruction for that
        character replaces the old order, and Python must accept the attack in full on the current state.
        """
        if decision is None or not decision.light_commands:
            return {}
        words = {}
        for c in decision.light_commands:
            words.setdefault(c.actor_id, []).append(c.quote)
        freed = {}
        for ident, target in active.round_refused_attacks.items():
            if ident not in plan_scope or ident not in words or any(
                    u.actor_id == ident and not CombatSessionService._only_the_light(engine, u, words[ident])
                    for u in decision.intent_updates or ()):
                continue
            if _ordinary_order(engine, ident, target, weapons, plan_scope, scope_history) is not None:
                freed[ident] = target
        return freed

    @staticmethod
    def _finished_order(engine, ident):
        """The host's own order for a character whose one action this round went on a light."""
        return (MovementOrder if engine._movement_enabled else Order)(ident, "HOLD", None, None, "EXPLICIT", None, None)

    @staticmethod
    def _only_the_light(engine, update, light_quotes):
        """Does this instruction say nothing beyond the light command(s) taken from the same words?

        Only an entry with no attack, weapon, target or repeat can qualify, and only when nothing but the character's
        name and joining words is left once the light commands' own words are taken out. Anything else left over
        ("... and holds position") is a further instruction and goes to the round planner.
        """
        if (not light_quotes or getattr(update, "inherit_round", None) is not None or update.ordinary_attack
                or update.weapon_ref or update.target_id or update.target_alternatives):
            return False
        spaced = lambda text: " " + " ".join(re.findall(r"\w+", text.casefold())) + " "
        rest = spaced(update.quote)
        lights = sorted(map(spaced, light_quotes), key=len, reverse=True)
        if any(rest in light for light in lights):
            return True
        for light in lights:
            rest = rest.replace(light, " ")
        return set(rest.split()) <= {*spaced(engine._actors[update.actor_id].display_name).split(),
                                     "i", "he", "she", "they", "and", "then", "now", "just", "please"}

    @staticmethod
    def _outstanding(engine, actor_ids):
        """Those who still owe the round an instruction: not the ones whose action a light already used."""
        return tuple(i for i in actor_ids if not (engine.lighting_enabled and engine.light_action_spent(i)))

    @staticmethod
    def _ask_who_is_left(engine, scope, proposal, settled):
        """Never question a character whose action is spent, whatever the round planner asked (DES-018.2.3, 25 Dec).

        Returns (proposal, settled). A question put to such a character, or to the whole party, settles it instead; those
        still without an order are asked in the host's words, or the round goes ahead when there is none. A question put to
        the right character that still talks about a finished one is replaced by the host's own.
        """
        name = lambda i: engine._actors[i].display_name
        spent = {i for i in scope if i not in CombatSessionService._outstanding(engine, scope)} | set(settled)
        if proposal.status != "CLARIFY" or not spent:
            return proposal, settled
        if proposal.clarify_actor is None or proposal.clarify_actor in spent:
            orders = tuple(o for o in proposal.orders if o.actor_id != proposal.clarify_actor)
            have = {o.actor_id for o in orders}
            settled = {**settled, **{i: CombatSessionService._finished_order(engine, i)
                                     for i in scope if i in spent and i not in have}}
            left = [i for i in scope if i not in have and i not in settled]
            return ask_for_orders(engine, left, orders) if left else Proposal("PLAN", orders), settled
        if any(re.search(rf"(?<!\w){re.escape(name(i))}(?!\w)", proposal.message or "", re.IGNORECASE) for i in spent):
            proposal = ask_for_orders(engine, [proposal.clarify_actor], proposal.orders)
        return proposal, settled

    @classmethod
    def _speaker_facts(cls, engine, request, facts):
        """Trusted identity context; original utterance remains unchanged."""
        ident = cls._party_identity(engine, request.payload.get("speaker_actor_id"), human=True)
        if ident is not None:
            facts["active_speaker"] = ident
            facts["available_npc_speakers"] = cls._speaker_options(engine, human=False)
            facts["scope"]["speaker_contract"] = {
                "first_person": "I/me/my refer to active_speaker, never the pending decision actor or target.",
                "declaration_scope": "Only active_speaker may declare or revise an order. For a broader order ask the player to use Party mode.",
                "npc_dialogue": "For a genuine read-only in-character conversation with an available allied NPC, return INFORMATION, answer as that NPC, statistic_refs=[], and its exact reply_actor_id. Otherwise use reply_actor_id=null. Do not claim an NPC command was accepted or change standing orders. Requests directing NPC actions are UNSUPPORTED pending the dedicated command route; explain that no order was changed. Never convert such a request into an action for the active speaker."
            }
            if engine.awaiting_round_declaration():
                commander = engine._actors[ident["actor_id"]]
                commandable = []
                for npc_id in facts["available_npc_speakers"]:
                    actor = engine._actors[npc_id["actor_id"]]
                    if (actor.controller is Controller.AGENT
                            and actor.commanding_pc_ref == commander.source_ref
                            and engine.can_declare(ident["actor_id"])
                            and engine.can_declare(actor.encounter_actor_id)):
                        commandable.append({**npc_id, "standing_order":engine.standing_order_for(actor.encounter_actor_id)})
                facts["npc_order_context"] = {
                    "commandable_npcs": commandable,
                    "known_actor_ids": [a["actor_id"] for a in engine.player_query_actors()],
                }
                facts["scope"]["speaker_contract"]["npc_dialogue"] = fragment_for("DM-01", "npc_order_contract")
        return ident

    @staticmethod
    def _creature_facts(engine, facts):
        """DES-001.4.2: the creatures that a character may ask things of now. Absent when there is none.

        What the players can see, the rule of the effect, and the kind of creature: no hit points, no private description.
        """
        if engine.casting is None or not engine.awaiting_round_declaration():
            return
        shown = {a["actor_id"]: a["name"] for a in engine.player_query_actors()}
        rows = []
        for ident in shown:
            held = engine.influence_on(ident)
            if (held is None or engine._actors[held.source_id].controller is not Controller.HUMAN
                    or not engine.can_declare(held.source_id) or not engine.can_declare(ident)):
                continue
            rows.append({"actor_id": ident, "name": shown[ident], "kind": engine.casting.kind_name(ident),
                         **({"alignment": a} if (a := engine._actors[ident].tactical_alignment) else {}), "effect": held.label,
                         "rule_text": held.rule_text, "how_it_takes_requests": held.takes_requests,
                         "created_by": held.source_id, "created_by_name": shown[held.source_id],
                         "languages_of_created_by": list(engine.casting.languages(held.source_id)),
                         "agreed_instruction": held.instruction and held.instruction.text,
                         "in_melee_with": [shown[t] for t in engine._engaging_opponents(ident) if t in shown]})
        if rows:
            facts["creature_order_context"] = {"creatures": rows, "known_actor_ids": list(shown)}
            facts["influence_contract"] = engine.casting.texts.influence
            with_us = {row["name"] for row in rows if engine._is_with_the_party(row["actor_id"])}
            if with_us:
                left = [n for n in facts["opponents"]["remaining"] if n not in with_us]
                facts["opponents"] = {**facts["opponents"], "remaining": left, "remaining_count": len(left),
                                      "fighting_for_the_party_now": sorted(with_us)}

    def _creature_order(self, active, text, speaker, decision) -> bool:
        """Hand one grounded request, with the creature's answer, to the engine. True when it was accepted."""
        engine, order = active.engine, decision.npc_order
        shown = {a["actor_id"]: a["name"] for a in engine.player_query_actors()}
        held = engine.influence_on(order.npc_actor_id) if order.npc_actor_id in shown else None
        if (held is None or speaker is not None and speaker["actor_id"] != held.source_id or order.quote not in text
                or not set(order.referenced_actor_ids) <= set(shown)):
            return False
        try:
            engine.instruct_creature(commander_actor_id=held.source_id, creature_actor_id=order.npc_actor_id,
                                     operation=order.operation, words=order.quote, text=order.orders,
                                     concerns=order.referenced_actor_ids, answer=decision.answer)
        except (CombatError, UnsupportedRule):
            return False
        return True

    @staticmethod
    def _without_the_request(engine, text, decision) -> str:
        """The message without the request to the creature: what the party's own planner still has to read.

        Nothing the DM read as an order of a party member may get lost with the request. When the one who asks also acts
        ("Ralt tells Orc 3 to attack Orc 4 and attacks Orc 4 himself"), a short note keeps who is meant; when the request was
        quoted too widely, the whole message stays.
        """
        quote, own = decision.npc_order.quote, decision.intent_updates or ()
        friend = engine.influence_on(decision.npc_order.npc_actor_id).source_id
        note = " "
        if any(u.actor_id == friend for u in own):
            asked = engine._actors[decision.npc_order.npc_actor_id].display_name
            note = f"{engine._actors[friend].display_name} speaks to {asked}" + (quote.strip()[-1] if quote.strip()[-1] in ".!?" else "")
        rest = text.replace(quote, note, 1).strip()
        return rest if all(o.quote in rest or o.quote not in quote for o in (*own, *decision.light_commands)) else text

    @staticmethod
    def _prior_inputs(active, speaker_id):
        # Historical first-person statements from another PC are not a new
        # instruction from this speaker. Party input remains collective.
        return [text for n, text in enumerate(active.round_inputs)
                if (active.round_input_speakers[n] if n < len(active.round_input_speakers) else None)
                in (None, speaker_id)]

    @staticmethod
    def _conversation_entry(text, answer, speaker, reply=None):
        result = {"utterance": text, "answer": answer}
        if speaker is not None:
            result["speaker"] = speaker
        if reply is not None:
            result["reply_speaker"] = reply
        return result

    def _handle(self, request: InternalRequest) -> InternalResult:
        if request.capability != "combat" or request.operation != "combat_turn" or request.is_mutation:
            return safe_failure(request, ErrorCode.UNKNOWN_CAPABILITY, status=ResultStatus.BLOCKED)
        body = request.payload.get("combat")
        if not isinstance(body, Mapping):
            return safe_failure(request, ErrorCode.INVALID_INPUT, status=ResultStatus.NEEDS_PLAYER_INPUT)
        if not isinstance(request.session_id, str) or _IDENT.fullmatch(request.session_id) is None:
            return safe_failure(request, ErrorCode.INVALID_INPUT, status=ResultStatus.NEEDS_PLAYER_INPUT)
        kind = body.get("kind")
        claimed_speaker = request.payload.get("speaker_actor_id")
        if claimed_speaker is not None and kind not in ("ACTION", "DECLARE"):
            return safe_failure(request, ErrorCode.INVALID_INPUT, status=ResultStatus.BLOCKED)
        if kind == "START":
            return self._start(request)
        if kind == "RESET":
            return self._reset(request)
        if kind not in ("ACTION", "DECLARE", "VIEW_LOG"):
            return safe_failure(request, ErrorCode.UNKNOWN_CAPABILITY, status=ResultStatus.BLOCKED)
        # Keep lookup and dispatch under the same session-map lock used by
        # RESET. A stale ACTION must never mutate a replaced encounter after
        # checking its previous encounter id.
        with self._lock:
            current = self._sessions.get(request.session_id)
            if current is None or body.get("encounter_id") != current.encounter_id:
                return safe_failure(request, ErrorCode.UNAUTHORISED, status=ResultStatus.BLOCKED)
            with current.lock, trace_positions(current.engine):
                audit_round(current.encounter_id, current.engine.round_index)
                if claimed_speaker is not None and (
                        request.caller != "DM" or not isinstance(claimed_speaker, str)
                        or self._party_identity(current.engine, claimed_speaker, human=True) is None):
                    return self._result(request, current, body,
                        message="That character is not an authorised active player speaker.",
                        status=ResultStatus.BLOCKED, error_code=ErrorCode.UNAUTHORISED,
                        read_only=True, repeat_prompt=False)
                if current.modifier_initialization_blocked:
                    return self._initialization_blocked(request, current, body)
                if current.modifier_reassessment_blocked or current.provider_execution_blocked:
                    return self._result(request, current, body, read_only=True)
                if kind == "VIEW_LOG":
                    return self._result(request, current, body, message="Combat journal retrieved.", read_only=True)
                if self._whole_party:
                    if kind != "DECLARE":
                        return self._result(request, current, body, message="Use the current party declaration.",
                            error_code=ErrorCode.INVALID_INPUT, status=ResultStatus.BLOCKED, read_only=True)
                    return self._declare(request, current, body)
                if kind == "DECLARE":
                    return safe_failure(request, ErrorCode.UNSUPPORTED_RULE, status=ResultStatus.BLOCKED)
                return self._action(request, current, body)

    @property
    def has_lighting_lab(self) -> bool:
        """True when the referee lab may be mounted: some battle models lighting AND the host opted in (DES-018.2.3).

        The opt-in is the host's AIDM_LIGHTING_LAB setting (never allowed in production), passed in as `lighting_lab`.
        A UAT lab fixture is test-only by construction, so a non-authoritative service that offers one counts as an
        opt-in too. Once on, the lab drives any lit encounter: the lab fixtures and the reviewed battles alike.
        """
        fixtures = self._battle_fixtures.values()
        uat_fixture = not self._require_authoritative_rules and any(
            getattr(getattr(f.lighting, "scene", None), "provenance", None) == "UAT_FIXTURE" for f in fixtures)
        return (self._lighting_lab or uat_fixture) and any(f.lighting is not None for f in fixtures)

    def lighting_lab_encounter(self, session_id: str):
        """(engine, exploration host) of this session's active encounter ONLY while it models lighting, else None."""
        if not self.has_lighting_lab:
            return None
        with self._lock:
            active = self._sessions.get(session_id)
            if active is None or active.engine.bookkeeper is None:
                return None
            return active.engine, active.exploration

    def lighting_lab_engine(self, session_id: str):
        """This session's engine ONLY while its active encounter models lighting and the lab is enabled."""
        found = self.lighting_lab_encounter(session_id)
        return None if found is None else found[0]

    def public_fixture_options(self) -> tuple[tuple[str, str, str], ...]:
        """Only explicitly configured test IDs and safe labels; no source data."""
        return tuple((f.fixture_id, f.label, f.status) for f in self._battle_fixtures.values())

    def _eligible(self, fixture_id: str) -> bool:
        return fixture_id in self._battle_fixtures or (
            not self._require_authoritative_rules and fixture_id == APPROVED_TEST_FIXTURE_ID)

    def _fixture_status(self, fixture_id: str) -> str:
        selected = self._battle_fixtures.get(fixture_id)
        return selected.status if selected is not None else "TEST_ONLY"

    def _fixture_label(self, fixture_id: str) -> str:
        if fixture_id in self._battle_fixtures:
            return self._battle_fixtures[fixture_id].label
        return ("TEST_ONLY: preloaded source-pinned synthetic combat"
                if self._prototype_encounter is not None
                else "Owner-approved synthetic 3 vs 3")

    def _fresh_encounter(self, session_id: str, fixture_id: str = APPROVED_TEST_FIXTURE_ID,
                         expedition: Expedition | None = None) -> _ActiveEncounter:
        """Create a fresh isolated engine from a trusted immutable test snapshot.

        With an Expedition the encounter is fought INSIDE it: the same GameClock and the same Bookkeeper, nothing
        re-seeded. Without one, the session opens its own clock and Bookkeeper for this encounter.
        """
        if not self._eligible(fixture_id):
            raise ValueError("Unavailable combat test fixture")
        selected = self._battle_fixtures.get(fixture_id)
        setup = selected.casting if selected is not None and self._casting_host is not None else None
        if selected is not None:
            definition, dice, profile = selected.definition, selected.dice, selected.profile
            initial_game_seconds = selected.initial_game_seconds
        else:
            fixture = canonical_three_vs_three()
            if fixture.fixture_id != fixture_id or fixture.rules_verified:
                raise ValueError("Fixture eligibility contract mismatch")
            definition = self._prototype_encounter if self._prototype_encounter is not None else fixture.encounter
            dice = canonical_dice_kit(definition)
            profile = self._rule_profile_factory()
            initial_game_seconds = fixture.initial_game_seconds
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
        # Explicitly injected condition composition owns its clock (including
        # future campaign handoffs). Ordinary isolated browser fixtures own a
        # fresh clock initialized once, without fabricated completion receipts.
        clock_runtime, authority = None, None
        if expedition is not None:
            if runtime is not None or selected is None:
                raise ValueError("An expedition can only host a plain reviewed or fixture encounter")
            authority, clock = expedition.clock_authority, expedition.clock
        elif runtime is None:
            authority = ClockEventAuthority()
            clock = GameClock.create_clock(encounter_id, MENTZER_BASIC_1983, authority,
                                           initial_game_seconds=initial_game_seconds)
        desk = (self._effect_desk_factory if setup is None else
                lambda _, active: self._casting_host.effect_desk(active, setup))
        if authority is not None and desk is not None:
            runtime = CombatConditionRuntime(definition, clock=clock, clock_authority=authority)
        elif authority is not None:
            clock_runtime = CombatClockRuntime(definition, clock=clock, clock_authority=authority)
        effects = desk(definition, runtime) if desk is not None else None
        lighting, bookkeeper, host = None, None, None
        if selected is not None and selected.lighting is not None:
            try:
                if expedition is not None:
                    bookkeeper = expedition.bookkeeper
                else:
                    bookkeeper = Bookkeeper.open(
                        selected.lighting, clock=(clock_runtime if clock_runtime is not None else runtime).clock,
                        actor_sides={a.encounter_actor_id: a.side_id for a in definition.members},
                        party_side=definition.party.side.side_id)
                    if authority is not None:
                        host = ExplorationStandIn(Expedition(bookkeeper, authority),
                                                  expedition_id=f"expedition-{encounter_id}")
                lighting = CombatLighting(bookkeeper, selected.lighting.scene)
            except ValueError as exc:  # BookkeeperError: the same refusal the engine gave for a bad setup
                raise CombatError(f"Invalid lighting setup: {exc}") from None
        authored = selected.missile_scene if selected is not None else None
        intentions, scene = (self._missile_context_factory(definition, fixture_id)
                             if profile.missile_enabled and self._missile_context_factory and authored is None else (None, authored))
        if selected is not None and selected.movement_snapshot is not None:
            scene=selected.reviewed_missile_scene
        engine = CombatEngine(
            definition, surprise=surprise,
            round_intentions=None if self._whole_party else intentions, missile_scene=scene,
            managed_rounds=self._whole_party,
            movement_allowances=(selected.movement_allowances(definition)
                                 if selected is not None and selected.movement_allowances is not None
                                 else self._movement_allowance_factory(definition)
                                 if fixture_id in self._synthetic_movement_ids else None),
            fixture_target_immobile=(self._fixture_target_immobile if fixture_id in self._synthetic_movement_ids else
                                     (lambda *_: False) if authored is not None else None),
            reviewed_movement=selected.movement_snapshot if selected is not None else None,
            dead_occupancy=selected.dead_occupancy if selected is not None else None,
            lighting=lighting,
            roller=DiceRoller(self._source_factory()), dice=dice,
            profile=profile, session_id=session_id, condition_runtime=runtime,
            clock_runtime=clock_runtime, effects=effects,
            casting=self._casting_host.casting_desk(setup) if setup is not None else None,
            modifier_required=resolver is not None,
            provider=(selected.rules_snapshot if selected is not None and selected.rules_snapshot is not None
                      else PrototypeReferenceProvider(
                          selected.hit_chart if selected is not None and selected.hit_chart is not None
                          else self._hit_chart)),
        )
        active = _ActiveEncounter(engine, encounter_id, RLock(), set(), fixture_id, resolver,
                                  bookkeeper=bookkeeper, exploration=host)
        if selected is not None and selected.melee_plan is not None:
            active.round_bundles = selected.melee_plan.bundles
        if self._whole_party and resolver is not None:
            active.modifier_batch = resolver.batch_ledger(engine)
            engine._batch_modifier_enabled = active.modifier_batch is not None
        return active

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
                except PreparationRefused as exc:
                    return self._not_prepared(request, exc)
                except SpellUnavailable:
                    return safe_failure(request, ErrorCode.DEPENDENCY_UNAVAILABLE)
                except Exception:
                    return safe_failure(request, ErrorCode.INTERNAL_ERROR)
                self._sessions[request.session_id] = current
            with current.lock, trace_positions(current.engine):
                if current.provider_execution_blocked:
                    return self._result(request, current, body, read_only=True)
                if current.modifier_batch is not None or current.engine.casting is not None:
                    try:
                        self._prepare_rules(current)
                    except ModifierError as exc:
                        current.modifier_initialization_technical = isinstance(exc, ModifierProviderUnavailable)
                        current.modifier_initialization_ruling = isinstance(exc, ModifierRulingRequired)
                        current.modifier_initialization_blocked = True
                        return self._initialization_blocked(request, current, body)
                    current.modifier_initialization_blocked = False
                    current.modifier_initialization_technical = False
                    current.modifier_initialization_ruling = False
                self._advance(current)
                return self._result(
                    request, current, body,
                    message=(f"{self._fixture_status(fixture_id)}: {self._fixture_label(fixture_id)} begins."
                             if fixture_id in self._battle_fixtures
                             else "TEST_ONLY: preloaded, source-pinned combat encounter begins."
                             if self._prototype_encounter is not None
                             else "Combat begins."),
                )

    @staticmethod
    def _not_prepared(request, exc) -> InternalResult:
        """A test battle whose own spells could not take hold. Nothing was begun or replaced."""
        return make_result(request, ResultStatus.BLOCKED, error_code=ErrorCode.UNSUPPORTED_RULE, safe_summary=(
            f"This battle could not be prepared. {exc} Nothing was started. Choose it again to have the spell read once more."))

    @staticmethod
    def _prepare_rules(active) -> None:
        """What the model reads before the first round: standing modifiers and, at the same time, the prepared spells."""
        casting, batch = active.engine.casting, active.modifier_batch
        with casting.reading_ahead() if casting is not None else nullcontext():
            if batch is not None:
                batch.initialize()

    def _initialization_blocked(self, request, active, body):
        return self._result(request, active, body, status=ResultStatus.BLOCKED,
            error_code=(ErrorCode.UNSUPPORTED_RULE if active.modifier_initialization_ruling else ErrorCode.DEPENDENCY_UNAVAILABLE),
            read_only=True, repeat_prompt=False,
            message=("Combat not started: technical model-provider failure. No round or attack was committed. "
                     "Select START again after the provider recovers."
                     if active.modifier_initialization_technical else
                     "Combat not started: source prerequisite requires a rules ruling. No round or attack was committed. "
                     "Inspect the rule evidence before selecting START again."
                     if active.modifier_initialization_ruling else
                     "Combat not started: standing modifier assessment failed. No round or attack was committed. "
                     "Inspect the private diagnostic trace, then select START again after investigation."))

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
            with current.lock, trace_positions(current.engine, after=lambda: self._sessions[request.session_id].engine):
                if current.engine.condition_runtime is not None and current.engine.effects is None:
                    # A campaign clock/ledger cannot be discarded by browser RESET.
                    return safe_failure(request, ErrorCode.UNSUPPORTED_RULE, status=ResultStatus.BLOCKED)
                try:
                    fresh = self._fresh_encounter(request.session_id, fixture_id or current.fixture_id)
                except PreparationRefused as exc:
                    return self._not_prepared(request, exc)
                except SpellUnavailable:
                    return safe_failure(request, ErrorCode.DEPENDENCY_UNAVAILABLE)
                except Exception:
                    return safe_failure(request, ErrorCode.INTERNAL_ERROR)
                with fresh.lock:
                    if fresh.modifier_batch is not None or fresh.engine.casting is not None:
                        try:
                            self._prepare_rules(fresh)
                        except ModifierError as exc:
                            return self._result(request,current,body,
                                message=("Combat reset blocked: technical model-provider failure. Original encounter retained."
                                         if isinstance(exc, ModifierProviderUnavailable) else
                                         "Combat reset blocked: standing modifier assessment failed. Original encounter retained; inspect the private diagnostic trace before retrying."),
                                error_code=ErrorCode.DEPENDENCY_UNAVAILABLE, status=ResultStatus.BLOCKED,
                                read_only=True, repeat_prompt=False)
                    self._sessions[request.session_id] = fresh
                    self._advance(fresh)
                    return self._result(
                        request, fresh, body,
                        message=(f"Combat reset: {self._fixture_label(fresh.fixture_id)}."
                                 if fresh.fixture_id in self._battle_fixtures
                                 else "TEST_ONLY: preloaded source-pinned encounter reset."
                                 if self._prototype_encounter is not None
                                 else "Combat reset. A fresh encounter begins."),
                    )

    @staticmethod
    def _replacement_prompt(engine, request):
        """DM notice plus pending replacement-target decision (DES-004.3.11)."""
        actor = engine._actors[request.actor_id]
        shown = request.candidates[:20]
        names = ", ".join(f"{engine._actors[t].display_name} ({round(d, 1):g} ft)" for t, d in shown)
        original = engine._actors[request.original_target_id].display_name
        attack = "missile" if request.phase == "MISSILE" else "melee"
        why = ((engine.guarded_text(request.actor_id, request.original_target_id, f"ATTACK_{attack.upper()}")
                if request.reason == "TARGET_PROTECTED_BY_EFFECT" else None)
               or f"{original} {engine._unavailable_text(request.reason)}")
        prompt = (f"{actor.display_name}: {why}. Choose a replacement for this {attack} attack "
                  f"({names}) by name or number, say NEAREST, or FORFEIT the attack.")
        return {"actor_id": request.actor_id, "prompt": prompt[:1000], "decision_token": request.token,
                "allowed_targets": [t for t, _ in request.candidates],
                "input_kind": "REPLACEMENT_TARGET", "input_label": f"{actor.display_name}:"}

    @staticmethod
    def _round_prompt(active):
        engine = active.engine
        replacement = engine.pending_replacement()
        if replacement is not None:
            return CombatSessionService._replacement_prompt(engine, replacement)
        if not engine.awaiting_round_declaration() or not required_ids(engine, human=True):
            return None
        if active.round_token_index != engine.round_index or active.round_token is None:
            active.round_token = "declare-" + uuid4().hex
            active.round_token_index = engine.round_index
        required = required_ids(engine, human=True)
        outstanding = CombatSessionService._outstanding(engine, required)
        if active.round_focus is not None and active.round_focus not in outstanding:
            active.round_focus = active.round_question = None       # its action went on a light: nothing left to ask it
        focus = active.round_focus
        name = engine._actors[focus].display_name if focus is not None else None
        kind = ("ACTOR_CLARIFICATION" if focus is not None else
                "PARTY_CLARIFICATION" if active.round_question else "PARTY_DECLARATION")
        names = ", ".join(engine._actors[i].display_name for i in outstanding)
        prompt = active.round_question or (
            f"Party: declare round {engine.round_index} intentions for {names}." if names else
            "Every character has used this round's action on a light. Say HOLD to play the round.")
        targets = list(dict.fromkeys(t for ident in required for o in options_for(engine, ident)
                                     for t in o["targets"]))
        return {"actor_id": focus, "prompt": prompt, "decision_token": active.round_token,
                "allowed_targets": targets, "input_kind": kind,
                "input_label": f"{name}:" if name else "Party:"}

    def _npc_order(self, request, active, body, text, action_id, speaker, decision, history):
        """Apply only a grounded proposal through the existing engine authority."""
        engine = active.engine
        order = decision.npc_order
        reply = None
        accepted = False
        if (speaker is not None and engine.awaiting_round_declaration()
                and isinstance(order, NpcOrderUpdate) and isinstance(order.npc_actor_id, str)
                and decision.reply_actor_id == order.npc_actor_id
                and isinstance(decision.answer,str) and 0<len(decision.answer.strip())<=1600
                and not decision.intent_updates and isinstance(order.quote, str)
                and order.quote.strip() and order.quote in text
                and isinstance(order.referenced_actor_ids, tuple)
                and len(order.referenced_actor_ids) <= 16):
            reply = self._party_identity(engine, order.npc_actor_id, human=False)
            known = {a["actor_id"]:a["name"] for a in engine.player_query_actors()}
            refs = order.referenced_actor_ids
            if (reply is not None and all(isinstance(a, str) and a in known for a in refs)
                    and len(set(refs)) == len(refs)):
                if order.operation == "SET" and isinstance(order.orders, str) and order.orders.strip() and len(order.orders) <= 800:
                    mandate = order.orders.strip()
                    if refs:
                        mandate += " [Actors: " + "; ".join(f"{known[a]} ({a})" for a in refs) + "]"
                    valid = len(mandate) <= 1000
                else:
                    mandate = None
                    valid = order.operation == "CLEAR" and order.orders is None and not refs
                if valid:
                    try:
                        engine.set_standing_orders(commander_actor_id=speaker["actor_id"],
                            npc_actor_id=order.npc_actor_id, orders=mandate)
                    except CombatError:
                        pass
                    else:
                        accepted = True
        if not accepted:
            return self._result(request, active, body,
                message="I couldn't verify or authorise that standing order. No standing order was changed.",
                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True, repeat_prompt=False)
        # Acknowledgement is emitted only after the ledger setter succeeds.
        # No player draft, clock, initiative, or action resource is spent.
        answer = decision.answer.strip()  # Validated proposal, released only after ledger acceptance.
        active.seen_actions.add(action_id)
        active.conversation_token = active.round_token
        active.conversation = [*history, self._conversation_entry(text, answer, speaker, reply)][-4:]
        # read_only here selects the dialogue renderer, not a rules transaction.
        return self._result(request, active, body, message=answer,
            status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True, repeat_prompt=False, response_speaker=reply)

    def _weapon_switch(self, request, active, body, text, action_id, speaker, scoped, decision, history):
        """Commit only equipment; neither planner nor round scheduler is called."""
        engine = active.engine
        switch = decision.weapon_switch
        try:
            if (not isinstance(switch, WeaponSwitch) or decision.intent_updates or decision.light_commands
                    or decision.npc_order is not None or decision.reply_actor_id is not None
                    or decision.answer or decision.evidence):
                raise PlanError("INVALID_WEAPON_SWITCH")
            ident, ref = ground_weapon_switch(engine, scoped, text, switch,
                selected_speaker=speaker["actor_id"] if speaker else None)
            previous_ref = engine._wielded_refs[ident]
            label = engine.equip_player_weapon(actor_id=ident, weapon_ref=ref)
        except WeaponSwitchRefusal as exc:
            # This reason was computed only after the authorised actor and
            # carried, class-eligible weapon were established by the engine.
            return self._result(request, active, body,
                message=f"{exc} No equipment or intention was changed.",
                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True, repeat_prompt=False)
        except (PlanError, CombatError):
            return self._result(request, active, body,
                message="I couldn't verify that weapon switch for an authorised player character. No equipment or intention was changed.",
                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True, repeat_prompt=False)
        # Remove the old provisional weapon grant, not other actors' grants.
        previous_choice = active.round_weapon_choices.pop(ident, None)
        actor = engine._actors[ident]
        answer = f"{actor.display_name} now wields {label}. The round has not started."
        own = next((o for o in active.round_draft if o.actor_id == ident), None)
        conflict = own is None and ((previous_choice is not None and previous_choice != ref)
            or (previous_ref != ref and active.round_focus == ident and active.round_question is not None))
        if own is not None:
            try:
                # An explicit attack with a different weapon is not permission
                # to choose a new attack mode, target or approach automatically.
                validate_order(engine, own, allowed=(ident,), history=tuple(active.round_history))
            except PlanError:
                conflict = True
                active.round_draft = tuple(o for o in active.round_draft if o.actor_id != ident)
        if conflict:
            question = f"{actor.display_name}: what do you intend to do this round with {label} equipped?"
            active.round_focus = ident
            active.round_question = question
            answer += " Your previous intention needs clarification with the new weapon. " + question
        active.seen_actions.add(action_id)
        active.round_token = "declare-" + uuid4().hex
        active.conversation_token = active.round_token
        active.conversation = [*history, self._conversation_entry(text, answer, speaker)][-4:]
        return self._result(request, active, body, message=answer,
                            status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True, repeat_prompt=False)

    @traced("request","body")
    def _declare(self, request, active, body):
        engine = active.engine
        audit_round(active.encounter_id, engine.round_index)
        prompt = self._round_prompt(active)
        action_id = body.get("client_action_id")
        text = request.payload.get("message")
        if (request.caller != "DM" or not prompt or body.get("actor_id") != prompt["actor_id"]
                or body.get("decision_token") != prompt["decision_token"]
                or body.get("expected_encounter_version") != engine.version
                or not isinstance(action_id, str) or not _IDENT.fullmatch(action_id)
                or action_id in active.seen_actions):
            return self._result(request, active, body, error_code=ErrorCode.STATE_VERSION_CONFLICT,
                                status=ResultStatus.BLOCKED, read_only=True)
        if prompt["input_kind"] == "REPLACEMENT_TARGET":
            return self._replace_target(request, active, body, prompt, text, action_id)
        if not isinstance(text, str) or not text.strip() or len(text) > 4000:
            return self._result(request, active, body, message="Enter a party declaration.",
                                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
        required = required_ids(engine, human=True)
        speaker = self._party_identity(engine, request.payload.get("speaker_actor_id"), human=True)
        speaker_id = speaker["actor_id"] if speaker else None
        scoped = (speaker_id,) if speaker_id is not None and speaker_id in required else (() if speaker else required)
        context_inputs = self._prior_inputs(active, speaker_id) if speaker or active.round_input_speakers else list(active.round_inputs)
        scope_draft = tuple(o for o in active.round_draft if o.actor_id in scoped)
        scope_history = (tuple((n, tuple(o for o in orders if o.actor_id in scoped)) for n, orders in active.round_history)
                         if speaker else tuple(active.round_history))
        history = tuple(active.conversation) if active.conversation_token == active.round_token else ()
        decision = None
        active.light_notice = active.creature_notice = None
        planned_text = text         # what is left to plan once words that are nobody's order have been dealt with
        weapons = dict(active.round_weapon_choices)
        ordinary = {}
        alternatives = {}
        unverified_weapons = set()
        continuation_rounds = {}
        addressed = None
        # Existing DM semantic read-only route, at the round boundary instead
        # of a fake actor turn. Do not invoke the Combat plan model on queries.
        if self._conversation_agent is not None:
            facts = facts_for(engine.player_query_actors(), party_side=engine.definition.party.side.side_id,
                pending_actor=active.round_focus, allowed_targets=prompt["allowed_targets"],
                round_index=engine.round_index)
            self._speaker_facts(engine, request, facts)
            draft_ids = {o.actor_id for o in active.round_draft}
            public_names = {a["actor_id"]: a["name"] for a in engine.player_query_actors()}
            focus = active.round_focus
            if speaker and focus != speaker_id:
                focus = None
            focus_targets = (list(dict.fromkeys(t for o in options_for(engine, focus)
                                                for t in o["targets"]))
                             if focus is not None else prompt["allowed_targets"])
            facts["scope"].update(input_kind=prompt["input_kind"],
                required_actor_ids=list(scoped),
                unresolved_actor_ids=[i for i in self._outstanding(engine, scoped) if i not in draft_ids],
                clarification_question=active.round_question if not speaker or focus is not None else None,
                pending_actor_name=public_names.get(focus),
                target_choices=[{"target_id": t, "name": public_names[t]}
                                for t in focus_targets if t in public_names])
            facts["verified_actor_identities"] = [public_identity(engine._actors[a["actor_id"]])
                for a in engine.player_query_actors() if a["side_id"]==engine.definition.party.side.side_id]
            facts["previous_party_intentions"] = [
                {"round": n, "orders": [order_dict(o,movement_enabled=engine._movement_enabled)
                                        for o in orders]}
                for n, orders in active.round_history]
            facts["pending_party_draft"] = [order_dict(o,movement_enabled=engine._movement_enabled)
                                             for o in active.round_draft]
            lighting_facts = self._lighting_facts(engine, scoped, public_names, weapons)
            if lighting_facts is not None:
                facts["lighting"] = lighting_facts
            facts["intent_scope"] = {
                "actors": [{"actor_id": i, "name": public_names[i],
                            "wielded_ref": engine._wielded_refs[i],
                            "pending_weapon_choice": weapons.get(i),
                            "equipped": [{"weapon_ref": item.item_ref, "label": item.label,
                                          **self._hands_fact(engine, i, item.item_ref)}
                                         for item in engine._actors[i].equipped_items]}
                           for i in scoped],
                "target_choices": [{"target_id": t, "name": public_names[t]}
                                   for t in prompt["allowed_targets"] if t in public_names],
                "earlier_player_text": context_inputs,
            }
            if engine.casting is not None and any(engine.casting.is_caster(i) for i in scoped):
                facts["spell_contract"] = engine.casting.texts.conversation
            self._creature_facts(engine, facts)
            facts["weapon_switch_context"] = {
                "contract": fragment_for("DM-01", "weapon_switch_contract"),
                "actors": facts["intent_scope"]["actors"],
            }
            try:
                decision = self._conversation_agent.interpret(text=text, facts=facts,
                    history=history, trace_id=request.correlation_id)
                reply_routes = ("INFORMATION", "NPC_ORDER", "UNSUPPORTED", "CLARIFY") if "npc_order_context" in facts else ("INFORMATION",)
                if (not isinstance(decision, ConversationDecision) or decision.route not in (
                    "ACTION", "INFORMATION", "UNKNOWN", "UNSUPPORTED", "CLARIFY", "NPC_ORDER", "WEAPON_SWITCH")
                    or (decision.reply_actor_id is not None and decision.route not in reply_routes)
                    or (decision.npc_order is not None and decision.route != "NPC_ORDER"
                        and not (decision.route == "ACTION" and "creature_order_context" in facts))
                    or (decision.route != "WEAPON_SWITCH" and decision.weapon_switch is not None)):
                    raise ValueError("Invalid DM route")
            except ModelTransportUnavailable:
                return self._provider_before_commit(request, active, body)
            except Exception:
                return self._result(request, active, body,
                    message="I couldn't interpret that reliably. No action was taken.",
                    status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
            if decision.route == "WEAPON_SWITCH":
                return self._weapon_switch(request, active, body, text, action_id, speaker, scoped, decision, history)
            asked = getattr(decision.npc_order, "npc_actor_id", None)
            if asked is not None and asked in [c["actor_id"] for c in facts.get("creature_order_context", {}).get("creatures", ())]:
                if not self._creature_order(active, text, speaker, decision):
                    return self._result(request, active, body,
                        message="I couldn't verify that request to the creature. Nothing has changed.",
                        status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True, repeat_prompt=False)
                planned_text = self._without_the_request(active.engine, text, decision)
                if decision.route == "NPC_ORDER" or not re.search(r"\w", planned_text):
                    # Speaking takes no action and no time: the party's own declaration is still open.
                    active.seen_actions.add(action_id)
                    active.conversation_token = active.round_token
                    active.conversation = [*history, self._conversation_entry(text, decision.answer, speaker)][-4:]
                    return self._result(request, active, body, message=decision.answer,
                                        status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
                active.creature_notice = (request.correlation_id, decision.answer)
            elif decision.route == "NPC_ORDER":
                return self._npc_order(request, active, body, text, action_id, speaker, decision, history)
            if decision.route in ("INFORMATION","UNKNOWN") or (speaker and decision.route in ("UNSUPPORTED","CLARIFY")):
                reply = self._party_identity(engine, getattr(decision, "reply_actor_id", None), human=False)
                if getattr(decision, "reply_actor_id", None) is not None and (
                        speaker is None or reply is None or decision.route not in reply_routes):
                    return self._result(request, active, body, message="I couldn't verify that speaker. No action was taken.",
                                        status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True, repeat_prompt=False)
                active.conversation_token = active.round_token
                active.conversation = [*history, self._conversation_entry(text, decision.answer, speaker, reply)][-4:]
                return self._result(request, active, body, message=decision.answer,
                                    status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True,
                                    repeat_prompt=False, response_speaker=reply)
            # DM's independent, source-grounded interpretation provides
            # player choices, never execution authority. Weapon choices are
            # scoped to the pending round, not to historical conversation.
            try:
                weapons, ordinary, alternatives, unverified_weapons, continuation_rounds = ground_intent_updates(engine, scoped, text,
                    decision.intent_updates or (), previous=weapons,
                    pending=(active.round_focus, " ".join((active.round_question or "", *active.round_inputs))))
                if decision.intent_updates is not None:
                    addressed = frozenset(u.actor_id for u in decision.intent_updates)
            except PlanError as exc:
                return self._result(request, active, body,
                    message=f"I couldn't verify the intended choice ({exc.code}). No action was taken.",
                    status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True, repeat_prompt=False)
        if not scoped:
            return self._result(request, active, body,
                message="That speaker cannot declare an action this round. No initiative was rolled.",
                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True, repeat_prompt=False)
        if decision is not None and decision.light_commands:
            refused = self._commit_light_commands(request, active, body, scoped, text, action_id, decision.light_commands)
            if refused is not None:
                return refused
        # A light command that succeeded is a completed intention: its character's round is settled, not planned.
        settled = self._settled_by_light(engine, scoped, decision)
        plan_scope = tuple(i for i in scoped if i not in settled)
        if active.round_focus in settled:
            active.round_focus = active.round_question = None       # a question about a finished character is moot
        scope_draft = tuple(o for o in scope_draft if o.actor_id in plan_scope)
        focus = active.round_focus if active.round_focus in plan_scope else None
        question = active.round_question if not speaker or focus is not None else None
        lit = {c.actor_id for c in decision.light_commands} if decision is not None else set()
        if focus in lit:
            # COMBAT-012: the state that question was about has just changed. Repeating it would argue with the facts.
            question = None
        freed = self._freed_by_light(engine, active, plan_scope, decision, weapons, scope_history)
        ordinary = {**freed, **ordinary}
        if focus in freed:
            focus = None
        unread = planned_text
        for part in (*(decision.intent_updates or ()), *decision.light_commands) if decision is not None else ():
            unread = unread.replace(part.quote, " ", 1)
        budget = ProposalBudget()
        try:
            proposal = (ask_plan(self._party_agent, engine, text=planned_text, required=plan_scope,
                history=scope_history, draft=scope_draft,
                clarification={"actor_id": focus, "question": question,
                               "earlier_player_text": context_inputs},
                trace_id=request.correlation_id, budget=budget,
                authorized_weapons=weapons, ordinary_attacks=ordinary, addressed_actors=addressed,
                target_alternatives=alternatives, unverified_weapon_claims=unverified_weapons,
                continuation_rounds=continuation_rounds, active_speaker=speaker, questions_put=active.round_questions_put,
                fully_read=decision is not None and not re.search(r"\w", unread))
                if plan_scope else Proposal("PLAN", ()))
        except ModelTransportUnavailable:
            return self._provider_before_commit(request, active, body)
        except PlanError as exc:
            if exc.code == "RESOLVED_INTENT_REJECTED":
                # Keep actual answers; never echo another identical question
                # or consume initiative on a failed semantic repair.
                self._remember_round_input(active, planned_text, speaker_id)
                active.round_weapon_choices = weapons
                return self._result(request, active, body,
                    message="I couldn't resolve the remaining declaration reliably. Your answers are retained; "
                            "you may restate only the remaining intention. No initiative was rolled.",
                    status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True, repeat_prompt=False)
            # DES-018.2.3: a light change this request may have spent a character's action or hidden a foe from the party.
            left = ", ".join(engine._actors[i].display_name for i in self._outstanding(engine, required))
            light_hint = ("" if active.light_notice is None else
                          " A light action uses that character's action this round, and foes the party can no longer "
                          "see cannot be attacked."
                          + (f" Tell me what these characters do now: {left}." if left else ""))
            return self._result(request, active, body,
                message=(f"The movement could not be verified ({exc.detail or exc.code}). "
                         "Please clarify the intended movement or choose a reachable path. No initiative was rolled."
                         if exc.code=="MOVEMENT_PATH_REJECTED" else
                         f"The round was not accepted ({exc.code}). No initiative was rolled.{light_hint}"),
                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
        if proposal.status == "UNSUPPORTED":
            return self._result(request, active, body, message=proposal.message,
                                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
        done, (proposal, settled) = set(settled), self._ask_who_is_left(engine, plan_scope, proposal, settled)
        for ident in settled.keys() - done:         # say so when words beyond the light action were not acted on
            active.light_notice = (request.correlation_id, " ".join(filter(None, (
                active.light_notice and active.light_notice[1],
                f"{engine._actors[ident].display_name} has used this round's action on a light, so nothing further was taken."))))
        if settled:
            proposal = replace(proposal, orders=(*proposal.orders, *settled.values()))
        if speaker:
            merged = {o.actor_id: o for o in active.round_draft if o.actor_id not in scoped}
            merged.update({o.actor_id: o for o in proposal.orders})
            orders = tuple(merged[i] for i in required if i in merged)
            missing = [i for i in required if i not in merged]
            if proposal.status == "PLAN" and missing:
                # Retain a specific outstanding question about another actor.
                # Otherwise ask only for the remaining human intention.
                focus = active.round_focus if active.round_focus in missing else missing[0]
                question = active.round_question if active.round_focus == focus and active.round_question else (
                    f"{engine._actors[focus].display_name}: declare your intention for this round.")
                proposal = replace(proposal, status="CLARIFY", orders=orders,
                                   clarify_actor=focus, message=question, new_order=True)
            else:
                proposal = replace(proposal, orders=orders)
        if proposal.status == "CLARIFY":
            asked_before = active.round_focus == proposal.clarify_actor and active.round_draft == proposal.orders
            active.round_questions_put = 0 if proposal.new_order else 1 + (active.round_questions_put if asked_before else 0)
            active.round_draft = proposal.orders
            active.round_focus = proposal.clarify_actor
            active.round_question = proposal.message
            self._remember_round_input(active, planned_text, speaker_id)
            active.round_weapon_choices = weapons
            have = {o.actor_id for o in proposal.orders}
            kept = {i: t for i, t in active.round_refused_attacks.items() if i not in (addressed or ()) or i in lit}
            active.round_refused_attacks = {i: t for i, t in {**kept, **ordinary}.items() if i not in have}
            # A stale clarification request cannot alter a newer draft.
            active.round_token = "declare-" + uuid4().hex
            # Preserve the clarification exchange across its new decision token.
            # Prior language is context, not authority for a combat action.
            active.conversation = [*history, self._conversation_entry(text, proposal.message, speaker)][-4:]
            active.conversation_token = active.round_token
            return self._result(request, active, body, message="The round has not started.",
                                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
        original = "\n".join([*active.round_inputs, text])[:16000]
        try:
            self._accept_party_plan(active, proposal.orders, original, request.correlation_id, budget=budget,
                                    authorized_weapons=weapons)
        except (ModifierProviderUnavailable, ModelTransportUnavailable):
            return self._provider_before_commit(request, active, body)
        except ModifierRulingRequired:
            return self._result(request, active, body,
                message="Round not started: a source prerequisite requires a rules ruling. No initiative was rolled.",
                error_code=ErrorCode.UNSUPPORTED_RULE, status=ResultStatus.BLOCKED,
                read_only=True, repeat_prompt=False)
        except ModifierError:
            return self._result(request, active, body,
                message="Round not started: modifier assessment failed. No initiative was rolled. Inspect the private diagnostic trace before retrying.",
                error_code=ErrorCode.DEPENDENCY_UNAVAILABLE, status=ResultStatus.BLOCKED,
                read_only=True, repeat_prompt=False)
        except (PlanError, UnsupportedRule, CombatError):
            return self._result(request, active, body,
                message="The complete round plan could not be verified. No initiative was rolled.",
                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
        active.seen_actions.add(action_id)
        self._advance(active)
        return self._result(request, active, body, message="Combat action accepted.")

    def _replace_target(self, request, active, body, prompt, text, action_id):
        """Answer the pending replacement-target decision (DES-004.3.11).

        Deterministic: nearest, an explicit candidate, or forfeit. An invalid
        reply changes nothing and the same decision stays pending. A valid one
        resumes the same round at the same phase, actor and action cursor; no
        new movement, weapon, attack, initiative or declaration is possible.
        """
        engine = active.engine
        pending = engine.pending_replacement()
        speaker = self._party_identity(engine, request.payload.get("speaker_actor_id"), human=True)
        if speaker is not None and speaker["actor_id"] != pending.actor_id:
            return self._result(request, active, body,
                message=f"That choice belongs to {engine._actors[pending.actor_id].display_name}.",
                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
        ids = tuple(t for t, _ in pending.candidates)
        shown = {a["actor_id"]: a["name"] for a in engine.player_view()["actors"]
                 if a["side_id"] != engine.definition.party.side.side_id}
        choice, value = parse_replacement_reply(text if isinstance(text, str) and len(text) <= 4000 else "",
                                                ids, shown, tuple(t for t in shown if t not in ids))
        if choice is None:
            if value.startswith("NOT_ELIGIBLE:"):
                message = (f"{shown[value.partition(':')[2]]} is not an eligible replacement right now. "
                           "No attack was resolved.")
            else:
                message = "I couldn't match that to one replacement target. No attack was resolved."
            return self._result(request, active, body, message=message,
                                status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True)
        try:
            engine.resolve_replacement(command_id="replace-" + uuid4().hex, token=prompt["decision_token"],
                actor_id=pending.actor_id, choice=choice, target_id=value if choice == "TARGET" else None,
                original_player_text=text, correlation_id=request.correlation_id)
        except CombatError:
            return self._result(request, active, body, error_code=ErrorCode.STATE_VERSION_CONFLICT,
                                status=ResultStatus.BLOCKED, read_only=True)
        active.seen_actions.add(action_id)
        self._advance(active)
        return self._result(request, active, body, message="Combat action accepted.")

    def _provider_before_commit(self, request, active, body):
        # No accepted command or initiative. Keep the current decision token,
        # draft, and authoritative state; a fresh submission is safe.
        return self._result(request, active, body,
            message="Technical model-provider failure. No action was committed. "
                    "You may resubmit the same instruction after the provider recovers.",
            error_code=ErrorCode.DEPENDENCY_UNAVAILABLE, status=ResultStatus.BLOCKED,
            read_only=True, repeat_prompt=False)

    @staticmethod
    def _remember_round_input(active, text, speaker_id=None):
        # Keep IDs aligned with strings, including older injected test state.
        speakers = [*active.round_input_speakers]
        speakers.extend([None] * (len(active.round_inputs) - len(speakers)))
        inputs = [*active.round_inputs, text]
        speakers.append(speaker_id)
        active.round_inputs = inputs if len(inputs)<=16 else [inputs[0],*inputs[-15:]]
        active.round_input_speakers = speakers if len(speakers)<=16 else [speakers[0],*speakers[-15:]]

    @traced("humans","text","correlation_id")
    def _accept_party_plan(self, active, humans, text, correlation_id, *, budget=None,
                           authorized_weapons=None):
        engine = active.engine
        required_h = required_ids(engine, human=True)
        required_a = required_ids(engine, human=False)
        if {o.actor_id for o in humans} != set(required_h):
            raise PlanError("INCOMPLETE_HUMAN_PLAN")
        planned = independent_plan(engine, required_a, bundles=active.round_bundles,
            agent=self._party_agent, trace_id=correlation_id, budget=budget)
        all_orders = {o.actor_id: o for o in (*humans, *planned.orders)}
        intents, targets, moves, tactics, target_only, spells = [], {}, [], {}, set(), []
        for actor in engine.definition.members:
            ident = actor.encounter_actor_id
            if ident not in all_orders:
                # Only verified ineligible actors receive internal HOLD rows;
                # these are skipped by Engine, not inferred player intentions.
                if engine.can_declare(ident):
                    raise PlanError("MISSING_ELIGIBLE_ACTOR")
                intent = engine.preflight_attack(ident, "HOLD", None,
                    provenance="EXPLICIT" if actor.controller is Controller.HUMAN else "AGENT")
                preference = None
            else:
                order = all_orders[ident]
                human = actor.controller is Controller.HUMAN
                intent = validate_order(engine, order, allowed=required_h if human else required_a,
                    history=tuple(active.round_history), human=human, bundles=active.round_bundles,
                    authorized_weapons=authorized_weapons)
                preference = order.target_id
                if getattr(order,"target_only",False):
                    target_only.add(ident)
                if not human and getattr(order,"tactical_reason",None):
                    tactics[ident]=order.tactical_reason
                move=getattr(order,"movement",None)
                if move is not None:
                    moves.append(move)
                if intent.action in MAGIC_ACTIONS:
                    spells.append(order.spell)
                elif intent.action != "HOLD":
                    legal = engine.legal_intent_targets(intent,prospective=move is not None or (
                        engine._movement_enabled and intent.action=="ATTACK_MELEE" and preference is None))
                    if preference not in legal and (not legal or (move is None and self._nearest_target(engine, ident, legal) is None)):
                        raise PlanError("NO_VERIFIED_TARGET", ident)
            intents.append(intent)
            targets[ident] = preference
        if active.modifier_batch is not None:
            # CB-06 judges blows. To it a combatant who casts is one who strikes nobody this round.
            casting = {o.actor_id for o in spells}
            active.modifier_batch.prepare_round(
                tuple(replace(i, action="HOLD") if i.actor_id in casting else i for i in intents),
                {i: None if i in casting else t for i, t in targets.items()})
        engine.accept_managed_round(tuple(intents), targets, original_text=text, correlation_id=correlation_id,moves=tuple(moves),tactical_reasons=tactics,target_only=frozenset(target_only),
                                    light_commands=planned.light_commands, light_dropped=planned.light_dropped,
                                    spells=tuple(spells))
        active.round_history = [*active.round_history, (engine.round_index, tuple(humans))][-5:]
        active.round_token = None
        active.round_token_index = None
        active.round_focus = None
        active.round_question = None
        active.round_questions_put = 0
        active.round_draft = ()
        active.round_inputs.clear()
        active.round_input_speakers.clear()
        active.round_weapon_choices.clear()
        active.round_refused_attacks.clear()
        active.conversation.clear()
        active.conversation_token = None

    @staticmethod
    def _nearest_target(engine, actor_id, eligible):
        """Current graph distances only; stable roster order for equal range."""
        if not eligible:
            return None
        try:
            version = engine.spatial_provider.snapshot().graph_snapshot_version
            ranked = []
            for ident in eligible:
                read = (engine.spatial_provider.get_facts if engine.definition.battleground.computed_scene is not None
                        else engine.spatial_provider.get_relation)
                relation = read(actor_id, ident, expected_version=version)
                if relation.has_line_of_sight:
                    ranked.append((relation.distance_ft, ident))
            if engine.spatial_provider.snapshot().graph_snapshot_version != version:
                return None
            return min(ranked, key=lambda x: x[0])[1] if ranked else None
        except SpatialError:
            return None

    def _advance_managed(self, active):
        started=perf_counter()
        try:
            return self._execute_managed_round(active)
        finally:
            if active.engine._movement_enabled:
                _TIMING_LOG.warning("movement_timing execution_ms=%.3f",(perf_counter()-started)*1000)

    @traced()
    def _execute_managed_round(self, active):
        engine = active.engine
        # Surprise with no entitled human, or all humans incapacitated,
        # remains an authorised independent exchange. Never prompt a fake PC.
        autonomous_round_started = False
        for number in range(_TURN_LIMIT):
            audit_round(active.encounter_id, engine.round_index)
            if engine.awaiting_round_declaration():
                if required_ids(engine, human=True):
                    return
                if autonomous_round_started:
                    engine._blocked_reason = "No entitled human at next declaration boundary"
                    return
                autonomous_round_started = True
                try:
                    self._accept_party_plan(active, (), "", "independent-" + uuid4().hex)
                except (ModifierProviderUnavailable, ModelTransportUnavailable):
                    active.provider_execution_blocked = True
                    return
                except (PlanError, UnsupportedRule, CombatError, ModifierError):
                    engine._blocked_reason = "Independent round intention unavailable"
                    return
            decision = engine.next_decision()
            if decision is None:
                if engine.awaiting_round_declaration() and not required_ids(engine, human=True):
                    continue
                return
            actor = engine._actors[decision.actor_id]
            kind = engine.declared_action(decision.actor_id)
            target = None
            if kind in MAGIC_ACTIONS:
                target = engine._accepted_targets.get(decision.actor_id)     # the engine has just checked the whole order
            elif kind != "HOLD":
                preference = engine._accepted_targets.get(decision.actor_id)
                legal = engine.legal_intent_targets(engine._declared[decision.actor_id])
                eligible = tuple(t for t in decision.allowed_targets if t in legal)
                if decision.resolved_target_id is not None:
                    # DES-004.3.11: substitution or the player's own choice,
                    # already decided and traced by the engine.
                    target = decision.resolved_target_id if decision.resolved_target_id in eligible else None
                elif engine._movement_enabled and kind in ("ATTACK_MELEE","ATTACK_MISSILE"):
                    strict=engine._strict_melee_target(decision.actor_id,engine._morale.escaped_actor_ids if engine._morale else ())
                    target=(strict if strict in eligible else
                            engine.nearest_target(decision.actor_id,eligible) if strict is None else None)
                else:
                    target = preference if preference in eligible else self._nearest_target(engine, decision.actor_id, eligible)
                if target is None:
                    engine.pause_managed_round("NO_VERIFIED_CURRENT_TARGET", decision.actor_id)
                    return
            try:
                command = CombatCommand("round-" + uuid4().hex, engine.session_id,
                    decision.actor_id, decision.version, decision.token, kind, target,
                    original_player_text=engine._accepted_text if actor.controller is Controller.HUMAN else None,
                    correlation_id=engine._accepted_correlation)
                if kind == "ATTACK_MELEE" and active.modifier_resolver is not None:
                    decision_modifiers = (active.modifier_batch.for_attack(command) if active.modifier_batch is not None
                                          else active.modifier_resolver.for_attack(command, engine))
                    command = replace(command, modifier_decision=decision_modifiers)
                engine.submit(command)
            except ModifierProviderUnavailable:
                # The round is already accepted. Freeze the session at this
                # exact checkpoint, without adding a game-ruling journal event
                # or replaying any earlier dice/movement/HP/clock effects.
                active.provider_execution_blocked = True
                return
            except ModifierError:
                active.modifier_reassessment_blocked = True
                if not engine._blocked_reason:
                    engine.pause_managed_round("MODIFIER_ASSESSMENT_REQUIRES_RULING", decision.actor_id)
                return
            except CombatError:
                if not engine._blocked_reason:
                    engine.pause_managed_round("DECLARED_ACTION_REQUIRES_RULING", decision.actor_id)
                return
        engine._blocked_reason = "Managed round execution limit reached"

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
        speaker = self._speaker_facts(engine, request, facts)
        facts["verified_actor_identities"]=[public_identity(engine._actors[a["actor_id"]])
            for a in engine.player_query_actors() if a["side_id"]==engine.definition.party.side.side_id]
        try:
            decision = self._conversation_agent.interpret(text=player_text, facts=facts,
                history=history, trace_id=request.correlation_id)
            if not isinstance(decision, ConversationDecision) or decision.route not in (
                    "ACTION", "INFORMATION", "UNKNOWN", "UNSUPPORTED", "CLARIFY"):
                raise ValueError("Invalid trusted semantic decision")
        except ModelTransportUnavailable:
            return self._provider_before_commit(request, current, body)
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
        reply = self._party_identity(engine, getattr(decision, "reply_actor_id", None), human=False)
        if getattr(decision, "reply_actor_id", None) is not None and (
                speaker is None or reply is None or decision.route != "INFORMATION"):
            return self._result(request,current,body,message="I couldn't verify that speaker. No action was taken.",
                                status=ResultStatus.NEEDS_PLAYER_INPUT,read_only=True,repeat_prompt=False)
        current.conversation = [*history, self._conversation_entry(player_text[:4000], decision.answer, speaker, reply)][-4:]
        return self._result(request, current, body, message=decision.answer,
                            status=ResultStatus.NEEDS_PLAYER_INPUT, read_only=True,
                            repeat_prompt=reply is None, response_speaker=reply)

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
        speaker_id = request.payload.get("speaker_actor_id")
        if speaker_id is not None and speaker_id != pending.actor_id:
            conversation = self._conversation_route(request, current, body, pending, player_text)
            if conversation is not None:
                return conversation
            return self._result(request, current, body,
                message="The selected speaker is not the character with the current combat decision.",
                error_code=ErrorCode.UNAUTHORISED, status=ResultStatus.BLOCKED, read_only=True, repeat_prompt=False)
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
            if action == "ATTACK_MELEE" and engine.declared_action(pending.actor_id) == "ATTACK_MISSILE":
                action = "ATTACK_MISSILE"  # target choice for the already declared action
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
                    safe_events, _ = self._public_events(engine, 0, deterministic_display=False)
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
                            **({"mechanical_reference": engine.provider.agent_weapon_context(
                                engine._actors[pending.actor_id], engine.profile),
                                "reference_identity": engine.provider.identity}
                               if callable(getattr(engine.provider, "agent_weapon_context", None)) else {}),
                            "spatial_graph": "NOT_INJECTED_FIRST_SLICE",
                        },
                        trace_id=request.correlation_id,
                    )
                else:
                    action, target = self._policy.propose(
                        player_text=player_text, actor_id=pending.actor_id,
                        allowed_targets=pending.allowed_targets,
                    )
            except ModelTransportUnavailable:
                return self._provider_before_commit(request, current, body)
            except Exception:
                return self._result(request, current, body, error_code=ErrorCode.DEPENDENCY_UNAVAILABLE,
                                    status=ResultStatus.ERROR, read_only=True)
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
        except ModifierProviderUnavailable:
            return self._provider_before_commit(request, current, body)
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
                ac, _ = engine.defence_against(defender, actor.encounter_actor_id, engine.declared_action(
                    actor.encounter_actor_id) or "ATTACK_MELEE")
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
        if active.provider_execution_blocked:
            return
        if self._whole_party:
            return self._advance_managed(active)
        engine = active.engine
        for number in range(_TURN_LIMIT):
            audit_round(active.encounter_id, engine.round_index)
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
            except ModifierProviderUnavailable:
                active.provider_execution_blocked = True
                return
            except (CombatError, ModifierError):
                # Do not silently substitute a HOLD after a failed ATTACK;
                # pending survives, and public status indicates required ruling.
                return
        # No infinite autonomous loop; engine remains at a real decision.
        return

    @staticmethod
    def _public_events(engine: CombatEngine, after: int, *, deterministic_display: bool = True,
                       referee: bool = False) -> tuple[list[dict[str, Any]], int]:
        """Project internal journal only through a strict event/field allowlist.

        No monster AC/HP, hidden identity, intent prompts, source secrets,
        private event details or raw unrestricted serialisation.

        `referee` adds to each entry what only the referee may know, and the entries that the players do not get at all. It is
        for the journal panel of a host that runs with the operator's diagnostics. A message, a model and a player never get it.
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
        names = {a.encounter_actor_id: a.display_name for a in engine.definition.members}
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
                        and (d["damage"] > 0 or "killing_blow" in d) and d.get("hp_before", 0) > 0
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
                        if all(engine.player_can_see(actor.encounter_actor_id) for actor in side.members):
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
            elif e.kind in _MAGIC_EVENTS and text is not None:
                cue = "MAGIC" if e.kind.startswith("SPELL_") else None
                if e.kind == "SPELL_RESOLVED" and e.details["damage"] > 0:
                    cue = "HIT"
                    victim = e.details["target_id"]
                    if e.details["fell"] and (victim in player_ids or victim in visible_foes):
                        text += f". {player_ids.get(victim) or visible_foes[victim]} falls"
                        cue = "FALL"
            elif e.kind in ("MORALE_CHECK", "MORALE_AUTO_STEADFAST", "ESCAPED", "MORALE_NO_FIGHT") and text is not None:
                # Preserve the pre-existing cues (only check/steadfast have
                # MORALE); only use engine-authored public outcome text.
                if e.kind in ("MORALE_CHECK", "MORALE_AUTO_STEADFAST"):
                    cue = "MORALE"
                if deterministic_display:
                    text = e.details.get("morale_display_text", text)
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
                             "BLOCKED_UNIMPLEMENTED", "READY_MELEE", "READY_MISSILE", "READY_MAGIC"):
                    text = ("Morale checks resolve when triggered"
                            if label == "NOT_DUE" and e.phase == "MONSTER_NPC_MORALE"
                            else f"{e.phase}: {label}")
            elif e.kind == "INTENT_REQUIRED":
                # Do not reveal hidden NPC plans as the log grows.
                if e.details.get("controller") == Controller.HUMAN.value:
                    text = f"{player_ids.get(e.actor_id, e.actor_id)} awaits a decision"
            elif e.kind == "UNSEEN_DAMAGE_SUFFERED" and text is not None:
                # DES-018.2.3: a landed blow from an attacker the party cannot see. The engine built this line from the
                # committed hit and it names only the victim and the damage; no dice, roll or attacker data enter here.
                d = e.details
                cue = "HIT"
                if (d.get("fell") is True and d.get("simultaneous") is not True
                        and d.get("target_id") in player_ids):
                    text += f". {player_ids[d['target_id']]} falls"
                    cue = "FALL"
            elif e.kind in ("MELEE_RESOLVED", "MISSILE_RESOLVED") and text is not None:
                d = e.details
                # This text is exclusively for the deterministic event list
                # and public journal. LLM inputs retain the original message.
                display = d.get("attack_display_context")
                if deterministic_display and isinstance(display, Mapping):
                    text = display["text"]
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
                        and d.get("hit") is True and (d.get("damage", 0) > 0 or "killing_blow" in d)
                        and d.get("hp_after") == 0
                        and d.get("hp_before", 0) > 0):
                    if target_id in player_ids:
                        text += f". {player_ids[target_id]} falls"
                        cue = "FALL"
                    elif target_id in visible_foes:
                        # Out of the fight is NOT a death vs unconscious ruling.
                        text += f". {visible_foes[target_id]} falls"
                        cue = "FALL"
            # DES-001.4.2: every roll written out from the numbers recorded with it. Nothing is calculated or decided here.
            told, private = calculation_lines(e, names, player_ids.keys())
            if text or (referee and private):
                item = {
                    "seq": e.seq, "round": e.round_index, "phase": e.phase,
                    "kind": e.kind, "text": text or "(not told to the players) " + " → ".join(
                        names[x] for x in dict.fromkeys((e.actor_id, d.get("target_id"))) if x in names),
                }
                if text and told:
                    item["calculations"] = told
                if referee and (private := private if text else [*told, *private]):
                    item["referee"] = private
                if cue is not None:
                    item["cue"] = cue
                allowed.append(item)
        return allowed, events[-1].seq if events else 0

    @staticmethod
    def _narration_identities(engine: CombatEngine, events: tuple[str, ...]) -> tuple[dict[str, Any], ...]:
        """Only named, player-visible participants and pinned identity facts.

        Keep unknown identities neutral. Never reveal source refs, hidden
        combatants, or any character statistics to the narrator.
        """
        rows=[]
        for visible in engine.player_view()["actors"]:
            ident=visible["actor_id"]
            name=visible["name"]
            if not any(re.search(r"(?<![\w-])"+re.escape(name)+r"(?![\w-])",event,re.IGNORECASE)
                       for event in events):
                continue
            rows.append(public_identity(engine._actors[ident]))
        return tuple(rows)

    @traced("body","message","error_code","status")
    def _result(self, request: InternalRequest, active: _ActiveEncounter,
                body: Mapping[str, Any], *, message: str = "",
                error_code: ErrorCode | None = None, status: ResultStatus | None = None,
                read_only: bool = False, repeat_prompt: bool = True, response_speaker=None) -> InternalResult:
        engine = active.engine
        if active.light_notice is not None:
            if active.light_notice[0] == request.correlation_id and message is not None:
                message = f"{active.light_notice[1]} {message}".strip()
            active.light_notice = None
        if active.creature_notice is not None:
            if active.creature_notice[0] == request.correlation_id and message is not None:
                message = f"{active.creature_notice[1]} {message}".strip()
            active.creature_notice = None
        snap = engine.snapshot()
        pending = engine._pending
        exhausted_attempts = snap["modifier_pause_attempts"]
        modifier_paused = (engine.status() is CombatStatus.NEEDS_RULING
                           and exhausted_attempts is not None)
        phase = ("PAUSED_FOR_INVESTIGATION" if (modifier_paused or active.modifier_initialization_blocked or active.modifier_reassessment_blocked or active.provider_execution_blocked) else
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
        for a in party:     # DES-001.7.1.2: what he can still cast, or on a server without spellcasting what his review names
            if engine.casting is not None and engine.casting.is_caster(a["actor_id"]):
                a["prepared_spells"] = list(engine.casting.ready(a["actor_id"]))
            elif spells := engine._actors[a["actor_id"]].prepared_spells:
                a["prepared_spells"] = [code.replace("_", " ").title() for code in spells]
        humans = {a.encounter_actor_id for a in engine.definition.party.members
                  if a.controller is Controller.HUMAN}
        next_prompt = self._round_prompt(active) if self._whole_party and not (active.modifier_initialization_blocked or active.modifier_reassessment_blocked or active.provider_execution_blocked) else None
        if next_prompt is not None and next_prompt.get("input_kind") != "REPLACEMENT_TARGET":
            phase = "PRE_INITIATIVE"
        elif next_prompt is not None:
            phase = engine._active_phase.value
        if (not active.provider_execution_blocked and not self._whole_party and pending is not None and pending.actor_id in humans and not engine.outcome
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
            "clock": engine.clock_runtime.player_clock() if engine.clock_runtime is not None else None,
            "phase_label": phase,
            "terminal": bool(engine.outcome),
            "outcome": engine.outcome,
            "awaiting_player": next_prompt is not None,
            "next_decision": next_prompt,
            "new_log_entries": (self._public_events(engine, cursor, referee=True)[0] if self._referee_journal else public_log),
            "log_next_cursor": last_seq,
            "party_status": party,  # Owner-visible HP during the encounter.
            "available_speakers": self._speaker_options(engine) if not engine.outcome else [],
            "geoviewer": self._geoviewer_scene(engine),
            "surviving_party_summary": party if engine.outcome else None,
            "deferred_labels": [*(["Magic not resolved" if engine._missile_scene else "Missile and magic not resolved"]
                                  if engine.casting is None else [] if engine._missile_scene else ["Missile not resolved"]),
                                "Movement limited to stationary scenario",
                                *([] if engine.profile.morale_enabled else
                                  ["Morale deliberately disabled in scenario"])],
        }
        if error_code is None and status is ResultStatus.NEEDS_RULING:
            error_code = ErrorCode.UNSUPPORTED_RULE
        if active.provider_execution_blocked:
            summary = ("Combat paused at the current checkpoint due to a technical model-provider failure. "
                       "Committed actions remain in the journal; the unresolved action was not executed. "
                       "Do not resubmit the accepted round. Inspect the private diagnostic trace.")
            status = ResultStatus.BLOCKED
            error_code = ErrorCode.DEPENDENCY_UNAVAILABLE
        elif active.modifier_reassessment_blocked:
            summary = ("Combat paused: modifier reassessment failed before resolving the pending attack. "
                       "Committed actions remain in the journal. Inspect the private diagnostic trace; "
                       "do not resubmit the round.")
            status = ResultStatus.NEEDS_RULING
            error_code = ErrorCode.DEPENDENCY_UNAVAILABLE
        elif modifier_paused:
            summary = (
                f"Combat PAUSED: the modifier LLM failed {exhausted_attempts} "
                f"{'attempt' if exhausted_attempts == 1 else 'attempts'}. "
                "No attack was resolved. Inspect the private diagnostic "
                "warnings before a human authorises further play.")
            status = ResultStatus.NEEDS_RULING
            error_code = ErrorCode.DEPENDENCY_UNAVAILABLE
        elif status is ResultStatus.ERROR:
            summary = "Combat result is uncertain; inspect the current log before any retry."
        elif self._whole_party and error_code is ErrorCode.INVALID_INPUT:
            summary = message or "Enter a declaration for the current party round."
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
            if self._whole_party and engine._blocked_reason and engine.condition_runtime is None:
                summary = "Combat paused for a ruling. Committed results remain in the journal."
            elif engine.condition_runtime is not None and engine._blocked_reason == "Verified condition/clock integration needs investigation":
                summary = "Combat paused for condition or timekeeping investigation. Committed combat results remain in the log."
            else:
                summary = "That action needs a rules ruling; I cannot resolve it as written."
            # A later rules/clock blocker does not invalidate an already
            # committed visible morale outcome. Keep the ruling message and
            # report those outcomes exactly once using the same cursor and
            # cue map as the ordinary deterministic event list.
            committed_morale = [e for e in public_log if e["kind"] in (
                "MORALE_CHECK", "MORALE_AUTO_STEADFAST", "ESCAPED", "MORALE_NO_FIGHT")]
            if committed_morale and not read_only:
                summary += "\n\n" + "\n".join(
                    f"{_COMBAT_CUE_EMOJI.get(e.get('cue'), '')} {e['text'].rstrip('.') }.".strip()
                    for e in committed_morale)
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
                    "SPELLS_PREPARED", "ROUND_STARTED", "SIDE_INITIATIVE", "MELEE_RESOLVED", "MISSILE_RESOLVED", "UNSEEN_DAMAGE_SUFFERED", "MOVEMENT_RESOLVED",
                    "ACTION_HELD", "NO_LEGAL_MELEE_TARGET", "NO_LEGAL_MISSILE_TARGET", "DEFENCE_EXPIRED", "INCAPACITATED_SKIP", "ROUND_COMPLETED", "ENCOUNTER_TERMINAL",
                    "TARGET_REASSESSED", "REPLACEMENT_TARGET_RESOLVED", "ATTACK_FORFEITED",
                    "SIMULTANEOUS_EXCHANGE_COMMITTED", "CONDITION_TRANSITION_COMMITTED",
                    "CONDITION_EXPIRED_PUBLIC",
                    "MORALE_CHECK", "MORALE_AUTO_STEADFAST", "ESCAPED", "MORALE_NO_FIGHT", *_MAGIC_EVENTS,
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
        if repeat_prompt and next_prompt and (status is ResultStatus.NEEDS_PLAYER_INPUT
                            or (error_code is not None and status is not ResultStatus.ERROR)):
            if (summary or "").strip() != next_prompt["prompt"].strip():
                summary = (summary + "\n\n" if summary else "") + next_prompt["prompt"]
        if not read_only and status in (ResultStatus.NEEDS_PLAYER_INPUT, ResultStatus.COMPLETED):
            if getattr(self._policy, "narrate_on_round_complete", False):
                # SPECIALIST path: one narrative after a mechanically complete
                # round, never one call per human attack or read-only VIEW_LOG.
                all_public, _ = self._public_events(engine, 0, deterministic_display=False)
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
                                           "MELEE_RESOLVED", "MISSILE_RESOLVED", "UNSEEN_DAMAGE_SUFFERED",
                                           "MOVEMENT_RESOLVED", "ACTION_HELD", "NO_LEGAL_MELEE_TARGET", "NO_LEGAL_MISSILE_TARGET", "DEFENCE_EXPIRED", "INCAPACITATED_SKIP",
                                           "TARGET_REASSESSED", "REPLACEMENT_TARGET_RESOLVED", "ATTACK_FORFEITED",
                                           "SIMULTANEOUS_EXCHANGE_COMMITTED",
                                           "ENCOUNTER_TERMINAL", "CONDITION_TRANSITION_COMMITTED",
                                            "CONDITION_EXPIRED_PUBLIC", *_MAGIC_EVENTS,
                                       ))
                else:
                    narratable = ()
            else:
                # Existing DES-025.2 policy retains old per-action behaviour.
                narration_log, _ = self._public_events(engine, cursor, deterministic_display=False)
                narratable = tuple(e["text"] for e in narration_log[-3:])
            if narratable:
                try:
                    audit_round(active.encounter_id, boundary["round"] if getattr(self._policy, "narrate_on_round_complete", False) else engine.round_index)
                    narration_started=perf_counter()
                    try:
                        narrator = self._policy
                        if engine.casting is not None and callable(getattr(narrator, "narrator_of_magic", None)):
                            narrator = narrator.narrator_of_magic()
                        if getattr(narrator,"supports_verified_actor_identity",False):
                            flavour = narrator.narrate(verified_events=narratable,
                                verified_actor_pronouns=self._narration_identities(engine,narratable))
                        else:
                            flavour = narrator.narrate(verified_events=narratable)
                    finally:
                        if engine._movement_enabled:
                            _TIMING_LOG.warning("movement_timing narration_ms=%.3f",(perf_counter()-narration_started)*1000)
                except Exception:
                    flavour = None
                if isinstance(flavour, str) and flavour.strip():
                    summary += " Narrative (non-authoritative): " + flavour.strip()[:500]
        data = {"combat_view": view}
        # Actor may have fallen during a completed round; its stable verified
        # roster identity is still the submitted speaker, not the new actor.
        player_speaker = self._party_identity(engine, request.payload.get("speaker_actor_id"), human=True, available=False)
        if player_speaker is not None and error_code is not ErrorCode.UNAUTHORISED:
            data["player_speaker"] = player_speaker
        if response_speaker is not None and read_only and status is ResultStatus.NEEDS_PLAYER_INPUT:
            verified = self._party_identity(engine, response_speaker.get("actor_id"), human=False)
            if verified == response_speaker:
                data["response_speaker"] = verified
        return make_result(request, status, safe_summary=summary, error_code=error_code, data=data)
